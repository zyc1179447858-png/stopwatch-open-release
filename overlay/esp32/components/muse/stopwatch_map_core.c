/* Local (1.2.41): see stopwatch_map_core.h. */
#include "stopwatch_map_core.h"
#include <stdio.h>
#include <string.h>
#include <time.h>
#include "stopwatch_nav_core.h"

bool sw_map_pick(const char *reply, char *out, size_t cap)
{
    const char *from, *to;
    if (!reply || !sw_nav_span(reply, &from, &to)) return false;
    size_t whole = strlen(reply), n = (size_t)(to - from);
    if (whole < cap) { from = reply; n = whole; }
    if (n >= cap) return false;
    memcpy(out, from, n);
    out[n] = '\0';
    return true;
}

int sw_map_step(int page, int pages, sw_left_act_t act)
{
    if (act == SW_LEFT_TAP) page++;
    else if (act == SW_LEFT_DOUBLE) page--;
    else if (act == SW_LEFT_LONG) page = 0;
    if (page >= pages) page = pages - 1;
    return page < 0 ? 0 : page;
}

bool sw_map_over(int64_t at, int64_t now)
{
    return at > SW_MAP_CLOCK_SET && now > SW_MAP_CLOCK_SET && now - at > SW_MAP_KEEP_S;
}

void sw_map_age(int64_t at, int64_t now, char *out, size_t cap)
{
    out[0] = '\0';
    if (at <= SW_MAP_CLOCK_SET || now <= SW_MAP_CLOCK_SET) return;
    time_t a = (time_t)at, n = (time_t)now;
    struct tm ta, tn;
    localtime_r(&a, &ta);
    localtime_r(&n, &tn);
    bool today = ta.tm_yday == tn.tm_yday && ta.tm_year == tn.tm_year;
    snprintf(out, cap, "%s%02d:%02d 的路线", today ? "" : "昨天 ", ta.tm_hour, ta.tm_min);   /* older than a day is gone */
}
