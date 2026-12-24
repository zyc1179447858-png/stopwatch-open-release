#pragma once
/* Local (1.2.42): two taps on the dark screen light it, on
 * the cats. One tap does nothing, so a sleeve or a drop of water does not.
 * Fed by whoever sees the finger: the board's touch interrupt while the
 * display is stopped (battery), LVGL's cover while it still runs (USB).
 * Pure, host-tested (tests/test_stopwatch_knock.py). */
#include <stdbool.h>
#include <stdint.h>

#define SW_KNOCK_TAP_US    400000    /* the first tap is let go within this */
#define SW_KNOCK_GAP_US    450000    /* the second comes within this after */
#define SW_KNOCK_BOUNCE_US  40000    /* a shorter gap is one touch, flickering */
#define SW_KNOCK_MISSES        10    /* this many lone touches ... */
#define SW_KNOCK_WINDOW_US 60000000  /* ... within this: something rubs on it, */
#define SW_KNOCK_DEAF_US   60000000  /* so it is not listened to for this long */

/* HELD: it was no tap and may still be there. One miss, and nothing new
 * until it has gone; the board looks for that once a second, not at 15 ms. */
typedef enum { SW_KNOCK_IDLE, SW_KNOCK_DOWN, SW_KNOCK_UP, SW_KNOCK_HELD } sw_knock_phase_t;
typedef struct {
    sw_knock_phase_t phase;
    int64_t down_at, up_at;
    int64_t since, deaf_until;   /* the misses' window; not listened to until */
    int misses;
} sw_knock_t;

static inline bool sw_knock_busy(const sw_knock_t *k) { return k->phase == SW_KNOCK_DOWN || k->phase == SW_KNOCK_UP; }
static inline bool sw_knock_held(const sw_knock_t *k) { return k->phase == SW_KNOCK_HELD; }
static inline bool sw_knock_deaf(const sw_knock_t *k, int64_t now) { return now < k->deaf_until; }

static inline void sw_knock_miss(sw_knock_t *k, int64_t now)
{
    k->phase = SW_KNOCK_IDLE;
    if (!k->misses || now - k->since > SW_KNOCK_WINDOW_US) {
        k->since = now;
        k->misses = 0;
    }
    if (++k->misses >= SW_KNOCK_MISSES) {
        k->misses = 0;
        k->deaf_until = now + SW_KNOCK_DEAF_US;
    }
}

/* finger: 1 down, 0 up, -1 not known (a failed read: only time passes).
 * True once, at the second tap's touch-down. */
static inline bool sw_knock_feed(sw_knock_t *k, int finger, int64_t now)
{
    if (k->phase == SW_KNOCK_DOWN && now - k->down_at > SW_KNOCK_TAP_US) {
        sw_knock_miss(k, now);      /* held: a palm, a sleeve */
        if (finger) k->phase = SW_KNOCK_HELD;
        return false;               /* a finger still there is not a new tap */
    }
    if (k->phase == SW_KNOCK_UP && now - k->up_at > SW_KNOCK_GAP_US) sw_knock_miss(k, now);
    if (k->phase == SW_KNOCK_HELD) {   /* a chip that stopped answering went to standby: no finger */
        if (finger != 1) k->phase = SW_KNOCK_IDLE;
        return false;
    }
    if (sw_knock_deaf(k, now)) {       /* (1.2.43) whoever asks, USB too */
        k->phase = SW_KNOCK_IDLE;
        return false;
    }
    if (finger < 0) return false;
    if (k->phase == SW_KNOCK_IDLE && finger) {
        k->phase = SW_KNOCK_DOWN;
        k->down_at = now;
    } else if (k->phase == SW_KNOCK_DOWN && !finger) {
        k->phase = SW_KNOCK_UP;
        k->up_at = now;
    } else if (k->phase == SW_KNOCK_UP && finger) {
        if (now - k->up_at < SW_KNOCK_BOUNCE_US) {
            k->phase = SW_KNOCK_DOWN;
            return false;
        }
        *k = (sw_knock_t){0};
        return true;
    }
    return false;
}
