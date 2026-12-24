"""A rules/hero (1.2.11): parser in, both surfaces, call untouched, safe fallback."""
import os, re, unittest
from pathlib import Path
ROOT = Path(os.environ.get("SW_ROOT", Path(__file__).resolve().parents[1]))
M = ROOT / "components/muse"
UI = (M / "muse_ui.c").read_text()
FACE = (M / "stopwatch_a_face.c").read_text()   # 1.2.26: the face is its own module
def body(name, s=FACE):
    m = re.search(r"(?m)^[a-z][^;{]*\b" + name + r"\([^)]*\)\s*\{", s)
    if not m: return ""
    i, depth = m.end(), 1
    while depth:
        depth += (s[i] == "{") - (s[i] == "}"); i += 1
    return s[m.end():i]
class T(unittest.TestCase):
    def test_parser_and_fonts_in_tree(self):
        for f in ("sw_parse.c", "sw_parse.h", "sw_parse_config.h",
                  "fonts/stopwatch_font_a_20.c", "fonts/stopwatch_font_a_48.c",
                  "fonts/stopwatch_font_a_96.c"):
            self.assertTrue((M / f).exists(), f)
        cm = (M / "CMakeLists.txt").read_text()
        for s in ("sw_parse.c", "stopwatch_font_a_20.c", "stopwatch_font_a_48.c", "stopwatch_font_a_96.c"):
            self.assertTrue(s in cm, s)
    def test_full_text_one_entrance(self):
        self.assertTrue("muse_review_display_copy" in (M / "muse_review.h").read_text())
        self.assertTrue("muse_review_display_copy" in (M / "muse_review.c").read_text())
        self.assertEqual(FACE.count("sw_parse(s_text"), 1)          # one parse entrance
        self.assertTrue("muse_review_display_copy" in body("stopwatch_a_parse"))
    def test_safe_fallback(self):
        g = body("stopwatch_a_show")
        self.assertTrue(g, "no stopwatch_a_show")
        for s in ("fallback", "input_truncated", "invalid_utf8", "SW_PARSE_LONG"):
            self.assertTrue(s in g + body("stopwatch_a_parse"), s)
    def test_hero_keeps_the_whole_sentence(self):
        self.assertTrue('sentence = hero ? s_text : r.body' in FACE)
    def test_title_is_never_guessed(self):
        self.assertTrue("r.title" not in FACE)
        self.assertTrue('lv_label_set_text(a->title, "回复")' in FACE)
    def test_both_surfaces_call_plain(self):
        self.assertTrue("stopwatch_a_show(&s_review_a" in UI, "stopwatch_a_show(&s_review_a")   # review
        self.assertTrue("stopwatch_a_show(&s_reply_a" in UI, "stopwatch_a_show(&s_reply_a")    # real voice note
        self.assertTrue("MUSE_MODE_SPEAKING" in UI, "MUSE_MODE_SPEAKING")
        self.assertTrue("!muse_voice_in_call()" in UI, "!muse_voice_in_call()")
        self.assertTrue("live_caption_tail" in UI, "live_caption_tail")              # streaming path stands
        self.assertTrue("sw_parse" not in (M / "muse_latest_reply.c").read_text())  # Latest not mixed in
    def test_params_one_place(self):
        h = (M / "stopwatch_text_layout.h").read_text()
        for s in ("STOPWATCH_A_TITLE_Y", "STOPWATCH_A_HERO_H", "STOPWATCH_A_SHORT_BODY_Y",
                  "STOPWATCH_A_ACTION_Y", "STOPWATCH_A_HERO_MAX_W"):
            self.assertTrue(s in h, s)
if __name__ == "__main__": unittest.main(verbosity=2)
