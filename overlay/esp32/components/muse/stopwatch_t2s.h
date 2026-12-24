#pragma once
/* Local (1.2.37): dictation sometimes comes back in traditional characters
 * (language=multi; seen 2026-12-12), which the StopWatch's
 * simplified font can't show. Every way text reaches the screen turns each
 * into its simplified form as it comes in: the dictation (stopwatch_stt.c),
 * Muse's replies and the kept reply (muse_chat_session.cpp) and a call's
 * captions (muse_voice_call.cpp). What is still missing from the font then
 * draws nothing, never a box (LV_USE_FONT_PLACEHOLDER off, muse_ui.c). Pure,
 * host-tested (tests/test_stopwatch_t2s.py).
 * The table is generated from OpenCC (tools/gen_stopwatch_t2s.py): first
 * choice, BMP to BMP, so every swap is 3 UTF-8 bytes for 3 and works in
 * place, and a length checked before is still right after. Character by
 * character, not by phrase: 後->后, 髮/發->发, 乾->干 (so 乾隆 comes out 干隆),
 * 著 stays 著. Simplified, ASCII, emoji and broken bytes are left alone. */
#include <stddef.h>
#include <stdint.h>
#include "stopwatch_t2s_table.h"   /* SW_T2S[][2], sorted by the first */

static inline uint16_t sw_t2s_char(uint16_t cp)
{
    size_t lo = 0, hi = SW_T2S_COUNT;
    while (lo < hi) {
        size_t mid = lo + (hi - lo) / 2;
        if (SW_T2S[mid][0] == cp) return SW_T2S[mid][1];
        if (SW_T2S[mid][0] < cp) lo = mid + 1;
        else hi = mid;
    }
    return cp;
}

/* The one walk: changes in place when `write`, else only counts. Only a
 * well-formed 3-byte sequence is ever read as a character. */
static inline size_t sw_t2s_walk(char *s, int write)
{
    size_t n = 0;
    if (!s) return 0;
    for (unsigned char *p = (unsigned char *)s; *p;) {
        if ((p[0] & 0xF0) == 0xE0 && (p[1] & 0xC0) == 0x80 && (p[2] & 0xC0) == 0x80) {
            uint16_t cp = (uint16_t)(((p[0] & 0x0Fu) << 12) | ((p[1] & 0x3Fu) << 6) | (p[2] & 0x3Fu));
            uint16_t to = cp >= 0x800 ? sw_t2s_char(cp) : cp;   /* below: an overlong form, kept */
            if (to != cp) {
                if (write) {
                    p[0] = (unsigned char)(0xE0u | (to >> 12));
                    p[1] = (unsigned char)(0x80u | ((to >> 6) & 0x3Fu));
                    p[2] = (unsigned char)(0x80u | (to & 0x3Fu));
                }
                n++;
            }
            p += 3;
        } else {
            p++;
        }
    }
    return n;
}
/* In place, NUL-terminated; returns how many characters it changed. */
static inline size_t sw_t2s_inplace(char *s) { return sw_t2s_walk(s, 1); }
/* How many it would change; nothing is written. */
static inline size_t sw_t2s_count(const char *s) { return sw_t2s_walk((char *)s, 0); }
/* From `from` on, starting at the first whole character at or after it: for
 * text appended in pieces, where a character may have been cut by the last
 * piece and completed by this one (from = old length - 2). */
static inline size_t sw_t2s_from(char *s, size_t from)
{
    if (!s) return 0;
    while (from && ((unsigned char)s[from] & 0xC0) == 0x80) from--;   /* back to that character's lead byte */
    return sw_t2s_inplace(s + from);
}
