#pragma once
/* Local (1.2.41): the map app: the last route Muse sent, a step a page, kept
 * through other replies, no network and a restart. No GPS and no map picture.
 * It is kept in NVS as plain text, like the watch's other settings, for a day
 * at most; changing the account drops it. Never shown while locked. */
#include <stdbool.h>
#include "lvgl.h"
#include "stopwatch_keys.h"
lv_obj_t *stopwatch_map_build(lv_obj_t *tileview, int column, const lv_font_t *font);
/* LVGL task, every frame. front: the page is the one shown, unlocked. */
void stopwatch_map_tick(bool front);
/* Any task: the left key on this page. */
void stopwatch_map_key(sw_left_act_t act);
/* LVGL task: where the kept route goes, "" when there is none. */
void stopwatch_map_dest(char *out, size_t cap);
/* Any task: the account changed. */
void stopwatch_map_forget(void);
