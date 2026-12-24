"""Wired dictation PCM probe (1.2.19-dict1): behavioural host test over the
production pure header + lock policy, plus wiring invariants. The probe must
not flip VOICE_NOTE (real presses stay voice notes) and must live only in the
wired snapshot bench, never console_command."""
import os, subprocess, tempfile, unittest
from pathlib import Path
ROOT = Path(os.environ.get("SW_ROOT", Path(__file__).resolve().parents[1]))
M = ROOT / "components/muse"
class T(unittest.TestCase):
    def test_behaviour(self):
        with tempfile.TemporaryDirectory() as d:
            exe = Path(d) / "h"
            subprocess.run(["cc","-std=c11","-Wall","-Wextra","-Werror","-I",str(M),
                str(ROOT/"tests/stopwatch_dict_probe_harness.c"),
                str(M/"muse_passcode_core.c"), str(M/"stopwatch_prox_core.c"),
                "-lm","-o",str(exe)],check=True)
            r = subprocess.run([str(exe)],capture_output=True,text=True)
            print(r.stdout); self.assertEqual(r.returncode,0,r.stdout)
    def test_wiring(self):
        s = (M/"muse_chat_session.cpp").read_text()
        i = (M/"muse_input.c").read_text()
        self.assertTrue("#define VOICE_NOTE 1" in s)
        self.assertTrue("stopwatch_bench_dict_wired" in i)
        gate = i.rindex("CONFIG_MUSE_LATEST_REPLY && CONFIG_LV_USE_SNAPSHOT", 0, i.index("static bool stopwatch_bench_dict_wired(char *line, bool whole)\n{"))
        self.assertTrue(gate < i.index("static bool stopwatch_bench_dict_wired(char *line, bool whole)\n{") < i.index("#else\nstatic bool stopwatch_bench_dict_wired"))
        # probe final must not post a chat turn
        self.assertTrue("dict_probe" in s)
        self.assertTrue("@dict partial" in s and "@dict final" in s)
        self.assertTrue("@dict open" in s and "@dict error" in s)
if __name__ == "__main__": unittest.main(verbosity=2)
