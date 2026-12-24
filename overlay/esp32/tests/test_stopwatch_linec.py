#!/usr/bin/env python3
"""Line C: auto text size (native 40px short / 32px fallback) + idle_face pack.
Run from esp32/ : python3 tests/test_stopwatch_linec.py [esp32_root]
RED on 1.2.19 (no 40px tier, no idle_face module)."""
import math, os, re, subprocess, sys, tempfile

ROOT = sys.argv[1] if len(sys.argv) > 1 else os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
M = os.path.join(ROOT, "components/muse")
fails = []
def chk(name, cond):
    print(("PASS " if cond else "FAIL ") + name)
    if not cond: fails.append(name)
def read(p):
    try: return open(p, errors="ignore").read()
    except OSError: return ""

layout = read(f"{M}/stopwatch_text_layout.h")
ui = read(f"{M}/muse_ui.c")
cmake = read(f"{M}/CMakeLists.txt")
idle_face = read(f"{M}/stopwatch_idle_face.c")
idle_face_h = read(f"{M}/stopwatch_idle_face.h")
core = read(f"{M}/stopwatch_idle_core.c")

def const(name):
    m = re.search(rf"#define {name} (\d+)", layout)
    return int(m.group(1)) if m else None

face = read(f"{M}/stopwatch_a_face.c")
chk("40px font in CMake", "stopwatch_font_cjk_40.c" in cmake)
chk("40px font file native", "stopwatch_font_cjk_40" in read(f"{M}/fonts/stopwatch_font_cjk_40.c")[:200000] or
    os.path.exists(f"{M}/fonts/stopwatch_font_cjk_40.c"))
chk("ui tries 40 by measured size", "stopwatch_big_font" in face and "muse_chat_round_text" in face)
chk("glyph coverage check (no mixed fallback)", "!hero && stopwatch_big_covers(sentence)" in face)
chk("colours kept (same coloured label)", "stopwatch_label_set_colored(a->body, body)" in face)
chk("no bitmap transform on body", face and "transform_scale" not in face)

chk("idle_face module+header", bool(idle_face and idle_face_h))
chk("idle_face in CMake", "stopwatch_idle_face.c" in cmake)
chk("pack magic BANI", '"BANI"' in core and "SWBG1" not in idle_face + idle_face_h)
chk("pack raw in files partition, not app", 'FACEPACK_PARTITION "files"' in idle_face and "esp_partition_read" in idle_face)
chk("ROM tinfl with spare guard", "tinfl_decompress" in idle_face and "TINFL_FLAG_HAS_MORE_INPUT" in idle_face)
chk("bounds-checked index", "bytes > size - off" in core)   # behaviour: test_stopwatch_idle_core.py
chk("missing pack disables (fallback)", "s_disabled" in idle_face)
chk("ui hooks idle_face tick", "stopwatch_idle_face_tick" in ui)
chk("speaking/text priority", "bool face_up = !text_face" in ui)
# 1.2.26: the idle face is opaque, last in the chrome plane, and official lettering is gone from it.
build = ui[ui.find("static void build_stopwatch_review(void)"):]
chk("idle face built over the reply, under review", 0 < build.find("stopwatch_battery_label(") <
    build.find("stopwatch_idle_face_build(") < build.find("s_review_surface = "))
chk("idle face is opaque", "LV_OPA_COVER" in idle_face)
chk("idle face uses no Montserrat/unscii", "montserrat" not in idle_face + read(f"{M}/stopwatch_text_chrome.h") and "unscii" not in idle_face)
chk("no page dots", "lv_obj_add_flag(s_dots[i], LV_OBJ_FLAG_HIDDEN);" in ui and "STOPWATCH_REVIEW || (page" in ui)
def hc(name):
    m = re.search(rf"#define {name} (\d+)", idle_face_h); return int(m.group(1)) if m else 0
cy, cw, by, bx, ly, lw, lh = map(hc, ("SW_IDLE_CLOCK_Y", "SW_IDLE_CLOCK_W", "SW_IDLE_BATTERY_Y", "SW_IDLE_BATTERY_X",
                                        "SW_IDLE_LINE_Y", "SW_IDLE_LINE_W", "SW_IDLE_LINE_H"))
chk("clock clears the battery", (466 + cw) // 2 <= bx)
inside = lambda x, y: math.hypot(x - 233, y - 233) <= 229
chk("battery inside the circle", inside(bx + const("STOPWATCH_BATTERY_W"), by))
chk("status line inside the circle", inside((466 + lw) // 2, ly + lh - 4))

# The name on the rim: inside the circle (and the r225 arc), clear of the
# clock on the idle face, of the text, title and page number on a text page.
def hf(name): return float(re.search(rf"#define {name} ([\d.]+)", layout).group(1))
nr, nb = hf("STOPWATCH_NAME_R"), hf("STOPWATCH_NAME_BOX")
chk("the name comes from the user config", "stopwatch_user_name()" in read(f"{M}/stopwatch_text_chrome.h") and "s_name[NAME_MAX_BYTES + 1] = SW_USER_NAME" in read(f"{M}/stopwatch_user.c"))
def letters(mid, nr=nr): return [(233 + nr * math.cos(t), 233 + nr * math.sin(t)) for t in
                          (math.radians(hf(mid) + (i - 2.5) * hf("STOPWATCH_NAME_STEP")) for i in range(6))]
ink = 9   # a 20 px capital reaches this far from its middle (15 px tall, up to 18 wide)
chk("name inside the arc", nr + ink <= 225)
chk("idle name clear of the clock", all(x + ink <= (466 - cw) // 2 for x, y in letters("STOPWATCH_NAME_IDLE_MID", hf("STOPWATCH_NAME_IDLE_R"))))
chk("page name below the text and number", all(y - ink >= 391 and (y - ink >= 401 + 24 - 4 or x - ink > 114 + 84) for x, y in letters("STOPWATCH_NAME_PAGE_MID")))
chk("page name on review and the leftmost page", ui.count("STOPWATCH_NAME_PAGE_MID") == 1 and read(f"{M}/muse_latest_reply.c").count("STOPWATCH_NAME_PAGE_MID") == 1)

# The A body, wrapped by the shipped code in both sizes: every row inside the
# circle (r225, its own equation here), nothing lost, no character alone.
src = r"""
#include <stdio.h>
#include <string.h>
#include "muse_chat_priv.h"
#include "muse_state.h"
void muse_state_page(const char *t, int *c, int *l) { (void)t; *c = 30; *l = 11; }
static int cell;
static int glyph(uint32_t g, uint32_t n, int *l, int *r) { (void)n; *l = 0; return *r = g < 0x80 ? cell / 2 : cell; }
int main(void)
{
    static const int tops[] = {STOPWATCH_A_SHORT_BODY_Y, 198}, bottoms[] = {STOPWATCH_A_BODY_BOTTOM, STOPWATCH_A_BODY_BOTTOM_ACTION};
    for (int big = 0; big < 2; big++) for (int t = 0; t < 2; t++) for (int b = 0; b < 2; b++) for (int n = 1; n < 90; n++) {
        char in[400] = "", out[400];
        for (int i = 0; i < n; i++) strcat(in, "字");
        stopwatch_band_t band = big ? (stopwatch_band_t){tops[t], bottoms[b], STOPWATCH_A_BIG_LINE_H, STOPWATCH_A_BIG_INK_TOP, STOPWATCH_A_BIG_INK_BOTTOM}
                                    : (stopwatch_band_t){tops[t], bottoms[b], STOPWATCH_FONT_LINE_H, STOPWATCH_INK_TOP, STOPWATCH_INK_BOTTOM};
        cell = big ? 40 : 32;
        int rows = muse_chat_round_text(in, &band, glyph, out, sizeof(out));
        printf("%d %d %d %d %d %d %d", cell, tops[t], bottoms[b], band.line_h + STOPWATCH_LINE_SPACE, n, rows, rows ? stopwatch_band_top(&band, rows) : 0);
        int w = 0;
        for (const char *p = out; rows; p++) { if (!*p || *p == '\n') { printf(" %d", w / 3); w = 0; if (!*p) break; } else w++; }
        puts("");
    }
    return 0;
}"""
with tempfile.TemporaryDirectory() as d:
    open(f"{d}/h.c", "w").write(src)
    r = subprocess.run(["cc", "-include", f"{ROOT}/tests/host_compat.h", "-std=gnu11", "-Wall", "-Wextra", "-fsanitize=address,undefined",
                        "-DCONFIG_MUSE_LATEST_REPLY=1", "-DCONFIG_MUSE_BOARD_M5STACK_STOPWATCH=1", "-I", M, "-I", f"{ROOT}/simulator/compat",
                        f"{d}/h.c", f"{M}/muse_chat_text.c", f"{M}/muse_text.c", "-lm", "-o", f"{d}/h"], capture_output=True, text=True)
    out = subprocess.run([f"{d}/h"], capture_output=True, text=True).stdout if r.returncode == 0 else ""
    if r.returncode: print(r.stderr[:1500])
chk("A body host build", bool(out))
hs = [int(x) for x in re.findall(r"#define STOPWATCH_A_HERO_(?:H|UNDER) (\d+)", layout)]
def hero_top(t, b, k):
    h = sum(hs) + k * 40 - 4
    return t + (b - t - h) // 2 if h <= b - t else -1
chk("number and sentence centred together, under the rule", len(hs) == 2 and all(
    hero_top(94, b, k) >= 92 and abs(hero_top(94, b, k) + (sum(hs) + k * 40 - 4) / 2 - (94 + b) / 2) <= 1
    for b, most in ((386, 4), (322, 3)) for k in range(1, most + 1)))
hold = {}; inside_ok = lost = alone = band_ok = True
for line in out.splitlines():
    cell, top, bottom, pitch, n, rows, y0, *w = map(int, line.split())
    if not rows: continue
    hold[cell, top, bottom] = n
    lost &= sum(w) == n and len(w) == rows
    alone &= rows == 1 or w[-1] >= 2
    band_ok &= y0 >= top and y0 + rows * pitch - 4 <= bottom
    for i, k in enumerate(w):
        for y in (y0 + i * pitch + 1, y0 + i * pitch + (45 if cell == 40 else 33)):
            inside_ok &= math.hypot(k * cell / 2, y - 233) <= 225
chk("A rows inside the circle", bool(hold) and inside_ok)
chk("A rows inside their band", band_ok)
chk("A body loses nothing", lost)
chk("A body leaves no character alone", alone)
print("capacity (cell, top, bottom): chars", hold)
chk("a whole short reply (44) fits at 40px", hold.get((40, 94, 386), 0) >= 44)

print(f"fails={len(fails)}")
sys.exit(1 if fails else 0)
