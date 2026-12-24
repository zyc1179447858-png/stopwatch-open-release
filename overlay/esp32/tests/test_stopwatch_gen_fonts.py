#!/usr/bin/env python3
"""The font maker's compressed rows, read back by LVGL's own code
(lv_font_fmt_txt.c, cut out and compiled), and its character maps."""
import pathlib, random, re, subprocess, sys, tempfile
E = pathlib.Path(__file__).resolve().parents[1]; sys.path.insert(0, str(E / "tools/muse"))
try: import gen_stopwatch_cjk_fonts as g
except ImportError: print("SKIP needs Pillow"); sys.exit(0)
src = E / "managed_components/lvgl__lvgl/src/font/fmt_txt/lv_font_fmt_txt.c"
if not src.exists(): src = next((E / "managed_components").glob("lvgl__lvgl/src/**/lv_font_fmt_txt.c"), None)
if not src: print("SKIP needs LVGL: build once first"); sys.exit(0)
t = src.read_text(); bad = 0
def ck(n, ok):
    global bad; print("PASS" if ok else "FAIL", n); bad += not ok
def cut(head): i = t.rindex(head); return t[i:t.index("\n}\n", i) + 3]
C = '''#include <stdint.h>
#include <stdio.h>
#define LV_ASSERT(x) (void)0
enum { RLE_STATE_SINGLE, RLE_STATE_REPEATED, RLE_STATE_COUNTER };
typedef struct { uint32_t rdp; const uint8_t *in; uint8_t bpp, prev_v, count; int state; } lv_font_fmt_rle_t;
static lv_font_fmt_rle_t font_rle;
''' + "".join(cut(h) for h in ("static inline uint8_t get_bits(", "static inline void rle_init(", "static inline uint8_t rle_next(")) + '''
int main(void) { int bpp, n, len; static uint8_t in[200000];
  while (scanf("%d %d %d", &bpp, &n, &len) == 3) { for (int i = 0; i < len; i++) { int v; if (scanf("%d", &v) != 1) return 1; in[i] = (uint8_t)v; } in[len] = in[len + 1] = 0;
    rle_init(in, (uint8_t)bpp); for (int i = 0; i < n; i++) printf("%d ", rle_next()); puts(""); } }
'''
r = random.Random(7); cases = []
for k in range(400):
    bpp, w, h = r.choice((2, 4)), r.randint(1, 60), r.randint(1, 60)
    stay, v, px = r.choice((.1, .6, .97, .995)), 0, []
    for _ in range(w * h):
        if r.random() > stay: v = r.randrange(1 << bpp)
        px.append(v)
    cases.append((px, w, h, bpp, g.encode(px, w, bpp)))
for run in range(1, 170):   # every length of run, alone and with something after
    for tail in ([], [3]): px = [1] + [0] * run + tail; cases.append((px, len(px), 1, 4, g.encode(px, len(px), 4)))
with tempfile.TemporaryDirectory() as d:
    pathlib.Path(d, "t.c").write_text(C)
    subprocess.run(["cc", "-std=gnu11", "-fsanitize=address,undefined", f"{d}/t.c", "-o", f"{d}/t"], check=True)
    out = subprocess.run([f"{d}/t"], input="\n".join(f"{b} {w * h} {len(e)} {' '.join(map(str, e))}" for px, w, h, b, e in cases), capture_output=True, text=True).stdout.splitlines()
def undo(v, w):
    for i in range(w, len(v)): v[i] ^= v[i - w]
    return v
ck("LVGL reads back every picture", len(out) == len(cases) and all(undo(list(map(int, o.split())), c[1]) == c[0] for o, c in zip(out, cases)))
ck("the script's own reader agrees", all(g.decode(e, w, h, b) == px for px, w, h, b, e in cases))
codes = sorted(set(g.FONTS["cjk_32"][5])); m = g.tables(codes)
ck("the maps hold every character once, in order", [c for _, r_ in m for c in r_] == codes and all(len(r_) >= 8 for s, r_ in m if s))
ck("no list reaches too far", all(r_[-1] - r_[0] < 65536 for _, r_ in m)); ck("3755 common characters", len(g.level1()) == 3755)
sys.exit(bool(bad))
