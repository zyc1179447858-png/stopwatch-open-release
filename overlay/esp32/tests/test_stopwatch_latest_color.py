#!/usr/bin/env python3
import pathlib,subprocess,sys,tempfile,re
root=pathlib.Path(__file__).resolve().parents[1]; M=root/"components/muse"
s=(M/"muse_latest_reply.c").read_text(); c=(M/"stopwatch_text_color.c").read_text(); h=(M/"stopwatch_text_color.h").read_text()
fails=[]
def chk(n,ok):
 print(("OK  " if ok else "FAIL"),n)
 if not ok: fails.append(n)
chk("ex api", "stopwatch_color_markup_ex" in h)
chk("spans psram static", "s_spans[1024]" in c and "EXT_RAM_BSS_ATTR" in c and not re.search(r"^\s+Span spans\[",c,re.M))
chk("warm+recolor", "stopwatch_color_markup(text, coloured" in s and "STOPWATCH_COLOR_WARM" in s and "lv_label_set_recolor" in s)
chk("bench color/hash", "ui.reply=test-color" in s and "ui.reply=test-hash" in s)
chk("no lavender body", s.count("0xd8d2ff")<=2)
chk("empty bench", "ui.reply=test-empty" in s and "ui.reply=test-restore" in s)
chk("shared no-reply", s.count("show_no_reply(")>=3)
a8=s.split("if (action == 8)")[1].split("if (action == 9)")[0] if "if (action == 8)" in s else ""
chk("empty keeps data", bool(a8) and "show_no_reply(false)" in a8 and not any(x in a8 for x in ("forget","muse_review_store","memset(s_display","s_revision =")))
chk("entry rereads", "if (visible && !s_visible) load_reply();" in s and "LATEST REPLY" not in s)
if "stopwatch_color_markup_ex" in h:
 with tempfile.TemporaryDirectory() as d:
  d=pathlib.Path(d); (d/"h.c").write_text('#include <stdio.h>\n#include <stdlib.h>\n#include "stopwatch_text_color.h"\nint main(int c,char**v){static char i[65536],o[131072];size_t n=fread(i,1,sizeof i-1,stdin);i[n]=0;size_t m=c>1?atoi(v[1]):0;if(!(m?stopwatch_color_markup_ex(i,o,sizeof o,m):stopwatch_color_markup(i,o,sizeof o))){fputs("FALLBACK",stdout);return 0;}fputs(o,stdout);}')
  subprocess.run(["cc","-std=gnu11","-Wall","-Wextra","-Werror","-I",str(M),str(d/"h.c"),str(M/"stopwatch_text_color.c"),"-o",str(d/"h")],check=True)
  def run(t,m=0): return subprocess.run([str(d/"h")]+([str(m)] if m else []),input=t.encode(),capture_output=True,check=True).stdout.decode()
  t=" ".join(f"第{i}轮" for i in range(600))
  o=run(t,512); chk("512 spans", o.count("#F0B254")==512)
  chk("not truncated", "第599轮" in o)
  chk("old 64", run(t).count("#F0B254")==64)
  chk("hash fallback", run("编号 #17 订单",512)=="FALLBACK")
  chk("red+amber", "#FF6A4D 订单#" in run("订单 17轮",512))
print("FAIL",fails) if fails else print("latest_color PASS")
sys.exit(1 if fails else 0)
