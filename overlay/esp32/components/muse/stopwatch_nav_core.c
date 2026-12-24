/* Local (1.2.40): see stopwatch_nav_core.h. Pure; host-tested. */
#include "stopwatch_nav_core.h"
#include <stdio.h>
#include <string.h>
#ifdef ESP_PLATFORM
#include "esp_attr.h"
#endif
#include "muse_chat_priv.h"

#ifndef EXT_RAM_BSS_ATTR
#define EXT_RAM_BSS_ATTR
#endif
#define HEAD "【导航】"
#define BAR "｜"

sw_nav_arrow_t sw_nav_act(const char *w)
{
    static const struct { const char *w; sw_nav_arrow_t a; } t[] = {
        { "直行", SW_NAV_UP }, { "左转", SW_NAV_LEFT }, { "右转", SW_NAV_RIGHT }, { "掉头", SW_NAV_UTURN },
        { "步行", SW_NAV_WORD }, { "上楼", SW_NAV_WORD }, { "下楼", SW_NAV_WORD }, { "进站", SW_NAV_WORD },
        { "出站", SW_NAV_WORD }, { "换乘", SW_NAV_WORD }, { "地铁", SW_NAV_WORD }, { "公交", SW_NAV_WORD },
        { "电车", SW_NAV_WORD }, { "火车", SW_NAV_WORD }, { "打车", SW_NAV_WORD }, { "上车", SW_NAV_WORD },
        { "下车", SW_NAV_WORD }, { "到达", SW_NAV_ARRIVE },
    };
    for (size_t i = 0; i < sizeof(t) / sizeof(t[0]); i++) if (!strcmp(w, t[i].w)) return t[i].a;
    return SW_NAV_NOT;
}

/* The next field of a line, trimmed; *at moves past its bar. False: too long. */
static bool field(const char **at, const char *end, char *out, size_t cap)
{
    const char *p = *at, *stop = end;
    size_t bar = 0;
    for (const char *q = p; q < end; q++) {
        if (*q == '|') { stop = q; bar = 1; break; }
        if (end - q >= (long)strlen(BAR) && !memcmp(q, BAR, strlen(BAR))) { stop = q; bar = strlen(BAR); break; }
    }
    *at = stop + bar;
    while (p < stop && *p == ' ') p++;
    while (stop > p && stop[-1] == ' ') stop--;
    if ((size_t)(stop - p) >= cap) return false;
    memcpy(out, p, (size_t)(stop - p));
    out[stop - p] = '\0';
    return true;
}

static const char *line_end(const char *p) { const char *e = strchr(p, '\n'); return e ? e : p + strlen(p); }
static bool blank(const char *p, const char *e) { while (p < e && *p == ' ') p++; return p == e; }

static bool step(const char *p, const char *e, sw_nav_card_t *c)
{
    if ((size_t)(e - p) >= SW_NAV_LINE || !field(&p, e, c->act, sizeof(c->act)) || !field(&p, e, c->big, sizeof(c->big)) ||
        !field(&p, e, c->name, sizeof(c->name)) || !field(&p, e, c->note, sizeof(c->note)) || p != e) return false;   /* a fifth field: not this shape */
    c->arrow = sw_nav_act(c->act);
    return c->arrow != SW_NAV_NOT && (c->big[0] || c->name[0] || c->note[0] || c->arrow == SW_NAV_ARRIVE);
}

static bool head(const char *p, const char *e, sw_nav_card_t *c)
{
    if ((size_t)(e - p) >= SW_NAV_HEAD || (size_t)(e - p) <= strlen(HEAD) || memcmp(p, HEAD, strlen(HEAD))) return false;
    p += strlen(HEAD);
    return field(&p, e, c->dest, sizeof(c->dest)) && c->dest[0] && field(&p, e, c->when, sizeof(c->when)) && p == e;
}

/* The route's first line and the end of its last step. */
static int find(const char *text, const char **from, const char **to)
{
    EXT_RAM_BSS_ATTR static sw_nav_card_t c;   /* callers hold the review lock or are the LVGL task; only a scratch pad */
    const char *p = text, *e;
    for (;; p = e + 1) {
        e = line_end(p);
        if (!strncmp(p, HEAD, strlen(HEAD))) break;
        if (!*e) return 0;
    }
    if (!head(p, e, &c) || strstr(e, "\n" HEAD)) return 0;   /* two routes: which one is not for the watch to say */
    *from = p;
    int n = 0;
    while (*e) {
        p = e + 1;
        e = line_end(p);
        if (blank(p, e)) { if (n || !*e) break; continue; }
        if (n == SW_NAV_MAX_STEPS || !step(p, e, &c)) return 0;
        *to = e;
        n++;
    }
    return n;
}

bool sw_nav_span(const char *text, const char **from, const char **to) { return text && find(text, from, to) > 0; }
int sw_nav_steps(const char *text) { const char *a, *b; return text ? find(text, &a, &b) : 0; }

int sw_nav_reply_page(const char *text, int page, char *out, size_t cap)
{
    const char *from = NULL, *to = NULL;
    int n = text ? find(text, &from, &to) : 0;
    size_t before = n ? (size_t)(from - text) : 0, after = n ? strlen(to) : 0;
    const char *he = n ? line_end(from) : NULL;
    if (!n || before + after + 2 > SW_NAV_REST || SW_NAV_HEAD + SW_NAV_LINE > cap)
        return muse_chat_caption_page(text, page, out, cap);
    EXT_RAM_BSS_ATTR static char rest[SW_NAV_REST];
    memcpy(rest, text, before);
    size_t keep = before;
    while (keep && (rest[keep - 1] == '\n' || rest[keep - 1] == ' ')) keep--;
    const char *tail = to;
    while (*tail == '\n' || *tail == ' ') tail++;
    if (keep && *tail) rest[keep++] = '\n';
    strcpy(rest + keep, tail);
    int more = rest[0] ? muse_chat_caption_page(rest, page < n ? 0 : page - n, out, cap) : 0;
    if (page >= n && more) return n + more;
    if (page >= n) page = n - 1;
    if (page < 0) page = 0;
    const char *p = he;
    for (int i = -1; i < page;) {
        const char *e = line_end(++p);
        if (!blank(p, e)) i++;
        if (i == page) {
            snprintf(out, cap, "%.*s\n%.*s", (int)(he - from), from, (int)(e - p), p);
            break;
        }
        p = e;
    }
    return n + more;
}

bool sw_nav_card(const char *page, sw_nav_card_t *card)
{
    const char *e = page ? line_end(page) : NULL;
    if (!e || !*e || strchr(e + 1, '\n')) return false;
    return head(page, e, card) && step(e + 1, e + 1 + strlen(e + 1), card);
}
