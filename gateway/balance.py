#!/usr/bin/env python3
"""额度页的数：钥匙放进来，能查余额的厂商自己读出来。只用 Python 自带的库。

  python3 gateway/gateway.py key 目录 deepseek     放一把钥匙，额度页就多一行
  python3 gateway/balance.py 目录                  现在就查一遍，把手表会看到的打出来

地址和字段按 2026-12-13 的官方文档写，都还没用真钥匙试过。只查余额，不发起对话，不花额度。
文档里没找到查余额接口的厂商（比如智谱），显示一横和“查不了余额”，不编数字。
别的厂商在 config.json 里加 balance，写它自己的查询地址，见 docs/05。"""
import json, math, pathlib, sys, threading, time
import voice

EVERY, WAIT, ROWS = 300, 1.5, 4   # 多少秒查一次；手表来问时最多等多久；手表只有四行
SIGN = {"CNY": "¥", "USD": "$", "EUR": "€"}
WHY = {"key": "钥匙不对", "money": "没余额", "offline": "电脑连不上它", "busy": "太忙，等会儿再读", "slow": "它没回音"}


def number(v):
    """钱有的写成字，有的写成数。读不懂就算不知道；欠着就是 0。"""
    try: v = float(v)
    except (TypeError, ValueError): return None
    return max(0.0, v) if math.isfinite(v) else None


def deepseek(get):
    rows = get("https://api.deepseek.com/user/balance", "balance_infos")
    best = max(rows, key=lambda r: number(r["total_balance"]) or 0)   # 人民币、美元可能各有一份
    return {"left": best["total_balance"], "money": SIGN.get(best["currency"], "")}


def openrouter(get):
    k = get("https://openrouter.ai/api/v1/key", "data")
    if k.get("limit") is not None: return {"left": k["limit_remaining"], "total": k["limit"], "money": "$"}
    try: c = get("https://openrouter.ai/api/v1/credits", "data")   # 只有管理钥匙能看
    except voice.Trouble: return {"note": "没设上限"}
    return {"left": c["total_credits"] - c["total_usage"], "total": c["total_credits"], "money": "$"}


SOURCES = {
    "deepseek": ("DeepSeek", deepseek),
    "kimi": ("Kimi", lambda get: {"left": get("https://api.moonshot.cn/v1/users/me/balance", "data", "available_balance"), "money": "¥"}),
    "openrouter": ("OpenRouter", openrouter),
    "硅基流动": ("硅基流动", lambda get: {"left": get("https://api.siliconflow.cn/v1/user/info", "data", "totalBalance")}),   # 文档没写币种，不猜
}


def own(c):
    """自己写的一家：{"name", "url", "left": [路径], "total": [路径], "money"}。"""
    def read(get):
        r = {"left": get(c["url"], *c["left"]), "money": c.get("money", "")}
        return {**r, "total": get(c["url"], *c["total"])} if c.get("total") else r
    return c["name"], read


def check(rows):
    for c in rows:
        path = lambda p: isinstance(p, list) and p and all(isinstance(x, (str, int)) for x in p)
        if not (isinstance(c, dict) and isinstance(c.get("name"), str) and c["name"] and str(c.get("url", "")).startswith("https://") and path(c.get("left")) and (not c.get("total") or path(c["total"])) and c.get("money", "") in ("", *SIGN.values())):
            raise SystemExit("config.json 的 balance 每一项要有 name、https 开头的 url、left（一串字段名），money 只能是 ¥、$、€ 或不写。")
        if c["name"] in SOURCES or c["name"] in voice.PROVIDERS: raise SystemExit(f"“{c['name']}”这个名字已经有了，换一个。")
    return {c["name"]: own(c) for c in rows}


class Balance:
    def __init__(self, cfg, keys, clock=time.time, call=voice.call):
        self.file, self.keys, self.clock, self.call = cfg.get("quota_file"), keys, clock, call
        self.sources = {**SOURCES, **check(cfg.get("balance", []))}
        self.good, self.now, self.at, self.lock, self.running = {}, [], -EVERY, threading.Lock(), None

    def one(self, n, key):
        if n not in self.sources: return {"name": n, "note": "查不了余额"}
        name, read = self.sources[n]
        try:
            r = read(lambda url, *path: voice.dig(self.call(url, key, timeout=10), *path))
            for k in ("left", "total"):
                if k in r: r[k] = number(r[k])
            if r.get("left") is None and not r.get("note"): raise voice.Trouble("余额那一格读不懂，可能改了接口")
            row = {"name": name, "at": int(self.clock()), **r}
            self.good[n] = (key, row); return row
        except (voice.Trouble, KeyError, IndexError, TypeError, ValueError, AttributeError) as e:
            code = getattr(e, "code", "other")
            print(time.strftime("%H:%M:%S"), f"额度（{name}）没读到：" + (str(e) if isinstance(e, voice.Trouble) else "回包看不懂，可能改了接口"), flush=True)
            old = self.good.get(n)   # 换了钥匙，旧账号的数就不算了；钥匙不对，旧数也别再留着
            return old[1] if old and old[0] == key and code != "key" else {"name": name, "note": WHY.get(code, "读不到")}

    def refresh(self):
        try:
            keys = {n: k for n, k in self.keys().items() if k}
            order = sorted(keys, key=lambda n: n not in self.sources)   # 查得到的排前面
            self.now = [self.one(n, keys[n]) for n in order[:ROWS]]
        except (OSError, ValueError, SystemExit) as e: print(time.strftime("%H:%M:%S"), f"额度：钥匙文件读不了（{type(e).__name__}）", flush=True)
        finally: self.at = self.clock()

    def typed(self):
        """quota_file 里手填的，排在最后。"""
        try: rows = json.loads(pathlib.Path(self.file).read_text())["rows"]
        except (OSError, ValueError, KeyError, TypeError): return []
        return [r for r in rows if isinstance(r, dict)] if isinstance(rows, list) else []

    def answer(self):
        with self.lock:
            if self.clock() - self.at >= EVERY and not (self.running and self.running.is_alive()):
                self.running = threading.Thread(target=self.refresh, daemon=True); self.running.start()
            t = self.running
        if t: t.join(WAIT)   # 来得及就给新的；来不及先给旧的，手表一分钟后还会来问
        return {"v": 1, "rows": [*self.now, *self.typed()][:ROWS]}


def main(argv):
    import gateway, os
    if len(argv) != 1: raise SystemExit(__doc__)
    d = pathlib.Path(argv[0]).expanduser().resolve(); os.chdir(d)
    b = Balance(json.loads((d / "config.json").read_text()), lambda: gateway.ai_keys(d)); b.refresh(); b.at = b.clock()
    rows = b.answer()["rows"]
    for r in rows: print(r.get("name") or r.get("id"), "：", f"{r.get('money', '')}{r['left']:.2f}" if isinstance(r.get("left"), (int, float)) else f"用了 {r['used']}%" if "used" in r else "—", r.get("note", ""))
    if not rows: print("还没有钥匙。先运行 gateway.py key 目录 厂商")


if __name__ == "__main__": main(sys.argv[1:])
