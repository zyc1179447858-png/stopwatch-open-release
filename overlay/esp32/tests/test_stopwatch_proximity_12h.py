"""Proximity 12h PIN cap + lock safety, host tests over production sources."""
import pathlib, re, subprocess, tempfile
ROOT=pathlib.Path(__file__).resolve().parents[1]; M=ROOT/"components"/"muse"
C=r'''
#include <stdio.h>
#include <string.h>
#include "stopwatch_lock_policy.h"
#include "muse_call_lock.h"
static int n,bad;
#define CK(x) do{n++; if(!(x)){bad++; printf("FAIL %d %s\n",__LINE__,#x);}}while(0)
int main(void){
 const int64_t H=3600000LL; bool near[2]={true,false}, far[2]={false,false};
 CK(SW_PROX_MAX_UNLOCK_MS==12*H);
 /* boot official: PIN on starts locked; proximity disarmed, a sighting cannot unlock */
 muse_pass_t p; muse_pass_rec_t r; memset(&r,0,sizeof r); r.format=MUSE_PASS_FORMAT; r.on=1; r.lock=MUSE_PASS_LOCK_AFTER_5_MIN;
 muse_pass_init(&p,&r,0); CK(p.locked);
 sw_prox_core_t c; sw_prox_core_init(&c); int strong[2]={-50,0};
 CK(sw_prox_core_observe(&c,1000,near,strong,false,true)==SW_PROX_INACTIVE); CK(p.locked);
 /* no PIN / no IRK path: core is never armed by caller; sightings stay inactive */
 muse_pass_init(&p,NULL,0); CK(!p.rec.on && !p.locked);
 CK(sw_prox_core_tick(&c,999999,false,true)==SW_PROX_INACTIVE);
 /* 12h boundary: near just before holds, at 12h locks even if near */
 sw_prox_core_pin_unlocked(&c,0);
 CK(sw_prox_core_observe(&c,12*H-1,near,strong,false,true)==SW_PROX_HOLD);
 CK(sw_prox_core_observe(&c,12*H,near,strong,false,true)==SW_PROX_LOCK);
 /* walk near after lock/disarm: no auto-unlock output */
 sw_prox_core_disarm(&c); CK(sw_prox_core_observe(&c,12*H+1000,near,strong,false,true)==SW_PROX_INACTIVE);
 /* call/busy never locks, even past cap; first tick after call locks */
 sw_prox_core_pin_unlocked(&c,0);
 CK(sw_prox_core_tick(&c,12*H+60000,true,true)==SW_PROX_HOLD);
 CK(sw_prox_core_tick(&c,12*H+60000,false,true)==SW_PROX_LOCK);
 /* scan failure is not absence; INACTIVE lets official 5-min dark rule lock */
 sw_prox_core_pin_unlocked(&c,0);
 CK(sw_prox_core_tick(&c,300000,false,false)==SW_PROX_INACTIVE);
 muse_pass_init(&p,&r,0); p.locked=false; sw_lock_screen_off(&p,0,false,SW_PROX_INACTIVE);
 CK(!sw_lock_tick(&p,299999,0,false,false,SW_PROX_INACTIVE));
 CK(sw_lock_tick(&p,300000,0,false,false,SW_PROX_INACTIVE) && p.locked);
 /* hysteresis/debounce: enter SW_PROX_RSSI_ENTER_DBM, keep SW_PROX_RSSI_EXIT_DBM, (SW_PROX_RSSI_EXIT_DBM-1) misses; <3 misses holds to hard deadline */
 sw_prox_core_pin_unlocked(&c,0); int enter[2]={SW_PROX_RSSI_ENTER_DBM,0},exitv[2]={SW_PROX_RSSI_EXIT_DBM,0},weak[2]={(SW_PROX_RSSI_EXIT_DBM-1),0},mid[2]={(SW_PROX_RSSI_EXIT_DBM+1),0};
 CK(sw_prox_core_observe(&c,100000,near,enter,false,true)==SW_PROX_HOLD);
 CK(sw_prox_core_observe(&c,102000,near,exitv,false,true)==SW_PROX_HOLD); /* last_seen=102000 */
 CK(sw_prox_core_observe(&c,104000,far,weak,false,true)==SW_PROX_HOLD);
 CK(sw_prox_core_tick(&c,102000+SW_PROX_ABSENT_LOCK_MS,false,true)==SW_PROX_HOLD); /* only 1 miss */
 CK(sw_prox_core_tick(&c,102000+SW_PROX_HARD_LOCK_MS,false,true)==SW_PROX_LOCK);
 sw_prox_core_pin_unlocked(&c,0); sw_prox_core_observe(&c,100000,near,enter,false,true);
 /* after hysteresis hold, (SW_PROX_RSSI_EXIT_DBM+1) alone cannot re-enter (needs >=SW_PROX_RSSI_ENTER_DBM) */
 CK(sw_prox_core_observe(&c,100000+SW_PROX_HYSTERESIS_HOLD_MS+1,near,mid,false,true)==SW_PROX_HOLD);
 CK(c.last_seen_ms==100000);
 /* locked actions at policy layer: record/send/call console denied; call start locked */
 CK(!sw_lock_console_allowed(true,"ptt=1")); CK(!sw_lock_console_allowed(true,"chat=hi"));
 CK(!sw_lock_console_allowed(true,"call")); CK(muse_call_may_start(true,true,false)==MUSE_CALL_START_LOCKED);
 printf("%d checks, %d failures\n",n,bad); return bad!=0;
}'''
with tempfile.TemporaryDirectory() as d:
    pathlib.Path(d,"t.c").write_text(C)
    subprocess.run(["cc","-std=c11","-Wall","-Wextra","-Werror","-I",str(M),f"{d}/t.c",str(M/"muse_passcode_core.c"),str(M/"stopwatch_prox_core.c"),"-lm","-o",f"{d}/t"],check=True)
    r=subprocess.run([f"{d}/t"],capture_output=True,text=True); print(r.stdout,end=""); bad=r.returncode!=0
cal=(M/"stopwatch_calibration.h").read_text()
defs=re.findall(r"^#define\s+SW_PROX_MAX_UNLOCK_MS\b",cal,re.M)
print(f"single_config_point definitions={len(defs)}"); bad |= len(defs)!=1
prox=(M/"stopwatch_proximity.c").read_text()
logs=[x for x in prox.splitlines() if "ESP_LOG" in x]
leak=[x for x in logs if re.search(r"addr|s_irk|disc\.rssi|%02x|MAC|RPA",x)]
print(f"proximity_log_lines={len(logs)} identifier_log_lines={len(leak)}"); bad |= bool(leak)
print("FAIL proximity_12h" if bad else "PASS proximity_12h")
raise SystemExit(1 if bad else 0)
