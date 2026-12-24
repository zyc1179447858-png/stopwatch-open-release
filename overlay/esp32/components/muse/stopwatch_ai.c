/* The wearer's own AI; see stopwatch_ai.h. The voice task begins, ends and
 * cancels turns; each turn's asking is a task of its own that ends with it.
 * s_gen says whose turn it is: whatever an older task brings is dropped.
 * Nothing said, no reply and no part of the key is ever logged. */
#include "stopwatch_ai.h"

#include <stdatomic.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#include "cJSON.h"
#include "esp_attr.h"
#include "esp_heap_caps.h"
#include "esp_http_client.h"
#include "esp_log.h"
#include "esp_timer.h"
#include "freertos/FreeRTOS.h"
#include "freertos/idf_additions.h"
#include "freertos/semphr.h"
#include "freertos/stream_buffer.h"
#include "freertos/task.h"
#include "muse_audio.h"
#include "muse_chat_priv.h"
#include "muse_passcode.h"
#include "muse_review.h"
#include "nvs.h"
#include "stopwatch_ai_core.h"
#include "stopwatch_ha.h"
#include "stopwatch_proximity.h"
#include "stopwatch_speak.h"
#include "stopwatch_t2s.h"

static const char *TAG = "sw_ai";
#define PCM_MAX (MUSE_AUDIO_RATE * 2 * 16)   /* a press is 15 s at most (MAX_SECS, muse_voice.c) */
#define HEARD_MAX 2048
#define REPLY_MAX (16 * 1024)
#define JSON_MAX (64 * 1024)                 /* the gateway sends \uXXXX: 6 bytes for 3 */
#define OUT_BYTES (64 * 1024)                /* 2 s of speech ahead of the speaker */
#define PIECE 2048
#define IO_MS 5000                           /* to connect, or for one piece to go */
#define SLICE_MS 500                         /* how soon a cancelled turn is noticed */
#define ANSWER_MS 120000                     /* the gateway's own limits are inside this */
#define SOUND_MS 70000
#define STACK 8192

typedef struct {
    uint32_t gen, review;
    uint8_t *wav;       /* header and speech; the task frees it once it has gone */
    size_t bytes;
    char id[17];
} job_t;

static bool s_on;                     /* set once, at boot */
static atomic_bool s_worked;
static SemaphoreHandle_t s_mux;       /* s_gen's changes, and what an asking task writes */
static atomic_uint_least32_t s_gen;   /* only the voice task changes it */
static StreamBufferHandle_t s_out;    /* 16 kHz; written under s_mux and never waited on there */
static job_t s_job;                   /* voice task: the turn being recorded */
EXT_RAM_BSS_ATTR static char s_heard[HEARD_MAX], s_reply[REPLY_MAX];
static const char *s_why;
static bool s_ev_heard, s_ev_sent, s_ev_reply, s_ev_end;   /* not yet given to the voice task */
static uint32_t s_total;              /* frames of this reply's sound */
static atomic_uint_least32_t s_aloud, s_hushed;            /* turns */
static atomic_bool s_coming;          /* more of the sound is; after that up to 2 s wait in s_out */

static void lock(void) { xSemaphoreTake(s_mux, portMAX_DELAY); }
static void unlock(void) { xSemaphoreGive(s_mux); }
/* True with s_mux held, if the turn is still this one. */
static bool mine(uint32_t gen)
{
    lock();
    if (gen == atomic_load(&s_gen)) return true;
    unlock();
    return false;
}
static bool gone(uint32_t gen) { return gen != atomic_load(&s_gen); }

void stopwatch_ai_init(void)
{
    nvs_handle_t h;
    uint8_t v = 0;
    if (nvs_open("sw_ai", NVS_READONLY, &h) == ESP_OK) {
        if (nvs_get_u8(h, "on", &v) != ESP_OK) v = 0;
        nvs_close(h);
    }
    if (v != 1) return;
    s_mux = xSemaphoreCreateMutex();
    s_out = xStreamBufferCreateWithCaps(OUT_BYTES, 1, MALLOC_CAP_SPIRAM);
    ESP_ERROR_CHECK(s_mux ? ESP_OK : ESP_ERR_NO_MEM);
    s_on = true;   /* even with no s_out: what is said must not go to Muse instead */
    ESP_LOGI(TAG, "hold-to-talk goes to the home gateway's AI");
}

bool stopwatch_ai_on(void) { return s_on; }
bool stopwatch_ai_worked(void) { return atomic_load(&s_worked); }

bool stopwatch_ai_store(bool on)
{
    nvs_handle_t h;
    if (nvs_open("sw_ai", NVS_READWRITE, &h) != ESP_OK) return false;
    bool ok = nvs_set_u8(h, "on", on) == ESP_OK && nvs_commit(h) == ESP_OK;
    nvs_close(h);
    return ok;
}

/* ---- The asking task ---- */

static void finish(uint32_t gen, const char *why)
{
    if (!mine(gen)) return;
    s_why = why;
    s_ev_end = true;
    unlock();
}

static esp_http_client_handle_t open_signed(const sw_ha_signed_t *q, bool post, size_t bytes)
{
    esp_http_client_config_t cfg = { .url = q->url, .timeout_ms = IO_MS, .buffer_size = PIECE,
                                     .method = post ? HTTP_METHOD_POST : HTTP_METHOD_GET };
    esp_http_client_handle_t c = esp_http_client_init(&cfg);
    if (!c) return NULL;
    esp_http_client_set_header(c, "X-Timestamp", q->ts);
    esp_http_client_set_header(c, "X-Nonce", q->nonce);
    esp_http_client_set_header(c, "X-Signature", q->sig);
    if (post) esp_http_client_set_header(c, "Content-Type", "audio/wav");
    if (esp_http_client_open(c, (int)bytes) == ESP_OK) return c;
    esp_http_client_cleanup(c);
    return NULL;
}

/* The status, or -1: no answer by `until`, or the turn is over. */
static int wait_status(esp_http_client_handle_t c, uint32_t gen, int64_t until)
{
    esp_http_client_set_timeout_ms(c, SLICE_MS);
    for (;;) {
        int64_t got = esp_http_client_fetch_headers(c);
        if (got >= 0) return esp_http_client_get_status_code(c);
        if (got != -ESP_ERR_HTTP_EAGAIN || gone(gen) || esp_timer_get_time() > until) return -1;
    }
}

/* Fills buf unless the body ends first. -1: it broke off, or the turn is over. */
static int read_full(esp_http_client_handle_t c, uint32_t gen, int64_t until, void *buf, int want)
{
    int n = 0;
    while (n < want) {
        int got = esp_http_client_read(c, (char *)buf + n, want - n);
        if (gone(gen) || esp_timer_get_time() > until) return -1;
        if (got == -ESP_ERR_HTTP_EAGAIN) continue;
        if (got < 0) return -1;
        if (!got) break;
        n += got;
    }
    return n;
}

static const char *text_of(const cJSON *j, const char *key)
{
    const cJSON *v = cJSON_GetObjectItemCaseSensitive(j, key);
    return cJSON_IsString(v) && v->valuestring[0] ? v->valuestring : NULL;
}

/* What came back: shown, and kept for paging. NULL: there is a reply. */
static const char *take_answer(job_t *j, int status, const char *body)
{
    cJSON *js = cJSON_Parse(body);
    const char *heard = text_of(js, "heard"), *reply = text_of(js, "reply"), *id = text_of(js, "id");
    const char *why = sw_ai_why(status, text_of(js, "code"));
    if (!why && (!reply || !sw_ai_id_ok(id))) why = "AI failed";
    if (mine(j->gen)) {
        if (heard) {
            sw_ai_copy(s_heard, sizeof(s_heard), heard);
            sw_t2s_inplace(s_heard);
            s_ev_heard = true;
        }
        if (!why) {
            sw_ai_copy(s_reply, sizeof(s_reply), reply);
            sw_t2s_inplace(s_reply);
            muse_review_store_complete(j->review, s_reply, strlen(reply) >= sizeof(s_reply));
            strlcpy(j->id, id, sizeof(j->id));
            s_ev_reply = true;
            atomic_store(&s_worked, true);
        }
        unlock();
    }
    cJSON_Delete(js);
    return why;
}

static const char *ask(job_t *j)
{
    sw_ha_signed_t q;
    sw_ai_wav_header(j->wav, (uint32_t)j->bytes, MUSE_AUDIO_RATE);
    /* As for Muse (stopwatch_owner_proven, muse_chat_session.cpp): with trusted
     * devices set up, one of them is near or nothing is sent. */
    for (int64_t until = esp_timer_get_time() + SW_PROX_OWNER_WAIT_MS * 1000LL; !stopwatch_proximity_owner_near();) {
        if (gone(j->gen)) return NULL;
        if (esp_timer_get_time() > until) {
            stopwatch_proximity_owner_unproven(MUSE_PASS_WHY_TALK);
            return "Not sent, unlock first";
        }
        vTaskDelay(pdMS_TO_TICKS(50));
    }
    const char *why = sw_ai_home_why(stopwatch_ha_sign("POST", "/v1/talk", j->wav, SW_AI_WAV_HDR + j->bytes, NULL, 0, &q));
    if (why) return why;
    if (muse_passcode_locked()) return "Not sent, unlock first";
    if (gone(j->gen)) return NULL;

    esp_http_client_handle_t c = open_signed(&q, true, SW_AI_WAV_HDR + j->bytes);
    if (!c) return sw_ai_why(-1, NULL);
    int64_t t0 = esp_timer_get_time(), until = t0 + ANSWER_MS * 1000LL;
    size_t all = SW_AI_WAV_HDR + j->bytes, n = 0;
    while (n < all && !gone(j->gen)) {
        int put = esp_http_client_write(c, (const char *)j->wav + n, all - n < PIECE ? (int)(all - n) : PIECE);
        if (put <= 0) break;
        n += (size_t)put;
    }
    int status = -1;
    char *body = NULL;
    if (n == all) {
        free(j->wav);
        j->wav = NULL;
        if (mine(j->gen)) { s_ev_sent = true; unlock(); }
        status = wait_status(c, j->gen, until);
        body = heap_caps_malloc(JSON_MAX, MALLOC_CAP_SPIRAM);
        int got = status > 0 && body ? read_full(c, j->gen, until, body, JSON_MAX - 1) : -1;
        if (got < 0) status = -1;
        if (body) body[got < 0 ? 0 : got] = '\0';
    }
    esp_http_client_cleanup(c);
    ESP_LOGI(TAG, "%u bytes of speech: HTTP %d in %lld ms", (unsigned)all, status, (esp_timer_get_time() - t0) / 1000);
    why = body ? take_answer(j, status, body) : sw_ai_why(-1, NULL);
    free(body);
    return why;
}

static bool quiet(uint32_t gen) { return gone(gen) || atomic_load(&s_hushed) == gen || !stopwatch_speak_allowed(); }

/* To the speaker's buffer, at its pace. False: nobody wants the rest. */
static bool play(uint32_t gen, const int16_t *pcm, size_t frames)
{
    size_t bytes = frames * sizeof(*pcm), n = 0;
    while (n < bytes) {
        if (quiet(gen) || !mine(gen)) return false;
        size_t room = xStreamBufferSpacesAvailable(s_out) & ~(size_t)1;
        if (room > bytes - n) room = bytes - n;
        if (room) n += xStreamBufferSend(s_out, (const uint8_t *)pcm + n, room, 0);
        unlock();
        if (n < bytes) vTaskDelay(pdMS_TO_TICKS(20));
    }
    return true;
}

/* Whatever goes wrong here, the reply is on the screen already: the turn then
 * ends as a silent one does, and the gateway's window says why. */
static void aloud(const job_t *j)
{
    sw_ha_signed_t q;
    char path[48];
    snprintf(path, sizeof(path), "/v1/talk/%s/audio", j->id);
    if (quiet(j->gen) || stopwatch_ha_sign("GET", path, NULL, 0, NULL, 0, &q)) return;
    esp_http_client_handle_t c = open_signed(&q, false, 0);
    int16_t *in = heap_caps_malloc(PIECE, MALLOC_CAP_SPIRAM);
    int16_t *out = heap_caps_malloc(SW_AI_RS_ROOM(PIECE / 2, 8000) * sizeof(int16_t), MALLOC_CAP_SPIRAM);
    uint8_t head[SW_AI_WAV_HDR];
    uint32_t bytes = 0, left = 0;
    sw_ai_rs_t rs = { 0 };
    int64_t until = esp_timer_get_time() + SOUND_MS * 1000LL;
    int status = c && in && out ? wait_status(c, j->gen, until) : -1;
    if (status == 200 && read_full(c, j->gen, until, head, sizeof(head)) == sizeof(head) &&
        sw_ai_wav_read(head, &bytes, &rs.rate) && mine(j->gen)) {
        s_total = (uint32_t)((uint64_t)(bytes / 2) * MUSE_AUDIO_RATE / rs.rate);
        atomic_store(&s_coming, true);
        atomic_store(&s_aloud, j->gen);
        unlock();
        for (left = bytes; left;) {
            int want = left < PIECE ? (int)left : PIECE;
            /* From here it comes as fast as it is said: each piece has its own time to come. */
            int got = read_full(c, j->gen, esp_timer_get_time() + IO_MS * 1000LL, in, want);
            if (got < 2 || !play(j->gen, out, sw_ai_resample(&rs, in, (size_t)got / 2, out))) break;
            left = got < want ? 0 : left - (uint32_t)got;
        }
        if (mine(j->gen)) { atomic_store(&s_coming, false); unlock(); }
    }
    ESP_LOGI(TAG, "sound: HTTP %d, %u bytes, %u left", status, (unsigned)bytes, (unsigned)left);
    if (c) esp_http_client_cleanup(c);
    free(in);
    free(out);
}

static void ask_task(void *arg)
{
    job_t j = *(job_t *)arg;
    free(arg);
    const char *why = ask(&j);
    free(j.wav);
    if (!why && j.id[0]) aloud(&j);
    finish(j.gen, why);
    vTaskDelete(NULL);
}

/* ---- The voice task's side ---- */

static void new_turn(void)
{
    lock();
    uint32_t gen = atomic_load(&s_gen) + 1;
    atomic_store(&s_gen, gen ? gen : 1);
    s_ev_heard = s_ev_sent = s_ev_reply = s_ev_end = false;
    s_heard[0] = s_reply[0] = '\0';
    s_why = NULL;
    s_total = 0;
    if (s_out) xStreamBufferReset(s_out);   /* never waited on: the voice task is its only reader */
    unlock();
    free(s_job.wav);
    s_job = (job_t){ .gen = atomic_load(&s_gen) };
}

void stopwatch_ai_begin(void)
{
    new_turn();
    s_job.review = muse_review_turn();
    s_job.wav = s_out ? heap_caps_malloc(SW_AI_WAV_HDR + PCM_MAX, MALLOC_CAP_SPIRAM) : NULL;
    if (!s_job.wav) finish(s_job.gen, "Out of memory");
}

size_t stopwatch_ai_audio(const int16_t *pcm, size_t frames)
{
    size_t n = frames * sizeof(*pcm);
    if (n > PCM_MAX - s_job.bytes) n = PCM_MAX - s_job.bytes;
    if (s_job.wav) {
        memcpy(s_job.wav + SW_AI_WAV_HDR + s_job.bytes, pcm, n);
        s_job.bytes += n;
    }
    return frames;
}

void stopwatch_ai_end(void)
{
    if (!s_job.wav) return;   /* begin() has said why */
    job_t *j = malloc(sizeof(*j));
    if (j) *j = s_job;
    /* An internal stack: the home check reads NVS. */
    if (j && xTaskCreate(ask_task, "sw_ai", STACK, j, 4, NULL) == pdPASS) {
        s_job.wav = NULL;   /* the task's now */
        return;
    }
    free(j);
    free(s_job.wav);
    s_job.wav = NULL;
    finish(s_job.gen, "Out of memory");
}

void stopwatch_ai_cancel(void) { new_turn(); }

muse_hatch_ev_t stopwatch_ai_event(char *text, size_t cap)
{
    muse_hatch_ev_t ev = MUSE_HATCH_EV_NONE;
    if (cap) text[0] = '\0';
    lock();
    if (s_ev_heard) {
        s_ev_heard = false;
        muse_hatch_tail_words(s_heard, text, cap);
        ev = MUSE_HATCH_EV_HEARD;
    } else if (s_ev_sent) {
        s_ev_sent = false;
        ev = MUSE_HATCH_EV_SENT;
    } else if (s_ev_reply) {
        s_ev_reply = false;
        sw_ai_copy(text, cap, s_reply);
        ev = MUSE_HATCH_EV_REPLY;
    } else if (s_ev_end) {
        s_ev_end = false;
        if (s_why) strlcpy(text, s_why, cap);
        ev = s_why ? MUSE_HATCH_EV_ERROR : MUSE_HATCH_EV_DONE;
    }
    unlock();
    return ev;
}

bool stopwatch_ai_heard(char *out, size_t cap)
{
    lock();
    bool any = s_heard[0];
    if (any) sw_ai_copy(out, cap, s_heard);
    unlock();
    return any;
}

/* The opening page: later ones are turned by hand, from muse_review's copy. */
bool stopwatch_ai_caption(char *out, size_t cap)
{
    lock();
    bool any = s_reply[0] && muse_hatch_caption_at(s_reply, 0, out, cap);
    unlock();
    return any;
}

float stopwatch_ai_progress(size_t played, int *message)
{
    lock();
    uint32_t total = s_total;
    unlock();
    if (message) *message = total ? 0 : -1;
    return !total ? 0 : played < total ? (float)played / total : 1;
}

size_t stopwatch_ai_read(int16_t *pcm, size_t frames, int wait_ms)
{
    if (!s_out) {
        vTaskDelay(pdMS_TO_TICKS(wait_ms));
        return 0;
    }
    size_t got = xStreamBufferReceive(s_out, pcm, frames * sizeof(*pcm), pdMS_TO_TICKS(wait_ms)) / sizeof(*pcm);
    /* Told to stop with up to 2 s still waiting here: quiet now, not in 2 s. */
    if (got && quiet(atomic_load(&s_gen))) memset(pcm, 0, got * sizeof(*pcm));
    return got;
}

bool stopwatch_ai_hush(void)
{
    uint32_t gen = atomic_load(&s_gen);
    if (!gen || atomic_load(&s_aloud) != gen || atomic_load(&s_hushed) == gen) return false;
    if (!atomic_load(&s_coming) && xStreamBufferIsEmpty(s_out)) return false;   /* all said: the tap is for something else */
    atomic_store(&s_hushed, gen);
    return true;
}
