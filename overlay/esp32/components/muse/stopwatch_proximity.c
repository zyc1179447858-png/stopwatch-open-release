#include "stopwatch_proximity.h"
#include <stdatomic.h>
#include <stdio.h>
#include <string.h>
#if STOPWATCH_PROXIMITY_ENABLE
#include "aes/esp_aes.h"
#include "esp_log.h"
#include "esp_timer.h"
#include "freertos/FreeRTOS.h"
#include "freertos/semphr.h"
#include "freertos/task.h"
#include "host/ble_gap.h"
#include "host/ble_hs.h"
#include "muse_passcode.h"
#include "muse_link.h"
#include "muse_settings.h"
#include "muse_voice.h"
#include "nvs.h"
#include "stopwatch_lock_log.h"
#include "stopwatch_motion.h"
#include "muse_state.h"

static const char *TAG = "sw_prox";
static SemaphoreHandle_t s_mu;
static sw_prox_core_t s_core;
static uint8_t s_irk[2][16];
static bool s_have[2], s_task, s_seen[2];
static atomic_bool s_scanning;          /* the host task ends it, ours starts it */
static _Atomic int64_t s_measure_until; /* stopwatch_proximity_measure */
static _Atomic int64_t s_asked_until;   /* someone waits for a sighting: no rest */
static int s_rssi[2];
static uint8_t s_cache[2][6];   /* last resolved RPA per slot: skip repeat AES */
static bool s_cached[2];
static sw_lock_log_t s_log;         /* under s_mu */
static int64_t s_was_at, s_was_heard, s_was_near, s_was_still;   /* under s_mu: the state the last disarm cleared, for the note */
static atomic_int s_lock_why;       /* set just before we lock or tell the passcode to; taken by the note */
static atomic_bool s_scan_failed;   /* last wanted scan could not run: not absence evidence */

static int64_t now_ms(void) { return esp_timer_get_time() / 1000; }
static void lock(void) { if (s_mu) xSemaphoreTake(s_mu, portMAX_DELAY); }
static void unlock(void) { if (s_mu) xSemaphoreGive(s_mu); }
static bool any_irk(void) { return s_have[0] || s_have[1]; }

/* (1.2.37) The Bluetooth stack itself, up and silent from boot on this board
 * (main/app.c). Not muse_settings_ble_on(): that is Settings > "Phone setup",
 * which the keeper turns off at every boot once the watch is set up, so the
 * two trusted devices would never be looked for after a restart. */
static bool radio_on(void) { return muse_link_ble_started(); }

/* Which of our two reasons a LOCK decision is; under s_mu. */
static void why_lock(int64_t now)
{
    atomic_store(&s_lock_why, now - s_core.pin_ms >= SW_PROX_MAX_UNLOCK_MS               ? SW_LOCK_WHY_12H
                              : s_core.ask_until_ms && now >= s_core.ask_until_ms         ? SW_LOCK_WHY_HAND
                              : now - s_core.heard_ms >= SW_PROX_ABSENT_LOCK_MS           ? SW_LOCK_WHY_AWAY
                                                                                          : SW_LOCK_WHY_WEAK);
}

static bool aes128(const uint8_t key[16], const uint8_t in[16], uint8_t out[16])
{
    esp_aes_context c;
    esp_aes_init(&c);
    bool ok = esp_aes_setkey(&c, key, 128) == 0 && esp_aes_crypt_ecb(&c, ESP_AES_ENCRYPT, in, out) == 0;
    esp_aes_free(&c);
    return ok;
}

/* NimBLE host task. No address, payload or key is ever logged. */
static int scan_event(struct ble_gap_event *ev, void *arg)
{
    (void)arg;
    if (ev->type == BLE_GAP_EVENT_DISC_COMPLETE) { s_scanning = false; return 0; }
    if (ev->type != BLE_GAP_EVENT_DISC) return 0;
    const bool measure = now_ms() < atomic_load(&s_measure_until);
    if (ev->disc.rssi < SW_PROX_RSSI_HEARD_DBM && !measure) return 0;
    if ((ev->disc.addr.val[5] & 0xC0) != 0x40) return 0;   /* RPA only */
    bool ours = false;
    lock();
    for (int i = 0; i < 2; i++) {
        if (!s_have[i]) continue;
        bool hit = (s_cached[i] && !memcmp(s_cache[i], ev->disc.addr.val, 6)) ||
                   sw_prox_rpa_resolves(s_irk[i], ev->disc.addr.val, aes128);
        if (!hit) continue;
        ours = true;
        memcpy(s_cache[i], ev->disc.addr.val, 6);
        s_cached[i] = true;
        if (!s_seen[i] || ev->disc.rssi > s_rssi[i]) s_rssi[i] = ev->disc.rssi;
        s_seen[i] = true;
        sw_prox_core_sight(&s_core, now_ms(), ev->disc.rssi);   /* (1.2.43) at once: a lock can be decided before our task looks */
    }
    unlock();
    /* A number and nothing else: not whose, not which, no address. */
    if (ours && measure) printf("SWPROX RSSI %d\n", (int)ev->disc.rssi);
    return 0;
}

void stopwatch_proximity_measure(bool on)
{
    atomic_store(&s_measure_until, on ? now_ms() + SW_PROX_MEASURE_MS : 0);
}

/* Only a cancel that went through ends it: else it is tried again next tick. */
static bool scan_stop(void)
{
    const int rc = ble_gap_disc_cancel();
    if (rc == 0 || rc == BLE_HS_EALREADY) s_scanning = false;
    else ESP_LOGW(TAG, "scan did not stop rc=%d", rc);
    return !s_scanning;
}

/* all: listen without a pause, for the few seconds an answer is waited for. */
static void scan_set(bool want, bool all)
{
    static bool was_all;
    if (!ble_hs_synced()) s_scanning = false;   /* stack stopped/restarting */
    if (want && s_scanning && all != was_all && !scan_stop()) return;
    if (want == s_scanning) return;
    if (!want) { scan_stop(); return; }
    if (!ble_hs_synced() || ble_gap_disc_active()) {   /* stack off, or not our scan */
        atomic_store(&s_scan_failed, true);
        return;
    }
    uint8_t own = 0;
    if (ble_hs_id_infer_auto(0, &own) != 0) { atomic_store(&s_scan_failed, true); return; }
    struct ble_gap_disc_params p = { .itvl = BLE_GAP_SCAN_ITVL_MS(SW_PROX_SCAN_ITVL_MS),
                                     .window = BLE_GAP_SCAN_WIN_MS(all ? SW_PROX_SCAN_ITVL_MS : SW_PROX_SCAN_WINDOW_MS),
                                     .filter_duplicates = 0, .passive = 1 };
    int rc = ble_gap_disc(own, BLE_HS_FOREVER, &p, scan_event, NULL);
    s_scanning = rc == 0;
    was_all = all;
    atomic_store(&s_scan_failed, rc != 0);
    if (rc) ESP_LOGW(TAG, "passive scan refused rc=%d (official lock rules until it runs)", rc);
}

static void task(void *arg)
{
    (void)arg;
    int64_t eval_at = now_ms() + SW_PROX_EVAL_MS, looked = now_ms();
    for (;;) {
        vTaskDelay(pdMS_TO_TICKS(SW_PROX_POLL_MS));
        bool call = muse_voice_in_call();
        bool busy = call || muse_passcode_busy();   /* shared predicate: turns too, not just calls */
        /* (1.2.42) Moved, or used, since the last tick. The sensor only while on guard; the bus is not under our lock. */
        lock();
        bool guard = s_core.armed;
        unlock();
        int mg = guard ? stopwatch_motion_mg() : -1;
        const int64_t since = now_ms() - looked;   /* not the tick's length: a slow bus makes it longer */
        looked += since;
        bool used = muse_state_idle_secs() * 1000 < since + 100;
        if (mg >= 0 && now_ms() < atomic_load(&s_measure_until)) printf("SWPROX MOVE %d\n", mg);
        lock();
        if (!radio_on()) sw_prox_core_disarm(&s_core);   /* BLE off: official rules */
        bool armed = s_core.armed;
        sw_prox_decision_t d = SW_PROX_INACTIVE;
        int64_t now = now_ms();
        sw_prox_core_motion(&s_core, now, mg >= SW_PROX_MOVE_MG, used, busy);
        bool measure = now < atomic_load(&s_measure_until);
        bool asked = now < atomic_load(&s_asked_until);
        bool rest = sw_prox_core_resting(&s_core, now) && !busy && !measure && !asked;
        if (rest) {   /* not scanning: nothing to miss; a late one is in the core already */
            eval_at = now + SW_PROX_EVAL_MS;
            s_seen[0] = s_seen[1] = false;
        }
        /* A clear sighting needs no full window: the scan stops that much sooner. */
        bool clear = false;
        for (int i = 0; i < 2; i++) clear = clear || (s_seen[i] && s_rssi[i] >= (sw_prox_core_asking(&s_core) ? SW_PROX_RSSI_HAND_DBM : SW_PROX_RSSI_ENTER_DBM));
        if (armed && !rest && (clear || now >= eval_at)) {
            eval_at = now + SW_PROX_EVAL_MS;
            d = sw_prox_core_observe(&s_core, now, s_seen, s_rssi, busy, !atomic_load(&s_scan_failed));
            if (!busy) sw_lock_log_heard(&s_log, s_seen, s_rssi);
            s_seen[0] = s_seen[1] = false;
            rest = sw_prox_core_resting(&s_core, now) && !busy && !measure && !asked;
        } else if (armed) {
            d = sw_prox_core_tick(&s_core, now, busy, !atomic_load(&s_scan_failed));
        }
        bool all = asked || (sw_prox_core_asking(&s_core) && !busy);   /* a turn needs the air */
        unlock();
        scan_set(armed && !rest && !call && radio_on() && !muse_passcode_locked(), all);
        if (d == SW_PROX_LOCK) {
            /* (1.2.43) Asked again under the passcode's own mutex: a call, a code typed or a sighting since then counts. */
            if (muse_passcode_proximity_lock()) ESP_LOGI(TAG, "neither trusted device near: locked");
        }
    }
}

static void task_start(void)
{
    if (!s_task && any_irk()) {
        s_task = xTaskCreate(task, "sw_prox", 4096, NULL, 4, NULL) == pdPASS;
        if (!s_task) ESP_LOGW(TAG, "proximity task could not start: official lock rules");
    }
}

void stopwatch_proximity_init(void)
{
    if (!s_mu) s_mu = xSemaphoreCreateMutex();
    nvs_handle_t h;
    if (nvs_open("sw_prox", NVS_READONLY, &h) == ESP_OK) {
        const char *names[2] = { "irk0", "irk1" };
        for (int i = 0; i < 2; i++) {
            size_t n = 16;
            s_have[i] = nvs_get_blob(h, names[i], s_irk[i], &n) == ESP_OK && n == 16;
            if (!s_have[i]) memset(s_irk[i], 0, 16);
        }
        nvs_close(h);
    }
    sw_prox_core_init(&s_core);   /* boot: disarmed, PIN first, always */
    ESP_LOGI(TAG, "proximity %s", any_irk() ? "configured (PIN first)" : "off (no IRK)");
    task_start();
}

void stopwatch_proximity_pin_unlocked(void)
{
    lock();
    if (any_irk()) sw_prox_core_pin_unlocked(&s_core, now_ms());
    unlock();
}

void stopwatch_proximity_disarm(void)
{
    lock();
    if (s_core.armed) {
        s_was_at = now_ms();
        s_was_heard = s_was_at - s_core.heard_ms;
        s_was_near = s_was_at - s_core.last_seen_ms;
        s_was_still = atomic_load(&s_lock_why) == SW_LOCK_WHY_HAND ? s_core.lay_ms : s_was_at - s_core.moved_ms;
    }
    sw_prox_core_disarm(&s_core);
    s_seen[0] = s_seen[1] = false;
    atomic_store(&s_scan_failed, false);
    unlock();
}

sw_prox_decision_t stopwatch_proximity_gate(void)
{
    if (!s_mu || !radio_on()) return SW_PROX_INACTIVE;
    lock();
    sw_prox_decision_t d = sw_prox_core_tick(&s_core, now_ms(), muse_voice_in_call() || muse_passcode_busy(),
                                             !atomic_load(&s_scan_failed));
    if (d == SW_PROX_LOCK) why_lock(now_ms());
    unlock();
    return d;
}

bool stopwatch_proximity_owner_near(void)
{
    if (!s_mu || !any_irk() || !muse_passcode_on()) return true;   /* not set up: the official rules, as before */
    atomic_store(&s_asked_until, now_ms() + 1000);
    lock();
    bool near = s_core.armed && radio_on() && sw_prox_core_owner_near(&s_core, now_ms());
    unlock();
    /* (1.2.43) Set up, but the scan or Bluetooth is down: not proven, so not "yes" as it was. The code just typed will do. */
    const int64_t pin = muse_passcode_pin_age_ms();
    near = near || (pin >= 0 && pin < SW_PROX_GRACE_MS);
    return near;
}

void stopwatch_proximity_owner_unproven(int why)
{
    ESP_LOGI(TAG, "no trusted device near at a send or a call: locking");
    atomic_store(&s_lock_why, SW_LOCK_WHY_SEND);
    muse_passcode_lock_now();
    muse_passcode_request_keypad((muse_pass_why_t)why);
}

/* Called by the passcode as it locks, its mutex held: the same order as the gate's. */
void stopwatch_proximity_note_lock(void)
{
    int why = atomic_exchange(&s_lock_why, SW_LOCK_WHY_OTHER);
    if (!s_mu) return;   /* locked at boot */
    lock();
    const int64_t now = now_ms();
    if (s_core.armed) {
        sw_lock_log_add(&s_log, now, (sw_lock_why_t)why, now - s_core.heard_ms, now - s_core.last_seen_ms,
                        why == SW_LOCK_WHY_HAND ? s_core.lay_ms : now - s_core.moved_ms);
    } else if (s_was_at && now - s_was_at < 1000) {   /* the passcode disarms us first, then locks */
        sw_lock_log_add(&s_log, now, (sw_lock_why_t)why, s_was_heard, s_was_near, s_was_still);
    } else {
        sw_lock_log_add(&s_log, now, (sw_lock_why_t)why, -1, -1, -1);
    }
    unlock();
}

void stopwatch_proximity_cap_reached(void) { atomic_store(&s_lock_why, SW_LOCK_WHY_12H); }

int stopwatch_proximity_print_locks(void)
{
    char told[192];
    int n = 0;
    for (;; n++) {
        lock();
        bool more = sw_lock_log_line(&s_log, (unsigned)n, now_ms(), told, sizeof(told));
        unlock();
        if (!more) return n;
        printf("%s\n", told);
    }
}

bool stopwatch_proximity_irk_set(int slot, const uint8_t irk[16])
{
    if (slot < 0 || slot > 1 || !irk) return false;
    nvs_handle_t h;
    if (nvs_open("sw_prox", NVS_READWRITE, &h) != ESP_OK) return false;
    bool ok = nvs_set_blob(h, slot ? "irk1" : "irk0", irk, 16) == ESP_OK && nvs_commit(h) == ESP_OK;
    nvs_close(h);
    if (!ok) return false;
    lock();
    memcpy(s_irk[slot], irk, 16);
    s_have[slot] = true;
    s_cached[slot] = false;
    /* On+unlocked can only mean the PIN was entered this boot (a reboot
     * starts locked), so arming here does not skip the PIN. */
    if (muse_passcode_on() && !muse_passcode_locked()) sw_prox_core_pin_unlocked(&s_core, now_ms());
    unlock();
    task_start();
    return true;
}

bool stopwatch_proximity_irk_clear(int slot)
{
    nvs_handle_t h;
    if (nvs_open("sw_prox", NVS_READWRITE, &h) != ESP_OK) return false;
    for (int i = 0; i < 2; i++) if (slot < 0 || slot == i) nvs_erase_key(h, i ? "irk1" : "irk0");
    bool ok = nvs_commit(h) == ESP_OK;
    nvs_close(h);
    lock();
    for (int i = 0; i < 2; i++) if (slot < 0 || slot == i) {
        memset(s_irk[i], 0, 16); s_have[i] = s_cached[i] = false;
    }
    if (!any_irk()) sw_prox_core_disarm(&s_core);
    unlock();
    return ok;
}

void stopwatch_proximity_irk_status(bool present[2])
{
    present[0] = s_have[0];
    present[1] = s_have[1];
}
#else
void stopwatch_proximity_init(void) {}
void stopwatch_proximity_pin_unlocked(void) {}
void stopwatch_proximity_disarm(void) {}
void stopwatch_proximity_measure(bool on) { (void)on; }
void stopwatch_proximity_note_lock(void) {}
void stopwatch_proximity_cap_reached(void) {}
int stopwatch_proximity_print_locks(void) { return 0; }
bool stopwatch_proximity_owner_near(void) { return true; }
void stopwatch_proximity_owner_unproven(int why) { (void)why; }
sw_prox_decision_t stopwatch_proximity_gate(void) { return SW_PROX_INACTIVE; }
bool stopwatch_proximity_irk_set(int slot, const uint8_t irk[16]) { (void)slot; (void)irk; return false; }
bool stopwatch_proximity_irk_clear(int slot) { (void)slot; return false; }
void stopwatch_proximity_irk_status(bool present[2]) { present[0] = present[1] = false; }
#endif
