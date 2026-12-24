#!/usr/bin/env python3
"""Round-2: the REAL text of src/stopwatch_keys.h -- not the Python model --
run on tests/left_gesture_scenarios.json, without a C compiler.

tools/c_subset_py.py translates every `static inline sw_left_*()` from the
header (strict subset; anything else raises). This closes round-1's gap:
there, without cc, only the hand-written model was ever executed, so a logic
bug in the header itself could not be seen (round-2 mutation runs K1-K10).
It also translates the PRISTINE 1.2.37 header when SW_BASELINE_KEYS points
at one (or a stopwatch_keys.h.1237 beside the header) and checks the table's
expect_1237 column against the real baseline, not a model of it.

Still not a compile: types, includes, widths and UB are only checked by
tests/test_stopwatch_left_gesture_c.py (cc). Exit 0 PASS, 1 FAIL."""
import json, os, pathlib, sys
ROOT = pathlib.Path(__file__).resolve().parents[1]
MUSE = ROOT / "components/muse" if (ROOT / "components/muse").is_dir() else ROOT / "src"
sys.path.insert(0, str(ROOT / "tools"))
import sw_left_gesture as L
import c_subset_py as CS
fails = []
def ck(name, ok, detail=""):
    print(("PASS " if ok else "FAIL ") + name + (f"  {detail}" if detail and not ok else ""))
    if not ok: fails.append(name)

def run(core, events):
    g, out = core["new_state"](), []
    for e in L.expand(events):
        op, t = e[0], e[1]
        now = int(round(t * 1000))
        acts = []
        if op == "press":
            acts = [core["sw_left_press"](g, now)]
        elif op == "release":
            acts = [core["sw_left_release"](g, now)]
        elif op == "poll":
            acts = [core["sw_left_poll"](g, now)]
        elif op == "cancel":
            core["sw_left_cancel"](g)
        elif op == "edges":
            if "sw_left_edges" not in core: return "n/a"
            o = [None, None]; n = core["sw_left_edges"](g, now, bool(e[2]), bool(e[3]), o); acts = o[:n]
        elif op == "level":
            if "sw_left_level" not in core: return "n/a"
            acts = [core["sw_left_level"](g, now, bool(e[2]))]
        elif op == "busy":
            acts = ["BUSY"] if core["sw_left_busy"](g) else []
        out += [[a, t] for a in acts if a and a != "NONE"]
    return out

T = json.loads((ROOT / "tests/left_gesture_scenarios.json").read_text(encoding="utf-8"))
hdr = (MUSE / "stopwatch_keys.h").read_text(encoding="utf-8")
core = CS.load_left_core(hdr)
want = {"sw_left_cancel", "sw_left_finish", "sw_left_press", "sw_left_release", "sw_left_poll",
        "sw_left_busy", "sw_left_edges", "sw_left_level"}
ck("every gesture function of the header was translated", want <= set(core["_functions"]), str(core["_functions"]))
d = core["_defines"]
ck("header constants are the model's", (int(d["STOPWATCH_LEFT_TAP_MS"]), int(d["STOPWATCH_LEFT_DOUBLE_MS"]), int(d["STOPWATCH_LEFT_LONG_MS"]),
                                        int(d["STOPWATCH_LEFT_DEBOUNCE_MS"]), int(d["STOPWATCH_LEFT_STUCK_MS"])) ==
   (L.TAP_MS, L.DOUBLE_MS, L.LONG_MS, L.DEBOUNCE_MS, L.STUCK_MS))
for s in T["core"]:
    got = run(core, s["events"])
    ck("header text: " + s["name"], got == s["expect"], f"got {got} want {s['expect']}")
base = os.environ.get("SW_BASELINE_KEYS") or str(MUSE / "stopwatch_keys.h.1237")
if pathlib.Path(base).is_file():
    b = CS.load_left_core(pathlib.Path(base).read_text(encoding="utf-8"))
    for s in T["core"]:
        if str(s["expect_1237"]).startswith("n/a"):
            continue
        got = run(b, s["events"])
        ck("1.2.37 header text: " + s["name"], got == s["expect_1237"], f"got {got} want {s['expect_1237']}")
else:
    print("SKIP 1.2.37 baseline column (set SW_BASELINE_KEYS=path/to/the 1.2.37 stopwatch_keys.h)")
print(f"fails={len(fails)}"); sys.exit(bool(fails))
