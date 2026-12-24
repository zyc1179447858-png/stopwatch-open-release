/* Colour spans for the StopWatch review page (slice3, colour only).
 * Rules are the colour subset of the tested local-rules prototype
 * (design/rules/parser.py scan_numbers/highlights, RULES.md section 8):
 * amber number spans lock first, red dictionary words second, longest
 * match, no overlap, punctuation warm. Title/hero/action stay slice4.
 * Hand scanner over UTF-8 bytes, no regex, no allocation. */
#include "stopwatch_text_color.h"

#include <stdbool.h>
#include <stdint.h>
#include <stdio.h>
#include <string.h>

/* Dictionaries: maintain here, logic below does not change. */
static const char *const UNITS[] = {
    "分钟", "小时", "公里", "公斤", "毫克", "厘米", "毫米", "轮", "次", "个",
    "天", "秒", "分", "度", "步", "颗", "片", "只", "张", "件", "台", "本",
    "元", "块", "盏", "层", "人", "年", "刀",
    "月", "点", "号", "日", "楼", "种", "倍", "岁", "斤", "杯", "瓶", "家",
    "位", "条", "份", "遍", "页", "级", "期", "周", "星期", "盒", "包", "套",
    "minutes", "minute", "rounds", "round", "hours", "hour", "days", "day",
    "steps", "items", "km", "mg", "ml",
};
static const char *const RED[] = {
    "阳台", "订单", "浇花", "失败", "警告", "注意", "断电", "漏水",
    "周一", "周二", "周三", "周四", "周五", "周六", "周日", "failed", "warning",
};
/* 0-11 are digits (两 = 2, 十 = 11 kept as a place word), then places. */
static const char *const CN[] = {"零", "一", "二", "两", "三", "四",
                                 "五", "六", "七", "八", "九", "十",
                                 "百", "千", "万", "亿"};
#define CN_TEN 11
#define CN_HUNDRED 12
#define COUNT(a) (sizeof(a) / sizeof((a)[0]))

typedef struct { uint16_t s, e; uint8_t red; } Span;
/* Scratch off the 8KB LVGL task stack (1.2.12 panic lesson); LVGL-task
 * only callers, not reentrant. Host builds get a plain static. */
#if defined(CONFIG_SPIRAM_ALLOW_BSS_SEG_EXTERNAL_MEMORY) && CONFIG_SPIRAM_ALLOW_BSS_SEG_EXTERNAL_MEMORY && __has_include("esp_attr.h")
#include "esp_attr.h"
#define SW_COLOR_PSRAM EXT_RAM_BSS_ATTR
#else
#define SW_COLOR_PSRAM
#endif
static Span s_spans[1024] SW_COLOR_PSRAM;
/* The text without its line breaks: the pager breaks lines before colour
 * goes on, so a number and its unit can sit on two lines ("上午十 / 点").
 * Longer text than this is scanned as it stands. */
#define FLAT_MAX 16384
static char s_flat[FLAT_MAX] SW_COLOR_PSRAM;

static bool digit(char c) { return c >= '0' && c <= '9'; }
static char lower(char c) { return c >= 'A' && c <= 'Z' ? (char)(c + 32) : c; }
static bool ascii_alpha(char c) { return (c >= 'a' && c <= 'z') || (c >= 'A' && c <= 'Z'); }

/* ASCII-case-insensitive prefix match; UTF-8 bytes compare exactly. */
static bool at(const char *s, const char *w)
{
    for (; *w; s++, w++) if (lower(*s) != lower(*w)) return false;
    return true;
}

static size_t utf8_len(const char *s)
{
    unsigned char c = (unsigned char)*s;
    size_t n = c < 0x80 ? 1 : c < 0xE0 ? 2 : c < 0xF0 ? 3 : 4;
    for (size_t i = 1; i < n; i++) if (((unsigned char)s[i] & 0xC0) != 0x80) return 1;
    return n;
}

/* Unit at i (one space may precede it), longest first. 0 = none. */
static size_t match_unit(const char *s, size_t i, bool arabic)
{
    size_t j = s[i] == ' ' ? i + 1 : i, best = 0;
    for (size_t k = 0; k < COUNT(UNITS); k++) {
        size_t n = strlen(UNITS[k]);
        if (n <= best || !at(s + j, UNITS[k])) continue;
        if ((unsigned char)UNITS[k][0] < 0x80 && ascii_alpha(s[j + n])) continue;
        if (!strcmp(UNITS[k], "刀")) {  /* money slang only, as sw_parse.c */
            static const char *const word[] = {"具","流","法","刃","锋","口","片","架","套","工"};
            bool bad = !arabic;
            for (size_t w = 0; w < COUNT(word); w++) bad = bad || at(s + j + n, word[w]);
            if (bad) continue;
        }
        best = n;
    }
    return best ? j + best : 0;
}

static int cn_at(const char *s)
{
    for (size_t k = 0; k < COUNT(CN); k++) if (at(s, CN[k])) return (int)k;
    return -1;
}

static bool ends_with(const char *s, size_t i, const char *w)
{
    size_t n = strlen(w);
    return i >= n && !memcmp(s + i - n, w, n);
}

/* A CN number starts with a digit or 十 (never 百姓 / 千万不要 / 万一) and
 * is not the tail of a word that only looks like one. */
static bool cn_start_ok(const char *s, size_t i, int first)
{
    static const char *const before[] = {"统", "唯", "万", "周", "期", "拜"};
    if (first >= CN_HUNDRED) return false;
    for (size_t k = 0; k < COUNT(before); k++) if (ends_with(s, i, before[k])) return false;
    return true;
}

/* Everyday words that are not amounts: 一点(也不/累) and 十分(好看). */
static bool cn_is_word(const char *s, size_t st, size_t end, const char *unit)
{
    const char *after = s + end + strlen(unit);
    if (end - st == 3 && at(s + st, "一") && !strcmp(unit, "点")) {
        static const char *const pre[] = {"午", "晨", "早上", "晚上", "夜里", "天", "日", "号", "到"};
        for (size_t k = 0; k < COUNT(pre); k++) if (ends_with(s, st, pre[k])) return false;
        return !(at(after, "半") || at(after, "钟") || at(after, "整") || digit(*after) || cn_at(after) >= 0);
    }
    if (end - st == 3 && at(s + st, "十") && !strcmp(unit, "分"))
        return !ends_with(s, st, "点");   /* 十分钟 matched the longer unit */
    return false;
}

static size_t scan_numbers(const char *s, Span *spans, size_t max)
{
    size_t n = strlen(s), found = 0, i = 0;
    while (i < n) {
        size_t st = i, end = 0, advance = 0;
        if ((s[i] == '$' || at(s + i, "¥")) && digit(s[i + (s[i] == '$' ? 1 : 2)])) {
            size_t j = i + (s[i] == '$' ? 1 : 2);
            while (digit(s[j]) || ((s[j] == ',' || s[j] == '.') && digit(s[j + 1]))) j++;
            end = advance = j;
        } else if (digit(s[i]) || (s[i] == '-' && digit(s[i + 1]) &&
                   !(i && (ascii_alpha(s[i - 1]) || digit(s[i - 1]))))) {
            bool neg = s[i] == '-';
            size_t j = i + neg;
            while (digit(s[j])) j++;
            size_t digits = j - i - neg;
            if (!neg && digits == 4 && s[j] == '-' && digit(s[j + 1]) && digit(s[j + 2]) &&
                s[j + 3] == '-' && digit(s[j + 4]) && digit(s[j + 5])) {
                end = advance = j + 6;                       /* ISO date */
            } else if (!neg && at(s + j, "月") && digit(s[j + 3])) {
                size_t k = j + 3;
                while (digit(s[k])) k++;
                if (at(s + k, "日")) end = advance = k + 3;  /* M月D日 */
            }
            if (!end && !neg && s[j] == ':' && digit(s[j + 1]) && digit(s[j + 2])) {
                end = advance = j + 3;                       /* H:MM */
            }
            if (!end) {
                if (s[j] == '.' && digit(s[j + 1])) { j++; while (digit(s[j])) j++; }
                end = advance = j;
                size_t unit;
                if (s[j] == '%') end = advance = j + 1;
                else if (at(s + j, "°C")) end = advance = j + 3;
                else if (at(s + j, "℃")) end = advance = j + 3;
                else if ((unit = match_unit(s, j, true)) != 0) end = advance = unit;   /* one colour with its number */
            }
        } else if (cn_at(s + i) >= 0) {
            size_t j = i, k = 0;
            int first = cn_at(s + i);
            bool place = false;
            for (int v; (v = cn_at(s + j)) >= 0; j += 3, k++) place = place || v >= CN_HUNDRED;
            bool ok = cn_start_ok(s, i, first);
            size_t unit = ok ? match_unit(s, j, false) : 0;
            if (unit && s[j] != ' ') {
                char word[16];
                size_t len = unit - j < sizeof(word) ? unit - j : sizeof(word) - 1;
                memcpy(word, s + j, len); word[len] = '\0';
                if (cn_is_word(s, i, j, word)) unit = 0;
            }
            if (unit) { end = advance = unit; }
            else if (ok && place && k >= 2) end = advance = j;   /* 三百, 三千: complete without a unit */
            else i = j;
            if (!end) continue;
        } else {
            i += utf8_len(s + i);
            continue;
        }
        if (found < max) spans[found++] = (Span){(uint16_t)st, (uint16_t)end, 0};
        i = advance;
    }
    return found;
}

static bool overlaps(const Span *spans, size_t n, size_t s, size_t e)
{
    for (size_t k = 0; k < n; k++) if (s < spans[k].e && spans[k].s < e) return true;
    return false;
}

size_t stopwatch_color_markup_ex(const char *in, char *out, size_t cap, size_t max_spans)
{
    if (max_spans > 512) max_spans = 512;
    if (!max_spans) max_spans = STOPWATCH_COLOR_MAX_SPANS;
    if (!in || !out || !cap) return 0;
    size_t n = strlen(in);
    if (n + 1 > cap || n > 60000 || strchr(in, '#')) return 0;

    Span *spans = s_spans;
    const char *text = in;
    size_t flat = n;
    if (n < FLAT_MAX && strchr(in, '\n')) {
        flat = 0;
        for (size_t i = 0; i < n; i++) if (in[i] != '\n') s_flat[flat++] = in[i];
        s_flat[flat] = '\0';
        text = s_flat;
    }
    size_t found = scan_numbers(text, spans, max_spans > 224 ? max_spans : 224);
    for (size_t i = 0; i < flat;) {                            /* red, longest, amber wins */
        const char *best = NULL;
        for (size_t k = 0; k < COUNT(RED); k++)
            if (at(text + i, RED[k]) && (!best || strlen(RED[k]) > strlen(best))) best = RED[k];
        if (best && found < 1024 && !overlaps(spans, found, i, i + strlen(best))) {
            spans[found++] = (Span){(uint16_t)i, (uint16_t)(i + strlen(best)), 1};
            i += strlen(best);
        } else {
            i += utf8_len(text + i);
        }
    }
    for (size_t a = 1; a < found; a++)                       /* insertion sort by start */
        for (size_t b = a; b && spans[b].s < spans[b - 1].s; b--) {
            Span t = spans[b]; spans[b] = spans[b - 1]; spans[b - 1] = t;
        }
    if (text != in) {   /* back onto the broken lines; a span never crosses one */
        size_t at_flat = 0, i = 0;
        for (size_t k = 0; k < found; k++) {
            size_t e = spans[k].e;
            while (in[i] == '\n' || at_flat < spans[k].s) { if (in[i] != '\n') at_flat++; i++; }
            spans[k].s = (uint16_t)i;
            while (at_flat < e && in[i] != '\n') { at_flat++; i++; }
            spans[k].e = (uint16_t)i;
            if (at_flat < e) {   /* the rest, on the next line, is a span of its own */
                if (found == COUNT(s_spans)) found--;   /* room: the last span stays warm */
                if (k + 1 > found) break;
                memmove(&spans[k + 2], &spans[k + 1], (found - k - 1) * sizeof(*spans));
                spans[k + 1] = (Span){(uint16_t)at_flat, (uint16_t)e, spans[k].red};
                found++;
            }
        }
    }
    if (found > max_spans) found = max_spans;
    while (found && n + found * 9 + 1 > cap) found--;        /* text always fits whole */

    size_t o = 0, pos = 0;
    for (size_t k = 0; k < found; k++) {
        memcpy(out + o, in + pos, spans[k].s - pos); o += spans[k].s - pos;
        o += (size_t)snprintf(out + o, 10, "#%06X ",
                              spans[k].red ? STOPWATCH_COLOR_RED : STOPWATCH_COLOR_AMBER);
        memcpy(out + o, in + spans[k].s, spans[k].e - spans[k].s); o += spans[k].e - spans[k].s;
        out[o++] = '#';
        pos = spans[k].e;
    }
    memcpy(out + o, in + pos, n - pos + 1);
    return o + n - pos;
}

size_t stopwatch_color_markup(const char *in, char *out, size_t cap)
{
    return stopwatch_color_markup_ex(in, out, cap, STOPWATCH_COLOR_MAX_SPANS);
}
