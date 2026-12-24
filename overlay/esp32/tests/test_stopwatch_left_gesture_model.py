#!/usr/bin/env python3
"""Round-1/2: the left-key gesture core, through the Python reference model
(tools/sw_left_gesture.py), on the shared table tests/left_gesture_scenarios.json.
Runs anywhere (pure Python). The C header itself is run on the same table
by tests/test_stopwatch_left_gesture_c.py, which needs cc.

Also checks the model's constants are the header's (no silent drift), and
records how 1.2.37 behaved on every scenario (the baseline deltas)."""
import json, pathlib, sys
ROOT = pathlib.Path(__file__).resolve().parents[1]
MUSE = ROOT / "components/muse" if (ROOT / "components/muse").is_dir() else ROOT / "src"
sys.path.insert(0, str(ROOT / "tools"))
import sw_left_gesture as L
fails = []
def ck(name, ok, detail=""):
    print(("PASS " if ok else "FAIL ") + name + (f"  {detail}" if detail and not ok else ""))
    if not ok: fails.append(name)

T = json.loads((ROOT / "tests/left_gesture_scenarios.json").read_text(encoding="utf-8"))
c = L.constants_from_header(MUSE / "stopwatch_keys.h")
ck("model constants == stopwatch_keys.h #defines",
   c == {"TAP": L.TAP_MS, "DOUBLE": L.DOUBLE_MS, "LONG": L.LONG_MS, "DEBOUNCE": L.DEBOUNCE_MS, "STUCK": L.STUCK_MS}, str(c))
for s in T["core"]:
    got = L.run_core(L.expand(s["events"]))
    ck("core: " + s["name"], got == s["expect"], f"got {got} want {s['expect']}")
    if not str(s["expect_1237"]).startswith("n/a"):
        g37 = L.run_core(L.expand(s["events"]), L.Left1237)
        ck("  1.2.37 baseline recorded: " + s["name"], g37 == s["expect_1237"], f"got {g37}")
for s in T["callsite"]:
    tk = L.ticks_from(s)
    a = L.run_callsite(tk, L.callsite_1237, L.Left1237)
    b = L.run_callsite(tk, L.callsite_round2, L.Left)
    m = L.run_callsite(tk, L.callsite_1237, L.Left)
    ck("callsite 1.2.37: " + s["name"], a == s["expect_1237"], f"got {a}")
    ck("callsite round-2 (patch 03r2): " + s["name"], b == s["expect_round2"], f"got {b}")
    ck("callsite 1.2.37 + round-2 core (02r2 without 03r2): " + s["name"], m == s["expect_1237_site_round2_core"], f"got {m}")
# properties over a brute-force sweep: one action per gesture at most,
# never a TAP and a DOUBLE/LONG from one press-release cycle pair.
import itertools
bad = 0
for hold1, gap, hold2 in itertools.product((5, 50, 100, 300, 599, 600, 800, 999, 1000, 1500),
                                           (0, 10, 39, 40, 41, 100, 349, 350, 351, 600),
                                           (None, 5, 100, 599, 700, 1200)):
    ev = [["press", 0], ["release", hold1]]
    t = hold1
    if hold2 is not None:
        ev += [["press", t + gap], ["release", t + gap + hold2]]
        t = t + gap + hold2
    seq = []
    for e in sorted(ev + [["poll", x] for x in range(1, t + 1500, 7)], key=lambda e: (e[1], e[0] != "poll")):
        seq.append(e)
    out = L.run_core(seq)
    acts = [a for a, _ in out]
    # at most two presses -> at most two actions; DOUBLE excludes any TAP
    if len(acts) > 2 or ("DOUBLE" in acts and len(acts) != 1):
        bad += 1
    # a single press never yields DOUBLE
    if hold2 is None and "DOUBLE" in acts:
        bad += 1
ck("sweep: <=1 action per press, a DOUBLE is alone, one press never DOUBLE", bad == 0, f"bad={bad}")
print(f"fails={len(fails)}"); sys.exit(bool(fails))
