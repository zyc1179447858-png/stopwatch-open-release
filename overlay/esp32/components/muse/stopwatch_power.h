#pragma once
/* StopWatch on battery (1.2.32). Only the plain watch face saves: a reply
 * being read, a call, a turn and USB power keep the person's own settings.
 * Any touch or key is full brightness again at once. Pure, host-tested. */
#include <stdbool.h>
#define SW_POWER_DIM_S 20       /* untouched this long: dim */
#define SW_POWER_DIM_PCT 35     /* of the person's brightness */
#define SW_POWER_DIM_MIN 12     /* still readable */
#define SW_POWER_SLEEP_S 60     /* the face goes dark by then */
/* (1.2.36) 8 -> 20 s and 25 -> 60 s. With the stored timeout at 30 s the plain
 * face dims at 20 s and goes dark at 30 s (the shorter choice is kept); 60 s
 * only caps a longer choice. Dimming must come first, or it never shows. */
#if SW_POWER_DIM_S >= SW_POWER_SLEEP_S
#error "stopwatch_power.h: the face must dim before it goes dark"
#endif

static inline int sw_power_brightness(int pct, bool battery, bool plain_face, float idle_s)
{
    if (!battery || !plain_face || idle_s < SW_POWER_DIM_S) return pct;
    int dim = pct * SW_POWER_DIM_PCT / 100;
    if (dim < SW_POWER_DIM_MIN) dim = SW_POWER_DIM_MIN;
    return dim < pct ? dim : pct;
}

/* 0 is the person's "never": kept. A shorter choice of theirs is kept too. */
static inline int sw_power_sleep_after(int setting, bool battery, bool plain_face)
{
    return battery && plain_face && setting > SW_POWER_SLEEP_S ? SW_POWER_SLEEP_S : setting;
}
