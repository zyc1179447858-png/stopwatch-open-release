#pragma once
/* Local (1.2.37): the gateway's picture as it arrives, in strips for
 * muse_ui_image_draw(). Pure, host-tested (tests/test_stopwatch_photo.py). */
#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>
#include <string.h>

#define SW_PHOTO_PX 466
#define SW_PHOTO_ROW (SW_PHOTO_PX * 2)
#define SW_PHOTO_BYTES ((uint32_t)SW_PHOTO_ROW * SW_PHOTO_PX)   /* 434,312 */
#define SW_PHOTO_STRIP_ROWS 16
#define SW_PHOTO_STRIP (SW_PHOTO_ROW * SW_PHOTO_STRIP_ROWS)

typedef bool (*sw_photo_draw_t)(void *ctx, int y, int rows, const uint8_t *px);
typedef struct { uint8_t *strip; uint32_t got, fill; int y; bool bad; } sw_photo_rx_t;

static inline bool sw_photo_length_ok(long long n) { return n == (long long)SW_PHOTO_BYTES; }
static inline void sw_photo_rx_init(sw_photo_rx_t *r, uint8_t *strip) { memset(r, 0, sizeof(*r)); r->strip = strip; }

/* Whole rows go to `draw` in order, top to bottom. False: more than a
 * picture, or a strip that couldn't be drawn; nothing more is taken. */
static inline bool sw_photo_rx_feed(sw_photo_rx_t *r, const uint8_t *p, size_t n, sw_photo_draw_t draw, void *ctx)
{
    if (r->bad) return false;
    if (n > SW_PHOTO_BYTES - r->got) { r->bad = true; return false; }
    while (n) {
        size_t room = SW_PHOTO_STRIP - r->fill, take = n < room ? n : room;
        memcpy(r->strip + r->fill, p, take);
        r->fill += (uint32_t)take; r->got += (uint32_t)take; p += take; n -= take;
        if (r->fill == SW_PHOTO_STRIP || r->got == SW_PHOTO_BYTES) {
            int rows = (int)(r->fill / SW_PHOTO_ROW);
            if (!draw(ctx, r->y, rows, r->strip)) { r->bad = true; return false; }
            r->y += rows; r->fill = 0;
        }
    }
    return true;
}
static inline bool sw_photo_rx_done(const sw_photo_rx_t *r) { return !r->bad && r->got == SW_PHOTO_BYTES && r->y == SW_PHOTO_PX; }
