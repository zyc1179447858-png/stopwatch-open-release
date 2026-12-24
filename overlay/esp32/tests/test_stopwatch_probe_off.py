#!/usr/bin/env python3
"""The PCM probe is compiled out unless SW_DICT_PROBE_ENABLE=1 is passed:
preprocess the production guards, not just grep."""
import os, re, subprocess, sys
ROOT = os.environ.get("SW_ROOT", os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
M = f"{ROOT}/components/muse"
def guard(path, start, flags):
    s = open(f"{M}/{path}").read()
    i = s.index(start); block = s[i:s.index("#endif", i) + 6]
    block = re.sub(r'#include "(?!stopwatch_dict_probe)[^"]*"', "", block)
    r = subprocess.run(["cc", "-E", "-P", "-I", M, "-DCONFIG_MUSE_BOARD_M5STACK_STOPWATCH=1", "-DCONFIG_LV_USE_SNAPSHOT=1",
                        "-DCONFIG_MUSE_LATEST_REPLY=1", *flags, "-xc", "-"], input=block + "\nprobe=SW_DICT_PROBE\n",
                       capture_output=True, text=True)
    return r.stdout.strip().split("\n")[-1]
G = "#if CONFIG_MUSE_BOARD_M5STACK_STOPWATCH && CONFIG_LV_USE_SNAPSHOT\n"
fails = 0
def chk(n, c):
    global fails; fails += not c; print(("PASS " if c else "FAIL ") + n)
chk("session: off by default", guard("muse_chat_session.cpp", G, []) == "probe=0")
chk("session: explicit bench build only", guard("muse_chat_session.cpp", G, ["-DSW_DICT_PROBE_ENABLE=1"]) == "probe=1")
i = open(f"{M}/muse_input.c").read()
j = i.index("static bool stopwatch_bench_dict_wired(char *line, bool whole)\n{")
chk("console: dict.* gated by the same switch", "#if SW_DICT_PROBE_ENABLE" in i[i.rindex("/* dict.begin", 0, j) - 120:j])
print("fails", fails); sys.exit(fails != 0)
