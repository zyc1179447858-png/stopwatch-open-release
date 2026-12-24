#pragma once
/* StopWatch transitions (1.2.35). The panel's own brightness dips, the new
 * picture is drawn while it is dark, and it comes back: the text never moves,
 * so it is never blurred, and nothing is drawn twice. Pure, host-tested.
 * Feel lives in these four numbers. */
#include <stdbool.h>
#include <stdint.h>
#define SW_FADE_OUT_MS 50
#define SW_FADE_IN_MS 130
#define SW_FADE_SETTLE_MS 20   /* dark at least this long: a page snap lands in it */
#define SW_FADE_DARK_MAX_MS 200   /* and never longer, whatever the drawing does */

enum { SW_FADE_NONE, SW_FADE_OUT, SW_FADE_DARK, SW_FADE_IN };
typedef struct { uint8_t phase; int8_t act; bool framed; int from; int64_t at; } sw_fade_t;

/* 0 dark .. 256 full */
static inline int sw_fade_level(const sw_fade_t *f, int64_t ms)
{
    int64_t t = ms - f->at;
    if (t < 0) t = 0;
    switch (f->phase) {
    case SW_FADE_OUT: return t >= SW_FADE_OUT_MS ? 0 : (int)(f->from * (SW_FADE_OUT_MS - t) / SW_FADE_OUT_MS);
    case SW_FADE_DARK: return 0;
    case SW_FADE_IN: return t >= SW_FADE_IN_MS ? 256 : (int)(256 * t / SW_FADE_IN_MS);
    default: return 256;
    }
}
/* A person's action, done once it is dark (act, not 0) or a page snap (0). */
static inline void sw_fade_out(sw_fade_t *f, int64_t ms, int act)
{
    if (f->phase == SW_FADE_OUT) { if (act) f->act = (int8_t)act; return; }
    if (f->phase == SW_FADE_DARK) f->from = 0;
    else f->from = sw_fade_level(f, ms);
    f->phase = SW_FADE_OUT; f->act = (int8_t)act; f->at = ms; f->framed = false;
}
/* The picture has changed by itself and is about to be drawn. */
static inline void sw_fade_cut(sw_fade_t *f, int64_t ms)
{
    if (f->phase == SW_FADE_OUT || f->phase == SW_FADE_DARK) return;
    f->phase = SW_FADE_DARK; f->act = 0; f->at = ms; f->framed = true;
}
/* Every few ms. Returns the action to do now, if any. */
static inline int sw_fade_run(sw_fade_t *f, int64_t ms)
{
    int act = 0;
    if (f->phase == SW_FADE_OUT && ms - f->at >= SW_FADE_OUT_MS) {
        act = f->act; f->act = 0; f->phase = SW_FADE_DARK; f->at = ms; f->framed = false;
    } else if (f->phase == SW_FADE_DARK && ms - f->at >= SW_FADE_DARK_MAX_MS) {
        f->phase = SW_FADE_IN; f->at = ms;
    } else if (f->phase == SW_FADE_IN && ms - f->at >= SW_FADE_IN_MS) {
        f->phase = SW_FADE_NONE;
    }
    return act;
}
/* The face has been laid out, then the screen drawn: the new picture is there. */
static inline void sw_fade_framed(sw_fade_t *f, int64_t ms)
{
    if (f->phase == SW_FADE_DARK && ms - f->at >= SW_FADE_SETTLE_MS) f->framed = true;
}
static inline void sw_fade_drawn(sw_fade_t *f, int64_t ms)
{
    if (f->phase == SW_FADE_DARK && f->framed) { f->phase = SW_FADE_IN; f->at = ms; }
}
static inline int sw_fade_pct(const sw_fade_t *f, int64_t ms, int pct) { return pct * sw_fade_level(f, ms) / 256; }
