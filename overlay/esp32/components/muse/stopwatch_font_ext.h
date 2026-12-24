#pragma once
#include "lvgl.h"
/* The glyph pack in flash as a 32 px font, to sit between the built-in one
 * and the official 16 px font. Without a pack it has no glyphs, and `next`
 * draws them as before. */
/* Maps the pack. At boot, from a task whose stack is in internal RAM, before
 * any text is drawn or measured. */
void stopwatch_font_ext_init(void);
/* The same pack, last in the chain of the built-in fonts. */
extern lv_font_t stopwatch_font_rare;
const lv_font_t *stopwatch_font_ext(const lv_font_t *next);
