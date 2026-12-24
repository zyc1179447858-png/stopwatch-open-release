#pragma once
/* Caption-face refresh decision, pure and host tested. The face a caption
 * takes depends on the mode (a short voice-note reply gets the A hero only
 * while SPEAKING), so a mode change must redraw it once even when the text
 * and layout are unchanged -- the opening caption is already set while
 * THINKING, and without this the hero never showed while it spoke. Modes
 * come in as plain ints (muse_mode_t values, -1 before the first frame) so
 * this stays free of UI and state headers. */
#include <stdbool.h>

static inline bool stopwatch_caption_refresh(int prev_mode, int mode,
                                             bool fresh_so_far,
                                             bool answer_changed,
                                             bool locked_changed)
{
    return fresh_so_far || answer_changed || locked_changed ||
           prev_mode != mode;
}
