/* Host harness: production review and live pagers at StopWatch geometry.
 * stdin text; argv: page N | bar-page N | ink-page N | retry | cached | at0 | geom [rows]. */
#include <assert.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include "muse_chat.h"
#include "muse_chat_priv.h"
#include "muse_state.h"
#include "muse_review.h"
#include "stopwatch_text_layout.h"
#include "esp_heap_caps.h"
#include "freertos/semphr.h"

static bool fail_alloc, bar_widths, ink_widths;

/* The review store is exercised by one host thread. */
SemaphoreHandle_t xSemaphoreCreateMutex(void)
{
    static StaticSemaphore_t lock;
    return &lock;
}
BaseType_t xSemaphoreTake(SemaphoreHandle_t lock, TickType_t ticks)
{
    (void)ticks;
    assert(lock->count == 0);
    lock->count = 1;
    return pdTRUE;
}
BaseType_t xSemaphoreGive(SemaphoreHandle_t lock)
{
    assert(lock->count == 1);
    lock->count = 0;
    return pdTRUE;
}
void *heap_caps_malloc(size_t size, uint32_t caps)
{
    (void)caps;
    return fail_alloc ? NULL : malloc(size);
}

void muse_state_page(const char *t, int *c, int *l)
{
    (void)t;
    *l = STOPWATCH_LIVE_MAX_LINES;
    *c = MUSE_CAPTION_MAX * 2 / 3 / *l - 1;
}
static int glyph(uint32_t g, uint32_t n)
{
    (void)n;
    if (bar_widths) {
        /* Preserve the real 32 px l|r and 33 px l,r width difference. */
        if (g == '|') return 8;
        if (g == ',') return 9;
        if (g == 'l' || g == 'r') return 12;
    }
    return g >= 0x80 ? 32 : 16;
}

static int review_glyph(uint32_t g, uint32_t n, int *left, int *right)
{
    int advance = glyph(g, n);
    *left = 0;
    *right = g == ' ' ? 0 : advance;
    if (ink_widths) {
        /* Native 32 px font metrics for the two edge-overhang regressions. */
        switch (g) {
            case 'j': *left = -2; *right = 7; return 9;
            case 'c': *left = 1; *right = 16; return n == 'c' ? 16 : 17;
            case 'K': *left = 3; *right = 22; return 21;
            case '/': *right = 12; return 13;
            case 'f': *right = 13; return 11;
        }
    }
    return advance;
}

int main(int argc, char **argv)
{
    static char in[65536], out[MUSE_CAPTION_MAX];
    size_t n = fread(in, 1, sizeof(in) - 1, stdin); in[n] = 0;
    int tables[STOPWATCH_LIVE_MAX_LINES][STOPWATCH_LIVE_MAX_LINES];
    for (int k = 1; k <= STOPWATCH_LIVE_MAX_LINES; k++) {
        if (!stopwatch_chord_px(STOPWATCH_SCREEN_PX, k, tables[k - 1])) return 3;
    }
    if (argc > 1 && !strcmp(argv[1], "geom")) {
        const int lines = argc > 2 ? atoi(argv[2]) : STOPWATCH_TEXT_MAX_LINES;
        if (lines < 1 || lines > STOPWATCH_LIVE_MAX_LINES) return 2;
        printf("%d", lines);
        for (int i = 0; i < lines; i++) printf(" %d", tables[lines - 1][i]);
        printf("\n"); return 0;
    }
    const int *live = tables[STOPWATCH_LIVE_MAX_LINES - 1];
    int widest = 0;
    for (int i = 0; i < STOPWATCH_LIVE_MAX_LINES; i++) {
        if (live[i] > widest) widest = live[i];
    }
    muse_chat_set_caption_px(widest, glyph);
    muse_chat_set_caption_line_tables(&tables[0][0], STOPWATCH_LIVE_MAX_LINES, STOPWATCH_LIVE_MAX_LINES);
    if (argc > 1 && !strcmp(argv[1], "at0")) {
        if (muse_hatch_caption_at(in, 0, out, sizeof(out))) fputs(out, stdout);
        return 0;
    }
    bool retry = argc == 2 && !strcmp(argv[1], "retry");
    bool cached = argc == 2 && !strcmp(argv[1], "cached");
    bar_widths = argc == 3 && !strcmp(argv[1], "bar-page");
    ink_widths = argc == 3 && !strcmp(argv[1], "ink-page");
    if (!retry && !cached && !bar_widths && !ink_widths && !(argc == 3 && !strcmp(argv[1], "page"))) return 2;
    muse_chat_set_review_glyph(review_glyph);
#ifndef SW_LAYOUT_TABLES
    /* Review-only negative control: no per-line-count chords. */
    muse_chat_set_caption_line_px(tables[STOPWATCH_TEXT_MAX_LINES - 1], STOPWATCH_TEXT_MAX_LINES);
#endif
    if (muse_review_init() != ESP_OK) return 4;
    muse_review_store(muse_review_turn(), in);
    muse_review_step(0);
    if (!retry && !cached) muse_review_step(atoi(argv[2]));
    muse_review_view_t view = {0};
    bool changed;
    if (retry) {
        fail_alloc = true;
        assert(!muse_review_frame(&view, out, sizeof(out), &changed));
        assert(!out[0] && muse_review_active());
        fail_alloc = false;
    }
    bool shown = muse_review_frame(&view, out, sizeof(out), &changed);
    assert(shown ? changed && out[0] : !muse_review_active());
    printf("%d\f%s", shown ? view.pages : 0, out);
    if (cached) {
        assert(shown && view.pages > 1);
        char first[MUSE_CAPTION_MAX];
        strcpy(first, out);
        fail_alloc = true;   /* a page turn can only succeed using the prepared copy */
        assert(muse_review_step(1));
        assert(muse_review_frame(&view, out, sizeof(out), &changed) && changed && view.page == 2);
        printf("\f%s", out);
        muse_review_close();
        assert(muse_review_step(0));
        assert(muse_review_frame(&view, out, sizeof(out), &changed) && view.page == 1);
        assert(!strcmp(first, out));

        muse_review_store(muse_review_turn(), "**replacement**");
        assert(muse_review_step(0));
        assert(!muse_review_frame(&view, out, sizeof(out), &changed) && !out[0]);
        fail_alloc = false;
        assert(muse_review_frame(&view, out, sizeof(out), &changed) && view.pages == 1);
        assert(!strcmp(out, "replacement"));
    }
    return 0;
}
