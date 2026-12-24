#!/usr/bin/env python3
"""StopWatch: the five text fonts, made on your own computer from one font file.

  python3 tools/muse/gen_stopwatch_cjk_fonts.py LXGWWenKai-Medium.ttf

Writes components/muse/fonts/stopwatch_font_{cjk_32,cjk_40,a_20,a_48,a_96}.c in
LVGL's compressed format (lv_font_fmt_txt.c, bitmap_format 1). Only Pillow is
needed. The files are build products: they stay out of git, and whoever passes
them on takes on the font's licence (LXGW WenKai: SIL OFL 1.1, reserved names).

Any font with Chinese in it works; a character it lacks is left out and listed."""
import pathlib, sys
from PIL import Image, ImageDraw, ImageFont

OUT = pathlib.Path(__file__).resolve().parents[2] / "components/muse/fonts"
ASCII = range(0x20, 0x7F)


def level1():
    return [ord(bytes((hi, lo)).decode("gb2312")) for hi in range(0xB0, 0xD8) for lo in range(0xA1, 0xFF)
            if not (hi == 0xD7 and lo > 0xF9)]


WIDE = [*range(0x3000, 0x3100), *range(0xFF00, 0xFFF0)]
MARKS_20 = "，。！？；：、（）《》〈〉「」『』【】“”‘’—…·％℃°＋－／＝～\u3000"
MARKS_48 = "分钟小时公里公斤毫克厘米毫米轮次个天秒度步颗片只张件台本元块盏层人年刀％℃°·"
# name: px, bits, line height, baseline from the bottom, underline (position, thickness), characters, fallback
FONTS = {
    "cjk_32": (32, 4, 45, 10, (-6, 2), [*ASCII, *WIDE, *level1()], "stopwatch_font_rare"),
    "cjk_40": (40, 2, 56, 13, (-7, 2), [*ASCII, *WIDE, *level1()], None),
    "a_20": (20, 4, 22, 4, (-3, 1), [*ASCII, *map(ord, MARKS_20), *level1()], "stopwatch_font_cjk_32"),
    "a_48": (48, 4, 50, 9, (-8, 2), [*ASCII, *map(ord, MARKS_48)], None),
    "a_96": (96, 4, 93, 17, (-17, 5), [*ASCII, *map(ord, "℃°％·—")], None),
}


def encode(px, w, bpp):
    """Pixels (0..2^bpp-1) as LVGL reads them back: each row XORed with the one
    above, then runs. A value twice starts a run; each further one is a 1 bit, a 0
    ends it; after eleven 1s come six bits with how many more."""
    px = [v ^ (px[i - w] if i >= w else 0) for i, v in enumerate(px)]
    bits, n, i, total = 0, 0, 0, len(px)

    def put(v, k):
        nonlocal bits, n
        bits, n = bits << k | v, n + k
    while i < total:
        v, run = px[i], 1
        while i + run < total and run < 75 and px[i + run] == v: run += 1
        i += run
        put(v, bpp)
        if run == 1: continue
        put(v, bpp)
        more = run - 2
        if more <= 10:
            put((1 << more) - 1, more)
            if i < total: put(0, 1)
        else:
            put((1 << 11) - 1, 11); put(more - 10, 6)
    pad = -n % 8
    return (bits << pad).to_bytes((n + pad) // 8, "big")


def decode(data, w, h, bpp):
    """The other way, as lv_font_fmt_txt.c does it; for the tests."""
    at, prev, state, count, out = 0, 0, 0, 0, []
    big, size = int.from_bytes(data + b"\0\0", "big"), 8 * len(data) + 16

    def get(k):
        nonlocal at
        at += k
        return big >> (size - at) & ((1 << k) - 1)
    for _ in range(w * h):
        if state == 0:
            first = at == 0
            v = get(bpp)
            if not first and v == prev: state, count = 1, 0
        elif state == 1:
            v, one = prev, get(1)
            count += 1
            if not one: v, state = get(bpp), 0
            elif count == 11:
                count = get(6)
                if count: state = 2
                else: v, state = get(bpp), 0
        else:
            v, count = prev, count - 1
            if not count: v, state = get(bpp), 0
        prev = v
        out.append(v)
    for i in range(w, w * h): out[i] ^= out[i - w]
    return out


def glyph(font, ch, bpp):
    x0, top, x1, bottom = font.getbbox(ch, anchor="ls")
    adv, full = round(font.getlength(ch) * 16), (1 << bpp) - 1
    im = Image.new("L", (int(x1 - x0) + 4, int(bottom - top) + 4))
    ImageDraw.Draw(im).text((2 - x0, 2 - top), ch, font=font, fill=255, anchor="ls")
    im = im.point(lambda v: (v * full + 127) // 255)
    box = im.getbbox()
    if not box: return adv, 0, 0, 0, 0, b""
    w, h = box[2] - box[0], box[3] - box[1]
    return adv, w, h, box[0] - 2 + x0, -(box[3] - 2 + top), encode(list(im.crop(box).tobytes()), w, bpp)


def tables(codes):
    """LVGL's character maps: straight runs of 8 and more, the rest as sorted lists
    (a list reaches 65535 past its start)."""
    runs = []
    for c in codes:
        if runs and c == runs[-1][-1] + 1: runs[-1].append(c)
        else: runs.append([c])
    out, loose = [], []
    for r in runs:
        if len(r) >= 8:
            if loose: out.append((False, loose)); loose = []
            out.append((True, r))
        else: loose = loose + r
    if loose: out.append((False, loose))
    return out


def write(name, ttf, spec):
    px, bpp, line, base, under, codes, fallback = spec
    try: font = ImageFont.truetype(ttf, px, layout_engine=ImageFont.Layout.BASIC)
    except OSError: sys.exit(f"not a font this can read: {ttf}")
    none = font.getmask("\U0010FFFF")
    none = none.getbbox(), bytes(none)
    have, lacks = [], []
    for c in sorted(set(codes)):
        m = font.getmask(chr(c))
        (lacks if c > 0x7E and (m.getbbox(), bytes(m)) == none else have).append(c)
    if len(have) < len(set(codes)) * .9: sys.exit(f"{ttf} lacks {len(lacks)} of the {len(set(codes))} characters: use one with Chinese in it")
    bits, dsc = bytearray(), []
    for c in have:
        adv, w, h, x, y, data = glyph(font, chr(c), bpp)
        dsc.append("{%d, %d, %d, %d, %d, %d},   /* U+%04X */" % (len(bits), adv, w, h, x, y, c)); bits += data
    o = [f"/* Generated by tools/muse/gen_stopwatch_cjk_fonts.py: {px} px, {bpp} bpp, compressed. Not for git. */",
         '#include "lvgl.h"', ""]
    if fallback: o += [f"extern const lv_font_t {fallback};", ""]
    o += ["static LV_ATTRIBUTE_LARGE_CONST const uint8_t bits[] = {"]
    o += ["    " + ",".join(map(str, bits[i:i + 32])) + "," for i in range(0, len(bits), 32)]
    o += ["    0, 0   /* the reader looks one byte ahead */", "};", "", "/* bitmap, advance (1/16 px), w, h, x, y */",
          "static const lv_font_fmt_txt_glyph_dsc_t dsc[] = {", "    {0, 0, 0, 0, 0, 0},"] + ["    " + d for d in dsc] + ["};", ""]
    maps, at = [], 1
    for i, (straight, r) in enumerate(tables(have)):
        if straight:
            maps.append("    { .range_start = %d, .range_length = %d, .glyph_id_start = %d, .type = LV_FONT_FMT_TXT_CMAP_FORMAT0_TINY }," % (r[0], len(r), at))
        else:
            o.append("static const uint16_t list%d[] = { %s };" % (i, ", ".join(str(c - r[0]) for c in r)))
            maps.append("    { .range_start = %d, .range_length = %d, .glyph_id_start = %d, .unicode_list = list%d, .list_length = %d, .type = LV_FONT_FMT_TXT_CMAP_SPARSE_TINY }," % (r[0], r[-1] - r[0] + 1, at, i, len(r)))
        at += len(r)
    full = f"stopwatch_font_{name}"
    o += ["static const lv_font_fmt_txt_cmap_t cmaps[] = {"] + maps + ["};", "",
          "static const lv_font_fmt_txt_dsc_t font_dsc = {",
          f"    .glyph_bitmap = bits, .glyph_dsc = dsc, .cmaps = cmaps, .cmap_num = {len(maps)}, .bpp = {bpp}, .bitmap_format = 1,", "};", "",
          f"const lv_font_t {full} = {{",
          "    .get_glyph_dsc = lv_font_get_glyph_dsc_fmt_txt,", "    .get_glyph_bitmap = lv_font_get_bitmap_fmt_txt,",
          f"    .line_height = {line},", f"    .base_line = {base},",
          f"    .underline_position = {under[0]},", f"    .underline_thickness = {under[1]},", "    .dsc = &font_dsc,",
          f"    .fallback = {'&' + fallback if fallback else 'NULL'},", "};", ""]
    (OUT / (full + ".c")).write_text("\n".join(o))
    print(f"{full:24} {len(have):5} characters {len(bits) + 8 * len(dsc):8} bytes" + (f"; the font lacks {len(lacks)}" if lacks else ""), flush=True)


if __name__ == "__main__":
    if len(sys.argv) != 2: sys.exit(__doc__)
    for n, s in FONTS.items(): write(n, sys.argv[1], s)
