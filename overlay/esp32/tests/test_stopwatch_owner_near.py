"""(1.2.39) Before words go out or a call starts, a trusted device was heard close by; else the passcode."""
import pathlib, re, subprocess, tempfile
ROOT=pathlib.Path(__file__).resolve().parents[1]; M=ROOT/"components"/"muse"
C=r'''
#include <stdio.h>
#include "stopwatch_prox_core.h"
static int n,bad;
#define CK(x) do{n++; if(!(x)){bad++; printf("FAIL %d %s\n",__LINE__,#x);}}while(0)
int main(void){
 sw_prox_core_t c; sw_prox_core_init(&c); bool one[2]={false,true}, none[2]={false,false};
 int in[2]={0,SW_PROX_RSSI_ENTER_DBM}, edge[2]={0,SW_PROX_RSSI_EXIT_DBM}; const int64_t T=200000, F=SW_PROX_OWNER_FRESH_MS;
 CK(sw_prox_core_owner_near(&c,5));                                  /* never armed: the official rules, as before */
 sw_prox_core_pin_unlocked(&c,0);
 CK(sw_prox_core_owner_near(&c,SW_PROX_GRACE_MS-1));                 /* the passcode was just typed */
 CK(!sw_prox_core_owner_near(&c,SW_PROX_GRACE_MS));
 sw_prox_core_observe(&c,T,one,in,false,true); CK(sw_prox_core_owner_near(&c,T+F-1)); CK(!sw_prox_core_owner_near(&c,T+F));
 /* between EXIT and ENTER keeps the lock off a while, but is no proof */
 sw_prox_core_observe(&c,T+F,one,edge,false,true); CK(!sw_prox_core_owner_near(&c,T+F));
 /* a turn holds the lock's clock: that is not a sighting; a real one during it is */
 sw_prox_core_observe(&c,T+2*F,none,in,true,true); sw_prox_core_tick(&c,T+2*F,true,true); CK(!sw_prox_core_owner_near(&c,T+2*F));
 sw_prox_core_observe(&c,T+3*F,one,in,true,true); CK(sw_prox_core_owner_near(&c,T+3*F));
 sw_prox_core_observe(&c,T+9*F,one,in,false,false); CK(!sw_prox_core_owner_near(&c,T+9*F));   /* a failed scan saw nothing */
 /* (1.2.42) heard nothing at all: locks 10 s after the last sighting, 14 s always */
 CK(SW_PROX_ABSENT_LOCK_MS==10000 && SW_PROX_HARD_LOCK_MS==14000);
 sw_prox_core_pin_unlocked(&c,0); sw_prox_core_observe(&c,T,one,in,false,true);
 CK(sw_prox_core_resting(&c,T+SW_PROX_REST_MS-1));
 CK(SW_PROX_REST_MS+SW_PROX_MISSES_REQUIRED*SW_PROX_EVAL_MS<=SW_PROX_ABSENT_LOCK_MS);   /* three empty windows fit */
 for(int i=1;i<=3;i++) CK(sw_prox_core_observe(&c,T+SW_PROX_REST_MS+i*SW_PROX_EVAL_MS-1,none,in,false,true)==SW_PROX_HOLD);
 CK(sw_prox_core_tick(&c,T+SW_PROX_ABSENT_LOCK_MS,false,true)==SW_PROX_LOCK);
 printf("%d checks, %d failures\n",n,bad); return bad!=0;
}'''
bad=False
with tempfile.TemporaryDirectory() as d:
    pathlib.Path(d,"t.c").write_text(C)
    b=subprocess.run(["cc","-std=c11","-Wall","-Wextra","-Werror","-I",str(M),f"{d}/t.c",str(M/"stopwatch_prox_core.c"),"-o",f"{d}/t"],capture_output=True,text=True)
    if b.returncode: print(b.stderr[:600]); bad=True
    else:
        r=subprocess.run([f"{d}/t"],capture_output=True,text=True); print(r.stdout,end=""); bad=r.returncode!=0
def ck(name,ok):
    global bad
    if not ok: print("FAIL",name); bad=True
chat=(M/"muse_chat_session.cpp").read_text(); voice=(M/"muse_voice.c").read_text(); ui=(M/"muse_settings_ui.c").read_text()
rec=chat[chat.index("static void record_words(void)"):]; rec=rec[:rec.index("\n}\n")]
ck("words wait for the wearer",0<rec.find("stopwatch_owner_proven(")<rec.find("stopwatch_stt_cancel();\n    if (!said[0])")<rec.find("send_chat("))
txt=chat[chat.index("    case CMD_TEXT:"):][:1500]; ck("typed text is checked",0<txt.find("stopwatch_proximity_owner_near()")<txt.find("text_begin("))
calls=[m.start() for m in re.finditer(r"run_call\(false, 0\);",voice)]
ck("every tap-to-call is checked",len(calls)==2 and all("stopwatch_owner_call_ok()" in voice[c-420:c] for c in calls))
pg=ui[ui.index("static void build_pass_page(lv_obj_t *tile)\n{"):]; pg=pg[:pg.index("\n}\n")]
ck("Settings > Passcode > Lock now",'"Lock now"' in pg and "on_pass_lock_now" in pg)
print("FAIL owner_near" if bad else "PASS owner_near"); raise SystemExit(1 if bad else 0)
