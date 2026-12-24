#pragma once
/* Local (1.2.26): everything about the idle face that needs no LVGL and no
 * hardware, so the host tests run the shipped code.
 *
 * Pack "BANI" (little-endian, unpadded; idle-face-anim/PLAN.md):
 *   header 20 B  magic[4] version:u16=1 w:u16 h:u16 states:u16 records:u32 index:u32
 *   index  12 B  state:u8 kind:u8(0 base,1 diff) frame:u16 offset:u32 bytes:u32
 *   record 16 B  x y w h:u16 raw:u32 zlib:u32, then zlib RGB565LE
 * Frame 0 of a state is a full picture; every other frame is one rectangle
 * over frame 0. The rectangle's own pixels are put back before the next.
 *
 * Version 2, a reel: one loop of whole pictures that every state shares, each
 * state in its own colours and at its own pace (tools/muse/pack_reel.py):
 *   header 20 B  as above, version=2, records = frames in the loop
 *   ms     u16 x states: how long a frame stays; 0: the first one, still
 *   colour 256 x u16 RGB565LE x states
 *   colour again, for the faces
 *   index  8 B   offset:u32 zlib:u32, then zlib of w x h colour numbers (u8)
 *   face  16 B   x states x frames, after the index: offset:u32 zlib:u32
 *                x y w h:u16; laid over that frame in that state, in the second
 *                colours, number 255 left as it is. zlib 0: none */
#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>

enum {
    SW_FACEPACK_IDLE = 0, SW_FACEPACK_LISTENING, SW_FACEPACK_THINKING,
    SW_FACEPACK_ERROR, SW_FACEPACK_HAPPY, SW_FACEPACK_SLEEP, SW_FACEPACK_STATES
};
#define SW_FACEPACK_PX 466
#define SW_FACEPACK_FRAMES 3
#define SW_FACEPACK_HDR 20
#define SW_FACEPACK_IDX 12
#define SW_FACEPACK_REC 16
#define SW_FACEPACK_REEL_MAX 96
#define SW_FACEPACK_COLOURS 512   /* bytes, a state */
#define SW_FACEPACK_REEL_HDR (SW_FACEPACK_HDR + SW_FACEPACK_STATES * (2 + 2 * SW_FACEPACK_COLOURS))
#define SW_FACEPACK_REEL_ROW (8 + 16 * SW_FACEPACK_STATES)   /* index bytes, a frame */
#define SW_FACEPACK_BASE_RAW ((uint32_t)SW_FACEPACK_PX * SW_FACEPACK_PX * 2)

typedef struct { uint16_t x, y, w, h; } sw_rect_t;
typedef struct { uint32_t data, zlib; sw_rect_t r; bool present; } sw_facepack_rec_t;

typedef struct {
    bool (*read)(void *ctx, uint32_t off, void *dst, uint32_t len);
    /* Whole zlib stream to exactly raw bytes. */
    bool (*inflate)(const uint8_t *z, uint32_t zlen, uint8_t *dst, uint32_t raw);
    void *(*alloc)(size_t n);
    void (*release)(void *p);
    void *ctx;
} sw_facepack_io_t;

typedef struct {
    sw_facepack_io_t io;
    sw_facepack_rec_t rec[SW_FACEPACK_STATES][SW_FACEPACK_FRAMES];
    uint16_t *canvas, *under;   /* the picture; what the current rectangle covers */
    uint32_t under_bytes;
    uint32_t reel_index;
    uint16_t reel, reel_ms[SW_FACEPACK_STATES];   /* frames in the loop; 0: version 1 */
    bool usable;
    sw_rect_t covered;
    int state, frame;           /* what canvas holds; -1: nothing usable */
} sw_facepack_t;

typedef enum { SW_SHOW_SAME, SW_SHOW_DREW, SW_SHOW_NOMEM, SW_SHOW_BAD } sw_show_t;

/* Checks every offset before trusting any. False: not a usable pack. */
bool sw_facepack_open(sw_facepack_t *b, const sw_facepack_io_t *io, uint32_t size);
/* Puts (state, frame) in canvas; *dirty is the part that changed. NOMEM is
 * worth a retry later, BAD is not. A frame the pack lacks shows frame 0. */
sw_show_t sw_facepack_show(sw_facepack_t *b, int state, int frame, sw_rect_t *dirty);
/* The frame a state shows this long after it began (PLAN.md's table). */
int sw_facepack_frame_at(int state, int64_t ms);
/* The same for this pack: a reel goes by its own pace. */
int sw_facepack_frame(const sw_facepack_t *b, int state, int64_t ms);

typedef enum { SW_ACT_IDLE, SW_ACT_LISTENING, SW_ACT_THINKING, SW_ACT_ERROR, SW_ACT_OFF } sw_act_t;
/* hour: Local, or -1 while the clock has never been set. */
int sw_facepack_pick(sw_act_t act, bool busy, bool sad, bool happy, int hour);

/* The official English status, in Chinese; *bad: something failed. Text the
 * table does not know comes back unchanged, *bad false. */
const char *sw_idle_zh(const char *en, bool *bad);
