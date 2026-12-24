#include "stopwatch_prox_core.h"
#include <string.h>

void sw_prox_core_init(sw_prox_core_t *p) { memset(p, 0, sizeof(*p)); }
void sw_prox_core_disarm(sw_prox_core_t *p) { memset(p, 0, sizeof(*p)); }

void sw_prox_core_pin_unlocked(sw_prox_core_t *p, int64_t now_ms)
{
    memset(p, 0, sizeof(*p));
    p->armed = true;
    p->pin_ms = now_ms;
    p->grace_until_ms = now_ms + SW_PROX_GRACE_MS;
    p->last_seen_ms = p->heard_ms = p->moved_ms = now_ms;   /* in the user's hand; grace covers the search */
}

/* Nothing that happened till now counts against the wearer. */
static void fresh(sw_prox_core_t *p, int64_t now_ms)
{
    p->last_seen_ms = p->heard_ms = now_ms;
    p->misses = p->silent = 0;
    if (p->ask_until_ms) p->ask_until_ms = now_ms + SW_PROX_HAND_WAIT_MS;   /* still to be answered, after it */
}

static sw_prox_decision_t decide(sw_prox_core_t *p, int64_t now_ms, bool call, bool scan_ok)
{
    if (!p->armed) return SW_PROX_INACTIVE;
    /* (1.2.35) The cap is the clock's, not the radio's: no scan is no excuse. */
    if (!call && now_ms - p->pin_ms >= SW_PROX_MAX_UNLOCK_MS) return SW_PROX_LOCK;
    if (!scan_ok) {   /* no scan is not absence: official rules, clock held */
        fresh(p, now_ms);
        return SW_PROX_INACTIVE;
    }
    if (call) {   /* never lock mid-call; absence is judged from hangup */
        fresh(p, now_ms);
        return SW_PROX_HOLD;
    }
    if (now_ms < p->grace_until_ms) return SW_PROX_HOLD;
    if (p->ask_until_ms && now_ms >= p->ask_until_ms) return SW_PROX_LOCK;   /* in a hand, and not the wearer's */
    const int64_t gone = now_ms - p->heard_ms;
    /* The hard promise, once at least one window was listened to and empty.
     * With none judged, time alone is not absence: the official rules. */
    if (gone >= SW_PROX_HARD_LOCK_MS) return p->silent > 0 ? SW_PROX_LOCK : SW_PROX_INACTIVE;
    if (gone >= SW_PROX_ABSENT_LOCK_MS && p->silent >= SW_PROX_MISSES_REQUIRED) return SW_PROX_LOCK;
    if (now_ms - p->last_seen_ms >= SW_PROX_WEAK_LOCK_MS && p->misses >= SW_PROX_MISSES_REQUIRED) return SW_PROX_LOCK;
    return SW_PROX_HOLD;
}

sw_prox_decision_t sw_prox_core_tick(sw_prox_core_t *p, int64_t now_ms, bool call, bool scan_ok)
{
    return decide(p, now_ms, call, scan_ok);
}

void sw_prox_core_motion(sw_prox_core_t *p, int64_t now_ms, bool moved, bool used, bool busy)
{
    if (!p->armed) return;
    if (now_ms - p->moved_ms >= SW_PROX_STILL_MS) p->still = true;   /* judged before the move that ends it */
    if (moved || used) {
        if (p->still && !busy && now_ms >= p->grace_until_ms &&
            (!p->hand_ms || now_ms - p->hand_ms >= SW_PROX_HAND_FRESH_MS)) {
            p->ask_until_ms = now_ms + SW_PROX_HAND_WAIT_MS;
            p->lay_ms = now_ms - p->moved_ms;
        }
        p->still = false;
        p->moved_ms = now_ms;
    }
}

bool sw_prox_core_resting(const sw_prox_core_t *p, int64_t now_ms)
{
    if (!p->armed || p->ask_until_ms) return false;
    return p->rest_ms && now_ms - p->rest_ms < SW_PROX_REST_MS;
}

void sw_prox_core_sight(sw_prox_core_t *p, int64_t now_ms, int rssi)
{
    if (!p->armed || rssi < SW_PROX_RSSI_HEARD_DBM) return;
    if (now_ms - p->last_seen_ms > SW_PROX_HYSTERESIS_HOLD_MS) p->present = false;
    if (rssi >= SW_PROX_RSSI_ENTER_DBM) p->sighted_ms = now_ms;
    if (rssi >= SW_PROX_RSSI_HAND_DBM) {
        p->hand_ms = now_ms;
        p->ask_until_ms = 0;
    }
    p->heard_ms = now_ms;
    p->silent = 0;
    if (rssi >= (p->present ? SW_PROX_RSSI_EXIT_DBM : SW_PROX_RSSI_ENTER_DBM)) {
        p->present = true;
        p->last_seen_ms = now_ms;
        p->misses = 0;
    }
}

sw_prox_decision_t sw_prox_core_observe(sw_prox_core_t *p, int64_t now_ms,
                                        const bool seen[2], const int rssi[2], bool call, bool scan_ok)
{
    for (int i = 0; i < 2; i++) {
        if (!p->armed || !scan_ok || !seen[i]) continue;
        if (rssi[i] >= SW_PROX_RSSI_ENTER_DBM) p->sighted_ms = now_ms;
        if (rssi[i] >= SW_PROX_RSSI_HAND_DBM) {
            p->hand_ms = now_ms;
            p->ask_until_ms = 0;
        }
    }
    if (!p->armed || call || !scan_ok) return decide(p, now_ms, call, scan_ok);
    if (now_ms - p->last_seen_ms > SW_PROX_HYSTERESIS_HOLD_MS) p->present = false;
    int threshold = p->present ? SW_PROX_RSSI_EXIT_DBM : SW_PROX_RSSI_ENTER_DBM;
    bool qualifying = false, heard = false;
    for (int i = 0; i < 2; i++) {
        qualifying = qualifying || (seen[i] && rssi[i] >= threshold);
        heard = heard || (seen[i] && rssi[i] >= SW_PROX_RSSI_HEARD_DBM);
    }
    if (heard) {
        p->heard_ms = p->rest_ms = now_ms;
        p->silent = 0;
    } else if (p->silent < 1000000) {
        p->silent++;
    }
    if (qualifying) {
        p->present = true;
        p->last_seen_ms = now_ms;
        p->misses = 0;
    } else if (p->misses < 1000000) {
        p->misses++;
    }
    return decide(p, now_ms, false, true);
}

bool sw_prox_core_owner_near(const sw_prox_core_t *p, int64_t now_ms)
{
    if (!p->armed || now_ms < p->grace_until_ms) return true;
    return p->sighted_ms && now_ms - p->sighted_ms < SW_PROX_OWNER_FRESH_MS;
}

bool sw_prox_rpa_resolves(const uint8_t irk[16], const uint8_t addr_le[6], sw_prox_aes128_t aes)
{
    if (!irk || !addr_le || !aes || (addr_le[5] & 0xC0) != 0x40) return false;   /* RPA only */
    uint8_t in[16] = {0}, out[16] = {0};
    in[13] = addr_le[5];   /* prand, spec order (most significant 24 bits) */
    in[14] = addr_le[4];
    in[15] = addr_le[3];
    bool ok = aes(irk, in, out);
    uint8_t diff = (uint8_t)((out[13] ^ addr_le[2]) | (out[14] ^ addr_le[1]) | (out[15] ^ addr_le[0]));
    memset(in, 0, sizeof(in));
    memset(out, 0, sizeof(out));
    return ok && diff == 0;
}

static int hex_val(char c)
{
    if (c >= '0' && c <= '9') return c - '0';
    if (c >= 'a' && c <= 'f') return c - 'a' + 10;
    if (c >= 'A' && c <= 'F') return c - 'A' + 10;
    return -1;
}

bool sw_prox_parse_irk_hex(const char *s, uint8_t out[16])
{
    memset(out, 0, 16);
    if (!s || strlen(s) != 32) return false;
    for (int i = 0; i < 16; i++) {
        int hi = hex_val(s[2 * i]), lo = hex_val(s[2 * i + 1]);
        if (hi < 0 || lo < 0) { memset(out, 0, 16); return false; }
        out[i] = (uint8_t)(hi * 16 + lo);
    }
    return true;
}
