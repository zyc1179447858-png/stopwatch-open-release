/* Deepgram live dictation; see stopwatch_stt.h. One task owns the socket and
 * is the only one that blocks on it. Nothing said and no part of the key is
 * ever logged. */
#include "stopwatch_stt.h"
#include "stopwatch_t2s.h"   /* (1.2.37) traditional -> simplified */

#include <stdatomic.h>
#include <stdio.h>
#include "esp_crt_bundle.h"
#include "esp_heap_caps.h"
#include "esp_log.h"
#include "esp_timer.h"
#include "esp_transport_ssl.h"
#include "esp_transport_ws.h"
#include "freertos/FreeRTOS.h"
#include "freertos/idf_additions.h"
#include "freertos/semphr.h"
#include "freertos/task.h"
#include "nvs.h"

static const char *TAG = "sw_stt";
#define CONNECT_MS 8000
#define IO_MS 4000
#define LINE_CAP (48 * 1024)   /* 15 s of words with their times is about 10 KB */

static SemaphoreHandle_t s_mux;        /* everything below */
static TaskHandle_t s_task;
static char s_key[129];
static uint32_t s_want;                /* the sentence wanted now, 0: none */
static uint32_t s_last;
static sw_stt_ring_t s_ring;
static bool s_ending;
static sw_stt_state_t s_state;
static const char *s_why;
static bool s_fresh;
static char s_show[SW_STT_TEXT];
EXT_RAM_BSS_ATTR static sw_stt_words_t s_words;

static void lock(void) { xSemaphoreTake(s_mux, portMAX_DELAY); }
static void unlock(void) { xSemaphoreGive(s_mux); }

static void wipe(void *p, size_t n) { volatile uint8_t *b = p; while (n--) *b++ = 0; }

void stopwatch_stt_init(void)
{
    if (!s_mux) s_mux = xSemaphoreCreateMutex();
    /* On a failed write this tag prints the whole request, key and all. */
    esp_log_level_set("transport_ws", ESP_LOG_NONE);
    nvs_handle_t h;
    if (!s_mux || nvs_open("sw_stt", NVS_READONLY, &h) != ESP_OK) return;
    char key[sizeof(s_key)];
    size_t n = sizeof(key);
    bool ok = nvs_get_str(h, "key", key, &n) == ESP_OK && sw_stt_key_ok(key);
    nvs_close(h);
    lock();
    if (ok) memcpy(s_key, key, n);
    unlock();
    wipe(key, sizeof(key));
    ESP_LOGI(TAG, "speech to text: %s", ok ? "on" : "no key, recordings go");
}

bool stopwatch_stt_ready(void)
{
    if (!s_mux) return false;
    lock();
    bool on = s_key[0] != '\0';
    unlock();
    return on;
}

bool stopwatch_stt_auth(char *out, size_t cap)
{
    if (!s_mux) return false;
    lock();
    int n = s_key[0] ? snprintf(out, cap, "Token %s", s_key) : 0;
    unlock();
    return n > 0 && (size_t)n < cap;
}

bool stopwatch_stt_key_set(const char *key)
{
    nvs_handle_t h;
    if (!s_mux || (key && !sw_stt_key_ok(key)) || nvs_open("sw_stt", NVS_READWRITE, &h) != ESP_OK) return false;
    esp_err_t e = key ? nvs_set_str(h, "key", key) : nvs_erase_key(h, "key");
    bool ok = (e == ESP_OK || (!key && e == ESP_ERR_NVS_NOT_FOUND)) && nvs_commit(h) == ESP_OK;
    nvs_close(h);
    if (!ok) return false;
    lock();
    wipe(s_key, sizeof(s_key));
    if (key) strcpy(s_key, key);
    unlock();
    return true;
}

/* ---- The socket's task ---- */

static bool wanted(uint32_t id) { lock(); bool yes = s_want == id; unlock(); return yes; }

static void settle(uint32_t id, sw_stt_state_t state, const char *why)
{
    lock();
    if (s_want == id && s_state == SW_STT_LISTENING) { s_state = state; s_why = why; }
    unlock();
}

static void fail(uint32_t id, const char *why, const char *log)
{
    if (wanted(id)) ESP_LOGW(TAG, "failed: %s", log);
    settle(id, SW_STT_FAILED, why);
}

#define NOT_WRITTEN "Not written down, not sent"

static void heard(uint32_t id, const char *json, char *text, size_t cap, bool *end)
{
    sw_stt_line_t kind = sw_stt_line(json, text, cap);
    if (kind == SW_STT_LINE_END) *end = true;
    if (kind != SW_STT_LINE_PARTIAL && kind != SW_STT_LINE_FINAL) return;
    /* (1.2.37) seen 2026-12-12: words sometimes come back in
     * traditional characters, which this font can't show. Here, before
     * anything keeps them, so the screen, the final words and the message
     * to Muse are all simplified. Same length in place: caps hold. */
    sw_t2s_inplace(text);
    lock();
    if (s_want == id) {
        sw_stt_hear(&s_words, kind == SW_STT_LINE_FINAL, text, s_show, sizeof(s_show));
        s_fresh |= text[0] != '\0';
    }
    unlock();
}

static void listen(uint32_t id, esp_transport_handle_t ws, uint8_t *chunk, char *line, char *text)
{
    int64_t t0 = esp_timer_get_time(), end_us = 0, first_us = 0;
    char auth[sizeof(s_key) + 32];
    lock();
    snprintf(auth, sizeof(auth), "Authorization: Token %s\r\n", s_key);
    unlock();
    esp_transport_ws_set_headers(ws, auth);
    int r = esp_transport_connect(ws, SW_STT_HOST, 443, CONNECT_MS);
    esp_transport_ws_set_headers(ws, NULL);
    wipe(auth, sizeof(auth));
    int status = esp_transport_ws_get_upgrade_request_status(ws);
    if (r < 0 || status != 101) {
        ESP_LOGW(TAG, "connect: HTTP %d", status);
        fail(id, status == 401 || status == 403 ? "Speech key refused"
                 : status == 402 ? "Speech credit used up" : NOT_WRITTEN, "no connection");
        return;
    }
    ESP_LOGI(TAG, "connected in %lld ms", (esp_timer_get_time() - t0) / 1000);
    size_t got = 0;
    bool end = false;
    while (!end) {
        lock();
        bool here = s_want == id, ending = s_ending;
        size_t n = here ? sw_stt_ring_take(&s_ring, ending, chunk) : 0;
        bool dry = !s_ring.count;
        unlock();
        if (!here) return;
        if (n && esp_transport_ws_send_raw(ws, WS_TRANSPORT_OPCODES_BINARY | WS_TRANSPORT_OPCODES_FIN, (char *)chunk, n, IO_MS) < 0) {
            fail(id, NOT_WRITTEN, "send");
            return;
        }
        if (ending && dry && !end_us) {
            end_us = esp_timer_get_time();
            char bye[] = SW_STT_END;   /* a copy: the transport masks what it sends in place, and a literal is in flash */
            if (esp_transport_ws_send_raw(ws, WS_TRANSPORT_OPCODES_TEXT | WS_TRANSPORT_OPCODES_FIN, bye, strlen(bye), IO_MS) < 0) {
                fail(id, NOT_WRITTEN, "send end");
                return;
            }
        }
        if (end_us && esp_timer_get_time() - end_us > IO_MS * 1000LL) { fail(id, NOT_WRITTEN, "no last words"); return; }
        int ready = esp_transport_poll_read(ws, n ? 0 : 20);
        if (ready < 0) { fail(id, NOT_WRITTEN, "connection lost"); return; }
        if (!ready) continue;
        r = esp_transport_read(ws, line + got, LINE_CAP - 1 - got, IO_MS);
        if (r < 0) { fail(id, NOT_WRITTEN, "closed early"); return; }
        ws_transport_opcodes_t op = esp_transport_ws_get_read_opcode(ws);
        if (op == WS_TRANSPORT_OPCODES_CLOSE) { fail(id, NOT_WRITTEN, "closed early"); return; }
        if (!r || op != WS_TRANSPORT_OPCODES_TEXT) continue;   /* a ping, or nothing yet */
        got += r;
        if (got < (size_t)esp_transport_ws_get_read_payload_len(ws)) {
            if (got >= LINE_CAP - 1) { fail(id, NOT_WRITTEN, "oversized message"); return; }
            continue;
        }
        line[got] = '\0';
        got = 0;
        heard(id, line, text, SW_STT_SAID, &end);
        if (!first_us && text[0]) first_us = esp_timer_get_time();
    }
    if (!end_us) { fail(id, NOT_WRITTEN, "ended before the key was up"); return; }
    ESP_LOGI(TAG, "first words %lld ms, last %lld ms after the end", first_us ? (first_us - t0) / 1000 : -1LL,
             (esp_timer_get_time() - end_us) / 1000);
    settle(id, SW_STT_DONE, NULL);
}

static void stt_task(void *arg)
{
    (void)arg;
    uint8_t *chunk = heap_caps_malloc(SW_STT_CHUNK, MALLOC_CAP_SPIRAM);
    char *line = heap_caps_malloc(LINE_CAP, MALLOC_CAP_SPIRAM), *text = heap_caps_malloc(SW_STT_SAID, MALLOC_CAP_SPIRAM);
    for (uint32_t done = 0;;) {
        lock();
        uint32_t id = s_want;
        unlock();
        if (!id || id == done) { ulTaskNotifyTake(pdTRUE, portMAX_DELAY); continue; }
        done = id;
        esp_transport_handle_t ssl = esp_transport_ssl_init(), ws = ssl ? esp_transport_ws_init(ssl) : NULL;
        if (chunk && line && text && ws) {
            esp_transport_ssl_crt_bundle_attach(ssl, esp_crt_bundle_attach);
            esp_transport_ws_set_path(ws, SW_STT_PATH);
            listen(id, ws, chunk, line, text);
        } else fail(id, NOT_WRITTEN, "no memory");
        if (ws) { esp_transport_close(ws); esp_transport_destroy(ws); }
        if (ssl) esp_transport_destroy(ssl);
        if (text) wipe(text, SW_STT_SAID);
    }
}

/* ---- The session task's side ---- */

bool stopwatch_stt_start(void)
{
    if (!s_mux) return false;
    if (!s_ring.buf) s_ring.buf = heap_caps_malloc(SW_STT_RING, MALLOC_CAP_SPIRAM);
    if (!s_ring.buf) return false;
    if (!s_task && xTaskCreatePinnedToCoreWithCaps(stt_task, "sw_stt", 12 * 1024, NULL, 5, &s_task, tskNO_AFFINITY,
                                                   MALLOC_CAP_SPIRAM | MALLOC_CAP_8BIT) != pdPASS) {
        s_task = NULL;
        return false;
    }
    lock();
    s_want = s_last = s_last + 1 ? s_last + 1 : 1;
    s_ring.head = s_ring.count = 0;
    s_ending = s_fresh = false;
    s_state = SW_STT_LISTENING;
    s_show[0] = '\0';
    memset(&s_words, 0, sizeof(s_words));
    unlock();
    xTaskNotifyGive(s_task);
    return true;
}

size_t stopwatch_stt_audio(const uint8_t *pcm, size_t bytes)
{
    lock();
    size_t n = s_want && !s_ending ? sw_stt_ring_put(&s_ring, pcm, bytes) : bytes;
    unlock();
    return n;
}

void stopwatch_stt_finish(void) { lock(); s_ending = true; unlock(); }

void stopwatch_stt_cancel(void)
{
    if (!s_mux) return;
    lock();
    s_want = 0;
    s_state = SW_STT_OFF;
    s_show[0] = '\0';
    memset(&s_words, 0, sizeof(s_words));
    unlock();
}

sw_stt_state_t stopwatch_stt_poll(char *text, size_t cap, bool *fresh)
{
    lock();
    sw_stt_state_t state = s_state;
    *fresh = s_fresh;
    s_fresh = false;
    text[0] = '\0';
    if (state == SW_STT_DONE && s_words.cut) { state = SW_STT_FAILED; s_why = NOT_WRITTEN; }
    if (state == SW_STT_DONE) { if (sw_stt_whole(&s_words)) sw_stt_tidy(s_words.said, text, cap); }
    else if (state == SW_STT_FAILED) strlcpy(text, s_why, cap);
    else if (state == SW_STT_LISTENING) strlcpy(text, s_show, cap);
    unlock();
    return state;
}
