#!/usr/bin/env python3
"""把 StopWatch 的固件从头装出来。

  ./install.sh                 检查电脑、装工具、取源码、问配置、编译、签名，最后问你要不要刷
  ./install.sh check           只检查这台电脑行不行，什么都不装
  ./install.sh config          重新回答配置问题
  ./install.sh build           编译（前面没做的会先补上）
  ./install.sh sign            用你自己的钥匙签名，再过守卫
  ./install.sh test            跑电脑上的测试，不碰手表
  ./install.sh flash           备份，然后刷进手表。每次都要你亲手打字确认
  ./install.sh flash --pictures   连表情图和补充字库一起重写
  ./install.sh me              把配置里的名字、时区、日出日落写进手表，不用重新编译。手表会重启
  ./install.sh pictures        只换表情图，不动程序。配合 --pictures-dir；要你打字确认
  ./install.sh token           把你的 SDK 令牌经 USB 写进手表（输入时不显示）
  ./install.sh keys ...        写转写钥匙、可信设备、家里网关：还能开关“自己的 AI”。参数见 docs/03-钥匙和令牌.md
  ./install.sh restore 备份.bin   把这块表自己的整块备份写回去
  ./install.sh status          做到哪一步了
  ./install.sh uninstall       删掉装的东西。签名钥匙、配置和备份留着

选项：
  --work 目录       装在哪（默认 ~/stopwatch）
  --key-dir 目录    签名钥匙放哪（默认 ~/stopwatch-keys，不要放进源码目录）
  --idf 目录        用已经装好的 ESP-IDF v6.0.3，不再下载
  --font 文件       用你自己的中文字体，不下载霞鹜文楷
  --pictures-dir 目录   用你自己的表情图（做法见 docs/04-换成自己的图和字.md）
  --defaults        不问配置，全用占位默认值
  --new-key         没有签名钥匙时直接生成一把，不再问
  --accept-font-license   表示你已读过并接受霞鹜文楷的 OFL 1.1 许可
  --dry-run         只说会做什么，不做"""
import argparse, getpass, hashlib, json, os, pathlib, platform, re, shlex, shutil, subprocess, sys, tempfile, time, urllib.request

HERE = pathlib.Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path.insert(0, str(HERE))
import configure, keycheck

BASE = json.loads((HERE / "base.json").read_text())
SLOT = BASE["slot_bytes"]
TABLE_AT, NVS_AT, NVS_SIZE, OTADATA_AT, APP_AT, FACES_AT, CATS_AT, CATS_SIZE, FILES_AT = 0x10000, 0x11000, 0xC000, 0x1D000, 0x20000, 0xA20000, 0xC22000, 0xC0000, 0xCE2000


class Stop(Exception):
    """做不下去了：说清楚原因和下一步。"""


def say(*a): print(*a, flush=True)
def step(n, t): say(f"\n[{n}] {t}")


def sha(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for b in iter(lambda: f.read(1 << 20), b""): h.update(b)
    return h.hexdigest()


def release_id():
    """这份发布包的内容指纹：变了就重新准备源码。"""
    h = hashlib.sha256(BASE["sdk_commit"].encode())
    for d in ("patches", "overlay"):
        for p in sorted((ROOT / d).rglob("*")):
            if p.is_file() and p.name != ".DS_Store" and "__pycache__" not in p.parts:
                h.update(str(p.relative_to(ROOT)).encode()); h.update(p.read_bytes())
    return h.hexdigest()[:16]


def rows(table):
    """分区表里的每一行：(类型, 子类型, 地址, 大小)。"""
    out = []
    for i in range(0, len(table) - 31, 32):
        if table[i:i + 2] != b"\xaa\x50": break
        out.append((table[i + 2], table[i + 3], int.from_bytes(table[i + 4:i + 8], "little"), int.from_bytes(table[i + 8:i + 12], "little")))
    return out


class Install:
    def __init__(self, o):
        self.o, self.dry = o, o.dry_run
        self.work = pathlib.Path(o.work).expanduser().resolve()
        self.keys = pathlib.Path(o.key_dir).expanduser().resolve()
        self.sdk, self.esp = self.work / "sdk", self.work / "sdk/esp32"
        self.build, self.out, self.logs = self.esp / "build-open", self.work / "out", self.work / "logs"
        self.config = self.work / "config/config.json"
        self.idf_note = self.work / "config/idf.json"
        self.key, self.pub, self.pin = (self.keys / n for n in ("my-signing-key.pem", "my-public-key.pem", "my-public-key.sha256"))
        self.signed, self.files = self.out / "stopwatch-signed.bin", self.out / "files.bin"
        self.faces, self.cats = self.out / "faces.bin", self.out / "cats.bin"   # 吕布、小猫；两处都空就显示 files 里的图
        own = self.work / "esp-idf"
        note = json.loads(self.idf_note.read_text()) if self.idf_note.exists() else {}
        chosen = o.idf or note.get("idf")
        self.idf = pathlib.Path(chosen).expanduser().resolve() if chosen else own
        self.own_idf = self.idf == own
        self.env = {**os.environ, "GIT_TERMINAL_PROMPT": "0", "PYTHONDONTWRITEBYTECODE": "1"}
        for k in ("PYTHONPATH", "PYTHONHOME", "IDF_PATH", "IDF_PYTHON_ENV_PATH", "VIRTUAL_ENV", "ESP_IDF_VERSION"): self.env.pop(k, None)
        self.env["PATH"] = f"{self.work / 'bin'}{os.pathsep}{self.env['PATH']}"
        if self.own_idf: self.env["IDF_TOOLS_PATH"] = str(self.work / "espressif")

    # ---- 跑命令 ----
    def run(self, cmd, log=None, cwd=None, quiet=False, ok=(0,)):
        """log：输出进日志文件，失败时给最后几行。"""
        cmd = [str(c) for c in cmd]
        if self.dry: say("  会运行：", shlex.join(cmd)); return 0
        if log:
            self.logs.mkdir(parents=True, exist_ok=True); path = self.logs / f"{log}.log"
            with open(path, "w") as f: rc = subprocess.run(cmd, cwd=cwd, env=self.env, stdout=f, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL).returncode
            if rc not in ok:
                say("".join(path.read_text(errors="replace").splitlines(True)[-25:]))
                raise Stop(f"这一步没成，完整记录在 {path}。记录里可能有你的用户名和路径，发给别人前先看一遍。")
            return rc
        rc = subprocess.run(cmd, cwd=cwd, env=self.env, stdout=subprocess.DEVNULL if quiet else None).returncode
        if rc not in ok: raise Stop(f"没成（{rc}）：{shlex.join(cmd[:4])} …")
        return rc

    def net(self, cmd, log):
        """要下载的步骤：断了就再试，一共四次。"""
        for wait in (3, 10, 30, None):
            try: return self.run(cmd, log=log)
            except Stop as e:
                if wait is None: raise Stop(f"{e}\n  试了四次。多半是网络断了：过一会儿再运行一次，已经下好的不会重来。")
                say(f"  这次没成，{wait} 秒后再试……"); time.sleep(wait)

    def idf_cmd(self, words):
        return ["bash", "-c", '. "$0/export.sh" >/dev/null 2>&1 || { echo "打不开 ESP-IDF 环境"; exit 97; }; exec "$@"', self.idf, *words]

    def capture(self, words, idf=True):
        return subprocess.run([str(c) for c in (self.idf_cmd(words) if idf else words)], env=self.env, capture_output=True, text=True, stdin=subprocess.DEVNULL)

    # ---- 第 1 步：这台电脑 ----
    def check(self):
        step(1, "检查这台电脑")
        bad, system = [], platform.system()
        if system not in ("Darwin", "Linux"): bad.append("只支持 macOS；Linux 照理能用，但没有测过。Windows 请用 WSL2，也没有测过。")
        elif system == "Linux": say("  提醒：Linux 上没有测过。")
        for tool, hint in (("git", "macOS 运行 xcode-select --install"), ("cc", "macOS 运行 xcode-select --install"), ("openssl", "用系统的软件管理器装 openssl"), ("bash", "")):
            if not shutil.which(tool): bad.append(f"缺 {tool}。{hint}")
        if system == "Linux":
            for tool in ("cmake", "ninja"):
                if not shutil.which(tool): bad.append(f"缺 {tool}，用系统的软件管理器装。")
        if re.search(r"[^A-Za-z0-9_./~-]", str(self.work)): bad.append(f"安装目录不能有空格、中文或特殊符号：{self.work}。用 --work 换一个。")
        if self.work == pathlib.Path.home() or self.work == pathlib.Path("/") or ROOT == self.work or ROOT in self.work.parents: bad.append("安装目录要单独一个，不能是主目录，也不能在这个发布包里面。")
        if self.keys == self.work or self.work in self.keys.parents or ROOT == self.keys or ROOT in self.keys.parents: bad.append("签名钥匙不能放在安装目录或发布包里：卸载或提交代码时容易出事。用 --key-dir 换一个。")
        at = self.work
        while not at.exists(): at = at.parent
        free, need = shutil.disk_usage(at).free / 1e9, 4 if self.esp.exists() or not self.own_idf else 12
        if free < need: bad.append(f"磁盘只剩 {free:.0f} GB，要留 {need} GB。")
        if bad: raise Stop("\n  ".join(["先解决这些："] + bad))
        say(f"  可以。{system} {platform.machine()}，磁盘剩 {free:.0f} GB，装在 {self.work}")

    # ---- 第 2 步：工具 ----
    def tools(self):
        step(2, "准备工具（第一次约 5 GB，慢的话要半小时以上）")
        py = self.work / "bin/python3"
        if not py.exists():
            found = shutil.which("python3.12") or shutil.which("python3.13")
            if not found and shutil.which("uv"):
                self.run(["uv", "python", "install", "3.12"])
                found = None if self.dry else subprocess.run(["uv", "python", "find", "3.12"], capture_output=True, text=True).stdout.strip()
            if not found and sys.version_info >= (3, 10): found = sys.executable
            if not found and not self.dry:
                raise Stop("编译要用 Python 3.10 或更新的版本。装一个再来，两种办法任选：\n  brew install python@3.12\n  或者先装 uv：https://docs.astral.sh/uv/")
            if self.dry: say(f"  会用 {found or 'uv 装的 Python 3.12'}")
            else:
                py.parent.mkdir(parents=True, exist_ok=True)
                for n in ("python3", "python"):
                    p = py.parent / n
                    p.unlink(missing_ok=True); p.symlink_to(found)
        if self.own_idf and not (self.idf / "export.sh").exists():
            part = self.work / "esp-idf.part"
            g, tag = ["git", "-C", part, "-c", "advice.detachedHead=false"], f"refs/tags/{BASE['idf_tag']}"   # 分几步取：断了能接着来
            if not self.dry: part.mkdir(parents=True, exist_ok=True)
            self.run([*g, "init", "-q"])
            self.net([*g, "fetch", "--depth", "1", BASE["idf_url"], f"+{tag}:{tag}"], "idf-fetch")
            self.run([*g, "remote", "add", "origin", BASE["idf_url"]], log="idf-remote", ok=(0, 3))   # 子模块按它找地址；已经有了也行
            self.run([*g, "checkout", "-q", "-f", tag], log="idf-checkout")
            self.net([*g, "submodule", "update", "--init", "--recursive", "--depth", "1", "--jobs", "4"], "idf-submodules")
            if not self.dry: part.rename(self.idf)
        if not self.dry:
            if not (self.idf / "export.sh").exists(): raise Stop(f"{self.idf} 里没有 ESP-IDF。")
            got = self.capture(["git", "-C", self.idf, "describe", "--tags", "--always"], idf=False).stdout.strip()
            if not got.startswith(BASE["idf_tag"]): raise Stop(f"要 ESP-IDF {BASE['idf_tag']}，{self.idf} 是 {got or '看不出版本'}。")
        ready = not self.dry and self.capture(["idf.py", "--version"]).returncode == 0
        if not ready:
            if not self.own_idf and not self.dry: raise Stop(f"{self.idf} 的工具没装好。在那里运行 ./install.sh esp32s3，或者去掉 --idf 让我装一份。")
            self.net([self.idf / "install.sh", "esp32s3"], "idf-install")
        venv = self.work / "venv"
        if not (venv / "ok").exists():   # 画字、画图、跑测试用
            self.run([py, "-m", "venv", "--clear", venv])
            self.net([venv / "bin/pip", "install", "--disable-pip-version-check", "-q", "pillow==12.0.0", "numpy"], "venv")
            if not self.dry: (venv / "ok").touch()
        if not self.dry:
            self.idf_note.parent.mkdir(parents=True, exist_ok=True)
            self.idf_note.write_text(json.dumps({} if self.own_idf else {"idf": str(self.idf)}) + "\n")
        if not self.dry: say("  工具齐了。")

    # ---- 第 3 步：源码 ----
    def source(self):
        step(3, "取官方源码，加上 StopWatch 的改动")
        want, stamp = release_id(), self.sdk / ".git/stopwatch-release"
        if stamp.exists() and stamp.read_text().strip() == want: say("  已经是这一版。"); return
        if self.sdk.exists():
            if stamp.exists():
                dirty = self.capture(["git", "-C", self.sdk, "status", "--porcelain"], idf=False).stdout.strip()
                say("  源码要换成新的一版" + ("；你改过的文件会留在旧目录里。" if dirty else "。"))
            old = self.work / time.strftime("sdk-old-%Y%m%d-%H%M%S")
            say(f"  旧的挪到 {old}")
            if not self.dry: self.sdk.rename(old)
        url = os.environ.get("STOPWATCH_SDK_URL", BASE["sdk_url"])
        part = self.work / "sdk.part"
        if part.exists() and not self.dry: shutil.rmtree(part)
        g = ["git", "-C", part, "-c", "user.name=stopwatch-setup", "-c", "user.email=setup@localhost", "-c", "core.autocrlf=false"]
        if not self.dry: part.mkdir(parents=True)
        self.run([*g, "init", "-q"]); self.net([*g, "fetch", "-q", "--depth", "1", url, BASE["sdk_commit"]], "sdk-fetch")
        self.run([*g, "checkout", "-q", "--detach", "FETCH_HEAD"])
        if not self.dry:
            got = self.capture(["git", "-C", part, "rev-parse", "HEAD"], idf=False).stdout.strip()
            if got != BASE["sdk_commit"]: raise Stop(f"取到的源码不是说好的那一版：{got}")
        for p in sorted((ROOT / "patches").glob("*.patch")): self.run([*g, "apply", "--whitespace=nowarn", p])
        if self.dry: say("  会把 overlay/ 里的新文件放进去"); return
        shutil.copytree(ROOT / "overlay", part, dirs_exist_ok=True, ignore=shutil.ignore_patterns(".DS_Store", "__pycache__"))
        self.run([*g, "add", "-A"]); self.run([*g, "commit", "-q", "--no-verify", "-m", "StopWatch edition (local, made by the installer)"])
        (part / ".git/stopwatch-release").write_text(want + "\n"); part.rename(self.sdk)
        say("  源码准备好了：", self.sdk)

    # ---- 第 4 步：配置 ----
    def configure(self, again=False):
        step(4, "你的配置")
        cfg = configure.load(self.config)
        if cfg is None or again:
            if self.o.defaults: cfg = dict(configure.DEFAULTS) if cfg is None or again else cfg
            elif self.dry: say("  会问你 5 个问题（名字、时区、纬度、走远上锁、自动更新）"); return
            elif not sys.stdin.isatty(): raise Stop("要问你几个问题，请在终端里运行；或者加 --defaults 用占位默认值。")
            else: cfg = configure.wizard(cfg)
            if not self.dry: configure.save(self.config, cfg)
        if self.dry: say("  会用", "占位默认值" if cfg == configure.DEFAULTS else self.config); return
        if self.esp.exists():
            h, text = self.esp / "components/muse/stopwatch_user_config_local.h", configure.header(cfg)
            if not h.exists() or h.read_text() != text: h.write_text(text)
            local = self.esp / "sdkconfig.realtime.local"
            if not local.exists(): shutil.copy(self.esp / "sdkconfig.realtime.local.example", local)
        say(f"  名字 {cfg['name'] or '（不要）'}；走远上锁{'开' if cfg['walk_away_lock'] else '关'}；自动更新{'开' if cfg['ota_host'] else '关'}。想改：./install.sh config")

    # ---- 第 5 步：字库和图 ----
    def font_file(self):
        if self.o.font:
            p = pathlib.Path(self.o.font).expanduser().resolve()
            if not p.is_file() and not self.dry: raise Stop(f"没有这个字体文件：{p}")
            return p
        p = self.work / "fonts/LXGWWenKai-Medium.ttf"
        if p.exists() and sha(p) == BASE["font_sha256"]: return p
        say("  中文字用霞鹜文楷（LXGW WenKai），许可是 SIL OFL 1.1：可以免费用，再分发时有命名和附带许可的要求。\n"
            "  全文：https://github.com/lxgw/LxgwWenKai/blob/main/OFL.txt\n  不想用它，就加 --font 指一个你自己有权使用的中文字体。")
        if self.dry: say("  会下载：", BASE["font_url"]); return p
        if not self.o.accept_font_license:
            if not sys.stdin.isatty(): raise Stop("下载字体前要你同意许可：在终端里运行，或者加 --accept-font-license。")
            if input("  同意就打 y：").strip().lower() != "y": raise Stop("没下载字体。可以用 --font 指一个别的。")
        p.parent.mkdir(parents=True, exist_ok=True); part = p.with_suffix(".part")
        try:
            with urllib.request.urlopen(BASE["font_url"], timeout=60) as r, open(part, "wb") as f: shutil.copyfileobj(r, f)
        except OSError as e: raise Stop(f"字体没下载下来（{e}）。检查网络再来，或者用 --font。")
        if sha(part) != BASE["font_sha256"]: part.unlink(); raise Stop("下载的字体和记录的指纹不一样，没有用它。")
        part.rename(p); return p

    def assets(self):
        step(5, "生成字库和表情图")
        font, py, t = self.font_file(), self.work / "venv/bin/python", self.esp / "tools/muse"
        F = self.esp / "components/muse/fonts"
        names = [*(f"stopwatch_font_{n}.c" for n in ("cjk_32", "cjk_40", "a_20", "a_48", "a_96")), *(f"stopwatch_ui_{n}.c" for n in (14, 16, 20, 28)),
                 *(f"type/stopwatch/muse_font_{n}_466.c" for n in "time date title conn row label value small digit".split())]
        if not self.dry and not (self.esp / "managed_components/lvgl__lvgl").exists():   # 图标要从 LVGL 里抄，先让 ESP-IDF 把它取来
            for n in names:
                p = F / n; p.parent.mkdir(exist_ok=True)
                if not p.exists(): p.touch()
        if self.dry or not (self.esp / "managed_components/lvgl__lvgl").exists(): self.idf_py("reconfigure", log="configure")
        stamp = self.out / "fonts.stamp"
        want = None if self.dry else " ".join([sha(font), sha(t / "gen_stopwatch_cjk_fonts.py"), sha(t / "gen_stopwatch_ui_fonts.py")])
        if self.dry or not stamp.exists() or stamp.read_text() != want or any(not (F / n).exists() or not (F / n).stat().st_size for n in names):
            say("  画字，约一两分钟……")
            self.run([py, t / "gen_stopwatch_cjk_fonts.py", font], log="fonts")
            self.run([py, t / "gen_stopwatch_ui_fonts.py", font], log="ui-fonts")
            if not self.dry: self.out.mkdir(exist_ok=True); stamp.write_text(want)
        if not self.dry: self.out.mkdir(exist_ok=True)
        pics = self.pack_pictures(py, t)
        self.run([py, t / "pack_font.py", font, self.out / "extra.swgf"], log="extra-font")
        self.run([py, t / "pack_font.py", "--files", self.out / "idle.bani", self.out / "extra.swgf", self.files], log="files-image")
        if not self.dry: say("  字库和表情图好了。图在", pics)

    def pack_pictures(self, py, t):
        """没指定：自带的吕布和小猫，各放一处，在手表设置里选。自己的目录：只放你这套。里面有 colours.json 是一整套连着动的图，别的是六种表情。"""
        mine = pathlib.Path(self.o.pictures_dir).expanduser().resolve() if self.o.pictures_dir else None
        reel = mine if mine and (mine / "colours.json").exists() else None if mine else t / "lvbu"
        if mine and not reel and not self.dry and not (mine / "inputs/idle.png").exists(): raise Stop(f"这里没有表情图：{mine}。要有 inputs/idle.png，或者 colours.json。")
        still = mine if mine and not reel else self.work / "pictures"
        if still != mine: self.run([py, t / "make_placeholder_face.py", still], quiet=True)   # 动图读不出来时垫底，也是给人照着画的样子
        self.run([py, "-W", "ignore", t / "pack_idle_face.py", still, self.out / "idle.bani"], log="pictures")
        if reel: self.run([py, "-W", "ignore", t / "pack_reel.py", reel, self.faces], log="reel")
        if not mine:
            packs = [self.out / f"cats-{n}.bani" for n in (1, 2, 3)]   # 两只一起、各自一只：点一下换
            for n, p in enumerate(packs, 1): self.run([py, "-W", "ignore", t / "pack_idle_face.py", t / f"cats/{n}", p], log=f"cats-{n}")
            self.run([py, self.esp / "tools/sw_face_packs.py", *packs, "-o", self.cats, "--limit", hex(CATS_SIZE - 4096)], log="cats")
        if not self.dry:
            for p, there in ((self.faces, reel), (self.cats, not mine)):   # 后面留一块空的：上次多放的一套不会又冒出来
                b = p.read_bytes() if there else b""; p.write_bytes(b + b"\xff" * (-len(b) % 4096 + 4096))
        return mine or f"{t / 'lvbu'} 和 {t / 'cats'}"

    # ---- 第 6 步：编译 ----
    def idf_py(self, action, log):
        b = self.build.name
        self.run(self.idf_cmd(["idf.py", "-B", b, "-DIDF_TARGET=esp32s3", f"-DSDKCONFIG={b}/sdkconfig",
                               "-DSDKCONFIG_DEFAULTS=sdkconfig.defaults;devices/sdkconfig.muse;devices/sdkconfig.muse-m5stack-stopwatch;sdkconfig.realtime.local", action]), log=log, cwd=None if self.dry else self.esp)

    def compile(self):
        step(6, "编译（第一次要几分钟到十几分钟）")
        sdkconfig, local = self.build / "sdkconfig", self.esp / "sdkconfig.realtime.local"
        if sdkconfig.exists() and local.stat().st_mtime > sdkconfig.stat().st_mtime: sdkconfig.unlink()   # 默认值改过，旧的会盖住它
        made, hidden = self.build / "muse-gadget.bin", self.build / "muse-gadget.bin.dev-signed-NOT-FLASHABLE"
        if hidden.exists() and not self.dry: hidden.replace(made)   # 上次改了名，编译工具要认得它才能接着编
        try: self.idf_py("build", log="build")
        finally:
            if made.exists(): made.replace(hidden)   # 公开的开发钥匙签的，不管成没成都不能留着这个名字
        if self.dry: return
        b = self.build / "muse-gadget-unsigned.bin"
        if not b.exists(): raise Stop(f"没有编译出固件：{b}")
        text = sdkconfig.read_text()
        for k in ("CONFIG_SECURE_BOOT=y", "CONFIG_SECURE_FLASH_ENC_ENABLED=y"):
            if k in text.splitlines(): raise Stop(f"配置里打开了 {k}，它会永久改动芯片。这套安装不做这件事，停。")
        say(f"  编译好了，{b.stat().st_size:,} 字节；程序区一共 {SLOT:,} 字节，用了 {b.stat().st_size * 100 // SLOT}%。")

    # ---- 第 7 步：签名 ----
    def own_key(self):
        if self.key.exists(): return
        if self.pin.exists(): raise Stop(f"{self.key} 不见了，但指纹还在。手表认的是原来那把，请从你的离线备份里找回来。\n  真的丢了：把 {self.keys} 整个改名留着，再来生成新的；之后第一次更新要走 USB。")
        say(f"  还没有签名钥匙。要生成一把，放在 {self.keys}，只有你能读。\n  手表以后只认这把钥匙签的更新：生成后请离线备份，不要发给任何人，也不要放进代码仓库。")
        if self.dry: say("  会生成一把 RSA-3072 钥匙"); return
        if not self.o.new_key:
            if not sys.stdin.isatty(): raise Stop("没有签名钥匙。在终端里运行，或者加 --new-key。")
            if input("  现在生成？打 y：").strip().lower() != "y": raise Stop(f"没有生成。已有自己的钥匙就放到 {self.key}（RSA-3072，PEM）。")
        self.keys.mkdir(parents=True, exist_ok=True); self.keys.chmod(0o700)
        old = os.umask(0o077)
        try: self.run(self.idf_cmd(["espsecure", "generate-signing-key", "--version", "2", "--scheme", "rsa3072", self.key]), quiet=True)
        finally: os.umask(old)
        self.key.chmod(0o600)

    def sign(self):
        step(7, "用你自己的钥匙签名")
        unsigned = self.build / "muse-gadget-unsigned.bin"
        if not self.dry and not unsigned.exists(): raise Stop("还没编译。先运行 ./install.sh build")
        self.own_key()
        if self.dry: say("  会签名，并用守卫查一遍"); return
        if self.key.stat().st_mode & 0o077: raise Stop(f"别人也能读你的钥匙。先运行 chmod 600 {self.key}")
        r = self.capture(["openssl", "pkey", "-in", self.key, "-pubout"], idf=False)
        if r.returncode: raise Stop("这把钥匙读不出来。要 RSA-3072、PEM 格式、不带密码。")
        der = subprocess.run(["openssl", "pkey", "-pubin", "-outform", "DER"], input=r.stdout.encode(), capture_output=True).stdout
        mark = hashlib.sha256(der).hexdigest()
        if self.pin.exists():
            if self.pin.read_text().strip() != mark: raise Stop("这把钥匙和上次用的不是同一把。手表只认原来那把，停。")
        else: self.pin.write_text(mark + "\n")
        self.pub.write_text(r.stdout)
        self.out.mkdir(exist_ok=True); part = self.out / "signing.bin"; part.unlink(missing_ok=True)
        self.run(self.idf_cmd(["espsecure", "sign-data", "--version", "2", "--keyfile", self.key, "--output", part, unsigned]), log="sign")
        part.replace(self.signed)
        self.guard("check")
        say("  签好了：", self.signed)

    def guard(self, mode, extra=(), command=()):
        self.run(self.idf_cmd(["python", self.esp / "tools/stopwatch_ota_guard.py", mode, "--image", self.signed, "--public-key", self.pub,
                               "--pin-sha256", self.pin.read_text().strip(), "--partition-size", hex(SLOT),
                               *(w for p in extra for w in ("--allow-extra-bin", p)), *(["--", *command] if command else [])]),
                 log=None if mode == "run" else "guard")

    # ---- 刷机 ----
    def port(self):
        ports = [os.environ["PORT"]] if os.environ.get("PORT") else sorted(str(p) for g in ("cu.usbmodem*", "ttyACM*") for p in pathlib.Path("/dev").glob(g))
        if not ports: raise Stop("没看到手表。用能传数据的 USB 线接上，把手表点亮，再来。")
        if len(ports) > 1: raise Stop("接了不止一个 USB 串口，拔掉别的，或者指明：PORT=/dev/… ./install.sh flash\n  " + "\n  ".join(ports))
        if shutil.which("lsof") and subprocess.run(["lsof", ports[0]], capture_output=True).stdout: raise Stop("有别的程序占着串口，先关掉它。")
        return ports[0]

    def esptool(self, port, *words): return ["python", "-m", "esptool", "--chip", "esp32s3", "--port", port, "--baud", "460800", *words]

    def watch(self, port):
        """这块芯片的号；型号、容量、熔丝有一项不对就停。只读。"""
        r = self.capture(self.esptool(port, "--after", "no-reset", "flash-id")); text = r.stdout + r.stderr
        if r.returncode: raise Stop("连不上手表。换根线、换个口，再试。\n" + text[-600:])
        mac = re.search(r"^MAC:\s*((?:[0-9a-f]{2}:){5}[0-9a-f]{2})\s*$", text, re.M | re.I)
        if "ESP32-S3" not in text or not re.search(r"flash size:\s*16MB", text, re.I) or not mac: raise Stop("这不像是 StopWatch（要 ESP32-S3、16MB）。没有写任何东西。")
        s = self.capture(self.esptool(port, "--after", "no-reset", "get-security-info")); text = s.stdout + s.stderr
        if s.returncode or not re.search(r"Secure Boot:\s*Disabled", text) or not re.search(r"Flash Encryption:\s*Disabled", text): raise Stop("这块芯片开了安全启动或闪存加密，或者读不出来。这套安装不能碰它，停。")
        return mac.group(1).replace(":", "").lower()

    def layout(self, port, tmp):
        """update：已经是这套分区；widen：这套早先的分区，程序区是两格 6 MB；muse：官方 Muse 的分区；other：原厂或别的。"""
        got = pathlib.Path(tmp) / "table.bin"
        r = self.capture(self.esptool(port, "--after", "no-reset", "read-flash", hex(TABLE_AT), "0xC00", str(got)))
        if r.returncode or not got.exists(): raise Stop("读不出手表的分区表，停。没有写任何东西。")
        data, ours = got.read_bytes(), (self.build / "partition_table/partition-table.bin").read_bytes()
        if data[:len(ours)] == ours or data == ours[:len(data)]: return "update"
        was = [r for r in rows(ours) if r[0] and r[2] != FACES_AT] + [(0, 0x10, APP_AT, 0x600000), (0, 0x11, 0x620000, 0x600000)]   # 别的分区一个都没挪
        if sorted(rows(data)) == sorted(was): return "widen"
        row = b"\xaa\x50\x01\x02" + NVS_AT.to_bytes(4, "little") + NVS_SIZE.to_bytes(4, "little")
        return "muse" if data.startswith(row) else "other"

    def backup(self, port, mac):
        """每次写入之前都整块重读一份 16 MB，并让芯片自己核对（verify-flash）。备份不成 = 不写。"""
        d = pathlib.Path.home() / ".local/share/muse-gadgets/backups"; d.mkdir(parents=True, exist_ok=True); d.chmod(0o700)
        path = d / f"stopwatch-{time.strftime('%Y%m%d-%H%M%S')}-{mac}.bin"
        say("  先把整块闪存备份下来，约两三分钟，别拔线……")
        old = os.umask(0o077)
        try:
            self.run(self.idf_cmd(self.esptool(port, "--after", "no-reset", "read-flash", "0x0", hex(1 << 24), path)), log="backup")
            if not path.exists() or path.stat().st_size != 1 << 24: raise Stop(f"备份不完整（应该正好 16 MB）：{path}。没有写任何东西。")
            self.run(self.idf_cmd(self.esptool(port, "--after", "no-reset", "verify-flash", "0x0", path)), log="backup-verify")
        except Stop as e: raise Stop(f"整块备份没做成或者对不上，不能写。没有写任何东西。\n  {e}")
        finally: os.umask(old)
        digest = sha(path); (path.parent / (path.name + ".sha256")).write_text(f"{digest}  {path.name}\n")
        say(f"  备份好了，并和手表里的逐块核对过：{path}\n  sha256 {digest}")
        return path

    def reset_watch(self, port):
        """查完不写的时候让手表重启回正常（前面的读取都没让它重启）。"""
        self.capture(self.esptool(port, "--after", "hard-reset", "chip-id"))

    def key_check(self, port, saved):
        """写入之前：表里正在运行的程序认哪把钥匙，和本包要用的（my-public-key.sha256）比。不一致就硬停。"""
        mine = self.pin.read_text().strip()
        verdict, info = keycheck.decide(*keycheck.from_image(saved), mine)
        say(f"  钥匙核对：{verdict}（分区表 {info.get('table_at', '?')}，正在运行 {info.get('running_app', '?')}）")
        if verdict in keycheck.ALLOW: say(keycheck.explain(verdict, info, mine)); return verdict
        self.reset_watch(port)
        raise Stop(keycheck.explain(verdict, info, mine))

    def typed(self, words):
        if not sys.stdin.isatty(): raise Stop("刷机要你亲手确认，请在终端里运行。")
        if input(f"  确定就照着打这几个字：{words}\n  > ").strip() != words: raise Stop("没有刷。手表里的程序没动。")

    def flash(self):
        step(8, "刷进手表")
        if self.dry: say("  会先查芯片、读分区表、备份整块闪存，再请你打字确认，然后经守卫刷入"); return
        need = [self.signed, self.pub, self.pin, self.files, self.faces, self.cats, self.build / "partition_table/partition-table.bin"]
        if not all(p.exists() for p in need): raise Stop("固件还没准备好。先运行 ./install.sh")
        if self.signed.stat().st_mtime < (self.build / "muse-gadget-unsigned.bin").stat().st_mtime: raise Stop("重新编译过，还没签名。先运行 ./install.sh sign")
        self.guard("check")
        port = self.port(); mac = self.watch(port)
        with tempfile.TemporaryDirectory() as tmp: kind = self.layout(port, tmp)
        saved = self.backup(port, mac)
        self.key_check(port, saved)   # 写入任何字节之前
        otadata, table, boot = self.build / "ota_data_initial.bin", self.build / "partition_table/partition-table.bin", self.build / "bootloader/bootloader.bin"
        parts, extra = [(OTADATA_AT, otadata), (APP_AT, self.signed)], [otadata]
        old = kind in ("update", "widen")
        if not old: parts = [(0, boot), (TABLE_AT, table)] + parts; extra += [boot, table]
        elif kind == "widen": parts.insert(0, (TABLE_AT, table)); extra.append(table)
        if kind != "update" or self.o.pictures: parts += [(FACES_AT, self.faces), (CATS_AT, self.cats)]; extra += [self.faces, self.cats]
        if not old or self.o.pictures: parts.append((FILES_AT, self.files)); extra.append(self.files)
        say("\n  要写进去的：\n" + "\n".join(f"    {a:#09x}  {p.name}  {p.stat().st_size:,} 字节" for a, p in parts))
        say(f"  整块备份在 {saved}。里面有这块表的身份和配网信息，不要发给别人。")
        if kind == "widen": say("  这块表的程序区还是两格 6 MB，这次合成一格 10 MB，空出 2 MB 放会动的表情；空着的应用区放小猫。别的分区不挪。")
        if old: say("  这块表已经装过这套固件：配对、Wi-Fi、写过的钥匙都留着。"); self.typed("刷入")
        else:
            say("  这是第一次从" + ("官方 Muse 固件" if kind == "muse" else "原厂或别的固件") + "换过来。\n"
                "  注意：这条路照着官方文档写，但本项目还没有在原厂手表上实测过。\n  原来的程序会被换掉；想回去，只能用上面那份备份。")
            if kind == "other": say("  原来的设置区会先清空。")
            self.typed("我有备份，第一次刷入")
        if self.watch(port) != mac: raise Stop("手表换了一块？没有写任何东西。")
        if kind == "other": self.run(self.idf_cmd(self.esptool(port, "--after", "no-reset", "erase-region", hex(NVS_AT), hex(NVS_SIZE))))
        self.guard("run", extra, ["python", "-m", "esptool", "--chip", "esp32s3", "--port", port, "--baud", "460800", "write-flash", "--flash-mode", "dio", "--flash-freq", "80m", "--flash-size", "keep",
                                  *(str(w) for a, p in parts for w in (hex(a), p))])
        say("\n  写完并校验过了。接着看手表：能不能亮、表盘出不出来。"
            + ("" if old else "\n  然后：1) ./install.sh token 写 SDK 令牌；2) 手机 Muse 应用里配对；3) 想按住说话转文字，再写转写钥匙。见 docs/03-钥匙和令牌.md"))

    def pictures(self):
        """只重写放图的三块：程序、设置都不碰。"""
        if not self.dry and not (self.out / "extra.swgf").exists(): raise Stop("还没有补充字库。先运行 ./install.sh build")
        step("换图", "只重写放表情图的地方")
        py, t = self.work / "venv/bin/python", self.esp / "tools/muse"
        self.pack_pictures(py, t)
        self.run([py, t / "pack_font.py", "--files", self.out / "idle.bani", self.out / "extra.swgf", self.files], log="files-image")
        if self.dry: say("  会查芯片、读分区表、备份，再请你打字确认，然后只写这三块"); return
        say(f"  打包好了：连着动的 {self.faces.stat().st_size:,} 字节，小猫 {self.cats.stat().st_size:,} 字节，六种表情 {(self.out / 'idle.bani').stat().st_size:,} 字节。")
        port = self.port(); mac = self.watch(port)
        with tempfile.TemporaryDirectory() as tmp: kind = self.layout(port, tmp)
        if kind != "update": raise Stop("这块表里还不是现在这版固件，先 ./install.sh flash。")
        saved = self.backup(port, mac)
        say(f"  只写放图的三块：{FACES_AT:#x}、{CATS_AT:#x} 和 {FILES_AT:#x}。程序、配对、Wi-Fi 都不动。整块备份在 {saved}。"); self.typed("换图")
        if self.watch(port) != mac: raise Stop("手表换了一块？没有写任何东西。")
        self.run(self.idf_cmd(self.esptool(port, "write-flash", "--flash-mode", "dio", "--flash-freq", "80m", "--flash-size", "keep", hex(FACES_AT), self.faces, hex(CATS_AT), self.cats, hex(FILES_AT), self.files)))
        say("  写完并校验过了。看看手表上的表情。")

    def me(self):
        step("名字和时区", "写进手表，不用重新编译")
        cfg = configure.load(self.config)
        if cfg is None: raise Stop("还没有配置。先运行 ./install.sh config")
        say(f"  名字 {cfg['name'] or '（不要）'}；时区 {cfg['tz']}。日出日落一起写。")
        if self.dry: return
        line = json.dumps({k: cfg[k] for k in ("name", "tz", "sun")}) + "\n"
        r = subprocess.run([sys.executable, str(self.esp / "tools/sw_prov.py"), "me"], input=line, text=True)
        if r.returncode: raise Stop("没写进去。手表上面那句话说了为什么；手表里的固件太旧也会这样。")

    def restore(self):
        step("恢复", "把整块备份写回手表")
        src = pathlib.Path(self.o.args[0]).expanduser().resolve() if len(self.o.args) == 1 else None
        if not src or not src.is_file(): raise Stop("要给一个备份文件：./install.sh restore 备份.bin")
        if src.stat().st_size != 1 << 24: raise Stop("这不是整块备份（应该正好 16 MB）。")
        if self.dry: say("  会核对芯片号，请你打字确认，再写回"); return
        port = self.port(); mac = self.watch(port)
        if not src.stem.endswith(mac): raise Stop("文件名里的芯片号和接着的这块表对不上。只能用这块表自己的备份。")
        say("  整块闪存会变回备份时的样子，之后的设置都会没有。\n  注意：写回这一步没有在真机上实测过。"); self.typed("恢复备份")
        if self.watch(port) != mac: raise Stop("手表换了一块？没有写任何东西。")
        self.backup(port, mac)   # 写回之前，先把现在的样子也整块存一份
        self.run(self.idf_cmd(self.esptool(port, "write-flash", "0", src)))
        say("  写完并校验过了。")

    # ---- 刷完以后 ----
    def token(self):
        step("令牌", "把 SDK 令牌写进手表")
        say("  令牌要你自己去 https://gadgets.muse.ai/settings/sdk-tokens 申请，用之前先读它的条款。\n  它只属于你：不要公开，不要写进代码。")
        if self.dry: return
        if not sys.stdin.isatty(): raise Stop("请在终端里运行。")
        port = self.port(); t = getpass.getpass("  令牌（不显示）：").strip()
        if not re.fullmatch(r"mgst_[A-Za-z0-9_-]+", t): raise Stop("格式不对，应该是 mgst_ 开头。没有写。")
        sys.path.insert(0, str(self.esp / "tools"))
        import sw_prov
        w = sw_prov.Watch(port)
        try:
            w.send(">sdk_token=" + t); del t
            buf, end = b"", time.time() + 8
            while time.time() < end and not re.search(rb"@sdk_token [^\r\n]*[\r\n]", buf): buf += w.read()
        finally: os.close(w.fd)
        m = re.search(rb"@sdk_token ([a-z ]+)", buf); got = m.group(1).decode() if m else ""
        if got.strip() != "ok": raise Stop({"error invalid": "手表说令牌不对。", "error storage": "手表没存进去。"}.get(got.strip(), "手表没回话。点亮它再试。"))
        say("  写进去了，手表会重启。以前配对过的，要重新配对才会用新令牌。")

    def prov(self):
        self.need_source(); self.run([sys.executable, self.esp / "tools/sw_prov.py", *self.o.args], ok=(0, 1))

    def need_source(self):
        if not self.esp.exists() and not self.dry: raise Stop("还没装。先运行 ./install.sh")

    def test(self):
        step("测试", "跑电脑上的测试，约两三分钟，不碰手表")
        self.need_source(); os.environ["STOPWATCH_GATEWAY"] = str(ROOT / "gateway")   # 换 AI 的测试要连真的网关程序
        rc = self.run([self.work / "venv/bin/python", self.esp / "tools/run_host_tests.py", *self.o.args], ok=(0, 1))
        if rc: raise Stop("有新的失败：先别刷。")

    def status(self):
        cfg = self.config.exists()
        for n, ok in (("工具", (self.work / "venv/ok").exists()), ("源码", self.esp.exists()), ("配置", cfg), ("字库和图", self.files.exists()),
                      ("固件", (self.build / "muse-gadget-unsigned.bin").exists()), ("签名钥匙", self.key.exists()), ("签好的固件", self.signed.exists())):
            say(f"  {'好了' if ok else '还没'}  {n}")
        say(f"  装在 {self.work}；钥匙在 {self.keys}")

    def uninstall(self):
        step("卸载", "删掉装的东西")
        names = ["esp-idf", "esp-idf.part", "espressif", "sdk", "sdk.part", "venv", "bin", "fonts", "out", "logs"]
        there = [self.work / n for n in names if (self.work / n).exists()]
        if not there: say("  没有要删的。"); return
        say("  会删：\n" + "\n".join(f"    {p}" for p in there))
        say(f"  会留：{self.keys}（签名钥匙）、{self.work / 'config'}、{self.work / 'pictures'}、旧源码 sdk-old-*、~/.local/share/muse-gadgets/backups（手表备份）")
        if self.dry: return
        self.typed("卸载")
        for p in there: shutil.rmtree(p)
        say("  删好了。手表里的程序没动。")

    def everything(self):
        self.check(); self.tools(); self.source(); self.configure(); self.assets(); self.compile(); self.sign()
        if self.dry: self.flash(); return
        say("\n固件准备好了，手表还没动。")
        if sys.stdin.isatty() and configure.yes("现在接上手表刷机？会先备份，再请你确认一次。"): self.flash()
        else: say("想刷的时候：./install.sh flash")


def main():
    a = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter, usage="./install.sh [命令] [选项]", add_help=False)
    a.add_argument("-h", "--help", action="store_true"); a.add_argument("command", nargs="?", default="all"); a.add_argument("args", nargs="*")
    a.add_argument("--work", default="~/stopwatch"); a.add_argument("--key-dir", default="~/stopwatch-keys")
    for n in ("--idf", "--font", "--pictures-dir"): a.add_argument(n)
    for n in ("--defaults", "--new-key", "--accept-font-license", "--dry-run", "--pictures"): a.add_argument(n, action="store_true")
    o = a.parse_args()
    if o.help: print(__doc__); return 0
    w = Install(o)
    todo = {"all": [w.everything], "check": [w.check], "config": [w.check, lambda: w.configure(True)],
            "build": [w.check, w.tools, w.source, w.configure, w.assets, w.compile], "sign": [w.check, w.sign],
            "flash": [w.check, w.flash], "pictures": [w.need_source, w.pictures], "me": [w.need_source, w.me], "token": [w.need_source, w.token], "keys": [w.prov], "restore": [w.need_source, w.restore],
            "test": [w.test], "status": [w.status], "uninstall": [w.uninstall]}.get(o.command)
    if not todo: print(__doc__); return 2
    try:
        for t in todo: t()
        return 0
    except Stop as e: say(f"\n停：{e}"); return 1
    except (KeyboardInterrupt, EOFError): say("\n停：你中断了。再运行一次会接着做。"); return 130


if __name__ == "__main__": sys.exit(main())
