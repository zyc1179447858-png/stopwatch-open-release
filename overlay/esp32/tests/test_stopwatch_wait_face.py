#!/usr/bin/env python3
"""1.2.35: while a reply is awaited the idle_face waits. Runs the production
hatch_reply() and the kept reply against scripted turns."""
import pathlib, re, subprocess, sys, tempfile
M = pathlib.Path(sys.argv[1] if len(sys.argv) > 1 else pathlib.Path(__file__).resolve().parents[1] / "components/muse")
v = (M / "muse_voice.c").read_text()
def fn(s, head):
    i = s.index(head); return s[i:s.index("\n}\n", i) + 3]
def opt(s, a, b): i = s.find(a); return s[i:s.index(b, i) + len(b)] if i >= 0 else ""
C = r'''
#include <stdio.h>
#include <stdlib.h>
#include <stdbool.h>
#include <stdint.h>
#include <stdatomic.h>
#include "host_compat.h"
#define CONFIG_MUSE_BOARD_M5STACK_STOPWATCH 1
#define CONFIG_MUSE_REPLY_NOTIFY 0
#define MUSE_CAPTION_BSS
#define EXT_RAM_BSS_ATTR
#define MUSE_CAPTION_MAX 1024
#define MUSE_AUDIO_CHUNK 320
#define MUSE_AUDIO_RATE 16000
#define REPLY_AUDIO_GAP_US 200000
#define REPLY_COMPLETE_HOLD_MS 30000
#define REPLY_COMPLETE_POLL_MS 10
#define TAG ""
#define ESP_LOGI(...) ((void)0)
#define ESP_LOGW(...) ((void)0)
#define pdMS_TO_TICKS(x) (x)
typedef enum { MUSE_HATCH_EV_NONE, MUSE_HATCH_EV_HEARD, MUSE_HATCH_EV_SENT, MUSE_HATCH_EV_REPLY, MUSE_HATCH_EV_DONE, MUSE_HATCH_EV_ERROR } muse_hatch_ev_t;
enum { MUSE_MODE_IDLE, MUSE_MODE_THINKING, MUSE_MODE_SPEAKING };
enum { MUSE_PTT_DOWN };
static atomic_bool s_reply_waiting;
typedef enum { MUSE_PRESENCE_UNKNOWN, MUSE_PRESENCE_IDLE, MUSE_PRESENCE_BUSY } muse_presence_t;
#define MUSE_PRESENCE_TEXT_MAX 64
static muse_presence_t presence, presence_next;   /* at the send; as soon as it has the note */
static bool muse_state_presence(muse_presence_t *p, char *t, size_t n, uint32_t *v) { (void)t; (void)n; *v = 0; *p = presence; presence = presence_next; return true; }
static bool s_fail_caption, s_fail_away;
static int64_t now; static int mode; static char cap_[2048], opened[64];
static int64_t esp_timer_get_time(void) { return now; }
static void vTaskDelay(int ms) { now += ms * 1000; }
static void muse_wakeword_set_playback(bool b) { (void)b; }
static void muse_state_set_progress(float f) { (void)f; }
static void muse_state_set_level(float f) { (void)f; }
static void muse_state_set_mode(int m) { mode = m; }
static void muse_state_set_caption(const char *f, const char *a, ...) ;
static void muse_state_poke(void) {}
static bool muse_hatch_heard(char *o, size_t n) { (void)o; (void)n; return false; }
static bool rec_turn; static bool muse_hatch_sent_recording(void) { return rec_turn; }
static bool got_event(int e) { (void)e; return false; }
static void muse_hatch_turn_cancel(void) {}
static float muse_audio_level(const int16_t *b, size_t n) { (void)b; (void)n; return 0; }
static void muse_audio_write(const int16_t *b, size_t n) { (void)b; (void)n; now += 20000; }
static void muse_audio_write_end(void) {}
static float muse_turn_progress(size_t p, int *m) { (void)p; *m = 0; return 0; }
static void go_idle(const char *c) { mode = MUSE_MODE_IDLE; (void)c; }
/* The kept reply: an older turn's until this one stores. */
static bool stored;
static bool muse_review_fresh(void) { return stored; }
static bool muse_review_step(int d) { (void)d; snprintf(opened, sizeof opened, "%s", stored ? "new" : "OLD"); return true; }
/* A script: at ms, an event; audio between a and b. */
typedef struct { int ms; muse_hatch_ev_t ev; const char *text, *page; bool store, tap; } step_t;
static const step_t *script; static int at; static const char *page_; static int au_from, au_to;
static void muse_voice_text_dismiss(void);
static bool tapped;
static muse_hatch_ev_t muse_hatch_turn_event(char *o, size_t n)
{
    while (script[at].ms >= 0 && now / 1000 >= script[at].ms) {
        const step_t *s = &script[at++];
        if (s->page) page_ = s->page;
        if (s->store) stored = true;
        if (s->tap) { tapped = true; continue; }
        snprintf(o, n, "%s", s->text ? s->text : "");
        return s->ev;
    }
    return MUSE_HATCH_EV_NONE;
}
static bool muse_hatch_turn_caption(size_t p, char *o, size_t n) { (void)p; if (!page_) return false; snprintf(o, n, "%s", page_); return true; }
static size_t muse_hatch_turn_read(int16_t *b, size_t n, int w) { (void)b; (void)w; now += 20000; int ms = now / 1000; return ms >= au_from && ms < au_to ? n : 0; }
static int bad; static void ok(const char *n, bool v) { printf("%s %s\n", v ? "PASS" : "FAIL", n); bad += !v; }
''' + opt(v, "enum { TEXT_NONE", "TEXT_UP);\n}\n") + r'''
#ifndef OLD
static bool up(void) { return muse_voice_text_up(); }
#else
static bool up(void) { return true; }
static void muse_voice_text_dismiss(void) {}
#endif
/* What is on the glass each 20 ms: one char. w words, r reply, n notice, . idle_face */
static char film[4000], said[64]; static int fl;
#include <stdarg.h>
static void muse_state_set_caption(const char *f, const char *a, ...) { if (strchr(f, '%')) snprintf(cap_, sizeof cap_, f, a); else snprintf(cap_, sizeof cap_, "%s", f); }
#define CAP(...) CAP2(__VA_ARGS__, "")
#define CAP2(f, a, ...) muse_state_set_caption(f, a)
#define muse_state_set_caption(...) CAP(__VA_ARGS__)
static void shoot(void)
{
    if (tapped) { muse_voice_text_dismiss(); tapped = false; }
    if (strstr(cap_, "waiting for Muse") || strstr(cap_, "Delivered")) snprintf(said, sizeof said, "%s", cap_);
    char c = !up() ? '.' : strstr(cap_, "开灯") ? 'w' : strstr(cap_, "working on it") ? 'n' : strstr(cap_, "答") ? 'r' : '.';
    if (fl < 3999 && (!fl || film[fl - 1] != c)) { film[fl++] = c; film[fl] = 0; }
}
#define got_event(e) (shoot(), got_event(e))
''' + opt(v, "#define WORDS_HOLD_US", "\n").split("/*")[0] + "\nstatic char s_words[MUSE_CAPTION_MAX - 8];\n" + fn(v, "static void show_words(") \
  + "static bool s_muse_was_busy;\n" + fn(v, "static const char *sent_caption(void)") + fn(v, "static bool hatch_reply(bool *delivered, const char *opening)\n{") + r'''
static const char *play(const step_t *s, int a, int b, const char *words)
{
    script = s; at = 0; page_ = NULL; au_from = a; au_to = b; now = 0; fl = 0; film[0] = 0; stored = false; opened[0] = 0; tapped = false;
    snprintf(s_words, sizeof s_words, "%s", words);
    bool d; hatch_reply(&d, "Sending voice note"); return film;
}
int main(void)
{
    static const step_t a[] = { {40, MUSE_HATCH_EV_HEARD, "开灯吧", 0, 0, 0}, {60, MUSE_HATCH_EV_SENT, "", 0, 0, 0},
        {5000, MUSE_HATCH_EV_REPLY, "答好", "答好", 1, 0}, {7000, MUSE_HATCH_EV_DONE, "", 0, 0, 0}, {-1, 0, 0, 0, 0, 0} };
    const char *f = play(a, 5200, 6800, "开灯");
    printf("  film %s\n", f);
    ok("words, the idle_face waits, then the reply", !strcmp(f, "w.r")); ok("its own reply stays up", !strcmp(opened, "new"));
    presence = presence_next = MUSE_PRESENCE_BUSY; play(a, 5200, 6800, "开灯");
    ok("Muse busy with something else when it went: said", !strcmp(said, "Delivered, Muse is busy"));
    presence = MUSE_PRESENCE_IDLE; play(a, 5200, 6800, "开灯");
    ok("busy only with this note: not called busy", !strcmp(said, "Note sent, waiting for Muse"));
    presence = presence_next = MUSE_PRESENCE_UNKNOWN; play(a, 5200, 6800, "开灯");
    ok("not known: not called busy", !strcmp(said, "Note sent, waiting for Muse"));
    rec_turn = true;
    static const step_t b[] = { {60, MUSE_HATCH_EV_SENT, "", 0, 0, 0}, {1500, MUSE_HATCH_EV_HEARD, "开灯吧", 0, 0, 0},
        {5000, MUSE_HATCH_EV_REPLY, "答好", "答好", 1, 0}, {7000, MUSE_HATCH_EV_DONE, "", 0, 0, 0}, {-1, 0, 0, 0, 0, 0} };
    f = play(b, 5200, 6800, ""); printf("  film %s\n", f);
    ok("late words never push the waiting idle_face aside", !strcmp(f, ".r"));
    rec_turn = false;
    static const step_t c[] = { {60, MUSE_HATCH_EV_SENT, "", 0, 0, 0}, {4000, MUSE_HATCH_EV_REPLY, "Muse is working on it.", 0, 0, 0},
        {7000, MUSE_HATCH_EV_DONE, "", 0, 0, 0}, {-1, 0, 0, 0, 0, 0} };
    f = play(c, 4200, 6800, "开灯"); printf("  film %s, opened '%s'\n", f, opened);
    ok("the still-working notice leaves the idle_face up", !strcmp(f, "w."));
    ok("the last turn's reply is not brought back", !opened[0]);
    static const step_t e[] = { {60, MUSE_HATCH_EV_SENT, "", 0, 0, 0}, {3000, MUSE_HATCH_EV_REPLY, "答好", "答好", 1, 0},
        {4000, MUSE_HATCH_EV_NONE, 0, 0, 0, 1}, {6000, MUSE_HATCH_EV_DONE, "", 0, 0, 0}, {-1, 0, 0, 0, 0, 0} };
    f = play(e, 3200, 5800, "开灯"); printf("  film %s\n", f);
    ok("a reply tapped away stays away to the end", !strcmp(f, "w.r.") && !opened[0]);
    return bad != 0;
}'''
bad = 0
with tempfile.TemporaryDirectory() as d:
    pathlib.Path(d, "t.c").write_text(C)
    old = [] if "TEXT_DISMISSED" in v else ["-DOLD"]
    b = subprocess.run(["cc", "-std=gnu11", "-Wall", "-Wextra", "-Wno-unused-function", "-Wno-unused-variable", "-Wno-unused-value", "-Wno-empty-body", "-fsanitize=address,undefined", *old,
                        "-I", str(pathlib.Path(__file__).parent), f"{d}/t.c", "-o", f"{d}/t"], capture_output=True, text=True)
    if b.returncode: print("FAIL compiles\n", b.stderr[:3000]); bad = 1
    else:
        r = subprocess.run([f"{d}/t"], capture_output=True, text=True, timeout=30); print(r.stdout, r.stderr[:800]); bad = r.returncode != 0
ui, rev, chat, core = ((M / f).read_text() for f in ("muse_ui.c", "muse_review.c", "muse_chat_session.cpp", "stopwatch_idle_core.c"))
cap = fn(chat, 'extern "C" bool muse_hatch_turn_caption(')
for n, good in (("the big card only for this turn's reply", "bool fresh = muse_review_fresh();" in ui and "fresh && stopwatch_a_show(&s_reply_a)" in ui),
                ("a text page needs words, in any language", "(muse_voice_in_call() || muse_voice_text_up())" in ui),
                ("the notice is never the reply's page", '"local-notice"' in cap and cap.index('"local-notice"') < cap.index("reply_message_at(played)")),
                ("fresh means the newest turn", "s_turn == s_next_turn" in rev),
                ("the notice is said in Chinese", '"Still thinking", "还在想' in core)):
    print("PASS" if good else "FAIL", n); bad |= not good
sys.exit(bad)
