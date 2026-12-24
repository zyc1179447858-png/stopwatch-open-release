#pragma once
/* StopWatch local calibration: the ONE place for proximity starting values.
 * (1.2.38) The two RSSI gates were measured once in one home, 2026-12-12, a phone in
 * the pocket and a watch worn: beside it and at 2 m look the same (a
 * best of -41 to -67 every 5 s), another room is mostly -70 to -79. Replayed, -70 locks
 * 24-31 s after leaving the room and never at 2 m; -82 never locked. RSSI is a
 * probability, not a 2 m fence (pocket 10-20 dB, walls, idle-phone slow
 * advertising). Measure on the real watch, then change only this file.
 * Passcode auto-lock is NOT here: the official Settings > Passcode > Lock
 * choice (Screen off / After 5 min) already owns it, in muse_passcode_core.h. */
#ifndef STOPWATCH_PROXIMITY_ENABLE
#include "stopwatch_user_config.h"
#define STOPWATCH_PROXIMITY_ENABLE SW_USER_WALK_AWAY_LOCK   /* 0: compile the scan/task out entirely */
#endif
/* (1.2.42) Not a longer wait: another question. 1.2.39 took "weaker than -70 for 10 s" for "gone" and locked on the
 * wearer's wrist again and again; the same walk replayed with 5 dB of body in the way does it every time. But a body
 * weakens a signal and distance ends it. So: nothing heard at all locks, as quickly as before; weak does not, by
 * itself. What weak can hide, the wearer in the next room and somebody else's hand on the watch, is asked at that
 * hand: a watch that lay still and is picked up or lit must hear a trusted device close by at once, or it locks. The
 * wearer's own hand brings a trusted device within a metre. What no strength can tell: which side of a wall. */
#define SW_PROX_RSSI_ENTER_DBM (-70)    /* regain presence: at least this strong */
#define SW_PROX_RSSI_EXIT_DBM (-73)     /* keep presence down to this (3 dB hysteresis) */
#define SW_PROX_RSSI_HAND_DBM (-67)     /* as strong as this where the wearer's hand is (next room: 1 try in 12 in 6 s) */
#define SW_PROX_HYSTERESIS_HOLD_MS 10000 /* after this long unheard, re-enter needs ENTER */
#define SW_PROX_RSSI_HEARD_DBM (-95)    /* weaker isn't looked at: the same as nothing */
#define SW_PROX_ABSENT_LOCK_MS 10000    /* neither device heard at all this long: lock */
#define SW_PROX_HARD_LOCK_MS 14000      /* ... with fewer misses than it takes: lock by now, if one window at least was listened to */
#define SW_PROX_WEAK_LOCK_MS 120000     /* heard, but never near, this long: lock */
#define SW_PROX_MISSES_REQUIRED 3       /* missed eval windows before that lock */
#define SW_PROX_STILL_MS 60000          /* not moved this long: it lies somewhere. A wrist moves sooner */
#define SW_PROX_MOVE_MG 15              /* a change of pull this big between two looks is a move. NOT measured yet */
#define SW_PROX_HAND_FRESH_MS 10000     /* picked up or lit: a HAND sighting this fresh will do ... */
#define SW_PROX_HAND_WAIT_MS 5000       /* ... else listen without a pause for one this long, then lock */
#define SW_PROX_EVAL_MS 2000            /* sightings are judged in windows this long */
#define SW_PROX_REST_MS 4000            /* no scan this long after a sighting: battery */
/* (1.2.39) Words go out, and a call starts, only on a sighting of ENTER or better this fresh; else the watch
 * looks for this long, then asks for the passcode. */
#define SW_PROX_OWNER_FRESH_MS 10000
#define SW_PROX_OWNER_WAIT_MS 6000
#define SW_PROX_SCAN_ITVL_MS 1000       /* then passive scan until the next: 500 ms of every 1000 ms */
#define SW_PROX_SCAN_WINDOW_MS 500
#define SW_PROX_GRACE_MS 60000          /* after PIN unlock: no proximity lock this long */
#define SW_PROX_MAX_UNLOCK_MS (12 * 60 * 60 * 1000) /* PIN again after 12 h, near or not */
#define SW_PROX_MEASURE_MS (10 * 60 * 1000) /* SWPROX RSSI output turns itself off after this */
#define SW_PROX_POLL_MS 500             /* task tick (lock deadline, call, BLE on/off) */
/* In a voice call scanning pauses outright (2.4 GHz airtime) and proximity
 * never locks mid-call; the absence clock restarts at hangup, so a walk-away
 * during a call locks within ABSENT_LOCK_MS of the call ending. */
