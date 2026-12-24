#!/usr/bin/env python3
"""配置向导：问几个问题，写两个文件。不问、也不存任何钥匙、密码或 Wi-Fi 名。

  config.json                      你的选择（只在你电脑上）
  stopwatch_user_config_local.h    固件用的配置头，由上面那份生成"""
import json, math, os, pathlib, re, time

DEFAULTS = {"name": "吕布", "tz": "UTC0", "sun": [[360, 1080]] * 12, "walk_away_lock": False, "ota_host": ""}
DAYS = (15, 46, 74, 105, 135, 166, 196, 227, 258, 288, 319, 349)   # 每月中旬是一年的第几天
class _Name:
    """大写字母、数字、常用汉字（字库里有的那 3755 个）；一个汉字算 2 个，合起来最多 9 个。"""
    def fullmatch(self, s):
        n = 0
        for c in s:
            if re.fullmatch("[A-Z0-9]", c): n += 1; continue
            try: b = c.encode("gb2312")
            except UnicodeEncodeError: return None
            if len(b) != 2 or not 0xB0 <= b[0] <= 0xD7: return None
            n += 2
        return n <= 9
NAME = _Name()
TZ = re.compile(r"[A-Za-z0-9<>+\-:,./]{3,48}")
HOST = re.compile(r"(?=.{4,200}$)[a-z0-9]([a-z0-9-]*[a-z0-9])?(\.[a-z0-9]([a-z0-9-]*[a-z0-9])?)+")


def posix_tz(path):
    """时区文件最后一行就是固件要的写法。"""
    try: data = pathlib.Path(path).read_bytes()
    except OSError: return None
    if not data.startswith(b"TZif") or not data.endswith(b"\n"): return None
    last = data[:-1].rsplit(b"\n", 1)[-1].decode("ascii", "replace")
    return last if TZ.fullmatch(last) else None


def zone(text):
    """"Area/City" 或者已经是 POSIX 写法的，都行。"""
    text = text.strip()
    if text.upper() == "UTC": return "UTC0"
    if re.fullmatch(r"[A-Za-z_]+(/[A-Za-z0-9_+\-]+){1,2}", text) and ".." not in text:
        return posix_tz(f"/usr/share/zoneinfo/{text}")
    return text if TZ.fullmatch(text) and re.search(r"\d", text) else None


def summer(tz, month):
    """那个月的中旬拨快了多少分钟。"""
    old = os.environ.get("TZ"); os.environ["TZ"] = tz; time.tzset()
    try:
        def offset(m): return time.localtime(time.mktime((2026, m, 15, 12, 0, 0, 0, 0, -1))).tm_gmtoff // 60
        offs = [offset(m) for m in range(1, 13)]
        return offs[month] - min(offs)
    finally:
        if old is None: os.environ.pop("TZ", None)
        else: os.environ["TZ"] = old
        time.tzset()


def sun(lat, tz):
    """十二个月的日出日落（当地钟点，分钟）。按正午 12 点算，差个把小时是正常的。"""
    out, phi = [], math.radians(lat)
    for m, day in enumerate(DAYS):
        tilt = math.radians(-23.44) * math.cos(2 * math.pi * (day + 10) / 365)
        c = (math.sin(math.radians(-.833)) - math.sin(phi) * math.sin(tilt)) / (math.cos(phi) * math.cos(tilt))
        half = 0 if c >= 1 else 720 if c <= -1 else round(math.degrees(math.acos(c)) * 4)
        noon = 720 + summer(tz, m)
        out.append([max(0, noon - half), min(1440, noon + half)])
    return out


def check(cfg):
    """哪里不对；都对就是 None。文件可能被手改过，所以生成前再查一遍。"""
    if set(cfg) != set(DEFAULTS): return "项目不全或多出来了"
    if not isinstance(cfg["name"], str) or not NAME.fullmatch(cfg["name"]): return "名字只能用大写字母、数字和常用汉字，最多 9 个，一个汉字算 2 个"
    if not isinstance(cfg["tz"], str) or not TZ.fullmatch(cfg["tz"]): return "时区写法不对"
    s = cfg["sun"]
    if not (isinstance(s, list) and len(s) == 12 and all(isinstance(p, list) and len(p) == 2 and all(type(v) is int for v in p) and 0 <= p[0] <= p[1] <= 1440 for p in s)): return "日出日落表不对"
    if type(cfg["walk_away_lock"]) is not bool: return "走远上锁只能是 true 或 false"
    if not isinstance(cfg["ota_host"], str) or (cfg["ota_host"] and not HOST.fullmatch(cfg["ota_host"])): return "更新地址只能是域名，不带 https:// 和路径"
    return None


def header(cfg):
    bad = check(cfg)
    if bad: raise ValueError(bad)
    return "\n".join(["/* 由配置向导生成。这是你自己的，不要提交到 git。 */", "#pragma once",
                      f'#define SW_USER_NAME "{cfg["name"]}"', f'#define SW_USER_TZ "{cfg["tz"]}"',
                      "#define SW_USER_SUN " + ", ".join("{ %d, %d }" % tuple(p) for p in cfg["sun"]),
                      f"#define SW_USER_WALK_AWAY_LOCK {int(cfg['walk_away_lock'])}",
                      f"#define SW_USER_OTA_ENABLED {int(bool(cfg['ota_host']))}",
                      f'#define SW_USER_OTA_HOST "{cfg["ota_host"] or "updates.example.invalid"}"', ""])


def load(path):
    try: cfg = {**DEFAULTS, **json.loads(pathlib.Path(path).read_text())}
    except FileNotFoundError: return None
    except (ValueError, TypeError): raise SystemExit(f"{path} 读不懂。删掉它，重新运行向导。")
    bad = check(cfg)
    if bad: raise SystemExit(f"{path}：{bad}。改好，或者删掉重来。")
    return cfg


def save(path, cfg):
    path = pathlib.Path(path); path.parent.mkdir(parents=True, exist_ok=True)
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w") as f: f.write(json.dumps(cfg, ensure_ascii=False, indent=1) + "\n")


def ask(question, default, good):
    while True:
        got = input(f"{question}\n  回车 = {default or '不要'}：").strip()
        if not got: return default
        v = good(got)
        if v is not None: return v
        print("  这样写不行，再来一次。")


def yes(question, default=False):
    return ask(question + "（y/n）", "y" if default else "n", lambda s: s.lower() if s.lower() in ("y", "n") else None) == "y"


def wizard(old=None):
    cfg = {**DEFAULTS, **(old or {})}
    print("\n下面几个问题只用来生成你这块表的固件，答案留在这台电脑上。\n这里不问钥匙、密码和 Wi-Fi 名。\n")
    cfg["name"] = ask("1. 表盘边上的名字。大写字母、数字和常用汉字，最多 9 个，一个汉字算 2 个；写 - 表示不要名字。", cfg["name"],
                      lambda s: "" if s == "-" else s.upper() if NAME.fullmatch(s.upper()) else None)
    here = posix_tz(os.path.realpath("/etc/localtime"))
    was = cfg["tz"]
    cfg["tz"] = ask("2. 时区。可以写 Europe/Paris 这样的名字。", was if old else here or was, zone)
    lat = ask("3. 纬度，只要整数，用来估算日出日落（表盘上的太阳和月亮）。南半球写负数。\n   只存算好的钟点，不存纬度。", "",
              lambda s: s if re.fullmatch(r"-?\d{1,2}", s) and abs(int(s)) <= 66 else None)
    if lat: cfg["sun"] = sun(int(lat), cfg["tz"])
    elif cfg["tz"] != was: cfg["sun"] = DEFAULTS["sun"]
    cfg["walk_away_lock"] = yes("4. 打开“走远自动上锁”？它还有误锁没解决，建议不开。", cfg["walk_away_lock"])
    cfg["ota_host"] = ask("5. 自动更新的域名。没有自己的更新服务器就不要填。写 - 表示关掉。", cfg["ota_host"],
                          lambda s: "" if s == "-" else s.lower() if HOST.fullmatch(s.lower()) else None)
    return cfg
