#!/usr/bin/env python3
"""Pack the six-state idle face (idle-face-anim) for the files partition.

  pack_idle_face.py ANIM_DIR OUT.bani

ANIM_DIR holds inputs/<state>.png (frame 0) and frames/<state>-<n>.png; a
frame that isn't there is left out, and the state holds still for it.
Format and frame table: stopwatch_idle_core.h and ANIM_DIR/PLAN.md. Needs Pillow."""
import os, struct, sys, zlib
from PIL import Image

PX = 466
STATES = ("idle", "listening", "thinking", "error", "happy", "sleep")
FRAMES = {"idle": 3, "listening": 2, "thinking": 3, "error": 1, "happy": 2, "sleep": 1}

def rgb565(path):
    im = Image.open(path).convert("RGB")
    if im.size != (PX, PX): im = im.resize((PX, PX), Image.LANCZOS)
    b = bytearray()
    for p in im.getdata():
        r, g, bl = (0 if c <= 2 else c for c in p)
        b += struct.pack("<H", (r >> 3) << 11 | (g >> 2) << 5 | bl >> 3)
    return bytes(b)

def rect(buf, x, y, w, h):
    return b"".join(buf[((y + i) * PX + x) * 2:((y + i) * PX + x + w) * 2] for i in range(h))

def changed(a, b):
    px = [i for i in range(PX * PX) if a[2 * i:2 * i + 2] != b[2 * i:2 * i + 2]]
    xs, ys = [i % PX for i in px], [i // PX for i in px]
    return min(xs), min(ys), max(xs) - min(xs) + 1, max(ys) - min(ys) + 1

def main(src, out):
    recs = []
    for s, name in enumerate(STATES):
        base = rgb565(f"{src}/inputs/{name}.png")
        recs.append((s, 0, (0, 0, PX, PX), base))
        for f in range(1, FRAMES[name]):
            if not os.path.exists(f"{src}/frames/{name}-{f}.png"): continue
            img = rgb565(f"{src}/frames/{name}-{f}.png")
            box = changed(base, img)
            recs.append((s, f, box, rect(img, *box)))
    pos, index, body = 20 + 12 * len(recs), b"", b""
    for s, f, box, raw in recs:
        z = zlib.compress(raw, 9)
        rec = struct.pack("<4H2I", *box, len(raw), len(z)) + z
        index += struct.pack("<BBHII", s, int(f > 0), f, pos, len(rec))
        body += rec; pos += len(rec)
    head = struct.pack("<4s4H2I", b"BANI", 1, PX, PX, len(STATES), len(recs), 20)
    with open(out, "wb") as fh: fh.write(head + index + body)
    print(f"{out}: {len(recs)} records, {os.path.getsize(out)} B")

if __name__ == "__main__":
    if len(sys.argv) != 3: sys.exit(__doc__)
    main(*sys.argv[1:])
