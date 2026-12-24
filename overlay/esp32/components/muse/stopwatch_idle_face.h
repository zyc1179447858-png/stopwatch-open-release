#pragma once
/* Local (1.2.26): the StopWatch's idle face -- the idle picture full
 * screen, the local clock above it, battery top right, one status line
 * below, all in LXGW WenKai. It is opaque and covers every official face
 * element, so none of their lettering can show through. The artwork is a
 * raw pack at offset 0 of the files partition (stopwatch_idle_core.h),
 * never in the app image or OTA; without it the face keeps its text. */
#include <stdbool.h>
#include <stdint.h>
#include "lvgl.h"
#include "stopwatch_idle_core.h"

/* (1.2.39) Clock, sun and date moved in: the halberd passes every minute without touching one. */
#define SW_IDLE_CLOCK_Y 24
#define SW_IDLE_CLOCK_W 134
#define SW_IDLE_BATTERY_Y 60
#define SW_IDLE_BATTERY_X 300   /* clear of the bone (stopwatch_deco_core.h) */
#define SW_IDLE_LINE_Y 400
#define SW_IDLE_LINE_W 176
#define SW_IDLE_LINE_H 24

typedef struct {
    sw_act_t act;
    bool busy;              /* Muse works on something of its own */
    bool cover;             /* not up, but nothing of the face is either: stays, still */
    bool locked;            /* fixed text only: no caption, no moods */
    const char *clock;      /* "HH:MM", or "" while the time is unknown */
    int hour, minute;       /* Local, -1 with it */
    int month, mday, wday;  /* 1-12, 1-31, 0 = Sunday; 0 with it */
    const char *caption;    /* the transient hint or failure, "" for none */
    const char *status;     /* connection / state words */
    uint32_t happy_seq;     /* muse_state_happy_seq(): a turn completed */
} sw_idle_view_t;

void stopwatch_idle_face_build(lv_obj_t *parent, const lv_font_t *font20, const lv_font_t *font48);
/* LVGL task only. up false stops its animation and, without v->cover, hides it. */
void stopwatch_idle_face_tick(bool up, const sw_idle_view_t *v);
/* (1.2.37) LVGL task only. How many patterns there are (0: none usable), and
 * the next one up (kept across restarts). False: one pattern, or it didn't
 * open and the one before stays. stopwatch_face_patterns.h has the layout. */
/* Characters kept on the watch: 0 Lü Bu, 1 the cats. One is up at a time, picked in
 * Settings > Watch face and kept across restarts; a tap only goes round the patterns
 * of that one. LVGL task only. stopwatch_idle_face_set(): the one up, -1 for neither. */
#define STOPWATCH_FACE_SETS 2
bool stopwatch_idle_face_has_set(int set);
int stopwatch_idle_face_set(void);
bool stopwatch_idle_face_use_set(int set);
int stopwatch_idle_face_patterns(void);
bool stopwatch_idle_face_next_pattern(void);
/* (1.2.38) The screen just went dark: the next pattern is drawn for when it lights,
 * so the cats take turns (both, then each alone). Not saved: no flash wear. */
void stopwatch_idle_face_rotate(void);
