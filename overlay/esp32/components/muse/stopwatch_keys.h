/* Local StopWatch key map: all choices/thresholds in one place (2026-12-11).
 * Right blue (talk key, GPIO1): hold >=250 ms (muse_voice.c HOLD_MS) speaks,
 *   release sends the note and shows the text reply; tap <250 ms enters a
 *   hands-free call; a press in a call (incl. connecting) hangs up.
 *   Waking tap only wakes (official held_on_waking); waking hold records.
 *   Every page talks the same way (1.2.35); only a passcode screen does not.
 *   (1.2.41) Away from the AI (stopwatch_apps.h) the press goes back there:
 *   held it talks as before, a tap only goes back and is not a call.
 *   In a call it always hangs up, from any page.
 * Left yellow (speaker key, GPIO2), home lights via the home
 *   gateway (stopwatch_ha.h; its rules decide, the watch only says which):
 *   - tap: as before (gateway local time: 23:00-06:00 the night light
 *     only, 06:00-23:00 all, actual HA state decides, any-on -> off). (1.2.37)
 *     It now goes once the double-tap window has passed without a second.
 *   - double tap (1.2.37): main light on (a light or a switched socket).
 *   - long press (1.2.37): the side lights + the main light on, once,
 *     at STOPWATCH_LEFT_LONG_MS while still held; never repeats.
 *   The guard on protected lights and away-is-off-only are the gateway's: an "on" it
 *   refuses comes back as a refusal on the face, never silently done.
 *   Between a tap and a long press (600-1000 ms) nothing happens. Waking
 *   tap only wakes. Locked: keypad only. Menu/Settings/Latest Reply/off/
 *   while blue is down: ignored, and a gesture under way is dropped. In a
 *   call: still lights.
 *   (1.2.41) That is the AI's yellow key. On the map it turns the steps, on
 *   the quota page it talks to the Mac; a gesture never crosses apps.
 *   (1.2.43) With a Mac paired, HELD it talks to the Mac
 *   from every page, as blue talks to Muse; only tap and double tap are the
 *   page's own. The long presses (side lights + main light; the map's first step)
 *   are then only on a watch with no Mac.
 * Up/down swipe: manual reply paging, never volume (Settings keeps volume). */
#pragma once
#include <stdbool.h>
#define STOPWATCH_LEFT_TAP_MS 600
#define STOPWATCH_LEFT_DOUBLE_MS 350   /* (1.2.37) release to the second press; also the tap's delay */
#define STOPWATCH_LEFT_LONG_MS 1000    /* (1.2.37) held this long: the long press */
#define STOPWATCH_LEFT_DEBOUNCE_MS 40  /* (round-1) a press this soon after a release is that press bouncing */
#define STOPWATCH_LEFT_STUCK_MS 10000  /* (round-1) down this long with no release: the release was lost */
#define STOPWATCH_LEFT_TALK_MS 250     /* (1.2.43) with a Mac paired, held this long on any page it talks: muse_voice.c's HOLD_MS */
#define STOPWATCH_PAGE_SWIPE_PX 40
#include <stdint.h>

/* (1.2.37) Left-key gestures (pure; host-tested against the production
 * dedicated_buttons()). One action per gesture, never two: a double is
 * never also a tap, a long press is never also a tap, and an ambiguous
 * press (a second one held too long) is nothing.
 * (round-1/2 hardening, all pure, tests/test_stopwatch_left_gesture_*.py):
 *  - a press edge while already down is a repeat: ignored, the hold's
 *    clock kept, so a long press can never fire twice;
 *  - a press within STOPWATCH_LEFT_DEBOUNCE_MS of a release is contact
 *    bounce: it continues the press before (never a double), or, after a
 *    finished gesture, is swallowed with its release;
 *  - a tap, then a second press held to STOPWATCH_LEFT_LONG_MS: the long
 *    press, the tap dropped -- exactly as 1.2.37 (round-2 restored this;
 *    round-1 had made it nothing);
 *  - a long press whose poll never came is still a long press at release;
 *  - a pending tap whose window passed unpolled goes at the next press;
 *  - down past STOPWATCH_LEFT_STUCK_MS: the lost release is dropped.
 * Times are esp_timer microseconds (int64, no wrap). */
typedef enum { SW_LEFT_NONE, SW_LEFT_TAP, SW_LEFT_DOUBLE, SW_LEFT_LONG } sw_left_act_t;
typedef struct { int64_t down_us, up_us, last_up_us; bool down, long_done; uint8_t taps; } sw_left_t;

static inline void sw_left_cancel(sw_left_t *g) { *g = (sw_left_t){0}; }
/* A gesture is over (acted on or not): only its release time is kept, for the debounce. */
static inline void sw_left_finish(sw_left_t *g, int64_t up) { *g = (sw_left_t){0}; g->last_up_us = up; }
/* Returns SW_LEFT_TAP only for a tap whose window passed with no poll in between. */
static inline sw_left_act_t sw_left_press(sw_left_t *g, int64_t now)
{
    if (g->down) return SW_LEFT_NONE;   /* a repeated press edge: the hold goes on */
    int64_t since = now - (g->taps ? g->up_us : g->last_up_us);
    if ((g->taps || g->last_up_us) && since < STOPWATCH_LEFT_DEBOUNCE_MS * 1000LL) {
        if (g->taps) { g->taps = 0; g->down = true; return SW_LEFT_NONE; }   /* the same press: its down_us kept */
        g->down = true; g->long_done = true; g->down_us = now;   /* a finished gesture's release bouncing */
        return SW_LEFT_NONE;
    }
    sw_left_act_t late = SW_LEFT_NONE;
    if (g->taps && since > STOPWATCH_LEFT_DOUBLE_MS * 1000LL) { g->taps = 0; late = SW_LEFT_TAP; }   /* too late to pair */
    g->down = true; g->long_done = false; g->down_us = now;
    return late;
}
static inline sw_left_act_t sw_left_release(sw_left_t *g, int64_t now)
{
    if (!g->down) return SW_LEFT_NONE;   /* a repeated or orphan release */
    bool was_long = g->long_done;
    int64_t held = now - g->down_us;
    g->down = false;
    if (!was_long && held >= STOPWATCH_LEFT_LONG_MS * 1000LL) {   /* the poll that should have seen it never came */
        sw_left_finish(g, now);
        return SW_LEFT_LONG;
    }
    if (was_long || held >= STOPWATCH_LEFT_TAP_MS * 1000LL) { sw_left_finish(g, now); return SW_LEFT_NONE; }
    if (g->taps) { sw_left_finish(g, now); return SW_LEFT_DOUBLE; }
    g->taps = 1; g->up_us = now;
    return SW_LEFT_NONE;   /* a tap, unless a second press comes in time */
}
/* Every poll: the long press while held, the tap once its window passed. */
static inline sw_left_act_t sw_left_poll(sw_left_t *g, int64_t now)
{
    if (g->down && now - g->down_us >= STOPWATCH_LEFT_STUCK_MS * 1000LL) { sw_left_cancel(g); return SW_LEFT_NONE; }
    if (g->down && !g->long_done && now - g->down_us >= STOPWATCH_LEFT_LONG_MS * 1000LL) {
        g->long_done = true; g->taps = 0;   /* a tap still pending is dropped: 1.2.37 */
        return SW_LEFT_LONG;
    }
    if (!g->down && g->taps && now - g->up_us > STOPWATCH_LEFT_DOUBLE_MS * 1000LL) {
        sw_left_finish(g, g->up_us);
        return SW_LEFT_TAP;
    }
    return SW_LEFT_NONE;
}
static inline bool sw_left_busy(const sw_left_t *g) { return g->down || g->taps; }
/* Both edges in one input tick: they happened in the only order the state
 * allows (down: the release first; up: the press first). out[] gets the
 * actions in order; returns how many (0-2). */
static inline int sw_left_edges(sw_left_t *g, int64_t now, bool pressed, bool released, sw_left_act_t out[2])
{
    int n = 0;
    sw_left_act_t a;
    if (pressed && released && g->down) {
        if ((a = sw_left_release(g, now)) != SW_LEFT_NONE) out[n++] = a;
        if ((a = sw_left_press(g, now)) != SW_LEFT_NONE) out[n++] = a;
    } else {
        if (pressed && (a = sw_left_press(g, now)) != SW_LEFT_NONE) out[n++] = a;
        if (released && (a = sw_left_release(g, now)) != SW_LEFT_NONE) out[n++] = a;
    }
    return n;
}
/* Optional, where the board can read the key's level (GPIO2; its active
 * level is NOT in the round-1 material: probe first). A release the event
 * path lost is made up here, so a short press can never become a long one. */
static inline sw_left_act_t sw_left_level(sw_left_t *g, int64_t now, bool held)
{
    return (!held && g->down) ? sw_left_release(g, now) : SW_LEFT_NONE;
}

/* (1.2.37) The double tap and the long press, to the gateway. The strong one
 * is stopwatch_ha.c's (round-1: POST /v1/home-lights/gesture); the weak one
 * in muse_input.c, which says so on the face, is what links without it. */
bool stopwatch_ha_lights_intent(sw_left_act_t act);

/* Blue-key page guard (pure; host-tested via the production talk_input).
 * (1.2.35) Blue talks from every page: AI quota, Settings,
 * Latest Reply, the option picker, a reply. Muse comes to the front by
 * itself once the note or call starts (muse_ui.c). One exception: a passcode
 * screen (setting or changing the code), where a press must not start the
 * microphone behind the digits; a live call still hangs up from there. The
 * awake quick menu keeps blue as its Select. Pairing and the passcode lock
 * are decided by the caller before this, so they keep their own behaviour. */
static inline bool stopwatch_talk_press_swallowed(bool passcode_screen, bool in_call)
{
    return passcode_screen && !in_call;
}

/* Left lights-key context (pure): the SAME predicate at press and at
 * release, so swiping to Settings, a menu opening, the panel sleeping or
 * power-off inside the 600 ms tap window cannot still switch the lights.
 * Lock and sleep keep their own side effects (keypad / wake-only) at the
 * press and are re-checked by the caller at the release. In a call the
 * face still does lights, by design. */
static inline bool stopwatch_left_context_ok(bool talk_down, bool mode_off,
                                             bool menu_open, bool face_active)
{
    return !talk_down && !mode_off && !menu_open && face_active;
}
