#pragma once
/* Local (1.2.39): Muse's replies read aloud, when the wearer has turned it on
 * (Settings > Sound; off until then). The reply's text goes to Deepgram's
 * speech service with the key hold-to-talk uses
 * and comes back as MP3 for the chat task's own player. Never by night (23:00
 * to 06:00), locked, in a call, with the speaker off or before the clock is
 * set: then the reply is only shown, as before, and nothing is sent. */
#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>
#ifdef __cplusplus
extern "C" {
#endif
typedef enum { SW_SPEAK_OFF, SW_SPEAK_COMING, SW_SPEAK_DONE, SW_SPEAK_FAILED } sw_speak_state_t;

void stopwatch_speak_init(void);       /* loads the switch: an internal-stack task */
bool stopwatch_speak_on(void);         /* the switch */
bool stopwatch_speak_set(bool on);     /* kept over restarts; an internal-stack task */
bool stopwatch_speak_allowed(void);    /* a sound may be made now; any task */

/* The chat task's side: one reply at a time. */
bool stopwatch_speak_start(const char *text);             /* false: nothing to say or not allowed */
size_t stopwatch_speak_take(uint8_t *mp3, size_t room);   /* what has come since */
sw_speak_state_t stopwatch_speak_state(void);             /* DONE and FAILED only once take() is dry */
void stopwatch_speak_cancel(void);
#ifdef __cplusplus
}
#endif
