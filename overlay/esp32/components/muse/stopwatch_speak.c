/* Replies read aloud; see stopwatch_speak.h. One task does the asking. No
 * text and no part of the key is ever logged. */
#include "stopwatch_speak.h"

#include <stdatomic.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <time.h>

#include "esp_crt_bundle.h"
#include "esp_heap_caps.h"
#include "esp_http_client.h"
#include "esp_log.h"
#include "esp_timer.h"
#include "freertos/FreeRTOS.h"
#include "freertos/idf_additions.h"
#include "freertos/semphr.h"
#include "freertos/task.h"
#include "muse_passcode.h"
#include "muse_settings.h"
#include "muse_voice.h"
#include "nvs.h"
#include "stopwatch_ai.h"
#include "stopwatch_speak_core.h"
#include "stopwatch_stt.h"

static const char *TAG = "sw_speak";
#define URL "https://api.deepgram.com/v2/speak?model=flux-zhen-zh&encoding=mp3&mip_opt_out=true"
#define TEXT_CAP (24 * 1024)     /* a reply in words: far past what fits in a turn */
#define PIECE 1900               /* bytes: under the service's 2000 characters in any language */
#define JSON_CAP (PIECE * 6 + 32)
#define RING (64 * 1024)         /* about 10 s of speech */
#define READ 2048
#define IO_MS 8000
#define CLOCK_SET 1700000000LL

static SemaphoreHandle_t s_mux;  /* everything below, but s_on */
static TaskHandle_t s_task;
static char *s_text;             /* what is being said */
static uint8_t *s_ring;
static size_t s_head, s_count;
static uint32_t s_want, s_last;  /* the reply wanted now, 0: none */
static sw_speak_state_t s_state;
static atomic_bool s_on;

static void lock(void) { xSemaphoreTake(s_mux, portMAX_DELAY); }
static void unlock(void) { xSemaphoreGive(s_mux); }
static void wipe(void *p, size_t n) { volatile uint8_t *b = p; while (n--) *b++ = 0; }

void stopwatch_speak_init(void)
{
    if (!s_mux) s_mux = xSemaphoreCreateMutex();
    nvs_handle_t h;
    uint8_t v = 0;
    if (nvs_open("sw_speak", NVS_READONLY, &h) == ESP_OK) {
        if (nvs_get_u8(h, "on", &v) != ESP_OK) v = 0;
        nvs_close(h);
    }
    atomic_store(&s_on, v == 1);
    ESP_LOGI(TAG, "read aloud: %s", v == 1 ? "on" : "off");
}

bool stopwatch_speak_on(void) { return atomic_load(&s_on); }

bool stopwatch_speak_set(bool on)
{
    if (!on) atomic_store(&s_on, false);   /* quiet at once, kept or not */
    nvs_handle_t h;
    if (nvs_open("sw_speak", NVS_READWRITE, &h) != ESP_OK) return false;
    bool ok = nvs_set_u8(h, "on", on) == ESP_OK && nvs_commit(h) == ESP_OK;
    nvs_close(h);
    if (ok) atomic_store(&s_on, on);
    return ok;
}

bool stopwatch_speak_allowed(void)
{
    if (!s_mux || !atomic_load(&s_on)) return false;
    time_t now = time(NULL);
    struct tm t = {0};
    localtime_r(&now, &t);
    const sw_speak_when_t w = {
        .on = true, .key = stopwatch_ai_on() || stopwatch_stt_ready(),   /* the gateway makes the sound then */
       
        .speaker = muse_settings_speaker_on() && muse_settings_volume() > 0,
        .locked = muse_passcode_locked(), .call = muse_voice_in_call(),
        .hour_known = now > CLOCK_SET && getenv("TZ"),   /* no zone yet: that hour would be London's */
        .hour = t.tm_hour,
    };
    return sw_speak_ok(&w);
}

/* ---- The asking task ---- */

static bool wanted(uint32_t id) { lock(); bool yes = s_want == id; unlock(); return yes; }

static void settle(uint32_t id, sw_speak_state_t state)
{
    lock();
    if (s_want == id && s_state == SW_SPEAK_COMING) s_state = state;
    unlock();
}

/* All n bytes into the ring, as the player makes room. False: not wanted any more. */
static bool put(uint32_t id, const uint8_t *p, size_t n)
{
    while (n) {
        lock();
        bool here = s_want == id;
        size_t tail = (s_head + s_count) % RING, k = RING - s_count;
        if (k > n) k = n;
        if (k > RING - tail) k = RING - tail;
        if (here && k) { memcpy(s_ring + tail, p, k); s_count += k; }
        unlock();
        if (!here) return false;
        p += k;
        n -= k;
        if (n && !k) vTaskDelay(pdMS_TO_TICKS(20));
    }
    return true;
}

/* One piece, asked for and passed on. */
static bool say(uint32_t id, const char *json, size_t len, uint8_t *buf, size_t *bytes)
{
    esp_http_client_config_t cfg = { .url = URL, .method = HTTP_METHOD_POST, .timeout_ms = IO_MS, .disable_auto_redirect = true,
                                     .crt_bundle_attach = esp_crt_bundle_attach, .buffer_size = READ, .buffer_size_tx = 1024 };
    esp_http_client_handle_t c = esp_http_client_init(&cfg);
    if (!c) return false;
    char auth[160];
    bool ok = stopwatch_stt_auth(auth, sizeof(auth)) && esp_http_client_set_header(c, "Authorization", auth) == ESP_OK &&
              esp_http_client_set_header(c, "Content-Type", "application/json") == ESP_OK;
    wipe(auth, sizeof(auth));
    ok = ok && wanted(id) && esp_http_client_open(c, (int)len) == ESP_OK;
    for (size_t at = 0; ok && at < len;) {
        int n = esp_http_client_write(c, json + at, (int)(len - at));
        ok = n > 0;
        if (ok) at += (size_t)n;
    }
    ok = ok && esp_http_client_fetch_headers(c) >= 0;
    int status = ok ? esp_http_client_get_status_code(c) : 0;
    if (status != 200) {
        ESP_LOGW(TAG, "not spoken: HTTP %d", status);
        ok = false;
    }
    while (ok) {
        int n = esp_http_client_read(c, (char *)buf, READ);
        if (n > 0) { *bytes += (size_t)n; ok = put(id, buf, (size_t)n); continue; }
        ok = !n && esp_http_client_is_complete_data_received(c);
        break;
    }
    esp_http_client_cleanup(c);
    return ok;
}

static void speak_task(void *arg)
{
    (void)arg;
    char *text = heap_caps_malloc(TEXT_CAP, MALLOC_CAP_SPIRAM), *json = heap_caps_malloc(JSON_CAP, MALLOC_CAP_SPIRAM);
    uint8_t *buf = heap_caps_malloc(READ, MALLOC_CAP_SPIRAM);
    for (uint32_t done = 0;;) {
        lock();
        uint32_t id = s_want;
        if (id && id != done && text) strcpy(text, s_text);
        unlock();
        if (!id || id == done) { ulTaskNotifyTake(pdTRUE, portMAX_DELAY); continue; }
        done = id;
        int64_t t0 = esp_timer_get_time();
        size_t bytes = 0;
        bool ok = text && json && buf;
        for (const char *at = text; ok && *at;) {
            size_t n = sw_speak_piece(at, PIECE), len = sw_speak_json(at, n, json, JSON_CAP);
            ok = len && say(id, json, len, buf, &bytes);
            at += n;
        }
        ESP_LOGI(TAG, "speech %s: %u bytes in %lld ms", ok ? "in" : wanted(id) ? "failed" : "stopped", (unsigned)bytes,
                 (esp_timer_get_time() - t0) / 1000);
        settle(id, ok ? SW_SPEAK_DONE : SW_SPEAK_FAILED);
        if (text) wipe(text, TEXT_CAP);
        if (json) wipe(json, JSON_CAP);
    }
}

/* ---- The chat task's side ---- */

bool stopwatch_speak_start(const char *text)
{
    if (!stopwatch_speak_allowed()) return false;
    if (!s_text) s_text = heap_caps_malloc(TEXT_CAP, MALLOC_CAP_SPIRAM);
    if (!s_ring) s_ring = heap_caps_malloc(RING, MALLOC_CAP_SPIRAM);
    if (!s_text || !s_ring) return false;
    if (!s_task && xTaskCreatePinnedToCoreWithCaps(speak_task, "sw_speak", 10 * 1024, NULL, 4, &s_task, tskNO_AFFINITY,
                                                   MALLOC_CAP_SPIRAM | MALLOC_CAP_8BIT) != pdPASS) {
        s_task = NULL;
        return false;
    }
    lock();
    bool any = sw_speak_text(text, s_text, TEXT_CAP) > 0;
    s_head = s_count = 0;
    s_want = any ? (s_last = s_last + 1 ? s_last + 1 : 1) : 0;
    s_state = any ? SW_SPEAK_COMING : SW_SPEAK_OFF;
    unlock();
    if (any) xTaskNotifyGive(s_task);
    return any;
}

size_t stopwatch_speak_take(uint8_t *mp3, size_t room)
{
    lock();
    size_t got = 0;
    while (s_want && got < room && s_count) {
        size_t k = RING - s_head;
        if (k > s_count) k = s_count;
        if (k > room - got) k = room - got;
        memcpy(mp3 + got, s_ring + s_head, k);
        s_head = (s_head + k) % RING;
        s_count -= k;
        got += k;
    }
    unlock();
    return got;
}

sw_speak_state_t stopwatch_speak_state(void)
{
    lock();
    sw_speak_state_t s = s_count ? SW_SPEAK_COMING : s_state;
    unlock();
    return s;
}

void stopwatch_speak_cancel(void)
{
    if (!s_mux) return;
    lock();
    s_want = 0;
    s_count = 0;
    s_state = SW_SPEAK_OFF;
    if (s_text) wipe(s_text, TEXT_CAP);
    unlock();
}
