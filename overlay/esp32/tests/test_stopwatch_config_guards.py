# Local StopWatch config matrix (audit B-Required-2/3): the local key map is
# the StopWatch's alone, not the family's, and does not silently change
# meaning when realtime voice is off. Production talk_input() /
# dedicated_buttons() / muse_voice_ptt_enabled() bodies, host fakes, three
# macro configurations. The Settings-row check is STATIC (labelled as such):
# compiling muse_settings_ui.c on the host is not a thing this tree does.
import re
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from test_stopwatch_key_guards import PRELUDE, INTENT, function, MUSE

EXTRA = r'''
static bool f_voice_notes;
static bool muse_settings_voice_notes(void){ return f_voice_notes; }
'''
MAIN = r'''
int main(void){
#if EXPECT_LOCAL
    reset(); f_face=false; talk_input(MUSE_BTN_TALK_PRESS);
    CHECK("local: blue talks from Settings too", n_down==1);
    talk_input(MUSE_BTN_TALK_RELEASE);
    reset(); now_us=2000000; dedicated_buttons(MUSE_BTN_SPEAKER_PRESS);
    now_us+=200000; dedicated_buttons(MUSE_BTN_SPEAKER_RELEASE); POLL(400);
    CHECK("local: left tap is lights, never speaker", n_lights==1 && n_speaker==0);
    f_voice_notes=false;
    CHECK("local: ptt_enabled false (hold_gate decides)", !muse_voice_ptt_enabled());
    f_voice_notes=true;
    CHECK("local: ptt_enabled false whatever the old setting says", !muse_voice_ptt_enabled());
#else
    reset(); f_face=false; talk_input(MUSE_BTN_TALK_PRESS);
    CHECK("TriviaPOD: official talk press (no local page guard)", n_down==1);
    talk_input(MUSE_BTN_TALK_RELEASE);
    reset(); now_us=2000000; dedicated_buttons(MUSE_BTN_SPEAKER_PRESS);
    CHECK("TriviaPOD: left is the official speaker key, no HA link needed",
          n_speaker==1 && n_lights==0);
    f_voice_notes=false;
    CHECK("TriviaPOD: official ptt_enabled = !voice_notes", muse_voice_ptt_enabled());
    f_voice_notes=true;
    CHECK("TriviaPOD: voice notes on -> ptt off", !muse_voice_ptt_enabled());
#endif
    printf("RESULT %d/%d %s\n", checks-failures, checks, failures?"FAIL":"PASS");
    return failures ? 1 : 0;
}
'''
SW = ("#define CONFIG_MUSE_BOARD_M5STACK_STOPWATCH_FAMILY 1\n"
      "#define CONFIG_MUSE_BOARD_M5STACK_STOPWATCH 1\n")
VARIANTS = {
    "stopwatch+realtime": SW + "#define CONFIG_MUSE_REALTIME_VOICE 1\n#define EXPECT_LOCAL 1\n",
    "stopwatch, realtime OFF": SW + "#define EXPECT_LOCAL 1\n",
    "triviapod+realtime": ("#define CONFIG_MUSE_BOARD_M5STACK_STOPWATCH_FAMILY 1\n"
                           "#define CONFIG_MUSE_REALTIME_VOICE 1\n#define EXPECT_LOCAL 0\n"),
}


def ptt_function(src):
    m = re.search(r"bool muse_voice_ptt_enabled\(void\)\n\{", src)
    brace = src.index("{", m.start()); depth, end = 1, brace + 1
    while depth:
        depth += (src[end] == "{") - (src[end] == "}"); end += 1
    return src[m.start():end]


class ConfigGuards(unittest.TestCase):
    def test_matrix(self):
        inp = (MUSE / "muse_input.c").read_text()
        voice = (MUSE / "muse_voice.c").read_text()
        keys = (MUSE / "stopwatch_keys.h").read_text()
        for name, macros in VARIANTS.items():
            with self.subTest(name=name), tempfile.TemporaryDirectory() as d:
                code = (macros + PRELUDE + EXTRA + keys + INTENT + function(inp, "talk_input")
                        + "\nstatic void talk_button(unsigned ev){ talk_input(ev); }\n"
                        + function(inp, "stopwatch_left_go") + function(inp, "dedicated_buttons") + ptt_function(voice) + MAIN)
                c, exe = Path(d) / "t.c", Path(d) / "t"; c.write_text(code)
                b = subprocess.run(["cc", "-std=c11", "-Wall", "-Wextra",
                                    "-Wno-unused-parameter", "-Wno-unused-function",
                                    "-Wno-unused-variable",
                                    "-fsanitize=address,undefined", str(c), "-o", str(exe)],
                                   capture_output=True, text=True)
                self.assertEqual(b.returncode, 0, name + "\n" + b.stderr)
                r = subprocess.run([str(exe)], capture_output=True, text=True)
                print(name); print(r.stdout)
                self.assertEqual(r.returncode, 0, name + "\n" + r.stdout)

    def test_voice_notes_row_not_on_stopwatch_static(self):
        ui = (MUSE / "muse_settings_ui.c").read_text()
        for m in re.finditer(r"#if ([^\n]*)\n(?:[^\n]*\n){0,2}?[^\n]*"
                             r"(?:s_notes_sw|on_notes_sw)[^\n]*\n", ui):
            self.assertIn("!CONFIG_MUSE_BOARD_M5STACK_STOPWATCH", m.group(1),
                          "Voice notes switch must not build on the StopWatch: " + m.group(0))
        self.assertIn('"Voice notes"', ui)   # TriviaPOD keeps its official row

    def test_triviapod_voice_paths_official_static(self):
        v = (MUSE / "muse_voice.c").read_text()
        self.assertEqual(v.count("!(CONFIG_MUSE_BOARD_M5STACK_STOPWATCH_FAMILY && "
                                 "!CONFIG_MUSE_BOARD_M5STACK_STOPWATCH)"), 2,
                         "tap-to-call: StopWatch in, TriviaPOD official exclusion")
        self.assertIn("run_call(true, wake ? s_pre_fill : 0)", v,
                      "official PTT call restored (StopWatch cannot reach it)")

    def test_ha_source_matches_left_key_guard_static(self):
        cmake = (MUSE / "CMakeLists.txt").read_text()
        self.assertRegex(cmake, r"if\(CONFIG_MUSE_BOARD_M5STACK_STOPWATCH\)\n"
                                r"[^\n]*stopwatch_ha\.c")


if __name__ == "__main__":
    unittest.main(verbosity=2)
