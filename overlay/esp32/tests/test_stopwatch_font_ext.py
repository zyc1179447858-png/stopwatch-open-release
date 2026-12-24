#!/usr/bin/env python3
"""The WenKai glyph pack: the shipped reader (stopwatch_swgf.h, under ASan)
against packs written here, good and damaged, and its place in the font chain.
SW_FONT_PACK=file.swgf also checks a real pack."""
import os, pathlib, random, re, struct, subprocess, sys, tempfile
E = pathlib.Path(os.environ.get("SW_ROOT", pathlib.Path(__file__).resolve().parents[1])); M = E / "components/muse"
fails = []
def ck(name, ok):
    print(("PASS " if ok else "FAIL ") + name)
    if not ok: fails.append(name)
C = r'''
#include <stdio.h>
#include <stdlib.h>
#include "stopwatch_swgf.h"
static uint8_t *d; static long n;
static bool rd(void *c, uint32_t o, void *p, uint32_t l) { (void)c; if ((long)o + l > n) return false; memcpy(p, d + o, l); return true; }
int main(int c, char **v) {
    FILE *f = fopen(v[1], "rb"); fseek(f, 0, 2); n = ftell(f); rewind(f); d = malloc(n ? n : 1); n = fread(d, 1, n, f);
    uint32_t bytes; if (n < SWGF_HDR) { puts("bad"); return 0; }
    int k = swgf_count(d, n, &bytes); swgf_rec_t *r = malloc(k * SWGF_REC + 1);
    if (!k || !rd(0, SWGF_HDR, r, k * SWGF_REC) || !swgf_index_ok(r, k, bytes)) { puts("bad"); return 0; }
    printf("%d\n", k);
    for (int i = 2; i < c; i++) {
        const swgf_rec_t *g = swgf_find(r, k, strtoul(v[i], 0, 0)); if (!g) { puts("none"); continue; }
        int s = (g->w + 3) & ~3; uint8_t *o = malloc(s * g->h);
        if (!swgf_draw(g, rd, 0, bytes, o, s)) { puts("cut"); free(o); continue; }
        printf("%d %d %d %d %d ", g->w, g->h, g->x, g->y, g->adv);
        for (int y = 0; y < g->h; y++) for (int x = 0; x < g->w; x++) printf("%x", o[y * s + x] / 17);
        puts(""); free(o);
    }
    free(r); free(d); return 0; }'''
src = (E / "tools/muse/pack_font.py").read_text()
ns = {}; exec(src[src.index("def rle("):src.index("def glyph(")], ns); rle = ns["rle"]   # the packer's own coder, no Pillow
random.seed(7)
glyphs = {0x4E01: (1, 1, 0, 0, 5, [15]), 0x7096: (30, 31, -1, -4, 32, [random.choice((0, 0, 0, 15, 15, 7, 3)) for _ in range(930)]),
          0x9F99: (48, 48, 1, 2, 32, [0] * 2304), 0xFFE5: (3, 5, 2, -3, 16, list(range(15)))}
def build(gl):
    base, recs, data = 16 + 12 * len(gl), b"", b""
    for cp, (w, h, x, y, a, px) in sorted(gl.items()):
        recs += struct.pack("<HBBbbBBI", cp, w, h, x, y, a, 0, base + len(data)); data += rle(px)
    return struct.pack("<4sHHHHI", b"SWGF", 1, len(gl), 32, 0, base + len(data)) + recs + data
with tempfile.TemporaryDirectory() as d:
    open(f"{d}/m.c", "w").write(C)
    subprocess.run(["cc", "-std=gnu11", "-Wall", "-Wextra", "-Werror", "-fsanitize=address,undefined", "-I", str(M), f"{d}/m.c", "-o", f"{d}/m"], check=True)
    def run(pack, *cps):
        open(f"{d}/p", "wb").write(pack)
        r = subprocess.run([f"{d}/m", f"{d}/p", *map(str, cps)], capture_output=True, text=True)
        return r.returncode, r.stdout.split("\n")
    good = build(glyphs)
    rc, out = run(good, *sorted(glyphs), 0x4E00, 0x1F600)
    ck("every glyph comes back pixel for pixel", rc == 0 and out[1:5] == [" ".join(map(str, g[:5])) + " " + "".join("%x" % p for p in g[5]) for _, g in sorted(glyphs.items())])
    ck("absent characters are absent", out[5:7] == ["none", "none"])
    def refused(p): rc, o = run(p, 0x7096); return rc == 0 and o[0] == "bad"
    ck("wrong magic", refused(b"BANI" + good[4:]))
    ck("wrong version", refused(good[:4] + b"\2\0" + good[6:]))
    ck("no glyphs", refused(good[:6] + b"\0\0" + good[8:]))
    ck("longer than the partition", refused(good[:-9]))
    ck("erased flash", refused(b"\xff" * 4096))
    ck("glyph past the end", refused(good[:24] + struct.pack("<I", 1 << 30) + good[28:]))
    ck("index out of order", refused(good[:16] + b"\xff\xff" + good[18:]))
    ck("oversized box", refused(good[:18] + b"\xff\xff" + good[20:]))
    cut = good[:12] + struct.pack("<I", len(good) - 4) + good[16:-4]
    ck("glyph data cut short", run(cut, 0xFFE5)[1][1] == "cut")
    clean = True
    for _ in range(400):
        b = bytearray(good)
        for _ in range(random.randint(1, 6)): b[random.randrange(len(b))] = random.randrange(256)
        clean &= run(bytes(b), *glyphs)[0] == 0
    ck("400 damaged packs: no bad memory access", clean)
    real = os.environ.get("SW_FONT_PACK")
    if real:
        l2 = [bytes((h, l)).decode("gb2312", "ignore") for h in range(0xD8, 0xF8) for l in range(0xA1, 0xFF)]
        want = [ord(c) for c in l2 if c] + [0x2014, 0x2026, 0x201C, 0x201D, 0xB0, 0x2103]
        rc, out = run(open(real, "rb").read(), *want)
        ck(f"real pack draws all {len(want)} of GB2312 level 2 and marks", rc == 0 and len(out) == len(want) + 2 and not {"none", "cut", "bad"} & set(out))
        ck("real pack leaves the 1 MiB it has", os.path.getsize(real) <= 0x100000)
ui, ext, pack, cm = (M / "muse_ui.c").read_text(), (M / "stopwatch_font_ext.c").read_text(), (E / "tools/muse/pack_idle_face.py").read_text(), (M / "CMakeLists.txt").read_text()
ck("chain: built-in, pack, official", "font.fallback = stopwatch_font_ext(caption_font());" in ui)
ck("in the build", '"stopwatch_font_ext.c"' in cm)
off = int(re.search(r"#define EXT_OFFSET (0x\w+)", ext).group(1), 16)
part = [l for l in (E / "partitions_muse.csv").read_text().split("\n") if l.startswith("files,")][0].split(",")
ck("offset is a sector, inside the partition, as the packer has it", off % 4096 == 0 and off + 0x100000 <= int(part[4], 16) and src.count(hex(off)) >= 3)
# muse_voice measures captions on a PSRAM stack, where any flash read aborts: the pack is mapped at boot, and only read as memory after.
code = re.sub(r"/\*.*?\*/", "", ext, flags=re.S); init = code[code.index("void stopwatch_font_ext_init(void)"):code.index("lv_font_t stopwatch_font_rare")]
ck("the flash is touched at boot only", not re.search(r"esp_partition_(read|mmap|find)|esp_flash|nvs_", code.replace(init, "")) and "esp_partition_mmap(" in init)
app = (M / "muse_app.c").read_text()
ck("mapped before the screen and the voice task start", 0 < app.index("stopwatch_font_ext_init();") < app.index("muse_ui_start()") and app.index("stopwatch_font_ext_init();") < app.index("muse_voice_start("))
photo = (M / "stopwatch_photo.c").read_text()
ck("the photo task, which reads NVS, has an internal stack", "WithCaps" not in photo and 'xTaskCreate(fetch_task' in photo)
ck("a temperature keeps its degree sign", "cp == 0xB0" in (M / "muse_text.c").read_text() and "°" in re.search(r'MARKS = "(.*)"', src).group(1))
print(f"fails={len(fails)}"); sys.exit(bool(fails))
