#pragma once
/* Proximity keep-unlocked, pure C (host-tested, no IDF/NimBLE).
 * PIN is master: this state starts DISARMED, arms only on a PIN unlock
 * (or a PIN being set), and can only HOLD an unlock or ask to LOCK. It has
 * no unlock output at all, so boot / locked / manual lock can never be
 * opened by a radio sighting. No IRK: the caller never arms it. */
#include <stdbool.h>
#include <stdint.h>
#include "stopwatch_calibration.h"

typedef enum { SW_PROX_INACTIVE = 0, SW_PROX_HOLD, SW_PROX_LOCK } sw_prox_decision_t;
/* One AES-128 block, standard byte order (PSA on device, OpenSSL in tests). */
typedef bool (*sw_prox_aes128_t)(const uint8_t key[16], const uint8_t in[16], uint8_t out[16]);

typedef struct {
    bool armed;            /* a PIN unlock happened and IRKs exist */
    bool present;          /* hysteresis state */
    int64_t pin_ms;        /* for the max-unlock cap */
    int64_t grace_until_ms;
    int64_t last_seen_ms;  /* last qualifying sighting (or PIN / call end) */
    int64_t sighted_ms;    /* last sighting of ENTER or better, 0: none; unlike last_seen_ms a turn never moves it */
    int misses;            /* consecutive eval windows with nothing qualifying */
    int64_t heard_ms;      /* last sighting of any strength (or PIN / call end) */
    int silent;            /* consecutive eval windows with nothing at all */
    int64_t hand_ms;       /* last sighting as strong as where the wearer's hand is, 0: none */
    int64_t moved_ms;      /* last time it moved or was used */
    bool still;            /* it has lain somewhere since */
    int64_t lay_ms;        /* how long it had lain when it was last asked */
    int64_t rest_ms;       /* the last window that heard one: no scan for a while after it. 0: none */
    int64_t ask_until_ms;  /* picked up, nobody near yet: locks then; 0: not asking */
} sw_prox_core_t;

void sw_prox_core_init(sw_prox_core_t *p);
void sw_prox_core_pin_unlocked(sw_prox_core_t *p, int64_t now_ms);
void sw_prox_core_disarm(sw_prox_core_t *p);
/* (1.2.43) One resolved sighting, the moment it is received. The lock may be decided between two windows, on another
 * task: what was heard by then must count by then. The window (observe) still counts what was missed. */
void sw_prox_core_sight(sw_prox_core_t *p, int64_t now_ms, int rssi);
/* One eval window: seen/rssi are the best resolved sighting per slot (0/1).
 * busy: the shared passcode_busy() (a call or the gadget's own listening/
 * thinking/speaking turn): no lock, absence clock held.
 * scan_ok false: the scan could not run (stack unsynced, another scan,
 * refused) -- that is not absence evidence: INACTIVE, so the official
 * 5-minute rules decide, and the absence clock is held for the recovery. */
sw_prox_decision_t sw_prox_core_observe(sw_prox_core_t *p, int64_t now_ms,
                                        const bool seen[2], const int rssi[2], bool busy, bool scan_ok);
/* (1.2.39) Is the wearer proven close by now: the passcode just typed (grace) or a fresh strong sighting. Never
 * armed (no PIN, no IRK, Bluetooth off): true, the official rules decide as before. Never an unlock. */
bool sw_prox_core_owner_near(const sw_prox_core_t *p, int64_t now_ms);
/* Between windows: hard deadline / max-unlock / busy, no new sightings. */
/* Seen a moment ago: no need to scan yet. The lock deadlines don't wait for it. */
bool sw_prox_core_resting(const sw_prox_core_t *p, int64_t now_ms);
/* (1.2.42) Every tick, before observe/tick. moved: the motion sensor saw it move since the last tick (false too when
 * there is no sensor); used: a press, a touch, the screen lit. busy: as observe. */
void sw_prox_core_motion(sw_prox_core_t *p, int64_t now_ms, bool moved, bool used, bool busy);
/* Picked up and nobody near yet: listen without a pause. */
static inline bool sw_prox_core_asking(const sw_prox_core_t *p) { return p->armed && p->ask_until_ms; }
sw_prox_decision_t sw_prox_core_tick(sw_prox_core_t *p, int64_t now_ms, bool busy, bool scan_ok);

/* Bluetooth Core, Vol 3 Part H 2.2.2: ah(k,r) = e(k, 0^104 || r) mod 2^24.
 * irk: 16 bytes in spec (big-endian) order, as provisioning tools print it.
 * addr_le: NimBLE ble_addr_t.val (little-endian); only a resolvable private
 * address (top two bits 01) can resolve. Byte order cross-checked against
 * NimBLE's ble_hs_pvcy_resolve_with_irk (LE buffers, swapped into AES). */
bool sw_prox_rpa_resolves(const uint8_t irk[16], const uint8_t addr_le[6], sw_prox_aes128_t aes);
/* Exactly 32 hex chars (either case) -> 16 bytes; anything else false, out wiped. */
bool sw_prox_parse_irk_hex(const char *s, uint8_t out[16]);
