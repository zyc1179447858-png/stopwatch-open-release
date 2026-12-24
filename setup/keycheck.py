#!/usr/bin/env python3
"""刷机前的钥匙核对：这块表现在认哪把钥匙？和本包要用的是不是同一把？

为什么要核对：StopWatch 的固件用 RSA 签名、没开硬件安全启动（ESP-IDF：
CONFIG_SECURE_SIGNED_APPS_NO_SECURE_BOOT + SECURE_SIGNED_ON_UPDATE_NO_SECURE_BOOT）。
这种做法下，引导程序开机时不验签；验签发生在“更新”时，信任的钥匙取自
**正在运行的那个程序**自己的签名块（esp-idf v6.0.3
components/bootloader_support/src/secure_boot_v2/secure_boot_signatures_app.c：
"Take trusted digest key(s) from running app"）。
所以：
  - 表里正在运行的程序带签名块 = 这块表只认那把钥匙签的更新；
  - 没有签名块 = 这块表不验签，可以直接装。

指纹的算法和本包 my-public-key.sha256 一样：公钥 DER（SubjectPublicKeyInfo）的
SHA-256。签名块里存的是 RSA 模数 n 和指数 e，这里按同一格式重建 DER 再算。

只读。命令行用法（不写手表任何东西）：
  python3 keycheck.py image  整块备份.bin  --pin 本包指纹
  python3 keycheck.py device --port /dev/cu.usbmodem101 --pin 本包指纹 [--esptool "python -m esptool"]
"""
import argparse, hashlib, shlex, struct, subprocess, sys, tempfile, zlib, pathlib

TABLES = (0x8000, 0x10000)          # 原厂/早期的表在 0x8000；本包和作者那版在 0x10000
SECTOR = 0x1000
SIG_MAGIC, SIG_RSA = 0xE7, 0x02
SIG_LEN = 1216                       # 一个签名块
OK, UNSIGNED, EMPTY, MISMATCH, UNKNOWN = "same-key", "unsigned", "empty", "other-key", "unknown"
DAMAGED = "damaged"
ALLOW = (OK, UNSIGNED, EMPTY)


# ---------- 读表 ----------
def parse_table(raw):
    """[(名字, 类型, 子类型, 地址, 大小)]；不是分区表就返回 []。"""
    out = []
    for i in range(0, len(raw) - 31, 32):
        e = raw[i:i + 32]
        if e[:2] != b"\xaa\x50": break
        off, size = struct.unpack_from("<II", e, 4)
        out.append((e[12:28].rstrip(b"\0").decode("ascii", "replace"), e[2], e[3], off, size))
    return out


def pick_table(tables):
    """tables: {地址: 原始字节}。优先 0x10000（本包），否则 0x8000。要有程序分区才算。"""
    for at in (0x10000, 0x8000):
        rows = parse_table(tables.get(at, b""))
        if any(t == 0 for _, t, _, _, _ in rows): return at, rows
    return None, []


def running_app(rows, otadata):
    """按 otadata 选出正在运行的程序分区：(名字, 地址, 大小)。认不出返回 None。"""
    apps = [(n, s, o, z) for n, t, s, o, z in rows if t == 0]
    if not apps: return None
    otas = sorted((s - 0x10, n, o, z) for n, s, o, z in apps if 0x10 <= s <= 0x1F)
    factory = next(((n, o, z) for n, s, o, z in apps if s == 0x00), None)
    best = None
    for k in (0, SECTOR):
        e = otadata[k:k + 32] if otadata else b""
        if len(e) < 32: continue
        seq, = struct.unpack_from("<I", e, 0); crc, = struct.unpack_from("<I", e, 28)
        if seq in (0, 0xFFFFFFFF) or zlib.crc32(e[0:4], 0xFFFFFFFF) & 0xFFFFFFFF != crc: continue
        if best is None or seq > best: best = seq
    if best is not None and otas:
        _, n, o, z = otas[(best - 1) % len(otas)]; return n, o, z
    if factory: return factory
    if otas: _, n, o, z = otas[0]; return n, o, z   # otadata 空：引导程序启动第一格
    return None


# ---------- 读程序和签名块 ----------
def image_length(img):
    """ESP 程序映像的长度（不含签名扇区）；不是映像返回 None。"""
    if len(img) < 24 or img[0] != 0xE9: return None
    count, pos = img[1], 24
    for _ in range(count):
        if pos + 8 > len(img): return None
        _, n = struct.unpack_from("<II", img, pos); pos += 8 + n
        if pos > len(img) or n > len(img): return None
    pos += 1                                  # 校验和字节
    pos += (-pos) % 16                        # 补齐到 16
    if img[23] == 1: pos += 32                # 附带的 SHA-256
    return pos if pos <= len(img) else None


def signature_blocks(img):
    """[(n, e)]：程序后面签名扇区里每个 CRC 对得上的 RSA 签名块。"""
    end = image_length(img)
    if end is None: return None
    at = end + (-end) % SECTOR
    out = []
    for k in range(3):
        b = img[at + k * SIG_LEN: at + (k + 1) * SIG_LEN]
        if len(b) < 1 or b[0] != SIG_MAGIC: break
        # 有签名块的记号却读不对：不能当成“没签名”放行
        if len(b) < SIG_LEN or b[1] != SIG_RSA or zlib.crc32(b[:1196]) & 0xFFFFFFFF != struct.unpack_from("<I", b, 1196)[0]: return DAMAGED
        n = int.from_bytes(b[36:36 + 384], "little"); e, = struct.unpack_from("<I", b, 36 + 384)
        out.append((n, e))
    return out


# ---------- 指纹（和 installer.py 的 my-public-key.sha256 同一算法） ----------
def _der_len(n):
    if n < 0x80: return bytes([n])
    b = n.to_bytes((n.bit_length() + 7) // 8, "big"); return bytes([0x80 | len(b)]) + b
def _der(tag, body): return bytes([tag]) + _der_len(len(body)) + body
def _der_int(v):
    b = v.to_bytes(max(1, (v.bit_length() + 7) // 8), "big")
    if b[0] & 0x80: b = b"\0" + b
    return _der(0x02, b)
def fingerprint(n, e):
    rsa_oid = _der(0x30, _der(0x06, bytes.fromhex("2a864886f70d010101")) + b"\x05\x00")
    key = _der(0x30, _der_int(n) + _der_int(e))
    return hashlib.sha256(_der(0x30, rsa_oid + _der(0x03, b"\0" + key))).hexdigest()


# ---------- 判断 ----------
def decide(tables, otadata_of, app_of, pin):
    """tables：{地址: 字节}；otadata_of(地址, 大小)、app_of(地址, 大小) 取字节。
    返回 (结论, 说明字典)。结论：same-key 放行 / unsigned 放行 / other-key 硬停 / unknown 硬停。"""
    at, rows = pick_table(tables)
    if not rows:
        # 全新、空白的闪存：没有分区表、也没有程序，就没有要保护的钥匙
        if all(set(app_of(o, 24)) <= {0xFF} for o in (0x10000, 0x20000)) and all(set(t) <= {0xFF} for t in tables.values()):
            return EMPTY, {"why": "闪存是空的"}
        return UNKNOWN, {"why": "两处都没有能用的分区表"}
    ota = next(((o, z) for n, t, s, o, z in rows if t == 1 and s == 0x00), None)
    app = running_app(rows, otadata_of(*ota) if ota else b"")
    if not app: return UNKNOWN, {"why": "分区表里没有程序分区", "table_at": hex(at)}
    name, off, size = app
    blocks = signature_blocks(app_of(off, size))
    info = {"table_at": hex(at), "running_app": name, "app_at": hex(off)}
    if blocks is None: return UNKNOWN, {**info, "why": "正在运行的分区里不是有效的程序映像"}
    if blocks == DAMAGED: return UNKNOWN, {**info, "why": "签名块损坏，读不出钥匙"}
    if not blocks: return UNSIGNED, {**info, "device_keys": []}
    fps = [fingerprint(n, e) for n, e in blocks]
    info["device_keys"] = fps
    return (OK if pin.lower() in fps else MISMATCH), info


def from_image(path):
    data = pathlib.Path(path).read_bytes()
    return {a: data[a:a + 0xC00] for a in TABLES}, (lambda o, z: data[o:o + z]), (lambda o, z: data[o:o + z])


STOP_TEXT = """\
这块表已经被另一把钥匙签过名，本包不继续，什么都没写。
  表里正在运行的程序只认那把钥匙签的更新（指纹 {device}），
  本包要用的是你自己的钥匙（指纹 {mine}）。
  硬要用本包刷：这块表以后只认本包的钥匙，原来那把钥匙签的更新（含原来的自动更新）会被拒绝；
  本包还可能改动分区表。想回到原样，只能用刷之前的整块备份整片写回。
你可以：
  1) 保持现状，不刷（推荐）。
  2) 坚持要刷：先确认已经有这块表完整、校验过的整块备份，并接受只能整片写回才能恢复。
     本包不提供绕过这道核对的选项，请不要改代码绕过它。

This watch is already signed with a different key. This package stops here; nothing was written.
  The firmware running on it accepts only updates signed with that key (fingerprint {device});
  this package would sign with your own key (fingerprint {mine}).
  If you flashed it anyway, the watch would afterwards trust only this package's key, reject updates
  signed with the original key (including its original automatic updates), and its partition table
  may change. The only way back is writing a full-flash backup taken before flashing.
Your options:
  1) Keep it as it is and do not flash (recommended).
  2) If you insist: first make sure you have a complete, verified full-flash backup of this watch, and
     accept that only a full-flash restore can undo it. This package offers no switch to skip this
     check; please do not patch the code to get around it."""

UNKNOWN_TEXT = """\
认不出这块表现在认哪把钥匙（{why}），本包不继续，什么都没写。
  保持现状最安全。整块备份已经存好，可以留着。
Cannot tell which key this watch trusts ({why}). This package stops here; nothing was written.
  Keeping it as it is is the safe choice. The full-flash backup has been kept."""


def explain(verdict, info, pin):
    if verdict == MISMATCH: return STOP_TEXT.format(device=", ".join(info["device_keys"]), mine=pin)
    if verdict == UNKNOWN: return UNKNOWN_TEXT.format(why=info.get("why", "?"))
    if verdict == EMPTY: return "  这块表的闪存是空的，没有要核对的钥匙，可以装。 / The flash is empty: nothing to check, OK to install."
    if verdict == UNSIGNED: return "  这块表现在的程序没有签名块，不验签，可以装。 / The running firmware is unsigned: OK to install."
    return "  这块表认的就是你这把钥匙，可以装。 / The watch already trusts your key: OK to install."


# ---------- 只读读手表（命令行实测用；安装器用的是整块备份） ----------
def read_device(esptool, port):
    with tempfile.TemporaryDirectory() as tmp:
        def rd(off, size, last=False):
            f = pathlib.Path(tmp) / f"{off:x}.bin"
            r = subprocess.run([*esptool, "--chip", "esp32s3", "--port", port, "--after", "hard-reset" if last else "no-reset",
                                "read-flash", hex(off), hex(size), str(f)], capture_output=True, text=True)
            if r.returncode: raise SystemExit(f"读不出 {off:#x}：\n{(r.stdout + r.stderr)[-400:]}")
            return f.read_bytes()
        tables = {a: rd(a, 0xC00) for a in TABLES}
        at, rows = pick_table(tables)
        ota = next(((o, z) for n, t, s, o, z in rows if t == 1 and s == 0x00), None)
        otadata = rd(*ota) if ota else b""
        app = running_app(rows, otadata)
        if app: image = rd(app[1], app[2], last=True); heads = {}
        else: image = b""; heads = {o: rd(o, 24, last=(o == 0x20000)) for o in (0x10000, 0x20000)}
    return tables, (lambda o, z: otadata), (lambda o, z: image if app else heads.get(o, b""))


def main():
    a = argparse.ArgumentParser(description="只读：核对这块表认的钥匙和本包的钥匙")
    a.add_argument("mode", choices=("image", "device")); a.add_argument("path", nargs="?")
    a.add_argument("--port"); a.add_argument("--pin", required=True)
    a.add_argument("--esptool", default="python3 -m esptool")
    o = a.parse_args()
    src = from_image(o.path) if o.mode == "image" else read_device(shlex.split(o.esptool), o.port)
    verdict, info = decide(*src, o.pin)
    print(f"verdict: {verdict}")
    for k, v in info.items(): print(f"  {k}: {v}")
    print(explain(verdict, info, o.pin))
    return 0 if verdict in ALLOW else 3


if __name__ == "__main__": sys.exit(main())
