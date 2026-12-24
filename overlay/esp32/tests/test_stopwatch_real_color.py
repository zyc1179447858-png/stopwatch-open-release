"""Real reply surface colour (1.2.9): the voice-note page, not just review.
Code-path guard: injected ui.text only ever exercised review, which is how
the uncoloured real reply shipped. Asserts the one glue and both callers."""
import os, re, unittest
from pathlib import Path
ROOT = Path(os.environ.get("SW_ROOT", Path(__file__).resolve().parents[1]))
UI = (ROOT / "components/muse/muse_ui.c").read_text()
FACE = (ROOT / "components/muse/stopwatch_a_face.c").read_text()   # the glue moved there whole in 1.2.26
def body(name):
    m = re.search(r"(?m)^[a-z][^;{]*\b" + name + r"\([^)]*\)\s*\{", FACE)
    if not m: return ""
    i, depth = m.end(), 1
    while depth:
        depth += (FACE[i] == "{") - (FACE[i] == "}"); i += 1
    return FACE[m.end():i]
class T(unittest.TestCase):
    def test_one_glue(self):
        g = body("stopwatch_label_set_colored")
        self.assertTrue(g, "no stopwatch_label_set_colored")
        self.assertIn("stopwatch_color_markup", g)
        self.assertIn("STOPWATCH_COLOR_WARM", g)
        self.assertIn("lv_label_set_recolor", g)
        self.assertIn("MUSE_CAPTION_MAX + STOPWATCH_COLOR_MAX_SPANS * 9", g)  # never truncated
        self.assertEqual((UI + FACE).count("stopwatch_color_markup("), 1)  # one entrance
    def test_review_and_real_reply_both_use_it(self):
        self.assertTrue("stopwatch_label_set_colored(s_review_body, text)" in UI, "review not on glue")
        self.assertTrue(re.search(r"answer >= 0 && !muse_voice_in_call\(\)\)\s*\{\s*"
                                  r"stopwatch_label_set_colored\(lbl, shown\);", UI),
                        "real reply surface not on glue")
    def test_call_captions_stay_plain(self):
        # The non-coloured branch resets the reply label, so warm/recolor
        # from a voice note cannot leak into a live call caption.
        m = re.search(r"stopwatch_label_set_colored\(lbl, shown\);\s*\} else \{(.*?)\n        \}",
                      UI, re.S)
        self.assertTrue(m, "no plain else branch")
        self.assertIn("lv_label_set_recolor(lbl, false)", m.group(1))
        self.assertIn("COLOR_CAPTION", m.group(1))
        self.assertIn("lv_label_set_text(lbl, shown)", m.group(1))
        self.assertTrue("live_caption_tail" in UI)  # streaming path untouched
if __name__ == "__main__": unittest.main(verbosity=2)
