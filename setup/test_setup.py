#!/usr/bin/env python3
"""安装器和向导的测试：python3 setup/test_setup.py。不联网，不碰串口：esptool 是假的。"""
import argparse, contextlib, io, json, os, pathlib, pty, sys, tempfile, threading, tty, unittest
from unittest import mock
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import configure as C, installer as I, test_keycheck as KT

MAC = "02005e001122"
FLASH_ID = "Chip type: ESP32-S3\nMAC:   02:00:5e:00:11:22\nDetected flash size: 16MB\n"
SAFE = "Secure Boot: Disabled\nFlash Encryption: Disabled\n"
OURS = b"\xaa\x50\x01\x02" + (0x11000).to_bytes(4, "little") + (0xC000).to_bytes(4, "little") + b"6M slots".ljust(84, b"\0")
MUSE = OURS[:12] + b"4M slots".ljust(84, b"\0")


class Config(unittest.TestCase):
    def test_defaults_are_good(self):
        self.assertIsNone(C.check(C.DEFAULTS)); self.assertIn('SW_USER_OTA_ENABLED 0', C.header(C.DEFAULTS)); self.assertIn("WALK_AWAY_LOCK 0", C.header(C.DEFAULTS))

    def test_nothing_gets_into_the_header_but_what_it_should(self):
        for k, v in (("name", 'A"B'), ("name", "lower"), ("name", "TOOLONGNAME"), ("name", "A\n"), ("tz", 'UTC0"\n#error'), ("tz", "UTC0\n"), ("ota_host", "https://a.example"), ("ota_host", "a.example/x"), ("ota_host", "a.example\n"),
                     ("ota_host", "localhost"), ("walk_away_lock", 1), ("sun", [[1, 2]]), ("sun", [[900, 100]] * 12), ("sun", [[True, 9]] * 12)):
            self.assertIsNotNone(C.check({**C.DEFAULTS, k: v}), (k, v))
        self.assertIsNotNone(C.check({**C.DEFAULTS, "key": "x"}))
        with self.assertRaises(ValueError): C.header({**C.DEFAULTS, "name": 'A"'})

    def test_zone(self):
        self.assertEqual(C.zone("utc"), "UTC0")
        self.assertEqual(C.zone("UTC0"), "UTC0")
        for bad in ("../../etc/passwd", "Nowhere/City", "hello"): self.assertIsNone(C.zone(bad), bad)
        if pathlib.Path("/usr/share/zoneinfo/Europe/Paris").exists(): self.assertTrue(C.zone("Europe/Paris").startswith("CET-1CEST"))

    def test_sun(self):
        north, south, equator = C.sun(50, "UTC0"), C.sun(-50, "UTC0"), C.sun(0, "UTC0")
        self.assertLess(north[5][0], north[11][0]); self.assertGreater(south[5][0], south[11][0])
        self.assertTrue(all(700 < b - a < 740 for a, b in equator)); self.assertEqual(C.sun(50, "CET-1CEST,M3.5.0,M10.5.0/3")[6][0], north[6][0] + 60)
        for lat in (-66, 66): self.assertIsNone(C.check({**C.DEFAULTS, "sun": C.sun(lat, "UTC0")}))

    def test_saved_file_is_private_and_comes_back(self):
        with tempfile.TemporaryDirectory() as d:
            p = pathlib.Path(d, "c/config.json"); C.save(p, C.DEFAULTS); self.assertEqual(p.stat().st_mode & 0o777, 0o600); self.assertEqual(C.load(p), C.DEFAULTS)
            p.write_text('{"name": "bad name"}')
            with self.assertRaises(SystemExit): C.load(p)

    def test_wizard(self):
        answers = iter(["cat7", "Nowhere/City", "UTC0", "45", "n", "-"])
        with mock.patch("builtins.input", lambda *_: next(answers)), contextlib.redirect_stdout(io.StringIO()): got = C.wizard()
        self.assertEqual((got["name"], got["tz"], got["walk_away_lock"], got["ota_host"]), ("CAT7", "UTC0", False, "")); self.assertNotIn("lat", json.dumps(got)); self.assertIsNone(C.check(got))


class Flash(unittest.TestCase):
    def setUp(self):
        t = tempfile.TemporaryDirectory(); self.addCleanup(t.cleanup); d = pathlib.Path(t.name)
        o = argparse.Namespace(work=str(d / "w"), key_dir=str(d / "k"), idf=str(d / "idf"), font=None, pictures_dir=None, defaults=True, new_key=False, accept_font_license=False, dry_run=False, pictures=False, args=[])
        self.w = w = I.Install(o); self.table, self.id, self.sec, self.ran = OURS, FLASH_ID, SAFE, []
        for p, b in ((w.build / "partition_table/partition-table.bin", OURS), (w.build / "bootloader/bootloader.bin", b"b"), (w.build / "ota_data_initial.bin", b"o"), (w.build / "muse-gadget-unsigned.bin", b"u"),
                     (w.signed, b"s"), (w.files, b"f"), (w.faces, b"r"), (w.cats, b"c"), (w.pub, b"p"), (w.pin, b"0" * 64)): p.parent.mkdir(parents=True, exist_ok=True); p.write_bytes(b)
        os.utime(w.build / "muse-gadget-unsigned.bin", (1, 1))
        self.full = d / f".local/share/muse-gadgets/backups/stopwatch-{MAC}.bin"
        self.typed = None
        self.flash_now = KT.flash(KT.signed(KT.image()))   # 手表里现在的样子：默认是没签名的程序
        self.short = self.verify_bad = False; self.resets = 0
        for p in (mock.patch.object(w, "capture", self.capture), mock.patch.object(w, "run", self.run_), mock.patch.object(w, "port", lambda: "/dev/fake"), mock.patch("pathlib.Path.home", lambda: d),
                  mock.patch("sys.stdin", mock.Mock(isatty=lambda: True)), mock.patch("builtins.input", lambda *_: self.typed)): p.start(); self.addCleanup(p.stop)

    def capture(self, words, idf=True):
        words = list(map(str, words)); r = argparse.Namespace(returncode=0, stdout="", stderr="")
        if "flash-id" in words: r.stdout = self.id
        elif "get-security-info" in words: r.stdout = self.sec
        elif "read-flash" in words: pathlib.Path(words[-1]).write_bytes(self.table.ljust(0xC00, b"\xff"))
        elif "chip-id" in words: self.resets += 1
        else: self.fail(words)
        return r

    def run_(self, cmd, **_):
        cmd = list(map(str, cmd)); self.ran.append(cmd)
        if "read-flash" in cmd and hex(1 << 24) in cmd: pathlib.Path(cmd[-1]).write_bytes(b"x" if self.short else self.flash_now)
        if "verify-flash" in cmd and self.verify_bad: raise I.Stop("没成（2）：verify-flash …")
        return 0

    def go(self, typed):
        self.typed = typed
        with contextlib.redirect_stdout(io.StringIO()) as out: self.w.flash()
        return out.getvalue()

    def writes(self): return [c for c in self.ran if "write-flash" in c or "erase-region" in c]

    def stops(self, typed="我有备份，第一次刷入"):
        with self.assertRaises(I.Stop): self.go(typed)
        self.assertEqual(self.writes(), [])

    def test_update_writes_two_parts_after_a_backup(self):
        self.go("刷入"); (c,) = self.writes(); at = [a for a in c if a.startswith("0x")][1:]
        self.assertEqual(at, ["0x1d000", "0x20000"]); self.assertIn("--pin-sha256", c)
        before = [" ".join(x) for x in self.ran[:self.ran.index(c)]]
        self.assertTrue(any("read-flash 0x0 0x1000000" in x for x in before)); self.assertTrue(any("verify-flash 0x0" in x for x in before))

    def test_two_slots_become_one(self):
        row = lambda sub, at, size: b"\xaa\x50\x00" + bytes([sub]) + at.to_bytes(4, "little") + size.to_bytes(4, "little") + b"ota".ljust(20, b"\0")
        self.table = OURS[:32] + row(0x10, 0x20000, 0x600000) + row(0x11, 0x620000, 0x600000); said = self.go("刷入"); (c,) = self.writes()
        self.assertEqual([a for a in c if a.startswith("0x")][1:], ["0x10000", "0x1d000", "0x20000", "0xa20000", "0xc22000"]); self.assertIn("合成一格", said); self.assertIn("都留着", said)
        self.assertEqual(c.count("--allow-extra-bin"), 4)
        self.ran.clear(); self.table = OURS[:32] + row(0x10, 0x20000, 0x600000) + row(0x11, 0x620000, 0x500000)   # 差一点都不算
        self.stops("刷入")

    def test_pictures_only_when_asked(self):
        self.w.o.pictures = True; self.go("刷入"); self.assertIn("0xce2000", self.writes()[0]); self.assertIn("0xa20000", self.writes()[0])

    def test_first_time_from_the_factory(self):
        self.table = b"\xff" * 96; said = self.go("我有备份，第一次刷入"); erase, c = self.writes()
        self.assertEqual(erase[-2:], ["0x11000", "0xc000"]); self.assertEqual([a for a in c if a.startswith("0x")][1:], ["0x0", "0x10000", "0x1d000", "0x20000", "0xa20000", "0xc22000", "0xce2000"]); self.assertIn("没有在原厂手表上实测过", said)

    def test_from_stock_muse_keeps_the_settings(self):
        self.table = MUSE; self.go("我有备份，第一次刷入"); (c,) = self.writes(); self.assertIn("0x10000", c)

    def test_new_pictures_touch_nothing_else(self):
        (self.w.out / "extra.swgf").write_bytes(b"x"); (self.w.out / "idle.bani").write_bytes(b"x"); p = self.w.work / "mine/inputs"; self.w.o.pictures_dir = str(p.parent); p.mkdir(parents=True); (p / "idle.png").write_bytes(b"x")
        def go(words):
            self.typed = words
            with contextlib.redirect_stdout(io.StringIO()): self.w.pictures()
        with self.assertRaises(I.Stop): go("刷入")
        self.assertEqual(self.writes(), []); go("换图"); (c,) = self.writes()
        self.assertEqual([a for a in c if a.startswith("0x")], ["0xa20000", "0xc22000", "0xce2000"]); self.assertEqual(set(self.w.faces.read_bytes() + self.w.cats.read_bytes()), {255})   # 自己的图要露出来，自带的两套就得空着
        packed = lambda: [pathlib.Path(x).name for c in self.ran for x in c if x.endswith(("pack_reel.py", "lvbu", "cats/1", "cats/2", "cats/3", "sw_face_packs.py", "/mine"))]
        self.assertNotIn("pack_reel.py", packed()); (p.parent / "colours.json").write_text("{}"); self.ran.clear(); go("换图"); self.assertEqual(packed(), ["pack_reel.py", "mine"])
        self.w.o.pictures_dir = None; self.ran.clear(); go("换图"); self.assertEqual(packed(), ["pack_reel.py", "lvbu", "1", "2", "3", "sw_face_packs.py"])
        for f in (self.w.faces, self.w.cats): self.assertEqual((f.stat().st_size % 4096, f.read_bytes()[-4096:]), (0, b"\xff" * 4096))   # 上次多放的一套不会又冒出来
        self.w.o.pictures_dir = str(p.parent / "none"); self.ran.clear()
        with self.assertRaises(I.Stop): go("换图")
        self.assertEqual(self.writes(), []); self.w.o.pictures_dir = None
        self.table = b"\xff" * 96; self.ran.clear()
        with self.assertRaises(I.Stop): go("换图")
        self.assertEqual(self.writes(), [])

    def test_name_and_zone_go_to_the_watch(self):
        C.save(self.w.config, {**C.DEFAULTS, "name": "ABC", "tz": "CST-8"})
        with mock.patch("subprocess.run", return_value=argparse.Namespace(returncode=0)) as r, contextlib.redirect_stdout(io.StringIO()): self.w.me()
        sent = json.loads(r.call_args.kwargs["input"]); self.assertEqual((sent["name"], sent["tz"], len(sent["sun"])), ("ABC", "CST-8", 12)); self.assertEqual(r.call_args.args[0][-1], "me")

    def test_wrong_words_write_nothing(self): self.stops("y")
    def test_update_words_are_not_enough_the_first_time(self): self.table = MUSE; self.stops("刷入")
    def test_another_chip(self): self.id = FLASH_ID.replace("ESP32-S3", "ESP32-C6"); self.stops()
    def test_another_size(self): self.id = FLASH_ID.replace("16MB", "8MB"); self.stops()
    def test_secure_boot_on(self): self.sec = SAFE.replace("Secure Boot: Disabled", "Secure Boot: Enabled"); self.stops()
    def test_encryption_unreadable(self): self.sec = "Secure Boot: Disabled\n"; self.stops()
    def test_short_backup(self): self.short = True; self.stops("刷入")
    def test_backup_that_does_not_match_the_chip(self): self.verify_bad = True; self.stops("刷入")

    def test_every_flash_takes_a_fresh_backup(self):
        self.go("刷入"); self.go("刷入")
        backups = sorted((self.full.parent).glob(f"stopwatch-*-{MAC}.bin"))
        self.assertGreaterEqual(len([c for c in self.ran if "read-flash" in c and hex(1 << 24) in c]), 2)
        self.assertTrue(backups and all((b.parent / (b.name + ".sha256")).exists() for b in backups))
        self.assertEqual(backups[0].stat().st_mode & 0o777, 0o600)

    def asked(self, *_): self.fail("不该请人打字确认")

    def test_watch_signed_with_another_key_stops_before_anything(self):
        self.flash_now = KT.flash(KT.signed(KT.image(), KT.N_B))
        with mock.patch("builtins.input", self.asked), contextlib.redirect_stdout(io.StringIO()):
            with self.assertRaises(I.Stop) as e: self.w.flash()
        self.assertEqual(self.writes(), []); self.assertEqual(self.resets, 1)
        for must in ("另一把钥匙", "different key", KT.PIN_B, "保持现状", "Keep it as it is"): self.assertIn(must, str(e.exception))

    def test_unreadable_key_stops_too(self):
        self.flash_now = KT.flash(KT.signed(KT.image(), KT.N_A, crc_ok=False)); self.w.pin.write_text(KT.PIN_A)
        with mock.patch("builtins.input", self.asked), contextlib.redirect_stdout(io.StringIO()):
            with self.assertRaises(I.Stop): self.w.flash()
        self.assertEqual(self.writes(), [])

    def test_watch_with_this_key_goes_on(self):
        self.flash_now = KT.flash(KT.signed(KT.image(), KT.N_A)); self.w.pin.write_text(KT.PIN_A + "\n")
        said = self.go("刷入"); self.assertEqual(len(self.writes()), 1); self.assertIn("same-key", said); self.assertEqual(self.resets, 0)

    def test_blank_watch_goes_on(self):
        self.flash_now = b"\xff" * (1 << 24); self.table = b"\xff" * 96; self.go("我有备份，第一次刷入"); self.assertEqual(len(self.writes()), 2)
    def test_built_again_but_not_signed(self): os.utime(self.w.signed, (0, 0)); self.stops("刷入")
    def test_no_terminal(self):
        with mock.patch("sys.stdin", mock.Mock(isatty=lambda: False)): self.stops("刷入")

    def test_restore_takes_only_this_watch(self):
        other = self.full.with_name("stopwatch-02005e00ffff.bin"); other.parent.mkdir(parents=True)
        for p in (other, self.full):
            with open(p, "wb") as f: f.truncate(1 << 24)
        self.typed = "恢复备份"; self.w.o.args = [str(other)]
        with contextlib.redirect_stdout(io.StringIO()):
            with self.assertRaises(I.Stop): self.w.restore()
            self.assertEqual(self.writes(), []); self.w.o.args = [str(self.full)]; self.w.restore()
        self.assertEqual(len(self.writes()), 1)
        w = self.ran.index(self.writes()[0]); self.assertTrue(any("read-flash" in c and hex(1 << 24) in c for c in self.ran[:w]))   # 写回前先存一份现在的

    def test_places_that_lose_keys_are_refused(self):
        for work, key in ((self.w.work, self.w.work / "k"), (pathlib.Path.home(), self.w.keys), (I.ROOT / "x", self.w.keys), (self.w.work, I.ROOT / "k"), (self.w.work.parent / "中文", self.w.keys)):
            self.w.work, self.w.keys = pathlib.Path(work), pathlib.Path(key)
            with contextlib.redirect_stdout(io.StringIO()), self.assertRaises(I.Stop): self.w.check()

    def give_token(self, text, reply):
        """伪终端扮手表：收一行，回一句。返回（手表收到的，屏幕上的）。"""
        watch, port = pty.openpty(); tty.setraw(port); name, got = os.ttyname(port), []
        def answer():
            line = b""
            while not line.endswith(b"\n"):
                try: more = os.read(watch, 256)
                except OSError: more = b""
                if not more: return   # 那头关了：什么都没收到
                line += more
            got.append(line); os.write(watch, b"I (12) wifi: up\r\n" + reply + b"\r\n")
        t = threading.Thread(target=answer, daemon=True); t.start(); out = io.StringIO(); self.w.esp = I.ROOT / "overlay/esp32"
        try:
            with mock.patch.object(self.w, "port", lambda: name), mock.patch("getpass.getpass", lambda *_: text), contextlib.redirect_stdout(out): self.w.token()
        finally: os.close(port); t.join(5); os.close(watch); got.append(out.getvalue())
        return got

    def test_token_reaches_the_watch_and_is_not_shown(self):
        line, shown = self.give_token("mgst_example-1", b"@sdk_token ok")
        self.assertEqual(line, b">sdk_token=mgst_example-1\n"); self.assertNotIn("example-1", shown); self.assertIn("写进去了", shown)
    def test_token_refused(self):
        for text, reply in (("mgst_example", b"@sdk_token error invalid"), ("mgst_example", b"@sdk_token error storage"), ("wrong\n>x", b"")):
            with self.assertRaises(I.Stop): self.give_token(text, reply)


if __name__ == "__main__": unittest.main()
