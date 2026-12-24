/* See stopwatch_ota_socket.h. Calls are stock ESP-IDF plus the official
 * updater, entered only through app.c's operation gate. */
#include "stopwatch_ota_socket.h"
#include "stopwatch_ota_config.h"
#include <string.h>

#if !SW_OTA_ENABLED
sw_ota_result_t stopwatch_ota_check(const sw_ota_conditions_t *c, sw_ota_manifest_t *o)
{ (void)c; (void)o; return SW_OTA_ERR_DISABLED; }
sw_ota_result_t stopwatch_ota_install_confirmed(const sw_ota_conditions_t *c,
                                                 sw_ota_conditions_fn live, void *live_user)
{ (void)c; (void)live; (void)live_user; return SW_OTA_ERR_DISABLED; }
#else
#include "app.h"              /* operation gate entry for the official engine */
#include "config_store.h"     /* NVS: failed-image backoff record */
#include "esp_timer.h"
#include "freertos/FreeRTOS.h"
#include "freertos/semphr.h"
#include "esp_app_desc.h"
#include "esp_http_client.h"
#include "esp_log.h"
#include "esp_crt_bundle.h"
static const char *TAG = "sw.ota";
static sw_ota_manifest_t s_offer;
static bool s_have_offer;
/* Failed-image backoff (ota_logic.h): sha+count in NVS, deadline on the
 * monotonic clock. Guarded, with the in-flight offer, by s_lock: the
 * auto task checks, the OTA task reports the terminal result. */
#define SW_OTA_FAIL_KEY "sw_ota_fail"
static SemaphoreHandle_t s_lock;
static sw_ota_backoff_t s_backoff;
static bool s_backoff_loaded;
static char s_inflight_sha[65];
static bool s_starting;          /* inside app_start_pinned_ota */
static bool s_early_valid;       /* terminal cb arrived while starting */
static ota_result_t s_early_result;
static sw_ota_conditions_fn s_live;
static void *s_live_user;

static int64_t now_s(void) { return esp_timer_get_time() / 1000000; }
static void lock_init(void) { if (!s_lock) s_lock = xSemaphoreCreateMutex(); }
static void lock(void) { if (s_lock) xSemaphoreTake(s_lock, portMAX_DELAY); }
static void unlock(void) { if (s_lock) xSemaphoreGive(s_lock); }

/* Caller holds s_lock. After a reboot the persisted count re-arms the
 * deadline from now, so a known-bad image is not retried at once. */
static void backoff_load_locked(void) {
    if (s_backoff_loaded) return;
    s_backoff_loaded = true;
    char text[80];
    if (config_get_str(SW_OTA_FAIL_KEY, text, sizeof(text))
        && sw_ota_backoff_parse(text, &s_backoff)) {
        s_backoff.next_try_s = now_s() + (int64_t)sw_ota_backoff_delay_s(s_backoff.failures);
        ESP_LOGI(TAG, "ota backoff restored: %u failure(s) of the same image",
                 (unsigned)s_backoff.failures);
    }
}
static bool backoff_allows(const char *sha) {
    lock_init(); lock(); backoff_load_locked();
    bool ok = sw_ota_backoff_allows(&s_backoff, sha, now_s());
    unlock();
    return ok;
}
static void backoff_record(const char *sha) {
    lock(); backoff_load_locked();
    sw_ota_backoff_record_failure(&s_backoff, sha, now_s());
    char text[80];
    bool have = sw_ota_backoff_format(&s_backoff, text, sizeof(text));
    unsigned failures = (unsigned)s_backoff.failures;
    uint32_t delay = sw_ota_backoff_delay_s(s_backoff.failures);
    unlock();
    if (have) config_set_str(SW_OTA_FAIL_KEY, text);
    ESP_LOGW(TAG, "ota image failed (%u); same image not retried for %u h",
             failures, (unsigned)(delay / 3600));
}
static bool still_allowed(void *unused) {
    (void)unused;
    return sw_ota_conditions_ok_now(s_live, s_live_user);
}

static sw_ota_conditions_t gated(const sw_ota_conditions_t *c) {
    sw_ota_conditions_t g = *c;
    g.enabled = c->enabled && SW_OTA_GATEWAY_HOST[0];
    return g;
}
typedef struct { char buf[1025]; size_t n; bool overflow; } sink_t;
static esp_err_t on_event(esp_http_client_event_t *e) {
    sink_t *s = e->user_data;
    if (e->event_id == HTTP_EVENT_ON_DATA) {
        if (e->data_len < 0 || s->n + (size_t)e->data_len > 1024) { s->overflow = true; return ESP_FAIL; }
        memcpy(s->buf + s->n, e->data, (size_t)e->data_len);
        s->n += (size_t)e->data_len;
    }
    return ESP_OK;
}
sw_ota_result_t stopwatch_ota_check(const sw_ota_conditions_t *c, sw_ota_manifest_t *offer) {
    s_have_offer = false;
    if (!c || !offer) return SW_OTA_ERR_FORMAT;
    sw_ota_conditions_t g = gated(c);
    sw_ota_result_t r = sw_ota_may_trigger(&g);
    if (r != SW_OTA_OK) return r;
    char url[160];
    if (!sw_ota_build_url(SW_OTA_GATEWAY_HOST, SW_OTA_GATEWAY_PORT,
                          SW_OTA_MANIFEST_PATH, url, sizeof(url))) return SW_OTA_ERR_SOURCE;
    sink_t sink = {0};
    esp_http_client_config_t cfg = {
        .url = url, .crt_bundle_attach = esp_crt_bundle_attach, /* public CA; exact baked host */
        .timeout_ms = 10000, .disable_auto_redirect = true, /* 3xx = failure */
        .event_handler = on_event, .user_data = &sink,
    };
    esp_http_client_handle_t h = esp_http_client_init(&cfg);
    if (!h) return SW_OTA_ERR_SOURCE;
    esp_err_t err = esp_http_client_perform(h);
    int status = err == ESP_OK ? esp_http_client_get_status_code(h) : -1;
    esp_http_client_cleanup(h);
    if (err != ESP_OK || status != 200 || sink.overflow) {
        ESP_LOGW(TAG, "manifest fetch failed (status %d)", status);
        return SW_OTA_ERR_SOURCE;
    }
    if (!sw_ota_parse_manifest(sink.buf, sink.n, &s_offer)) return SW_OTA_ERR_FORMAT;
    r = sw_ota_validate(&s_offer, esp_app_get_description()->version, SW_OTA_EXPECTED_BOARD);
    if (r != SW_OTA_OK) return r;
    if (!backoff_allows(s_offer.sha256_hex)) return SW_OTA_ERR_BACKOFF;
    s_have_offer = true;
    *offer = s_offer;
    return SW_OTA_OK;
}
/* Terminal result of an admitted install. Only a real download/install
 * failure (FAILED/REFUSED after the task started) feeds the backoff:
 * conditions changing mid-download is SKIPPED, and a synchronous
 * busy/OOM never reaches here as a started install. */
static void finish_install(ota_result_t result, const char *sha) {
    s_have_offer = false;
    if ((result == OTA_RESULT_FAILED || result == OTA_RESULT_REFUSED) && sha[0])
        backoff_record(sha);
}
static void done_cb(const ota_event_t *ev, void *user) {
    (void)user;
    ESP_LOGI(TAG, "ota result %d: %s", (int)ev->result, ev->detail ? ev->detail : "");
    lock();
    if (s_starting) {   /* synchronous, or a very fast task: install decides */
        s_early_valid = true;
        s_early_result = ev->result;
        unlock();
        return;
    }
    char sha[65];
    memcpy(sha, s_inflight_sha, sizeof(sha));
    s_inflight_sha[0] = '\0';
    unlock();
    finish_install(ev->result, sha);
}
sw_ota_result_t stopwatch_ota_install_confirmed(const sw_ota_conditions_t *c,
                                                 sw_ota_conditions_fn live, void *live_user) {
    if (!c || !live) return SW_OTA_ERR_FORMAT;
    sw_ota_conditions_t g = gated(c);
    sw_ota_result_t r = sw_ota_may_trigger(&g);  /* locked again = no install */
    if (r != SW_OTA_OK) return r;
    if (!s_have_offer) return SW_OTA_ERR_NO_OFFER;
    r = sw_ota_validate(&s_offer, esp_app_get_description()->version, SW_OTA_EXPECTED_BOARD);
    if (r != SW_OTA_OK) { s_have_offer = false; return r; }
    if (!backoff_allows(s_offer.sha256_hex)) return SW_OTA_ERR_BACKOFF;
    char url[160];
    if (!sw_ota_build_url(SW_OTA_GATEWAY_HOST, SW_OTA_GATEWAY_PORT,
                          SW_OTA_DOWNLOAD_PATH, url, sizeof(url))) return SW_OTA_ERR_SOURCE;
    s_live = live;
    s_live_user = live_user;
    ota_pinned_request_t req = { .cert_pem = NULL, /* public CA bundle */
                                 .expected_size = s_offer.size,
                                 .still_allowed = still_allowed };
    memcpy(req.expected_sha256, s_offer.sha256, 32);
    memcpy(req.expected_version, s_offer.version, sizeof(req.expected_version));
    lock_init(); lock();
    memcpy(s_inflight_sha, s_offer.sha256_hex, sizeof(s_inflight_sha));
    s_starting = true;
    s_early_valid = false;
    unlock();
    /* force does not exist on this path, and the operation gate (app.c)
     * is held for the whole install. Official engine: inactive slot,
     * board+chip+version pre-write, manifest size/SHA-256 during, live
     * conditions re-checked throughout, then esp_ota_end() signature,
     * only then boot switch + rollback watch. */
    app_ota_start_t started = app_start_pinned_ota(url, &req, done_cb, NULL);
    lock();
    s_starting = false;
    bool early = s_early_valid;
    ota_result_t early_result = s_early_result;
    char sha[65];
    memcpy(sha, s_inflight_sha, sizeof(sha));
    if (early || started == APP_OTA_BUSY) s_inflight_sha[0] = '\0';
    unlock();
    if (started == APP_OTA_BUSY) { s_have_offer = false; return SW_OTA_ERR_BUSY; }
    if (early) {
        /* Started and already finished: a real failure, backoff applies.
         * Not started: busy/OOM/refused synchronously, no backoff. */
        if (started == APP_OTA_STARTED) finish_install(early_result, sha);
        else s_have_offer = false;
        return SW_OTA_ERR_START_FAILED;
    }
    return started == APP_OTA_STARTED ? SW_OTA_OK : SW_OTA_ERR_START_FAILED;
}
#endif
