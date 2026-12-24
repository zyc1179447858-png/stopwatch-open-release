#!/usr/bin/env python3
"""Which characters the StopWatch's fonts can draw (1.2.37). Reads the
lv_font_conv C files and says what of a text, of the watch's own Chinese
words (stopwatch_idle_core.c) or of every simplified character the
traditional->simplified table can make (stopwatch_t2s_table.h) is missing.
A missing one draws nothing on the watch (never a box); this is how to find
it before the wearer does, and the list to add to the font build.

    tools/sw_glyph_coverage.py fonts/stopwatch_font_cjk_32.c [more.c ...] --ui
    tools/sw_glyph_coverage.py fonts/*.c --t2s --emit missing.txt
    tools/sw_glyph_coverage.py fonts/*.c --text reply.txt
"""
import argparse, pathlib, re, sys

MUSE = pathlib.Path(__file__).resolve().parents[1] / "components/muse"


def font_codepoints(src):
    """The codepoints an lv_font_conv font maps (every cmap form it writes)."""
    lists = {}
    for m in re.finditer(r"static const uint16_t (unicode_list_\d+)\[\]\s*=\s*\{([^}]*)\}", src):
        lists[m.group(1)] = [int(x, 0) for x in re.findall(r"0x[0-9a-fA-F]+|\d+", m.group(2))]
    ofs = {}
    for m in re.finditer(r"static const uint\d+_t (glyph_id_ofs_list_\d+)\[\]\s*=\s*\{([^}]*)\}", src):
        ofs[m.group(1)] = [int(x, 0) for x in re.findall(r"0x[0-9a-fA-F]+|\d+", m.group(2))]
    got = set()
    for m in re.finditer(r"\{([^{}]*\.range_start[^{}]*)\}", src):
        body = m.group(1)
        f = lambda k: re.search(r"\.%s\s*=\s*([\w]+)" % k, body)
        start, length = int(f("range_start").group(1), 0), int(f("range_length").group(1), 0)
        ul, gl = (m2.group(1) if (m2 := f(k)) else "NULL" for k in ("unicode_list", "glyph_id_ofs_list"))
        kind = m2.group(1) if (m2 := f("type")) else ""
        if "SPARSE" in kind and ul in lists:
            got |= {start + d for d in lists[ul]}
        elif "FORMAT0_FULL" in kind and gl in ofs:
            got |= {start + i for i, g in enumerate(ofs[gl]) if g or i == 0}
        else:
            got |= set(range(start, start + length))
    return got


def ui_words(path=MUSE / "stopwatch_idle_core.c"):
    t = pathlib.Path(path).read_text(encoding="utf-8")
    return "".join(re.findall(r'"([^"]*[\u4e00-\u9fff][^"]*)"', t))


def t2s_targets(path=MUSE / "stopwatch_t2s_table.h"):
    t = pathlib.Path(path).read_text(encoding="utf-8")
    return "".join(chr(int(b, 16)) for _, b in re.findall(r"\{0x([0-9A-F]+),0x([0-9A-F]+)\}", t))


def missing(text, have):
    return sorted({c for c in text if ord(c) > 0x20 and ord(c) not in have})


if __name__ == "__main__":
    a = argparse.ArgumentParser()
    a.add_argument("fonts", nargs="+")
    a.add_argument("--ui", action="store_true", help="the watch's own Chinese words")
    a.add_argument("--t2s", action="store_true", help="every simplified character t2s can make")
    a.add_argument("--text", help="a file of text, e.g. replies")
    a.add_argument("--emit", help="write the missing characters here, for the font build")
    o = a.parse_args()
    have = set()
    for f in o.fonts:
        have |= font_codepoints(pathlib.Path(f).read_text(encoding="utf-8", errors="replace"))
    text = (ui_words() if o.ui else "") + (t2s_targets() if o.t2s else "")
    if o.text:
        text += pathlib.Path(o.text).read_text(encoding="utf-8")
    miss = missing(text, have)
    print(f"{len(have)} codepoints in the fonts; {len(set(text))} asked; {len(miss)} missing")
    if miss:
        print("".join(miss[:400]) + (" ..." if len(miss) > 400 else ""))
    if o.emit:
        pathlib.Path(o.emit).write_text("".join(miss), encoding="utf-8")
    sys.exit(1 if (o.ui and miss) else 0)   # the watch's own words must all draw
