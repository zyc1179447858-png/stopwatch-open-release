#!/usr/bin/env python3
"""Pack the characters the built-in 32 px font lacks, for the files partition.

  pack_font.py LXGWWenKai-Medium.ttf OUT.swgf
  pack_font.py --files IDLE.bani OUT.swgf FILES.bin     both, as flashed at 0xCE2000

Format: components/muse/stopwatch_swgf.h. Needs Pillow."""
import struct, sys
from PIL import Image, ImageDraw, ImageFont

PX, CAP, PART = 32, 0x140000 - 0x40000, 0x140000
MARKS = "°±·×÷–—‘’“”•…‰′″€℃№™←↑→↓√∞≈≠≤≥①②③④⑤⑥⑦⑧⑨⑩■□▲△●○★☆♥♪✓✔£¥"

def level2():
    out = []
    for hi in range(0xD8, 0xF8):
        for lo in range(0xA1, 0xFF):
            try: out.append(bytes((hi, lo)).decode("gb2312"))
            except UnicodeDecodeError: pass
    return out

def rle(px):
    o, i = [], 0
    while i < len(px):
        v = px[i]; o.append(v); i += 1
        if v in (0, 15):
            n = 0
            while i < len(px) and px[i] == v and n < 15: n += 1; i += 1
            o.append(n)
    if len(o) & 1: o.append(0)
    return bytes(o[k] << 4 | o[k + 1] for k in range(0, len(o), 2))

def glyph(font, c):
    x0, y0, x1, y1 = font.getbbox(c, anchor="ls")
    im = Image.new("L", (x1 - x0, y1 - y0)); ImageDraw.Draw(im).text((-x0, -y0), c, font=font, fill=255, anchor="ls")
    box = im.getbbox()
    if not box: return None
    im = im.crop(box); x0 += box[0]; y1 = y0 + box[3]
    return im.width, im.height, x0, -y1, round(font.getlength(c)), rle([min(15, (v * 15 + 127) // 255) for v in im.tobytes()])

def pack(ttf, out):
    font = ImageFont.truetype(ttf, PX, layout_engine=ImageFont.Layout.BASIC)
    missing = font.getmask("\U0010ffff").getbbox(), bytes(font.getmask("\U0010ffff"))
    chars = []
    for c in sorted(set(level2()) | set(MARKS)):
        m = font.getmask(c)
        if (m.getbbox(), bytes(m)) != missing: chars.append(c)
        else: print("font lacks", c)
    recs, data, base = b"", b"", 16 + 12 * len(chars)
    for c in chars:
        w, h, x, y, adv, bits = glyph(font, c)
        recs += struct.pack("<HBBbbBBI", ord(c), w, h, x, y, adv, 0, base + len(data)); data += bits
    size = base + len(data)
    if size > CAP: sys.exit(f"{size} bytes: over {CAP}")
    open(out, "wb").write(struct.pack("<4sHHHHI", b"SWGF", 1, len(chars), PX, 0, size) + recs + data)
    print(f"{len(chars)} glyphs, {size} bytes, {CAP - size} spare")

def files(idle, swgf, out):
    b, f = open(idle, "rb").read(), open(swgf, "rb").read()
    if len(b) > 0x40000: sys.exit(f"表情图打包后 {len(b):,} 字节，最多 {0x40000:,}。减细节、用纯色背景会小很多。")
    if b[:4] != b"BANI" or f[:4] != b"SWGF" or len(f) > CAP: sys.exit("packs do not fit")
    image = b.ljust(0x40000, b"\xff") + f
    open(out, "wb").write(image); print(f"files image {len(image)} bytes of {PART}")

if __name__ == "__main__":
    if len(sys.argv) == 5 and sys.argv[1] == "--files": files(*sys.argv[2:])
    elif len(sys.argv) == 3: pack(*sys.argv[1:])
    else: sys.exit(__doc__)
