#!/usr/bin/env python3
"""Replies read aloud: the shipped stopwatch_speak.c against a fake service and
fake FreeRTOS (threads, TSan-free ASan), the shipped speak_start()/speak_pump(),
and how they are wired."""
import json, pathlib, re, subprocess, sys, tempfile
E = pathlib.Path(__file__).resolve().parents[1]; M = E / "components/muse"; fails = []
def ck(n, ok):
    print(("PASS " if ok else "FAIL ") + n)
    if not ok: fails.append(n)
def fn(src, sig):
    i = src.index(sig); i = src.index("{", i + len(sig) - 1); k, n = i + 1, 1
    while n: n += (src[k] == "{") - (src[k] == "}"); k += 1
    return src[i:k]
cpp, ui, st, spk = ((M / f).read_text() for f in ("muse_chat_session.cpp", "muse_ui.c", "muse_settings_ui.c", "stopwatch_speak.c"))
FAKE = r'''
#pragma once
#include <pthread.h>
#include <stdbool.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <unistd.h>
#define ESP_OK 0
typedef int esp_err_t; typedef int BaseType_t; typedef void *QueueHandle_t; typedef unsigned TickType_t;
#define ESP_LOGI(t, ...) ((void)(t), printf("log "), printf(__VA_ARGS__), puts(""))
#define ESP_LOGW ESP_LOGI
#define MALLOC_CAP_SPIRAM 0
#define MALLOC_CAP_8BIT 0
#define heap_caps_malloc(n, c) malloc(n)
#define portMAX_DELAY 0
#define pdTRUE 1
#define pdPASS 1
#define tskNO_AFFINITY 0
#define pdMS_TO_TICKS(x) (x)
#define vTaskDelay(x) usleep((x) * 20)
typedef pthread_mutex_t *SemaphoreHandle_t; typedef struct { pthread_t t; } *TaskHandle_t;
static inline SemaphoreHandle_t xSemaphoreCreateMutex(void) { SemaphoreHandle_t m = malloc(sizeof *m); pthread_mutex_init(m, 0); return m; }
#define xSemaphoreTake(m, w) pthread_mutex_lock(m)
#define xSemaphoreGive(m) pthread_mutex_unlock(m)
typedef struct { void (*f)(void *); } start_t; static void *run(void *a) { ((start_t *)a)->f(0); return 0; }
static inline int xTaskCreatePinnedToCoreWithCaps(void (*f)(void *), const char *n, int s, void *a, int p, TaskHandle_t *h, int c, int k) { (void)n; (void)s; (void)a; (void)p; (void)c; (void)k; *h = malloc(sizeof **h); start_t *st = malloc(sizeof *st); st->f = f; return !pthread_create(&(*h)->t, 0, run, st); }
#define ulTaskNotifyTake(a, b) usleep(200)
#define xTaskNotifyGive(t) ((void)(t))
static inline int64_t esp_timer_get_time(void) { return 0; }
typedef int nvs_handle_t; enum { NVS_READONLY, NVS_READWRITE }; extern int nv; extern bool nv_bad;
static inline int nvs_open(const char *n, int m, int *h) { (void)n; *h = 0; return m == NVS_READONLY ? nv < 0 : 0; }
static inline int nvs_get_u8(int h, const char *k, uint8_t *v) { (void)h; (void)k; *v = (uint8_t)nv; return 0; }
static inline int nvs_set_u8(int h, const char *k, uint8_t v) { (void)h; (void)k; if (nv_bad) return 1; nv = v; return 0; }
#define nvs_commit(h) 0
#define nvs_close(h) ((void)(h))
extern bool locked, call, speaker, key; extern int vol;
typedef struct { const char *url; int method, timeout_ms; bool disable_auto_redirect; int (*crt_bundle_attach)(void *); int buffer_size, buffer_size_tx; } esp_http_client_config_t;
#define HTTP_METHOD_POST 1
static inline int esp_crt_bundle_attach(void *c) { (void)c; return 0; }
typedef struct cl *esp_http_client_handle_t;
esp_http_client_handle_t esp_http_client_init(const esp_http_client_config_t *); int esp_http_client_set_header(esp_http_client_handle_t, const char *, const char *);
int esp_http_client_open(esp_http_client_handle_t, int); int esp_http_client_write(esp_http_client_handle_t, const char *, int); long long esp_http_client_fetch_headers(esp_http_client_handle_t);
int esp_http_client_get_status_code(esp_http_client_handle_t); int esp_http_client_read(esp_http_client_handle_t, char *, int); bool esp_http_client_is_complete_data_received(esp_http_client_handle_t); int esp_http_client_cleanup(esp_http_client_handle_t);
'''
HDRS = "esp_crt_bundle.h esp_heap_caps.h esp_http_client.h esp_log.h esp_timer.h freertos/FreeRTOS.h freertos/idf_additions.h freertos/queue.h freertos/semphr.h freertos/task.h esp_err.h sdkconfig.h nvs.h".split()
MAIN = r'''
#include "fake.h"
#include <time.h>
#include "stopwatch_speak.h"
int nv = -1; bool nv_bad, locked, call, speaker = true, key = true; int vol = 60; static time_t clk;
time_t time(time_t *t) { if (t) *t = clk; return clk; }
bool stopwatch_ai_on(void) { return false; } bool stopwatch_stt_ready(void) { return key; } bool stopwatch_stt_auth(char *o, size_t n) { snprintf(o, n, "Token SECRETKEY"); return key; }
bool muse_passcode_locked(void) { return locked; } bool muse_voice_in_call(void) { return call; } bool muse_settings_speaker_on(void) { return speaker; } int muse_settings_volume(void) { return vol; }
struct cl { int left; bool complete; }; static int status = 200, size = 5000, breaks, asks, want_len, got_len, opens; static bool authed; static char body[20000];
esp_http_client_handle_t esp_http_client_init(const esp_http_client_config_t *c) { if (!strstr(c->url, "https://api.deepgram.com/v2/speak") || !strstr(c->url, "mip_opt_out=true") || !c->crt_bundle_attach) abort(); asks++; return calloc(1, sizeof(struct cl)); }
int esp_http_client_set_header(esp_http_client_handle_t c, const char *k, const char *v) { (void)c; if (!strcmp(k, "Authorization")) authed = !strcmp(v, "Token SECRETKEY"); return 0; }
int esp_http_client_open(esp_http_client_handle_t c, int n) { opens++; want_len = n; got_len = 0; c->left = size; return 0; }
int esp_http_client_write(esp_http_client_handle_t c, const char *p, int n) { (void)c; if (n > 1000) n = 1000; memcpy(body + got_len, p, n); got_len += n; body[got_len] = 0; return n; }
long long esp_http_client_fetch_headers(esp_http_client_handle_t c) { (void)c; if (got_len != want_len) abort(); printf("body %s\n", body); return 0; }
int esp_http_client_get_status_code(esp_http_client_handle_t c) { (void)c; return status; }
int esp_http_client_read(esp_http_client_handle_t c, char *o, int n) { if (breaks && c->left <= size - breaks) return -1; if (n > c->left) n = c->left; for (int i = 0; i < n; i++) o[i] = (char)((size - c->left + i) % 251); c->left -= n; return n; }
bool esp_http_client_is_complete_data_received(esp_http_client_handle_t c) { return !c->left; } int esp_http_client_cleanup(esp_http_client_handle_t c) { free(c); return 0; }
static void ok(const char *n, bool v) { printf("%s %s\n", v ? "PASS" : "FAIL", n); fflush(stdout); }
static uint8_t out[400000]; static size_t play(void) { size_t n = 0; for (int i = 0; i < 40000 && stopwatch_speak_state() == SW_SPEAK_COMING; i++) { n += stopwatch_speak_take(out + n, 3000); usleep(50); } return n; }
static time_t at(int h, int m) { struct tm t = { .tm_year = 126, .tm_mon = 11, .tm_mday = 12, .tm_hour = h, .tm_min = m, .tm_isdst = -1 }; return mktime(&t); }
int main(void) {
    ok("before init: quiet", !stopwatch_speak_allowed()); stopwatch_speak_cancel();
    stopwatch_speak_init(); ok("off until turned on", !stopwatch_speak_on());
    unsetenv("TZ"); clk = 1797100000; ok("switch", stopwatch_speak_set(true) && nv == 1 && stopwatch_speak_on());
    ok("no time zone: quiet", !stopwatch_speak_allowed());
    setenv("TZ", "UTC0", 1); tzset();
    clk = at(22, 59); ok("22:59 speaks", stopwatch_speak_allowed()); clk = at(23, 0); ok("23:00 quiet", !stopwatch_speak_allowed());
    clk = at(5, 59); ok("5:59 quiet", !stopwatch_speak_allowed()); clk = 1000; ok("no clock: quiet", !stopwatch_speak_allowed()); clk = at(6, 0); ok("6:00 speaks", stopwatch_speak_allowed());
    locked = true; ok("locked: quiet, nothing asked", !stopwatch_speak_start("你好") && !asks); locked = false;
    call = true; ok("in a call: quiet", !stopwatch_speak_allowed()); call = false; speaker = false; ok("speaker off: quiet", !stopwatch_speak_allowed()); speaker = true; vol = 0; ok("volume 0: quiet", !stopwatch_speak_allowed()); vol = 60; key = false; ok("no key: quiet", !stopwatch_speak_allowed()); key = true;
    ok("only pictures: nothing to say", !stopwatch_speak_start("😀") && stopwatch_speak_state() == SW_SPEAK_OFF);
    ok("starts", stopwatch_speak_start("他说\"好\"，还剩20%。")); size_t n = play(); bool same = true; for (size_t i = 0; i < n; i++) same &= out[i] == (uint8_t)(i % 251);
    ok("every byte, in order", n == 5000 && same && authed && stopwatch_speak_state() == SW_SPEAK_DONE);
    size = 200000; stopwatch_speak_start("长"); n = play(); same = true; for (size_t i = 0; i < n; i++) same &= out[i] == (uint8_t)(i % 251); ok("longer than the ring", n == 200000 && same);
    static char big[9001]; for (int i = 0; i < 3000; i++) memcpy(big + 3 * i, i % 50 == 49 ? "。" : "猫", 3); size = 1000; asks = 0; stopwatch_speak_start(big); n = play(); ok("a long reply in pieces", asks == 5 && n == 5000);
    status = 402; asks = 0; stopwatch_speak_start("一"); n = play(); ok("refused: failed, no sound", !n && stopwatch_speak_state() == SW_SPEAK_FAILED && asks == 1); status = 200;
    size = 50000; breaks = 8192; stopwatch_speak_start("二"); n = play(); ok("broken off: what came, then failed", n >= 8192 && n < 50000 && stopwatch_speak_state() == SW_SPEAK_FAILED); breaks = 0;
    size = 300000; stopwatch_speak_start("三"); usleep(20000); stopwatch_speak_cancel(); ok("stopped: nothing more", !stopwatch_speak_take(out, 1000) && stopwatch_speak_state() == SW_SPEAK_OFF);
    size = 3000; stopwatch_speak_start("四"); n = play(); ok("the next one is clean", n == 3000 && out[0] == 0 && out[2999] == 2999 % 251);
    nv_bad = true; ok("off at once even if not kept", !stopwatch_speak_set(false) && !stopwatch_speak_on()); nv_bad = false;
    return 0; }
'''
PUMP = r'''
#include <atomic>
#include <cstdio>
#include <cstring>
#include <cstdint>
#include <string>
#include "stopwatch_speak.h"
static bool stopwatch_ai_on(void) { return false; } static bool stopwatch_ai_hush(void) { return false; }
#define TAG ""
#define ESP_LOGI(...) ((void)0)
#define MP3_BUF 4000
#define MP3_POLL_ROOM 1000
#define TEXT_MAX 64
enum { TTS_NONE, TTS_QUEUED, TTS_ACTIVE, TTS_FINISHED }; enum { M_MP3 };
struct msg_t { char id[16]; size_t len; int tts; uint32_t pcm_start, pcm_frames, pcm_end; };
static struct { uint32_t gen; bool text, silent, aloud, mp3_ended; msg_t msgs[4]; int nmsgs, tts_msg, dec, kbps, down_rate; char *texts; uint8_t *mp3; size_t mp3_len; uint32_t pcm_out; } s_turn;
static std::atomic<uint32_t> s_gen{1}; static int s_out; static bool empty_ = true; static bool xStreamBufferIsEmpty(int) { return empty_; }
static bool allowed = true; static int cancels, starts; static size_t have; static sw_speak_state_t st;
extern "C" { bool stopwatch_speak_allowed(void) { return allowed; } bool stopwatch_speak_start(const char *) { starts++; st = SW_SPEAK_COMING; return allowed; }
size_t stopwatch_speak_take(uint8_t *, size_t r) { size_t n = have < r ? have : r; have -= n; return n; } sw_speak_state_t stopwatch_speak_state(void) { return have ? SW_SPEAK_COMING : st; } void stopwatch_speak_cancel(void) { cancels++; have = 0; } }
static void mp3dec_init(int *) {} static void mark(int) {} static void show_reply_start(const msg_t &) {}
@@
static void ok(const char *n, bool v) { printf("%s %s\n", v ? "PASS" : "FAIL", n); }
static void turn() { static char t[256]; static uint8_t b[MP3_BUF]; uint32_t g = ++s_gen; s_turn = {}; s_turn.gen = g; s_turn.texts = t; s_turn.mp3 = b; s_turn.nmsgs = 2; s_turn.tts_msg = -1; for (auto &m : s_turn.msgs) { strcpy(m.id, "m"); m.len = 5; m.tts = TTS_QUEUED; } allowed = true; have = 0; cancels = starts = 0; empty_ = true; }
int main() {
    turn(); ok("starts", speak_start(0) && s_turn.aloud && !s_turn.silent && s_turn.tts_msg == 0 && s_turn.msgs[0].tts == TTS_ACTIVE);
    have = 10000; speak_pump(); ok("leaves the socket its room", s_turn.mp3_len == MP3_BUF - MP3_POLL_ROOM && !s_turn.mp3_ended);
    s_turn.mp3_len = 0; have = 500; st = SW_SPEAK_DONE; speak_pump(); ok("ends once dry", s_turn.mp3_len == 500 && s_turn.mp3_ended);
    ok("a tap stops it, once", muse_hatch_hush() && !muse_hatch_hush()); speak_pump(); ok("stopped", s_turn.tts_msg < 0 && s_turn.msgs[0].tts == TTS_FINISHED && !s_turn.mp3_len && cancels == 1);
    starts = 0; ok("the rest of the turn too", !speak_start(1) && !starts);
    turn(); speak_start(0); st = SW_SPEAK_FAILED; speak_pump(); ok("no sound at all: shown instead", s_turn.msgs[0].tts == TTS_QUEUED && s_turn.tts_msg < 0 && !speak_start(0) && !muse_hatch_hush());
    turn(); speak_start(0); st = SW_SPEAK_FAILED; have = 300; speak_pump(); ok("broken off: plays what came", s_turn.mp3_ended && s_turn.tts_msg == 0);
    turn(); speak_start(0); allowed = false; speak_pump(); ok("locked halfway: stopped", s_turn.msgs[0].tts == TTS_FINISHED && cancels == 1);
    turn(); speak_start(0); s_turn.tts_msg = -1; s_turn.msgs[0].tts = TTS_FINISHED; speak_stop(); empty_ = false; ok("a tap in the last 2 s still stops it", muse_hatch_hush());
    turn(); speak_start(0); speak_stop(); ok("over: a tap is an ordinary tap", !muse_hatch_hush());
    turn(); ok("a silent reply: an ordinary tap", !muse_hatch_hush());
    turn(); strcpy(s_turn.msgs[0].id, "local-notice"); ok("a local notice is not read", !speak_start(0)); turn(); s_turn.text = true; ok("nor a typed turn", !speak_start(0)); }
'''
CORE = r'''
#include <stdio.h>
#include <string.h>
#include "stopwatch_speak_core.h"
int main(int c, char **v) { static char o[100000]; (void)c; size_t n = sw_speak_json(v[1], strlen(v[1]), o, sizeof o); if (n != strlen(o)) return 2; puts(o);
 for (const char *p = v[1]; *p;) { size_t k = sw_speak_piece(p, 30); if (!k || k > 30) return 3; printf("%zu ", k); p += k; } char t[12]; return sw_speak_json("abcdef", 6, t, sizeof t) != 0; }
'''
with tempfile.TemporaryDirectory() as d:
    D = pathlib.Path(d); (D / "freertos").mkdir(); (D / "fake.h").write_text(FAKE)
    for h in HDRS: (D / h).write_text('#pragma once\n#include "fake.h"\n')
    (D / "m.c").write_text(MAIN); (D / "c.c").write_text(CORE)
    body = cpp[cpp.index("/* ---- (1.2.39) The reply read aloud"):]; (D / "p.cpp").write_text(PUMP.replace("@@", body[:body.index("\n#endif")]))
    san = ["-Wall", "-Wextra", "-Werror", "-Wno-unused-function", "-fsanitize=address,undefined", f"-I{d}", f"-I{M}"]
    def go(cmd, *a):
        r = subprocess.run(cmd, capture_output=True, text=True)
        if r.returncode: ck("builds", False); print(r.stderr[:2500]); return ""
        r = subprocess.run([f"{d}/x", *a], capture_output=True, text=True, timeout=60)
        if r.returncode: ck(f"runs rc={r.returncode}", False); print(r.stderr[:1500])
        return r.stdout
    o = go(["cc", "-std=gnu11", *san, f"{d}/m.c", str(M / "stopwatch_speak.c"), str(M / "stopwatch_speak_core.c"), "-o", f"{d}/x"])
    ck("speak: checks ran", o.count("PASS ") == 24); [ck(l[5:], l.startswith("PASS")) for l in o.splitlines() if l[:5] in ("PASS ", "FAIL ")]
    b = [json.loads(l[5:])["text"] for l in o.splitlines() if l.startswith("body ")]
    ck("the words asked for", b[0] == '他说"好"，还剩百分之二十。' and "".join(b[2:7]) == ("猫" * 49 + "。") * 60 and all(x.endswith("。") for x in b[2:7]))
    logs = [l for l in o.splitlines() if l.startswith("log ")]; ck("no text and no key in the log", logs and not any(re.search(r"SECRET|[一-鿿]", l) for l in logs))
    o = go(["c++", "-std=c++17", *san, f"{d}/p.cpp", "-o", f"{d}/x"]); ck("player: checks ran", o.count("PASS ") == 14); [ck(l[5:], l.startswith("PASS")) for l in o.splitlines() if l[:5] in ("PASS ", "FAIL ")]
    T = '一二三。四"五\\六，七八九十\t一二三四五六七八九十一二三'; o = go(["cc", "-std=gnu11", *san, f"{d}/c.c", str(M / "stopwatch_speak_core.c"), "-o", f"{d}/x"], T).splitlines()
    ck("json", json.loads(o[0])["text"] == T); k = list(map(int, o[1].split())); ck("pieces are whole", sum(k) == len(T.encode()) and k[0] == 12)
    at = 0
    for n in k: T.encode()[at:at + n].decode(); at += n
# wiring
ck("pump before start before decode", re.search(r"speak_pump\(\);\n#endif\n\s+start_tts\(\);\n\s+decode\(\);", cpp))
ck("a finished turn lets go", "speak_stop();" in fn(cpp, "static void turn_finish(void)\n{"))
rd = fn(cpp, "size_t muse_hatch_turn_read(int16_t *pcm, size_t frames, int wait_ms)\n{"); ck("the 2 s waiting are silenced too", "s_hushed_gen.load() == s_gen.load() || !stopwatch_speak_allowed()" in rd and "memset(pcm, 0" in rd)
ck("a tap stops the voice first", ui.index("still && muse_hatch_hush()") < ui.index("sw_face_tap(review"))
ck("a switch in Settings > Sound", 'switch_row(list, "Read replies", stopwatch_speak_on(), on_speak_sw)' in fn(st, "static void build_sound_page(lv_obj_t *tile)\n{"))
ck("in the build", all(f'"{f}"' in (M / "CMakeLists.txt").read_text() for f in ("stopwatch_speak.c", "stopwatch_speak_core.c")))
ck("loaded at start", "stopwatch_speak_init();" in (M / "muse_app.c").read_text())
print(f"fails={len(fails)}"); sys.exit(bool(fails))
