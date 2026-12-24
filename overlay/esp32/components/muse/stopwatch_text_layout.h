#pragma once
#include "stopwatch_user_config.h"
/* StopWatch round-screen text geometry.
 * Native 32 px Noto (fonts/stopwatch_font_cjk_32.c), never 16 px scaled.
 * The font copy in muse_ui.c uses line height 36 / baseline 7 (measured ink:
 * CJK top <=28 px above baseline, bottom <=4 below; lv_font_conv's 61 px
 * line height is Noto's full em box, not ink). Long text is native 1.0x;
 * short text is ALSO native 1.0x (2026-12-11: 1.1-2.2x bitmap transform
 * was blurry on the real device; sharp 32 px beats big).
 * Review has 8 rows of [10, 12, 13, 13, 13, 13, 12, 10] CJK characters
 * (96 total): each row is the circle's own chord at that row's ink, in
 * pixels, capped by the 416 px text region. A page that is not full (a short
 * reply, or the last page) takes the fewest rows that hold it, then the
 * narrowest such rows, so no character is left alone on the last one.
 * Review pages do not overlap. Live captions keep their own row limit. */
#define STOPWATCH_SCREEN_PX 466
#define STOPWATCH_TEXT_MARGIN_PX 8
#define STOPWATCH_TEXT_RADIUS (STOPWATCH_SCREEN_PX / 2 - STOPWATCH_TEXT_MARGIN_PX)
#define STOPWATCH_TEXT_MAX_LINES 8
#define STOPWATCH_LIVE_MAX_LINES 11
#define STOPWATCH_TEXT_COLS(cap) ((cap) * 2 / 3 / STOPWATCH_TEXT_MAX_LINES - 1)
#define STOPWATCH_CELL_PX 32
#define STOPWATCH_FONT_LINE_H 36
#define STOPWATCH_FONT_BASE_LINE 7
#define STOPWATCH_LINE_SPACE 4
#define STOPWATCH_INK_TOP 1         /* CJK ink inside the 36 px line box */
#define STOPWATCH_INK_BOTTOM 33
#define STOPWATCH_BALANCE_STEP_PX 8
#define STOPWATCH_MIN_ROW_PX (3 * STOPWATCH_CELL_PX)
#define STOPWATCH_LABEL_PAD_PX 6    /* under the last line: never crop it */
#define STOPWATCH_TEXT_PITCH (STOPWATCH_FONT_LINE_H + STOPWATCH_LINE_SPACE)

/* Maximum review text region, in half-open screen coordinates. LVGL centres
 * the label including its trailing pad, so the line boxes start 3 px higher. */
#define STOPWATCH_TEXT_W 416
#define STOPWATCH_TEXT_H (STOPWATCH_TEXT_MAX_LINES * STOPWATCH_TEXT_PITCH - STOPWATCH_LINE_SPACE)
#define STOPWATCH_TEXT_X ((STOPWATCH_SCREEN_PX - STOPWATCH_TEXT_W) / 2)
#define STOPWATCH_TEXT_Y ((STOPWATCH_SCREEN_PX - STOPWATCH_TEXT_H - STOPWATCH_LABEL_PAD_PX) / 2)
#define STOPWATCH_TEXT_BOTTOM (STOPWATCH_TEXT_Y + STOPWATCH_TEXT_H)

/* Any future review status item must have a reserved box and pass this gate.
 * Staying outside the full text region also clears every shorter page. Test
 * the box edges (x+w, y+h) as well as the first pixel, conservatively. */
#define STOPWATCH_BATTERY_X 288
#define STOPWATCH_BATTERY_W 64
#define STOPWATCH_BATTERY_H 24
#define STOPWATCH_BATTERY_Y (STOPWATCH_TEXT_Y - 4 - STOPWATCH_BATTERY_H)
#define STOPWATCH_PAGE_X 114
#define STOPWATCH_PAGE_W 84
#define STOPWATCH_PAGE_H 24
#define STOPWATCH_PAGE_Y (STOPWATCH_TEXT_BOTTOM + 10)
/* Live text battery: 8 px higher than review, clearing the 11-line page
 * (row 1 ends x281, row 2 ink starts y53; ink here y40-53, x>=288). */
#define STOPWATCH_LIVE_BATTERY_Y 36
#define STOPWATCH_LIVE_TOP_PX (2 * (STOPWATCH_BATTERY_X - STOPWATCH_SCREEN_PX / 2) - 4)
/* The wearer's name along the rim, one letter a step: the angle of its middle
 * in degrees clockwise from 3 o'clock. Idle: upper left, over the idle face's
 * ear. Text pages: bottom middle, under the last row and the page number. */
#define STOPWATCH_NAME_IDLE_MID 212.0f
#define STOPWATCH_NAME_PAGE_MID 90.0f
#define STOPWATCH_NAME_STEP 6.2f
#define STOPWATCH_NAME_STEP_ZH 7.6f
#define STOPWATCH_NAME_R 207
#define STOPWATCH_NAME_IDLE_R 197   /* (1.2.38) further in: the halberd never touches it */
#define STOPWATCH_NAME_BOX 24
/* Right decorative arc on every text face (2026-12-11): the progress
 * arc's own r228/3px/dim gold, 55..125 deg from the top clockwise, so
 * multi-page progress draws over it in the same pixels and a single
 * page still carries the right arc. Inner edge r225 clears the widest
 * live row (457), review (441) and the Latest label (405). */
#define STOPWATCH_ARC_BOX 456
#define STOPWATCH_ARC_WIDTH 3
#define STOPWATCH_ARC_COLOR 0x5A544A
#define STOPWATCH_ARC_START 55
#define STOPWATCH_ARC_END 125

/* A information hierarchy (1.2.11, A-SPEC + slice4 PREDICTION): title /
 * rule / 96px hero + 48px unit / 32px body / red 20px action. All boxes
 * inside r225 chords (title y44 chord 250, hero y92h93 chord 350, body
 * 384 <= 398 at y128, action 320 <= 340 at y356); the title box clears
 * the battery (x288) and the long body (y72). Parameters live here only. */
#define STOPWATCH_A_TITLE_X 183
#define STOPWATCH_A_TITLE_Y 44
#define STOPWATCH_A_TITLE_W 100
#define STOPWATCH_A_TITLE_H 24
#define STOPWATCH_A_TITLE_LETTER_SPACE 6
#define STOPWATCH_A_PAW_Y 82   /* its middle; 1.2.28, where the red rule was */
/* The number and the sentence under it are one group, centred in the body's
 * band however many rows the sentence takes (1.2.26). 96px font: line 93,
 * baseline 17, so digits end 76 px down; 48px unit: line 50, baseline 9. */
#define STOPWATCH_A_HERO_H 76
#define STOPWATCH_A_HERO_UNDER 24   /* from the digits to the sentence */
#define STOPWATCH_A_UNIT_DY 35      /* both baselines meet */
#define STOPWATCH_A_HERO_GAP 8
#define STOPWATCH_A_HERO_MAX_W 340
#define STOPWATCH_A_SHORT_BODY_Y 94      /* centred on the screen with the bottom below */
#define STOPWATCH_A_BODY_BOTTOM_ACTION 322
#define STOPWATCH_A_BODY_BOTTOM 386
#define STOPWATCH_A_ACTION_X 73
#define STOPWATCH_A_ACTION_Y 330
#define STOPWATCH_A_ACTION_W 320
#define STOPWATCH_A_ACTION_H 52
#define STOPWATCH_A_ACTION_LETTER_SPACE 4
#define STOPWATCH_A_ACTION_LINE_SPACE 4
#define STOPWATCH_A_SHORT_MAX_CHARS 44

/* Auto text size: a short non-hero body takes native 40 px
 * (fonts/stopwatch_font_cjk_40.c, WenKai Medium 2 bpp) when its band holds
 * it, else 32 px. Both are wrapped row by row to the circle (1.2.26), never
 * into a box. Never a bitmap transform (blurry on the real panel). */
#define STOPWATCH_A_BIG_LINE_H 45
#define STOPWATCH_A_BIG_BASE_LINE 8
#define STOPWATCH_A_BIG_INK_TOP 1        /* measured full-width ink: 36 above the baseline, 8 below */
#define STOPWATCH_A_BIG_INK_BOTTOM 45

#define STOPWATCH_SQ(n) ((n) * (n))
#define STOPWATCH_IN_CIRCLE(x, y) \
    (STOPWATCH_SQ((x) - STOPWATCH_SCREEN_PX / 2) + STOPWATCH_SQ((y) - STOPWATCH_SCREEN_PX / 2) \
        <= STOPWATCH_SQ(STOPWATCH_TEXT_RADIUS))
#define STOPWATCH_ASSERT_SPARE_BOX(x, y, w, h) \
    _Static_assert((w) > 0 && (h) > 0 && \
                   ((y) + (h) <= STOPWATCH_TEXT_Y || (y) >= STOPWATCH_TEXT_BOTTOM), \
                   "review status box must clear the maximum text region"); \
    _Static_assert(STOPWATCH_IN_CIRCLE(x, y) && STOPWATCH_IN_CIRCLE((x) + (w), y) && \
                   STOPWATCH_IN_CIRCLE(x, (y) + (h)) && STOPWATCH_IN_CIRCLE((x) + (w), (y) + (h)), \
                   "all review status box corners must fit within the usable circle")

STOPWATCH_ASSERT_SPARE_BOX(STOPWATCH_BATTERY_X, STOPWATCH_BATTERY_Y, STOPWATCH_BATTERY_W, STOPWATCH_BATTERY_H);
STOPWATCH_ASSERT_SPARE_BOX(STOPWATCH_PAGE_X, STOPWATCH_PAGE_Y, STOPWATCH_PAGE_W, STOPWATCH_PAGE_H);

#include <math.h>
#include <stdbool.h>
/* Where a body may go and the font it is set in, in screen pixels. */
typedef struct { int top, bottom, line_h, ink_top, ink_bottom; } stopwatch_band_t;
static inline int stopwatch_band_height(const stopwatch_band_t *b, int rows)
{
    return rows * (b->line_h + STOPWATCH_LINE_SPACE) - STOPWATCH_LINE_SPACE;
}
static inline int stopwatch_band_top(const stopwatch_band_t *b, int rows)
{
    return b->top + (b->bottom - b->top - stopwatch_band_height(b, rows)) / 2;
}
/* Where a hero over `rows` 32 px rows starts, from the top of their screen
 * band; -1 when they do not fit it. */
static inline int stopwatch_hero_top(int top, int bottom, int rows)
{
    int h = STOPWATCH_A_HERO_H + STOPWATCH_A_HERO_UNDER + rows * STOPWATCH_TEXT_PITCH - STOPWATCH_LINE_SPACE;
    return rows > 0 && h <= bottom - top ? top + (bottom - top - h) / 2 : -1;
}
/* The circle's chord at the ink of each of `n` rows centred in the band,
 * capped by the text region; false when n rows do not fit. */
static inline bool stopwatch_band_rows(const stopwatch_band_t *b, int n, int *px)
{
    if (n < 1 || stopwatch_band_height(b, n) > b->bottom - b->top) return false;
    int y0 = stopwatch_band_top(b, n) - STOPWATCH_SCREEN_PX / 2;
    for (int i = 0; i < n; i++) {
        int top = y0 + i * (b->line_h + STOPWATCH_LINE_SPACE);
        int up = -(top + b->ink_top), down = top + b->ink_bottom, y = up > down ? up : down;
        if (y >= STOPWATCH_TEXT_RADIUS) return false;
        px[i] = (int)(2 * sqrtf((float)(STOPWATCH_SQ(STOPWATCH_TEXT_RADIUS) - y * y)));
        if (px[i] > STOPWATCH_TEXT_W) px[i] = STOPWATCH_TEXT_W;
    }
    return true;
}
/* Chord width (px, at the row's ink) of each of `n` vertically
 * centred lines on a `diameter` px round screen; false when n lines do not
 * fit or a line would hold under 3 CJK cells. Pure: muse_ui.c registers the
 * table for every n so the pager can re-chord short text for its actual
 * line count instead of forcing the full-page first chord. */
static inline bool stopwatch_chord_px(int diameter, int n, int *px)
{
    int r = diameter / 2 - STOPWATCH_TEXT_MARGIN_PX;
    int h = n * STOPWATCH_TEXT_PITCH - STOPWATCH_LINE_SPACE;
    if (n < 1 || n > STOPWATCH_LIVE_MAX_LINES || h > 2 * r) return false;
    for (int i = 0; i < n; i++) {
        int top = -h / 2 + i * STOPWATCH_TEXT_PITCH;
        int y1 = top + STOPWATCH_INK_TOP, y2 = top + STOPWATCH_INK_BOTTOM;
        int y = -y1 > y2 ? -y1 : y2;
        px[i] = y < r ? (int)(2 * sqrtf((float)(r * r - y * y))) : 0;
        /* A 10- or 11-row live page reaches up beside the battery. */
        if (STOPWATCH_SCREEN_PX / 2 + y1 < STOPWATCH_LIVE_BATTERY_Y + 20 && px[i] > STOPWATCH_LIVE_TOP_PX)
            px[i] = STOPWATCH_LIVE_TOP_PX;
        if (px[i] < STOPWATCH_MIN_ROW_PX) return false;
    }
    return true;
}
