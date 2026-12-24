"""StopWatch call volume 1.2.8: board boost 60->100, limiter ceiling fixed.
Compiles the real muse_call_boost.h; synthetic speech-like envelope only."""
import math, os, re, shlex, shutil, struct, subprocess, tempfile, unittest
from pathlib import Path
ROOT = Path(os.environ.get("SW_ROOT", Path(__file__).resolve().parents[1]))
HARNESS = r'''
#include <stdio.h>
#include <stdlib.h>
#include "muse_call_boost.h"
int main(int argc, char **argv) {
    int max_db10 = atoi(argv[1]), vol = atoi(argv[2]);
    if (argc > 3) { printf("%d %d %d\n", muse_call_boost_for_volume(max_db10, vol),
        MUSE_CALL_BOOST_CEILING, MUSE_CALL_BOOST_START_VOLUME); return 0; }
    static int16_t pcm[1 << 18];
    size_t n = fread(pcm, 2, 1 << 18, stdin);
    muse_call_boost_t b = {0};
    for (size_t i = 0; i < n; i += 320) {  /* call chunks, envelope carries */
        size_t m = n - i < 320 ? n - i : 320;
        muse_call_boost_run(&b, muse_call_boost_for_volume(max_db10, vol), pcm + i, m);
    }
    fwrite(pcm, 2, n, stdout); return 0;
}
'''
def speech(rms_dbfs, seconds=4):
    """Deterministic syllable bursts, crest ~19 dB, scaled to exact RMS."""
    n = 16000 * seconds; x = []
    for i in range(n):
        t = i / 16000
        syl = (max(0.0, math.sin(2 * math.pi * 3.1 * t)) ** 3
               * (0.35 + 0.65 * max(0.0, math.sin(2 * math.pi * 0.23 * t + 0.5)) ** 4))
        v = syl * (0.7 * math.sin(2 * math.pi * 140 * t) + 0.3 * math.sin(2 * math.pi * 610 * t)
                   + 0.15 * math.sin(2 * math.pi * 1900 * t + 1.0))
        x.append(v)
    rms = math.sqrt(sum(v * v for v in x) / n)
    k = 32768 * 10 ** (rms_dbfs / 20) / rms
    return [max(-32768, min(32767, round(v * k))) for v in x]
def dbfs_rms(x): return 20 * math.log10(math.sqrt(sum(v * v for v in x) / len(x)) / 32768)
class T(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cc = shlex.split(os.environ.get("CC", "cc"))
        if not cc or shutil.which(cc[0]) is None: raise unittest.SkipTest("no cc")
        cls.tmp = tempfile.TemporaryDirectory(); d = Path(cls.tmp.name)
        (d / "h.c").write_text(HARNESS); cls.bin = d / "h"
        p = subprocess.run([*cc, "-std=gnu11", "-Wall", "-Wextra", "-Werror",
            "-I", str(ROOT / "components/muse"), str(d / "h.c"), "-lm", "-o", str(cls.bin)],
            text=True, capture_output=True)
        if p.returncode: raise AssertionError(p.stdout + p.stderr)
        board = (ROOT / "components/muse/boards/board_m5stack_stopwatch.c").read_text()
        cls.board_db10 = int(re.search(r"\.speaker_boost_db10\s*=\s*(\d+)", board).group(1))
    @classmethod
    def tearDownClass(cls): cls.tmp.cleanup()
    def run_boost(self, x, max_db10, vol=100):
        p = subprocess.run([str(self.bin), str(max_db10), str(vol)],
            input=struct.pack("<%dh" % len(x), *x), capture_output=True, check=True)
        return list(struct.unpack("<%dh" % len(x), p.stdout))
    def test_board_and_fixed_limits(self):
        self.assertEqual(self.board_db10, 100)  # +10.0 dB at vol 100 (was 60)
        out = subprocess.run([str(self.bin), "100", "70", "q"], capture_output=True,
                             text=True, check=True).stdout.split()
        self.assertEqual([int(v) for v in out], [40, 20675, 50])  # ceiling/start untouched
    def test_peak_constant_rms_rises(self):
        for src_db in (-26, -20):
            x = speech(src_db); old = self.run_boost(x, 60); new = self.run_boost(x, self.board_db10)
            self.assertEqual(max(abs(v) for v in old), 20675, src_db)
            self.assertEqual(max(abs(v) for v in new), 20675, src_db)
            gain = dbfs_rms(new) - dbfs_rms(old)
            print(f"src {src_db} dBFS peak 20675/20675 rms old {dbfs_rms(old):.2f} "
                  f"new {dbfs_rms(new):.2f} gain {gain:+.2f} dB")
            self.assertTrue(0.3 < gain < 4.0, (src_db, gain))
    def test_quiet_source_full_gain_and_low_volume_untouched(self):
        x = speech(-40)
        self.assertLess(max(abs(v) for v in x) * 10 ** 0.5, 20675)
        gain = dbfs_rms(self.run_boost(x, self.board_db10)) - dbfs_rms(self.run_boost(x, 60))
        print(f"quiet -40 dBFS gain {gain:+.2f} dB")
        self.assertAlmostEqual(gain, 4.0, delta=0.2)
        loud = speech(-20)
        self.assertEqual(self.run_boost(loud, self.board_db10, vol=50), loud)
    def test_call_level_log_line(self):
        voice = (ROOT / "components/muse/muse_voice.c").read_text()
        self.assertEqual(voice.count("call level:"), 1)  # once per call, not per chunk
        for field in ("src_rms_dbfs=", "src_peak=", "limited_pct=", "samples="):
            self.assertIn(field, voice)
if __name__ == "__main__": unittest.main(verbosity=2)
