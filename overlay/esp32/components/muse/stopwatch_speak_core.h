#pragma once
/* Local (1.2.39): a reply as it is read aloud. The voice says plain digits well
 * but gets "20%", "$38.50" and "3:30" wrong, so those become words here; marks,
 * links and pictures that can't be said go. Pure, host-tested. */
#include <stdbool.h>
#include <stddef.h>
/* UTF-8 in and out, always ended and never cut inside a character. Returns the length. */
size_t sw_speak_text(const char *in, char *out, size_t cap);

/* The service takes 2000 characters at a time: how many bytes of `text` go
 * next. All of it when it fits in `max`, else up to the last sentence's end in
 * reach, else the last pause, else the last whole character. */
size_t sw_speak_piece(const char *text, size_t max);
/* n bytes of text as {"text":"..."}; 0 when it doesn't fit. */
size_t sw_speak_json(const char *text, size_t n, char *out, size_t cap);

/* Whether the watch may make a sound by itself. All must hold; not knowing the
 * hour is not "day". */
typedef struct { bool on, key, speaker, locked, call, hour_known; int hour; } sw_speak_when_t;
static inline bool sw_speak_ok(const sw_speak_when_t *w)
{
    return w->on && w->key && w->speaker && !w->locked && !w->call && w->hour_known && w->hour >= 6 && w->hour < 23;
}
