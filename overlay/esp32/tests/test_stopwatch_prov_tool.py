#!/usr/bin/env python3
"""tools/sw_prov.py against a pretend watch on a pty: what it sends, and that a key is never printed."""
import base64, os, pathlib, pty, subprocess, sys, tempfile, threading, tty
T = pathlib.Path(__file__).resolve().parents[1] / "tools/sw_prov.py"
KEY = "k" * 40
IRK = "00112233445566778899aabbccddeeff"
fails = 0
# This test holds the pretend port itself, so the tool's "is anyone on it" must say no.
BIN = tempfile.TemporaryDirectory()
lsof = pathlib.Path(BIN.name) / "lsof"; lsof.write_text("#!/bin/sh\nexit 1\n"); lsof.chmod(0o755)


def check(name, ok):
    global fails
    print(("PASS " if ok else "FAIL ") + name); fails += not ok


def run(args, typed, answers):
    """Runs the tool with no terminal, so getpass reads stdin; gives its exit code, all it printed and what the watch got."""
    watch, port = pty.openpty(); tty.setraw(port)
    got = []

    def be_watch():
        buf = b""
        while True:
            try: buf += os.read(watch, 4096)
            except OSError: return
            while b"\n" in buf:
                line, buf = buf.split(b"\n", 1)
                got.append(line.decode())
                for start, reply in answers.items():
                    if line.decode().startswith(start): os.write(watch, b"I (1) noise\r\n" + reply.encode() + b"\r\n")
    threading.Thread(target=be_watch, daemon=True).start()
    p = subprocess.run([sys.executable, "-W", "ignore", str(T), *args], input="".join(t + "\n" for t in typed).encode(), stdout=subprocess.PIPE,
                       stderr=subprocess.STDOUT, start_new_session=True, timeout=30,
                       env={**os.environ, "PORT": os.ttyname(port), "PATH": BIN.name + ":" + os.environ["PATH"], "PYTHONIOENCODING": "utf-8"})
    return p.returncode, p.stdout.decode(), got


rc, out, got = run(["stt"], [KEY], {"SWPROV STT ": "SWPROV OK stt"})
check("stt is stored", rc == 0 and got == ["SWPROV STT " + KEY] and "写进去了" in out)
check("the key is never shown", KEY not in out)
rc, out, got = run(["stt"], [KEY], {"SWPROV STT ": "SWPROV ERR stt"})
check("a refusal is said", rc == 1 and "手表没收" in out)
rc, out, got = run(["irk", "1"], [IRK], {"SWPROV IRK ": "SWPROV OK irk"})
check("hex IRK goes as it is", rc == 0 and got == ["SWPROV IRK 1 " + IRK] and IRK not in out)
rc, out, got = run(["irk", "0"], [base64.b64encode(bytes.fromhex(IRK)[::-1]).decode()], {"SWPROV IRK ": "SWPROV OK irk"})
check("a Mac keychain IRK is turned round", rc == 0 and got == ["SWPROV IRK 0 " + IRK])
rc, out, got = run(["irk", "0"], ["1234"], {})
check("a bad IRK is never sent", rc != 0 and not got and "格式不对" in out)
rc, out, got = run(["ha"], ["gateway.example", "", "示例网络", KEY], {"SWPROV HA ": "SWPROV OK ha"})
check("ha: the watch's own JSON", rc == 0 and got == ['SWPROV HA {"key":"%s","host":"gateway.example","port":8765,"ssid":"示例网络"}' % KEY] and KEY not in out)
rc, out, got = run(["check"], [], {"SWPROV STT?": "SWPROV STT present", "SWPROV IRK?": "SWPROV IRK 0=present 1=absent"})
check("check only asks", rc == 0 and got == ["SWPROV STT?", "SWPROV IRK?", "SWPROV AI?"] and "0=present 1=absent" in out)
rc, out, got = run(["check"], [], {"SWPROV STT?": "SWPROV STT absent", "SWPROV IRK?": "SWPROV IRK 0=absent 1=absent", "SWPROV AI?": "SWPROV AI on"})
check("check says who is talked to", rc == 0 and "你自己的 AI" in out)
for word, line in (("on", "SWPROV AI 1"), ("off", "SWPROV AI 0")):
    rc, out, got = run(["ai", word], [], {"SWPROV AI ": "SWPROV OK ai"})
    check("ai " + word, rc == 0 and got == [line] and "重启" in out)
rc, out, got = run(["ai", "on"], [], {"SWPROV AI ": "SWPROV ERR ai"})
check("ai: a refusal is said", rc == 1 and "手表没收" in out)
rc, out, got = run(["clear", "irk"], [], {"SWPROV IRK CLEAR all": "SWPROV OK irk"})
check("clear", rc == 0 and "删掉了" in out)
rc, out, got = run(["locks"], [], {"SWPROV LOCKS?": "SWPROX LOCK ago=75s why=away unheard=20s heard=0,0,-71,-80,0\r\nSWPROV OK locks 1"})
check("locks are told in words", rc == 0 and "1 分 15 秒前：没听到可信设备" in out and "-71,-80" in out)
rc, out, got = run(["me"], ['{"name": "ABC", "tz": "CST-8"}'], {"SWPROV ME ": "SWPROV OK me"})
check("me: one line of JSON", rc == 0 and got == ['SWPROV ME {"name":"ABC","tz":"CST-8"}'] and "重启" in out)
rc, out, got = run(["me"], ["not json"], {})
check("me: not JSON is never sent", rc != 0 and not got)
rc, out, got = run(["nonsense"], [], {})
check("nonsense prints the help", rc != 0 and not got)
print(f"fails={fails}"); sys.exit(bool(fails))
