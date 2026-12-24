#!/usr/bin/env python3
"""1.2.35: the transition rules (stopwatch_fade.h) and where they are used."""
import pathlib, subprocess, sys, tempfile
M = pathlib.Path(__file__).resolve().parents[1] / "components/muse"
ui = (M / "muse_ui.c").read_text()
C = r'''
#include <stdio.h>
#include "stopwatch_fade.h"
static int bad; static void ok(const char *n, bool v) { printf("%s %s\n", v ? "PASS" : "FAIL", n); bad += !v; }
int main(void)
{
    sw_fade_t f = { 0 }; int64_t t = 1000; int did = 0, when = 0, dark_ok = 1, steps = 0, last = 256;
    ok("at rest: the person's brightness", sw_fade_pct(&f, t, 60) == 60);
    sw_fade_out(&f, t, 2);
    int64_t end = 0;
    for (int ms = 0; ms < 400; ms += 5) {
        int64_t n = t + ms;
        if (ms % 15 == 0) { int a = sw_fade_run(&f, n); if (a) { did += a; when = ms; if (sw_fade_level(&f, n)) dark_ok = 0; } }
        if (ms % 40 == 0) sw_fade_framed(&f, n);
        if (ms % 40 == 20) sw_fade_drawn(&f, n);
        int l = sw_fade_level(&f, n); if (l != last) steps++; last = l;
        if (did && f.phase == SW_FADE_NONE && !end) end = ms;
    }
    printf("  action at %d ms, done at %d ms, %d steps\n", when, (int)end, steps);
    ok("the action is done once, in the dark, at once", did == 2 && dark_ok && when <= 60);
    ok("all over within 0.3 s", end && end <= 300); ok("in many small steps", steps >= 10);
    f = (sw_fade_t){ 0 }; sw_fade_cut(&f, t); ok("a change of its own: dark before it is drawn", !sw_fade_level(&f, t));
    sw_fade_drawn(&f, t + 60); ok("then back up", f.phase == SW_FADE_IN && !sw_fade_level(&f, t + 60) && sw_fade_level(&f, t + 125) == 128);
    sw_fade_cut(&f, t + 125); ok("a second change is dark again", f.phase == SW_FADE_DARK);
    sw_fade_run(&f, t + 125 + SW_FADE_DARK_MAX_MS); ok("a stuck drawing never leaves it dark", f.phase == SW_FADE_IN);
    int up = sw_fade_level(&f, t + 125 + SW_FADE_DARK_MAX_MS + 65);
    sw_fade_out(&f, t + 125 + SW_FADE_DARK_MAX_MS + 65, 1); ok("tapped on the way up: down from there, no flash", sw_fade_level(&f, t + 125 + SW_FADE_DARK_MAX_MS + 65) == up);
    sw_fade_out(&f, t + 400, 0); ok("a snap never drops the tap", f.act == 1);
    return bad != 0;
}'''
with tempfile.TemporaryDirectory() as d:
    pathlib.Path(d, "t.c").write_text(C)
    b = subprocess.run(["cc", "-std=c11", "-Wall", "-Wextra", "-Werror", "-fsanitize=address,undefined", "-I", str(M), f"{d}/t.c", "-o", f"{d}/t"], capture_output=True, text=True)
    if b.returncode: print("FAIL compiles\n", b.stderr[:2000]); sys.exit(1)
    r = subprocess.run([f"{d}/t"], capture_output=True, text=True); print(r.stdout, r.stderr[:800]); bad = r.returncode != 0
def body(h): i = ui.find(h + "\n{"); return ui[i:ui.index("\n}\n", i)] if i >= 0 else ""
snap, sleep, tick = body("static void on_stopwatch_tile_scroll_begin(lv_event_t *e)"), body("static bool update_sleep(void)"), body("static void frame_tick(lv_timer_t *timer)")
for n, good in (("a page snap waits for the dark", "lv_anim_set_delay" in snap and "sw_fade_out(" in snap),
                ("sleep ends any transition", "s_fade = (sw_fade_t){0}" in sleep),
                ("a call's captions never blink", "muse_voice_in_call()" in body("static void stopwatch_scene_sync(void)")),
                ("brightness goes through the transition", "sw_fade_pct(&s_fade" in ui),
                ("the scene is checked after each frame", "stopwatch_scene_sync()" in tick)):
    print("PASS" if good else "FAIL", n); bad |= not good
sys.exit(bad)
