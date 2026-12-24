#pragma once
/* Local (1.2.26): the glyph pack for characters the built-in 32 px font
 * lacks (GB2312 level 2 such as 炖, and punctuation). Pure: the caller reads
 * the bytes, so the host tests run this code. tools/muse/pack_font.py writes it.
 *
 * "SWGF", little-endian: header 16 B  magic[4] version:u16=1 count:u16 px:u16
 * zero:u16 bytes:u32 (the whole pack); then count index records of 12 B in
 * code point order  cp:u16 w:u8 h:u8 x:i8 y:i8 adv:u8 zero:u8 off:u32;
 * then the glyphs: w*h 4-bit levels, row by row, high nibble first, where a
 * level 0 or 15 is followed by how many more of it come next (0-15). */
#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>
#include <string.h>

#define SWGF_HDR 16
#define SWGF_REC 12
#define SWGF_MAX_GLYPHS 8192
#define SWGF_MAX_PX 48

typedef bool (*swgf_read_t)(void *ctx, uint32_t off, void *dst, uint32_t len);
typedef struct { uint16_t cp; uint8_t w, h; int8_t x, y; uint8_t adv, zero; uint32_t off; } swgf_rec_t;
_Static_assert(sizeof(swgf_rec_t) == SWGF_REC, "index records are read as they lie");

/* Records in a pack of at most `cap` bytes; 0 when it is not one. */
static inline int swgf_count(const uint8_t h[SWGF_HDR], uint32_t cap, uint32_t *bytes)
{
    uint32_t n = h[6] | h[7] << 8;
    *bytes = h[12] | h[13] << 8 | h[14] << 16 | (uint32_t)h[15] << 24;
    if (memcmp(h, "SWGF\1\0", 6) || !n || n > SWGF_MAX_GLYPHS) return 0;
    return *bytes <= cap && *bytes >= SWGF_HDR + n * SWGF_REC ? (int)n : 0;
}

static inline bool swgf_index_ok(const swgf_rec_t *r, int n, uint32_t bytes)
{
    for (int i = 0; i < n; i++) {
        if ((i && r[i].cp <= r[i - 1].cp) || !r[i].w || !r[i].h || r[i].w > SWGF_MAX_PX || r[i].h > SWGF_MAX_PX ||
            r[i].off < SWGF_HDR + (uint32_t)n * SWGF_REC || r[i].off >= bytes) return false;
    }
    return true;
}

static inline const swgf_rec_t *swgf_find(const swgf_rec_t *r, int n, uint32_t cp)
{
    int lo = 0, hi = n;
    while (lo < hi) {
        int mid = (lo + hi) / 2;
        if (r[mid].cp < cp) lo = mid + 1; else hi = mid;
    }
    return lo < n && r[lo].cp == cp ? &r[lo] : NULL;
}

/* The glyph as A8 rows of `stride` bytes. False on a read error or data that
 * runs past the pack; out then holds no more than w*h pixels of it. */
static inline bool swgf_draw(const swgf_rec_t *g, swgf_read_t read, void *ctx, uint32_t bytes,
                             uint8_t *out, uint32_t stride)
{
    uint8_t buf[64];
    uint32_t off = g->off, have = 0, nib = 0, at = 0, total = (uint32_t)g->w * g->h;
    int level = -1;
    while (at < total) {
        if (nib == have * 2) {
            have = bytes > off ? bytes - off : 0;
            if (have > sizeof(buf)) have = sizeof(buf);
            if (!have || !read(ctx, off, buf, have)) return false;
            off += have;
            nib = 0;
        }
        int v = nib & 1 ? buf[nib / 2] & 15 : buf[nib / 2] >> 4;
        nib++;
        uint32_t run = level >= 0 ? (uint32_t)v : 1;
        uint8_t a = (uint8_t)((level >= 0 ? level : v) * 17);
        level = level < 0 && (v == 0 || v == 15) ? v : -1;
        for (; run && at < total; run--, at++) out[at / g->w * stride + at % g->w] = a;
    }
    return true;
}
