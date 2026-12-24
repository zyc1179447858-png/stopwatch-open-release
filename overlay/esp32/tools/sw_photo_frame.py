#!/usr/bin/env python3
"""Makes a picture into what the StopWatch draws (1.2.37, stopwatch_photo.h):
466 x 466, cropped to fill, black outside the round screen, RGB565
big-endian, 434,312 bytes, no header.

    tools/sw_photo_frame.py photo.jpg out.rgb565 [--preview out.png]
"""
import sys
from PIL import Image, ImageDraw, ImageOps

PX = 466
BYTES = PX * PX * 2


def frame(img):
    img = ImageOps.exif_transpose(img).convert("RGB")
    img = ImageOps.fit(img, (PX, PX), Image.LANCZOS, centering=(0.5, 0.5))
    mask = Image.new("L", (PX, PX), 0)
    ImageDraw.Draw(mask).ellipse((0, 0, PX - 1, PX - 1), fill=255)
    out = Image.new("RGB", (PX, PX), (0, 0, 0))
    out.paste(img, (0, 0), mask)
    return out


def rgb565_be(img):
    raw = bytearray(BYTES)
    i = 0
    for r, g, b in img.getdata():
        v = (r >> 3) << 11 | (g >> 2) << 5 | b >> 3
        raw[i] = v >> 8
        raw[i + 1] = v & 0xFF
        i += 2
    return bytes(raw)


def main(argv):
    if len(argv) < 3:
        sys.exit(__doc__)
    img = frame(Image.open(argv[1]))
    data = rgb565_be(img)
    assert len(data) == BYTES
    with open(argv[2], "wb") as f:
        f.write(data)
    if "--preview" in argv:
        img.save(argv[argv.index("--preview") + 1])
    print(f"wrote {argv[2]} ({len(data)} bytes)")


if __name__ == "__main__":
    main(sys.argv)
