#!/usr/bin/env python3
"""额度页那些数的测试：假厂商，不联网，不要钥匙。回包的样子照官方文档。"""
import json, pathlib, sys, tempfile, threading, time, unittest
from unittest import mock
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import balance as B, voice as V

DOCS = {"https://api.deepseek.com/user/balance": {"is_available": True, "balance_infos": [{"currency": "USD", "total_balance": "0.00"}, {"currency": "CNY", "total_balance": "110.00", "granted_balance": "10.00", "topped_up_balance": "100.00"}]},
        "https://api.moonshot.cn/v1/users/me/balance": {"code": 0, "data": {"available_balance": 49.58894, "voucher_balance": 46.58893, "cash_balance": 3.00001}, "scode": "0x0", "status": True},
        "https://openrouter.ai/api/v1/key": {"data": {"limit": 500, "limit_remaining": 406.5, "usage": 420.0}},
        "https://openrouter.ai/api/v1/credits": {"data": {"total_credits": 100.5, "total_usage": 25.75}},
        "https://api.siliconflow.cn/v1/user/info": {"code": 20000, "data": {"balance": "0.88", "chargeBalance": "88.00", "totalBalance": "88.88"}}}


class Money(unittest.TestCase):
    def setUp(self):
        self.now, self.seen, self.say, self.keys = 1786017600, [], dict(DOCS), {}
        p = mock.patch("builtins.print"); self.printed = p.start(); self.addCleanup(p.stop)
    def call(self, url, key=None, timeout=0):
        self.seen.append((url, key)); r = self.say[url]
        if isinstance(r, Exception): raise r
        return r if isinstance(r, bytes) else json.dumps(r).encode()
    def b(self, **cfg): return B.Balance({"quota_file": "/none", **cfg}, lambda: self.keys, lambda: self.now, self.call)
    def rows(self, b): return [{k: v for k, v in r.items() if k != "at"} for r in b.answer()["rows"]]

    def test_a_key_is_enough(self):
        self.keys = {"deepseek": "K1", "kimi": "K2", "openrouter": "K3", "硅基流动": "K4"}
        self.assertEqual(self.rows(self.b()), [{"name": "DeepSeek", "left": 110.0, "money": "¥"}, {"name": "Kimi", "left": 49.58894, "money": "¥"},
                                               {"name": "OpenRouter", "left": 406.5, "total": 500.0, "money": "$"}, {"name": "硅基流动", "left": 88.88}])
        self.assertEqual([k for _, k in self.seen], ["K1", "K2", "K3", "K4"])   # 各家的钥匙只给各家
    def test_no_key_no_row(self): self.assertEqual(self.rows(self.b()), []); self.assertEqual(self.seen, [])
    def test_no_interface_is_said(self):
        self.keys = {"智谱": "K", "kimi": "K"}; self.assertEqual([(r["name"], r.get("note")) for r in self.rows(self.b())], [("Kimi", None), ("智谱", "查不了余额")])
    def test_openrouter_without_a_cap(self):
        self.keys = {"openrouter": "K"}; self.say["https://openrouter.ai/api/v1/key"] = {"data": {"limit": None, "limit_remaining": None}}
        self.assertEqual(self.rows(self.b())[0]["left"], 74.75)
        self.say["https://openrouter.ai/api/v1/credits"] = V.Trouble("要管理钥匙", "model"); self.assertEqual(self.rows(self.b()), [{"name": "OpenRouter", "note": "没设上限"}])
    def test_own_source(self):
        self.say["https://a.example/me"] = {"d": [{"left": "7.5", "all": 10}]}; self.keys = {"某家": "K"}
        self.assertEqual(self.rows(self.b(balance=[{"name": "某家", "url": "https://a.example/me", "left": ["d", 0, "left"], "total": ["d", 0, "all"], "money": "$"}])), [{"name": "某家", "left": 7.5, "total": 10.0, "money": "$"}])
        for bad in ({}, {"url": "http://a.example/me"}, {"left": "d"}, {"name": "kimi"}, {"money": "HK$"}):
            with self.assertRaises(SystemExit): self.b(balance=[{"name": "某家", "url": "https://a.example/me", "left": ["d"], **bad} if bad else {}])
    def test_failures(self):
        self.keys = {"kimi": "SECRET"}; u = "https://api.moonshot.cn/v1/users/me/balance"; b = self.b(); self.assertEqual(self.rows(b)[0]["left"], 49.58894); first = b.answer()["rows"][0]["at"]
        for e, words in ((V.Trouble("x", "slow"), None), (V.Trouble("x", "key"), "钥匙不对")):
            self.now += 301; self.say[u] = e; r = b.answer()["rows"][0]
            self.assertEqual((r.get("at"), r.get("note")), (first, None) if not words else (None, words))   # 没读到就留旧数和旧时间
        for body in (b"<html>", {"data": None}, {"data": {}}, [], {"data": {"available_balance": "abc"}}, {"data": {"available_balance": float("nan")}}):
            self.say[u] = body; self.assertEqual(self.rows(self.b()), [{"name": "Kimi", "note": "读不到"}], body)
        self.say[u] = {"data": {"available_balance": -3}}; self.assertEqual(self.rows(self.b())[0]["left"], 0)
        self.assertNotIn("SECRET", str(self.printed.mock_calls))
    def test_a_new_key_forgets_the_old_account(self):
        self.keys = {"kimi": "K1"}; b = self.b(); b.answer(); self.keys = {"kimi": "K2"}; self.now += 301
        self.say["https://api.moonshot.cn/v1/users/me/balance"] = V.Trouble("x", "offline"); self.assertEqual(self.rows(b), [{"name": "Kimi", "note": "电脑连不上它"}])
    def test_asks_at_most_every_five_minutes(self):
        self.keys = {"kimi": "K"}; b = self.b()
        for _ in range(9): b.answer(); self.now += 30
        self.assertEqual(len(self.seen), 1); self.now += 60; b.answer(); self.assertEqual(len(self.seen), 2)
    def test_slow_vendor_does_not_hold_the_watch(self):
        self.keys = {"kimi": "K"}; go = threading.Event(); real = self.call
        def slow(*a, **k): go.wait(5); return real(*a, **k)
        b = B.Balance({}, lambda: self.keys, lambda: self.now, slow); t = time.time(); self.assertEqual(b.answer()["rows"], []); self.assertLess(time.time() - t, 3)
        go.set(); b.running.join(); self.assertEqual(b.answer()["rows"][0]["left"], 49.58894)
    def test_fits_the_watch(self):
        with tempfile.TemporaryDirectory() as d:
            f = pathlib.Path(d, "q.json"); f.write_text(json.dumps({"v": 1, "rows": [{"name": "一二三四五六七八九", "left": 12345.67, "total": 99999, "used": 33.3, "week": 44.4, "reset": 1786017600, "at": 1786017600, "money": "¥"}] * 6}))
            rows = self.b(quota_file=str(f)).answer(); self.assertEqual(len(rows["rows"]), 4); self.assertLess(len(json.dumps(rows)), 1023)   # 手表一次只收这么长
            for bad in ("", "[]", "{}", '{"rows": 5}', '{"rows": [1]}'): f.write_text(bad); self.assertEqual(self.b(quota_file=str(f)).answer()["rows"], [])


if __name__ == "__main__": unittest.main()
