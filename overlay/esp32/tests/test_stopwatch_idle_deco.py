#!/usr/bin/env python3
"""The idle face's decoration (1.2.28): the halberd on the minute ring, sun and
moon, the date, the paw. Geometry and time on the shipped stopwatch_deco_core.c.
Run from esp32/ : python3 tests/test_stopwatch_idle_deco.py"""
import math, os, re, subprocess, sys, tempfile
ROOT = sys.argv[1] if len(sys.argv) > 1 else os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
M = f"{ROOT}/components/muse"
SRC = r'''
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <math.h>
#include "stopwatch_deco_core.h"
#include "stopwatch_text_layout.h"
static int fails;
#define CHK(n,c) do{int ok=(c);printf("%s %s\n",ok?"PASS":"FAIL",n);fails+=!ok;}while(0)
static unsigned char a[SW_SHAPE_PX*SW_SHAPE_PX+8];
static long ink(void){long s=0;for(int i=0;i<SW_SHAPE_PX*SW_SHAPE_PX;i++)s+=a[i];return s;}
static int edge(void){int n=SW_SHAPE_PX,m=0;for(int i=0;i<n;i++){int v[]={a[i],a[(n-1)*n+i],a[i*n],a[i*n+n-1]};for(int k=0;k<4;k++)if(v[k]>m)m=v[k];}return m;}
static uint32_t f[SW_HALBERD_PX*SW_HALBERD_PX+8];
static void hand(int fish){
  int colours=1,inner=1,clean=1,same=1,round=1,lead=1,apart=1; double first=0;
  for(int m=0;m<60;m++){
    int x0,y0,steel=0,gilt=0,red=0; for(int i=0;i<8;i++)f[SW_HALBERD_PX*SW_HALBERD_PX+i]=0xA5A5A5A5;
    (fish?sw_fish_draw:sw_halberd_draw)(m,f,&x0,&y0);
    for(int i=0;i<8;i++)if(f[SW_HALBERD_PX*SW_HALBERD_PX+i]!=0xA5A5A5A5)clean=0;
    double k=0,sx=0,sy=0,lo=99,hi=-99;
    for(int y=0;y<SW_HALBERD_PX;y++)for(int x=0;x<SW_HALBERD_PX;x++){
      uint32_t p=f[y*SW_HALBERD_PX+x]; int al=p>>24,r=p>>16&255,g=p>>8&255,b=p&255;
      if(al&&(!x||!y||x==SW_HALBERD_PX-1||y==SW_HALBERD_PX-1))clean=0;
      if(al==255&&g>150){ if(b>=g&&g>=r)steel++; else if(r>g+30&&g>b+60)gilt++; } if(al==255&&r>180&&g<80&&b<70)red++;
      double v=al*g/255.; if(v<40)continue;
      double X=x0+x+.5-233,Y=y0+y+.5-233,d=hypot(X,Y),t=atan2(Y,X)*180/M_PI+90-m*6;
      while(t<-180)t+=360; while(t>180)t-=360;
      if(d>232||d<SW_HALBERD_R-10)inner=0;
      k+=v;sx+=X*v;sy+=Y*v; if(t<lo)lo=t; if(t>hi)hi=t;
      if(d<STOPWATCH_NAME_IDLE_R+9+4)apart=0;         /* a letter reaches 9 out from its middle */
    }
    if(fish?steel<40||gilt||red:steel<40||gilt<40||red<8)colours=0;
    if(!m)first=k; if(fabs(k-first)>first*.03)same=0;
    if(fabs(hypot(sx,sy)/k-SW_HALBERD_R)>2)round=0;
    if(hi<5||hi>8||lo>-6||lo<-9)round=0;                /* nose ahead of the minute, tail behind */
    int e=sw_ring_end(m); if(e<0||(m>1&&(e>m*6+lo+1||e<m*6+lo-3))||(m<2&&e))lead=0;
  }
  printf("-- %s\n",fish?"fish bone":"halberd"); CHK("hand on its minute, nose first",round); CHK("hand never cropped, no overrun",clean);
  CHK("hand the same all the way round",same); CHK("hand inside the glass",inner);
  CHK("steel blades, gilt shaft, red tassel; the bone silver only",colours); CHK("line stops at its tail",lead); CHK("hand never touches the name",apart);
}
int main(void){
  hand(0); hand(1);
  for(int k=SW_SHAPE_SUN;k<=SW_SHAPE_PAW;k++){sw_shape_draw(k,0,0,0,a);CHK("shape drawn whole",ink()>255*40&&!edge());}
  CHK("noon is day",sw_is_day(6,12*60)&&sw_is_day(12,12*60));
  CHK("night is night",!sw_is_day(6,23*60)&&!sw_is_day(12,2*60));
  CHK("December dusk is early, June's late",!sw_is_day(12,17*60+30)&&sw_is_day(6,20*60+30));
  CHK("bad month is safe",sw_is_day(0,12*60)&&sw_is_day(13,12*60));
  char d[40];
  sw_date_text(12,12,6,d,sizeof d); CHK("date",!strcmp(d,"12月12日 周六"));
  sw_date_text(1,4,0,d,sizeof d); CHK("Sunday",!strcmp(d,"1月4日 周日"));
  sw_date_text(0,0,0,d,sizeof d); CHK("unknown date is blank",!d[0]);
  sw_date_text(1,4,7,d,sizeof d); CHK("bad weekday is blank",!d[0]);
  return fails;}
'''
fails = 0
def chk(n, c):
    global fails; print(("PASS " if c else "FAIL ") + n); fails += not c
def read(f):
    try: return open(f"{M}/{f}").read()
    except OSError: return ""
with tempfile.TemporaryDirectory() as d:
    open(f"{d}/t.c", "w").write(SRC)
    for f in ("stopwatch_deco_core.c", "stopwatch_deco_core.h", "stopwatch_user_config.h"): open(f"{d}/{f}", "w").write(read(f))   # beside it, so yours is not used
    # a made-up year with short winters' days and long summers'
    open(f"{d}/stopwatch_user_config_local.h", "w").write("#define SW_USER_SUN " + ", ".join(
        "{ %d, %d }" % p for p in [(480, 960), (450, 1020), (405, 1080), (360, 1170), (315, 1220), (285, 1275),
                                   (300, 1260), (345, 1200), (390, 1140), (420, 1050), (450, 990), (480, 960)]) + "\n")
    r = subprocess.run(["cc", "-std=gnu11", "-Wall", "-Wextra", "-Werror", "-fsanitize=address,undefined", "-I", d, "-I", M,
                        f"{d}/t.c", f"{d}/stopwatch_deco_core.c", "-lm", "-o", f"{d}/t"], capture_output=True, text=True)
    chk("host build", r.returncode == 0)
    if r.returncode: print(r.stderr[:800])
    else:
        r = subprocess.run([f"{d}/t"], capture_output=True, text=True); print(r.stdout, end=""); fails += r.returncode != 0
deco, idle_face, face, ui = map(read, ("stopwatch_deco.c", "stopwatch_idle_face.c", "stopwatch_a_face.c", "muse_ui.c"))
chk("in CMake", '"stopwatch_deco.c" "stopwatch_deco_core.c"' in read("CMakeLists.txt"))
chk("no time, no ring, sky or date", "if (!known) return;" in deco)
chk("redrawn only when the minute changes", "== s_minute" in deco)
chk("date only in place of 已连接", 'strcmp(words, "已连接")' in idle_face)
chk("Local date comes with the clock", all(s in ui for s in (".minute = ", ".month = ", ".mday = ", ".wday = ")))
chk("paw over the reply, not the red rule", "SW_SHAPE_PAW" in face and "bg_color(a->rule" not in face)
def h(n, f="stopwatch_idle_face.h"): return int(re.search(rf"#define {n} (\d+)", read(f)).group(1))
bx, by = h("SW_IDLE_BATTERY_X") + 64, h("SW_IDLE_BATTERY_Y") + 4
chk("battery clears the halberd", math.hypot(bx - 233, by - 233) <= 221 - 6.5)   # its thin end there
sky = [int(re.search(rf"#define SKY_{a} (\d+)", deco).group(1)) - 233 for a in "XY"]
REACH = 221 - 11   # nothing of the halberd is further in than this
chk("sun and moon clear the halberd", math.hypot(*sky) + 12.7 <= REACH - 2)
line, clock = h("SW_IDLE_LINE_Y"), h("SW_IDLE_CLOCK_Y")
chk("the longest date and its dot clear the halberd", math.hypot(68, line + 22 - 233) <= REACH - 2 and math.hypot(85, line + 15 - 233) <= REACH - 2)
chk("the clock clears the halberd", math.hypot(57, 233 - (clock + 12)) <= REACH - 2)
chk("the sun clears the clock", sky[0] + 13 <= -57 - 4)
chk("idle name uses its own radius", "bottom ? STOPWATCH_NAME_R : STOPWATCH_NAME_IDLE_R" in read("stopwatch_text_chrome.h"))
chk("the halberd and his name go with Lü Bu only", "stopwatch_user_lvbu(set == 0);" in idle_face and "stopwatch_ring_hand(set != 0);" in idle_face)
nx = idle_face[idle_face.index("static bool next_pattern("):]; nx = nx[:nx.index("\n}\n")]
chk("a tap stays with the same character", "use_set" not in nx and "s_set" not in nx)
us = idle_face[idle_face.index("bool stopwatch_idle_face_use_set("):]; us = us[:us.index("\n}\n")]
chk("another character: kept, loaded, and the name drawn again everywhere", us.index("nvs_commit") < us.index("load_pack()") < us.index("stopwatch_names_again()"))
print(f"fails={fails}"); sys.exit(fails != 0)
