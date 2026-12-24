#!/usr/bin/env python3
"""换 AI 通道的测试：全用本机的假厂商，不联网，不要钥匙。"""
import io, json, pathlib, shutil, socket, sys, threading, unittest, wave
from http.server import BaseHTTPRequestHandler, HTTPServer
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import voice as V

def wav(n=240, rate=24000):
    b = io.BytesIO()
    with wave.open(b, "wb") as w: w.setnchannels(1); w.setsampwidth(2); w.setframerate(rate); w.writeframes(b"\1\0" * n)
    return b.getvalue()

class Fake(BaseHTTPRequestHandler):
    seen, fail, reply = [], {}, "他是蜀汉丞相。"
    def log_message(self, *a): pass
    def out(self, code, body):
        body = body if isinstance(body, bytes) else json.dumps(body).encode()
        self.send_response(code); self.send_header("Content-Length", str(len(body)))
        if code == 302: self.send_header("Location", self.headers["Host"] and "http://127.0.0.1:1/steal")
        self.end_headers(); self.wfile.write(body)
    def do_GET(self): Fake.seen.append((self.path, self.headers.get("Authorization"), b"")); self.out(200, wav())
    def do_POST(self):
        b = self.rfile.read(int(self.headers["Content-Length"])); Fake.seen.append((self.path, self.headers.get("Authorization"), b))
        for end, (code, body) in Fake.fail.items():
            if self.path.endswith(end): return self.out(code, body)
        if self.path.endswith("/transcriptions"): return self.out(200, {"text": " 诸葛亮是谁 "})
        if self.path.endswith("/speech"): return self.out(200, wav())
        if self.path.endswith("/generation"): return self.out(200, {"output": {"audio": {"data": "", "url": f"http://{self.headers['Host']}/a.wav"}}})
        asr = json.loads(b)["model"] == "qwen3-asr-flash"
        self.out(200, {"choices": [{"message": {"content": "诸葛亮是谁" if asr else Fake.reply}}]})

class Voice(unittest.TestCase):
    @classmethod
    def setUpClass(c):
        c.s = HTTPServer(("127.0.0.1", 0), Fake); threading.Thread(target=c.s.serve_forever, daemon=True).start(); c.u = f"http://127.0.0.1:{c.s.server_address[1]}"
    @classmethod
    def tearDownClass(c): c.s.shutdown(); c.s.server_close()
    def setUp(self): Fake.seen, Fake.fail, Fake.reply = [], {}, "他是蜀汉丞相。"
    def p(self, n): return {**V.PROVIDERS[n], "chat": self.u, "base": self.u}
    def test_both_full_rounds(self):
        for n in ("智谱", "百炼"):
            heard, said, sound, took, bad = V.talk(self.p(n), "k1", self.p(n), "k1", self.p(n), "k1", wav())
            self.assertEqual((heard, said, list(took)), ("诸葛亮是谁", "他是蜀汉丞相。", ["听", "想", "说"])); self.assertEqual(wave.open(io.BytesIO(sound)).getnframes(), 240)
    def test_each_key_goes_only_to_its_own_vendor(self):
        V.talk(self.p("智谱"), "voice-key", self.p("deepseek"), "llm-key", self.p("智谱"), "voice-key", wav())
        self.assertEqual([(p.rsplit("/", 1)[1], a) for p, a, _ in Fake.seen], [("transcriptions", "Bearer voice-key"), ("completions", "Bearer llm-key"), ("speech", "Bearer voice-key")])
    def test_audio_download_carries_no_key(self):
        V.speak(self.p("百炼"), "k", "好"); self.assertEqual(Fake.seen[-1][:2], ("/a.wav", None))
    def test_audio_is_really_sent(self):
        V.hear(self.p("智谱"), "k", wav()); self.assertIn(wav(), Fake.seen[-1][2])
        V.hear(self.p("百炼"), "k", wav()); self.assertIn(b"data:audio/wav;base64,", Fake.seen[-1][2])
    def test_long_reply_is_cut_and_joined(self):
        text = "一二三四五六七八九。" * 120; parts = V.pieces(text); self.assertEqual("".join(parts), text); self.assertTrue(all(len(x) <= V.LIMIT for x in parts))
        self.assertEqual(wave.open(io.BytesIO(V.speak(self.p("智谱"), "k", text))).getnframes(), 240 * len(parts)); self.assertEqual("".join(V.pieces("长" * 1201)), "长" * 1201)
    def test_errors_in_plain_words(self):
        for status, body, words in ((401, {"error": {"code": "1000"}}, "钥匙不对"), (429, {"error": {"code": "1113"}}, "没余额"), (429, {"error": {"code": "1302"}}, "太频繁"), (400, {"error": {"code": "1211"}}, "没有这个模型"),
                                    (400, {"code": "Arrearage"}, "没余额"), (429, {"code": "Throttling.AllocationQuota"}, "额度用完"), (429, {"code": "Throttling.RateQuota"}, "太频繁"), (402, b"", "没余额"), (403, {"code": "AccessDenied.Unpurchased"}, "没开通"), (503, b"<html>", "厂商那边")):
            Fake.fail = {"/transcriptions": (status, body)}
            with self.assertRaises(V.Trouble) as e: V.talk(*[self.p("智谱"), "SECRET"] * 3, wav())
            self.assertIn("听：" , str(e.exception)); self.assertIn(words, str(e.exception)); self.assertNotIn("SECRET", str(e.exception))
    def test_stops_at_the_failed_step(self):
        Fake.fail = {"/completions": (500, b"")}
        with self.assertRaisesRegex(V.Trouble, "^想："): V.talk(*[self.p("智谱"), "k"] * 3, wav())
        self.assertFalse([1 for p, _, _ in Fake.seen if p.endswith("/speech")])
    def test_odd_answers(self):
        for end, body in (("/transcriptions", {"text": ""}), ("/transcriptions", {"x": 1}), ("/transcriptions", b"[]"), ("/completions", {"choices": []}), ("/completions", {"choices": [{"message": {"content": None}}]})):
            Fake.fail = {end: (200, body)}
            with self.assertRaises(V.Trouble): V.talk(*[self.p("智谱"), "k"] * 3, wav())
    def test_no_redirect_no_plain_http_no_network(self):
        Fake.fail = {"/transcriptions": (302, b"")}
        with self.assertRaises(V.Trouble): V.hear(self.p("智谱"), "k", wav())
        with self.assertRaisesRegex(V.Trouble, "https"): V.call("http://example.com/", "k", {})
        with self.assertRaisesRegex(V.Trouble, "连不上"): V.call("http://127.0.0.1:1/", "k", {})
    def test_model_must_be_named(self):
        with self.assertRaisesRegex(V.Trouble, "--model"): V.think(self.p("火山方舟"), "k", "好")

    def test_voice_failure_keeps_the_words(self):
        for body in ((429, {"error": {"code": "1113"}}), (200, b"not a wav")):
            Fake.fail = {"/speech": body}; heard, said, sound, took, bad = V.talk(*[self.p("智谱"), "k"] * 3, wav())
            self.assertEqual((said, sound), (Fake.reply, None)); self.assertTrue(bad.startswith("说："))
        self.assertNotIn("1113", bad)
    def test_parts_are_judged_alone(self):
        Fake.fail = {"/speech": (429, {"error": {"code": "1113"}})}; p = self.p("智谱")
        r = V.check([("说", lambda: V.speak(p, "k", "好")), ("听", lambda: V.hear(p, "k", wav())), ("想", lambda: V.think(p, "k", "好"))])
        self.assertEqual([x[:2] for x in r], [("说", False), ("听", True), ("想", True)]); self.assertIn("1113", r[0][2]); self.assertIn("429", r[0][2])
    def test_thinking_is_off_for_zhipu_only(self):
        for n, model, off in (("智谱", "", True), ("智谱", "glm-5.3-flash", True), ("deepseek", "", False)):
            V.think(self.p(n), "k", "好", model); b = json.loads(Fake.seen[-1][2]); self.assertEqual(b.get("thinking") == {"type": "disabled"} and b.get("max_tokens") == 1024, off)
    def test_slow_is_not_called_offline(self):
        s = socket.socket(); s.bind(("127.0.0.1", 0)); s.listen(1)
        with self.assertRaisesRegex(V.Trouble, "等太久"): V.call(f"http://127.0.0.1:{s.getsockname()[1]}/", "k", {}, timeout=.2)
        s.close()
    @unittest.skipUnless(shutil.which("say"), "要 Mac")
    def test_local_voice_needs_no_network(self):
        with wave.open(io.BytesIO(V.speak(V.PROVIDERS["本机"], None, "-o 你好 [[rate 1]]"))) as w: self.assertEqual(w.getparams()[:3], (1, 2, 24000)); self.assertGreater(w.getnframes(), 6000)
        self.assertEqual(Fake.seen, [])

if __name__ == "__main__": unittest.main()
