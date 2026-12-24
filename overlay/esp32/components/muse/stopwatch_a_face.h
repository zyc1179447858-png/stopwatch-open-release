#pragma once
/* The A face: a short reply in large type, or one big number over its
 * sentence, with every body row fitted to the circle at its own height.
 * Review, a spoken reply and the leftmost page each own one. LVGL task only. */
#include <stdbool.h>
#include "lvgl.h"
#include "stopwatch_deco.h"

typedef struct { lv_obj_t *title, *rule, *hero, *unit, *body, *action; stopwatch_shape_t paw; } stopwatch_a_t;   /* rule: the paw's image */

void stopwatch_a_build(stopwatch_a_t *a, lv_obj_t *parent);
/* True when the face is up (the caller hides its paged page); false for long
 * or unsure text. */
bool stopwatch_a_show(stopwatch_a_t *a);
void stopwatch_a_hide(stopwatch_a_t *a);

LV_FONT_DECLARE(stopwatch_font_a_48)
/* Labels and fonts the three text surfaces share. */
lv_obj_t *stopwatch_review_label(lv_obj_t *parent, const lv_font_t *font, uint32_t color, lv_text_align_t align);
void stopwatch_label_set_colored(lv_obj_t *lbl, const char *text);
int stopwatch_glyph_ink(const lv_font_t *font, uint32_t letter, uint32_t next, int *left, int *right);
const lv_font_t *stopwatch_a_font20(void);
const lv_font_t *stopwatch_big_font(void);     /* 40 px, level-1 hanzi and ASCII, no fallback */
bool stopwatch_big_covers(const char *text);
const lv_font_t *stopwatch_reply_font(void);   /* muse_ui.c: 32 px and its fallbacks */
