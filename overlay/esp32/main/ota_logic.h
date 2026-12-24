/* StopWatch local OTA: pure C99 policy/parser. No network, no flash,
 * no crypto implementation here. Host-tested (tests/test_ota_logic.c).
 * The device still relies on ESP-IDF esp_ota_end() for image SHA-256 +
 * RSA signature verification; this layer only decides whether the
 * official updater may be asked at all, and with what pinned facts. */
#pragma once
#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>

#define SW_OTA_PARTITION_BYTES 4194304u /* partitions_muse.csv ota_0/ota_1 = 4M */
#define SW_OTA_MANIFEST_PATH "/v1/firmware/manifest"
#define SW_OTA_DOWNLOAD_PATH "/v1/firmware/download"
#define SW_OTA_MIN_BATTERY_PCT 40

typedef enum {
    SW_OTA_OK = 0, SW_OTA_ERR_DISABLED, SW_OTA_ERR_LOCKED,
    SW_OTA_ERR_IN_CALL, SW_OTA_ERR_BATTERY, SW_OTA_ERR_FORMAT,
    SW_OTA_ERR_SOURCE, SW_OTA_ERR_VERSION, SW_OTA_ERR_SIZE,
    SW_OTA_ERR_BOARD, SW_OTA_ERR_HASH, SW_OTA_ERR_SIGNATURE,
    SW_OTA_ERR_INCOMPLETE, SW_OTA_ERR_NO_OFFER, SW_OTA_ERR_BACKOFF,
    SW_OTA_ERR_BUSY, SW_OTA_ERR_START_FAILED
} sw_ota_result_t;

typedef struct {
    char version[33];
    char file[65];          /* plain basename, informational only */
    char sha256_hex[65];
    uint8_t sha256[32];
    uint32_t size;
    char board[33];
} sw_ota_manifest_t;

typedef struct {
    bool enabled, locked, in_call, charging;
    int battery_pct;        /* -1 = unknown */
} sw_ota_conditions_t;

/* Strict flat JSON object: exactly version/file/sha256/size/board,
 * no duplicates, no unknown keys (a "url" key is therefore refused),
 * no escapes, size an unsigned decimal, no trailing bytes. */
bool sw_ota_parse_manifest(const char *json, size_t len, sw_ota_manifest_t *out);
/* Numeric X.Y.Z strictly greater. Suffixes (+g..., -rc) never make an
 * equal numeric version newer -- stricter than stock ota.c on purpose. */
bool sw_ota_version_newer(const char *cand, const char *current);
bool sw_ota_version_valid(const char *v);
sw_ota_result_t sw_ota_may_trigger(const sw_ota_conditions_t *c);
sw_ota_result_t sw_ota_validate(const sw_ota_manifest_t *m,
                                const char *current_version,
                                const char *expected_board);
/* Build the ONLY URLs this socket will use, from compiled config.
 * Host must be a plain hostname/IPv4 (no scheme, userinfo, port, path,
 * query); path must be one of the two fixed paths above. */
bool sw_ota_build_url(const char *host, unsigned port, const char *path,
                      char *out, size_t cap);
bool sw_ota_url_allowed(const char *url, const char *host, unsigned port);
/* Install gate model, mirroring the patched ota_task order: incomplete
 * or wrong-size or manifest-hash mismatch or esp_ota_end() failure all
 * mean NO boot-partition switch. signature_ok is esp_ota_end()'s word. */
sw_ota_result_t sw_ota_download_verdict(uint32_t expected_size, uint32_t received,
                                        bool complete, bool hash_matches,
                                        bool signature_ok);
/* Live conditions, asked again each time (never a trigger-time snapshot):
 * the provider reads lock / voice-busy / battery at the moment of the call.
 * No provider fails closed. */
typedef sw_ota_conditions_t (*sw_ota_conditions_fn)(void *user);
bool sw_ota_conditions_ok_now(sw_ota_conditions_fn fn, void *user);

/* Bad-image backoff, keyed by the manifest SHA-256: an image whose install
 * failed is not downloaded again on the next 30-minute check. Delay after
 * the n-th failure of the same hash is 1h, 2h, 4h, 8h, 16h, then 24h.
 * A different hash (a fixed rebuild, even at the same version, or a newer
 * version) is tried at once. next_try_s is a monotonic clock (seconds
 * since boot); only sha+failures persist, so after a reboot the caller
 * re-arms next_try_s from the failure count instead of retrying at once. */
typedef struct {
    char sha256_hex[65];
    uint32_t failures;
    int64_t next_try_s;
} sw_ota_backoff_t;
uint32_t sw_ota_backoff_delay_s(uint32_t failures);
bool sw_ota_backoff_allows(const sw_ota_backoff_t *s, const char *sha256_hex,
                           int64_t now_s);
void sw_ota_backoff_record_failure(sw_ota_backoff_t *s, const char *sha256_hex,
                                   int64_t now_s);
/* Persisted form "<64 hex>:<failures 1..99>", parsed strictly. */
bool sw_ota_backoff_format(const sw_ota_backoff_t *s, char *out, size_t cap);
bool sw_ota_backoff_parse(const char *text, sw_ota_backoff_t *out);

const char *sw_ota_result_text(sw_ota_result_t r);
