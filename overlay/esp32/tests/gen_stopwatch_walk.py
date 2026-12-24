#!/usr/bin/env python3
"""Writes stopwatch_walk.csv: an INVENTED walk, not a measurement.

Three stretches (beside the watch, 2 m away, another room) with round numbers
for the middle and the spread of the strength, from a fixed seed. It exercises
the rule's timing only: it says nothing about how well walk-away locking works
in a real home. Measure your own with tools/sw_rssi_measure.py."""
import pathlib, random

STRETCHES = (("near", 0, 40, -65, 5), ("2m", 40, 100, -67, 5), ("far", 100, 180, -80, 4))   # place, from s, to s, middle dBm, spread


def rows(seed=1):
    r, t = random.Random(seed), 0.0
    for place, start, end, mid, spread in STRETCHES:
        t = float(start)
        while (t := t + r.uniform(.2, .8)) < end:
            yield t, place, round(min(max(r.gauss(mid, spread), -94), -40))


if __name__ == "__main__":
    out = pathlib.Path(__file__).with_name("stopwatch_walk.csv")
    out.write_text("".join(f"{t:.2f},{p},{v}\n" for t, p, v in rows()))
    print(out.name, "written")
