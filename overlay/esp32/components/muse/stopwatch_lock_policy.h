#pragma once
/* StopWatch lock policy: pure decisions shared by the firmware and the
 * host tests (esp32/tests/stopwatch_lock_policy_harness.c). Header-only
 * like muse_call_boost.h, so no build list changes. The PIN is master:
 * locked means fixed state / battery / connection only. */
#include <stdbool.h>
#include <stdint.h>
#include <stddef.h>
#include <string.h>

/* --- Locked face content (muse_ui.c update_status) ---
 * Caption (hints ride the caption channel, muse_state.c set_hint),
 * review text and the call hint all pass through sw_lock_face_text;
 * server presence goes through the two predicates below. */
static inline const char *sw_lock_face_text(bool locked, const char *text)
{
    return locked ? "" : text;
}
static inline bool sw_lock_presence_shown(bool locked)
{
    return !locked;
}
static inline bool sw_lock_server_text(bool locked, bool presence_gt_idle, bool has_text)
{
    return !locked && presence_gt_idle && has_text;
}

/* --- Wired provisioning (stopwatch_prov.c) ---
 * Contract: IRK/HA writes need a PIN that is set, unlocked, and freshly
 * entered (unlock or set within SW_LOCK_PROV_FRESH_MS). A cable alone,
 * an old unlock held open by proximity, or a watch with no PIN can never
 * plant a trusted device or repoint the lights. Owner path: set the PIN
 * (or lock + unlock), then provision within the window. Clearing IRKs
 * only ever removes trust, so it needs no freshness, just not locked.
 * First PIN set clears any IRK planted before the PIN existed. */
#define SW_LOCK_PROV_FRESH_MS 120000
static inline bool sw_lock_prov_write_allowed(bool pin_on, bool locked, int64_t pin_age_ms)
{
    return pin_on && !locked && pin_age_ms >= 0 && pin_age_ms <= SW_LOCK_PROV_FRESH_MS;
}
static inline bool sw_lock_prov_clear_allowed(bool locked) { return !locked; }
static inline bool sw_lock_clear_irk_on_set(bool was_on) { return !was_on; }

/* --- The absolute cap (muse_passcode.c, 1.2.35; 1.2.37) ---
 * PIN again 12 h after it was entered, counted by the passcode itself: with
 * no IRK, Bluetooth off or the scan failing it holds all the same. A turn
 * under way finishes first, but a turn that never ends does not put the
 * lock off for more than half an hour. (1.2.37) A call is
 * never locked: the cap waits for the hang-up, however late, and locks at
 * the first decision after it. */
#define SW_LOCK_MAX_UNLOCK_MS (12 * 60 * 60 * 1000LL)
#define SW_LOCK_CAP_BUSY_MS (30 * 60 * 1000LL)
static inline bool sw_lock_cap_due(bool pin_on, bool locked, int64_t pin_age_ms, bool busy, bool in_call)
{
    return pin_on && !locked && !in_call && pin_age_ms >= SW_LOCK_MAX_UNLOCK_MS + (busy ? SW_LOCK_CAP_BUSY_MS : 0);
}

/* --- Console while locked (muse_input.c dispatch) ---
 * Default-deny: an unauthenticated cable (or bench line) gets read-only
 * diagnostics, locking, waking to the locked face, and releases that
 * only close the mic / cancel. Recording, calls, text turns, injected
 * touch/keys (PIN keypad included), screenshots, settings, setup and
 * `options` (it prints what Muse is asking) and `call.last?`, and
 * unknown lines (which would fall through to the BLE setup command)
 * are refused. Unlocked is unchanged; `pass clear` stays refused by
 * its own guard in muse_input.c. */
static inline bool sw_lock_console_allowed(bool locked, const char *line)
{
    if (!locked) return true;
    if (!line) return false;
    static const char *const read_only[] = {
        "status", "pass", "pass lock", "voice?", "wake?", "wake", "call?",
        "power", "tasks", "guard?", "version", "dev?", "framed?", "boot.info",
        "flashops", "heap.allocs", "heap.tasks", "motion",
        "ptt=0", "chat.cancel", "call=0",   /* releases: close/cancel only */
    };
    for (size_t i = 0; i < sizeof(read_only) / sizeof(read_only[0]); i++)
        if (!strcmp(line, read_only[i])) return true;
    return false;
}
static inline bool sw_lock_console_key_allowed(bool locked, int c)
{
    return !locked || c == 'u' || c == 'w' || c == 'z';
}

/* --- Proximity x official lock rules, one decision (muse_passcode.c) ---
 * Proximity may only veto "lock now"; it never vetoes recording the
 * screen-off transition. Busy (shared passcode_busy, or a call this very
 * moment) never locks: not at screen-off, not at screen-on, not at a press,
 * not on a tick (1.2.37: screen-on and press took no busy before, so a call
 * that lit a screen dark for 5 min, or a key pressed in one, could lock it).
 * What busy put off waits for the first screen-off after it, the official
 * rule (muse_ui.c passcode_busy).
 * INACTIVE (no IRK, disarmed, BLE/scan unavailable) is the official
 * rules, including a dark screen whose immediate lock proximity held. */
#include "muse_passcode_core.h"
#include "stopwatch_prox_core.h"

static inline void sw_lock_fresh_default(muse_pass_t *p)
{
    p->rec.lock = MUSE_PASS_LOCK_AFTER_5_MIN;   /* this board's spec; a stored choice is never touched */
}
/* A dark screen whose immediate lock proximity held (after_due in
 * SCREEN_OFF mode can only come from that hold). */
static inline bool sw_lock_held_dark(const muse_pass_t *p)
{
    return p->dark && p->after_due && p->rec.lock == MUSE_PASS_LOCK_SCREEN_OFF;
}
static inline bool sw_lock_screen_off(muse_pass_t *p, int64_t now, bool busy, sw_prox_decision_t prox)
{
    if (prox == SW_PROX_INACTIVE) return muse_pass_screen_off(p, now, busy);
    p->dark = true;   /* record the transition whatever proximity says */
    p->after_due = p->rec.on && !p->locked && !busy;
    p->dark_since_ms = now;
    if (prox == SW_PROX_LOCK && !busy) muse_pass_lock_now(p);
    return p->locked;
}
static inline bool sw_lock_screen_on(muse_pass_t *p, int64_t now, bool busy, sw_prox_decision_t prox)
{
    if (busy) { p->dark = false; p->after_due = false; return p->locked; }   /* lit for a call/turn */
    if (prox == SW_PROX_HOLD) { p->dark = false; p->after_due = false; return false; }
    if (prox == SW_PROX_LOCK || sw_lock_held_dark(p)) {
        muse_pass_lock_now(p);
        p->dark = false; p->after_due = false;
        return p->locked;
    }
    return muse_pass_screen_on(p, now);
}
static inline bool sw_lock_tick(muse_pass_t *p, int64_t now, uint32_t idle_ms, bool stays_on,
                                bool busy, sw_prox_decision_t prox)
{
    if (busy || prox == SW_PROX_HOLD) return false;   /* never mid-turn; state already recorded */
    if (prox == SW_PROX_LOCK || sw_lock_held_dark(p)) {
        bool was = p->locked;
        muse_pass_lock_now(p);
        return p->locked && !was;
    }
    return muse_pass_tick(p, now, idle_ms, stays_on, busy);
}
static inline bool sw_lock_press(muse_pass_t *p, int64_t now, bool busy, sw_prox_decision_t prox)
{
    if (busy || prox == SW_PROX_HOLD) return false;   /* a press in a call hangs up, never locks */
    if (prox == SW_PROX_LOCK || sw_lock_held_dark(p)) {
        bool was = p->locked;
        muse_pass_lock_now(p);
        return p->locked && !was;
    }
    return muse_pass_press(p, now);
}
