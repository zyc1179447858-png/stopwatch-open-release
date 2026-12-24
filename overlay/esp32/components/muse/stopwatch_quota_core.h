#pragma once
/* Local (1.2.26): the AI quota page's numbers, without LVGL or network.
 *
 * GET /v1/quota on the home gateway answers (all but v and rows optional):
 *   {"v":1,"rows":[{"name":"DeepSeek","left":110.0,"money":"¥","at":1785990000},
 *                  {"name":"My plan","used":25.0,"reset":1786000000,"week":41.5,"at":1785990000}]}
 * The first four rows are shown, in that order, by whatever name each brings:
 * no service is built in. used, week: percent used; left, total: money, with
 * its sign in `money`; reset, at (when its source said so): Unix seconds;
 * note: why there is no number. A field that is missing, null or out of range
 * is unknown and shows as a dash: nothing here ever makes a number up. A row
 * may have an id (codex, claude, muse, duet) in place of a name, as the first
 * version had. */
#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>

#define SW_QUOTA_ROWS 4
#define SW_QUOTA_JSON_MAX 1024
#define SW_QUOTA_STALE_S 3600
#define SW_QUOTA_HIGH 80

typedef struct {
    double used, week, left, total; int64_t reset, at;   /* -1: unknown */
    char name[28], note[28], money[4];
} sw_quota_row_t;
typedef struct { int n; sw_quota_row_t row[SW_QUOTA_ROWS]; } sw_quota_t;   /* n: rows in use */

typedef struct {
    const char *name;
    char value[16];    /* "25%", "$123", "¥8.50" or "—" */
    char note[64];     /* the reset, the week, and how old the number is */
    int bar;           /* 0-100 used; -1: no bar */
    bool high, stale;  /* over 80 %, or no money left; older than an hour or already reset */
} sw_quota_view_t;

/* False, and *q untouched, unless it is a whole answer of version 1. */
bool sw_quota_parse(const char *json, sw_quota_t *q);
void sw_quota_unknown(sw_quota_t *q);
/* row < q->n. now: Unix seconds, 0 while the clock has never been set. Local time is the
 * process's TZ. */
void sw_quota_view(const sw_quota_t *q, int row, int64_t now, sw_quota_view_t *v);
