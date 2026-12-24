#pragma once
/* Local (1.2.37): the time and the date on the edge of a text face (the
 * wearer's word: the edge looked empty). Mirrors what is there: the time on
 * the battery's row at the left (battery top right), the date on the page
 * number's row at the right (page bottom left). Nothing is ever covered:
 * every spot is checked against the text's whole box, every element shown
 * (the battery, the page, the name, the A face's parts) and every arc (the
 * right arc, the reading ring) as the ring sector it draws, and must lie in
 * the round screen. Moved inward or a little up/down when it doesn't fit,
 * the date shortened ("12/12") before that, and not shown at all when
 * nothing fits. Pure, host-tested (tests/test_stopwatch_edge_clock.py). */
#include <math.h>
#include <stdbool.h>
#include <stdint.h>

typedef struct { int x1, y1, x2, y2; } sw_box_t;   /* inclusive, screen px */
typedef struct { int cx, cy, r_out, width; int start, end; bool full; } sw_ring_t;   /* LVGL degrees: 0 at 3 o'clock, clockwise */

#define SW_EDGE_BOXES 24
#define SW_EDGE_RINGS 4
#define SW_EDGE_GAP 6          /* px kept clear around everything */
#define SW_EDGE_RIM 8          /* px kept inside the round screen */
#define SW_EDGE_REACH 120      /* px a label may move inward */
#define SW_EDGE_NUDGE 24       /* px it may move up or down */

typedef struct {
    int screen;                      /* square screen side, the circle's diameter */
    sw_box_t box[SW_EDGE_BOXES]; int nbox;
    sw_ring_t ring[SW_EDGE_RINGS]; int nring;
} sw_edge_scene_t;

static inline sw_box_t sw_box(int x, int y, int w, int h) { return (sw_box_t){ x, y, x + w - 1, y + h - 1 }; }
static inline bool sw_box_hit(sw_box_t a, sw_box_t b, int gap)
{
    return a.x1 - gap <= b.x2 && b.x1 <= a.x2 + gap && a.y1 - gap <= b.y2 && b.y1 <= a.y2 + gap;
}
static inline bool sw_edge_add_box(sw_edge_scene_t *s, sw_box_t b)
{
    if (s->nbox >= SW_EDGE_BOXES) return false;   /* the caller then shows nothing */
    s->box[s->nbox++] = b;
    return true;
}
static inline bool sw_edge_add_ring(sw_edge_scene_t *s, sw_ring_t r)
{
    if (s->nring >= SW_EDGE_RINGS) return false;
    s->ring[s->nring++] = r;
    return true;
}

static inline bool sw_box_in_circle(sw_box_t b, int screen, int rim)
{
    double c = (screen - 1) / 2.0, r = screen / 2.0 - rim;
    const int xs[2] = { b.x1, b.x2 + 1 }, ys[2] = { b.y1, b.y2 + 1 };   /* the pixels' outer corners */
    for (int i = 0; i < 2; i++)
        for (int j = 0; j < 2; j++) {
            double dx = xs[i] - 0.5 - c, dy = ys[j] - 0.5 - c;
            if (dx * dx + dy * dy > r * r) return false;
        }
    return b.x1 >= 0 && b.y1 >= 0 && b.x2 < screen && b.y2 < screen;
}

static inline bool sw_ring_has(const sw_ring_t *r, double x, double y)
{
    double dx = x - r->cx, dy = y - r->cy, d = sqrt(dx * dx + dy * dy);
    if (d > r->r_out || d < r->r_out - r->width) return false;
    if (r->full) return true;
    double a = atan2(dy, dx) * 180.0 / M_PI;
    if (a < 0) a += 360.0;
    double s = fmod(fmod((double)r->start, 360.0) + 360.0, 360.0);
    double span = fmod(fmod((double)(r->end - r->start), 360.0) + 360.0, 360.0);
    double off = fmod(a - s + 360.0, 360.0);
    return off <= span;
}

/* The box, grown by gap, meets the ring: its outline crosses it (every
 * pixel of the outline is looked at), or the ring's ends lie inside it. */
static inline bool sw_ring_hit(const sw_ring_t *r, sw_box_t b, int gap)
{
    sw_box_t g = { b.x1 - gap, b.y1 - gap, b.x2 + gap, b.y2 + gap };
    for (int x = g.x1; x <= g.x2; x++)
        if (sw_ring_has(r, x + 0.5, g.y1 + 0.5) || sw_ring_has(r, x + 0.5, g.y2 + 0.5)) return true;
    for (int y = g.y1; y <= g.y2; y++)
        if (sw_ring_has(r, g.x1 + 0.5, y + 0.5) || sw_ring_has(r, g.x2 + 0.5, y + 0.5)) return true;
    if (!r->full) {
        for (int k = 0; k < 2; k++) {
            double a = (k ? r->end : r->start) * M_PI / 180.0, m = r->r_out - r->width / 2.0;
            double x = r->cx + m * cos(a), y = r->cy + m * sin(a);
            if (x >= g.x1 && x <= g.x2 + 1 && y >= g.y1 && y <= g.y2 + 1) return true;
        }
    }
    return false;
}

static inline bool sw_edge_free(const sw_edge_scene_t *s, sw_box_t b)
{
    if (!sw_box_in_circle(b, s->screen, SW_EDGE_RIM)) return false;
    for (int i = 0; i < s->nbox; i++) if (sw_box_hit(b, s->box[i], SW_EDGE_GAP)) return false;
    for (int i = 0; i < s->nring; i++) if (sw_ring_hit(&s->ring[i], b, SW_EDGE_GAP)) return false;
    return true;
}

/* A w x h label wanted at `want` (its top-left). inward: +1 it may move right
 * (a label on the left), -1 left. Tries the row first, moving inward, then
 * rows a little toward the rim and toward the middle. */
static inline bool sw_edge_place(const sw_edge_scene_t *s, sw_box_t want, int inward, sw_box_t *out)
{
    int w = want.x2 - want.x1 + 1, h = want.y2 - want.y1 + 1;
    for (int k = 0; k <= 2 * (SW_EDGE_NUDGE / 4); k++) {
        int dy = (k + 1) / 2 * 4 * (k % 2 ? 1 : -1);
        for (int dx = 0; dx <= SW_EDGE_REACH; dx += 2) {
            sw_box_t b = sw_box(want.x1 + inward * dx, want.y1 + dy, w, h);
            if (sw_edge_free(s, b)) { *out = b; return true; }
        }
    }
    return false;
}
