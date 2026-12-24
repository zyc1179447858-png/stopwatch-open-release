#!/usr/bin/env python3
"""1.2.37: the time and date on a text face's edge. The shipped
stopwatch_edge_clock.h against layouts like the watch's and 3,000 random
ones, each placement checked again pixel by pixel by a separate checker
(ASan/UBSan); then how muse_ui.c wires it."""
import os, pathlib, re, subprocess, sys, tempfile
E = pathlib.Path(os.environ.get("SW_ROOT", pathlib.Path(__file__).resolve().parents[1])); M = E / "components/muse"
fails = []
def ck(name, ok):
    print(("PASS " if ok else "FAIL ") + name)
    if not ok: fails.append(name)
def fn(src, sig):
    if sig not in src: return ""
    i = src.index(sig); i = src.index("{", i + len(sig) - 1); k, n = i + 1, 1
    while n: n += (src[k] == "{") - (src[k] == "}"); k += 1
    return src[i:k]
C = r"""
#include <stdio.h>
#include <stdlib.h>
#include "stopwatch_edge_clock.h"
static int bad; static void ok(const char *n, int v) { printf("%s %s\n", v ? "PASS" : "FAIL", n); bad += !v; }
/* The second opinion: every pixel of the placed box, none shared. */
static int clear_of_all(const sw_edge_scene_t *s, sw_box_t b)
{
    double c = (s->screen - 1) / 2.0, r = s->screen / 2.0;
    for (int y = b.y1; y <= b.y2; y++)
        for (int x = b.x1; x <= b.x2; x++) {
            if ((x - c) * (x - c) + (y - c) * (y - c) > r * r) return 0;           /* off the glass */
            for (int i = 0; i < s->nbox; i++) { sw_box_t o = s->box[i]; if (x >= o.x1 && x <= o.x2 && y >= o.y1 && y <= o.y2) return 0; }
            for (int i = 0; i < s->nring; i++) if (sw_ring_has(&s->ring[i], x + 0.5, y + 0.5)) return 0;
        }
    return 1;
}
static sw_edge_scene_t watch(void)
{
    sw_edge_scene_t s = { .screen = 466 };
    sw_edge_add_box(&s, sw_box(60, 100, 346, 266));    /* the text's box */
    sw_edge_add_box(&s, sw_box(260, 52, 90, 24));      /* battery, top right */
    sw_edge_add_box(&s, sw_box(120, 392, 60, 24));     /* page, bottom left */
    sw_edge_add_ring(&s, (sw_ring_t){ 233, 233, 233, 6, -40, 40, false });   /* the right arc */
    sw_edge_add_ring(&s, (sw_ring_t){ 233, 233, 228, 5, 0, 360, true });     /* the reading ring */
    return s;
}
int main(void)
{
    sw_edge_scene_t s = watch(); sw_box_t t, d;
    ok("the time fits on the battery's row, at the left", sw_edge_place(&s, sw_box(466 - 350, 52, 62, 24), +1, &t) && t.y1 == 52 && t.x2 < 233);
    ok("clear of everything, on the glass", clear_of_all(&s, t));
    sw_edge_add_box(&s, t);
    ok("the date fits on the page's row, at the right", sw_edge_place(&s, sw_box(466 - 120 - 150, 392, 150, 24), -1, &d) && d.y1 == 392 && d.x1 > 180);
    ok("clear of everything, the time too", clear_of_all(&s, d));
    ok("time and date never meet the battery or the page with less than the gap",
       !sw_box_hit(t, s.box[1], SW_EDGE_GAP - 1) && !sw_box_hit(d, s.box[2], SW_EDGE_GAP - 1));
    /* the right arc reaching down to the date's row: moves inward, or not at all */
    s = watch(); s.ring[0].end = 80;
    if (sw_edge_place(&s, sw_box(466 - 120 - 150, 392, 150, 24), -1, &d)) ok("a long right arc: the date moves off it", clear_of_all(&s, d) && !sw_ring_hit(&s.ring[0], d, 0));
    else ok("a long right arc: no room, no date", 1);
    /* text taking the whole screen: nothing anywhere */
    s = watch(); sw_edge_add_box(&s, sw_box(0, 0, 466, 466));
    ok("text everywhere: nothing is placed", !sw_edge_place(&s, sw_box(116, 52, 62, 24), +1, &t));
    /* a wide date that can't fit: refused, never squeezed over something */
    s = watch();
    ok("a date wider than the row: refused", !sw_edge_place(&s, sw_box(0, 392, 460, 24), -1, &d));
    ok("a full scene refuses more", ({ sw_edge_scene_t f = { .screen = 466 }; int n = 0; while (sw_edge_add_box(&f, sw_box(0, 0, 1, 1))) n++; n == SW_EDGE_BOXES; }));
    /* rings: the sector's own rules */
    sw_ring_t r = { 233, 233, 233, 6, -40, 40, false };
    ok("ring: on it at 3 o'clock, not at 6", sw_ring_has(&r, 463, 233) && !sw_ring_has(&r, 233, 463) && !sw_ring_has(&r, 233, 233));
    sw_ring_t w = { 233, 233, 233, 6, 300, 60, false };
    ok("ring: a sector across 0 degrees", sw_ring_has(&w, 463, 233) && sw_ring_has(&w, 233 + 200, 233 - 110) && !sw_ring_has(&w, 3, 233));
    /* 3,000 random layouts: whatever is placed is clear of all of it */
    srand(1237); int placed = 0, wrong = 0;
    for (int n = 0; n < 3000; n++) {
        sw_edge_scene_t q = { .screen = 466 };
        int k = rand() % 8;
        for (int i = 0; i < k; i++) sw_edge_add_box(&q, sw_box(rand() % 440, rand() % 440, 4 + rand() % 200, 4 + rand() % 120));
        if (rand() % 2) { int a = rand() % 360; sw_edge_add_ring(&q, (sw_ring_t){ 233, 233, 200 + rand() % 34, 2 + rand() % 10, a, a + 10 + rand() % 200, false }); }
        if (rand() % 3 == 0) sw_edge_add_ring(&q, (sw_ring_t){ 233, 233, 228, 4, 0, 360, true });
        sw_box_t want = sw_box(rand() % 400, rand() % 440, 20 + rand() % 140, 24), got;
        if (sw_edge_place(&q, want, rand() % 2 ? 1 : -1, &got)) { placed++; wrong += !clear_of_all(&q, got); }
    }
    printf("  random layouts: %d placed\n", placed);
    ok("random layouts: never on anything, never off the glass", placed > 300 && !wrong);
    return bad != 0;
}"""
with tempfile.TemporaryDirectory() as d:
    pathlib.Path(d, "t.c").write_text(C)
    b = subprocess.run(["cc", "-std=gnu11", "-O1", "-Wall", "-Wextra", "-Werror", "-fsanitize=address,undefined", "-I", str(M), f"{d}/t.c", "-lm", "-o", f"{d}/t"], capture_output=True, text=True)
    if b.returncode: print(b.stderr[:2500]); ck("compiles", False)
    else:
        r = subprocess.run([f"{d}/t"], capture_output=True, text=True, timeout=120); print(r.stdout, r.stderr[:1500]); ck("rules", r.returncode == 0)
ui = (M / "muse_ui.c").read_text(encoding="utf-8")
es = fn(ui, "static void edge_sync(sw_edge_t *e, lv_obj_t *root, bool show, int time_y)\n{")
ck("never a made-up time, never locked", "s_clock_hour < 0 || !s_clock_text[0] || muse_passcode_locked()" in es)
ck("the text's whole box is always kept clear", "sw_box(STOPWATCH_TEXT_X, STOPWATCH_TEXT_Y, STOPWATCH_TEXT_W, STOPWATCH_TEXT_H)" in es)
ck("the time mirrors the battery, the date the page number", "s_w - (STOPWATCH_BATTERY_X + STOPWATCH_BATTERY_W)" in es and "s_w - STOPWATCH_PAGE_X" in es and "STOPWATCH_PAGE_Y" in es)
ck("the date keeps clear of the time", es.index("edge_set(e->time") < es.index("sw_edge_add_box(&sc, at);") < es.index("edge_set(e->date, date"))
ck("a full date, then a short one, then none", es.index("edge_set(e->date, date, at)") < es.index("edge_set(e->date, brief, at)") < es.index("else lv_obj_add_flag(e->date, LV_OBJ_FLAG_HIDDEN);"))
sc = fn(ui, "static bool edge_scene(lv_obj_t *root, const sw_edge_t *e, sw_edge_scene_t *sc, uint32_t *sig, int depth)\n{")
ck("what is shown is avoided: hidden things are not, arcs as rings, screen planes looked into",
   "LV_OBJ_FLAG_HIDDEN" in sc and "lv_arc_class" in sc and "sw_edge_add_ring" in sc and "edge_scene(o, e, sc, sig, depth + 1)" in sc)
ck("a scene too full shows nothing", "if (!fits) { edge_hide(e);" in es)
el = fn(ui, "static lv_obj_t *edge_label(lv_obj_t *parent, lv_text_align_t align)\n{")
ck("the labels never take a tap or a swipe", "lv_obj_remove_flag(l, LV_OBJ_FLAG_CLICKABLE" in el)
rv = fn(ui, "static bool sync_stopwatch_review(bool face_ready)\n{")
ck("review: placed after the battery, page and arcs are set", rv.index("lv_obj_set_hidden(s_review_position, !numbered);") < rv.index("edge_sync(&s_review_edge, s_review_surface, show, STOPWATCH_BATTERY_Y);"))
ck("live reply: after its battery and arc", ui.index("if (s_reply_arc) lv_obj_set_hidden(s_reply_arc, !text_face);") < ui.index("edge_sync(&s_reply_edge, s_stopwatch_face_chrome, text_face, STOPWATCH_LIVE_BATTERY_Y);"))
ck("built on both text faces", "edge_build(&s_review_edge, s_review_surface);" in ui and "edge_build(&s_reply_edge, s_stopwatch_face_chrome);" in ui)
print(f"fails={len(fails)}"); sys.exit(bool(fails))
