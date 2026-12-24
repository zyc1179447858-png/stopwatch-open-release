#pragma once
/* StopWatch A text colours: the one place these parameters live.
 * Values from a-params.json colors_rgb888 (2026-12-11). The panel is
 * RGB565; LVGL truncates (r>>3, g>>2, b>>3), asserted below so the
 * 565 cores the screenshot checker samples cannot drift from the 888s. */
#include <stddef.h>

#define STOPWATCH_COLOR_WARM 0xF3ECDE   /* body */
#define STOPWATCH_COLOR_AMBER 0xF0B254  /* number spans */
#define STOPWATCH_COLOR_RED 0xFF6A4D    /* dictionary keywords */
#define STOPWATCH_COLOR_GREY 0xA8A398   /* meta: battery / page */

#define STOPWATCH_RGB565(c) ((((c) >> 19) & 0x1F) << 11 | (((c) >> 10) & 0x3F) << 5 | (((c) >> 3) & 0x1F))
_Static_assert(STOPWATCH_RGB565(STOPWATCH_COLOR_WARM) == 0xF77B, "warm 565");
_Static_assert(STOPWATCH_RGB565(STOPWATCH_COLOR_AMBER) == 0xF58A, "amber 565");
_Static_assert(STOPWATCH_RGB565(STOPWATCH_COLOR_RED) == 0xFB49, "red 565");
_Static_assert(STOPWATCH_RGB565(STOPWATCH_COLOR_GREY) == 0xAD13, "grey 565");

/* At most this many coloured spans per page; later spans stay warm.
 * Markup is 9 bytes a span, so a 400-byte page fits 1024 bytes. */
#define STOPWATCH_COLOR_MAX_SPANS 64
#define STOPWATCH_COLOR_MARKUP_CAP 1024

/* Copy `in` into `out`, wrapping number spans in amber and dictionary
 * keywords in red with LVGL inline recolor commands ("#RRGGBB span#").
 * The pager has already broken the lines; commands are zero width in
 * LVGL measuring and drawing and never cross a newline, so layout is
 * unchanged. Returns the output length, or 0 when the caller must show
 * the original uncoloured: a literal '#' in the text (LVGL's ## escape
 * measures 0 wide but draws with advance, which would drift the line)
 * or an output buffer too small for the text itself. Text is never
 * truncated. Pure: no LVGL or ESP-IDF dependency, host tested. */
size_t stopwatch_color_markup(const char *in, char *out, size_t cap);
/* Same, with a caller span cap (clamped 1..512); Latest reply uses 512. */
size_t stopwatch_color_markup_ex(const char *in, char *out, size_t cap, size_t max_spans);
