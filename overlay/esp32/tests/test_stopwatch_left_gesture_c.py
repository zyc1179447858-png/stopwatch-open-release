#!/usr/bin/env python3
"""Round-1/2: the REAL src/stopwatch_keys.h (not the model), compiled with cc
(-Wall -Wextra -Werror, ASan+UBSan), on the same table as the model test:
tests/left_gesture_scenarios.json core[]. Needs a C compiler; without one
this prints SKIP and exits 2 (never a silent pass)."""
import json, os, pathlib, shutil, subprocess, sys, tempfile
ROOT = pathlib.Path(__file__).resolve().parents[1]
MUSE = ROOT / "components/muse" if (ROOT / "components/muse").is_dir() else ROOT / "src"
sys.path.insert(0, str(ROOT / "tools"))
import sw_left_gesture as L
cc = os.environ.get("CC") or shutil.which("cc") or shutil.which("gcc") or shutil.which("clang")
if not cc:
    print("SKIP no C compiler (set CC=...)"); sys.exit(2)
T = json.loads((ROOT / "tests/left_gesture_scenarios.json").read_text(encoding="utf-8"))
ACT = {"NONE": "SW_LEFT_NONE", "TAP": "SW_LEFT_TAP", "DOUBLE": "SW_LEFT_DOUBLE", "LONG": "SW_LEFT_LONG", "BUSY": "BUSY_MARK"}
OP = {"press": "'p'", "release": "'r'", "poll": "'o'", "cancel": "'c'", "edges": "'e'", "level": "'l'", "busy": "'b'"}
body = []
for i, s in enumerate(T["core"]):
    ev = L.expand(s["events"])
    rows = ",".join("{%s,%dLL,%d,%d}" % (OP[e[0]], int(round(e[1] * 1000)),
                                         int(e[2]) if len(e) > 2 else 0, int(e[3]) if len(e) > 3 else 0) for e in ev)
    exp = ",".join("{%s,%dLL}" % (ACT[a], int(round(t * 1000))) for a, t in s["expect"]) or "{SW_LEFT_NONE,-1LL}"
    body.append(f'static const ev_t ev{i}[] = {{{rows}}};\nstatic const out_t ex{i}[] = {{{exp}}};\n'
                f'#define N{i} {len(ev)}\n#define X{i} {len(s["expect"])}\n')
calls = "\n".join(f'    bad += run({json.dumps(s["name"])}, ev{i}, N{i}, ex{i}, X{i});' for i, s in enumerate(T["core"]))
C = r"""
#include <stdbool.h>
#include <stdint.h>
#include <stdio.h>
#include <string.h>
#include "stopwatch_keys.h"
typedef struct { char op; long long t; int a, b; } ev_t;
#define BUSY_MARK 99   /* (round-2) the 'busy' op's record, not an action */
typedef struct { int act; long long t; } out_t;
""" + "".join(body) + r"""
static int run(const char *name, const ev_t *ev, int n, const out_t *ex, int nx)
{
    sw_left_t g; sw_left_cancel(&g);
    out_t got[16]; int ng = 0;
    for (int i = 0; i < n; i++) {
        sw_left_act_t a[2] = { SW_LEFT_NONE, SW_LEFT_NONE }; int k = 0;
        switch (ev[i].op) {
        case 'p': a[0] = sw_left_press(&g, ev[i].t); k = 1; break;
        case 'r': a[0] = sw_left_release(&g, ev[i].t); k = 1; break;
        case 'o': a[0] = sw_left_poll(&g, ev[i].t); k = 1; break;
        case 'c': sw_left_cancel(&g); break;
        case 'e': k = sw_left_edges(&g, ev[i].t, ev[i].a, ev[i].b, a); break;
        case 'l': a[0] = sw_left_level(&g, ev[i].t, ev[i].a); k = 1; break;
        case 'b': if (sw_left_busy(&g) && ng < 16) { got[ng].act = BUSY_MARK; got[ng].t = ev[i].t; ng++; } break;
        }
        for (int j = 0; j < k; j++) if (a[j] != SW_LEFT_NONE && ng < 16) { got[ng].act = (int)a[j]; got[ng].t = ev[i].t; ng++; }
    }
    int ok = ng == nx;
    for (int i = 0; ok && i < ng; i++) ok = got[i].act == ex[i].act && got[i].t == ex[i].t;
    printf("%s core: %s\n", ok ? "PASS" : "FAIL", name);
    return !ok;
}
int main(void)
{
    int bad = 0;
""" + calls + r"""
    _Static_assert(STOPWATCH_LEFT_DEBOUNCE_MS < STOPWATCH_LEFT_DOUBLE_MS, "debounce inside the pair window");
    _Static_assert(STOPWATCH_LEFT_TAP_MS < STOPWATCH_LEFT_LONG_MS, "dead zone exists");
    _Static_assert(STOPWATCH_LEFT_LONG_MS < STOPWATCH_LEFT_STUCK_MS, "stuck after long");
    printf("RESULT %s (%d failed)\n", bad ? "FAIL" : "PASS", bad);
    return bad != 0;
}
"""
with tempfile.TemporaryDirectory() as d:
    src, exe = pathlib.Path(d, "t.c"), pathlib.Path(d, "t")
    src.write_text(C)
    b = subprocess.run([cc, "-std=gnu11", "-Wall", "-Wextra", "-Werror", "-fsanitize=address,undefined",
                        "-I", str(MUSE), str(src), "-o", str(exe)], capture_output=True, text=True)
    if b.returncode:
        print(b.stderr[:3000]); print("FAIL compiles"); sys.exit(1)
    r = subprocess.run([str(exe)], capture_output=True, text=True, timeout=60)
    print(r.stdout, r.stderr[:2000])
    sys.exit(r.returncode)
