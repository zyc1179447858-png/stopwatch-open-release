#!/usr/bin/env python3
"""Chinese numbers are amber too: 三月 三点 三号 三楼 三种 三百 三千 ...
Behaviour test over the production stopwatch_text_color.c (host compiled)."""
import os, subprocess, sys, tempfile
ROOT = os.environ.get("SW_ROOT", os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
M = f"{ROOT}/components/muse"
A = "#FFB"  # prefix check uses the real constant below
HIT = {  # text -> the amber pieces, in order; since 1.2.28 the unit is in its number's colour
 "三月": ["三月"], "三点": ["三点"], "三号": ["三号"], "三楼": ["三楼"], "三种": ["三种"],
 "三百": ["三百"], "三千": ["三千"], "三万": ["三万"], "两百五十": ["两百五十"],
 "一千零一": ["一千零一"], "三千五百块": ["三千五百块"], "十二月十二日": ["十二月", "十二日"],
 "明天下午三点半开会": ["三点"], "晚上十一点": ["十一点"], "下午一点见": ["一点"], "一点半": ["一点"],
 "三点十分": ["三点", "十分"], "十分钟": ["十分钟"], "二零二六年": ["二零二六年"],
 "二十三号": ["二十三号"], "住在三楼": ["三楼"], "三个": ["三个"], "三倍": ["三倍"], "五斤": ["五斤"],
 "三岁": ["三岁"], "第三轮": ["三轮"], "一亿": ["一亿"], "三30": ["30"], "3月12日": ["3月12日"],
 "17轮": ["17轮"], "三度": ["三度"],
}
MISS = ["千万不要忘记", "万一下雨", "十分好看", "早一点睡", "有一点累", "一点也不难", "一起走", "一直在",
        "统一个说法", "星期三点名", "老百姓", "一样", "第一", "三心二意", "百分之百", "一下", "七上八下"]
C = r'''
#include <stdio.h>
#include "stopwatch_text_color.h"
int main(int c,char**v){char o[4096];for(int i=1;i<c;i++){size_t n=stopwatch_color_markup(v[i],o,sizeof o);printf("%s\n",n?o:"<fail>");}return 0;}'''
import re
with tempfile.TemporaryDirectory() as d:
    open(f"{d}/m.c", "w").write(C)
    subprocess.run(["cc", "-std=gnu11", "-Wall", "-Wextra", "-Werror", "-fsanitize=address,undefined", "-I", M, f"{d}/m.c",
                    f"{M}/stopwatch_text_color.c", "-o", f"{d}/m"], check=True)
    amber = re.search(r"STOPWATCH_COLOR_AMBER\s+0x([0-9A-Fa-f]{6})", open(f"{M}/stopwatch_text_color.h").read()).group(1).upper()
    texts = list(HIT) + MISS
    out = subprocess.run([f"{d}/m"] + texts, capture_output=True, text=True, check=True).stdout.split("\n")
bad = 0
for t, o in zip(texts, out):
    got = re.findall(rf"#{amber} ([^#]*)#", o)
    plain = re.sub(r"#[0-9A-F]{6} ([^#]*)#", r"\1", o)
    ok = got == HIT.get(t, []) and plain == t
    bad += not ok
    print(("PASS " if ok else "FAIL ") + t, got)
# The pager breaks lines before colour: a break anywhere must not change what is amber.
with tempfile.TemporaryDirectory() as d:
    open(f"{d}/m.c", "w").write(C.replace('printf("%s\\n",n?o:"<fail>")', 'printf("%s%c",n?o:"<fail>",0)'))
    subprocess.run(["cc", "-std=gnu11", "-fsanitize=address,undefined", "-I", M, f"{d}/m.c", f"{M}/stopwatch_text_color.c", "-o", f"{d}/m"], check=True)
    cases = [(t, t[:k] + "\n" + t[k:]) for t in texts for k in range(1, len(t))] + \
            [(t, "\n".join(t)) for t in texts]
    out = subprocess.run([f"{d}/m"] + [c for _, c in cases], capture_output=True, check=True).stdout.decode().split("\0")
for (t, c), o in zip(cases, out):
    got = "".join(re.findall(rf"#{amber} ([^#]*)#", o)); plain = re.sub(r"#[0-9A-F]{6} ([^#]*)#", r"\1", o)
    if got != "".join(HIT.get(t, [])) or plain != c or re.search(r"#[0-9A-F]{6} [^#]*\n[^#]*#", o):
        bad += 1; print("FAIL broken", repr(c), repr(o))
print("broken-line cases", len(cases))
print(f"fails={bad}"); sys.exit(bad != 0)
