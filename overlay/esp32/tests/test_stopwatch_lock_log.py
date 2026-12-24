#!/usr/bin/env python3
"""(1.2.41) The lock log, and the wearer's wrist: a walk with a body in the way must not lock, leaving must."""
import pathlib, re, subprocess, tempfile
E = pathlib.Path(__file__).resolve().parents[1]; M = E / "components/muse"
C = r'''
#include <string.h>
#include "stopwatch_lock_log.h"
#include "stopwatch_prox_core.h"
static int bad;
#define CK(x) do{ if(!(x)){bad++; printf("FAIL %d %s\n",__LINE__,#x);} }while(0)
/* Every 2 s window the same strengths over and over; seconds until it locks, or -1 within 10 minutes. */
static int locks(const int *dbm, int n)
{
    sw_prox_core_t c; sw_prox_core_init(&c); sw_prox_core_pin_unlocked(&c, 0);
    bool seen[2] = { true, false }; int r[2] = { -50, 0 }; const int64_t T = SW_PROX_GRACE_MS;
    sw_prox_core_observe(&c, T, seen, r, false, true);
    for (int i = 1; i <= 300; i++) {
        seen[0] = dbm[i % n] != 0; r[0] = dbm[i % n];
        if (sw_prox_core_observe(&c, T + i * 2000, seen, r, false, true) == SW_PROX_LOCK) return i * 2;
    }
    return -1;
}
int main(void){
    sw_lock_log_t l; memset(&l, 0, sizeof l); char s[192];
    CK(!sw_lock_log_line(&l, 0, 0, s, sizeof s));
    bool both[2] = { true, true }, none[2] = { false, false }; int r[2] = { -80, -71 };
    sw_lock_log_heard(&l, both, r); sw_lock_log_heard(&l, none, r);
    sw_lock_log_add(&l, 10000, SW_LOCK_WHY_AWAY, 20500, 41000, 3100);
    CK(sw_lock_log_line(&l, 0, 15000, s, sizeof s));
    CK(!strcmp(s, "SWPROX LOCK ago=5s why=away unheard=20s heard=0,0,0,0,0,0,0,0,0,0,-71,0 still=3s far=41s"));
    for (int i = 0; i < 20; i++) sw_lock_log_add(&l, 20000 + i * 1000, SW_LOCK_WHY_SEND, -1, -1, -1);
    CK(sw_lock_log_line(&l, 0, 39000, s, sizeof s) && strstr(s, "ago=0s why=send unheard=-1s"));
    CK(sw_lock_log_line(&l, SW_LOCK_LOG_N - 1, 39000, s, sizeof s) && strstr(s, "ago=7s "));
    CK(!sw_lock_log_line(&l, SW_LOCK_LOG_N, 39000, s, sizeof s));
    r[0] = r[1] = -127; for (int i = 0; i < 12; i++) sw_lock_log_heard(&l, both, r);
    sw_lock_log_add(&l, 0, SW_LOCK_WHY_12H, INT64_MAX, INT64_MAX, INT64_MAX); CK(sw_lock_log_line(&l, 0, INT64_MAX, s, sizeof s) && strlen(s) < sizeof(s) - 1);
    /* on the wrist: weak and patchy, one window in eight at ENTER */
    const int wrist[8] = { SW_PROX_RSSI_ENTER_DBM, 0, -80, -78, 0, -82, 0, -79 }; CK(locks(wrist, 8) == -1);
    const int gone[1] = { 0 }, far[2] = { -80, -78 };
    int g = locks(gone, 1), f = locks(far, 2);
    CK(g >= 10 && g <= 14); CK(f >= 120 && f <= 124);
    printf("%d failures\n", bad); return bad != 0;
}'''
bad = 0
def ck(n, v):
    global bad; print("PASS" if v else "FAIL", n); bad += not v
with tempfile.TemporaryDirectory() as d:
    pathlib.Path(d, "t.c").write_text(C)
    b = subprocess.run(["cc", "-std=c11", "-Wall", "-Wextra", "-Werror", "-I", str(M), f"{d}/t.c", str(M / "stopwatch_prox_core.c"), "-o", f"{d}/t"], capture_output=True, text=True)
    print(b.stderr[:800]); r = subprocess.run([f"{d}/t"], capture_output=True, text=True) if not b.returncode else None
    if r: print(r.stdout, end="")
    ck("the log and the wrist", r is not None and not r.returncode)
p, h = (M / "stopwatch_proximity.c").read_text(), (M / "muse_passcode_esp.c").read_text()
ck("every lock is noted", "if (locked) stopwatch_proximity_note_lock();" in h)
ck("weak sightings reach the log", "ev->disc.rssi < SW_PROX_RSSI_HEARD_DBM" in p)
gate = p[p.index("sw_prox_decision_t stopwatch_proximity_gate(void)\n{"):]; gate = gate[:gate.index("\n}\n")]
ck("the gate says why too", "why_lock(now_ms())" in gate)
ck("a send says why", "s_lock_why, SW_LOCK_WHY_SEND" in p)
raise SystemExit(bool(bad))
