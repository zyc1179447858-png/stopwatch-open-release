#!/usr/bin/env python3
"""StopWatch: no page falls back to the stock type, and WenKai keeps its metrics."""
import pathlib, re, sys
E = pathlib.Path(__file__).resolve().parents[1]; M = E / "components/muse"
fails = []
def ck(name, ok):
    print(("PASS " if ok else "FAIL ") + name)
    if not ok: fails.append(name)
def metric(p): t = p.read_text(); return [re.search(r"\.%s = (-?\d+)" % k, t)[1] for k in ("line_height", "base_line")]
def glyphs(p):
    t, out = p.read_text(), set()
    for s, n, l in re.findall(r"range_start = (\d+), \.range_length = (\d+),[^}]*?(unicode_list = list\d+|TINY)", t):
        s = int(s)
        if l == "TINY": out |= set(range(s, s + int(n)))
        else: out |= {s + int(x, 16) for x in re.search(r"%s\[\] = \{(.*?)\}" % l.split("= ")[1], t)[1].split(",")}
    return out
lv, names = E / "managed_components/lvgl__lvgl/src/font", (E / "cmake/stopwatch_fonts.cmake").read_text()
cm = (M / "CMakeLists.txt").read_text()
for px in (14, 16, 20, 28):
    new = M / f"fonts/stopwatch_ui_{px}.c"
    ck(f"{px}: same line height and baseline", metric(new) == metric(lv / f"lv_font_montserrat_{px}.c"))
    g = glyphs(new); ck(f"{px}: ASCII, bullet, ellipsis, Wi-Fi", set(range(0x20, 0x7F)) | {0x2022, 0x2026, 0xF1EB} <= g)
    ck(f"{px}: named in for Montserrat", f"lv_font_montserrat_{px}=stopwatch_ui_{px}" in names)
for old in (M / "fonts/type").glob("muse_font_*_466.c"):
    ck(old.stem + ": same metrics", metric(old) == metric(M / "fonts/type/stopwatch" / old.name))
ck("time has its digits", set(range(0x30, 0x3B)) <= glyphs(M / "fonts/type/stopwatch/muse_font_time_466.c"))
used = {m for p in list(M.glob("*.c")) + list((E / "components/muse_apps").glob("*.c")) for m in re.findall(r"lv_font_montserrat_(\d+)", p.read_text(errors="replace"))}
cfg = {m for m in re.findall(r"CONFIG_LV_FONT_MONTSERRAT_(\d+)=y", (E / "build-deploy/sdkconfig").read_text())} if (E / "build-deploy/sdkconfig").exists() else {"14", "16", "20", "28"}
ck("every Montserrat this board builds is named", used & cfg <= {"14", "16", "20", "28"})
ck("Noto, Unifont and unscii 16 too", all(n in names for n in ("muse_font_cjk_noto_16=", "muse_font_latin_16=", "lv_font_unscii_16=")))
ck("both components take the names", all("stopwatch_fonts.cmake" in (E / f"components/{c}/CMakeLists.txt").read_text() for c in ("muse", "muse_apps")))
ck("rare characters reach the pack", ".fallback = &stopwatch_font_cjk_32" in (M / "fonts/stopwatch_font_a_20.c").read_text() and ".fallback = &stopwatch_font_rare" in (M / "fonts/stopwatch_font_cjk_32.c").read_text())
th = (M / "muse_theme_lvgl.c").read_text(); ck("unstyled labels too", "LV_FONT_DEFAULT);" in th)
print(f"fails={len(fails)}"); sys.exit(bool(fails))
