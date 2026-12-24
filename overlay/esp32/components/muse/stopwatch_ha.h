/* Local StopWatch: left (yellow) key -> home gateway lights.
 * Protocol: ~/muse-gadgets/stopwatch/gateway/gateway.py (HMAC-SHA256,
 * identity challenge first, dry-run default there). One authenticated
 * POST /v1/home-lights/toggle: no alias, entity or time of day ever comes
 * from the watch. The one signed body field is deadline_ms, a relative
 * budget from gateway receipt (STOPWATCH_HA_DEADLINE_MS, clamped there);
 * the single-use HMAC nonce is the request id.
 * Time rule, on the GATEWAY clock (local), never the watch's
 * (unsynced/drifted watch time must not widen the night group):
 *   23:00-06:00  the night light only, other lights never touched
 *   06:00-23:00  all lights
 * Boundaries: 23:00 exactly is night, 06:00 exactly is day. On/off is
 * decided there from HA's actual states, never a remembered switch
 * position: any available light in the group on -> turn the group off,
 * only all-off -> turn it on (so all-off + press always lights, all-on
 * + press always darkens, a partly-lit group goes dark first).
 * Provisioning is NVS only, namespace "sw_ha", never in source:
 *   key   device key hex string (gateway device.key contents, ASCII)
 *   host  gateway LAN host/IP        port  u16 (default 8765)
 *   ssid  home SSID
 * No key/host/ssid -> screen hint, nothing sent. Not on the home SSID, or
 * the gateway fails its identity challenge -> "Not home", no queue, no
 * retry. 1.2.31: on another network the key asks Muse, in the chat, to turn
 * the lights listed in its away_off off: never on, nothing that isn't listed, at any hour. Dry-run/unknown hints never claim a switch happened.
 * Deadline contract: gateway budget 3 s inside this POST's 4 s; parallel
 * bounded HA reads there, a concurrent toggle is 409 (never queued), and
 * the HA service call is never dispatched once the budget is spent, so a
 * request the watch gave up on cannot flip the lights later. Once HA has
 * received a call nobody can prove it was not applied, so that case and a
 * lost reply are "Lights ?", never "Lights failed".
 * (round-1) Double tap / long press: stopwatch_ha_lights_intent() (declared in
 * stopwatch_keys.h) signs POST /v1/home-lights/gesture with body
 * {"deadline_ms": 3000, "gesture": "double"|"long"} -- a name, never an
 * entity, group or hour. Same home/identity/lock checks, same in-flight slot
 * as the tap, same deadline contract. ON only, so from another network
 * nothing is sent or asked ("Away: off only"). A gateway without the route
 * answers 404: "Lights gesture not set up", exactly 1.2.37's words. */
#pragma once
#include <stdbool.h>
#include <stddef.h>
#define STOPWATCH_HA_DEADLINE_MS 3000          /* gateway budget, signed in the body */
#define STOPWATCH_HA_POST_TIMEOUT_MS 4000      /* this POST's HTTP timeout */
#define STOPWATCH_HA_IDENTITY_TIMEOUT_MS 1500  /* identity challenge, before any toggle */
/* One toggle request, async (own task); false if one is already in flight. */
bool stopwatch_ha_lights_tap(void);
/* A signed read of one gateway path, after the same home and identity checks;
 * never while locked. Blocks: not from the LVGL task. False: nothing in out. */
bool stopwatch_ha_get(const char *path, char *out, size_t cap);
/* One request signed after the same home and identity checks, for a caller with
 * its own HTTP (stopwatch_ai.c). Its body is a then b, either may be empty.
 * NULL: send it now. Else why not, as the lights say it. Blocks. */
typedef struct { char url[224], ts[16], nonce[33], sig[65]; } sw_ha_signed_t;
const char *stopwatch_ha_sign(const char *method, const char *path, const void *a, size_t na,
                              const void *b, size_t nb, sw_ha_signed_t *out);
