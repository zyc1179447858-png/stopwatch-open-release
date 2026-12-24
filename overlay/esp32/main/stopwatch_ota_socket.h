/* StopWatch WiFi OTA socket: check the one baked-in endpoint's manifest,
 * then hand a validated offer to the official ota.c engine through
 * app.c's operation gate. No URL ever comes from the network, chat, BLE
 * or the manifest. TLS is the stock public CA bundle against the exact
 * baked-in hostname (no private CA on the running build); trust is that
 * plus the strict manifest and esp_ota_end()'s own-key signature check.
 * Recovery is always USB; rollback is ESP-IDF's (PENDING_VERIFY +
 * app.c health check), never reimplemented here. */
#pragma once
#include "ota_logic.h"
/* Fetch+validate the configured gateway's manifest. An image whose
 * install already failed is SW_OTA_ERR_BACKOFF until its delay passes
 * (ota_logic.h); only the 1 KB manifest is fetched meanwhile. Caller
 * supplies live conditions (lock, voice-busy incl. PTT turns, battery). */
sw_ota_result_t stopwatch_ota_check(const sw_ota_conditions_t *c,
                                    sw_ota_manifest_t *offer);
/* Install ONLY the offer from the last successful check. `live` is asked
 * again before connecting, before writing, on every chunk and before
 * the boot switch; conditions changing aborts without a reboot and
 * without feeding the bad-image backoff. SW_OTA_OK only when the
 * download task really started under the operation gate; SW_OTA_ERR_BUSY
 * (gate held) and SW_OTA_ERR_START_FAILED (synchronous busy/OOM/refusal)
 * are failures the caller retries soon, never "installing". */
sw_ota_result_t stopwatch_ota_install_confirmed(const sw_ota_conditions_t *c,
                                                 sw_ota_conditions_fn live,
                                                 void *live_user);
