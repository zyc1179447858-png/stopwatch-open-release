#pragma once
/* Local (1.2.37): more than one pattern for the idle face (the wearer's word:
 * a tap on the idle face shows another pattern, never the text again). Each
 * pattern is a whole pack in stopwatch_idle_core.h's "BANI" format, with the
 * same states, so moods and the clock work the same on every one. In the
 * files partition: the first at offset 0 as before (an existing flash is
 * one pattern and keeps working), each next one at the first 4 KB boundary
 * after the end of the one before (tools/sw_face_packs.py writes them so).
 * Pure, host-tested (tests/test_stopwatch_face_patterns.py). */
#include <stdbool.h>
#include <stdint.h>
#include "stopwatch_idle_core.h"

#define SW_FACE_MAX 12         /* patterns looked for, in each partition (1.2.42: was 4) */
#define SW_FACE_ALIGN 4096u    /* a flash sector: each pack can be written alone */

/* A pack at `base` of another reader: every read moves by base. */
typedef struct { sw_facepack_io_t under; uint32_t base; } sw_face_at_t;
void sw_face_io(sw_face_at_t *at, const sw_facepack_io_t *under, uint32_t base, sw_facepack_io_t *out);

/* Bytes from the pack's start to just past the last thing it names (its
 * index or a record); 0 when it is not a pack. */
uint32_t sw_facepack_pack_end(const sw_facepack_io_t *io, uint32_t size);

/* Where the patterns start: 0, then each next whole pack. `probe` is any
 * sw_facepack_t to open them in (nothing is allocated). Returns how many,
 * 0 when not even the first opens. */
int sw_face_discover(const sw_facepack_io_t *io, uint32_t size, sw_facepack_t *probe, uint32_t bases[SW_FACE_MAX]);

/* sw_facepack_open() of another pack into a face already showing one: its
 * canvas (the picture LVGL holds) and, when big enough, its spare buffer are
 * kept, so nothing is freed under LVGL. False: `b` is not usable now, but
 * still owns them; open the old one again. */
bool sw_facepack_reopen(sw_facepack_t *b, const sw_facepack_io_t *io, uint32_t size);

static inline uint32_t sw_face_align(uint32_t n) { return (n + SW_FACE_ALIGN - 1) & ~(SW_FACE_ALIGN - 1); }
/* (1.2.39) What a still tap on the face does. Words up: they are put away first. Otherwise whenever a cat can be
 * seen, thinking and speaking included, the next one comes; never while the watch listens or is in a call. */
typedef enum { SW_TAP_NOTHING, SW_TAP_CLOSE, SW_TAP_PATTERN } sw_tap_t;
static inline sw_tap_t sw_face_tap(bool review, bool turn, bool words, bool listening, bool call)
{
    if (call) return SW_TAP_NOTHING;
    if (review || (turn && words)) return SW_TAP_CLOSE;
    return listening ? SW_TAP_NOTHING : SW_TAP_PATTERN;
}
static inline int sw_face_next(int at, int count) { return count > 1 ? (at + 1) % count : 0; }
