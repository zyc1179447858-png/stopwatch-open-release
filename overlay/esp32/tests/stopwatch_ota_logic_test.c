/* Host behaviour tests for the StopWatch OTA pure logic added
 * 2026-12-11 (domain C): live-condition re-check + bad-image backoff.
 * Compiles the production esp32/main/ota_logic.c, never a copy. */
#include "../main/ota_logic.h"
#include <stdio.h>
#include <string.h>

static int n, bad;
#define T(x) do { n++; if (!(x)) { bad++; printf("FAIL %d: %s\n", __LINE__, #x); } } while (0)

static sw_ota_conditions_t live;
static sw_ota_conditions_t provide(void *user) { (void)user; return live; }

int main(void) {
    /* --- live re-check: the provider is asked again, not a snapshot --- */
    live = (sw_ota_conditions_t){ .enabled = true, .battery_pct = 80 };
    T(sw_ota_conditions_ok_now(provide, NULL));
    live.in_call = true;            /* call OR Wi-Fi PTT turn (wifi_busy) */
    T(!sw_ota_conditions_ok_now(provide, NULL));
    live.in_call = false; live.locked = true;
    T(!sw_ota_conditions_ok_now(provide, NULL));
    live.locked = false; live.battery_pct = 39;
    T(!sw_ota_conditions_ok_now(provide, NULL));
    live.battery_pct = 40;          /* exactly the floor: allowed */
    T(sw_ota_conditions_ok_now(provide, NULL));
    T(!sw_ota_conditions_ok_now(NULL, NULL));   /* no provider: fail closed */

    /* --- backoff: same hash must not be re-downloaded every 30 min --- */
    const char *A = "aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa";
    const char *B = "bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb";
    sw_ota_backoff_t s = {0};
    T(sw_ota_backoff_allows(&s, A, 1000));
    sw_ota_backoff_record_failure(&s, A, 1000);
    T(s.failures == 1);
    T(!sw_ota_backoff_allows(&s, A, 1000 + 30 * 60));   /* next 30-min check: no */
    T(!sw_ota_backoff_allows(&s, A, 1000 + 3600 - 1));
    T(sw_ota_backoff_allows(&s, A, 1000 + 3600));        /* 1 h after 1st failure */
    T(sw_ota_backoff_allows(&s, B, 1000 + 60));          /* different image: at once */
    sw_ota_backoff_record_failure(&s, A, 1000 + 3600);
    T(s.failures == 2);
    T(!sw_ota_backoff_allows(&s, A, 1000 + 3600 + 2 * 3600 - 1));
    T(sw_ota_backoff_allows(&s, A, 1000 + 3600 + 2 * 3600));
    /* exponential, capped at 24 h */
    T(sw_ota_backoff_delay_s(1) == 3600);
    T(sw_ota_backoff_delay_s(2) == 2 * 3600);
    T(sw_ota_backoff_delay_s(3) == 4 * 3600);
    T(sw_ota_backoff_delay_s(4) == 8 * 3600);
    T(sw_ota_backoff_delay_s(5) == 16 * 3600);
    T(sw_ota_backoff_delay_s(6) == 24 * 3600);
    T(sw_ota_backoff_delay_s(50) == 24 * 3600);
    T(sw_ota_backoff_delay_s(0) == 0);
    /* a failure of a different image replaces the record (count restarts) */
    sw_ota_backoff_record_failure(&s, B, 5000);
    T(s.failures == 1 && strcmp(s.sha256_hex, B) == 0);
    T(sw_ota_backoff_allows(&s, A, 5000));
    /* malformed input never creates a record / never blocks forever */
    sw_ota_backoff_t e = {0};
    sw_ota_backoff_record_failure(&e, "short", 0);
    T(e.failures == 0);
    T(sw_ota_backoff_allows(&e, A, 0));
    T(!sw_ota_backoff_allows(&e, "short", 0));
    T(!sw_ota_backoff_allows(NULL, A, 0));

    /* persisted record round-trip: "<sha>:<failures>", strict */
    char buf[96];
    T(sw_ota_backoff_format(&s, buf, sizeof buf));
    sw_ota_backoff_t r = {0};
    T(sw_ota_backoff_parse(buf, &r));
    T(r.failures == 1 && strcmp(r.sha256_hex, B) == 0 && r.next_try_s == 0);
    T(!sw_ota_backoff_parse("garbage", &r));
    T(!sw_ota_backoff_parse("aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa:0", &r));
    T(!sw_ota_backoff_parse("aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa:999999", &r));
    T(!sw_ota_backoff_parse("aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa:1x", &r));

    printf("stopwatch_ota_logic: %d checks, %d failures\n", n, bad);
    return bad != 0;
}
