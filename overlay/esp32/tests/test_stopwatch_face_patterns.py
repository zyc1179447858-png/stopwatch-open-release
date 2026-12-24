#!/usr/bin/env python3
"""1.2.37: more than one idle-face pattern. The shipped stopwatch_idle_core.c
(discover, the offset reader, reopen) against packs built here (ASan), the
layout tool, and how the tap reaches it."""
import os, pathlib, re, subprocess, sys, tempfile
E = pathlib.Path(os.environ.get("SW_ROOT", pathlib.Path(__file__).resolve().parents[1])); M = E / "components/muse"
fails = []
def ck(name, ok):
    print(("PASS " if ok else "FAIL ") + name)
    if not ok: fails.append(name)
C = r"""
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include "stopwatch_face_patterns.h"
static int bad; static void ok(const char *n, int v) { printf("%s %s\n", v ? "PASS" : "FAIL", n); bad += !v; }
static uint8_t *blob; static uint32_t blob_n;
static bool rd(void *ctx, uint32_t off, void *dst, uint32_t len) { (void)ctx; if (off > blob_n || len > blob_n - off) return false; memcpy(dst, blob + off, len); return true; }
static bool inf(const uint8_t *z, uint32_t zlen, uint8_t *dst, uint32_t raw) { if (zlen != raw) return false; memcpy(dst, z, raw); return true; }   /* stored, not deflated */
static void *al(size_t n) { return malloc(n); }
static void p16(uint8_t *p, uint32_t v) { p[0] = v; p[1] = v >> 8; }
static void p32(uint8_t *p, uint32_t v) { p16(p, v & 0xFFFF); p16(p + 2, v >> 16); }
static uint32_t build(uint8_t *at, uint16_t color)
{
    uint32_t count = SW_FACEPACK_STATES, index = SW_FACEPACK_HDR, off = index + count * SW_FACEPACK_IDX;
    memset(at, 0, SW_FACEPACK_HDR); memcpy(at, "BANI", 4);
    p16(at + 4, 1); p16(at + 6, SW_FACEPACK_PX); p16(at + 8, SW_FACEPACK_PX); p16(at + 10, SW_FACEPACK_STATES); p32(at + 12, count); p32(at + 16, index);
    for (uint32_t s = 0; s < count; s++) {
        uint8_t *e = at + index + s * SW_FACEPACK_IDX; memset(e, 0, SW_FACEPACK_IDX);
        e[0] = (uint8_t)s; e[1] = 0; p16(e + 2, 0); p32(e + 4, off); p32(e + 8, SW_FACEPACK_REC + SW_FACEPACK_BASE_RAW);
        uint8_t *r = at + off; memset(r, 0, SW_FACEPACK_REC);
        p16(r, 0); p16(r + 2, 0); p16(r + 4, SW_FACEPACK_PX); p16(r + 6, SW_FACEPACK_PX); p32(r + 8, SW_FACEPACK_BASE_RAW); p32(r + 12, SW_FACEPACK_BASE_RAW);
        uint16_t *px = (uint16_t *)(r + SW_FACEPACK_REC); for (uint32_t i = 0; i < SW_FACEPACK_BASE_RAW / 2; i++) px[i] = color;
        off += SW_FACEPACK_REC + SW_FACEPACK_BASE_RAW;
    }
    return off;
}
static uint16_t shown(sw_facepack_t *b, const sw_facepack_io_t *io, uint32_t base, uint32_t size, bool *opened)
{
    sw_face_at_t at; sw_facepack_io_t here; sw_face_io(&at, io, base, &here);
    *opened = sw_facepack_reopen(b, &here, size - base);
    if (!*opened) return 0;
    sw_rect_t d; sw_show_t s = sw_facepack_show(b, SW_FACEPACK_IDLE, 0, &d);
    return s == SW_SHOW_DREW ? ((uint16_t *)b->canvas)[1234] : 0;
}
int main(void)
{
    uint32_t one = SW_FACEPACK_HDR + SW_FACEPACK_STATES * (SW_FACEPACK_IDX + SW_FACEPACK_REC + SW_FACEPACK_BASE_RAW);
    blob_n = 3 * (one + SW_FACE_ALIGN) + 8192; blob = calloc(1, blob_n);
    uint32_t a = 0, ea = build(blob + a, 0x1111), b0 = sw_face_align(a + ea), eb = build(blob + b0, 0x2222), c0 = sw_face_align(b0 + eb);
    uint32_t ec = build(blob + c0, 0x3333); (void)ec;
    sw_facepack_io_t io = { .read = rd, .inflate = inf, .alloc = al, .release = free, .ctx = NULL };
    static sw_facepack_t probe, face; uint32_t bases[SW_FACE_MAX];
    ok("the end of a pack is what it names", sw_facepack_pack_end(&io, blob_n) == ea);
    int n = sw_face_discover(&io, blob_n, &probe, bases);
    ok("three patterns, each at the next 4 KB after the last", n == 3 && bases[0] == 0 && bases[1] == b0 && bases[2] == c0 && b0 % SW_FACE_ALIGN == 0);
    bool o; uint16_t c;
    c = shown(&face, &io, bases[0], blob_n, &o); ok("the first shows", o && c == 0x1111);
    void *canvas = face.canvas;
    c = shown(&face, &io, bases[1], blob_n, &o); ok("the next shows in the same picture buffer", o && c == 0x2222 && face.canvas == canvas);
    c = shown(&face, &io, bases[2], blob_n, &o); ok("and the third", o && c == 0x3333 && face.canvas == canvas);
    c = shown(&face, &io, blob_n - 4096, blob_n, &o); ok("a place with no pack: refused, the buffer still the face's", !o && face.canvas == canvas && !face.usable);
    c = shown(&face, &io, bases[0], blob_n, &o); ok("and the one before opens again", o && c == 0x1111 && face.canvas == canvas);
    ok("a tap goes round", sw_face_next(0, 3) == 1 && sw_face_next(2, 3) == 0 && sw_face_next(0, 1) == 0 && sw_face_next(0, 0) == 0);
    memcpy(blob + b0, "XXXX", 4);
    ok("a broken second pack: one pattern, as an old flash", sw_face_discover(&io, blob_n, &probe, bases) == 1);
    memcpy(blob + b0, "BANI", 4); blob[0] = 'Z';
    ok("no first pack: none (the face keeps its text)", sw_face_discover(&io, blob_n, &probe, bases) == 0);
    ok("the probe holds no buffers", !probe.canvas && !probe.under);
    free(face.canvas); free(face.under); free(blob);
    return bad != 0;
}"""
with tempfile.TemporaryDirectory() as d:
    pathlib.Path(d, "t.c").write_text(C)
    b = subprocess.run(["cc", "-std=gnu11", "-Wall", "-Wextra", "-Werror", "-fsanitize=address,undefined", "-I", str(M), f"{d}/t.c", str(M / "stopwatch_idle_core.c"), "-o", f"{d}/t"], capture_output=True, text=True)
    if b.returncode: print(b.stderr[:3000]); ck("compiles", False)
    else:
        r = subprocess.run([f"{d}/t"], capture_output=True, text=True, timeout=60); print(r.stdout, r.stderr[:1500]); ck("rules", r.returncode == 0)
ui, bg = (M / "muse_ui.c").read_text(), (M / "stopwatch_idle_face.c").read_text()
i = ui.index("static void on_stopwatch_page_swipe(lv_event_t *e)\n{"); sw = ui[i:ui.index("\n}\n", i)]
ck("a tap on the idle_face changes the pattern, never opens the text", "page_go(PAGE_PATTERN);" in sw and "page_go(PAGE_OPEN);" not in sw)
pg = ui[ui.index("static void page_go(int act)\n{"):]; pg = pg[:pg.index("\n}\n")]
ck("one pattern only: nothing blinks; locked: nothing", "stopwatch_idle_face_patterns() > 1 && !muse_passcode_locked()" in pg)
pd = ui[ui.index("static void page_do(int act)\n{"):]; pd = pd[:pd.index("\n}\n")]
ck("never locked, in a call or mid-talk; opening the text only when idle", pd.index("muse_passcode_locked()") < pd.index("stopwatch_idle_face_next_pattern()") and "mode == MUSE_MODE_LISTENING" in pd and "(act == PAGE_OPEN && mode != MUSE_MODE_IDLE)" in pd)
ck("the tap follows the one rule, and says what it did", "sw_face_tap(review, turn, words, mode == MUSE_MODE_LISTENING, false)" in sw and "face tap: mode" in sw)
ck("the face looks for every pattern and keeps the wearer's choice", "sw_face_discover(" in bg and "sw_facepack_reopen(" in bg and 'nvs_open("sw_face"' in bg)
ck("a pattern that won't open leaves the one before up", "if (!use_pattern(from)) disable(" in bg)
us = ui[ui.index("static bool update_sleep(void)"):]; off = us[us.index("asleep && !s_dark"):us.index("!asleep && s_dark")]
ck("a dark screen brings the next pattern, not in a call or a turn", "if (!passcode_busy()) stopwatch_idle_face_rotate();" in off and off.index("panel_sleep(true)") < off.index("stopwatch_idle_face_rotate()"))
rot = bg[bg.index("void stopwatch_idle_face_rotate(void)"):] if "void stopwatch_idle_face_rotate(void)" in bg else ""; rot = rot[:rot.index("\n}\n")] if rot else ""
ck("it is already drawn when the screen lights, and wears no flash", "animate(" in rot and "save_pattern" not in rot)
st = (M / "muse_settings_ui.c").read_text()
ck("who is up is picked in Settings > Watch face, there only with two to pick from", "stopwatch_idle_face_use_set(" in st and "stopwatch_idle_face_has_set(0) && stopwatch_idle_face_has_set(1)" in st and "face_use_set" not in ui)
tool = E / "tools/sw_face_packs.py"
ck("the layout tool refuses to run without a limit", "required=True, type=lambda s: int(s, 0)" in tool.read_text())
sys.path.insert(0, str(E / "tools")); import sw_face_packs
ck("the layout tool reads this watch's numbers", sw_face_packs.consts()["SW_FACEPACK_STATES"] == 6)
print(f"fails={len(fails)}"); sys.exit(bool(fails))
