#pragma once
/* Local (1.2.35): what is said while the key is held, written down by
 * Deepgram's live dictation and sent to Muse as a text message. These are the
 * rules only (no RTOS, no network), host-tested; stopwatch_stt.c has the
 * socket and muse_chat_session.cpp the turn. Words go only when the service
 * has called every one of them final after all the sound went up. Anything
 * less is a failure and says so: no recording goes instead, nothing is kept. */
#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>
#include <stdlib.h>
#include <string.h>

#define SW_STT_RATE 16000
#define SW_STT_RING (SW_STT_RATE * 2 * 4)     /* 4 s; behind it the session's own 8 s buffer fills */
#define SW_STT_CHUNK (SW_STT_RATE * 2 / 10)   /* 100 ms */
#define SW_STT_SAID 2048                      /* 15 s of speech is about 300 bytes */
#define SW_STT_TEXT 384                       /* a caption (MUSE_CAPTION_MAX 400) */
#define SW_STT_LAST_US (10 * 1000000LL)       /* from the release to the last word, slow connection included */

/* The words it mishears, so it is told them. The two hints ask for Chinese
 * and English; they do NOT guarantee simplified characters (seen 2026-12-12), so stopwatch_t2s.h converts every result on the watch.
 * mip_opt_out: nothing said here trains their models. */
#define SW_STT_HOST "api.deepgram.com"
#define SW_STT_PATH "/v1/listen?model=nova-3&language=multi&language_hint=zh&language_hint=en" \
    "&encoding=linear16&sample_rate=16000&interim_results=true&smart_format=true&mip_opt_out=true" \
    "&keyterm=StopWatch&keyterm=Claude&keyterm=Codex&keyterm=Muse&keyterm=Home%20Assistant"
#define SW_STT_END "{\"type\":\"CloseStream\"}"   /* answered by the last final, then Metadata */

typedef enum { SW_STT_OFF, SW_STT_LISTENING, SW_STT_DONE, SW_STT_FAILED } sw_stt_state_t;

typedef struct {
    bool open;                /* a partial no final has replaced yet */
    bool cut;                 /* more was said than fits */
    char said[SW_STT_SAID];   /* finished segments */
    char all[2 * SW_STT_SAID + 2];
} sw_stt_words_t;

typedef enum { SW_STT_LINE_OTHER, SW_STT_LINE_PARTIAL, SW_STT_LINE_FINAL, SW_STT_LINE_END } sw_stt_line_t;

/* --- The sound waiting for the socket --- */
typedef struct { uint8_t *buf; size_t head, count; } sw_stt_ring_t;

/* Takes what fits, in whole samples. */
static inline size_t sw_stt_ring_put(sw_stt_ring_t *r, const uint8_t *pcm, size_t n)
{
    if (n > SW_STT_RING - r->count) n = SW_STT_RING - r->count;
    n &= ~(size_t)1;
    size_t at = (r->head + r->count) % SW_STT_RING, first = SW_STT_RING - at;
    if (first > n) first = n;
    memcpy(r->buf + at, pcm, first);
    memcpy(r->buf, pcm + first, n - first);
    r->count += n;
    return n;
}

/* Whole chunks while talking, the rest once the key is up. */
static inline size_t sw_stt_ring_take(sw_stt_ring_t *r, bool ending, uint8_t *out)
{
    size_t n = r->count < SW_STT_CHUNK ? r->count : SW_STT_CHUNK;
    if (!n || (n < SW_STT_CHUNK && !ending)) return 0;
    size_t first = SW_STT_RING - r->head;
    if (first > n) first = n;
    memcpy(out, r->buf + r->head, first);
    memcpy(out + first, r->buf, n - first);
    r->head = (r->head + n) % SW_STT_RING;
    r->count -= n;
    return n;
}

/* --- One message from the service --- */
static inline int sw_stt_hex4(const char *p)
{
    int v = 0;
    for (int i = 0; i < 4; i++) {
        char c = p[i];
        int d = c >= '0' && c <= '9' ? c - '0' : c >= 'a' && c <= 'f' ? c - 'a' + 10 : c >= 'A' && c <= 'F' ? c - 'A' + 10 : -1;
        if (d < 0) return -1;
        v = v * 16 + d;
    }
    return v;
}

/* A JSON string's inside, from just past its quote, into UTF-8. False: not a
 * whole string, or more than fits. */
static inline bool sw_stt_unescape(const char *p, char *out, size_t cap)
{
    size_t n = 0;
    while (*p && *p != '"') {
        unsigned cp = 0;
        if (*p != '\\') {
            if (n + 1 >= cap) return false;
            out[n++] = *p++;
            continue;
        }
        char c = *++p;
        if (!c) return false;
        p++;
        if (c == 'u') {
            int a = sw_stt_hex4(p);
            if (a < 0) return false;
            p += 4;
            cp = (unsigned)a;
            if (cp >= 0xD800 && cp < 0xDC00) {
                int b = p[0] == '\\' && p[1] == 'u' ? sw_stt_hex4(p + 2) : -1;
                if (b < 0xDC00 || b > 0xDFFF) return false;
                cp = 0x10000 + ((cp - 0xD800) << 10) + ((unsigned)b - 0xDC00);
                p += 6;
            } else if (cp >= 0xDC00 && cp < 0xE000) return false;
        } else cp = c == 'n' || c == 'r' || c == 't' || c == 'b' || c == 'f' ? ' ' : (unsigned char)c;
        if (cp < 0x20) cp = ' ';
        if (n + 4 >= cap) return false;
        if (cp < 0x80) out[n++] = (char)cp;
        else if (cp < 0x800) { out[n++] = (char)(0xC0 | cp >> 6); out[n++] = (char)(0x80 | (cp & 63)); }
        else if (cp < 0x10000) { out[n++] = (char)(0xE0 | cp >> 12); out[n++] = (char)(0x80 | (cp >> 6 & 63)); out[n++] = (char)(0x80 | (cp & 63)); }
        else { out[n++] = (char)(0xF0 | cp >> 18); out[n++] = (char)(0x80 | (cp >> 12 & 63)); out[n++] = (char)(0x80 | (cp >> 6 & 63)); out[n++] = (char)(0x80 | (cp & 63)); }
    }
    out[n] = '\0';
    return *p == '"';
}

/* Scanned, not parsed: a message lists every word with its times, and as a
 * tree that is thousands of small blocks of the RAM Wi-Fi needs. Inside a
 * string a quote is escaped, so these keys can't match what was said. */
static inline sw_stt_line_t sw_stt_line(const char *json, char *text, size_t cap)
{
    text[0] = '\0';
    if (strstr(json, "\"type\":\"Metadata\"")) return SW_STT_LINE_END;
    if (!strstr(json, "\"type\":\"Results\"")) return SW_STT_LINE_OTHER;
    static const char key[] = "\"transcript\":\"";
    const char *at = strstr(json, key);   /* the first alternative's */
    if (!at || !sw_stt_unescape(at + sizeof(key) - 1, text, cap)) { text[0] = '\0'; return SW_STT_LINE_OTHER; }
    return strstr(json, "\"is_final\":true") ? SW_STT_LINE_FINAL : SW_STT_LINE_PARTIAL;
}

/* --- The words so far --- */

/* Keeps the newest whole characters that fit. */
static inline void sw_stt_tail(const char *src, char *out, size_t cap)
{
    size_t n = strlen(src);
    if (n >= cap) {
        src += n - (cap - 1);
        while (((unsigned char)*src & 0xC0) == 0x80) src++;
    }
    while (*src == ' ') src++;
    memmove(out, src, strlen(src) + 1);
}

/* Segments join with a space only between letters or digits. */
static inline void sw_stt_hear(sw_stt_words_t *w, bool final, const char *text, char *show, size_t cap)
{
    size_t a = strlen(w->said), b = strlen(text);
    if (b >= SW_STT_SAID) { w->cut = true; b = 0; }
    memcpy(w->all, w->said, a);
    if (a && b && (unsigned char)w->all[a - 1] < 0x80 && (unsigned char)*text < 0x80 && *text != ' ' && w->all[a - 1] != ' ') w->all[a++] = ' ';
    memcpy(w->all + a, text, b);
    w->all[a + b] = '\0';
    if (final) {
        w->cut |= a + b >= sizeof(w->said);
        if (!w->cut) memcpy(w->said, w->all, a + b + 1);
    }
    w->open = !final && b;   /* an empty partial is a pause, not words to come */
    sw_stt_tail(w->all, show, cap);
}

/* The message itself: Chinese gets Chinese punctuation, and the comma a
 * pause left at the end goes. `out` is never longer than 3x `in`. */
static inline void sw_stt_tidy(const char *in, char *out, size_t cap)
{
    size_t n = 0;
    bool han = false;   /* what came before was not ASCII */
    while (*in == ' ') in++;
    for (; *in && n + 4 < cap; in++) {
        const char *full = NULL;
        if (han) switch (*in) {
            case ',': full = "，"; break;
            case '?': full = "？"; break;
            case '!': full = "！"; break;
            case ';': full = "；"; break;
            case ':': full = "："; break;
            case '.': if (!in[1] || in[1] == ' ' || (unsigned char)in[1] >= 0x80) full = "。"; break;
            default: break;
        }
        if (full) { memcpy(out + n, full, 3); n += 3; while (in[1] == ' ') in++; continue; }
        out[n++] = *in;
        han = (unsigned char)*in >= 0x80;
    }
    out[n] = '\0';
    for (;;) {
        if (n && (out[n - 1] == ' ' || out[n - 1] == ',')) out[--n] = '\0';
        else if (n >= 3 && !memcmp(out + n - 3, "，", 3)) out[n -= 3] = '\0';
        else break;
    }
}

/* Once the service has ended in order. False: not a word, or not all of them. */
static inline bool sw_stt_whole(const sw_stt_words_t *w)
{
    return !w->open && !w->cut && w->said[strspn(w->said, " \t\r\n.,!?")] != '\0';
}

/* A key is what their console hands out: letters and digits, so it can go in
 * a header as it is. */
static inline bool sw_stt_key_ok(const char *k)
{
    size_t n = k ? strlen(k) : 0;
    if (n < 20 || n > 128) return false;
    for (size_t i = 0; i < n; i++)
        if (!((k[i] >= '0' && k[i] <= '9') || (k[i] >= 'a' && k[i] <= 'z') || (k[i] >= 'A' && k[i] <= 'Z') ||
              k[i] == '-' || k[i] == '_')) return false;
    return true;
}
