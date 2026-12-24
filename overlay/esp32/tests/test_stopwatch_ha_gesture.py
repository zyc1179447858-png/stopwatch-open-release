#!/usr/bin/env python3
"""Round-1/2: the watch side of the double tap / long press (stopwatch_ha.c).
Part 1 (pure Python, runs anywhere): the wiring, read from the production
source. Part 1b (round-2, runs anywhere): the PRODUCTION gesture_hint()/
toggle_hint()/gesture_name() text translated by tools/c_subset_py.py, on the
reply table below. Part 2 (needs cc): the same functions plus the real
json_field_is(), extracted verbatim and compiled with ASan/UBSan, on the
same table. Exit: 0 all ran and passed, 1 a failure, 2 part 2 SKIPPED
(no cc) with parts 1/1b passing -- never 0 without the compile."""
import os, pathlib, re, shutil, subprocess, sys, tempfile
ROOT = pathlib.Path(__file__).resolve().parents[1]
MUSE = ROOT / "components/muse" if (ROOT / "components/muse").is_dir() else ROOT / "src"
sys.path.insert(0, str(ROOT / "tools"))
import c_subset_py as CS
fails = []
def ck(name, ok, detail=""):
    print(("PASS " if ok else "FAIL ") + name + (f"  {detail}" if detail and not ok else ""))
    if not ok: fails.append(name)

def function(source, name):
    m = re.search(r"static (?:const char \*|bool )" + name + r"\([^)]*\)\n\{", source)
    if not m:
        raise AssertionError(f"production function {name}() not found; refusing to test less")
    brace = source.index("{", m.start()); depth, end = 1, brace + 1
    while depth:
        depth += (source[end] == "{") - (source[end] == "}"); end += 1
    return source[m.start():end]

src = (MUSE / "stopwatch_ha.c").read_text(encoding="utf-8")
keys = (MUSE / "stopwatch_keys.h").read_text(encoding="utf-8")
idle = (MUSE / "stopwatch_idle_core.c").read_text(encoding="utf-8")
# --- part 1: wiring -----------------------------------------------------------
m = re.search(r"\nbool stopwatch_ha_lights_intent\(sw_left_act_t act\)\n\{", src)
ck("strong stopwatch_ha_lights_intent() defined in stopwatch_ha.c (not weak)", bool(m) and "weak" not in src[max(0, m.start() - 80):m.start()])
ck("declared once in stopwatch_keys.h with the same signature", "bool stopwatch_ha_lights_intent(sw_left_act_t act);" in keys)
intent = src[m.start():] if m else ""
ck("intent: one in flight at most, shared with the tap", src.count("atomic_compare_exchange_strong(&s_in_flight, &was, true)") == 2)
ck("intent: busy is said, never queued", 'muse_state_set_hint("Lights busy")' in intent)
ck("intent: only DOUBLE/LONG go (gesture_name gate)", "if (!gesture_name(act)) return false;" in intent)
task = src[src.index("static void lights_task(void *arg)"):src.index("bool stopwatch_ha_lights_tap(void)")]
ck("task: lock re-checked in-task before any POST", task.index('hint = "Locked"') < task.index("request(url, true"))
ck("task: gesture body is deadline + name only, signed",
   '"{\\"deadline_ms\\": %d, \\"gesture\\": \\"%s\\"}"' in task and "sha256((const unsigned char *)body" in task)
ck("task: the tap's body and path are unchanged", '"{\\"deadline_ms\\": %d}"' in task and '"/v1/home-lights/toggle"' in task)
away = task[task.index("if (hint && away)"):]
ck("away: a gesture never asks Muse and never posts", away.index("else if (gesture)") < away.index("muse_hatch_ask(") and "home-lights" not in away)
ck("away: the lock is still checked first", away.index("muse_passcode_locked()") < away.index("else if (gesture)"))
hints = set(re.findall(r'"((?:Lights|Main|Night light|Night|guard|Away)[^"]*)"', function(src, "gesture_hint")))
hints |= {"Lights busy", "Lights failed", "Away: off only"}   # said by the intent and the away branch
zh = set(re.findall(r'\{ "([^"]+)", "[^"]+", (?:true|false) \}', idle))
missing = sorted(h for h in hints if h not in zh)
ck("every gesture hint has its Chinese in sw_idle_zh (no new glyphs/strings): " + (", ".join(missing) or "all present"), not missing)
for f in ("stopwatch_calibration.h", "stopwatch_proximity.c", "stopwatch_prox_core.c"):
    ck(f"RSSI/proximity source not referenced by the gesture code: {f}", f not in src and f.replace(".c", ".h") not in src)

# (status, body, expected hint): every reply shape gateway.py's gesture route can give
CASES = [
    ("old gateway: 404 not_whitelisted -> 1.2.37's words", 404, '{"error": "not_whitelisted"}', "Lights gesture not set up"),
    ("gestures not configured (503)", 503, '{"error": "gesture_not_configured", "execution": "none"}', "Lights gesture not set up"),
    ("no reply -> ?", -1, "", "Lights ?"),
    ("409 busy", 409, '{"error": "busy", "execution": "none"}', "Lights busy"),
    ("502 service unknown -> ? never failed", 502, '{"error": "ha_service_unknown", "execution": "unknown", "state": "unknown"}', "Lights ?"),
    ("502 partial -> ?", 502, '{"error": "deadline_partial", "result": "long_on", "execution": "unknown", "state": "unknown"}', "Lights ?"),
    ("504 never dispatched -> failed", 504, '{"error": "deadline_expired", "execution": "none", "state": "unknown"}', "Lights failed"),
    ("503 none available -> failed", 503, '{"error": "no_available_lights", "result": "unknown", "execution": "none"}', "Lights failed"),
    ("503 token missing before any call -> failed", 503, '{"error": "ha_token_env_missing:X", "execution": "none"}', "Lights failed"),
    ("400 bad gesture -> failed", 400, '{"error": "bad_gesture", "execution": "none"}', "Lights failed"),
    ("401 -> failed", 401, '{"error": "unauthorized"}', "Lights failed"),
    ("dry-run", 200, '{"gesture": "double", "dry_run": true, "result": "dry_run", "execution": "none", "state": "unknown"}', "Lights dry-run"),
    ("night refusal said", 200, '{"dry_run": false, "result": "refused_night", "execution": "none", "state": "unknown"}', "Night: night light only"),
    ("guard refusal said", 200, '{"dry_run": false, "result": "refused_guard", "execution": "none"}', "Guarded light stays off"),
    ("away refusal said", 200, '{"dry_run": false, "result": "refused_away", "execution": "none"}', "Away: off only"),
    ("double done, re-read on", 200, '{"dry_run": false, "result": "double_on", "execution": "done", "degraded": false, "state": "on"}', "Main light on"),
    ("double done, re-read unknown -> ?", 200, '{"dry_run": false, "result": "double_on", "execution": "done", "degraded": true, "state": "unknown"}', "Lights ?"),
    ("double done, re-read off -> ? (never claims on)", 200, '{"dry_run": false, "result": "double_on", "execution": "done", "degraded": false, "state": "off"}', "Lights ?"),
    ("double already on", 200, '{"dry_run": false, "result": "double_already_on", "execution": "none", "degraded": false, "state": "on"}', "Main light already on"),
    ("long done, re-read on", 200, '{"dry_run": false, "result": "long_on", "execution": "done", "degraded": false, "state": "on"}', "Both groups on"),
    ("long done, re-read mixed", 200, '{"dry_run": false, "result": "long_on", "execution": "done", "degraded": false, "state": "mixed"}', "Lights mixed"),
    ("round-2: long done but a side light unreadable (degraded) -> ? never 'Both groups on'", 200, '{"dry_run": false, "result": "long_on", "execution": "done", "degraded": true, "state": "on"}', "Lights ?"),
    ("round-2: long already on but degraded -> ?", 200, '{"dry_run": false, "result": "long_already_on", "execution": "none", "degraded": true, "state": "on"}', "Lights ?"),
    ("long all already on", 200, '{"dry_run": false, "result": "long_already_on", "execution": "none", "degraded": false, "state": "on"}', "Both groups on"),
    ("unknown result never claims a switch", 200, '{"result": "something_new", "state": "on"}', "Lights ?"),
    ("a tap-shaped reply is not a gesture success", 200, '{"group": "all", "execution": "done", "state": "on"}', "Lights ?"),
]
TAP_CASES = [   # toggle_hint must be exactly 1.2.37's
    (200, '{"group": "night", "execution": "done", "state": "on"}', "Night light on"),
    (200, '{"group": "all", "execution": "done", "state": "off"}', "Lights off"),
    (-1, "", "Lights ?"), (409, '{"error": "busy"}', "Lights busy"),
    (502, '{"execution": "unknown"}', "Lights ?"), (504, '{"execution": "none"}', "Lights failed"),
    (200, '{"dry_run": true, "state": "unknown"}', "Lights dry-run"),
]
# --- part 1b: production text, translated (no cc) ---------------------------------
hints = CS.load_hints(src)
for name, st, body, want in CASES:
    got = hints["gesture_hint"](st, body)
    ck("1b gesture_hint: " + name, got == want, f"got {got!r}")
ck("1b gesture_name: DOUBLE/LONG named, TAP/NONE not", hints["gesture_name"]("DOUBLE") == "double" and hints["gesture_name"]("LONG") == "long"
   and hints["gesture_name"]("TAP") is None and hints["gesture_name"]("NONE") is None)
ck("1b toggle_hint (the tap) unchanged on its reply table", all(hints["toggle_hint"](s, b) == w for s, b, w in TAP_CASES))
base = os.environ.get("SW_BASELINE_HA") or str(MUSE / "stopwatch_ha.c.1237")
if pathlib.Path(base).is_file():
    old = CS.load_hints(pathlib.Path(base).read_text(encoding="utf-8"), ("toggle_hint",))
    ck("1b toggle_hint text identical to the 1.2.37 file's", CS.extract(src, "toggle_hint") == CS.extract(pathlib.Path(base).read_text(encoding="utf-8"), "toggle_hint"))
# --- part 2: production decisions, compiled ---------------------------------------
cc = os.environ.get("CC") or shutil.which("cc") or shutil.which("gcc") or shutil.which("clang")
if not cc:
    print("SKIP part 2: no C compiler (set CC=...)")
    print(f"fails={len(fails)}"); sys.exit(1 if fails else 2)
def cstr(s):
    return '"' + s.replace("\\", "\\\\").replace('"', '\\"') + '"'
calls = "\n".join(f"    G({cstr(n)}, {st}, {cstr(b)}, {cstr(w)});" for n, st, b, w in CASES)
tcalls = "\n".join(f"    checks++; if (strcmp(toggle_hint({st}, {cstr(b)}), {cstr(w)})) {{ failures++; printf(\"FAIL toggle_hint %d\\n\", {st}); }}" for st, b, w in TAP_CASES)
TAIL = r"""
static int failures, checks;
#define G(name, st, body, want) do { checks++; const char *got = gesture_hint(st, body); \
    int ok = strcmp(got, want) == 0; printf("%s %s -> %s\n", ok ? "PASS" : "FAIL", name, got); failures += !ok; } while (0)
int main(void) {
""" + calls + "\n" + tcalls + r"""
    printf("RESULT %d/%d %s\n", checks - failures, checks, failures ? "FAIL" : "PASS");
    return failures != 0;
}
"""
code = ("#include <stdbool.h>\n#include <stdio.h>\n#include <string.h>\n"
        + function(src, "skip_json_space") + "\n" + function(src, "json_field_is") + "\n"
        + function(src, "toggle_hint") + "\n" + function(src, "gesture_hint") + "\n" + TAIL)
with tempfile.TemporaryDirectory() as d:
    c, exe = pathlib.Path(d, "t.c"), pathlib.Path(d, "t")
    c.write_text(code)
    b = subprocess.run([cc, "-std=c11", "-Wall", "-Wextra", "-Werror", "-Wno-unused-function",
                        "-fsanitize=address,undefined", str(c), "-o", str(exe)], capture_output=True, text=True)
    if b.returncode:
        print(b.stderr[:3000]); ck("part 2 compiles", False)
    else:
        r = subprocess.run([str(exe)], capture_output=True, text=True, timeout=60)
        print(r.stdout, r.stderr[:1500]); ck("part 2: production gesture_hint() table", r.returncode == 0)
print(f"fails={len(fails)}"); sys.exit(bool(fails))
