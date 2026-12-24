"""StopWatch font/draw config contract: reproducible sources, not generated sdkconfig.
Compressed LVGL fonts share global RLE state, so this board must be single
draw-unit in every config source that can regenerate a build, with the full
production font set (CJK+Noto16+Latin+compressed) in the board file itself."""
import re, unittest
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]
BOARD = ROOT/"devices/sdkconfig.muse-m5stack-stopwatch"
def cfg(p):
    d={}
    for line in p.read_text().splitlines():
        m=re.match(r'(CONFIG_[A-Z0-9_]+)=(.*)$',line.strip())
        if m: d[m.group(1)]=m.group(2)
    return d
class T(unittest.TestCase):
    def test_board_single_draw_and_full_fonts(self):
        c=cfg(BOARD)
        self.assertEqual(c.get("CONFIG_LV_DRAW_SW_DRAW_UNIT_CNT"),"1")
        for k in ("CONFIG_MUSE_CJK_FONT","CONFIG_MUSE_CJK_FONT_NOTO",
                  "CONFIG_MUSE_LATIN_FONT","CONFIG_LV_USE_FONT_COMPRESSED"):
            self.assertEqual(c.get(k),"y",k)
    def test_no_other_board_forced(self):
        # shared defaults must not carry the board's draw-unit value
        for p in (ROOT/"sdkconfig.defaults", ROOT/"devices/sdkconfig.muse"):
            self.assertNotIn("CONFIG_LV_DRAW_SW_DRAW_UNIT_CNT",cfg(p),str(p))
    def test_simulator_single_draw(self):
        s=(ROOT/"simulator/lv_conf.h").read_text()
        m=re.search(r'#define\s+LV_DRAW_SW_DRAW_UNIT_CNT\s+(\d+)',s)
        self.assertIsNotNone(m); self.assertEqual(m.group(1),"1")
    def test_build_guard(self):
        s=(ROOT/"components/muse/CMakeLists.txt").read_text()
        self.assertTrue("LV_DRAW_SW_DRAW_UNIT_CNT" in s,"no build guard")
        self.assertIn("FATAL_ERROR",s[s.index("LV_DRAW_SW_DRAW_UNIT_CNT")-400:s.index("LV_DRAW_SW_DRAW_UNIT_CNT")+400])
if __name__=="__main__": unittest.main()
