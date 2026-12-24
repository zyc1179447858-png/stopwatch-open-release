#pragma once
/* IRK proximity keep-unlocked (stopwatch_prox_core.h has the rules).
 * Up to two IRKs in NVS namespace "sw_prox" (irk0/irk1, 16-byte blobs,
 * spec order). No IRK: no task, no scan, gate always INACTIVE -- the
 * official passcode behaviour byte for byte. IRKs are never logged,
 * printed or sent; status is present/absent only. Plaintext NVS caveat:
 * no flash/NVS encryption on this build, so physical flash reading
 * compromises IRKs (designs/PROXIMITY.md); an eFuse decision, not ours. */
#include <stdbool.h>
#include <stdint.h>
#include "stopwatch_prox_core.h"

void stopwatch_proximity_init(void);          /* loads IRKs; task only if one exists */
void stopwatch_proximity_pin_unlocked(void);  /* PIN entered/set: arm, if IRKs exist */
void stopwatch_proximity_disarm(void);        /* any lock / PIN off / forget */
sw_prox_decision_t stopwatch_proximity_gate(void);  /* passcode wrappers ask first */
/* (1.2.39) Is a trusted device proven close by now (sw_prox_core_owner_near)? Asking also keeps the scan on for the
 * next second, so ask again until SW_PROX_OWNER_WAIT_MS. A scan that can't run is no evidence: true. Any task. */
bool stopwatch_proximity_owner_near(void);
/* Not proven in time: locks, and the keypad says why (a muse_pass_why_t). */
void stopwatch_proximity_owner_unproven(int why);
/* Bench, off until asked and off again by itself: one "SWPROX RSSI <dbm>"
 * per sighting of a trusted phone, to set stopwatch_calibration.h from. */
void stopwatch_proximity_measure(bool on);
/* (1.2.41) The lock log (stopwatch_lock_log.h): the passcode's platform hook notes every lock, the console prints them. */
void stopwatch_proximity_note_lock(void);
void stopwatch_proximity_cap_reached(void);   /* the passcode is about to lock for its 12 h: the note's reason */
int stopwatch_proximity_print_locks(void);
bool stopwatch_proximity_irk_set(int slot, const uint8_t irk[16]);
bool stopwatch_proximity_irk_clear(int slot); /* -1: both */
void stopwatch_proximity_irk_status(bool present[2]);
