/* Local StopWatch (1.2.40): one step of a route on a text page
 * (stopwatch_nav_core.h). Review, a spoken reply and the leftmost page each
 * own one. LVGL task only. */
#pragma once
#include <stdbool.h>
#include "lvgl.h"
typedef struct { lv_obj_t *head, *arrow, *act, *big, *name, *note; lv_point_precise_t pts[8]; } stopwatch_nav_t;
void stopwatch_nav_build(stopwatch_nav_t *v, lv_obj_t *parent);
/* True when the page is a step and its card is up (the caller hides its text). */
bool stopwatch_nav_show(stopwatch_nav_t *v, const char *page);
void stopwatch_nav_hide(stopwatch_nav_t *v);
