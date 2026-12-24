/* Local (1.2.39): see stopwatch_speak_core.h. */
#include "stopwatch_speak_core.h"

#include <stdbool.h>
#include <string.h>

typedef struct { char *at; size_t n, cap; bool full; } out_t;
typedef struct { const char *whole, *part; int nwhole, npart; const char *end; } num_t;   /* [start, end): 1,200.50 */

static const char *const DIGIT[] = { "零", "一", "二", "三", "四", "五", "六", "七", "八", "九" };

static void put(out_t *o, const char *s, size_t n)
{
    if (o->full || o->n + n >= o->cap) { o->full = true; return; }
    memcpy(o->at + o->n, s, n);
    o->n += n;
    o->at[o->n] = '\0';
}
static void say(out_t *o, const char *s) { put(o, s, strlen(s)); }
static bool digit(char c) { return c >= '0' && c <= '9'; }
static bool letter(char c) { return (c >= 'a' && c <= 'z') || (c >= 'A' && c <= 'Z'); }
static bool starts(const char *s, const char *with) { return !strncmp(s, with, strlen(with)); }

static bool number(const char *s, num_t *v)
{
    if (!digit(*s)) return false;
    const char *p = s;
    while (digit(*p) || (*p == ',' && digit(p[1]) && digit(p[2]) && digit(p[3]) && !digit(p[4]))) p++;
    *v = (num_t){ .whole = s, .nwhole = (int)(p - s), .end = p };
    if (*p == '.' && digit(p[1])) {
        v->part = ++p;
        while (digit(*p)) p++;
        v->npart = (int)(p - v->part);
        v->end = p;
    }
    return true;
}

/* 0-9999 in words; `inner`: thousands of it are missing after a bigger part. */
static void four(out_t *o, int n, bool inner)
{
    static const char *const UNIT[] = { "千", "百", "十", "" };
    bool gap = inner && n < 1000, any = false;
    for (int i = 0, d = 1000; i < 4; i++, d /= 10) {
        int k = n / d % 10;
        if (!k) { gap = gap || any; continue; }
        if (gap) say(o, "零");
        gap = false;
        if (!(k == 1 && d == 10 && !any && !inner)) say(o, DIGIT[k]);   /* 十二, not 一十二 */
        say(o, UNIT[i]);
        any = true;
    }
}

static void words(out_t *o, const num_t *v)
{
    long long n = 0;
    int digits = 0;
    for (int i = 0; i < v->nwhole; i++) if (digit(v->whole[i])) { n = digits < 12 ? n * 10 + (v->whole[i] - '0') : n; digits++; }
    if (digits > 12) {   /* too long to be an amount: one by one */
        for (int i = 0; i < v->nwhole; i++) if (digit(v->whole[i])) say(o, DIGIT[v->whole[i] - '0']);
    } else if (!n) {
        say(o, "零");
    } else {
        int yi = (int)(n / 100000000), wan = (int)(n / 10000 % 10000), one = (int)(n % 10000);
        if (yi) { four(o, yi, false); say(o, "亿"); }
        if (wan) { four(o, wan, yi > 0); say(o, "万"); }
        if (one) four(o, one, yi || wan);
    }
    int m = v->npart;
    while (m && v->part[m - 1] == '0') m--;
    if (m) say(o, "点");
    for (int i = 0; i < m; i++) say(o, DIGIT[v->part[i] - '0']);
}

static const char *degrees(const char *s)
{
    static const char *const SIGN[] = { "°C", "℃", "°", "度" };
    for (int i = 0; i < 4; i++) if (starts(s, SIGN[i])) return s + strlen(SIGN[i]);
    return NULL;
}

/* "3:30" and "15:05", and only those. */
static const char *clock(const char *s, num_t *h, num_t *m)
{
    if (!number(s, h) || h->npart || h->nwhole > 2 || *h->end != ':' || !number(h->end + 1, m)) return NULL;
    if (m->npart || m->nwhole != 2 || *m->end == ':') return NULL;
    int hour = h->nwhole == 2 ? (h->whole[0] - '0') * 10 + h->whole[1] - '0' : h->whole[0] - '0';
    return hour <= 24 && m->whole[0] < '6' ? m->end : NULL;
}

static const char *dash(const char *s)
{
    return *s == '-' || *s == '~' ? s + 1 : starts(s, "–") || starts(s, "—") || starts(s, "～") ? s + 3 : NULL;
}

/* A thing with a number in it, said in words; NULL: nothing of the kind. */
static const char *special(out_t *o, const char *s, char before)
{
    num_t a, b;
    const char *e, *p = s;
    bool us = false;
    if (digit(before) || before == '.' || before == ':') return NULL;   /* the middle of a longer one */
    if (starts(p, "US$") && !letter(before)) { us = true; p += 2; }
    if (*p == '$') {
        if (!number(p + 1, &a)) return NULL;
        words(o, &a);
        e = a.end;
        if (starts(e, "万") || starts(e, "亿")) { put(o, e, 3); e += 3; }
        say(o, us ? "美元" : "元");
        return e;
    }
    if (*s == '-' && !letter(before) && number(s + 1, &a) && (e = degrees(a.end))) {
        say(o, "零下"); words(o, &a); say(o, "度");
        return e;
    }
    if ((e = clock(s, &a, &b))) {
        words(o, &a); say(o, "点");
        if (b.whole[0] == '0' && b.whole[1] != '0') say(o, "零");
        if (b.whole[0] != '0' || b.whole[1] != '0') { words(o, &b); say(o, "分"); }
    } else if (number(s, &a) && *a.end == '%') {
        say(o, "百分之"); words(o, &a);
        e = a.end + 1;
    } else if (number(s, &a) && (e = degrees(a.end)) && !starts(a.end, "度")) {
        words(o, &a); say(o, "度");
    } else {
        return NULL;
    }
    const char *d = dash(e);   /* "3:30-4:15": a span */
    if (d && digit(*d)) { say(o, "到"); return d; }
    return e;
}

static bool ended(const out_t *o)
{
    static const char *const STOP[] = { "。", "！", "？", "，", "；", "：", "、", ".", "!", "?", ",", ";", ":" };
    if (!o->n) return true;
    for (size_t i = 0; i < sizeof(STOP) / sizeof(STOP[0]); i++) {
        size_t n = strlen(STOP[i]);
        if (o->n >= n && !memcmp(o->at + o->n - n, STOP[i], n)) return true;
    }
    return false;
}

size_t sw_speak_text(const char *in, char *out, size_t cap)
{
    if (!cap) return 0;
    out_t o = { out, 0, cap, false };
    out[0] = '\0';
    bool line = true, owed = false;   /* at a line's start; a pause is due before the next word */
    char before = '\0';
    for (const char *s = in; *s && !o.full;) {
        unsigned char c = (unsigned char)*s;
        int n = c < 0x80 ? 1 : c >= 0xC2 && c < 0xE0 ? 2 : c >= 0xE0 && c < 0xF0 ? 3 : c >= 0xF0 && c < 0xF5 ? 4 : 0;
        for (int i = 1; i < n; i++) if (((unsigned char)s[i] & 0xC0) != 0x80) n = 0;
        if (!n) { s++; continue; }
        if (c == '\n' || c == '\r') { owed = owed || !ended(&o); line = true; before = '\0'; s++; continue; }
        if (line && (c == ' ' || c == '#' || c == '>' || ((c == '-' || c == '+') && s[1] == ' '))) { s++; continue; }
        if (c == '*' || c == '`' || c == '_' || c == '|' || (c == '#' && !letter(before))) { s++; continue; }
        unsigned cp = n == 4 ? 0x10000 : n == 3 ? (unsigned)((c & 15) << 12 | (s[1] & 63) << 6 | (s[2] & 63)) : 0;
        if (n == 4 || (cp >= 0x2600 && cp <= 0x27BF) || cp == 0xFE0F || cp == 0x200D) { s += n; continue; }   /* pictures */
        if (starts(s, "【")) { s += n; continue; }
        if (starts(s, "｜") || starts(s, "】")) {   /* (1.2.40) a route's fields (stopwatch_nav_core.h): a short pause, once */
            if (!ended(&o)) say(&o, "，");
            s += n;
            before = '\0';
            continue;
        }
        if (owed) say(&o, "。");
        owed = line = false;
        const char *e;
        if (starts(s, "http://") || starts(s, "https://")) {
            say(&o, "链接");
            while (*s > ' ' && (unsigned char)*s < 0x80) s++;
            before = 'x';
        } else if ((e = special(&o, s, before))) {
            s = e;
            before = '\0';
        } else {
            if (c != '$' && c != '%') put(&o, s, (size_t)n);
            before = n == 1 ? (char)c : '\0';
            s += n;
        }
    }
    return o.n;
}

size_t sw_speak_piece(const char *text, size_t max)
{
    static const char *const STOP[] = { "。", "！", "？", "!", "?", "，", "；", "、", ",", ";" };   /* the first five end a sentence */
    size_t n = strlen(text);
    if (n <= max) return n;
    size_t whole = 0, pause = 0, end = 0;
    for (size_t i = 0; i < n;) {
        unsigned char c = (unsigned char)text[i];
        size_t k = c < 0x80 ? 1 : c < 0xE0 ? 2 : c < 0xF0 ? 3 : 4;
        if (i + k > max) break;
        for (int s = 0; s < 10; s++) {
            if (strncmp(text + i, STOP[s], k) || strlen(STOP[s]) != k) continue;
            if (s < 5) end = i + k; else pause = i + k;
        }
        i += k;
        whole = i;
    }
    return end ? end : pause ? pause : whole ? whole : n;
}

size_t sw_speak_json(const char *text, size_t n, char *out, size_t cap)
{
    static const char HEX[] = "0123456789abcdef";
    out_t o = { out, 0, cap, false };
    say(&o, "{\"text\":\"");
    for (size_t i = 0; i < n; i++) {
        unsigned char c = (unsigned char)text[i];
        if (c == '"' || c == '\\') { char e[2] = { '\\', (char)c }; put(&o, e, 2); }
        else if (c < 0x20) { char e[6] = { '\\', 'u', '0', '0', HEX[c >> 4], HEX[c & 15] }; put(&o, e, 6); }
        else put(&o, text + i, 1);
    }
    say(&o, "\"}");
    return o.full ? 0 : o.n;
}
