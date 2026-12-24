#pragma once
/* Wired dictation PCM probe: pure decisions shared by the firmware and the
 * host tests (esp32/tests/stopwatch_dict_probe_harness.c). Header-only like
 * stopwatch_lock_policy.h, so no build list changes.
 *
 * The bench feeds 16 kHz PCM16LE (the mic's own format) as base64 console
 * lines into the real /api/voice/dictation stream, to learn whether the VM
 * has ASR behind it and how late its partials land, without a person
 * speaking and without flipping VOICE_NOTE for real presses. 576 B of PCM
 * (18 ms) base64s to 768 chars, so ">dict.pcm=" + chunk + LF fits the
 * wired console's 1024-byte line; 15 s matches what Muse stops a note at. */
#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>
#include <string.h>

/* Compiled out of every product build (review 2026-12-12). A bench build
 * passes -DSW_DICT_PROBE_ENABLE=1 for both muse_chat_session.cpp and
 * muse_input.c; nothing else turns it on. */
#ifndef SW_DICT_PROBE_ENABLE
#define SW_DICT_PROBE_ENABLE 0
#endif

#define SW_DICT_CHUNK_MAX_BYTES 576
#define SW_DICT_MAX_FRAMES (15 * 16000)

static inline int sw_dict_b64_val(char c)
{
    if (c >= 'A' && c <= 'Z') return c - 'A';
    if (c >= 'a' && c <= 'z') return c - 'a' + 26;
    if (c >= '0' && c <= '9') return c - '0' + 52;
    if (c == '+') return 62;
    if (c == '/') return 63;
    return -1;
}

/* Strict base64: whole quads, no whitespace, padding only as the last one
 * or two chars. Bytes written, or -1 (nothing is promised about `out`). */
static inline long sw_dict_b64_decode(const char *in, uint8_t *out, size_t cap)
{
    if (!in || !out) return -1;
    size_t n = strlen(in);
    if (!n || n % 4) return -1;
    size_t pad = in[n - 1] == '=' ? (in[n - 2] == '=' ? 2 : 1) : 0;
    size_t bytes = n / 4 * 3 - pad;
    if (bytes > cap) return -1;
    size_t o = 0;
    for (size_t i = 0; i < n; i += 4) {
        int v[4];
        for (int j = 0; j < 4; j++) {
            char c = in[i + j];
            if (c == '=') {
                if (i + j < n - pad) return -1;   /* padding only at the very end */
                v[j] = 0;
            } else if ((v[j] = sw_dict_b64_val(c)) < 0) {
                return -1;
            }
        }
        if (i + 4 == n && ((pad == 1 && (v[2] & 3)) || (pad == 2 && (v[1] & 15)))) return -1;
        uint32_t w = ((uint32_t)v[0] << 18) | ((uint32_t)v[1] << 12) | ((uint32_t)v[2] << 6) | (uint32_t)v[3];
        if (o < bytes) out[o++] = (uint8_t)(w >> 16);
        if (o < bytes) out[o++] = (uint8_t)(w >> 8);
        if (o < bytes) out[o++] = (uint8_t)w;
    }
    return (long)bytes;
}

/* One PCM chunk may enter the turn's mic backlog only while a probe is
 * listening (never into a real voice note), as whole frames, within the
 * chunk and total caps. */
static inline bool sw_dict_pcm_accept(bool listening, size_t total_frames, size_t bytes)
{
    return listening && bytes && !(bytes & 1) && bytes <= SW_DICT_CHUNK_MAX_BYTES &&
           total_frames <= SW_DICT_MAX_FRAMES && bytes / 2 <= SW_DICT_MAX_FRAMES - total_frames;
}
