#!/usr/bin/env python3
"""Pack a face that moves all the time for the "faces" partition.

  pack_reel.py REEL_DIR OUT.bani

REEL_DIR holds 000.png, 001.png ... (466x466, all "P" mode with the same colour
numbers) and colours.json: {"ms": {state: ms a frame}, "colours": {state: [[r,g,b] x up to 256]}}.
Every state shows the same loop in its own colours. A state can have a face of its
own laid over it: "faces": {state: {"colours": up to 255, "at": [[x, y] a frame]}} and
<state>-000.png ..., "P" mode, any size, number 255 see-through. Format: stopwatch_idle_core.h,
version 2. Needs Pillow."""
import json, pathlib, struct, sys, zlib
from PIL import Image

PX, STATES, MOST, ROOM = 466, ("idle", "listening", "thinking", "error", "happy", "sleep"), 96, 0x200000

def main(src, out):
    src = pathlib.Path(src); c = json.loads((src / "colours.json").read_text()); names = sorted(src.glob("[0-9]*.png"))
    if not names or len(names) > MOST: sys.exit(f"{len(names)} 张图；要 1 到 {MOST} 张")
    head = struct.pack("<6H", *(int(c["ms"][s]) for s in STATES))
    faces = c.get("faces", {})
    if set(faces) - set(STATES): sys.exit("faces 里有不认识的状态")
    for s, rows in [(s, c["colours"][s]) for s in STATES] + [(s, faces.get(s, {}).get("colours", [])) for s in STATES]:
        rows = [tuple(v) for v in rows]
        if len(rows) > 256: sys.exit(f"{s}：颜色最多 256 种")
        head += b"".join(struct.pack("<H", (r >> 3) << 11 | (g >> 2) << 5 | b >> 3) for r, g, b in rows + [(0, 0, 0)] * (256 - len(rows)))
    at = 20 + len(head); pos, index, body = at + (8 + 16 * len(STATES)) * len(names), b"", b""
    for n in names:
        im = Image.open(n)
        if im.mode != "P" or im.size != (PX, PX): sys.exit(f"{n.name}：要 {PX}×{PX} 的索引色 PNG")
        z = zlib.compress(im.tobytes(), 9); index += struct.pack("<2I", pos, len(z)); body += z; pos += len(z)
    for s in STATES:
        for k, n in enumerate(names):
            if s not in faces: index += bytes(16); continue
            im = Image.open(src / f"{s}-{n.name}"); x, y = faces[s]["at"][k]
            if im.mode != "P" or x < 0 or y < 0 or x + im.width > PX or y + im.height > PX: sys.exit(f"{s}-{n.name}：要索引色 PNG，而且不能伸出画面")
            z = zlib.compress(im.tobytes(), 9); index += struct.pack("<2I4H", pos, len(z), x, y, *im.size); body += z; pos += len(z)
    if pos > ROOM: sys.exit(f"打包后 {pos:,} 字节，最多 {ROOM:,}。少几张，或者减颜色。")
    pathlib.Path(out).write_bytes(struct.pack("<4s4H2I", b"BANI", 2, PX, PX, len(STATES), len(names), at) + head + index + body)
    print(f"{out}: {len(names)} frames, {pos} B")

if __name__ == "__main__":
    if len(sys.argv) != 3: sys.exit(__doc__)
    main(*sys.argv[1:])
