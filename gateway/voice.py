#!/usr/bin/env python3
"""换 AI 的通道（试验）：录音 -> 文字 -> 回答 -> 声音。只用 Python 自带的库。

  python3 gateway/voice.py try 智谱                    听、想、说各试一次，一项没过不耽误别的
  python3 gateway/voice.py try 智谱 --only 想           只试一项
  python3 gateway/voice.py try deepseek --asr 百炼      想用 DeepSeek，听用百炼（会问两把钥匙）
  python3 gateway/voice.py try 智谱 --wav 我的.wav      用自己的录音试“听”
  python3 gateway/voice.py try 智谱 --tts 智谱          说也用智谱：收费，账号里要有现金余额

“说”默认用这台 Mac 自带的声音，不联网、不要钥匙。苹果只许个人、非商业使用它。
钥匙当场输入，不显示、不保存。“听”和“想”会把录音和文字发给你选的厂商，可能花钱。"""
import argparse, base64, getpass, io, json, pathlib, re, shutil, socket, subprocess, sys, tempfile, time, urllib.error, urllib.parse, urllib.request, uuid, wave

# 地址和字段按 2026-12-13 的官方文档写；模型名会变，用 --model 换。没有 kind 的只会“想”；本机只会“说”。
ZHIPU, ALI = "https://open.bigmodel.cn/api/paas/v4", "https://dashscope.aliyuncs.com"
PROVIDERS = {
    "智谱": {"chat": ZHIPU, "model": "glm-4.7-flash", "kind": "zhipu", "base": ZHIPU, "voice": "tongtong"},
    "百炼": {"chat": ALI + "/compatible-mode/v1", "model": "qwen-flash", "kind": "ali", "base": ALI, "voice": "Cherry"},
    "deepseek": {"chat": "https://api.deepseek.com", "model": "deepseek-flash"},
    "火山方舟": {"chat": "https://ark.cn-beijing.volces.com/api/v3", "model": ""},
    "本机": {"kind": "say", "voice": "Tingting"},
}
ROLE = "你在一块小圆屏手表上回答。用用户的语言，两三句话说完，不用列表、表情和 Markdown。"
LIMIT = 500   # 一次念多少字：百炼最多 600，智谱最多 1024


class Trouble(Exception):
    """能直接显示给人看的一句话。code 给手表：屏幕小，它用自己的短话说。"""
    def __init__(self, words, code="other"): super().__init__(words); self.code = code


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *a): return None   # 钥匙不跟着跳到别处


OPEN = urllib.request.build_opener(NoRedirect)


def explain(status, body):
    """厂商的错误码 -> (人话, 给手表的短码)。原文只取错误码，不把整段回包打出来。"""
    try: j = json.loads(body)
    except ValueError: j = {}
    e = j.get("error") if isinstance(j, dict) and isinstance(j.get("error"), dict) else j if isinstance(j, dict) else {}
    code = str(e.get("code") or e.get("type") or ""); low = code.lower()
    if code == "1113" or status == 402 or re.search(r"arrear|overdue|insufficient|freetier|allocationquota|out_of_service", low): say = "没余额或免费额度用完了。赠送的包不一定能抵这一项，去厂商后台看"; short = "money"
    elif status == 401 or low in ("invalidapikey", "invalid_api_key"): say = "钥匙不对，或不是这一家、这个地区的"; short = "key"
    elif status == 429: say = "太频繁或太忙，等一会儿再试"; short = "busy"
    elif status == 404 or code == "1211" or "modelnotfound" in low: say = "没有这个模型，用 --model 换一个"; short = "model"
    elif status == 403: say = "这个模型没开通，去厂商后台开"; short = "model"
    elif code == "1301" or "inspection" in low: say = "内容被厂商拦下了"; short = "blocked"
    elif status >= 500: say = "厂商那边出错了，等一会儿再试"; short = "slow"
    else: say = "厂商没接受这次请求"; short = "other"
    return f"{say}（{status}{' ' + code[:60] if code else ''}）", short


def call(url, key=None, data=None, kind="application/json", timeout=30):
    u = urllib.parse.urlsplit(url)
    if u.scheme != "https" and u.hostname != "127.0.0.1": raise Trouble("地址要用 https，钥匙才不会明着发出去")
    if isinstance(data, dict): data = json.dumps(data).encode()
    h = {"Content-Type": kind} if data is not None else {}
    if key: h["Authorization"] = "Bearer " + key
    try:
        with OPEN.open(urllib.request.Request(url, data, h), timeout=timeout) as r: return r.read(20_000_000)
    except urllib.error.HTTPError as e: raise Trouble(*explain(e.code, e.read(10_000))) from None
    except (TimeoutError, socket.timeout): raise Trouble("等太久没有回音", "slow") from None  # Python 3.9 的 socket.timeout 还不是 TimeoutError
    except OSError as e: raise Trouble(*(("等太久没有回音", "slow") if isinstance(getattr(e, "reason", None), (TimeoutError, socket.timeout)) else ("连不上，看看网络", "offline"))) from None


def dig(raw, *path):
    """从回包里按路径取值；形状不对就说人话。"""
    try:
        v = json.loads(raw)
        for p in path: v = v[p]
    except (ValueError, KeyError, IndexError, TypeError): raise Trouble("厂商的回包看不懂，可能改了接口") from None
    return v


def form(fields, wav):
    b = uuid.uuid4().hex
    out = b"".join(f'--{b}\r\nContent-Disposition: form-data; name="{k}"\r\n\r\n{v}\r\n'.encode() for k, v in fields.items())
    return out + f'--{b}\r\nContent-Disposition: form-data; name="file"; filename="a.wav"\r\nContent-Type: audio/wav\r\n\r\n'.encode() + wav + f"\r\n--{b}--\r\n".encode(), "multipart/form-data; boundary=" + b


def hear(p, key, wav):
    if p["kind"] == "zhipu":
        data, kind = form({"model": "glm-asr-2512", "stream": "false"}, wav)
        text = dig(call(p["base"] + "/audio/transcriptions", key, data, kind), "text")
    else:
        sound = {"type": "input_audio", "input_audio": {"data": "data:audio/wav;base64," + base64.b64encode(wav).decode()}}
        text = dig(call(p["base"] + "/compatible-mode/v1/chat/completions", key, {"model": "qwen3-asr-flash", "messages": [{"role": "user", "content": [sound]}], "stream": False, "asr_options": {"enable_itn": True}}), "choices", 0, "message", "content")
    if not isinstance(text, str) or not text.strip(): raise Trouble("没听清，再说一遍", "unheard")
    return text.strip()


def think(p, key, text, model="", past=()):
    model = model or p["model"]
    if not model: raise Trouble("这一家要用 --model 写明模型名")
    data = {"model": model, "messages": [{"role": "system", "content": ROLE}, *past, {"role": "user", "content": text}], "stream": False}
    if p.get("kind") == "zhipu" and re.match(r"glm-(4\.[5-9]|5)", model): data.update(thinking={"type": "disabled"}, max_tokens=1024)  # 默认强制思考，非流式会等到超时。4.7-flash 真钥匙试过，别的型号没试
    said = dig(call(p["chat"] + "/chat/completions", key, data, timeout=60), "choices", 0, "message", "content")
    if not isinstance(said, str) or not said.strip(): raise Trouble("AI 回了空的，再试一次")
    return said.strip()


def pieces(text):
    """按句子切，一段不超过 LIMIT 字。"""
    out = [""]
    for s in re.findall(r"[^。！？!?\n]+[。！？!?\n]*|[。！？!?\n]+", text):
        for part in (s[i:i + LIMIT] for i in range(0, len(s), LIMIT)):
            if len(out[-1]) + len(part) > LIMIT: out.append("")
            out[-1] += part
    return [o for o in out if o.strip()]


def say(voice, text):
    """Mac 自带的声音。字从标准输入给，不进命令行。"""
    if not shutil.which("say"): raise Trouble("本机念字现在只支持 Mac，用 --tts 换一家")
    with tempfile.TemporaryDirectory() as d:
        out = pathlib.Path(d) / "a.wav"
        try: r = subprocess.run(["say", "-v", voice, "-f", "-", "-o", str(out), "--file-format=WAVE", "--data-format=LEI16@24000"], input=text.replace("[[", " ").encode(), capture_output=True, timeout=60)
        except subprocess.TimeoutExpired: raise Trouble("本机念字太久没好") from None
        if r.returncode or not out.exists(): raise Trouble(f"本机念不出来。在“系统设置 → 辅助功能”里下载中文声音 {voice}")
        return out.read_bytes()


def speak(p, key, text):
    """整段 WAV。"""
    out, params = io.BytesIO(), None; sound = b""
    for part in pieces(text):
        if p["kind"] == "say": raw = say(p["voice"], part)
        elif p["kind"] == "zhipu": raw = call(p["base"] + "/audio/speech", key, {"model": "glm-tts", "input": part, "voice": p["voice"], "response_format": "wav"})
        else:
            url = dig(call(p["base"] + "/api/v1/services/aigc/multimodal-generation/generation", key, {"model": "qwen3-tts-flash", "input": {"text": part, "voice": p["voice"], "language_type": "Auto"}}), "output", "audio", "url")
            if not isinstance(url, str) or not url: raise Trouble("厂商没给声音")
            u = urllib.parse.urlsplit(url)   # 文档里的例子是 http；换成 https 去取，不带钥匙
            raw = call(url if u.hostname == "127.0.0.1" else u._replace(scheme="https").geturl())
        try:
            with wave.open(io.BytesIO(raw)) as w: now, frames = w.getparams()[:3], w.readframes(w.getnframes())
        except (wave.Error, EOFError): raise Trouble("拿到的声音不是 WAV，放不了") from None
        if params not in (None, now): raise Trouble("几段声音的格式不一样")
        if now[:2] != (1, 2): raise Trouble("声音不是单声道 16 位，手表放不了")
        params = now; sound += frames
    if not params: raise Trouble("没有可以念的字")
    with wave.open(out, "wb") as w: w.setnchannels(params[0]); w.setsampwidth(params[1]); w.setframerate(params[2]); w.writeframes(sound)
    return out.getvalue()


def timed(f, *a):
    t = time.monotonic(); r = f(*a); return r, round((time.monotonic() - t) * 1000)


def talk(ear, ekey, llm, lkey, mouth, mkey, wav, model="", past=()):
    """一整轮。返回 (听到的, 回答, 声音或 None, 每段毫秒, 说的毛病)。念不出来也把字带回来。"""
    took = {}
    def step(name, f, *a):
        try: r, took[name] = timed(f, *a)
        except Trouble as e: raise Trouble(f"{name}：{e}", e.code) from None
        return r
    heard = step("听", hear, ear, ekey, wav); said = step("想", think, llm, lkey, heard, model, past)
    try: return heard, said, step("说", speak, mouth, mkey, said), took, ""
    except Trouble as e: return heard, said, None, took, str(e)


def check(jobs):
    """[(名字, 做什么)] 一项项试，谁坏了说谁，不连累别的。返回 [(名字, 过没过, 一句话)]。"""
    out = []
    for name, job in jobs:
        try: r, ms = timed(job); out.append((name, True, f"{r}（{ms} 毫秒）"))
        except Trouble as e: out.append((name, False, str(e)))
    return out


def main():
    a = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    a.add_argument("do", choices=["try"]); a.add_argument("llm", choices=[n for n, p in PROVIDERS.items() if "chat" in p], help="“想”用哪家")
    a.add_argument("--asr", choices=["智谱", "百炼"], help="“听”用哪家，默认和“想”一样"); a.add_argument("--tts", choices=["本机", "智谱", "百炼"], default="本机", help="“说”用哪家")
    a.add_argument("--only", choices=["听", "想", "说"]); a.add_argument("--model", default=""); a.add_argument("--wav"); a.add_argument("--out", default="回答.wav")
    o = a.parse_args(); ear = o.asr or (o.llm if "kind" in PROVIDERS[o.llm] else None); keys = {"本机": None}
    run = [o.only] if o.only else ["听", "想", "说"]; who = {"听": ear, "想": o.llm, "说": o.tts}
    if o.tts != "本机" and "说" in run: print(f"注意：{o.tts} 的语音合成按字数收费，赠送的 token 包不一定能抵。")
    for part in run:
        if who[part] and who[part] not in keys: keys[who[part]] = getpass.getpass(f"{who[part]} 的钥匙（不显示）：").strip()
    def listen():
        if not ear: raise Trouble(f"{o.llm} 没有接语音识别，用 --asr 智谱 或 --asr 百炼 另选一家")
        try: wav = pathlib.Path(o.wav).read_bytes() if o.wav else speak(PROVIDERS["本机"], None, "你好，请介绍一下诸葛亮。")
        except OSError as e: raise Trouble(f"打不开录音：{e.strerror}") from None
        return "听到：" + hear(PROVIDERS[ear], keys[ear], wav)
    def answer(): return "回答：" + think(PROVIDERS[o.llm], keys[o.llm], "用一句话介绍一下诸葛亮。", o.model)
    def voice(): pathlib.Path(o.out).write_bytes(speak(PROVIDERS[o.tts], keys[o.tts], "你好，我是你的手表。")); return f"声音存在 {o.out}"
    done = check([(p, {"听": listen, "想": answer, "说": voice}[p]) for p in run])
    for name, ok, words in done: print(f"{'通过' if ok else '没过'}  {name}（{who[name] or '没选'}）  {words}")
    bad = [n for n, ok, _ in done if not ok]
    print("试的几项都通过。" if not bad else f"没过的是：{'、'.join(bad)}。别的不受影响。"); sys.exit(1 if bad else 0)


if __name__ == "__main__": main()
