#pragma once
/* (1.2.41) Why the watch locked, and how well the trusted devices were heard just before: the wearer wore it and it
 * still locked (2026-12-12), and nothing on it could say why. Pure C, RAM only (a restart empties it), no identity:
 * strengths and times, never whose, which or where. Read with SWPROV LOCKS? or tools/sw_prov.py locks. */
#include <stdbool.h>
#include <stdint.h>
#include <stdio.h>

typedef enum { SW_LOCK_WHY_OTHER = 0, SW_LOCK_WHY_AWAY, SW_LOCK_WHY_SEND, SW_LOCK_WHY_12H,
               SW_LOCK_WHY_HAND /* picked up, nobody near */, SW_LOCK_WHY_WEAK } sw_lock_why_t;
#define SW_LOCK_LOG_N 8        /* locks kept */
#define SW_LOCK_LOG_HEARD 12   /* the last eval windows: at least 24 s, the rests not counted */

typedef struct {
    int64_t at_ms;
    int32_t unheard_ms;        /* since the last sighting that counted; -1: proximity was not on guard */
    int32_t far_s;      /* since it was last heard as near, -1: not known */
    int32_t still_s;           /* (1.2.42) since it last moved or was used (hand: how long it had lain); -1: not on guard */
    uint8_t why;
    int8_t heard[SW_LOCK_LOG_HEARD];   /* best of each window, oldest first; 0: nothing */
} sw_lock_log_rec_t;
typedef struct {
    int8_t heard[SW_LOCK_LOG_HEARD];
    sw_lock_log_rec_t rec[SW_LOCK_LOG_N];
    unsigned total;
} sw_lock_log_t;

static inline void sw_lock_log_heard(sw_lock_log_t *l, const bool seen[2], const int rssi[2])
{
    int best = 0;
    for (int i = 0; i < 2; i++) if (seen[i] && rssi[i] < 0 && (!best || rssi[i] > best)) best = rssi[i];
    for (int i = 1; i < SW_LOCK_LOG_HEARD; i++) l->heard[i - 1] = l->heard[i];
    l->heard[SW_LOCK_LOG_HEARD - 1] = (int8_t)(best < -127 ? -127 : best);
}
static inline void sw_lock_log_add(sw_lock_log_t *l, int64_t now_ms, sw_lock_why_t why, int64_t unheard_ms, int64_t far_ms, int64_t still_ms)
{
    sw_lock_log_rec_t *r = &l->rec[l->total++ % SW_LOCK_LOG_N];
    r->at_ms = now_ms;
    r->why = (uint8_t)why;
    r->still_s = still_ms < 0 ? -1 : still_ms / 1000 > INT32_MAX ? INT32_MAX : (int32_t)(still_ms / 1000);
    r->far_s = far_ms < 0 ? -1 : far_ms / 1000 > INT32_MAX ? INT32_MAX : (int32_t)(far_ms / 1000);
    r->unheard_ms = unheard_ms < 0 ? -1 : unheard_ms > INT32_MAX ? INT32_MAX : (int32_t)unheard_ms;
    for (int i = 0; i < SW_LOCK_LOG_HEARD; i++) { r->heard[i] = l->heard[i]; l->heard[i] = 0; }
}
/* back 0 is the latest. False: there is none that far back. */
static inline bool sw_lock_log_line(const sw_lock_log_t *l, unsigned back, int64_t now_ms, char *out, size_t cap)
{
    static const char *const WHY[] = { "other", "away", "send", "12h", "hand", "weak" };
    if (back >= l->total || back >= SW_LOCK_LOG_N) return false;
    const sw_lock_log_rec_t *r = &l->rec[(l->total - 1 - back) % SW_LOCK_LOG_N];
    int n = snprintf(out, cap, "SWPROX LOCK ago=%llds why=%s unheard=%llds heard=", (long long)((now_ms - r->at_ms) / 1000),
                     r->why < sizeof(WHY) / sizeof(WHY[0]) ? WHY[r->why] : WHY[0], r->unheard_ms < 0 ? -1LL : (long long)(r->unheard_ms / 1000));
    for (int i = 0; i < SW_LOCK_LOG_HEARD && n > 0 && (size_t)n < cap; i++)
        n += snprintf(out + n, cap - (size_t)n, "%s%d", i ? "," : "", r->heard[i]);
    if (n > 0 && (size_t)n < cap) snprintf(out + n, cap - (size_t)n, " still=%ds far=%ds", (int)r->still_s, (int)r->far_s);
    return true;
}
