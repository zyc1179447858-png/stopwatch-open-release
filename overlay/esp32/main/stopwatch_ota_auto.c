/* Background auto-update for the pinned StopWatch OTA (user decision
 * 2026-12-11: keep updating on the road, no Settings trip).
 *
 * Checks the one baked-in public HTTPS endpoint 45 s after Wi-Fi first
 * comes up, then every 30 min while Wi-Fi is up. No manifest served
 * (404) is a silent no-op: Muse stages a manifest only when an update
 * is intended. Installs ONLY a strictly newer, exact-board image whose
 * manifest size/SHA-256 match and whose signature esp_ota_end() accepts
 * (own signing key, trusted digest taken from the running app -- no
 * secure boot, no eFuse), and only when not locked, no call or Wi-Fi
 * voice turn, battery >= 40% or charging, and not still pending
 * rollback verify -- re-checked live throughout the download, under
 * app.c's operation gate, with exponential backoff for a failed image.
 * Rollback is ESP-IDF's; USB is always recovery. */
#include "stopwatch_ota_auto.h"
#include "stopwatch_ota_config.h"
#include "stopwatch_ota_socket.h"

#if !SW_OTA_ENABLED
void stopwatch_ota_auto_start(void) {}
#else
#include "esp_log.h"
#include "esp_ota_ops.h"
#include "freertos/FreeRTOS.h"
#include "freertos/task.h"
#include "muse_passcode.h"
#include "muse_state.h"
#include "muse_voice.h"
#include "wifi_mgr.h"

static const char *TAG = "sw.ota.auto";

static sw_ota_conditions_t conditions(void)
{
    muse_power_t p = muse_state_power();
    sw_ota_conditions_t c = {
        .enabled = true,
        .locked = muse_passcode_locked(),
        .in_call = muse_voice_wifi_busy(),   /* call OR Wi-Fi PTT/text turn */
        .charging = p.charging || p.usb,
        .battery_pct = p.battery_pct,
    };
    return c;
}

static sw_ota_conditions_t conditions_live(void *unused)
{
    (void)unused;
    return conditions();   /* read again, every time the engine asks */
}

static bool pending_verify(void)
{
    const esp_partition_t *run = esp_ota_get_running_partition();
    esp_ota_img_states_t st;
    return run && esp_ota_get_state_partition(run, &st) == ESP_OK
           && st == ESP_OTA_IMG_PENDING_VERIFY;
}

/* Returns minutes until the next check. */
static int check_once(void)
{
    if (pending_verify()) {
        ESP_LOGI(TAG, "ota check skipped: rollback verify still pending");
        return 5;
    }
    sw_ota_conditions_t c = conditions();
    sw_ota_manifest_t offer;
    sw_ota_result_t r = stopwatch_ota_check(&c, &offer);
    if (r != SW_OTA_OK) {
        ESP_LOGI(TAG, "ota check: %s", sw_ota_result_text(r));
        return (r == SW_OTA_ERR_LOCKED || r == SW_OTA_ERR_IN_CALL
                || r == SW_OTA_ERR_BATTERY) ? 5 : 30;
    }
    ESP_LOGI(TAG, "ota update %s (%u B) accepted",
             offer.version, (unsigned)offer.size);
    c = conditions();
    r = stopwatch_ota_install_confirmed(&c, conditions_live, NULL);
    if (r != SW_OTA_OK) {
        /* Busy gate, synchronous start failure, conditions, backoff:
         * soon again, and never logged as installing. A backed-off
         * image costs one manifest fetch per check, no download. */
        ESP_LOGW(TAG, "ota install not started: %s", sw_ota_result_text(r));
        return r == SW_OTA_ERR_BACKOFF ? 30 : 5;
    }
    ESP_LOGI(TAG, "ota installing %s", offer.version);
    return 30;   /* official engine reboots on success, logs on failure */
}

/* (1.2.38) The 12 KB a check needs (TLS for the manifest; the download has its
 * own 16 KB ota.c task) are taken for that check only: they used to be held from
 * boot on, idle for 30 minutes at a time, out of the internal RAM everything
 * else shares. */
#define CHECK_STACK 12288
#define WAIT_STACK 3072
typedef struct { TaskHandle_t waiter; int mins; } check_t;

static void check_task(void *arg)
{
    check_t *job = arg;
    job->mins = check_once();
    xTaskNotifyGive(job->waiter);
    vTaskDelete(NULL);
}

static int check_in_its_own_task(void)
{
    static check_t job;   /* one at a time: the waiter below is the only caller */
    job = (check_t){ xTaskGetCurrentTaskHandle(), 5 };
    if (xTaskCreate(check_task, "sw_ota", CHECK_STACK, &job, 4, NULL) != pdPASS) {
        ESP_LOGW(TAG, "ota check put off 5 min: no room for its stack");
        return 5;
    }
    ulTaskNotifyTake(pdTRUE, portMAX_DELAY);
    return job.mins;
}

static void auto_task(void *arg)
{
    (void)arg;
    while (!wifi_mgr_is_connected()) vTaskDelay(pdMS_TO_TICKS(5000));
    ESP_LOGI(TAG, "wifi up; first ota check in 45 s");
    vTaskDelay(pdMS_TO_TICKS(45000));
    for (;;) {
        int mins = 5;
        if (wifi_mgr_is_connected()) mins = check_in_its_own_task();
        vTaskDelay(pdMS_TO_TICKS((TickType_t)mins * 60 * 1000));
    }
}

void stopwatch_ota_auto_start(void)
{
    if (xTaskCreate(auto_task, "sw_ota_wait", WAIT_STACK, NULL, 4, NULL) != pdPASS) {
        ESP_LOGE(TAG, "could not start ota auto-check task");
    }
}
#endif
