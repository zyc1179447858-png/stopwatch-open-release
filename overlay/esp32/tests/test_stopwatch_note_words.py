#!/usr/bin/env python3
"""1.2.33: the words the server heard in a recording, the ring while talking,
the face without its track, and a home gateway that doesn't answer."""
import pathlib, re, subprocess, sys, tempfile
M = pathlib.Path(__file__).resolve().parents[1] / "components/muse"
s = (M / "muse_chat_session.cpp").read_text()
def cut(a, b): i = s.find(a); return s[i:s.index(b, i)] if i >= 0 else ""
C = r"""
#include <cstdio>
#include <cstring>
#include <cstdint>
#include "host_compat.h"
#include "stopwatch_note_words.h"
#define ESP_LOGI(...) ((void)0)
#define taskENTER_CRITICAL(x) ((void)0)
#define taskEXIT_CRITICAL(x) ((void)0)
#define EXT_RAM_BSS_ATTR
enum { MUSE_HATCH_EV_HEARD };
static struct { bool acked, row_heard; uint32_t gen; char user_ids[2][80], row_id[80]; } s_turn;
#define SW_STT_TEXT 384
static char s_heard[SW_STT_TEXT]; static uint32_t s_heard_gen; static int heard; static bool recording = true;
static void emit(int, const char *) { heard++; }
static bool muse_hatch_sent_recording(void) { return recording; }
static bool is_user_id(const char *id) { return !strcmp(id, s_turn.user_ids[0]) || !strcmp(id, s_turn.user_ids[1]); }
""" + cut("/* ---- The recording's words", "/* ---- end of the recording's words") + r"""
static int bad; static void ok(const char *n, bool v) { printf("%s %s\n", v ? "PASS" : "FAIL", n); bad += !v; }
static void fresh(bool acked) { memset(&s_turn, 0, sizeof(s_turn)); s_turn.gen = 7; s_turn.acked = acked; if (acked) strcpy(s_turn.user_ids[0], "note"); heard = 0; s_heard[0] = 0; recording = true; }
int main() {
    char o[64];
    ok("words before the file", sw_note_words("开灯 StopWatch\n[file:audio/wav x]", o, sizeof o) && !strcmp(o, "开灯 StopWatch"));
    ok("no words yet", !sw_note_words("[Voice note]\n[file:a]", o, sizeof o) && !sw_note_words("[file:audio/wav x]", o, sizeof o) && !sw_note_words("", o, sizeof o) && !sw_note_words(nullptr, o, sizeof o) && !sw_note_words(" \n[file:a]", o, sizeof o));
    char small[6]; ok("cut between characters", sw_note_words("开灯吧", small, sizeof small) && !strcmp(small, "开"));
    fresh(true); note_row("note", "[Voice note]\n[file:a]"); ok("a placeholder shows nothing", !heard);
    note_row("note", "你好\n[file:a]"); ok("the update shows", heard == 1 && !strcmp(s_heard, "你好") && s_heard_gen == 7);
    note_row("note", "你好\n[file:a]"); ok("once", heard == 1);
    fresh(true); note_row("phone", "别的话"); ok("another message isn't ours", !heard && !s_heard[0]);
    fresh(false); note_row("note", "你好\n[file:a]"); ok("waits for the ack", !heard);
    strcpy(s_turn.user_ids[0], "note"); s_turn.acked = true; note_row_show(); ok("then shows", heard == 1 && !strcmp(s_heard, "你好"));
    fresh(true); recording = false; note_row("note", "打的字"); ok("typed words aren't repeated", !heard);
    return bad != 0; }"""
bad = 0
with tempfile.TemporaryDirectory() as d:
    pathlib.Path(d, "t.cpp").write_text(C)
    b = subprocess.run(["c++", "-std=gnu++17", "-Wall", "-Wextra", "-Werror", "-fsanitize=address,undefined", "-I", str(M), "-I", str(pathlib.Path(__file__).parent), f"{d}/t.cpp", "-o", f"{d}/t"], capture_output=True, text=True)
    if b.returncode: print("FAIL compiles\n", b.stderr[:1500]); bad = 1
    else:
        r = subprocess.run([f"{d}/t"], capture_output=True, text=True); print(r.stdout, r.stderr[:800]); bad = r.returncode != 0
ev = cut("static void on_event(cJSON *line)", "\n}\n"); ack = cut("static void on_chat_ack(", "cJSON_Delete(root);")
ui, deco, ha, voice, core = ((M / f).read_text() for f in ("muse_ui.c", "stopwatch_deco.c", "stopwatch_ha.c", "muse_voice.c", "stopwatch_idle_core.c"))
flush = ui[ui.index("static void on_flush_start("):]; flush = flush[:flush.index("\n}\n")]
for n, ok in (("the row is read before the order filter drops it", 0 < ev.find('"message.user"') < ev.find('GetObjectItem(line, "seq")')),
              ("the ack settles an early row", ack.find("s_turn.acked = true") < ack.find("note_row_show()")),
              ("no words are logged", not re.search(r'ESP_LOG\w\([^;]*(row_words|s_heard\b)', s.replace("strlen(s_row_words)", ""))),
              ("no red ring while holding to talk", "ring = muse_mic_ring_on() && muse_voice_in_call();" in flush),
              ("the face keeps only the amber ring", "s_track" not in deco and "s_done = ring(face, 3" in deco),
              ("a silent gateway is named", 'st <= 0 ? "Lights gateway silent" : "Not home"' in ha and '"Lights gateway silent"' in core)):
    print("PASS" if ok else "FAIL", n); bad |= not ok
sys.exit(bad)
