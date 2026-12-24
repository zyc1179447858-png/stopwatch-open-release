#!/usr/bin/env python3
"""手表和 Home Assistant 之间的小网关（示例）。只用 Python 自带的库。

  python3 gateway/gateway.py init 目录     建配置和一把设备钥匙（钥匙不显示）
  python3 gateway/gateway.py key 目录 智谱  存一把 AI 厂商的钥匙（不显示，只存在那个目录里）。能查余额的，额度页会自己多一行
  python3 gateway/gateway.py run 目录      跑起来

默认是演练模式：只说会动哪些灯，不真动。看清楚日志以后，再把 dry_run 改成 false。
只放在家里的局域网，不要开到公网上。协议和 stopwatch_ha.h 写的一样：
  GET  /v1/identity?challenge=…      证明自己认识设备钥匙
  POST /v1/home-lights/toggle        单击
  POST /v1/home-lights/gesture       双击、长按
  GET  /v1/quota                     额度页要的 JSON：有钥匙的厂商的余额，加 quota_file 里手填的
  POST /v1/talk                      录音（WAV）换文字：{"id", "heard", "reply"}。试验
  GET  /v1/talk/<id>/audio           把那句回答念出来，WAV"""
import concurrent.futures, datetime, getpass, hashlib, hmac, json, os, pathlib, re, secrets, shutil, sys, threading, time, urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from zoneinfo import ZoneInfo
HERE = pathlib.Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parent / "overlay/esp32/tools")]
import balance, voice
import sw_lights_rules as rules   # 规则只有一份，测试也测它
WINDOW, ENTITY = 60, re.compile(r"(light|switch)\.[a-z0-9_]+")


class HomeAssistant:
    def __init__(self, url, token): self.url, self.token = url.rstrip("/"), token

    def call(self, path, data=None, timeout=1.0):
        q = urllib.request.Request(self.url + path, None if data is None else json.dumps(data).encode(), {"Authorization": "Bearer " + self.token, "Content-Type": "application/json"})
        with urllib.request.urlopen(q, timeout=timeout) as r: return json.load(r)

    def states(self, names, timeout):
        """{实体: 开着没}；读不到的不在里面。"""
        def one(n):
            try: s = self.call("/api/states/" + n, timeout=timeout).get("state")
            except (OSError, ValueError, AttributeError): return n, None
            return n, {"on": True, "off": False}.get(s)
        with concurrent.futures.ThreadPoolExecutor(8) as p: return {n: s for n, s in p.map(one, names) if s is not None}

    def switch(self, names, on, timeout): self.call(f"/api/services/homeassistant/turn_{'on' if on else 'off'}", {"entity_id": names}, timeout)


class Talk:
    """换 AI 的地方。手表不知道后面是哪一家；钥匙只在这台电脑上。"""
    KEEP, FORGET, WAIT = 3, 600, 20   # 记住最近几轮、隔多少秒就当新的一次、上一句没答完时等多久

    def __init__(self, ai, keys, providers=voice.PROVIDERS, clock=time.time):
        self.name = {p: ai.get(p, d) for p, d in (("hear", "智谱"), ("think", "智谱"), ("speak", "本机"))}; self.model, self.clock = ai.get("model", ""), clock
        need = {"hear": "kind", "think": "chat", "speak": "kind"}
        for part, n in self.name.items():
            if n not in providers or need[part] not in providers[n] or (part == "hear" and n == "本机"): raise SystemExit(f"config.json 的 ai.{part} 不能用“{n}”。")
            if n != "本机" and not keys.get(n): raise SystemExit(f"还没有“{n}”的钥匙。先运行 gateway.py key 目录 {n}")
        self.p = {part: (providers[n], keys.get(n)) for part, n in self.name.items()}
        self.busy, self.past, self.last, self.at = threading.Lock(), [], ("", ""), 0

    def part(self, name, f, *a):
        try: return f(*a), None
        except voice.Trouble as e:
            print(time.strftime("%H:%M:%S"), {"hear": "听", "think": "想", "speak": "说"}[name] + f"（{self.name[name]}）没成：{e}", flush=True)   # 不记说了什么
            return None, (502, {"error": "ai", "part": name, "code": e.code, "message": str(e)})

    def ask(self, wav):
        if wav[:4] != b"RIFF" or wav[8:12] != b"WAVE": return 400, {"error": "bad_audio"}
        if not self.busy.acquire(timeout=self.WAIT): return 409, {"error": "busy"}   # 打断上一句再说，要等它收尾
        try:
            if self.clock() - self.at > self.FORGET: self.past = []
            heard, bad = self.part("hear", voice.hear, *self.p["hear"], wav)
            if bad: return bad
            said, bad = self.part("think", voice.think, *self.p["think"], heard, self.model, self.past)
            if bad: return bad[0], {**bad[1], "heard": heard}
            self.past = [*self.past, {"role": "user", "content": heard}, {"role": "assistant", "content": said}][-2 * self.KEEP:]
            self.last, self.at = (secrets.token_hex(8), said), self.clock()
            return 200, {"id": self.last[0], "heard": heard, "reply": said}
        finally: self.busy.release()

    def audio(self, which):
        n, said = self.last
        if not n or which != n: return 404, {"error": "gone"}
        sound, bad = self.part("speak", voice.speak, *self.p["speak"], said)
        return bad or (200, sound)


class Gateway:
    def __init__(self, cfg, key, ha, clock=time.time, talk=None, keys=dict):
        self.talk, self.money = talk, balance.Balance(cfg, keys, clock)
        self.cfg, self.key, self.ha, self.clock = cfg, key, ha, clock
        self.zone, self.busy, self.lock, self.used = ZoneInfo(cfg["timezone"]), threading.Lock(), threading.Lock(), {}
        l = cfg["lights"]; names = [l["main"], *l["side"], l["night"]]
        bad = [n for n in [*names, *l["guarded"]] if not ENTITY.fullmatch(n)]
        if bad: raise SystemExit(f"实体名不对，只收 light. 和 switch. 开头的：{bad}")
        if len(set(names)) != len(names): raise SystemExit("main、side、night 里有重复的灯，一盏只写一次。")
        if set(l["guarded"]) - set(names): raise SystemExit("guarded 里的灯也要写在 main、side 或 night 里；没写进去的灯，网关本来就不碰。")
        # 规则里的名字 -> 你家的实体
        self.real = {"main_light": l["main"], "night_light": l["night"], **{f"side_light_{i}": n for i, n in enumerate(l["side"], 1)}}
        rules.SIDE = (*(f"side_light_{i}" for i in range(1, len(l["side"]) + 1)), "night_light")
        rules.GUARDED = tuple(n for n, real in self.real.items() if real in l["guarded"]); rules.TAP_DAY = (*rules.SIDE, rules.MAIN_LIGHT)

    def mac(self, text): return hmac.new(self.key, text.encode(), hashlib.sha256).hexdigest()

    def allowed(self, method, path, h, body):
        """签名对、时间近、号码没用过。"""
        ts, nonce, sig = (h.get(k) or "" for k in ("X-Timestamp", "X-Nonce", "X-Signature"))
        if not re.fullmatch(r"\d{10}", ts) or not re.fullmatch(r"[0-9a-f]{32}", nonce): return False
        now = self.clock()
        if abs(now - int(ts)) > WINDOW: return False
        want = self.mac(f"{method}\n{path}\n{ts}\n{nonce}\n{hashlib.sha256(body).hexdigest()}")
        if not hmac.compare_digest(want.encode(), sig.encode()): return False
        with self.lock:
            self.used = {n: t for n, t in self.used.items() if now - t <= 2 * WINDOW}
            if nonce in self.used: return False
            self.used[nonce] = now
        return True

    def lights(self, gesture, budget_ms):
        """返回（HTTP 状态，回答）。没重新读到，就不说开了。"""
        if not self.busy.acquire(blocking=False): return 409, {"error": "busy", "execution": "none"}
        try:
            end = time.monotonic() + min(budget_ms, 3000) / 1000
            hour = datetime.datetime.fromtimestamp(self.clock(), self.zone).hour
            group = list(self.real)
            seen = self.ha.states([self.real[n] for n in group], .9)
            states = {n: seen[self.real[n]] for n in group if self.real[n] in seen}
            if not states: return 503, {"error": "no_states", "execution": "none"}
            plan = rules.decide(gesture, states, hour=hour, guard=self.cfg["guard"], away=False, tap_day=rules.TAP_DAY)
            night = gesture == "tap" and rules.night(hour)
            a = {"dry_run": self.cfg["dry_run"], "group": "night" if night else "all"}
            print(time.strftime("%H:%M:%S"), gesture, "开", plan.on, "关", plan.off, plan.refused and "拒绝：" + plan.refused, "（演练）" if a["dry_run"] else "", flush=True)
            want = {"tap": rules.TAP_NIGHT if night else rules.TAP_DAY, "double": (rules.MAIN_LIGHT,), "long": (*rules.SIDE, rules.MAIN_LIGHT)}[gesture]
            if plan.refused == "unknown": return 200, {**a, "execution": "none", "result": "unknown", "state": "unknown", "degraded": True}
            if plan.refused: return 200, {**a, "execution": "none", "result": "refused_" + plan.refused, "state": "unknown"}
            change = plan.on or plan.off
            a["result"] = {"tap": "toggled", "double": "double", "long": "long"}[gesture] + ("" if gesture == "tap" else "_on" if change else "_already_on")
            assert rules.invariant_ok(plan, guard=self.cfg["guard"], away=False)
            if a["dry_run"]: return 200, {**a, "execution": "none", "state": "unknown"}
            if change:
                left = end - time.monotonic()
                if left < .6: return 503, {"error": "deadline", "execution": "none"}   # 来不及，就一盏也不动
                try: self.ha.switch([self.real[n] for n in change], bool(plan.on), left - .3)
                except (OSError, ValueError): return 502, {**a, "error": "ha", "execution": "unknown", "state": "unknown"}
                time.sleep(max(0, min(.2, end - time.monotonic() - .2)))
                seen = self.ha.states([self.real[n] for n in want], max(.1, end - time.monotonic()))
                states = {n: seen[self.real[n]] for n in want if self.real[n] in seen}
            got = [states.get(n) for n in want]
            state = "unknown" if None in got else "on" if all(got) else "off" if not any(got) else "mixed"
            return 200, {**a, "execution": "done" if change else "none", "state": state, "degraded": None in got}
        finally: self.busy.release()

    def answer(self, method, path, headers, body):
        m = re.fullmatch(r"/v1/identity\?challenge=([0-9a-f]{32})", path)
        if method == "GET" and m: return 200, {"proof": self.mac("stopwatch-gateway-v1\n" + m[1])}
        if not self.allowed(method, path, headers, body): return 401, {"error": "unauthorized", "execution": "none"}
        if (method, path) == ("GET", "/v1/quota"): return 200, self.money.answer()
        m = re.fullmatch(r"/v1/talk(?:/([0-9a-f]{16})/audio)?", path)
        if m and method == ("GET" if m[1] else "POST"):
            if not self.talk: return 404, {"error": "no_ai"}
            return self.talk.audio(m[1]) if m[1] else self.talk.ask(body)
        if method == "POST" and path in ("/v1/home-lights/toggle", "/v1/home-lights/gesture"):
            try: j = json.loads(body); ms = j["deadline_ms"]; gesture = j["gesture"] if path.endswith("gesture") else "tap"
            except (ValueError, KeyError, TypeError): return 400, {"error": "bad_request", "execution": "none"}
            if type(ms) is not int or not 0 < ms <= 10000 or gesture not in (("double", "long") if path.endswith("gesture") else ("tap",)): return 400, {"error": "bad_request", "execution": "none"}
            return self.lights(gesture, ms)
        return 404, {"error": "not_found", "execution": "none"}


def server(gw, host, port):
    class H(BaseHTTPRequestHandler):
        timeout = 5
        def go(self):
            n = self.headers.get("Content-Length") or "0"
            if not n.isdigit() or int(n) > (1_000_000 if self.path == "/v1/talk" else 512):   # 一百万字节约是 31 秒的 16 kHz 录音
                code, j = 413, {"error": "too_big"}
            else: code, j = gw.answer(self.command, self.path, self.headers, self.rfile.read(int(n)))
            b, kind = (j, "audio/wav") if isinstance(j, bytes) else (json.dumps(j).encode(), "application/json")
            self.send_response(code); self.send_header("Content-Type", kind); self.send_header("Content-Length", str(len(b))); self.end_headers()
            try:
                for i in range(0, len(b), 8192): self.wfile.write(b[i:i + 8192])   # 手表边放边收，一小块一小块给，5 秒的限时才不会砍掉长回答
            except OSError: pass   # 手表那头不听了
        do_GET = do_POST = go
        def log_message(self, *_): pass   # 不记谁在什么时候按了什么
    return ThreadingHTTPServer((host, port), H)


def secret(path):
    if path.stat().st_mode & 0o077: raise SystemExit(f"别人也能读 {path}。先运行 chmod 600 {path}")
    return path.read_text().strip()


def ai_keys(d):
    """{厂商: 钥匙}。每次现读，放了新钥匙不用重启网关。"""
    return json.loads(secret(d / "ai-keys.json")) if (d / "ai-keys.json").exists() else {}


def main(argv):
    if len(argv) != (3 if argv[:1] == ["key"] else 2) or argv[0] not in ("init", "run", "key"): raise SystemExit(__doc__)
    d = pathlib.Path(argv[1]).expanduser().resolve()
    if argv[0] == "init":
        d.mkdir(parents=True, exist_ok=True); d.chmod(0o700)
        if not (d / "config.json").exists(): shutil.copy(HERE / "config.example.json", d / "config.json")
        for name, text in (("device.key", secrets.token_hex(32) + "\n"), ("ha.token", "")):
            if not (d / name).exists():
                with os.fdopen(os.open(d / name, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "w") as f: f.write(text)
        print(f"建好了：{d}\n1) 把 config.json 里的时区和实体换成你家的\n2) 把 Home Assistant 的长期令牌粘进 ha.token\n3) 设备钥匙在 device.key，用 ./install.sh keys ha 写进手表\n4) python3 gateway/gateway.py run {d}")
        return
    box = d / "ai-keys.json"
    if argv[0] == "key":
        mine = balance.check(json.loads((d / "config.json").read_text()).get("balance", [])) if (d / "config.json").exists() else {}
        names = [n for n in dict.fromkeys([*voice.PROVIDERS, *balance.SOURCES, *mine]) if n != "本机"]
        if argv[2] not in names: raise SystemExit("厂商写这几个里的一个：" + "、".join(names) + "。别的厂商，先在 config.json 的 balance 里写上。")
        keys = ai_keys(d)
        keys[argv[2]] = getpass.getpass(f"{argv[2]} 的钥匙（不显示）：").strip()
        if not keys[argv[2]]: raise SystemExit("没有输入，什么都没改。")
        new = box.with_suffix(".new"); new.unlink(missing_ok=True)
        with os.fdopen(os.open(new, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "w") as f: json.dump(keys, f, ensure_ascii=False)
        new.replace(box); print(f"存在 {box}，只有你能读。不要发给别人。"); return
    os.chdir(d); cfg = json.loads((d / "config.json").read_text())
    key, token = secret(d / cfg["device_key_file"]), secret(d / cfg["ha_token_file"])
    if len(key) < 32: raise SystemExit("设备钥匙太短，重新 init 一把。")
    if not token and "ai" not in cfg and not ai_keys(d): raise SystemExit("ha.token 还是空的。")
    talk = Talk(cfg["ai"], ai_keys(d)) if "ai" in cfg else None
    if talk: print("AI（试验）：听 {hear}，想 {think}，说 {speak}".format(**talk.name) + "。录音和文字会发给它们。", flush=True)
    print(f"网关在 {cfg['listen']}:{cfg['port']}，" + ("演练模式，不会真动灯" if cfg["dry_run"] else "会真的动灯"), flush=True)
    server(Gateway(cfg, key.encode(), HomeAssistant(cfg["ha_url"], token), talk=talk, keys=lambda: ai_keys(d)), cfg["listen"], cfg["port"]).serve_forever()


if __name__ == "__main__": main(sys.argv[1:])
