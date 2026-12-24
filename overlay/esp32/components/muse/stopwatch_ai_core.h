#pragma once
/* Local: the wearer's own AI, the parts with no hardware in them
 * (host-tested: tests/test_stopwatch_ai.py). See stopwatch_ai.h. */
#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>
#ifdef __cplusplus
extern "C" {
#endif
#define SW_AI_WAV_HDR 44
/* The header of a 16-bit mono WAV. */
void sw_ai_wav_header(uint8_t out[SW_AI_WAV_HDR], uint32_t pcm_bytes, uint32_t rate);
/* The gateway's reply sound, always written with this same header. False: not one the watch can play. */
bool sw_ai_wav_read(const uint8_t in[SW_AI_WAV_HDR], uint32_t *pcm_bytes, uint32_t *rate);

/* Any rate to 16 kHz, straight lines between samples; keeps its place from one
 * piece to the next. out needs SW_AI_RS_ROOM(n, rate) samples. */
typedef struct { uint32_t rate, at; int16_t last; bool begun; } sw_ai_rs_t;
#define SW_AI_RS_ROOM(n, rate) ((size_t)((uint64_t)(n) * 16000 / (rate)) + 2)
size_t sw_ai_resample(sw_ai_rs_t *rs, const int16_t *in, size_t n, int16_t *out);

/* Copies whole characters only. */
void sw_ai_copy(char *out, size_t cap, const char *in);
bool sw_ai_id_ok(const char *id);   /* 16 hex digits: it goes into a path */
/* What the screen says, in stopwatch_idle_core.c's English. NULL: it worked.
 * status: HTTP, or -1 for no answer. code: the gateway's "code", or NULL. */
const char *sw_ai_why(int status, const char *code);
/* The home check's words (stopwatch_ha.c), which are about lights, for this. */
const char *sw_ai_home_why(const char *hint);
#ifdef __cplusplus
}
#endif
