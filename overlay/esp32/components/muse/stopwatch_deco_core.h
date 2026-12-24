#pragma once
/* Local (1.2.28): the StopWatch's decoration, without LVGL: small shapes
 * drawn from geometry (no artwork in the image), the halberd on
 * the minute ring, day or night, and the date line. Host-tested. */
#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>

#define SW_RING_R 224       /* outside the name (r207), inside the glass (r233) */
#define SW_SHAPE_PX 34

typedef enum { SW_SHAPE_SUN, SW_SHAPE_MOON, SW_SHAPE_PAW } sw_shape_t;
/* Anti-aliased coverage, SW_SHAPE_PX square, the shape's middle (fx, fy)
 * past the middle of the box, turned deg clockwise. */
void sw_shape_draw(sw_shape_t shape, float deg, float fx, float fy, uint8_t *a8);

/* The minute hand: a small halberd going round the ring, point first, bent to
 * the circle. ARGB8888, SW_HALBERD_PX square, its corner at (*x, *y) on the face;
 * a thin black edge keeps it apart from what it passes over. */
#define SW_HALBERD_PX 72
#define SW_HALBERD_R 221
void sw_halberd_draw(int minute, uint32_t *argb, int *x, int *y);
void sw_fish_draw(int minute, uint32_t *argb, int *x, int *y);   /* the same box: the cats' fish bone */
int sw_ring_end(int minute);         /* degrees of line drawn behind its tail */

/* Local sun, to the month: month 1-12, minutes since midnight. */
bool sw_is_day(int month, int minutes);
void sw_sun_set(const short sun[12][2]);   /* at boot, before the first face */
/* "12月12日 周六"; wday 0 = Sunday. Anything out of range: "". */
void sw_date_text(int month, int mday, int wday, char *out, size_t cap);
