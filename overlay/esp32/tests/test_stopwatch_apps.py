#!/usr/bin/env python3
"""(1.2.41) Pages as apps: the map's rules (stopwatch_map_core.c, production code) and how blue, the list and the
lock are wired. Generic places only: no private address."""
import pathlib, re, subprocess, sys, tempfile
R = pathlib.Path(__file__).resolve().parents[1]; M = R / "components/muse"
C = r'''
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <time.h>
#include "stopwatch_map_core.h"
#include "stopwatch_nav_core.h"
static int fails;
#define CK(n,c) do{ int _o=(c); printf("%s %s\n",_o?"PASS":"FAIL",n); fails+=!_o; }while(0)
int muse_chat_caption_page(const char *t,int p,char*o,size_t c){ (void)p; snprintf(o,c,"TEXT:%s",t); return t[0]?2:0; }
#define RT "【导航】Alpha 站｜约 48 分钟\n左转｜300 米｜Cedar St\n到达"
static char out[SW_MAP_CAP], big[9000];
int main(void){
 CK("a route is kept with what stands round it", sw_map_pick("先说一句。\n" RT "\n\n末班车十一点。",out,sizeof out) && strstr(out,"先说") && strstr(out,"末班车") && sw_nav_steps(out)==2);
 strcpy(out,"old"); CK("an ordinary reply leaves the kept one alone", !sw_map_pick("今天 12 度。",out,sizeof out) && !strcmp(out,"old"));
 CK("half a route is no route", !sw_map_pick("【导航】A\n左转｜5 米\n随便一句",out,sizeof out) && !strcmp(out,"old"));
 strcpy(big,RT "\n\n"); memset(big+strlen(big),'x',5000); CK("too long with its words: the route alone", sw_map_pick(big,out,sizeof out) && !strcmp(out,RT));
 memset(big,0,sizeof big); strcpy(big,"【导航】A"); for(int i=0;i<20;i++){ strcat(big,"\n直行｜5 米｜"); memset(big+strlen(big),'y',200); }
 CK("a route too long by itself: none, nothing half", !sw_map_pick(big,out,sizeof out) && !strcmp(out,RT));
 CK("null", !sw_map_pick(NULL,out,sizeof out));
 CK("tap, double, long", sw_map_step(0,3,SW_LEFT_TAP)==1 && sw_map_step(1,3,SW_LEFT_DOUBLE)==0 && sw_map_step(2,3,SW_LEFT_LONG)==0 && sw_map_step(2,3,SW_LEFT_NONE)==2);
 CK("the ends hold", sw_map_step(2,3,SW_LEFT_TAP)==2 && sw_map_step(0,3,SW_LEFT_DOUBLE)==0 && sw_map_step(0,0,SW_LEFT_TAP)==0);
 setenv("TZ","UTC0",1); tzset(); char a[48]; const int64_t at=1797111000; /* 2026-12-12 21:30 UTC */
 sw_map_age(at,at+3600,a,48); CK("today's", !strcmp(a,"21:30 的路线")); sw_map_age(at,at+4*3600,a,48); CK("yesterday's", !strcmp(a,"昨天 21:30 的路线"));
 sw_map_age(0,at,a,48); CK("no clock then: no time said", !a[0]); sw_map_age(at,0,a,48); CK("no clock now: none either", !a[0]);
 CK("gone after a day, not before", !sw_map_over(at,at+SW_MAP_KEEP_S) && sw_map_over(at,at+SW_MAP_KEEP_S+1));
 CK("an unset clock never drops it", !sw_map_over(0,at) && !sw_map_over(at,0) && !sw_map_over(at,at-999999));
 printf("fails=%d\n",fails); return fails!=0; }
'''
with tempfile.TemporaryDirectory() as d:
    d = pathlib.Path(d); (d/"t.c").write_text(C); (d/"esp_attr.h").write_text("#define EXT_RAM_BSS_ATTR\n")
    for f in ("stopwatch_nav_core.c", "stopwatch_map_core.c"): (d/f).write_text((M/f).read_text())
    (d/"muse_chat_priv.h").write_text("#include <stddef.h>\nint muse_chat_caption_page(const char*,int,char*,size_t);\n")
    r = subprocess.run(["cc","-std=gnu11","-Wall","-Wextra","-Werror","-fsanitize=address,undefined",f"-I{d}",f"-I{M}",str(d/"t.c"),str(d/"stopwatch_nav_core.c"),str(d/"stopwatch_map_core.c"),"-o",str(d/"t")],capture_output=True,text=True)
    if r.returncode: print(r.stderr); sys.exit(1)
    r = subprocess.run([str(d/"t")],capture_output=True,text=True); print(r.stdout, r.stderr[-2000:]); bad = r.returncode
ui, inp, vo, app, mp = ((M/f).read_text() for f in ("muse_ui.c","muse_input.c","muse_voice.c","muse_app.c","stopwatch_map.c"))
sleep = ui[ui.index("static bool update_sleep(void)"):]; sleep = sleep[:sleep.index("\n}\n")]
for n, ok in [
    ("blue away from the AI goes there at the press, not in a call", re.search(r"type == MUSE_PTT_DOWN && !ev\.mac && !muse_voice_in_call\(\) && muse_ui_app\(\) != SW_APP_AI\) \{\s*ev\.home = true;\s*muse_ui_go_ai\(\);", inp)),
    ("that tap is never a call, on either path", "if (!s_press_mac && !s_press_home && s_press_input_epoch" in vo and vo.index("} else if (s_press_home) {") < vo.index("} else if (wifi_route && s_press_input_epoch")),
    ("order: face, list, map, quota, Settings", all(x in ui for x in ("stopwatch_apps_build(s_tv, after,", "stopwatch_map_build(s_tv, after + 1,", "stopwatch_quota_build(s_tv, after + 2,", "lv_tileview_add_tile(s_tv, after + 3,"))),
    ("the map is drawn unlocked and awake only", "== s_map && !muse_passcode_locked() && !muse_state_asleep())" in ui and "if (!front) return;" in mp),
    ("dark: locked means the face, decided after the lock", sleep.index("muse_passcode_screen_off(") < sleep.index("(muse_passcode_locked() || lv_tileview_get_tile_active(s_tv) != s_map)")),
    ("a lock while dark, or at the wake, takes the map away", "if (s_dark && asleep && s_tv && muse_passcode_locked()" in sleep and sleep.index("muse_passcode_screen_on();") < sleep.index("the map was kept for an unlocked watch only")),
    ("the list opens nothing while locked", re.search(r"static void open_app\(sw_app_t app\)\s*\{\s*if \(muse_passcode_locked\(\)\) return;", ui)),
    ("a new account drops the route, in flash too", "stopwatch_map_forget();" in app and "nvs_erase_all(h)" in mp),
    ("no route text in the log", not re.search(r"ESP_LOG\w\([^;]*(s_route\b(?!_)|got|reply)", mp))]:
    print(("PASS " if ok else "FAIL ")+n); bad |= not ok
sys.exit(1 if bad else 0)
