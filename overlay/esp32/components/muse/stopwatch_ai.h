#pragma once
/* Local: hold-to-talk goes to the wearer's own AI instead of Muse, when they
 * have turned that on (SWPROV AI 1, off until then; read at boot, so it never
 * changes under a turn). The watch knows no AI company and holds no key of
 * one: the recording goes to the home gateway (gateway/gateway.py), signed
 * like a lights request, and words, then sound, come back from it.
 *   POST /v1/talk            16 kHz WAV -> {"id", "heard", "reply"}
 *   GET  /v1/talk/<id>/audio -> WAV, only asked for if replies are read aloud
 * On the home network only. Nothing is kept for later: it goes now or not at
 * all, and why not is said on the screen. These stand in for the functions of
 * the same names in muse_chat.h, whose rules they keep. */
#include "muse_chat.h"
#ifdef __cplusplus
extern "C" {
#endif
void stopwatch_ai_init(void);         /* reads the switch: an internal-stack task */
bool stopwatch_ai_on(void);           /* as it was at boot */
bool stopwatch_ai_store(bool on);     /* from the next boot; an internal-stack task */
bool stopwatch_ai_worked(void);       /* it has answered since boot */

/* The voice task's. */
void stopwatch_ai_begin(void);
size_t stopwatch_ai_audio(const int16_t *pcm, size_t frames);   /* takes it all */
void stopwatch_ai_end(void);
void stopwatch_ai_cancel(void);
muse_hatch_ev_t stopwatch_ai_event(char *text, size_t cap);
bool stopwatch_ai_heard(char *out, size_t cap);
bool stopwatch_ai_caption(char *out, size_t cap);
float stopwatch_ai_progress(size_t played, int *message);
size_t stopwatch_ai_read(int16_t *pcm, size_t frames, int wait_ms);
bool stopwatch_ai_hush(void);         /* any task */
#ifdef __cplusplus
}
#endif
