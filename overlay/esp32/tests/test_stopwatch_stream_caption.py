#!/usr/bin/env python3
import pathlib,subprocess,sys,tempfile
r=pathlib.Path(__file__).resolve().parents[1];M=r/"components/muse";s=(M/"muse_voice_call.cpp").read_text();f=[]
def c(x,o):
 print(("OK  " if o else "FAIL"),x); f.append(x) if not o else None
c("header",(M/"stopwatch_caption_page.h").exists())
c("static assert","CAPTION_PAGE_BYTES" in s and "static_assert" in s)
c("phrase holds a page","char phrase[EV_TEXT]" in s)
c("reveal32 kept","end - word < 32" in s)
if (M/"stopwatch_caption_page.h").exists():
 with tempfile.TemporaryDirectory() as d:
  d=pathlib.Path(d);(d/"h.c").write_text('#include <stdio.h>\n#include <string.h>\n#include "stopwatch_caption_page.h"\nint main(){static char i[8192];size_t n=fread(i,1,sizeof i-1,stdin);i[n]=0;size_t f=0;while(f<n){size_t e=stopwatch_caption_page_end(i,f,n,n);if(e<=f)return 2;printf("%zu\\n",e-f);fwrite(i+f,1,e-f,stdout);printf("\\n@@\\n");f=e;while(f<n&&i[f]==32)f++;}}')
  subprocess.run(["cc","-std=gnu11","-Wall","-Wextra","-Werror","-I",str(M),str(d/"h.c"),"-o",str(d/"h")],check=True)
  def pages(t):
   o=subprocess.run([str(d/"h")],input=t.encode(),capture_output=True,check=True).stdout.decode()
   out=[]
   for chunk in o.split("\n@@\n"):
    if chunk: n,txt=chunk.split("\n",1);out.append((int(n),txt))
   return out
  corpora=["工厂第17轮在跑，订单已经确认，周一记得给阳台浇花，房间里的灯都正常，电池还有百分之八十六，编译已经完成。",
   "The factory round seventeen is running and the order is confirmed for Monday morning delivery.",
   "中英混排 Codex 编译用了3 minutes，订单 confirmed，周一记得浇花，灯都正常。",
   "a"*200,"😀"*40,"短句。"]
  for i,t in enumerate(corpora):
   p=pages(t);c(f"corpus{i} <=240",all(n<=240 for n,_ in p));c(f"corpus{i} utf8",all(len(x.encode())==n for n,x in p))
   c(f"corpus{i} join","".join(x for _,x in p).replace(" ","")==t.replace(" ",""))
  c("chinese page is a screenful",pages(corpora[0]*4)[0][0]>=230)
  c("only the long one turns",[len(pages(t)) for t in corpora]==[1 for _ in corpora])
c("heard keeps a page, not ten characters","sw_stt_tail(decode_caption(ev.text), heard, sizeof(heard))" in s)
c("event 244",'#define EV_TEXT 244' in s)
print("FAIL",f) if f else print("stream_caption PASS");sys.exit(1 if f else 0)
