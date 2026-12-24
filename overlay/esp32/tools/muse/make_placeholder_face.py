#!/usr/bin/env python3
"""Draws the placeholder idle face: twelve plain pictures, nobody's artwork.

  python3 tools/muse/make_placeholder_face.py OUT_DIR

OUT_DIR gets inputs/<state>.png and frames/<state>-<n>.png, what
pack_idle_face.py packs. Replace any of them with your own 466x466 PNG on
black: only pictures you have the right to use. Needs Pillow."""
import pathlib, sys
from PIL import Image, ImageDraw

PX, K = 466, 3   # drawn three times as large, then shrunk: smooth edges
FACE, INK, PINK = (92, 138, 168), (16, 22, 28), (214, 132, 128)
FRAMES = {"idle": 3, "listening": 2, "thinking": 3, "error": 1, "happy": 2, "sleep": 1}


def draw(state, n):
    im = Image.new("RGB", (PX * K, PX * K)); d = ImageDraw.Draw(im)
    def oval(x, y, rx, ry, c): d.ellipse([(x - rx) * K, (y - ry) * K, (x + rx) * K, (y + ry) * K], fill=c)
    def arc(x, y, rx, ry, a, b, w=7): d.arc([(x - rx) * K, (y - ry) * K, (x + rx) * K, (y + ry) * K], a, b, fill=INK, width=w * K)
    def line(*p, w=7): d.line([v * K for v in p], fill=INK, width=w * K)
    cx, cy = 233, 272
    oval(cx, cy, 104, 96, FACE)
    for s in (-1, 1):
        x = cx + s * 40
        if state == "sleep" or (state == "idle" and n == 1): arc(x, cy - 16, 13, 9, 20, 160)
        elif state == "happy": arc(x, cy - 8, 14, 14, 200, 340)
        elif state == "error": line(x - 10, cy - 26, x + 10, cy - 6); line(x - 10, cy - 6, x + 10, cy - 26)
        else:
            look = {("idle", 2): (5, 0), ("thinking", 0): (6, -7), ("thinking", 1): (0, -9), ("thinking", 2): (-6, -7)}.get((state, n), (0, 0))
            r = 14 if state == "listening" else 11
            oval(x + look[0], cy - 16 + look[1], r, r, INK)
        oval(cx + s * 70, cy + 18, 13, 8, PINK)
    if state == "happy": arc(cx, cy + 14, 26 + 4 * n, 20 + 4 * n, 15, 165)
    elif state == "error": arc(cx, cy + 46, 22, 15, 205, 335)
    elif state == "listening": oval(cx, cy + 30, 8 + 4 * n, 8 + 5 * n, INK)
    elif state == "thinking": line(cx - 12, cy + 30, cx + 12, cy + 30)
    else: arc(cx, cy + 16, 18, 13, 20, 160)
    return im.resize((PX, PX), Image.LANCZOS)


def main(out):
    out = pathlib.Path(out); (out / "inputs").mkdir(parents=True, exist_ok=True); (out / "frames").mkdir(exist_ok=True)
    for state, count in FRAMES.items():
        for n in range(count):
            p = out / (f"inputs/{state}.png" if not n else f"frames/{state}-{n}.png")
            if p.exists(): print("kept", p); continue
            draw(state, n).save(p)
    print("pictures in", out)


if __name__ == "__main__":
    if len(sys.argv) != 2: sys.exit(__doc__)
    main(sys.argv[1])
