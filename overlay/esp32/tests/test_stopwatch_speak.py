#!/usr/bin/env python3
"""What a reply is turned into before it is read aloud (stopwatch_speak_core.c)."""
import pathlib, subprocess, sys, tempfile
M = pathlib.Path(__file__).resolve().parents[1] / "components/muse"
CASES = [("下午3:30去拿", "下午三点三十分去拿"), ("10:00开会", "十点开会"), ("7:05出门", "七点零五分出门"), ("3:30-4:15", "三点三十分到四点十五分"), ("比分25:70", "比分25:70"),
 ("【导航】Alpha 站｜约 48 分钟\n左转｜300 米｜Cedar St｜过马路后\n到达｜｜目的地", "导航，Alpha 站，约 48 分钟。左转，300 米，Cedar St，过马路后。到达，目的地"), ("还剩20%", "还剩百分之二十"), ("涨了3.5%，", "涨了百分之三点五，"), ("10%-20%", "百分之十到百分之二十"), ("$38.50。", "三十八点五元。"), ("$1,200", "一千二百元"), ("$5万", "五万元"), ("US$12", "十二美元"),
 ("-5度", "零下五度"), ("最低-12°C", "最低零下十二度"), ("25℃", "二十五度"), ("A-5度", "A-5度"), ("取件码4827", "取件码4827"), ("45分钟", "45分钟"), ("$105", "一百零五元"), ("$10010", "一万零一十元"), ("$0.99", "零点九九元"),
 ("**重点**：`code`", "重点：code"), ("# 标题\n- 第一\n- 第二", "标题。第一。第二"), ("好的！\n走吧", "好的！走吧"), ("看 https://a.com/x?y=1 吧", "看 链接 吧"), ("好😀的☀️", "好的"), ("$", ""), ("%", ""), ("", ""), ("\n\n", "")]
C = r'''
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include "stopwatch_speak_core.h"
int main(int c,char**v){ if(c==2){ size_t n=strlen(v[1]); char*in=malloc(n+1); memcpy(in,v[1],n+1);
  for(size_t cap=1;cap<200;cap++){char*o=malloc(cap);size_t k=sw_speak_text(in,o,cap);if(k>=cap||o[k]||strlen(o)!=k)return 3;for(size_t i=0;i<k;){unsigned char b=o[i];int l=b<0x80?1:b<0xE0?2:b<0xF0?3:4;if((b&0xC0)==0x80||i+l>k)return 4;i+=l;}free(o);}
  char*o=malloc(4096);sw_speak_text(in,o,4096);fputs(o,stdout);free(o);free(in);return 0;}
 char bad[]={'a',(char)0xE5,(char)0xA5,0},o[16];sw_speak_text(bad,o,sizeof o);return strcmp(o,"a")!=0;}
'''
bad = 0
with tempfile.TemporaryDirectory() as d:
    pathlib.Path(d, "t.c").write_text(C)
    r = subprocess.run(["cc", "-std=gnu11", "-Wall", "-Wextra", "-Werror", "-fsanitize=address,undefined", f"-I{M}", f"{d}/t.c", str(M / "stopwatch_speak_core.c"), "-o", f"{d}/t"], capture_output=True, text=True)
    if r.returncode: print("FAIL build\n" + r.stderr[:1500]); sys.exit(1)
    for a, want in CASES:
        r = subprocess.run([f"{d}/t", a], capture_output=True, text=True); ok = r.returncode == 0 and r.stdout == want; bad += not ok
        print(("PASS " if ok else "FAIL ") + repr(a) + " -> " + repr(r.stdout) + ("" if ok else f" want {want!r} rc={r.returncode} {r.stderr[:300]}"))
    ok = subprocess.run([f"{d}/t"]).returncode == 0; bad += not ok; print("PASS" if ok else "FAIL", "a cut character is dropped")
print(f"fails={bad}"); sys.exit(bool(bad))
