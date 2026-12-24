/* Local (1.2.37): see stopwatch_photo.h. */
#include "stopwatch_photo.h"
#if STOPWATCH_PHOTO_ENABLE
#include <stdatomic.h>
#include <stdio.h>
#include <string.h>
#include "esp_heap_caps.h"
#include "esp_http_client.h"
#include "esp_log.h"
#include "esp_wifi.h"
#include "freertos/FreeRTOS.h"
#include "freertos/task.h"
#include "muse_passcode.h"
#include "muse_state.h"
#include "muse_ui.h"
#include "nvs.h"
#include "stopwatch_photo_core.h"

static const char *TAG = "sw_photo";
static atomic_bool s_busy;

static void wipe(void *p, size_t n) { volatile uint8_t *b = p; while (n--) *b++ = 0; }

static bool draw_strip(void *ctx, int y, int rows, const uint8_t *px)
{
    (void)ctx;
    if (muse_passcode_locked()) return false;   /* locked mid-way: stop, and it goes */
    return muse_ui_image_draw(0, y, SW_PHOTO_PX, rows, (const uint16_t *)px);
}

/* The lights' gateway (SWPROV HA: host, port, key, home SSID). On another
 * network the key is never sent. */
static bool gateway(char *host, size_t hn, uint16_t *port, char *key, size_t kn)
{
    nvs_handle_t h;
    char ssid[33] = "";
    size_t n;
    if (nvs_open("sw_ha", NVS_READONLY, &h) != ESP_OK) return false;
    bool ok = (n = hn, nvs_get_str(h, "host", host, &n) == ESP_OK) && (n = kn, nvs_get_str(h, "key", key, &n) == ESP_OK) &&
              (n = sizeof(ssid), nvs_get_str(h, "ssid", ssid, &n) == ESP_OK) && nvs_get_u16(h, "port", port) == ESP_OK;
    nvs_close(h);
    wifi_ap_record_t ap;
    ok = ok && esp_wifi_sta_get_ap_info(&ap) == ESP_OK && !strncmp((const char *)ap.ssid, ssid, sizeof(ap.ssid));
    wipe(ssid, sizeof(ssid));
    return ok;
}

static void fetch_task(void *arg)
{
    (void)arg;
    char host[64], key[129], url[112];
    uint16_t port = 0;
    const char *say = "Photo failed";
    uint8_t *strip = heap_caps_malloc(SW_PHOTO_STRIP, MALLOC_CAP_SPIRAM), *buf = heap_caps_malloc(4096, MALLOC_CAP_SPIRAM);
    esp_http_client_handle_t c = NULL;
    bool drew = false;
    if (!strip || !buf || !gateway(host, sizeof(host), &port, key, sizeof(key))) { say = "Photo on phone"; goto done; }
    snprintf(url, sizeof(url), "http://%s:%u/sw/photo/latest", host, (unsigned)port);
    esp_http_client_config_t cfg = { .url = url, .timeout_ms = 8000, .disable_auto_redirect = true, .buffer_size = 1024 };
    c = esp_http_client_init(&cfg);
    if (c) esp_http_client_set_header(c, "X-StopWatch-Key", key);
    wipe(key, sizeof(key));
    if (!c || esp_http_client_open(c, 0) != ESP_OK) goto done;
    long long len = esp_http_client_fetch_headers(c);
    int status = esp_http_client_get_status_code(c);
    if (status == 204 || status == 404) { say = "Photo on phone"; goto done; }   /* the gateway has none for us */
    if (status != 200 || !sw_photo_length_ok(len)) { ESP_LOGW(TAG, "gateway: HTTP %d, %lld bytes", status, len); goto done; }
    sw_photo_rx_t rx;
    sw_photo_rx_init(&rx, strip);
    for (int r; (r = esp_http_client_read(c, (char *)buf, 4096)) > 0;) {
        drew = true;
        if (!sw_photo_rx_feed(&rx, buf, (size_t)r, draw_strip, NULL)) break;
    }
    if (sw_photo_rx_done(&rx)) {
        muse_ui_image_done();
        muse_ui_image_hide_after(SW_PHOTO_SHOW_MS);
        say = NULL;
        ESP_LOGI(TAG, "picture shown");
    }
done:
    if (say && drew) muse_ui_image_hide();   /* never half a picture */
    if (say && !muse_passcode_locked()) muse_state_set_hint(say);
    if (c) esp_http_client_cleanup(c);
    wipe(key, sizeof(key));
    heap_caps_free(strip);
    heap_caps_free(buf);
    atomic_store(&s_busy, false);
    vTaskDelete(NULL);
}

bool stopwatch_photo_fetch(void)
{
    if (muse_passcode_locked() || atomic_exchange(&s_busy, true)) return false;
    /* Its stack in internal RAM: gateway() reads NVS, which aborts on a PSRAM stack. */
    if (xTaskCreate(fetch_task, "sw_photo", 6 * 1024, NULL, 3, NULL) != pdPASS) {
        atomic_store(&s_busy, false);
        return false;
    }
    return true;
}
#else
bool stopwatch_photo_fetch(void) { return false; }
#endif
