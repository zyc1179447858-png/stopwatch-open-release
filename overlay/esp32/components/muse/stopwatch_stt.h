#pragma once
/* Local (1.2.35): Deepgram live dictation for hold-to-talk; rules in
 * stopwatch_stt_core.h. With no key stored, hold-to-talk sends Muse a
 * recording as before. */
#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>
#include "stopwatch_stt_core.h"
#ifdef __cplusplus
extern "C" {
#endif
void stopwatch_stt_init(void);                /* loads the key: an internal-stack task */
bool stopwatch_stt_ready(void);               /* a key is stored: speech goes as words */
bool stopwatch_stt_auth(char *out, size_t cap); /* (1.2.39) "Token <key>" for stopwatch_speak.c; the caller wipes it */
bool stopwatch_stt_key_set(const char *key);  /* NULL clears it; an internal-stack task */

/* One sentence. These three and poll: the session task. */
bool stopwatch_stt_start(void);
size_t stopwatch_stt_audio(const uint8_t *pcm, size_t bytes);   /* 16 kHz mono; returns what it took */
void stopwatch_stt_finish(void);              /* the key is up, all audio is in */
void stopwatch_stt_cancel(void);              /* closes it, whatever it is doing */

/* LISTENING: *fresh says `text` is newer words to show. DONE: `text` is the
 * message, "" when nothing was heard. FAILED: `text` is why, for the screen. */
sw_stt_state_t stopwatch_stt_poll(char *text, size_t cap, bool *fresh);
#ifdef __cplusplus
}
#endif
