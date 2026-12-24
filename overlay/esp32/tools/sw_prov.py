#!/usr/bin/env python3
"""经 USB 把钥匙写进 StopWatch，或者只问有没有。输入的时候屏幕不显示；
钥匙不进命令参数、不进环境变量、不写文件、不打印。

  python3 tools/sw_prov.py check        看手表里存了哪些（只说有没有）
  python3 tools/sw_prov.py stt          写语音转写的钥匙
  python3 tools/sw_prov.py irk 0        写第一个可信设备的 IRK（第二个用 1）
  python3 tools/sw_prov.py ha           写家里网关的地址和设备钥匙
  python3 tools/sw_prov.py ai on        按住说话改发给家里网关接的 AI（先写好 ha）；ai off 换回 Muse。手表会自己重启
  python3 tools/sw_prov.py me           换名字、时区、日出日落（从标准输入读一行 JSON；./install.sh me 会替你写）；手表会自己重启
  python3 tools/sw_prov.py clear stt    删掉（stt、irk，或 me：变回编译时的名字和时区）
  python3 tools/sw_prov.py locks        最近几次为什么上锁，上锁前信号多强（重启就清空）
  python3 tools/sw_prov.py rssi         打印可信设备的蓝牙信号，Ctrl-C 停

手表设了密码的话，写之前先在手表上锁一次、输密码解开，2 分钟内写完。
接了不止一个 USB 串口时，前面加 PORT=/dev/cu.usbmodemXXXX。"""
import base64, getpass, glob, json, os, re, select, subprocess, sys, termios, time


def find_port():
    ports = [os.environ["PORT"]] if os.environ.get("PORT") else sorted(glob.glob("/dev/cu.usbmodem*") + glob.glob("/dev/ttyACM*"))
    if len(ports) > 1: sys.exit("不止一个 USB 串口，用 PORT=… 指明哪个是手表：\n" + "\n".join(ports))
    if not ports or not os.path.exists(ports[0]): sys.exit("没看到手表。换根能传数据的线，把手表点亮再试。")
    if subprocess.run(["lsof", ports[0]], capture_output=True).stdout: sys.exit("有别的程序占着串口，先关掉它。")
    return ports[0]


def irk_hex(text):
    """32 个十六进制字符原样用；Mac 钥匙串里那种 base64 是倒着存的，要翻过来。"""
    text = "".join(text.split())
    if re.fullmatch(r"[0-9a-fA-F]{32}", text): return text.lower()
    try: raw = base64.b64decode(text, validate=True)
    except ValueError: return None
    return raw[::-1].hex() if len(raw) == 16 else None


class Watch:
    def __init__(self, port):
        self.fd = os.open(port, os.O_RDWR | os.O_NOCTTY | os.O_NONBLOCK)
        a = termios.tcgetattr(self.fd)
        a[0] = a[1] = a[3] = 0
        a[2] = (a[2] | termios.CLOCAL | termios.CREAD) & ~termios.HUPCL   # 关掉时不重启手表
        termios.tcsetattr(self.fd, termios.TCSANOW, a)
        time.sleep(.5)

    def read(self, wait=.2):
        return os.read(self.fd, 4096) if select.select([self.fd], [], [], wait)[0] else b""

    def send(self, line): os.write(self.fd, line.encode() + b"\n")

    def ask(self, line, want, wait=5):
        """手表回的第一句 SWPROV；没回就是 None。"""
        termios.tcflush(self.fd, termios.TCIFLUSH)
        self.send(line)
        buf, end = b"", time.time() + wait
        while time.time() < end:
            buf += self.read()
            m = re.search(rb"SWPROV (?:%s)[^\r\n]*(?=[\r\n])" % want.encode(), buf)
            if m: return m.group().decode()
        return None


def main(argv):
    what, rest = (argv[0] if argv else ""), argv[1:]
    if (what, *rest) not in {("check",), ("stt",), ("ha",), ("ai", "on"), ("ai", "off"), ("rssi",), ("locks",), ("irk", "0"), ("irk", "1"), ("clear", "stt"), ("clear", "irk"), ("clear", "me"), ("me",)}:
        sys.exit(__doc__)
    port = find_port()
    if what == "stt":
        line, want = "SWPROV STT " + getpass.getpass("转写钥匙（不显示）：").strip(), "(?:OK|ERR) stt"
    elif what == "irk":
        key = irk_hex(getpass.getpass("IRK（不显示）："))
        if not key: sys.exit("格式不对：要 32 个十六进制字符，或者 Mac 钥匙串里的那段 base64。")
        line, want = f"SWPROV IRK {rest[0]} {key}", "(?:OK|ERR) irk"
    elif what == "ha":
        host, port_no, ssid = input("网关的局域网地址：").strip(), input("端口（回车 = 8765）：").strip() or "8765", input("家里 Wi-Fi 名：").strip()
        if not port_no.isdigit(): sys.exit("端口要是数字。")
        cfg = {"key": getpass.getpass("设备钥匙（不显示）：").strip(), "host": host, "port": int(port_no), "ssid": ssid}
        line, want = "SWPROV HA " + json.dumps(cfg, ensure_ascii=False, separators=(",", ":")), "(?:OK|ERR) ha"
    elif what == "ai": line, want = "SWPROV AI " + ("1" if rest[0] == "on" else "0"), "(?:OK|ERR) ai"
    elif what == "me":
        try: cfg = json.loads(sys.stdin.readline())
        except ValueError: sys.exit("要一行 JSON。平常用 ./install.sh me 就行。")
        line, want = "SWPROV ME " + json.dumps(cfg, separators=(",", ":")), "(?:OK|ERR) me"
    elif what == "clear":
        line, want = {"stt": ("SWPROV STT CLEAR", "(?:OK|ERR) stt"), "irk": ("SWPROV IRK CLEAR all", "(?:OK|ERR) irk"), "me": ("SWPROV ME CLEAR", "(?:OK|ERR) me")}[rest[0]]
    w = Watch(port)
    try:
        if what == "check":
            got = [w.ask("SWPROV STT?", "STT"), w.ask("SWPROV IRK?", "IRK")]
            ai = w.ask("SWPROV AI?", "(?:AI|ERR)") or ""   # 旧固件不认识这一句
            print("\n".join([g or "手表没回话" for g in got] + ["说话发给：" + ("你自己的 AI" if ai.endswith("on") else "Muse")] * ai.startswith("SWPROV AI")))
            return 0 if all(got) else 1
        if what == "locks":
            termios.tcflush(w.fd, termios.TCIFLUSH)
            w.send("SWPROV LOCKS?")
            buf, end = b"", time.time() + 5
            while time.time() < end and not re.search(rb"SWPROV (OK locks|ERR)[^\n]*\n", buf): buf += w.read()
            got = re.findall(rb"SWPROX LOCK ago=(-?\d+)s why=(\w+) unheard=(-?\d+)s heard=([-\d,]+)", buf)
            if b"SWPROV OK locks" not in buf: print("手表没回话，或者固件太旧"); return 1
            print("这次开机后没上过锁" if not got else "")
            why = {"away": "没听到可信设备", "send": "发话或通话前没听到", "12h": "满 12 小时", "other": "别的（手动、熄屏到时、官方规则）"}
            for ago, y, gone, heard in got:
                print(f"{int(ago) // 60} 分 {int(ago) % 60} 秒前：{why[y.decode()]}；上次够强的信号在 {gone.decode()} 秒前；之前信号 {heard.decode()}（0 = 没听到）")
            return 0
        if what == "rssi":
            w.send("SWPROV RSSI 1")
            buf = b""
            try:
                while True:
                    buf += w.read()
                    *lines, buf = buf.split(b"\n")
                    for l in lines:
                        if b"SWPROX RSSI" in l: print(l.decode(errors="replace").strip(), flush=True)
            except KeyboardInterrupt: w.send("SWPROV RSSI 0")
            return 0
        r = w.ask(line, want)
    finally: os.close(w.fd)
    if r is None: print("手表没回话"); return 1
    ok = " OK " in r
    print(("删掉了" if what == "clear" else "改好了，手表正在重启" if what in ("ai", "me") else "写进去了") if ok else "手表没收。先在手表上锁一次、输密码解开，2 分钟内再来；还不行就查格式。")
    return 0 if ok else 1


if __name__ == "__main__": sys.exit(main(sys.argv[1:]))
