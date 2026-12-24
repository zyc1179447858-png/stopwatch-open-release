#!/usr/bin/env python3
"""(1.2.42) Gone, or only behind a body? The production rule (stopwatch_prox_core.c) run like stopwatch_proximity.c runs
it, on an invented walk (stopwatch_walk.csv: seconds, place, dBm; gen_stopwatch_walk.py), at 100 scan phases, with a
body taking 0 to 20 dB more. What it can't show: the motion sensor on a wrist, real walls and real bodies."""
import pathlib, subprocess, sys, tempfile
T = pathlib.Path(__file__).resolve().parent; M = T.parent / "components/muse"
C = r'''
#include <stdio.h>
#include <string.h>
#include "stopwatch_prox_core.h"
static int bad, N; static double at[1000]; static int dbm[1000]; static double far0, end_;
#define CK(n,c) do{ int _o=(c); printf("%s %s\n",_o?"PASS":"FAIL",n); bad+=!_o; }while(0)
/* From s0: seconds of the walk until it locks, or -1. body: dB less. move: 1 worn, 0 lies. pick: picked up at that second, <0 never. gone: hears nothing from then. */
static double run(double s0, double s1, int body, int move, double pick, double gone)
{
    sw_prox_core_t c; sw_prox_core_init(&c); sw_prox_core_pin_unlocked(&c, 0);
    const int64_t Z = SW_PROX_GRACE_MS + SW_PROX_STILL_MS + 1000;   /* well after the PIN */
    bool one[2] = { true, false }; int r0[2] = { -60, 0 };
    c.moved_ms = move ? Z : 0; sw_prox_core_observe(&c, Z, one, r0, false, true);
    if (!move) sw_prox_core_motion(&c, Z, false, false, false);
    int64_t ev = Z + SW_PROX_EVAL_MS; bool seen[2] = { 0 }; int rssi[2] = { 0 }; int i = 0;
    while (i < N && at[i] < s0) i++;
    for (int64_t now = Z + SW_PROX_POLL_MS; s0 + (now - Z) / 1e3 < s1; now += SW_PROX_POLL_MS) {
        double t = s0 + (now - Z) / 1e3;
        bool picked = pick >= 0 && t >= pick && t < pick + .5;
        bool rest = sw_prox_core_resting(&c, now);
        for (; i < N && at[i] <= t; i++) {
            int v = dbm[i] - body;
            if (rest || v < SW_PROX_RSSI_HEARD_DBM || (gone >= 0 && at[i] >= gone)) continue;
            sw_prox_core_sight(&c, Z + (int64_t)((at[i] - s0) * 1e3), v);
            if (!seen[0] || v > rssi[0]) rssi[0] = v;
            seen[0] = true;
        }
        sw_prox_core_motion(&c, now, move || picked || (pick >= 0 && t >= pick), false, false);
        rest = sw_prox_core_resting(&c, now);
        if (rest) { ev = now + SW_PROX_EVAL_MS; seen[0] = false; }
        bool clear = seen[0] && rssi[0] >= (sw_prox_core_asking(&c) ? SW_PROX_RSSI_HAND_DBM : SW_PROX_RSSI_ENTER_DBM);
        sw_prox_decision_t d;
        if (!rest && (clear || now >= ev)) { ev = now + SW_PROX_EVAL_MS; d = sw_prox_core_observe(&c, now, seen, rssi, false, true); seen[0] = false; }
        else d = sw_prox_core_tick(&c, now, false, true);
        if (d == SW_PROX_LOCK) return t;
    }
    return -1;
}
int main(int argc, char **argv)
{
    FILE *f = fopen(argv[argc - 1], "r"); char p[16];
    while (f && fscanf(f, "%lf,%15[^,],%d\n", &at[N], p, &dbm[N]) == 3) { if (!far0 && !strcmp(p, "far")) far0 = at[N]; N++; }
    if (f) fclose(f);
    end_ = at[N - 1]; CK("the walk is read", N > 300 && far0 > 90);
    for (int move = 1; move >= 0; move--) for (int b = 0; b <= 15; b += 5) {
        int locks = 0; for (int k = 0; k < 100; k++) locks += run(k * .1, far0, b, move, -1, -1) >= 0;
        printf("%s, body %d dB: false locks %d/100\n", move ? "worn" : "on the table", b, locks); CK("owner there: never locks", !locks);
    }
    double most = 0, least = 99; for (int k = 0; k < 100; k++) { double g = 40 + k * .3, r = run(10, far0, 0, k & 1, -1, g); if (r < 0) r = 999; if (r - g > most) most = r - g; if (r - g < least) least = r - g; }
    printf("out of reach: locks after %.1f to %.1f s\n", least, most); CK("out of reach: 10 to 15 s", least > 4 && most <= 15);
    for (int b = 0; b <= 10; b += 5) {
        int own = 0, other = 0, late = 0; for (int k = 0; k < 100; k++) {
            double q = 12 + k * .3; own += run(5, q + 12, b, 0, q, -1) >= 0;
            q = far0 + 12 + k * .5; double r = run(far0, end_, b, 0, q, -1); other += r >= q && r <= q + 6; late += r > q + 6; }
        printf("picked up, body %d dB: owner beside it locked out %d/100; owner in the next room: locked at once %d/100, later %d\n", b, own, other, late);
        if (b == 0) CK("beside it: let in", own <= 3);
        if (b == 5) CK("a hand while the wearer is in the next room: locked", other >= 95);
    }
    /* the rule itself */
    sw_prox_core_t c; bool one[2] = { true, false }, none[2] = { 0 }; int weak[2] = { -85, 0 }, in[2] = { SW_PROX_RSSI_ENTER_DBM, 0 }, hand[2] = { SW_PROX_RSSI_HAND_DBM, 0 }, under[2] = { SW_PROX_RSSI_HAND_DBM - 1, 0 };
    #define LIE() do{ sw_prox_core_pin_unlocked(&c, 0); sw_prox_core_observe(&c, 90000, one, in, false, true); sw_prox_core_motion(&c, 100000, false, false, false); for (int64_t q = 100000; q < 130000; q += 2000) sw_prox_core_observe(&c, q, one, weak, false, true); }while(0)
    LIE(); CK("it lies there, weak: holds", c.still && sw_prox_core_tick(&c, 130000, false, true) == SW_PROX_HOLD);
    sw_prox_core_motion(&c, 130000, false, true, false); CK("lit by a press is asked too, without a rest", sw_prox_core_asking(&c) && !sw_prox_core_resting(&c, 130000));
    CK("just under is no answer", sw_prox_core_observe(&c, 133000, one, under, false, true) == SW_PROX_HOLD && sw_prox_core_asking(&c));
    CK("nobody: locked at 5 s", sw_prox_core_tick(&c, 134999, false, true) == SW_PROX_HOLD && sw_prox_core_tick(&c, 135000, false, true) == SW_PROX_LOCK);
    LIE(); sw_prox_core_motion(&c, 130000, true, false, false); sw_prox_core_observe(&c, 133000, one, hand, false, true);
    CK("the wearer's hand: in", !sw_prox_core_asking(&c) && sw_prox_core_tick(&c, 136000, false, true) == SW_PROX_HOLD);
    LIE(); sw_prox_core_motion(&c, 130000, true, false, true); CK("not asked in a call", !sw_prox_core_asking(&c));
    LIE(); sw_prox_core_motion(&c, 130000, true, false, false); sw_prox_core_tick(&c, 134000, true, true);
    CK("a call that starts meanwhile puts the question off", sw_prox_core_tick(&c, 138000, false, true) == SW_PROX_HOLD && sw_prox_core_tick(&c, 139000, false, true) == SW_PROX_LOCK);
    sw_prox_core_pin_unlocked(&c, 0); for (int64_t q = 60000; q < 119000; q += 2000) sw_prox_core_observe(&c, q, one, weak, false, true);
    CK("weak only, never near: holds to two minutes", sw_prox_core_tick(&c, 119999, false, true) == SW_PROX_HOLD && sw_prox_core_tick(&c, 120000, false, true) == SW_PROX_LOCK);
    sw_prox_core_disarm(&c); sw_prox_core_motion(&c, 1, true, true, false); CK("locked: motion opens nothing", sw_prox_core_tick(&c, 2, false, true) == SW_PROX_INACTIVE && !c.armed);
    /* (1.2.43) the review of 1.2.42 */
    LIE(); sw_prox_core_motion(&c, 130000, true, false, false); sw_prox_core_sight(&c, 134900, -60);
    CK("heard at 4.9 s: another task judging at 5 s doesn't lock", sw_prox_core_tick(&c, 135000, false, true) == SW_PROX_HOLD);
    sw_prox_core_pin_unlocked(&c, 0); sw_prox_core_observe(&c, 100000, one, in, false, true); for (int i = 1; i < 5; i++) sw_prox_core_observe(&c, 100000 + i * 2000, none, weak, false, true);
    sw_prox_core_sight(&c, 109900, -90); CK("a weak one just heard, no window yet: not gone", sw_prox_core_tick(&c, 110000, false, true) == SW_PROX_HOLD);
    CK("and it alone starts no rest from listening", !sw_prox_core_resting(&c, 110000));
    LIE(); sw_prox_core_motion(&c, 130000, true, false, false); sw_prox_core_sight(&c, 131000, SW_PROX_RSSI_HAND_DBM - 1); CK("one too weak answers nothing", sw_prox_core_tick(&c, 135000, false, true) == SW_PROX_LOCK);
    sw_prox_core_pin_unlocked(&c, 0); sw_prox_core_observe(&c, 90000, one, in, false, true); sw_prox_core_motion(&c, 90000, true, false, false);
    sw_prox_core_motion(&c, 149800, false, false, false); sw_prox_core_motion(&c, 150300, true, false, false); CK("picked up right at the minute: asked", sw_prox_core_asking(&c));
    sw_prox_core_disarm(&c); sw_prox_core_sight(&c, 1, -30); CK("locked: a sighting opens nothing", !c.armed && !c.heard_ms && sw_prox_core_tick(&c, 2, false, true) == SW_PROX_INACTIVE);
    printf("fails=%d\n", bad); return bad != 0;
}'''
bad = 0
def ck(n, v):
    global bad; print("PASS" if v else "FAIL", n); bad += not v
with tempfile.TemporaryDirectory() as d:
    pathlib.Path(d, "t.c").write_text(C)
    b = subprocess.run(["cc", "-std=gnu11", "-Wall", "-Wextra", "-Werror", "-fsanitize=address,undefined", "-I", str(M), f"{d}/t.c", str(M/"stopwatch_prox_core.c"), "-o", f"{d}/t"], capture_output=True, text=True)
    if b.returncode: print(b.stderr[:2500]); ck("compiles", False)
    else:
        r = subprocess.run([f"{d}/t", str(T/"stopwatch_walk.csv")], capture_output=True, text=True); print(r.stdout, r.stderr[:1500]); ck("rules", r.returncode == 0)
p, b = (M/"stopwatch_proximity.c").read_text(), (M/"boards/board_m5stack_stopwatch.c").read_text()
ck("motion is taken before anything is judged", p.index("sw_prox_core_motion(") < p.index("bool rest = ") < p.index("d = sw_prox_core_observe("))
ck("the sensor is read outside our lock", p.index("unlock();\n        int mg") < p.index("sw_prox_core_motion("))
ck("only the accelerometer is on", "IMU_REG_PWR_CTRL, (uint8_t[]){ 0x04 }" in b)
sys.exit(bool(bad))
