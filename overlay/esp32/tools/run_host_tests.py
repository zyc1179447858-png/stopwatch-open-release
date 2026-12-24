#!/usr/bin/env python3
"""Run the StopWatch's computer tests, one process each, and say which failed.

  python3 tools/run_host_tests.py            everything below
  python3 tools/run_host_tests.py stopwatch  only test_stopwatch_*.py

Most of them are plain scripts, so `unittest discover` can't run them. Needs a
C/C++ compiler; nothing here touches a watch. Exit 0: nothing failed but KNOWN."""
import pathlib, subprocess, sys
T = pathlib.Path(__file__).resolve().parents[1] / "tests"
SETS = ["test_stopwatch_*.py"] if sys.argv[1:] == ["stopwatch"] else \
    ["test_stopwatch_*.py", "test_muse_*.py", "test_passcode*.py", "test_font*.py", "test_*type*.py", "test_subs*.py"]
KNOWN = {
    "test_muse_eink_navigation.py": "needs the FreeInk source, which this board doesn't use",
    "test_muse_eink_presentation.py": "needs the FreeInk source, which this board doesn't use",
    "test_muse_mirror.py": "needs numpy", "test_muse_mirror_iris.py": "needs numpy", "test_muse_mirror_text.py": "needs numpy",
    "test_muse_lang.py": "expects an old menu word",
    "test_muse_ptt_ui.py": "its stand-in lacks a StopWatch function", "test_muse_voice_call.py": "its stand-in's buffer is smaller than our caption page",
}
files = list(dict.fromkeys(f for s in SETS for f in sorted(T.glob(s))))
new = []
for f in files:
    try: ok = subprocess.run([sys.executable, f.name], cwd=T, capture_output=True, timeout=300).returncode == 0
    except subprocess.TimeoutExpired: ok = False
    if ok: continue
    print(f"FAIL {f.name}" + (f"  (known: {KNOWN[f.name]})" if f.name in KNOWN else "  <-- NEW"))
    if f.name not in KNOWN: new.append(f.name)
print(f"ran {len(files)}, new failures {len(new)}")
sys.exit(bool(new))
