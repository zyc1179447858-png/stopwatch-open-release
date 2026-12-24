#pragma once
/* Local (1.2.28): the decoration's LVGL half (stopwatch_deco_core.h has the
 * rest). LVGL task only. */
#include <stdint.h>
#include "lvgl.h"
#include "stopwatch_deco_core.h"

typedef struct { lv_obj_t *img; lv_image_dsc_t dsc; uint8_t a8[SW_SHAPE_PX * SW_SHAPE_PX]; } stopwatch_shape_t;
/* One shape in one colour, its middle at (cx, cy); *s must stay alive. */
void stopwatch_shape_build(stopwatch_shape_t *s, lv_obj_t *parent, sw_shape_t shape, uint32_t color, int cx, int cy);

/* The idle face's minute ring with its halberd, and the sun or moon by the
 * clock. minute < 0: the time is unknown, so none of them shows. */
void stopwatch_ring_build(lv_obj_t *face);
void stopwatch_ring_hand(bool fish);   /* what goes round it: the cats' fish bone, or Lü Bu's halberd (as built) */
void stopwatch_ring_sync(int month, int hour, int minute);
