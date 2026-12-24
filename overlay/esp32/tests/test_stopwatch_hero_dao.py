"""Hero dao (1.2.19): behavioural - real sw_parse + refresh header compiled
and run on the host (tests/stopwatch_hero_harness.c). The 1.2.18 real-voice
sentence had no unit for dao, so SHORT with no hero; yuan control was HERO."""
import os, subprocess, tempfile, unittest
from pathlib import Path
ROOT = Path(os.environ.get("SW_ROOT", Path(__file__).resolve().parents[1]))
class T(unittest.TestCase):
    def test_hero_behaviour(self):
        with tempfile.TemporaryDirectory() as d:
            exe = Path(d) / "h"
            subprocess.run(["cc","-Wall","-Wextra","-Werror","-I",str(ROOT/"components/muse"),
                str(ROOT/"tests/stopwatch_hero_harness.c"),
                str(ROOT/"components/muse/sw_parse.c"),"-o",str(exe)],check=True)
            r = subprocess.run([str(exe)],capture_output=True,text=True)
            print(r.stdout)
            self.assertEqual(r.returncode,0,r.stdout)
    def test_color_dao_same_rule(self):
        with tempfile.TemporaryDirectory() as d:
            d=Path(d); (d/"c.c").write_text('#include <stdio.h>\n#include <string.h>\n#include "stopwatch_text_color.h"\nint main(){char o[512];const char*s[]={"切一刀就行。","最高能拿 1150 刀。","买了 3 刀具。"};for(int i=0;i<3;i++){stopwatch_color_markup(s[i],o,sizeof o);puts(o);}return 0;}')
            subprocess.run(["cc","-std=gnu11","-Wall","-Wextra","-Werror","-I",str(ROOT/"components/muse"),str(d/"c.c"),str(ROOT/"components/muse/stopwatch_text_color.c"),"-o",str(d/"c")],check=True)
            out=subprocess.run([str(d/"c")],capture_output=True,text=True,check=True).stdout.splitlines()
            print(out)
            self.assertNotIn("#F0B254",out[0])   # CN one-dao: no amber number
            self.assertIn("#F0B254 1150 刀#",out[1])
            self.assertIn("刀具",out[2])
    def test_font48_has_dao(self):
        self.assertIn("U+5200",(ROOT/"components/muse/fonts/stopwatch_font_a_48.c").read_text())
if __name__ == "__main__": unittest.main(verbosity=2)
