#!/usr/bin/env python3
"""The wearer's own AI: stopwatch_ai_core.c by itself, then the watch's real
stopwatch_ai.c and stopwatch_ha.c (stopwatch_ai_harness.c) talking to the real
gateway/gateway.py over this computer's own sockets, with pretend AI companies
behind it. The second part needs the release's gateway folder: STOPWATCH_GATEWAY,
which ./install.sh test sets, and the cJSON a build fetches; without, it says SKIP."""
import array, importlib, io, json, os, pathlib, re, shutil, subprocess, sys, tempfile, threading, time, wave
E = pathlib.Path(__file__).resolve().parents[1]; M, T = E / "components/muse", E / "tests"
bad = 0


def ck(name, ok, more=""):
    global bad
    print(("PASS " if ok else "FAIL ") + name + ("" if ok else "  " + str(more)[:600])); bad += not ok


def build(d, exe, *files, flags=()):
    r = subprocess.run(["cc", "-std=gnu11", "-Wall", "-Wextra", "-Werror", "-Wno-unused-function", "-Wno-deprecated-declarations", "-g", "-fsanitize=address,undefined", *flags, f"-I{d}", *map(str, files), "-o", str(exe), "-lm", "-lpthread"], capture_output=True, text=True)
    if r.returncode: print("FAIL build\n" + r.stderr[:3000]); sys.exit(1)


CORE = r'''
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include "stopwatch_ai_core.h"
#define CK(n, c) do { printf("%s %s\n", (c) ? "PASS" : "FAIL", n); bad += !(c); } while (0)
int main(int argc, char **argv){ int bad = 0; uint8_t h[44]; uint32_t b, r;
  sw_ai_wav_header(h, 32000, 16000); CK("own header reads back", sw_ai_wav_read(h, &b, &r) && b == 32000 && r == 16000);
  FILE *f = fopen(argv[1], "wb"); fwrite(h, 1, 44, f); for (int i = 0; i < 32000; i++) fputc(0, f); fclose(f);
  h[22] = 2; CK("stereo is refused", !sw_ai_wav_read(h, &b, &r)); h[22] = 1; h[34] = 8; CK("8 bits is refused", !sw_ai_wav_read(h, &b, &r));
  memset(h, 0, 44); CK("no WAV is refused", !sw_ai_wav_read(h, &b, &r));
  const int rates[] = { 8000, 16000, 22050, 24000, 44100, 48000 };
  for (int k = 0; k < 6; k++) { int n = rates[k], ok = 1; int16_t *in = malloc(n * 2), *one = malloc(40000), *two = malloc(40000);
    for (int i = 0; i < n; i++) in[i] = (int16_t)(i * 20000LL / n);
    sw_ai_rs_t a = { .rate = n }, c = { .rate = n }; size_t x = sw_ai_resample(&a, in, n, one), y = 0;
    for (int i = 0; i < n;) { int m = 1 + i % 700; if (m > n - i) m = n - i; int16_t *t = malloc(SW_AI_RS_ROOM(m, n) * 2); size_t g = sw_ai_resample(&c, in + i, m, t); if (y + g <= 20000) memcpy(two + y, t, g * 2); y += g; i += m; free(t); }
    for (size_t i = 0; i < x; i++) if (abs(one[i] - (int)(i * 20000 / 16000)) > 4) ok = 0;
    char s[64]; snprintf(s, sizeof s, "%d Hz: a second stays a second", n); CK(s, x >= 15998 && x <= 16002 && ok);
    snprintf(s, sizeof s, "%d Hz: the same in pieces", n); CK(s, x == y && !memcmp(one, two, x * 2)); free(in); free(one); free(two); }
  int16_t v[2] = { -32768, 32767 }, o[8]; sw_ai_rs_t e = { .rate = 8000 }; sw_ai_resample(&e, v, 2, o); CK("the loudest step does not overflow", o[0] == -32768 && o[3] >= -1 && o[3] <= 0);
  char t[8]; sw_ai_copy(t, 8, "你好吗"); CK("whole characters only", !strcmp(t, "你好")); sw_ai_copy(t, 7, "你好吗"); CK("exactly full", !strcmp(t, "你好")); sw_ai_copy(t, 1, "你"); CK("no room", !*t);
  CK("ids", sw_ai_id_ok("0123456789abcdef") && !sw_ai_id_ok("0123456789abcde/") && !sw_ai_id_ok("") && !sw_ai_id_ok(NULL));
  CK("200 has no why", !sw_ai_why(200, NULL)); CK("an unknown code still says something", !strcmp(sw_ai_why(502, "new"), "AI failed")); (void)argc; return bad; }
'''
FAKE = r'''#pragma once
#include <stdatomic.h>
#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>
#include <stdio.h>
#include <string.h>
typedef int esp_err_t;
#define ESP_OK 0
#define ESP_ERR_NO_MEM 0x101
#define ESP_ERR_HTTP_EAGAIN 0x7007
#define ESP_ERROR_CHECK(x) do { if (x) abort(); } while (0)
#define EXT_RAM_BSS_ATTR
#define ESP_LOGI(t, ...) (fprintf(stderr, "%s: ", t), fprintf(stderr, __VA_ARGS__), fputc('\n', stderr))
#define MALLOC_CAP_SPIRAM 0
static inline void *heap_caps_malloc(size_t n, int c) { (void)c; return getenv("NO_PSRAM") ? NULL : malloc(n); }
#define pdPASS 1
#define portMAX_DELAY (-1)
#define pdMS_TO_TICKS(x) (x)
typedef void *SemaphoreHandle_t;
typedef struct sb *StreamBufferHandle_t;
int xTaskCreate(void (*)(void *), const char *, uint32_t, void *, int, void *); void vTaskDelete(void *); void vTaskDelay(int);
SemaphoreHandle_t xSemaphoreCreateMutex(void); int xSemaphoreTake(SemaphoreHandle_t, int); int xSemaphoreGive(SemaphoreHandle_t);
StreamBufferHandle_t xStreamBufferCreateWithCaps(size_t, size_t, int); size_t xStreamBufferSpacesAvailable(StreamBufferHandle_t); int xStreamBufferIsEmpty(StreamBufferHandle_t); int xStreamBufferReset(StreamBufferHandle_t);
size_t xStreamBufferSend(StreamBufferHandle_t, const void *, size_t, int); size_t xStreamBufferReceive(StreamBufferHandle_t, void *, size_t, int);
int64_t esp_timer_get_time(void); void esp_fill_random(void *, size_t);
typedef int nvs_handle_t;
enum { NVS_READONLY, NVS_READWRITE };
int nvs_open(const char *, int, nvs_handle_t *); int nvs_get_u8(nvs_handle_t, const char *, uint8_t *); int nvs_set_u8(nvs_handle_t, const char *, uint8_t); int nvs_commit(nvs_handle_t); void nvs_close(nvs_handle_t);
int nvs_get_u16(nvs_handle_t, const char *, uint16_t *); int nvs_get_str(nvs_handle_t, const char *, char *, size_t *);
#define MUSE_AUDIO_RATE 16000
typedef enum { MUSE_WIFI_OFF, MUSE_WIFI_CONNECTED } muse_wifi_state_t;
typedef struct { muse_wifi_state_t state; char ssid[33]; } muse_wifi_status_t;
void muse_wifi_status(muse_wifi_status_t *);
void muse_state_set_hint(const char *);
enum { MUSE_PASS_WHY_TALK }; bool muse_passcode_locked(void);
#define SW_PROX_OWNER_WAIT_MS 300
bool stopwatch_proximity_owner_near(void); void stopwatch_proximity_owner_unproven(int);
void muse_hatch_tail_words(const char *, char *, size_t); bool muse_hatch_caption_at(const char *, size_t, char *, size_t);
uint32_t muse_review_turn(void); void muse_review_store_complete(uint32_t, const char *, bool);
typedef enum { SW_LEFT_TAP, SW_LEFT_DOUBLE, SW_LEFT_LONG } sw_left_act_t; bool stopwatch_ha_lights_intent(sw_left_act_t);
#define PSA_ALG_SHA_256 0
#define PSA_HASH_OPERATION_INIT { 0 }
typedef struct { uint32_t h[8]; uint8_t b[64]; uint64_t n; } psa_hash_operation_t;
int psa_crypto_init(void); int psa_hash_setup(psa_hash_operation_t *, int); int psa_hash_update(psa_hash_operation_t *, const uint8_t *, size_t); int psa_hash_finish(psa_hash_operation_t *, uint8_t *, size_t, size_t *);
typedef struct http *esp_http_client_handle_t;
typedef enum { HTTP_EVENT_ON_DATA } esp_http_client_event_id_t;
typedef struct { esp_http_client_event_id_t event_id; void *data; int data_len; void *user_data; } esp_http_client_event_t;
enum { HTTP_METHOD_GET, HTTP_METHOD_POST };
typedef struct { const char *url; esp_err_t (*event_handler)(esp_http_client_event_t *); void *user_data; int timeout_ms, method, buffer_size; } esp_http_client_config_t;
esp_http_client_handle_t esp_http_client_init(const esp_http_client_config_t *); int esp_http_client_set_header(esp_http_client_handle_t, const char *, const char *); int esp_http_client_set_post_field(esp_http_client_handle_t, const char *, int);
int esp_http_client_set_timeout_ms(esp_http_client_handle_t, int); int esp_http_client_open(esp_http_client_handle_t, int); int esp_http_client_write(esp_http_client_handle_t, const char *, int); int64_t esp_http_client_fetch_headers(esp_http_client_handle_t);
int esp_http_client_read(esp_http_client_handle_t, char *, int); int esp_http_client_get_status_code(esp_http_client_handle_t); int esp_http_client_cleanup(esp_http_client_handle_t); int esp_http_client_perform(esp_http_client_handle_t);
'''
HEADERS = "esp_attr esp_heap_caps esp_http_client esp_log esp_timer esp_random nvs muse_audio muse_chat_priv muse_passcode muse_review muse_state muse_wifi stopwatch_keys stopwatch_proximity freertos/FreeRTOS freertos/idf_additions freertos/semphr freertos/stream_buffer freertos/task psa/crypto".split()

tmp = tempfile.TemporaryDirectory(); d = pathlib.Path(tmp.name)
(d / "core.c").write_text(CORE); shutil.copy(M / "stopwatch_ai_core.h", d); shutil.copy(M / "stopwatch_ai_core.c", d)
build(d, d / "core", d / "core.c", d / "stopwatch_ai_core.c")
r = subprocess.run([d / "core", d / "own.wav"], capture_output=True, text=True); print(r.stdout, end=""); ck("core", r.returncode == 0, r.stderr)
with wave.open(str(d / "own.wav")) as w: ck("Python reads the watch's WAV", w.getparams()[:4] == (1, 2, 16000, 16000))

# What can go wrong has words on the screen: each in Chinese, and the gateway's codes are all known.
core, zh = (M / "stopwatch_ai_core.c").read_text(), (M / "stopwatch_idle_core.c").read_text()
says = set(re.findall(r'(?:return |, )"([A-Z][^"]+)"', core)) - {"RIFF....WAVEfmt ", "RIFF", "WAVEfmt "} | set(re.findall(r'(?:return|why =|finish\(s_job\.gen,) "([A-Z][^"]+)"', (M / "stopwatch_ai.c").read_text())) | {"Not with your own AI"}
ck(f"{len(says)} failures all have Chinese words", len(says) >= 13 and not [s for s in says if f'{{ "{s}",' not in zh], [s for s in says if f'{{ "{s}",' not in zh])
# Every turn function of Muse's gives way, so nothing said can reach Muse when it is on.
sess = (M / "muse_chat_session.cpp").read_text()
for f in "ready turn_begin turn_audio turn_audio_wait turn_end turn_cancel incoming turn_event turn_caption turn_read heard sent_recording hush".split():
    b = re.search(r'extern "C" [\w ]+\bmuse_hatch_%s\([^)]*\)\n\{(.*?)\n\}' % f, sess, re.S)
    ck("muse_hatch_" + f + " gives way first", b and 0 <= b[1].find("stopwatch_ai_on()") < (min([i for i in (b[1].find("post("), b[1].find("s_gen"), b[1].find("s_in,")) if i >= 0] or [9999])))

G = os.environ.get("STOPWATCH_GATEWAY"); J = pathlib.Path(os.environ.get("STOPWATCH_CJSON", E / "managed_components/espressif__cjson/cJSON"))   # there once it has been compiled
if not G or not (J / "cJSON.c").exists(): print(f"SKIP the round through the gateway (needs STOPWATCH_GATEWAY and cJSON)\nfails={bad}"); sys.exit(bool(bad))
sys.path.insert(0, G); sys.dont_write_bytecode = True
import gateway as g, test_voice as tv
from http.server import ThreadingHTTPServer
(d / "fake.h").write_text("#include <stdlib.h>\n" + FAKE)
for h in HEADERS: (d / h).parent.mkdir(exist_ok=True); (d / (h + ".h")).write_text('#pragma once\n#include "fake.h"\n')
for f in "stopwatch_ai.c stopwatch_ai.h stopwatch_ha.c stopwatch_ha.h stopwatch_speak.h stopwatch_t2s.h stopwatch_t2s_table.h muse_chat.h".split(): shutil.copy(M / f, d)
for f in "cJSON.c cJSON.h".split(): shutil.copy(J / f, d)
shutil.copy(T / "stopwatch_ai_harness.c", d)
W = [d / f for f in "stopwatch_ai_harness.c stopwatch_ai.c stopwatch_ai_core.c stopwatch_ha.c cJSON.c".split()]
build(d, d / "watch", *W); build(d, d / "race", *W, flags=("-fno-sanitize=address,undefined", "-fsanitize=thread"))

RATE, SECS = 24000, 6
def sound(rate=RATE, secs=SECS, ch=1):
    b = io.BytesIO()
    with wave.open(b, "wb") as w: w.setnchannels(ch); w.setsampwidth(2); w.setframerate(rate); w.writeframes(array.array("h", [1000]) .tobytes() * int(rate * secs * ch))
    return b.getvalue()
class Maker(tv.Fake):
    slow, made, uploads = 0, sound(), []
    def do_POST(self):
        n = self.path
        if n.endswith("/completions"): time.sleep(Maker.slow)
        if n.endswith("/speech"): self.rfile.read(int(self.headers["Content-Length"])); return self.out(200, Maker.made)
        super().do_POST()
s = ThreadingHTTPServer(("127.0.0.1", 0), Maker); threading.Thread(target=s.serve_forever, daemon=True).start()
u = f"http://127.0.0.1:{s.server_address[1]}"; P = {n: {**p, "chat": u, "base": u} for n, p in g.voice.PROVIDERS.items() if n != "本机"}
KEY = "k" * 64; CFG = {"timezone": "UTC", "dry_run": True, "guard": False, "quota_file": "none", "lights": {"main": "light.a", "side": ["light.b"], "night": "light.c", "guarded": []}}
gw = g.Gateway(CFG, KEY.encode(), None, talk=g.Talk({"speak": "智谱"}, {"智谱": "K"}, P))
gs = g.server(gw, "127.0.0.1", 0); gs.daemon_threads = True; threading.Thread(target=gs.serve_forever, daemon=True).start()


def watch(*does, exe="watch", reply="他是蜀汉丞相。", fail=None, slow=0, **env):
    tv.Fake.seen, tv.Fake.fail, tv.Fake.reply, Maker.slow = [], fail or {}, reply, slow
    e = {"PATH": os.environ["PATH"], "AI_ON": "1", "HA_KEY": KEY, "HA_HOST": "127.0.0.1", "HA_PORT": str(gs.server_address[1]), "HA_SSID": "home", "SPEAK": "0", **{k: str(v) for k, v in env.items()}}
    r = subprocess.run([str(d / exe), *map(str, does)], capture_output=True, text=True, env=e, timeout=120)
    out = r.stdout.splitlines()
    if r.returncode or "TASKS 0" not in out: ck(f"{does}: a clean end", False, r.stdout + r.stderr[-1500:])
    for word in (KEY, "诸葛亮", reply[:6]):
        if word in r.stderr: ck("nothing said and no key is logged", False, r.stderr)
    return out[:-1]


ck("off until turned on", watch("on", AI_ON=0) == ["ON 0"])
o = watch("say", 3, "reply", "heard", "kept")
ck("a round, shown", o == ["SENT ", "HEARD 诸葛亮是谁", "REPLY 他是蜀汉丞相。", "DONE ", "SOUND 0 0 0.00 -1", "WHOLE 诸葛亮是谁", "KEPT 他是蜀汉丞相。"] or sorted(o[:2]) == ["HEARD 诸葛亮是谁", "SENT "] and o[2:] == ["REPLY 他是蜀汉丞相。", "DONE ", "SOUND 0 0 0.00 -1", "WHOLE 诸葛亮是谁", "KEPT 他是蜀汉丞相。"], o)
raw = next(b for p, _, b in tv.Fake.seen if p.endswith("/transcriptions")); wav = raw[raw.index(b"RIFF"):]
with wave.open(io.BytesIO(wav)) as w: got = w.readframes(w.getnframes()); ck("the recording arrives whole", w.getparams()[:4] == (1, 2, 16000, 48000) and got == array.array("h", [(k if (k := i % 65536) < 32768 else k - 65536) for i in range(48000)]).tobytes())
ck("no sound is made unless it is wanted", not any(p.endswith("/speech") for p, *_ in tv.Fake.seen))
for rate in (24000, 16000, 44100):
    Maker.made = sound(rate); o = watch("say", 1, "reply", SPEAK=1)
    m = re.match(r"SOUND (\d+) (\d+) 1.00 0", o[-1]); ck(f"read aloud, {rate} Hz", m and abs(int(m[1]) - SECS * 16000) < 400 and m[2] in ("999", "1000") and o[-2] == "DONE ", o)
Maker.made = sound(secs=60); t = time.time(); o = watch("say", 1, "reply", SPEAK=1); m = re.match(r"SOUND (\d+) ", o[-1])
ck(f"a minute of sound is not cut off by the gateway's time limit ({time.time() - t:.0f} s)", m and abs(int(m[1]) - 960000) < 400, o)
o = watch("say", 1, "wait", 1500, "hush", "reply", SPEAK=1); ck("a tap quiets it", o[0] == "HUSH 1" and re.match(r"SOUND \d+ 0 ", o[-1]) and int(o[-1].split()[1]) < 40000, o)
ck("with nothing left to say the tap is for something else", watch("say", 1, "reply", "hush")[-1] == "HUSH 0")
Maker.made = sound()
long = "很长的回答。" * 700; o = watch("say", 1, "reply", "kept", reply=long); ck("a long reply is kept whole", o[-1] == "KEPT " + long, o[-1][:80])
o = watch("say", 1, "reply", "kept", reply="諸葛亮寫過《出師表》"); ck("traditional characters are made simplified", o[-1] == "KEPT 诸葛亮写过《出师表》", o)
o = watch("say", 2, "cancel", "wait", 300, "say", 1, "reply", slow=1); ck("a turn cut short leaves nothing behind", [x for x in o if x.startswith(("HEARD", "REPLY", "DONE"))] == ["HEARD 诸葛亮是谁", "REPLY 他是蜀汉丞相。", "DONE "], o)
for what, why, kw in (
    ("no credit", "AI credit used up", dict(fail={"/completions": (429, {"error": {"code": "1113"}})})),
    ("a wrong key", "AI key refused", dict(fail={"/transcriptions": (401, {"error": {"code": "1002"}})})),
    ("not understood", "Didn't catch that", dict(fail={"/transcriptions": (200, {"text": " "})})),
    ("the company is down", "AI didn't answer", dict(fail={"/completions": (503, {})})),
    ("gateway not running", "Computer didn't answer", dict(HA_PORT=1)), ("never set up", "Computer not set up", dict(HA_KEY="")),
    ("another network", "Not home", dict(HA_SSID="cafe")), ("another device key", "Not home", dict(HA_KEY="z" * 64)),
    ("no memory", "Out of memory", dict(NO_PSRAM=1)), ("no task", "Out of memory", dict(NO_TASK=1))):
    o = watch("say", 1, "reply", **kw); ck(f"{what}: {why}", o[-1] == "ERROR " + why, o)
ck("what was heard is shown though the answer failed", "HEARD 诸葛亮是谁" in watch("say", 1, "reply", fail={"/completions": (503, {})}))
o = watch("lock", "say", 1, "reply"); ck("locked: nothing is sent", o == ["ERROR Not sent, unlock first"] and not tv.Fake.seen, o)
o = watch("away", "say", 1, "reply"); ck("no trusted device near: nothing is sent", o == ["ERROR Not sent, unlock first"] and not tv.Fake.seen, o)
Maker.made = sound(ch=2); o = watch("say", 1, "reply", SPEAK=1); ck("a sound it can't play leaves the words", o[-3:] == ["REPLY 他是蜀汉丞相。", "DONE ", "SOUND 0 0 0.00 -1"], o); Maker.made = sound()
gw.talk, keep = None, gw.talk; ck("no AI on the computer", watch("say", 1, "reply")[-1] == "ERROR No AI on the computer"); gw.talk = keep
watch("say", 1, "reply", "say", 1, "wait", 40, "cancel", "say", 1, "wait", 600, "hush", "cancel", "say", 1, "reply", exe="race", SPEAK=1); ck("no data races", True)
print(f"fails={bad}"); sys.exit(bool(bad))
