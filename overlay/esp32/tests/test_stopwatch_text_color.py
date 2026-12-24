"""StopWatch review colour spans: amber numbers, red keywords, warm rest.
Expected spans from the tested rules prototype (parser.py highlights)."""
import os, shlex, shutil, subprocess, sys, tempfile, unittest
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
from host_child import run_child
ROOT = Path(__file__).resolve().parents[1]
A, R = "#F0B254 %s#", "#FF6A4D %s#"
HARNESS = r'''
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include "stopwatch_text_color.h"
int main(int argc, char **argv) {
    static char in[8192], out[8192];
    size_t n = fread(in, 1, sizeof(in) - 1, stdin); in[n] = 0;
    size_t cap = argc > 1 ? (size_t)atoi(argv[1]) : sizeof(out);
    if (!stopwatch_color_markup(in, out, cap)) { fputs("FALLBACK", stdout); return 0; }
    fputs(out, stdout); return 0;
}
'''
class T(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cc = shlex.split(os.environ.get("CC", "cc"))
        if not cc or shutil.which(cc[0]) is None: raise unittest.SkipTest("no cc")
        cls.tmp = tempfile.TemporaryDirectory(); d = Path(cls.tmp.name)
        (d / "h.c").write_text(HARNESS); cls.bin = d / "h"
        p = subprocess.run([*cc, "-std=gnu11", "-Wall", "-Wextra", "-Werror",
            "-I", str(ROOT / "components/muse"), str(d / "h.c"),
            str(ROOT / "components/muse/stopwatch_text_color.c"), "-o", str(cls.bin)],
            text=True, capture_output=True)
        if p.returncode: raise AssertionError(p.stdout + p.stderr)
    @classmethod
    def tearDownClass(cls): cls.tmp.cleanup()
    def markup(self, text, cap=None):
        args = [str(self.bin)] + ([str(cap)] if cap else [])
        return run_child(args, input=text.encode(), capture_output=True, check=True).stdout.decode()
    def test_spans(self):
        cases = {
            "灯已经修好了。工厂第17轮在跑，周一记得看订单。":
                "灯已经修好了。工厂第" + A % "17轮" + "在跑，" + R % "周一" + "记得看" + R % "订单" + "。",
            "阳台23:00浇花，$1,200.50和85%和-5度，2026-12-14失败":
                R % "阳台" + A % "23:00" + R % "浇花" + "，" + A % "$1,200.50" + "和" + A % "85%"
                + "和" + A % "-5度" + "，" + A % "2026-12-14" + R % "失败",
            "十分钟后到家，一下一起": A % "十分钟" + "后到家，一下一起",
            "一个词": A % "一个" + "词",
            "round 17 failed warning": "round " + A % "17" + " " + R % "failed" + " " + R % "warning",
            "数字123和字母ABC": "数字" + A % "123" + "和字母ABC",
            "温度3°C和4℃，12月14日": "温度" + A % "3°C" + "和" + A % "4℃" + "，" + A % "12月14日",
            "¥99 12000步 单号618293": A % "¥99" + " " + A % "12000步" + " 单号" + A % "618293",
            "周一订单17轮": R % "周一" + R % "订单" + A % "17轮",
            "中文截图正常，居中显示。": "中文截图正常，居中显示。",
            "3.5公里和5 分钟": A % "3.5公里" + "和" + A % "5 分钟",
            "FAILED Warning": R % "FAILED" + " " + R % "Warning",
            "漏水警告注意断电": R % "漏水" + R % "警告" + R % "注意" + R % "断电",
            "二十二个和十二天": A % "二十二个" + "和" + A % "十二天",
            "a-5": "a-" + A % "5",          # hyphen after a letter is not a sign
            "17\n轮订单": A % "17" + "\n" + A % "轮" + R % "订单",   # commands never cross a line
            "订\n单": R % "订" + "\n" + R % "单",   # 1.2.26: one word over two lines, one span on each
        }
        for text, want in cases.items():
            with self.subTest(text=text): self.assertEqual(self.markup(text), want)
    def test_literal_hash_falls_back(self):
        self.assertEqual(self.markup("订单#17"), "FALLBACK")
        self.assertEqual(self.markup("#"), "FALLBACK")
    def test_buffer_never_truncates_text(self):
        text = "订单17轮" * 20
        self.assertEqual(self.markup(text, cap=len(text.encode())), "FALLBACK")
        got = self.markup(text, cap=len(text.encode()) + 1)   # text fits, markup does not
        self.assertEqual(got, text)
    def test_span_cap_and_page_buffer(self):
        got = self.markup("1a" * 100, cap=1024)
        self.assertEqual(got.count("#F0B254"), 64)
        self.assertEqual(got.replace("#F0B254 ", "").replace("#", ""), "1a" * 100)
if __name__ == "__main__": unittest.main()
