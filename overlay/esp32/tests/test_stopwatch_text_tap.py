#!/usr/bin/env python3
"""1.2.35: a tap on a reply brings the idle_face back and keeps the reply.
1.2.37: a tap on the idle_face then changes the pattern, never the text again.
Runs the production touch handler."""
import pathlib, subprocess, sys, tempfile
M = pathlib.Path(__file__).resolve().parents[1] / "components/muse"
ui = (M / "muse_ui.c").read_text()
def fn(s, head): i = s.index(head); return s[i:s.index("\n}\n", i) + 3]
C = r'''
#include <stdio.h>
#include <stdlib.h>
#include <stdbool.h>
#include <stdint.h>
#include <stdatomic.h>
#include "muse_volume_swipe.h"
#include "stopwatch_keys.h"
typedef struct { int x, y; } lv_point_t; typedef int lv_obj_t; typedef int lv_event_code_t;
typedef struct { lv_obj_t *t; int code; } lv_event_t; typedef int muse_mode_t;
enum { LV_EVENT_PRESSED, LV_EVENT_PRESSING, LV_EVENT_RELEASED, LV_EVENT_PRESS_LOST, LV_EVENT_LONG_PRESSED };
enum { MUSE_MODE_IDLE, MUSE_MODE_LISTENING, MUSE_MODE_THINKING, MUSE_MODE_SPEAKING };
static lv_obj_t face, surface, *s_review_surface = &surface; static atomic_bool s_review_surface_shown;
static bool s_volume_swiping; static muse_volume_swipe_t s_volume_swipe; static int s_h = 466;
static int s_sw_swipe_y0, s_sw_swipe_y; static lv_point_t pt;
static int mode, page; static bool kept, active, text_up, call;
static lv_obj_t *lv_event_get_target(lv_event_t *e) { return e->t; }
static lv_obj_t *lv_event_get_current_target(lv_event_t *e) { return e->t; }
static int lv_event_get_code(lv_event_t *e) { return e->code; }
static int lv_indev_active(void) { return 0; }
static void lv_indev_get_point(int i, lv_point_t *p) { (void)i; *p = pt; }
static void update_tileview_swipe(void) {}
static bool stopwatch_review_available(void) { return true; }
static bool volume_swipe_allowed(void) { return true; }
static int muse_state_mode(void *p) { (void)p; return mode; }
static bool muse_voice_in_call(void) { return call; }
static bool aloud; static int hushes; static bool muse_hatch_hush(void) { if (!aloud) return false; aloud = false; hushes++; return true; }
static bool muse_voice_text_up(void) { return text_up; }
static void muse_voice_text_dismiss(void) { text_up = false; }
static bool muse_review_active(void) { return active; }
static void muse_review_close(void) { active = false; }
static bool muse_review_step(int d) { if (!kept) return false; if (!active) { active = true; page = 0; } else page += d; return true; }
typedef struct { bool available; } muse_review_snapshot_t;
static void muse_review_snapshot(char *o, size_t n, muse_review_snapshot_t *s) { (void)o; (void)n; s->available = kept; }
static bool f_locked; static bool muse_passcode_locked(void) { return f_locked; }
static int patterns = 2, pattern, pattern_changes;
static int stopwatch_idle_face_patterns(void) { return patterns; }
static bool stopwatch_idle_face_next_pattern(void) { if (patterns < 2) return false; pattern = (pattern + 1) % patterns; pattern_changes++; return true; }
static int64_t clk; static int64_t esp_timer_get_time(void) { return clk; }
#include "stopwatch_fade.h"
#include "stopwatch_face_patterns.h"
#define s_text_face text_up
#define TAG ""
#define ESP_LOGI(t, ...) ((void)snprintf(NULL, 0, __VA_ARGS__))
static sw_fade_t s_fade; static int s_review_at = 1, s_review_of = 3, dips;
''' + ui[ui.index("enum { PAGE_NONE, PAGE_OPEN"):ui.index("static void cancel_stopwatch_page_swipe(void)\n{")] + fn(ui, "static void cancel_stopwatch_page_swipe(void)\n{") + fn(ui, "static void on_stopwatch_page_swipe(lv_event_t *e)\n{") + r'''
static void go(int x0, int y0, int x1, int y1, bool hold)
{
    atomic_store(&s_review_surface_shown, active);
    lv_event_t e = { active ? &surface : &face, LV_EVENT_PRESSED }; pt = (lv_point_t){ x0, y0 }; on_stopwatch_page_swipe(&e);
    if (hold) { e.code = LV_EVENT_LONG_PRESSED; on_stopwatch_page_swipe(&e); }
    for (int i = 1; i <= 8; i++) { pt = (lv_point_t){ x0 + (x1 - x0) * i / 8, y0 + (y1 - y0) * i / 8 }; e.code = LV_EVENT_PRESSING; on_stopwatch_page_swipe(&e); }
    e.code = LV_EVENT_RELEASED; on_stopwatch_page_swipe(&e);
    if (s_fade.phase) { dips++; clk += SW_FADE_OUT_MS * 1000; page_do(sw_fade_run(&s_fade, clk / 1000)); s_fade = (sw_fade_t){ 0 }; }
    s_review_at = active ? page + 1 : 0; atomic_store(&s_review_surface_shown, active);
}
#define TAP go(233, 233, 235, 234, false)
static int bad; static void ok(const char *n, bool v) { printf("%s %s\n", v ? "PASS" : "FAIL", n); bad += !v; }
int main(void)
{
    kept = active = true; TAP; ok("a tap on the reply: the idle_face", !active && kept);
    TAP; ok("(1.2.37) the next tap changes the pattern, the text stays away", !active && kept && pattern == 1 && pattern_changes == 1);
    TAP; ok("and the next goes round", !active && pattern == 0 && pattern_changes == 2);
    patterns = 1; dips = 0; TAP; ok("one pattern only: nothing, nothing blinks, never the text", !active && !dips && pattern_changes == 2);
    patterns = 2; f_locked = true; dips = 0; TAP; ok("locked: no pattern change", !dips && pattern_changes == 2 && !active);
    f_locked = false; call = true; TAP; ok("in a call: no pattern change", pattern_changes == 2); call = false;
    mode = MUSE_MODE_THINKING; TAP; ok("(1.2.39) waiting for a reply, the cat in view: the next one", pattern_changes == 3 && !active); mode = MUSE_MODE_LISTENING; TAP; ok("listening: no pattern change", pattern_changes == 3); mode = MUSE_MODE_THINKING; page_do(PAGE_PATTERN); ok("the talk key lets go again: fine", pattern_changes == 4); mode = MUSE_MODE_LISTENING; page_do(PAGE_PATTERN); ok("a talk press in the dip wins over the cat", pattern_changes == 4); mode = MUSE_MODE_IDLE;
    page_do(PAGE_OPEN); ok("the kept reply still opens (history, up swipe)", active && page == 0);
    go(233, 300, 233, 180, false); ok("an up swipe still turns the page", active && page == 1);
    go(233, 180, 233, 300, false); ok("and back", active && page == 0);
    dips = 0; go(233, 180, 233, 300, false); ok("no page before the first: nothing blinks", !dips && page == 0);
    go(120, 233, 320, 233, false); ok("a sideways drag is not a tap", active);
    go(233, 233, 233, 233, true); ok("nor is a long press", active);
    active = false; mode = MUSE_MODE_SPEAKING; text_up = true; TAP; ok("while it is said: put away, not opened behind", !text_up && !active);
    { int was = pattern_changes; TAP; ok("(1.2.39) a second tap then changes the cat, opens nothing", !active && pattern_changes == was + 1); }
    mode = MUSE_MODE_THINKING; text_up = false; TAP; ok("waiting: a tap never brings the last reply", !active);
    mode = MUSE_MODE_LISTENING; text_up = true; TAP; ok("words being said stay up", text_up);
    mode = MUSE_MODE_SPEAKING; call = text_up = true; TAP; ok("a call's captions stay up", text_up && !active);
    call = text_up = false; mode = MUSE_MODE_LISTENING; active = false; page_do(PAGE_OPEN); ok("a talk press in the dip wins", !active);
    mode = MUSE_MODE_IDLE; kept = false; patterns = 1; dips = 0; TAP; ok("nothing kept, one pattern: nothing blinks", !dips);
    return bad != 0;
}'''
with tempfile.TemporaryDirectory() as d:
    pathlib.Path(d, "t.c").write_text(C)
    b = subprocess.run(["cc", "-std=gnu11", "-Wall", "-Wextra", "-fsanitize=address,undefined", "-I", str(M), "-I", str(pathlib.Path(__file__).parent), f"{d}/t.c", "-lm", "-o", f"{d}/t"], capture_output=True, text=True)
    if b.returncode: print("FAIL compiles\n", b.stderr[:3000]); sys.exit(1)
    r = subprocess.run([f"{d}/t"], capture_output=True, text=True, timeout=30); print(r.stdout, r.stderr[:800]); sys.exit(r.returncode != 0)
