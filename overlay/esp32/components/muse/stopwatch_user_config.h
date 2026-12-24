#pragma once
/* What is yours: the name on the rim, the clock's time zone, sunrise and sunset,
 * walk-away locking and where updates come from. NO keys, tokens, passwords or
 * Wi-Fi names here: those go to the watch over USB (tools/sw_prov.py).
 *
 * The values below are neutral placeholders. The setup wizard (configure.py)
 * writes stopwatch_user_config_local.h beside this file; what it defines wins.
 * That file is yours: keep it out of git. */
#if __has_include("stopwatch_user_config_local.h")
#include "stopwatch_user_config_local.h"
#endif

/* Along the rim: capitals, digits and everyday Chinese characters, at most 9, a
 * Chinese one counts as 2; "" for none. UTF-8. */
#ifndef SW_USER_NAME
#define SW_USER_NAME "吕布"
#endif
/* A POSIX TZ string. */
#ifndef SW_USER_TZ
#define SW_USER_TZ "UTC0"
#endif
/* Sunrise and sunset by the local clock, January to December, in minutes since
 * midnight. The wizard works them out from a latitude and keeps only this. */
#ifndef SW_USER_SUN
#define SW_USER_SUN \
    { 360, 1080 }, { 360, 1080 }, { 360, 1080 }, { 360, 1080 }, { 360, 1080 }, { 360, 1080 }, \
    { 360, 1080 }, { 360, 1080 }, { 360, 1080 }, { 360, 1080 }, { 360, 1080 }, { 360, 1080 }
#endif
/* 1: lock when the paired phone or band is gone. Needs its IRK written over USB;
 * off in the open version because false locks are not solved. */
#ifndef SW_USER_WALK_AWAY_LOCK
#define SW_USER_WALK_AWAY_LOCK 0
#endif
/* 1: look for updates by itself, at this HTTPS host only. */
#ifndef SW_USER_OTA_ENABLED
#define SW_USER_OTA_ENABLED 0
#endif
#ifndef SW_USER_OTA_HOST
#define SW_USER_OTA_HOST "updates.example.invalid"
#endif
