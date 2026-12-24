/*
 * Local module (2026-12-10): the board's speaker makeup gain for realtime
 * call audio. Upstream applies muse_board_t.speaker_boost_db10 only to the
 * BLE stream_audio player (mg_boost_t in muse_gadget_ble/mg_play.c, not
 * compiled without CONFIG_MUSE_GADGET_BLE_AUDIO); the Wi-Fi realtime call
 * wrote PCM to the codec as it came. This is that same stage, header-only:
 * gain rising from 0 at half volume to the board's max at 100, behind a
 * peak limiter so the codec's own +3.6 dB at full volume cannot clip.
 * Parameters live here and in the board file only:
 *   max gain  = muse_board_t.speaker_boost_db10 (StopWatch: 60 = +6.0 dB)
 *   ceiling   = MUSE_CALL_BOOST_CEILING (-4 dBFS, as upstream MG_BOOST_CEILING)
 *   start vol = MUSE_CALL_BOOST_START_VOLUME (no boost at or below it)
 */
#pragma once

#include <math.h>
#include <stddef.h>
#include <stdint.h>

#define MUSE_CALL_BOOST_CEILING 20675     /* -4 dBFS */
#define MUSE_CALL_BOOST_START_VOLUME 50   /* 0 dB up to here, board max at 100 */

typedef struct {
    int db10;           /* the gain now, tenths of a dB */
    int32_t gain_q12;
    int32_t env;        /* the boosted signal's peak envelope */
} muse_call_boost_t;

static inline int muse_call_boost_for_volume(int max_db10, int volume)
{
    if (max_db10 <= 0 || volume <= MUSE_CALL_BOOST_START_VOLUME) {
        return 0;
    }
    if (volume > 100) {
        volume = 100;
    }
    int span = 100 - MUSE_CALL_BOOST_START_VOLUME;
    return (max_db10 * (volume - MUSE_CALL_BOOST_START_VOLUME) + span / 2) / span;
}

static inline void muse_call_boost_run(muse_call_boost_t *b, int db10, int16_t *pcm, size_t n)
{
    if (db10 != b->db10 || (db10 > 0 && !b->gain_q12)) {
        b->db10 = db10;
        b->gain_q12 = db10 > 0 ? (int32_t)lroundf(4096.0f * powf(10.0f, (float)db10 / 200.0f)) : 4096;
    }
    if (b->db10 <= 0) {
        return;   /* untouched */
    }
    int32_t env = b->env;
    for (size_t i = 0; i < n; i++) {
        int32_t y = (pcm[i] * b->gain_q12 + 2048) >> 12;
        int32_t a = y < 0 ? -y : y;
        env -= env >> 10;              /* release: 1024 samples, 64 ms at 16 kHz */
        if (a > env) {
            env = a;                   /* attack: at once, so nothing gets past */
        }
        if (env > MUSE_CALL_BOOST_CEILING) {
            y = (int32_t)((int64_t)y * MUSE_CALL_BOOST_CEILING / env);
        }
        pcm[i] = (int16_t)y;
    }
    b->env = env;
}
