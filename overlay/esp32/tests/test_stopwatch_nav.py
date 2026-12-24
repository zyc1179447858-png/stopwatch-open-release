#!/usr/bin/env python3
"""(1.2.40) A route in a reply: the production parser (stopwatch_nav_core.c)
and the production clean-up (muse_text.c) compiled here, against a stand-in
round pager. Generic places only: no private address."""
import pathlib, subprocess, sys, tempfile
R = pathlib.Path(__file__).resolve().parents[1]; M = R / "components/muse"
C = r'''
#include <stdio.h>
#include <string.h>
#include "stopwatch_nav_core.h"
static int fails;
#define CK(n,c) do{ int _o=(c); printf("%s %s\n",_o?"PASS":"FAIL",n); fails+=!_o; }while(0)
int muse_chat_caption_page(const char *t,int p,char*o,size_t c){ (void)p; snprintf(o,c,"TEXT:%s",t); return t[0]?2:0; }
static char out[400]; static sw_nav_card_t k;
#define R3 "【导航】Alpha 站｜约 48 分钟\n左转｜300 米｜Cedar St｜过马路后右手边\n地铁｜1 号线｜往 Alpha 方向\n到达\n"
int main(void){
 CK("three steps", sw_nav_steps(R3)==3);
 CK("page 1 is the first step", sw_nav_reply_page(R3,0,out,400)==3 && sw_nav_card(out,&k) && !strcmp(k.dest,"Alpha 站") && !strcmp(k.when,"约 48 分钟") && k.arrow==SW_NAV_LEFT && !strcmp(k.big,"300 米") && !strcmp(k.name,"Cedar St") && !strcmp(k.note,"过马路后右手边"));
 CK("page 2, no note", sw_nav_reply_page(R3,1,out,400)==3 && sw_nav_card(out,&k) && !strcmp(k.act,"地铁") && k.arrow==SW_NAV_WORD && !k.note[0]);
 CK("arrive alone", sw_nav_reply_page(R3,2,out,400)==3 && sw_nav_card(out,&k) && k.arrow==SW_NAV_ARRIVE);
 CK("past the end: the last step", sw_nav_reply_page(R3,9,out,400)==3 && sw_nav_card(out,&k) && k.arrow==SW_NAV_ARRIVE);
 CK("empty fields keep their place", sw_nav_reply_page("【导航】家乐超市\n直行｜｜Main St｜",0,out,400)==1 && sw_nav_card(out,&k) && !k.big[0] && !strcmp(k.name,"Main St"));
 CK("plain bars do too", sw_nav_steps("【导航】A|5 分钟\n右转 | 20 米 | B")==1);
 CK("words before and after follow the cards", sw_nav_reply_page("先说一句。\n\n" R3 "\n末班车十一点。",0,out,400)==5 && sw_nav_card(out,&k));
 CK("  and are shown whole", sw_nav_reply_page("先说一句。\n\n" R3 "\n末班车十一点。",3,out,400)==5 && strstr(out,"先说一句。") && strstr(out,"末班车十一点。") && !sw_nav_card(out,&k));
 const char *no[]={"普通回复","导航到 Alpha 站","【导航】\n左转｜5 米","【导航】A","【导航】A\n随便说一句","【导航】A\n左转",
   "【导航】A\n左转｜1｜2｜3｜4","【导航】A\n左转｜5 米\n还有一句没有格式的话","【导航】A｜5 分｜多了\n左转｜5 米","【导航】A\n左转｜1\n\n【导航】B\n右转｜2",""};
 for(size_t i=0;i<sizeof no/sizeof*no;i++){ char n[64]; snprintf(n,64,"not a route %zu: ordinary text, whole",i); sw_nav_reply_page(no[i],0,out,400); CK(n,!sw_nav_steps(no[i]) && (!no[i][0] || (!strncmp(out,"TEXT:",5) && !strcmp(out+5,no[i])))); }
 char big[6000]="【导航】A\n左转｜"; memset(big+strlen(big),'9',400); CK("a step too long: text", !sw_nav_steps(big));
 strcpy(big,"【导航】A"); for(int i=0;i<21;i++) strcat(big,"\n直行｜5 米"); CK("21 steps: text", !sw_nav_steps(big));
 strcpy(big,R3 "\n"); memset(big+strlen(big),'x',4500); CK("too much else: text", sw_nav_reply_page(big,0,out,400)==2 && !strncmp(out,"TEXT:",5));
 CK("null", !sw_nav_steps(NULL) && !sw_nav_card(NULL,&k));
 printf("fails=%d\n",fails); return fails!=0; }
'''
with tempfile.TemporaryDirectory() as d:
    d = pathlib.Path(d); (d/"t.c").write_text(C); (d/"esp_attr.h").write_text("#define EXT_RAM_BSS_ATTR\n")
    (d/"nav.c").write_text((M/"stopwatch_nav_core.c").read_text())   # copied, so its includes come from here
    (d/"muse_chat_priv.h").write_text("#include <stddef.h>\nint muse_chat_caption_page(const char*,int,char*,size_t);\n")
    r = subprocess.run(["cc","-std=gnu11","-Wall","-Wextra","-Werror","-fsanitize=address,undefined",f"-I{d}",f"-I{M}",str(d/"t.c"),str(d/"nav.c"),"-o",str(d/"t")],capture_output=True,text=True)
    if r.returncode: print(r.stderr); sys.exit(1)
    r = subprocess.run([str(d/"t")],capture_output=True,text=True); print(r.stdout, r.stderr[-2000:]); bad = r.returncode
ui = (M/"muse_ui.c").read_text(); rv = (M/"muse_review.c").read_text()
for n, ok in [("review pages a route by steps", "sw_nav_reply_page(display" in rv), ("only a fresh reply shows a card", "fresh && stopwatch_reply_nav()" in ui),
              ("nothing of a route is written to flash", "nvs" not in (M/"stopwatch_nav_core.c").read_text()+(M/"stopwatch_nav.c").read_text())]:
    print(("PASS " if ok else "FAIL ")+n); bad |= not ok
sys.exit(1 if bad else 0)
