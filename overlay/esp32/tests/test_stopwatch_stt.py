#!/usr/bin/env python3
"""Hold to talk as words: the shipped stopwatch_stt_core.h and the shipped
record_words() against a fake service (ASan), and how they are wired."""
import os, pathlib, re, subprocess, sys, tempfile
E = pathlib.Path(os.environ.get("SW_ROOT", pathlib.Path(__file__).resolve().parents[1])); M = E / "components/muse"
fails = []
def ck(name, ok):
    print(("PASS " if ok else "FAIL ") + name)
    if not ok: fails.append(name)
def fn(src, sig):
    i = src.index(sig); i = src.index("{", i + len(sig) - 1); k, n = i + 1, 1
    while n: n += (src[k] == "{") - (src[k] == "}"); k += 1
    return src[i:k]
s, v, t = (M / "muse_chat_session.cpp").read_text(), (M / "muse_voice.c").read_text(), (M / "stopwatch_stt.c").read_text()
core, prov = (M / "stopwatch_stt_core.h").read_text(), (M / "stopwatch_prov.c").read_text()
C = r"""
#include <atomic>
#include <cstdio>
#include <cstdlib>
#include <cstdint>
#include <cstring>
#include <string>
#include "stopwatch_stt_core.h"
static int bad; static void ok(const char *n, bool v) { printf("%s %s\n", v ? "PASS" : "FAIL", n); bad += !v; }
#define MIC_RATE 16000
#define NOTE_MAX_BYTES (MIC_RATE * 2 * 20)
#define NOTE_PART_BYTES 6144
#define TAG ""
#define ESP_LOGI(...) ((void)0)
#define SW_PROX_OWNER_WAIT_MS 6000
enum { MUSE_PASS_WHY_TALK = 2 }; static bool near_ = true; static int locks; static bool stopwatch_proximity_owner_near() { return near_; } static void stopwatch_proximity_owner_unproven(int) { locks++; }
enum { P_IDLE, P_LISTEN, P_WAIT_REPLY, P_WAIT_MAC };
static std::atomic<uint32_t> s_mac_gen; static std::string macs; static bool mac_ok = true; static bool stopwatch_mac_send(const char *w) { macs = w; return mac_ok; } enum { M_RELEASE, M_SENT };
static struct { uint32_t gen; int phase; uint8_t *note; size_t note_len, pcm_bytes; int64_t released_us; bool end_requested, words; } s_turn;
static int s_in; static std::string mic, up, chat, failed, shown; static int chats, ends, cancels; static int64_t clk;
static size_t room; static sw_stt_state_t state; static std::string words; static bool news;
static int64_t now_us() { return clk; } static void mark(int) {}
static size_t xStreamBufferReceive(int, uint8_t *o, size_t n, int) { if (n > mic.size()) n = mic.size(); memcpy(o, mic.data(), n); mic.erase(0, n); return n; }
static size_t stopwatch_stt_audio(const uint8_t *p, size_t n) { if (n > room) n = room; n &= ~(size_t)1; up.append((const char *)p, n); room -= n; return n; }
static void stopwatch_stt_finish() { ends++; } static void stopwatch_stt_cancel() { cancels++; }
static sw_stt_state_t stopwatch_stt_poll(char *o, size_t, bool *f) { *f = news; news = false; strcpy(o, words.c_str()); return state; }
static void show_heard(const char *h) { shown = h; }
static void turn_fail(const char *w) { failed = w; s_turn.phase = P_IDLE; }
static void send_chat(const char *w, const char *, bool) { chat = w; chats++; s_turn.phase = P_WAIT_REPLY; }
#ifndef EXT_RAM_BSS_ATTR
#define EXT_RAM_BSS_ATTR
#endif
static int stopwatch_owner_proven(void) """ + fn(s, "static int stopwatch_owner_proven(void)\n{") + r"""
static void record_words(void) """ + fn(s, "static void record_words(void)\n{") + r"""
static void press() { static uint32_t g; uint8_t *n = s_turn.note; s_turn = {}; s_turn.gen = ++g; s_turn.note = n; s_turn.phase = P_LISTEN; s_turn.words = true; mic.clear(); up.clear(); chat.clear(); failed.clear(); shown.clear(); words.clear(); chats = ends = cancels = 0; state = SW_STT_LISTENING; news = false; room = 1 << 30; clk = 1; }
static std::string pcm(size_t n) { std::string r(n, 0); for (size_t i = 0; i < n; i++) r[i] = (char)(i * 31 + (i >> 8)); return r; }
int main() {
    s_turn.note = (uint8_t *)malloc(NOTE_PART_BYTES);
    char o[SW_STT_SAID], show[SW_STT_TEXT];
    /* messages, as the service writes them */
    ok("partial", sw_stt_line(R"({"type":"Results","is_final":false,"speech_final":false,"channel":{"alternatives":[{"transcript":"帮我看一下","confidence":0.9,"words":[{"word":"x"}]}]}})", o, sizeof o) == SW_STT_LINE_PARTIAL && !strcmp(o, "帮我看一下"));
    ok("final", sw_stt_line(R"({"type":"Results","is_final":true,"channel":{"alternatives":[{"transcript":"a \"b\" \\ 开灯 😀"}]}})", o, sizeof o) == SW_STT_LINE_FINAL && !strcmp(o, "a \"b\" \\ 开灯 😀"));
    ok("speech can't pass for a key", sw_stt_line(R"({"type":"Results","is_final":false,"channel":{"alternatives":[{"transcript":"\"is_final\":true \"type\":\"Metadata\""}]}})", o, sizeof o) == SW_STT_LINE_PARTIAL);
    ok("end", sw_stt_line(R"({"type":"Metadata","request_id":"1"})", o, sizeof o) == SW_STT_LINE_END);
    ok("others", sw_stt_line(R"({"type":"SpeechStarted"})", o, sizeof o) == SW_STT_LINE_OTHER && sw_stt_line("", o, sizeof o) == SW_STT_LINE_OTHER);
    const char *broken[] = { R"({"type":"Results","channel":{"alternatives":[{"transcript":"abc)", R"({"type":"Results","transcript":"\u12)", R"({"type":"Results","transcript":"\ud83d")", R"({"type":"Results","transcript":"\udc00"})", R"({"type":"Results","transcript":"\)" };
    bool none = true; for (auto b : broken) none &= sw_stt_line(b, o, sizeof o) == SW_STT_LINE_OTHER && !o[0]; ok("broken text is not words", none);
    char tiny[8]; ok("too long is not words", sw_stt_line(R"({"type":"Results","transcript":"123456789"})", tiny, sizeof tiny) == SW_STT_LINE_OTHER);
    /* words */
    static sw_stt_words_t w; auto clear = [&] { memset(&w, 0, sizeof w); };
    clear(); ok("nothing is not whole", !sw_stt_whole(&w));
    sw_stt_hear(&w, false, "明天", show, sizeof show); ok("a partial shows, is not whole", !strcmp(show, "明天") && !sw_stt_whole(&w));
    sw_stt_hear(&w, true, "明天下午?", show, sizeof show); sw_stt_hear(&w, false, "去", show, sizeof show); ok("finished words stay", !strcmp(show, "明天下午?去") && !sw_stt_whole(&w));
    sw_stt_hear(&w, true, "去吗", show, sizeof show); ok("whole", sw_stt_whole(&w) && !strcmp(w.said, "明天下午?去吗"));
    sw_stt_hear(&w, false, "", show, sizeof show); ok("a pause keeps it whole", sw_stt_whole(&w) && !strcmp(show, "明天下午?去吗"));
    clear(); sw_stt_hear(&w, true, "turn it", show, sizeof show); sw_stt_hear(&w, true, "off", show, sizeof show); ok("words get their space", !strcmp(w.said, "turn it off"));
    clear(); sw_stt_hear(&w, true, " . ,", show, sizeof show); ok("punctuation is not words", !sw_stt_whole(&w));
    clear(); for (int i = 0; i < 900; i++) sw_stt_hear(&w, true, "灯开", show, sizeof show); ok("more than fits is never passed off as all", w.cut && !sw_stt_whole(&w) && strlen(show) < sizeof show && ((unsigned char)*show & 0xC0) != 0x80);
    clear(); std::string big(5000, 'a'); sw_stt_hear(&w, true, big.c_str(), show, sizeof show); ok("an oversized line", w.cut);
    auto tidy = [](const char *in) { static char b[256]; sw_stt_tidy(in, b, sizeof b); return std::string(b); };
    ok("punctuation", tidy("今天天气怎么样?出门要不要带伞?") == "今天天气怎么样？出门要不要带伞？" && tidy("帮我看一下 StopWatch的电量,让 Claude查一下,") == "帮我看一下 StopWatch的电量，让 Claude查一下");
    ok("numbers and English keep theirs", tidy("调到3.5, ok? yes.") == "调到3.5, ok? yes." && tidy("好.") == "好。" && tidy("  hi, ") == "hi");
    char t8[8]; sw_stt_tidy("灯灯灯灯灯", t8, sizeof t8); ok("tidy stays inside", strlen(t8) < 8);
    /* sound */
    sw_stt_ring_t r = {(uint8_t *)malloc(SW_STT_RING), 0, 0}; uint8_t c[SW_STT_CHUNK]; std::string in = pcm(SW_STT_RING * 3), got; size_t at = 0; bool whole = true;
    for (int i = 0; at < in.size(); i++) {
        size_t n = in.size() - at < 5000 ? in.size() - at : 5000;
        at += sw_stt_ring_put(&r, (const uint8_t *)in.data() + at, n);
        if (i % 3 && r.count < SW_STT_RING - 5000) continue;   /* the socket stalls now and then */
        for (int k = 0; k < 9 && (n = sw_stt_ring_take(&r, false, c)); k++) { whole &= n == SW_STT_CHUNK; got.append((char *)c, n); }
    }
    for (size_t n; (n = sw_stt_ring_take(&r, true, c));) got.append((char *)c, n);
    ok("sound in order, whole chunks, the rest at the end", got == in && whole && !r.count);
    r.head = r.count = 0; ok("a full ring takes no more", sw_stt_ring_put(&r, (const uint8_t *)in.data(), in.size()) == SW_STT_RING && !sw_stt_ring_put(&r, c, 2));
    ok("keys", sw_stt_key_ok("0123456789abcdef0123456789abcdef01234567") && !sw_stt_key_ok("short") && !sw_stt_key_ok("0123456789abcdef0123\r\nX: y") && !sw_stt_key_ok(nullptr));
    /* the turn */
    std::string talk = pcm(64000);
    press(); mic = talk; words = "开灯"; news = true; record_words(); ok("words show while the key is down", shown == "开灯" && up == talk && !chats && !ends);
    s_turn.end_requested = true; record_words(); ok("the end goes once", ends == 1 && !chats); record_words(); ok("still once", ends == 1);
    state = SW_STT_DONE; words = "开灯 StopWatch"; record_words(); ok("one message, the words", chats == 1 && chat == "开灯 StopWatch" && failed.empty());
    /* (1.2.39) nobody trusted near */
    auto said = [&] { press(); mic = talk; s_turn.end_requested = true; state = SW_STT_DONE; words = "付款"; record_words(); };
    near_ = false; said(); ok("not near: held, not sent", !chats && failed.empty() && !locks && !cancels);
    clk += 5900000; record_words(); ok("still looking", !chats && failed.empty());
    near_ = true; record_words(); ok("seen in time: sent once", chats == 1 && chat == "付款" && !locks);
    near_ = false; said(); clk += 6000000; record_words(); ok("never seen: not sent, locked", !chats && failed == "Not sent, unlock first" && locks == 1);
    said(); clk += 1000; record_words(); ok("the next turn looks afresh", !chats && failed.empty() && locks == 1);
    near_ = true; locks = 0; state = SW_STT_LISTENING;
    said(); s_mac_gen = 0; press(); s_mac_gen = s_turn.gen; mic = talk; s_turn.end_requested = true; state = SW_STT_DONE; words = "给 Claude"; record_words(); ok("(1.2.39) for the Mac: there, never to Muse", macs == "给 Claude" && !chats && s_turn.phase == P_WAIT_MAC && failed.empty());
    macs.clear(); near_ = false; press(); s_mac_gen = s_turn.gen; mic = talk; s_turn.end_requested = true; state = SW_STT_DONE; words = "x"; record_words(); clk += 6000000; record_words(); ok("not near: not to the Mac either", macs.empty() && !chats && locks == 1); near_ = true; locks = 0;
    said(); ok("the next one is Muse's again", chats == 1 && macs.empty()); state = SW_STT_LISTENING;
    press(); room = 10000; mic = talk; record_words(); record_words(); s_turn.end_requested = true; record_words(); ok("slow connection: not ended early", !ends && up.size() == 10000);
    room = 1 << 30; record_words(); ok("then every byte, then the end", up == talk && ends == 1);
    clk += SW_STT_LAST_US; record_words(); ok("waits", failed.empty()); clk += 10; record_words(); ok("not forever, and nothing goes", failed == "Not written down, not sent" && !chats);
    press(); mic = talk; state = SW_STT_FAILED; words = "Speech key refused"; record_words(); ok("a failure says why, nothing goes", failed == "Speech key refused" && !chats);
    press(); mic = talk; s_turn.end_requested = true; state = SW_STT_DONE; record_words(); ok("silence: nothing goes", failed == "DIDN'T CATCH THAT" && !chats);
    press(); mic = pcm(6000); s_turn.end_requested = true; record_words(); ok("a tap: nothing goes", failed == "DIDN'T CATCH THAT" && !ends && !chats);
    press(); for (int i = 0; i < 30; i++) { mic += talk; record_words(); } ok("stops at the cap", s_turn.pcm_bytes == NOTE_MAX_BYTES && ends == 1);
    free(r.buf); free(s_turn.note); return bad != 0; }"""
with tempfile.TemporaryDirectory() as d:
    pathlib.Path(d, "t.cpp").write_text(C)
    b = subprocess.run(["c++", "-std=gnu++17", "-Wall", "-Wextra", "-Werror", "-Wno-unused-function", "-fsanitize=address,undefined", "-I", str(M), f"{d}/t.cpp", "-o", f"{d}/t"], capture_output=True, text=True)
    if b.returncode: print(b.stderr[:2500]); ck("compiles", False)
    else:
        r = subprocess.run([f"{d}/t"], capture_output=True, text=True, timeout=30); print(r.stdout, r.stderr[:1500]); ck("rules", r.returncode == 0)
logs = lambda src: re.findall(r"ESP_LOG\w\((?:[^;\"]|\"[^\"]*\")*;", src)
sends = re.findall(r"esp_transport_ws_send_raw\(ws, [^,]+, ([^,]+), ", t)
ck("only its own memory is sent: the transport writes over what it sends (1.2.35 crashed on a literal)",
   len(sends) == 2 and all(x in ("(char *)chunk", "bye") for x in sends) and "char bye[] = SW_STT_END;" in t)
ck("never training data", "mip_opt_out=true" in core)
ck("the log never has the key, the request or the words", not any(re.search(r"\b(s_key|auth|line|text|s_show|said)\b", re.sub(r'"[^"]*"', "", l)) for l in logs(t)) and 'esp_log_level_set("transport_ws", ESP_LOG_NONE)' in fn(t, "void stopwatch_stt_init(void)\n{"))
rw = fn(s, "static void record_words(void)\n{")
ck("the turn logs a length, not the words", all("said" not in re.sub(r'"[^"]*"|strlen\(said\)', "", l) for l in logs(rw)))
ck("the certificate is checked, the host is built in", "esp_transport_ssl_crt_bundle_attach" in t and "SW_STT_HOST, 443" in t and "skip_common" not in t)
tb = fn(s, "static void turn_begin(uint32_t gen, bool probe = false)\n{")
ck("with words, no recording is opened", tb.index("if (s_turn.words)") < tb.index("open_note()") and "return;" in tb[tb.index("if (s_turn.words)"):tb.index("open_note()")])
ck("record_note is not reached", "if (s_turn.words) record_words(); else" in s)
ck("cancelled with its turn", "if (s_turn.words) stopwatch_stt_cancel();" in fn(s, "static void turn_reset_streams(void)\n{"))
ck("sent from one place", rw.count("send_chat(") == 1 and "send_words" not in s)
f = fn(v, "static bool finish_note(void)\n{")
ck("a failure is never saved to send again", f.index("if (s_as_words)") < f.index("hold_rec(") and "drop_rec();" in f[f.index("if (s_as_words)"):])
c = fn(v, "static bool can_record(void)\n{")
ck("out of reach: says so, records nothing", c.index("s_as_words && !ready") < c.index("heap_caps_malloc"))
p = fn(prov, "static void stt_line(char *rest)\n{")
ck("the key needs an open watch", "write_allowed()" in p and "!muse_passcode_locked()" in p and "reply(rest" not in p)
ck("nothing left of the trials", not re.search(r"words_mode|SW_CALL_ID|sw_live|voice\.words", s + v + (M / "muse_input.c").read_text() + (M / "muse_voice_call.cpp").read_text()))
for en in ("Not written down, not sent", "Speech key refused", "Speech credit used up"): ck(f"in Chinese: {en}", f'"{en}", "' in (M / "stopwatch_idle_core.c").read_text())
print(f"fails={len(fails)}"); sys.exit(bool(fails))
