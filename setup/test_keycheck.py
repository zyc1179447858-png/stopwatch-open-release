#!/usr/bin/env python3
"""刷机前钥匙核对的测试：python3 setup/test_keycheck.py。不联网，不碰串口，全是造出来的闪存。

可选：KEYCHECK_BACKUP=某块表的整块备份 KEYCHECK_PIN=那块表钥匙的指纹，再加一项对真备份的只读核对。"""
import hashlib, os, pathlib, shutil, struct, subprocess, sys, tempfile, unittest, zlib
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import keycheck as K

E = 65537
N_A = (1 << 3071) | 0x1234567 | 1          # 两把造出来的“钥匙”（只要模数，不签名）
N_B = (1 << 3071) | 0x7654321 | 1
PIN_A, PIN_B = K.fingerprint(N_A, E), K.fingerprint(N_B, E)


def image(seg=16):
    """最小的 ESP 程序映像：一段，带 SHA-256。长度 = 24+8+seg+1 补到 16，再 +32。"""
    head = bytes([0xE9, 1, 2, 0x4F]) + struct.pack("<I", 0x40080000) + bytes(15) + b"\x01"   # 第 23 字节 = 1：附带哈希
    body = struct.pack("<II", 0x3FC80000, seg) + b"\x5a" * seg
    raw = head + body + b"\x00"; raw += b"\x00" * (-len(raw) % 16); return raw + b"\x11" * 32


def sig_block(n, e=E, crc_ok=True):
    b = bytes([K.SIG_MAGIC, K.SIG_RSA, 0, 0]) + b"\x22" * 32 + n.to_bytes(384, "little") + struct.pack("<I", e) + bytes(384) + bytes(4) + bytes(384)
    crc = zlib.crc32(b) & 0xFFFFFFFF
    return b + struct.pack("<I", crc if crc_ok else crc ^ 1) + bytes(16)


def signed(img, *keys, crc_ok=True):
    raw = img + b"\xff" * (-len(img) % K.SECTOR)
    for n in keys: raw += sig_block(n, crc_ok=crc_ok)
    return raw + b"\xff" * (-len(raw) % K.SECTOR)


def row(name, typ, sub, off, size):
    return b"\xaa\x50" + bytes([typ, sub]) + struct.pack("<II", off, size) + name.encode().ljust(16, b"\0") + bytes(4)


def otadata(seq):
    e = struct.pack("<I", seq) + b"\xff" * 20 + struct.pack("<I", 0xFFFFFFFF)
    return (e + struct.pack("<I", zlib.crc32(e[:4], 0xFFFFFFFF) & 0xFFFFFFFF)).ljust(0x1000, b"\xff") + b"\xff" * 0x1000


def flash(app0=b"", app1=b"", seq=None, table_at=0x10000):
    """一块 16 MB 闪存：两格程序，otadata 选哪格由 seq 决定。"""
    f = bytearray(b"\xff" * (1 << 24))
    t = row("nvs", 1, 2, 0x11000, 0xC000) + row("otadata", 1, 0, 0x1D000, 0x2000) + row("ota_0", 0, 0x10, 0x20000, 0x600000) + row("ota_1", 0, 0x11, 0x620000, 0x600000)
    f[table_at:table_at + len(t)] = t
    if seq is not None: f[0x1D000:0x1F000] = otadata(seq)
    f[0x20000:0x20000 + len(app0)] = app0; f[0x620000:0x620000 + len(app1)] = app1
    return bytes(f)


def judge(data, pin):
    return K.decide({a: data[a:a + 0xC00] for a in K.TABLES}, lambda o, z: data[o:o + z], lambda o, z: data[o:o + z], pin)


class KeyCheck(unittest.TestCase):
    def test_same_key_passes(self):
        v, info = judge(flash(signed(image(), N_A)), PIN_A)
        self.assertEqual(v, K.OK); self.assertEqual(info["device_keys"], [PIN_A])

    def test_other_key_stops_in_both_languages(self):
        v, info = judge(flash(signed(image(), N_B)), PIN_A)
        self.assertEqual(v, K.MISMATCH); text = K.explain(v, info, PIN_A)
        for must in ("另一把钥匙", "不继续", "什么都没写", "保持现状", "整块备份", "不要改代码绕过",
                     "different key", "nothing was written", "Keep it as it is", "full-flash backup", "do not patch", PIN_A, PIN_B):
            self.assertIn(must, text)

    def test_unsigned_passes(self):
        self.assertEqual(judge(flash(signed(image())), PIN_A)[0], K.UNSIGNED)

    def test_any_of_several_keys(self):
        self.assertEqual(judge(flash(signed(image(), N_B, N_A)), PIN_A)[0], K.OK)

    def test_damaged_block_is_not_taken_for_unsigned(self):
        self.assertEqual(judge(flash(signed(image(), N_A, crc_ok=False)), PIN_A)[0], K.UNKNOWN)

    def test_running_slot_follows_otadata(self):
        two = flash(signed(image(), N_A), signed(image(), N_B), seq=2)       # seq 2 → ota_1（B）
        v, info = judge(two, PIN_A); self.assertEqual((v, info["running_app"]), (K.MISMATCH, "ota_1"))
        self.assertEqual(judge(flash(signed(image(), N_A), signed(image(), N_B), seq=1), PIN_A)[0], K.OK)
        self.assertEqual(judge(flash(signed(image(), N_A), signed(image(), N_B)), PIN_A)[0], K.OK)   # otadata 空：第一格

    def test_old_table_place(self):
        self.assertEqual(judge(flash(signed(image(), N_B), table_at=0x8000), PIN_A)[0], K.MISMATCH)

    def test_blank_flash_passes_but_garbage_stops(self):
        self.assertEqual(judge(b"\xff" * (1 << 24), PIN_A)[0], K.EMPTY)
        junk = bytearray(b"\xff" * (1 << 24)); junk[0x20000:0x20000 + 32] = image()[:32]
        self.assertEqual(judge(bytes(junk), PIN_A)[0], K.UNKNOWN)

    def test_not_an_image_stops(self):
        self.assertEqual(judge(flash(b"\x00" * 64), PIN_A)[0], K.UNKNOWN)

    @unittest.skipUnless(shutil.which("openssl"), "没有 openssl")
    def test_fingerprint_is_the_installers_pin(self):
        """和 installer.py 算 my-public-key.sha256 的方法（openssl 的公钥 DER 取 SHA-256）一致。"""
        with tempfile.TemporaryDirectory() as d:
            key = pathlib.Path(d, "k.pem")
            subprocess.run(["openssl", "genrsa", "-out", key, "3072"], check=True, capture_output=True)
            der = subprocess.run(["openssl", "rsa", "-in", key, "-pubout", "-outform", "DER"], check=True, capture_output=True).stdout
            mod = subprocess.run(["openssl", "rsa", "-in", key, "-noout", "-modulus"], check=True, capture_output=True, text=True).stdout
            n = int(mod.strip().split("=", 1)[1], 16)
            self.assertEqual(K.fingerprint(n, E), hashlib.sha256(der).hexdigest())

    @unittest.skipUnless(os.environ.get("KEYCHECK_BACKUP") and os.environ.get("KEYCHECK_PIN"), "没给真备份")
    def test_a_real_backup(self):
        data = pathlib.Path(os.environ["KEYCHECK_BACKUP"]).read_bytes(); pin = os.environ["KEYCHECK_PIN"]
        self.assertEqual(judge(data, pin)[0], K.OK); self.assertEqual(judge(data, PIN_A)[0], K.MISMATCH)


if __name__ == "__main__": unittest.main()
