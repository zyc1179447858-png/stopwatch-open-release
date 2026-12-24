#pragma once
/* Local (1.2.41): the map app's rules, without LVGL or flash. The route kept
 * is the last one Muse sent (stopwatch_nav_core.h); any other reply leaves it
 * alone. It is the plan Muse made then, not where you are, so it goes by
 * itself SW_MAP_KEEP_S after it came. Pure; host-tested. */
#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>
#include "stopwatch_keys.h"
#define SW_MAP_CAP 3800          /* one NVS string at most 4000 */
#define SW_MAP_KEEP_S 86400
#define SW_MAP_CLOCK_SET 1700000000LL

/* What to keep of this reply: the whole of it when it fits, else its route's
 * own lines. False: no route, or the route alone is too long (the reply is
 * still read as before; nothing half is kept). */
bool sw_map_pick(const char *reply, char *out, size_t cap);
/* The step to show: tap the next, double the one before, long the first. */
int sw_map_step(int page, int pages, sw_left_act_t act);
/* Past its time. False while either time is unknown (stopwatch_map.c sees to an undated one). */
bool sw_map_over(int64_t at, int64_t now);
/* "21:30 的路线", "昨天 21:30 的路线"; "" when either time is not known. Local time: the process's TZ. */
void sw_map_age(int64_t at, int64_t now, char *out, size_t cap);
