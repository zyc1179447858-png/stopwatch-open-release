"""StopWatch production pager and geometry for eight-row review, live text,
short pages with centred chords, and the 400-byte page buffer."""
import math, os, re, shlex, shutil, subprocess, sys, tempfile, unittest
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent))
from host_child import run_child
ROOT=Path(__file__).resolve().parents[1]
class T(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cc=shlex.split(os.environ.get("CC","cc"))
        if not cc or shutil.which(cc[0]) is None: raise unittest.SkipTest("no cc")
        cls.tmp=tempfile.TemporaryDirectory(); cls.bin=Path(cls.tmp.name)/"h"
        cls.short_tables = os.environ.get("SW_LAYOUT_TABLES", "1") == "1"
        extra=["-DSW_LAYOUT_TABLES"] if cls.short_tables else []
        p=subprocess.run([*cc,"-include",str(ROOT/"tests/host_compat.h"),"-std=gnu11",
            "-Wall","-Wextra","-DCONFIG_MUSE_LATEST_REPLY=1","-DCONFIG_MUSE_BOARD_M5STACK_STOPWATCH=1",*extra,
            "-I",str(ROOT/"components/muse"),"-I",str(ROOT/"simulator/compat"),
            str(ROOT/"tests/stopwatch_layout_harness.c"),str(ROOT/"components/muse/muse_review.c"),str(ROOT/"components/muse/stopwatch_nav_core.c"),
            str(ROOT/"components/muse/muse_chat_text.c"),str(ROOT/"components/muse/muse_text.c"),
            "-lm","-o",str(cls.bin)],text=True,capture_output=True)
        if p.returncode: raise AssertionError(p.stdout+p.stderr)
    @classmethod
    def tearDownClass(cls): cls.tmp.cleanup()
    def run_h(self,args,text):
        p=run_child([str(self.bin),*args],input=text.encode(),capture_output=True,check=True)
        return p.stdout.decode()  # strict: half UTF-8 raises
    def page(self,text,n=0,command="page"):
        s=self.run_h([command,str(n)],text); k,_,body=s.partition("\f"); return int(k),body
    def chord(self, rows, i):
        """The circle itself, not the header: r225, ink rows 1-33 of a 40 px pitch."""
        top = -(rows * 40 - 4) / 2 + i * 40
        return 2 * math.sqrt(225 ** 2 - max(abs(top + 1), abs(top + 33)) ** 2)
    def test_geom_is_the_circle_at_every_row_count(self):
        for n in range(1, 12):
            table = list(map(int, self.run_h(["geom", str(n)], "").split()))
            want = [int(self.chord(n, i)) for i in range(n)]
            if n >= 10: want[0] = min(want[0], 106)   # beside the live battery (x288, y36-60)
            self.assertEqual(table, [n] + want)
        self.assertEqual(self.run_h(["geom"], "").strip(), "8 322 384 422 443 444 424 386 326")

    def test_13_cjk_one_line(self):
        t="一二三四五六七八九十甲乙丙"; self.assertEqual(len(t),13)
        rows = t if self.short_tables else t[:10]+"\n"+t[10:]
        self.assertEqual(self.page(t),(1,rows)); self.assertEqual(self.run_h(["at0"],t),t)
    def test_14_cjk_reflows_in_review_only(self):
        t="一二三四五六七八九十甲乙丙丁"
        self.assertEqual(self.page("字"*14),(1,"\n".join(["字"*7]*2)))
        self.assertEqual(self.run_h(["at0"],t),t)
    def test_number_stays_with_its_unit(self):
        for text, whole in (("明天记得早点出门下午三点半接孩子放学回家吃饭", "三点"),
                            ("排骨已经拿出来了大约需要炖上一会儿45分钟左右再关火", "45分"),
                            ("他今年一共跑完了整整三百二十公里路程真的很了不起", "三百二十公")):
            for lead in range(14):
                pages, body = self.page("字" * lead + text)
                self.assertEqual(pages, 1)
                self.assertIn(whole, body)
                self.assertEqual(body.replace("\n", ""), "字" * lead + text)
    def test_line_never_starts_with_ascii_closer(self):
        for lead in range(1, 60):
            _, body = self.page("字" * lead + "......周一, 好吗? 可以(字)吧!")
            for line in body.split("\n"):
                self.assertNotIn(line[0], ".,!?;:)%", body)
    def test_no_orphan_on_the_last_row(self):
        t = "字" * 27
        self.assertEqual(self.page(t), (1, "\n".join(["字" * 9] * 3)))
        self.assertEqual(self.run_h(["at0"], t), "字" * 13 + "\n" + "字" * 14)
        for n in range(14, 97):
            pages, body = self.page("字" * n)
            rows = [len(x) for x in body.split("\n")]
            self.assertEqual((pages, sum(rows)), (1, n))
            if n <= 88: self.assertGreaterEqual(rows[-1] * 2, max(rows), rows)
            self.assertGreaterEqual(rows[-1], 3, rows)   # 89-92 nearly fill the page
            for i, w in enumerate(rows):
                self.assertLessEqual(w * 32, min(416, self.chord(len(rows), i)), rows)
    def test_centered_ink_fits_both_clip_edges(self):
        for text, advance in (("j" + "c" * 24 + "K", 415), ("/" * 31 + "f", 414)):
            with self.subTest(advance=advance):
                pages, body = self.page(text, command="ink-page")
                self.assertEqual(pages, 1)
                self.assertGreater(len(body.splitlines()), 1)
                self.assertEqual(body.replace("\n", ""), text)
    def test_short_text_takes_the_fewest_rows(self):
        self.assertEqual([len(x) for x in self.page("字"*15)[1].split("\n")],[8,7])
        self.assertEqual([len(x) for x in self.page("字"*39)[1].split("\n")],[13,13,13])

    def test_96_full_and_97_pages_no_loss(self):
        t="".join(chr(0x5000+i) for i in range(96)); n,b=self.page(t)
        self.assertEqual(n,1)
        self.assertEqual([len(line) for line in b.split("\n")],[10,12,13,13,13,13,12,10])
        self.assertEqual(b.replace("\n",""),t)
        t2=t+"末"; self.assertEqual(self.page(t2,0),(2,b)); self.assertEqual(self.page(t2,1),(2,"末"))
    def test_pages_do_not_overlap_and_lose_nothing(self):
        for size in (97, 130, 300, 900):
            t="".join(chr(0x5000+i) for i in range(size))
            n,_=self.page(t)
            self.assertEqual("".join(self.page(t,i)[1].replace("\n","") for i in range(n)), t)
    def test_zero_width_flood_no_loss_no_empty(self):
        t="\u200b"*300+"尾"
        self.assertEqual(self.page(t),(1,"尾"))
        self.assertTrue(self.run_h(["at0"],t))
    def test_review_normalizes_before_byte_and_row_limits(self):
        t = "££" + "\u200b" * 131 + "a"
        self.assertEqual(len(t.encode()), 398)
        self.assertEqual(self.page(t), (1, "GBPGBPa"))
        self.assertEqual(self.run_h(["retry"], t), "1\fGBPGBPa")
        self.assertEqual(self.page("---\n```\n\u200b\u00ad"), (0, ""))
        self.assertEqual(self.page("---\n```\n\u200b\nsuffix"), (1, "suffix"))
        self.assertEqual(self.page(r"\|escaped"), (1, "|escaped"))
        pages, last = self.page("£" * 16383 + "a", 100000)
        self.assertGreater(pages, 1)
        self.assertTrue(last.endswith("a"))
    def test_markdown_can_change_the_page_count(self):
        rows = ["a", "b", "字" * 12 + "l|r", "c", "d", "e", "f", "g"]
        text = "\n".join(rows)
        expected = ["a", "b", "字" * 12, "l,r", "c", "d", "e", "f"]
        self.assertEqual(self.page(text, command="bar-page"), (2, "\n".join(expected)))
        self.assertEqual(self.page(text, 1, "bar-page"), (2, "g"))
    def test_max_unclosed_emphasis_reuses_normalized_reply_on_page_turn(self):
        text = "*a " * 10922
        pages, first, second = self.run_h(["cached"], text).split("\f")
        self.assertGreater(int(pages), 2)
        for page in (first, second):   # whole lines, no row repeated or lost
            self.assertEqual(" ".join(page.split()), "*a " * (len(page.split()) - 1) + "*a")
    def test_page_counter_full_review_store(self):
        text = "a\n" * 16383 + "a"
        self.assertEqual(len(text.encode()), 32767)
        self.assertEqual(self.page(text, 2000), (2048, "\n".join(["a"] * 8)))
    def test_long_ascii_word_no_loss(self):
        import string
        t=(string.ascii_letters+string.digits)*10   # 620 chars, no spaces
        n,_=self.page(t); self.assertGreaterEqual(n,3)
        seen=""
        for i in range(n):
            _,b=self.page(t,i); self.assertTrue(b)
            lines=b.split("\n")
            seen+="".join(lines)
        self.assertEqual(seen,t)
    def test_ascii_exact_boundary(self):
        widths = [20, 24, 26, 26, 26, 26, 24, 20]
        full = "\n".join("a" * w for w in widths)
        self.assertEqual(self.page("a" * 192), (1, full))
        self.assertEqual(self.page("a" * 193), (2, full))
        self.assertEqual(self.page("a" * 193, 1), (2, "a"))


class PageCounterMetrics(unittest.TestCase):
    def test_normal_size_and_four_digit_overflow(self):
        layout = (ROOT / "components/muse/stopwatch_text_layout.h").read_text()
        width = int(re.search(r"#define STOPWATCH_PAGE_W (\d+)", layout)[1])
        config = (ROOT / "devices/sdkconfig.muse").read_text().splitlines()
        digits = "0123456789"
        for size in (20, 14):
            self.assertIn(f"CONFIG_LV_FONT_MONTSERRAT_{size}=y", config)
        for size in (20, 14):
            path = ROOT / f"managed_components/lvgl__lvgl/src/font/lv_font_montserrat_{size}.c"
            if not path.is_file():
                self.skipTest("managed LVGL font source unavailable")
            source = path.read_text()

            def array(name):
                body = source.split(f"{name}[] = {{", 1)[1].split("};", 1)[0]
                return [int(n) for n in re.findall(r"-?\d+", body)]

            glyphs = re.findall(r"\.adv_w = (\d+), \.box_w = (\d+), \.box_h = \d+, \.ofs_x = (-?\d+)", source)
            left = array("kern_left_class_mapping")
            right = array("kern_right_class_mapping")
            pairs = array("kern_class_values")
            cols = int(re.search(r"\.right_class_cnt\s*= (\d+)", source)[1])
            scale = int(re.search(r"\.kern_scale = (\d+)", source)[1])

            def measure(char, following):
                i = ord(char) - 31  # ASCII cmap starts at U+0020, glyph 1
                j = ord(following) - 31 if following else 0
                a, b = left[i], right[j]
                kern = pairs[(a - 1) * cols + b - 1] if a and b else 0
                advance, box, offset = map(int, glyphs[i])
                return (advance + (kern * scale >> 4) + 8) >> 4, box + offset

            def bounds(text):
                x = end = 0
                for i, char in enumerate(text):
                    advance, ink_right = measure(char, text[i+1:i+2])
                    end = max(end, x + ink_right)
                    x += advance
                return max(x, end)

            if size == 20:
                for text in ("1/3", "2/3", "3/3", "99/99"):
                    self.assertLessEqual(bounds(text), width)
                self.assertGreater(bounds("2222/2341"), width)
                self.assertEqual(bounds("284/284"), width + 1)  # 84 px advance with a 1 px ink overhang
            else:
                # Widest advance and ink edge over every allowed digit sequence.
                for left_digits in range(1, 5):
                    for right_digits in range(1, 5):
                        prefixes = dict.fromkeys(digits, 0)
                        ink_end = 0
                        groups = [digits] * (left_digits - 1) + ["/"] + [digits] * right_digits + [[""]]
                        for group in groups:
                            next_prefixes = {}
                            for following in group:
                                best = 0
                                for char, x in prefixes.items():
                                    advance, ink_right = measure(char, following)
                                    best = max(best, x + advance)
                                    ink_end = max(ink_end, x + ink_right)
                                next_prefixes[following] = best
                            prefixes = next_prefixes
                        self.assertLessEqual(max(ink_end, prefixes[""]), width)


if __name__=="__main__": unittest.main()
