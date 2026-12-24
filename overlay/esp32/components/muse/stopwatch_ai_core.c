#include "stopwatch_ai_core.h"

#include <string.h>

static void put(uint8_t *p, uint32_t v, int n) { while (n--) { *p++ = (uint8_t)v; v >>= 8; } }
static uint32_t get(const uint8_t *p, int n) { uint32_t v = 0; while (n--) v = v << 8 | p[n]; return v; }

void sw_ai_wav_header(uint8_t out[SW_AI_WAV_HDR], uint32_t pcm_bytes, uint32_t rate)
{
    memcpy(out, "RIFF....WAVEfmt ", 16);
    put(out + 4, pcm_bytes + 36, 4);
    put(out + 16, 16, 4);
    put(out + 20, 1, 2);         /* PCM */
    put(out + 22, 1, 2);         /* mono */
    put(out + 24, rate, 4);
    put(out + 28, rate * 2, 4);
    put(out + 32, 2, 2);
    put(out + 34, 16, 2);
    memcpy(out + 36, "data", 4);
    put(out + 40, pcm_bytes, 4);
}

bool sw_ai_wav_read(const uint8_t in[SW_AI_WAV_HDR], uint32_t *pcm_bytes, uint32_t *rate)
{
    *pcm_bytes = get(in + 40, 4) & ~1u;
    *rate = get(in + 24, 4);
    return !memcmp(in, "RIFF", 4) && !memcmp(in + 8, "WAVEfmt ", 8) && get(in + 16, 4) == 16 &&
           get(in + 20, 2) == 1 && get(in + 22, 2) == 1 && get(in + 34, 2) == 16 && !memcmp(in + 36, "data", 4) &&
           *rate >= 8000 && *rate <= 48000 && *pcm_bytes > 0;
}

size_t sw_ai_resample(sw_ai_rs_t *rs, const int16_t *in, size_t n, int16_t *out)
{
    size_t made = 0;
    for (size_t i = 0; i < n; i++) {
        if (!rs->begun) { rs->last = in[i]; rs->begun = true; }
        /* at: how far the next one out lies past `last`, in 1/16000ths of a sample in */
        while (rs->at < 16000) {
            out[made++] = (int16_t)(rs->last + ((int64_t)in[i] - rs->last) * rs->at / 16000);
            rs->at += rs->rate;
        }
        rs->at -= 16000;
        rs->last = in[i];
    }
    return made;
}

void sw_ai_copy(char *out, size_t cap, const char *in)
{
    if (!cap) return;
    size_t n = strnlen(in, cap);
    if (n == cap) {
        n--;
        while (n && ((unsigned char)in[n] & 0xC0) == 0x80) n--;   /* in[n] begins the one that doesn't fit */
    }
    memcpy(out, in, n);
    out[n] = '\0';
}

bool sw_ai_id_ok(const char *id)
{
    return id && strlen(id) == 16 && strspn(id, "0123456789abcdef") == 16;
}

const char *sw_ai_why(int status, const char *code)
{
    static const struct { const char *code, *words; } t[] = {
        { "money", "AI credit used up" },     { "key", "AI key refused" },
        { "busy", "AI is busy, try later" },  { "model", "AI model not available" },
        { "blocked", "AI won't answer that" }, { "offline", "Computer is offline" },
        { "slow", "AI didn't answer" },       { "unheard", "Didn't catch that" },
    };
    if (status == 200) return NULL;
    if (status < 0) return "Computer didn't answer";
    if (status == 401) return "Computer refused";   /* another device key, or a clock more than a minute out */
    if (status == 404) return "No AI on the computer";
    if (status == 409) return "AI is busy, try later";
    for (size_t i = 0; code && i < sizeof(t) / sizeof(t[0]); i++)
        if (!strcmp(code, t[i].code)) return t[i].words;
    return "AI failed";
}

const char *sw_ai_home_why(const char *hint)
{
    if (!hint) return NULL;
    if (!strcmp(hint, "No device key") || !strcmp(hint, "Lights not set up")) return "Computer not set up";
    if (!strcmp(hint, "Lights gateway silent")) return "Computer didn't answer";
    return hint;   /* "Not home", "No clock yet" */
}
