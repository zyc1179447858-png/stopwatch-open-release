#pragma once
/* Local (1.2.26): the AI quota page, one swipe left of the face: Codex/GPT,
 * Claude, Muse, Duet, each with what is used and when it resets. Asked of the
 * home gateway only while the page is up, on the home Wi-Fi and unlocked;
 * otherwise the last answer stays, with its age. Numbers: stopwatch_quota_core.h. */
#include "lvgl.h"

lv_obj_t *stopwatch_quota_build(lv_obj_t *tileview, int column, const lv_font_t *font20, const lv_font_t *font32);
/* LVGL task. visible: the page is the one shown. */
void stopwatch_quota_tick(bool visible);
