#!/usr/bin/env python3
"""python3 gateway/test_gateway.py。假的 Home Assistant，真的 HTTP；屏幕上那句话由手表自己的 C 代码来说。"""
import hashlib, hmac, http.client, json, pathlib, re, shutil, stat, subprocess, sys, tempfile, threading, time, unittest
from unittest import mock
HERE = pathlib.Path(__file__).resolve().parent; sys.path.insert(0, str(HERE)); sys.dont_write_bytecode = True
import gateway as g
KEY = b"k" * 64; NOON, MIDNIGHT = 1790000000 // 86400 * 86400 + 43200, 1790000000 // 86400 * 86400 + 1800   # UTC
C = HERE.parent / "overlay/esp32/components/muse/stopwatch_ha.c"
M, A, B, N = "switch.m", "light.a", "light.b", "light.n"


class FakeHA:
    def __init__(self, **kw): self.s = {M: False, A: False, B: False, N: False}; self.calls = []; self.fail = False; self.stuck = False; self.slow = 0
    def states(self, names, timeout): time.sleep(self.slow); return {n: self.s[n] for n in names if n in self.s}
    def switch(self, names, on, timeout):
        self.calls.append((sorted(names), on))
        if self.fail: raise OSError("timeout")
        if not self.stuck: self.s.update({n: on for n in names})


class T(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.mkdtemp(); cls.exe = None
        if shutil.which("cc") and C.exists():
            t = C.read_text(); body = t[t.index("static const char *skip_json_space"):t.index("/* Everything decidable")]
            body = re.sub(r"static const char \*gesture_name\(.*?\n}\n", "", body, flags=re.S)
            pathlib.Path(cls.tmp, "h.c").write_text("#include <stdio.h>\n#include <stdlib.h>\n#include <string.h>\n#include <stdbool.h>\n" + body + "int main(int c,char**v){(void)c;puts((v[1][0]=='t'?toggle_hint:gesture_hint)(atoi(v[2]),v[3]));}")
            subprocess.run(["cc", "-o", cls.tmp + "/h", cls.tmp + "/h.c"], check=True); cls.exe = cls.tmp + "/h"
    @classmethod
    def tearDownClass(cls): shutil.rmtree(cls.tmp)

    def setUp(self): self.make()
    def make(self, now=NOON, **kw):
        cfg = {"timezone": "UTC", "dry_run": False, "guard": False, "quota_file": self.tmp + "/none.json", "lights": {"main": M, "side": [A, B], "night": N, "guarded": []}, **kw}
        self.now = now; self.ha = FakeHA(); self.n = 0
        self.gw = g.Gateway(cfg, KEY, self.ha, lambda: self.now)
        s = g.server(self.gw, "127.0.0.1", 0); threading.Thread(target=s.serve_forever, daemon=True).start()
        self.port = s.server_address[1]; self.addCleanup(s.server_close); self.addCleanup(s.shutdown)

    def ask(self, method, path, body=b"", ts=None, nonce=None, key=KEY, signed=None):
        self.n += 1; ts = str(int(self.now if ts is None else ts)); nonce = nonce or f"{self.n:032x}"
        sig = hmac.new(key, f"{method}\n{path}\n{ts}\n{nonce}\n{hashlib.sha256(body if signed is None else signed).hexdigest()}".encode(), "sha256").hexdigest()
        c = http.client.HTTPConnection("127.0.0.1", self.port, timeout=8); c.request(method, path, body, {"X-Timestamp": ts, "X-Nonce": nonce, "X-Signature": sig})
        r = c.getresponse(); t = r.read().decode(); c.close(); return r.status, t
    def press(self, what="tap", ms=3000, **kw):
        """按一下，返回屏幕上的字。"""
        path, j = ("toggle", {}) if what == "tap" else ("gesture", {"gesture": what})
        self.last = st, t = self.ask("POST", "/v1/home-lights/" + path, json.dumps({"deadline_ms": ms, **j}).encode(), **kw)
        return subprocess.run([self.exe, what[0], str(st), t], capture_output=True, text=True).stdout.strip() if self.exe else self.skipTest("没有 cc")

    def test_identity(self):
        c = "ab" * 16; self.assertIn(hmac.new(KEY, b"stopwatch-gateway-v1\n" + c.encode(), "sha256").hexdigest(), self.ask("GET", "/v1/identity?challenge=" + c)[1])
        self.assertEqual(self.ask("GET", "/v1/identity?challenge=x", key=b"no")[0], 401)
    def test_refuses(self):
        b = b'{"deadline_ms": 3000}'; p = "/v1/home-lights/toggle"
        for kw in ({"key": b"z" * 64}, {"ts": NOON - 61}, {"ts": NOON + 61}, {"nonce": "短".encode().hex()}, {"signed": b"{}"}): self.assertEqual(self.ask("POST", p, b, **kw)[0], 401, kw)
        self.assertEqual(self.ask("POST", p, b, nonce="c" * 32)[0], 200); self.assertEqual(self.ask("POST", p, b, nonce="c" * 32)[0], 401)
        self.assertEqual(len(self.ha.calls), 1)
        for bad in (b"[]", b"{}", b'{"deadline_ms": true}', b'{"deadline_ms": -1}', b"x"): self.assertEqual(self.ask("POST", p, bad)[0], 400, bad)
        self.assertEqual(self.ask("POST", "/v1/home-lights/gesture", b'{"deadline_ms": 3000, "gesture": "tap"}')[0], 400)
        self.assertEqual(self.ask("POST", p, b"x" * 513)[0], 413); self.assertEqual(self.ask("GET", "/nope")[0], 404)
    def test_tap(self):
        self.assertEqual(self.press(), "Lights on"); self.assertEqual(self.ha.calls[-1], (sorted([M, A, B, N]), True))
        self.ha.s[A] = False; self.assertEqual(self.press(), "Lights off"); self.assertEqual(self.ha.calls[-1], (sorted([M, B, N]), False))
    def test_night(self):
        self.make(MIDNIGHT); self.assertEqual(self.press(), "Night light on"); self.assertEqual(self.ha.calls, [([N], True)])
        for w in ("double", "long"): self.assertEqual(self.press(w), "Night: night light only")
        self.assertEqual(len(self.ha.calls), 1)
    def test_double_and_long(self):
        self.assertEqual(self.press("double"), "Main light on"); self.assertEqual(self.press("double"), "Main light already on")
        self.assertEqual(self.press("long"), "Both groups on"); self.assertEqual(self.ha.calls[-1], (sorted([A, B, N]), True)); self.assertEqual(self.press("long"), "Both groups on")
        self.assertEqual(len(self.ha.calls), 2)
    def test_dry_run(self):
        self.make(dry_run=True)
        for w in ("tap", "double", "long"): self.assertEqual(self.press(w), "Lights dry-run")
        self.assertEqual(self.ha.calls, [])
    def test_guard(self):
        l = {"main": M, "side": [A, B], "night": N, "guarded": [M]}; self.make(guard=True, lights=l)
        self.assertEqual(self.press("double"), "Guarded light stays off"); self.press("long"); self.press()
        self.assertFalse(any(M in names and on for names, on in self.ha.calls)); self.assertFalse(self.ha.s[M])
    def test_never_claims(self):
        self.ha.stuck = True; self.assertEqual(self.press("double"), "Lights ?")
        self.ha.fail = True; self.assertEqual(self.press(), "Lights ?"); self.assertEqual(self.last[0], 502)
        self.make(); del self.ha.s[A]; self.assertEqual(self.press("long"), "Lights ?")
        self.make(); self.ha.s = {}; self.assertEqual(self.press(), "Lights failed"); self.assertEqual(self.ha.calls, [])
    def test_no_time_left(self): self.assertEqual(self.press(ms=300), "Lights failed"); self.assertEqual(self.ha.calls, [])
    def test_busy(self):
        self.ha.slow = .5; t = threading.Thread(target=lambda: self.ask("POST", "/v1/home-lights/toggle", b'{"deadline_ms": 3000}', nonce="d" * 32)); t.start(); time.sleep(.2)
        self.assertEqual(self.press(), "Lights busy"); t.join(); self.assertEqual(len(self.ha.calls), 1)
    def test_bad_lights(self):
        for l in ({"main": "lock.door"}, {"main": A}, {"guarded": ["light.else"]}):
            with self.assertRaises(SystemExit): self.make(lights={"main": M, "side": [A, B], "night": N, "guarded": [], **l})
    def test_quota(self):
        self.assertEqual(json.loads(self.ask("GET", "/v1/quota")[1]), {"v": 1, "rows": []})
        f = pathlib.Path(self.tmp, "typed.json"); f.write_text('{"v":1,"rows":[{"name":"我的包月","used":30}]}'); self.make(quota_file=str(f))
        self.assertEqual(json.loads(self.ask("GET", "/v1/quota")[1])["rows"], [{"name": "我的包月", "used": 30}])
    def test_talk(self):
        import test_voice as tv
        from http.server import HTTPServer
        s = HTTPServer(("127.0.0.1", 0), tv.Fake); threading.Thread(target=s.serve_forever, daemon=True).start(); self.addCleanup(s.server_close); self.addCleanup(s.shutdown)
        u = f"http://127.0.0.1:{s.server_address[1]}"; tv.Fake.seen, tv.Fake.fail = [], {}; fake = {n: {**p, "chat": u, "base": u} for n, p in g.voice.PROVIDERS.items() if n != "本机"}
        self.assertEqual(self.ask("POST", "/v1/talk", tv.wav())[0], 404)   # 没配 AI
        self.gw.talk = g.Talk({"speak": "百炼", "think": "deepseek"}, {"智谱": "K1", "百炼": "K2", "deepseek": "K3"}, fake, lambda: self.now)
        st, t = self.ask("POST", "/v1/talk", tv.wav()); j = json.loads(t); self.assertEqual((st, j["heard"], j["reply"]), (200, "诸葛亮是谁", tv.Fake.reply))
        self.assertEqual([a for _, a, _ in tv.Fake.seen], ["Bearer K1", "Bearer K3"])
        c = http.client.HTTPConnection("127.0.0.1", self.port, timeout=8); p = f"/v1/talk/{j['id']}/audio"; ts, n = str(NOON), "e" * 32
        c.request("GET", p, headers={"X-Timestamp": ts, "X-Nonce": n, "X-Signature": hmac.new(KEY, f"GET\n{p}\n{ts}\n{n}\n{hashlib.sha256(b'').hexdigest()}".encode(), "sha256").hexdigest()})
        r = c.getresponse(); self.assertEqual((r.status, r.getheader("Content-Type"), r.read()[:4]), (200, "audio/wav", b"RIFF")); c.close()
        self.ask("POST", "/v1/talk", tv.wav()); self.assertEqual(len(json.loads(tv.Fake.seen[-1][2])["messages"]), 4)   # 记得上一轮
        self.now += 601; self.ask("POST", "/v1/talk", tv.wav()); self.assertEqual(len(json.loads(tv.Fake.seen[-1][2])["messages"]), 2)
        self.assertEqual(self.ask("GET", p)[0], 404); self.assertEqual(self.ask("POST", "/v1/talk", b"nope")[0], 400)
        self.assertEqual(self.ask("POST", "/v1/talk", tv.wav(), key=b"z" * 64)[0], 401)
        tv.Fake.fail = {"/completions": (429, {"error": {"code": "1113"}})}; st, t = self.ask("POST", "/v1/talk", tv.wav()); j = json.loads(t)
        self.assertEqual((st, j["part"], j["code"], j["heard"]), (502, "think", "money", "诸葛亮是谁")); self.assertIn("1113", j["message"])
        for ai in ({"hear": "deepseek"}, {"hear": "本机"}, {"think": "本机"}, {"think": "百炼"}):
            with self.assertRaises(SystemExit): g.Talk(ai, {"智谱": "k", "deepseek": "k"})
    def test_key(self):
        d = pathlib.Path(self.tmp, "ai"); d.mkdir()
        with mock.patch("builtins.print") as p:
            for n, k in (("智谱", "SECRET1"), ("deepseek", "SECRET2")):
                with mock.patch("getpass.getpass", return_value=k): g.main(["key", str(d), n])
        f = d / "ai-keys.json"; self.assertEqual(json.loads(f.read_text()), {"智谱": "SECRET1", "deepseek": "SECRET2"}); self.assertEqual(stat.S_IMODE(f.stat().st_mode), 0o600); self.assertNotIn("SECRET", str(p.mock_calls))
        for n in ("本机", "没听过的"):
            with self.assertRaises(SystemExit): g.main(["key", str(d), n])
        (d / "config.json").write_text('{"balance": [{"name": "某家", "url": "https://a.example/b", "left": ["x"]}]}')
        with mock.patch("builtins.print"), mock.patch("getpass.getpass", return_value="K3"):
            for n in ("kimi", "某家"): g.main(["key", str(d), n])
        self.assertEqual(list(g.ai_keys(d)), ["智谱", "deepseek", "kimi", "某家"])
    def test_init(self):
        d = pathlib.Path(self.tmp, "gw")
        with mock.patch("builtins.print") as p: g.main(["init", str(d)]); k = (d / "device.key").read_text(); g.main(["init", str(d)])
        self.assertEqual(k, (d / "device.key").read_text()); self.assertNotIn(k.strip(), str(p.mock_calls))
        for f in ("device.key", "ha.token"): self.assertEqual(stat.S_IMODE((d / f).stat().st_mode), 0o600)
        with self.assertRaises(SystemExit): g.main(["run", str(d)])   # 令牌还空着
        (d / "ha.token").write_text("x"); (d / "ha.token").chmod(0o644)
        with self.assertRaises(SystemExit): g.main(["run", str(d)])


if __name__ == "__main__": unittest.main()
