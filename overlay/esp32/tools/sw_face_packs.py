#!/usr/bin/env python3
"""Lays several idle-face packs ("BANI", stopwatch_idle_core.h) into one
image for the files partition, the way the watch looks for them
(stopwatch_face_patterns.h, 1.2.37): the first at 0, each next at the first
4 KB boundary after the end of what the one before names.

    tools/sw_face_packs.py idle_face.bin face2.bin face3.bin -o files.bin --limit 0x...

--limit is REQUIRED: the bytes free from the partition's start, i.e. its size,
or where anything else in it begins (check the partition table and whether
the font pack lives in "files" too). The image is refused if it would pass
it. This only makes a file: writing it to the watch is a flash, the wearer's call.
"""
import argparse, pathlib, re, struct, sys

ALIGN = 4096
HERE = pathlib.Path(__file__).resolve().parents[1] / "components/muse/stopwatch_idle_core.h"


def consts(path=HERE):
    t = pathlib.Path(path).read_text(encoding="utf-8")
    got = {}
    for name in ("SW_FACEPACK_HDR", "SW_FACEPACK_IDX", "SW_FACEPACK_PX", "SW_FACEPACK_STATES", "SW_FACEPACK_FRAMES"):
        m = re.search(r"#define\s+%s\s+\(?(\d+)" % name, t)
        if not m and name == "SW_FACEPACK_STATES":   # an enum's last name there: its value is how many come before
            e = re.search(r"enum\s*\{([^}]*)\bSW_FACEPACK_STATES\b", t)
            if e:
                got[name] = len(re.findall(r"\bSW_FACEPACK_\w+", e.group(1)))
                continue
        if not m:
            raise SystemExit(f"{name} not found in {path}")
        got[name] = int(m.group(1))
    return got


def named_end(blob, c):
    if len(blob) < c["SW_FACEPACK_HDR"] or blob[:4] != b"BANI":
        raise ValueError("not a BANI pack")
    ver, w, h, states, count, index = struct.unpack_from("<HHHHII", blob, 4)
    if ver == 2 and w == h == c["SW_FACEPACK_PX"] and 0 < count <= 96 and index + (8 + 16 * states) * count <= len(blob):   # a reel (tools/muse/pack_reel.py)
        end = max(off + size for off, size in [*struct.iter_unpack("<II", blob[index:index + 8 * count]),
                                               *(e[:2] for e in struct.iter_unpack("<II4H", blob[index + 8 * count:index + (8 + 16 * states) * count]))])
        if end <= len(blob): return end
        raise ValueError("a frame out of the file")
    if ver != 1 or w != c["SW_FACEPACK_PX"] or h != c["SW_FACEPACK_PX"] or states != c["SW_FACEPACK_STATES"]:
        raise ValueError(f"version {ver}, {w}x{h}, {states} states: not this watch's")
    if not count or count > states * c["SW_FACEPACK_FRAMES"] or index < c["SW_FACEPACK_HDR"] or index + count * c["SW_FACEPACK_IDX"] > len(blob):
        raise ValueError("index out of the file")
    end = index + count * c["SW_FACEPACK_IDX"]
    for i in range(count):
        off, size = struct.unpack_from("<II", blob, index + i * c["SW_FACEPACK_IDX"] + 4)
        if off + size > len(blob):
            raise ValueError(f"record {i} out of the file")
        end = max(end, off + size)
    return end


def layout(blobs, c, limit):
    out, bases = bytearray(), []
    for n, b in enumerate(blobs):
        base = (len(out) + ALIGN - 1) // ALIGN * ALIGN
        end = named_end(b, c)
        out += b"\xff" * (base - len(out))   # erased flash between packs
        out += b[:end]
        bases.append(base)
    if len(out) > limit:
        raise ValueError(f"{len(out)} bytes: past --limit {limit}")
    return bytes(out), bases


if __name__ == "__main__":
    a = argparse.ArgumentParser()
    a.add_argument("packs", nargs="+")
    a.add_argument("-o", "--out", required=True)
    a.add_argument("--limit", required=True, type=lambda s: int(s, 0))
    o = a.parse_args()
    if len(o.packs) > 12:
        sys.exit("the watch looks for 12 patterns at most (SW_FACE_MAX)")
    c = consts()
    img, bases = layout([pathlib.Path(p).read_bytes() for p in o.packs], c, o.limit)
    pathlib.Path(o.out).write_bytes(img)
    for p, base in zip(o.packs, bases):
        print(f"{base:#010x}  {p}")
    print(f"wrote {o.out}: {len(img)} bytes of {o.limit}")
