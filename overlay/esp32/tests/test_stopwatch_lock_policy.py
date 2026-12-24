"""StopWatch lock policy: host tests over the production sources."""
import shlex, subprocess, tempfile, unittest, os
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]
MUSE = ROOT / "components" / "muse"
class LockPolicy(unittest.TestCase):
    def test_policy(self):
        with tempfile.TemporaryDirectory() as tmp:
            exe = Path(tmp) / "lock"
            cc = shlex.split(os.environ.get("CC", "cc"))
            subprocess.run(cc + ["-std=c11","-Wall","-Wextra","-Werror","-I",str(MUSE),
                str(ROOT/"tests"/"stopwatch_lock_policy_harness.c"),
                str(MUSE/"muse_passcode_core.c"), str(MUSE/"stopwatch_prox_core.c"),
                "-lm","-o",str(exe)], check=True, capture_output=True, text=True)
            r = subprocess.run([str(exe)], capture_output=True, text=True)
            print(r.stdout)
            self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
if __name__ == "__main__":
    unittest.main()
