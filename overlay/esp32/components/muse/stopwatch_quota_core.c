#include "stopwatch_quota_core.h"

#include <math.h>
#include <stdio.h>
#include <string.h>
#include <time.h>

#include "cJSON.h"

static const char *const IDS[][2] = { { "codex", "Codex/GPT" }, { "claude", "Claude" }, { "muse", "Muse" }, { "duet", "Duet" } };

void sw_quota_unknown(sw_quota_t *q) { memset(q, 0, sizeof(*q)); }

/* Whole UTF-8 characters that fit; nothing at all if there is a control character. */
static void words(char *out, size_t cap, const cJSON *o, const char *key)
{
    const char *s = cJSON_GetStringValue(cJSON_GetObjectItemCaseSensitive(o, key));
    size_t n = s ? strlen(s) : 0;
    out[0] = '\0';
    for (size_t i = 0; i < n; i++) if ((unsigned char)s[i] < ' ' || s[i] == 127) return;
    if (n >= cap) for (n = cap - 1; n && ((unsigned char)s[n] & 0xC0) == 0x80; n--) {}
    if (n) memcpy(out, s, n);
    out[n] = '\0';
}

static double number(const cJSON *o, const char *key, double max)
{
    const cJSON *n = cJSON_GetObjectItemCaseSensitive(o, key);
    return cJSON_IsNumber(n) && isfinite(n->valuedouble) && n->valuedouble >= 0 && n->valuedouble <= max ? n->valuedouble : -1;
}

bool sw_quota_parse(const char *json, sw_quota_t *q)
{
    cJSON *o = json ? cJSON_Parse(json) : NULL;
    const cJSON *v = cJSON_GetObjectItemCaseSensitive(o, "v"), *rows = cJSON_GetObjectItemCaseSensitive(o, "rows"), *r;
    bool ok = cJSON_IsNumber(v) && v->valuedouble == 1 && cJSON_IsArray(rows);
    if (ok) {
        sw_quota_unknown(q);
        cJSON_ArrayForEach(r, rows) {
            if (q->n == SW_QUOTA_ROWS) break;
            sw_quota_row_t *w = &q->row[q->n];
            *w = (sw_quota_row_t){ .used = number(r, "used", 100), .week = number(r, "week", 100),
                                   .left = number(r, "left", 99999), .total = number(r, "total", 99999),
                                   .reset = (int64_t)number(r, "reset", 4e9), .at = (int64_t)number(r, "at", 4e9) };
            words(w->name, sizeof(w->name), r, "name");
            words(w->note, sizeof(w->note), r, "note");
            words(w->money, sizeof(w->money), r, "money");
            const char *id = cJSON_GetStringValue(cJSON_GetObjectItemCaseSensitive(r, "id"));
            for (size_t i = 0; id && !w->name[0] && i < sizeof(IDS) / sizeof(IDS[0]); i++) {
                if (strcmp(id, IDS[i][0])) continue;
                strcpy(w->name, IDS[i][1]);
                if (w->left >= 0 && !w->money[0]) strcpy(w->money, "$");
            }
            if (w->name[0]) q->n++;   /* a row nobody can name is not shown */
        }
    }
    cJSON_Delete(o);
    return ok;
}

/* "19:49", "明天 07:00" or "12月15日". */
static void when(int64_t t, int64_t now, char *out, size_t cap)
{
    time_t a = (time_t)t, b = (time_t)now, c = (time_t)(now + (t < now ? -86400 : 86400));
    struct tm x, y, z;
    localtime_r(&a, &x);
    localtime_r(&b, &y);
    localtime_r(&c, &z);
    bool same = x.tm_yday == y.tm_yday && x.tm_year == y.tm_year, next = x.tm_yday == z.tm_yday && x.tm_year == z.tm_year;
    if (same || next) snprintf(out, cap, "%s%02d:%02d", same ? "" : t < now ? "昨天 " : "明天 ", x.tm_hour, x.tm_min);
    else snprintf(out, cap, "%d月%d日", x.tm_mon + 1, x.tm_mday);
}

void sw_quota_view(const sw_quota_t *q, int row, int64_t now, sw_quota_view_t *v)
{
    const sw_quota_row_t *r = &q->row[row];
    memset(v, 0, sizeof(*v));
    v->name = r->name;
    v->bar = -1;
    strcpy(v->value, "—");
    double used = r->used;
    if (r->left >= 0) {   /* rounded down: never more than there is */
        if (r->left < 100 && r->left > 0) snprintf(v->value, sizeof(v->value), "%s%.2f", r->money, floor(r->left * 100 + 1e-6) / 100);
        else snprintf(v->value, sizeof(v->value), "%s%d", r->money, (int)r->left);
        used = r->total > 0 && r->left <= r->total ? 100 * (1 - r->left / r->total) : -1;
    } else if (used >= 0) {
        snprintf(v->value, sizeof(v->value), "%d%%", (int)lround(used));
    } else {
        strcpy(v->note, r->note[0] ? r->note : "读不到");
        v->stale = true;
        return;
    }
    if (used >= 0) v->bar = (int)lround(used);
    v->high = used > SW_QUOTA_HIGH || r->left == 0;
    char t[24];
    bool over = now && r->reset >= 0 && r->reset <= now;   /* its window has ended: the number is the last one's */
    v->stale = !now || r->at < 0 || now - r->at > SW_QUOTA_STALE_S || over;
    size_t n = 0;
    if (now && r->reset > now) {
        when(r->reset, now, t, sizeof(t));
        n = (size_t)snprintf(v->note, sizeof(v->note), "%s 重置", t);
    } else if (over) {
        n = (size_t)snprintf(v->note, sizeof(v->note), "已重置");
    }
    if (r->left >= 0 && !n)
        n = used >= 0 ? (size_t)snprintf(v->note, sizeof(v->note), "剩余，共 %s%d", r->money, (int)lround(r->total))
                      : (size_t)snprintf(v->note, sizeof(v->note), "余额");
    if (v->stale && now && r->at >= 0) {
        when(r->at, now, t, sizeof(t));
        snprintf(v->note + n, sizeof(v->note) - n, "%s%s 的数", n ? "  " : "", t);
    } else if (v->stale) {
        snprintf(v->note + n, sizeof(v->note) - n, "%s时间不明", n ? "  " : "");
    } else if (r->week >= 0) {
        snprintf(v->note + n, sizeof(v->note) - n, "%s本周 %d%%", n ? "  " : "", (int)lround(r->week));
    }
}
