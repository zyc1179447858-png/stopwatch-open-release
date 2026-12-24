#pragma once
/* Wired-only provisioning lines (USB console task only; never the BLE
 * Nordic UART, never console_command). Replies carry no values.
 *   SWPROV? v1                 -> SWPROV v1 ha=1
 *   SWPROV? v1 irk             -> SWPROV v1 irk=1 ha=1
 *   SWPROV HA {"key":..,"host":..,"port":..,"ssid":..} -> SWPROV OK|ERR ha
 *   SWPROV IRK 0|1 <32 hex>    -> SWPROV OK|ERR irk
 *   SWPROV IRK CLEAR 0|1|all   -> SWPROV OK|ERR irk
 *   SWPROV IRK?                -> SWPROV IRK 0=present|absent 1=present|absent
 *   SWPROV STT <key>|CLEAR     -> SWPROV OK|ERR stt   (Deepgram; also with no PIN set)
 *   SWPROV STT?                -> SWPROV STT present|absent
 *   SWPROV LOCKS?              -> SWPROX LOCK ... per lock, latest first, then SWPROV OK locks <n>
 * IRK/HA writes need a PIN set, unlocked and freshly entered (within
 * SW_LOCK_PROV_FRESH_MS of an unlock/set, stopwatch_lock_policy.h): a
 * cable alone, a PIN-less watch, or an old proximity-held unlock must
 * not repoint the lights or swap trusted devices. IRK CLEAR only needs
 * not-locked. The caller wipes the line. */
#include <stdbool.h>
bool stopwatch_prov_line(char *line);   /* true: it was a SWPROV line */
