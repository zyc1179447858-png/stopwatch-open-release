/* Local (1.2.40): see stopwatch_nav.h. Everything stands inside the text
 * region the battery, the page number and the edge clock already avoid. */
#include "stopwatch_nav.h"
#include <stdio.h>
#include <string.h>
#include "esp_attr.h"
#include "stopwatch_a_face.h"
#include "stopwatch_nav_core.h"
#include "stopwatch_text_color.h"
#include "stopwatch_text_layout.h"

#define HEAD_Y 76
#define ACT_Y 106
#define ARROW_PX 72
#define BIG_Y 186
#define NAME_Y 240
#define NOTE_Y 326
#define NOTE_H 56
#define NAME_W 400
#define NOTE_W 330

static lv_obj_t *label(lv_obj_t *parent, const lv_font_t *font, uint32_t color, int y, int w, int h, lv_label_long_mode_t mode)
{
    lv_obj_t *l = stopwatch_review_label(parent, font, color, LV_TEXT_ALIGN_CENTER);
    if (!l) return NULL;
    lv_label_set_long_mode(l, mode);
    lv_obj_set_pos(l, (STOPWATCH_SCREEN_PX - w) / 2, y);
    lv_obj_set_size(l, w, h);
    lv_obj_remove_flag(l, LV_OBJ_FLAG_CLICKABLE | LV_OBJ_FLAG_SCROLLABLE);
    return l;
}

void stopwatch_nav_hide(stopwatch_nav_t *v)
{
    lv_obj_t *all[] = { v->head, v->arrow, v->act, v->big, v->name, v->note };
    for (size_t i = 0; i < sizeof(all) / sizeof(all[0]); i++) if (all[i]) lv_obj_add_flag(all[i], LV_OBJ_FLAG_HIDDEN);
}

void stopwatch_nav_build(stopwatch_nav_t *v, lv_obj_t *parent)
{
    if (!parent || v->head) return;
    v->head = label(parent, stopwatch_a_font20(), STOPWATCH_COLOR_GREY, HEAD_Y, 300, 24, LV_LABEL_LONG_MODE_DOTS);
    v->act = label(parent, stopwatch_big_font(), STOPWATCH_COLOR_AMBER, ACT_Y + 10, 200, 56, LV_LABEL_LONG_MODE_CLIP);
    v->big = label(parent, stopwatch_big_font(), STOPWATCH_COLOR_WARM, BIG_Y, 410, 50, LV_LABEL_LONG_MODE_DOTS);
    v->name = label(parent, stopwatch_reply_font(), STOPWATCH_COLOR_WARM, NAME_Y, NAME_W, 2 * STOPWATCH_TEXT_PITCH, LV_LABEL_LONG_MODE_DOTS);
    v->note = label(parent, stopwatch_a_font20(), STOPWATCH_COLOR_GREY, NOTE_Y, NOTE_W, NOTE_H, LV_LABEL_LONG_MODE_DOTS);
    if (v->name) lv_obj_set_style_text_line_space(v->name, STOPWATCH_LINE_SPACE, 0);
    if (v->note) lv_obj_set_style_text_line_space(v->note, STOPWATCH_LINE_SPACE, 0);
    v->arrow = lv_line_create(parent);
    if (v->arrow) {
        lv_obj_remove_style_all(v->arrow);
        lv_obj_set_size(v->arrow, ARROW_PX, ARROW_PX);
        lv_obj_set_style_line_width(v->arrow, 9, 0);
        lv_obj_set_style_line_rounded(v->arrow, true, 0);
        lv_obj_set_style_line_color(v->arrow, lv_color_hex(STOPWATCH_COLOR_AMBER), 0);
        lv_obj_remove_flag(v->arrow, LV_OBJ_FLAG_CLICKABLE | LV_OBJ_FLAG_SCROLLABLE);
    }
    stopwatch_nav_hide(v);
}

/* One stroke each; the head is drawn out and back. */
static int stroke(sw_nav_arrow_t a, lv_point_precise_t *p)
{
    static const struct { uint8_t n, xy[8][2]; } s[] = {
        [SW_NAV_UP] = { 5, { { 36, 66 }, { 36, 6 }, { 14, 28 }, { 36, 6 }, { 58, 28 } } },
        [SW_NAV_LEFT] = { 6, { { 58, 66 }, { 58, 28 }, { 6, 28 }, { 26, 8 }, { 6, 28 }, { 26, 48 } } },
        [SW_NAV_RIGHT] = { 6, { { 14, 66 }, { 14, 28 }, { 66, 28 }, { 46, 8 }, { 66, 28 }, { 46, 48 } } },
        [SW_NAV_UTURN] = { 8, { { 60, 66 }, { 60, 20 }, { 48, 8 }, { 34, 8 }, { 22, 20 }, { 22, 64 }, { 6, 46 }, { 22, 64 } } },
    };
    if (a < SW_NAV_UP || a > SW_NAV_UTURN) return 0;
    for (int i = 0; i < s[a].n; i++) { p[i].x = s[a].xy[i][0]; p[i].y = s[a].xy[i][1]; }
    return s[a].n;
}

static void put(lv_obj_t *l, const char *text)
{
    lv_label_set_recolor(l, false);
    lv_label_set_text(l, text);
    lv_obj_set_flag(l, LV_OBJ_FLAG_HIDDEN, !text[0]);
}

bool stopwatch_nav_show(stopwatch_nav_t *v, const char *page)
{
    EXT_RAM_BSS_ATTR static sw_nav_card_t c;
    EXT_RAM_BSS_ATTR static char head[sizeof(c.dest) + sizeof(c.when) + 16];
    stopwatch_nav_hide(v);
    if (!v->head || !v->arrow || !v->act || !v->big || !v->name || !v->note || !sw_nav_card(page, &c)) return false;
    snprintf(head, sizeof(head), c.when[0] ? "去 %s · %s" : "去 %s", c.dest, c.when);
    put(v->head, head);
    int n = stroke(c.arrow, v->pts);
    put(v->act, c.act);
    lv_point_t w;
    lv_text_get_size(&w, c.act, stopwatch_big_font(), 0, 0, STOPWATCH_SCREEN_PX, LV_TEXT_FLAG_EXPAND);
    int both = w.x + (n ? ARROW_PX + 20 : 0), x = (STOPWATCH_SCREEN_PX - both) / 2;
    if (n) {
        lv_line_set_points(v->arrow, v->pts, (uint32_t)n);
        lv_obj_set_pos(v->arrow, x, ACT_Y);
        lv_obj_remove_flag(v->arrow, LV_OBJ_FLAG_HIDDEN);
        x += ARROW_PX + 20;
    }
    lv_obj_set_pos(v->act, x, ACT_Y + 10);
    lv_obj_set_width(v->act, w.x + 4);
    /* 40 px where it has every character and the line fits, else 32. */
    bool big = stopwatch_big_covers(c.big);
    if (big) {
        lv_text_get_size(&w, c.big, stopwatch_big_font(), 0, 0, LV_COORD_MAX, LV_TEXT_FLAG_EXPAND);
        big = w.x <= 410;
    }
    lv_obj_set_style_text_font(v->big, big ? stopwatch_big_font() : stopwatch_reply_font(), 0);
    put(v->big, c.big);
    int y = c.big[0] ? NAME_Y : BIG_Y + 10;
    lv_obj_set_y(v->name, y);
    put(v->name, c.name);
    /* The note in 32 px under a name of one line when it takes two at most, else 20 px. */
    if (c.name[0]) {
        lv_text_get_size(&w, c.name, stopwatch_reply_font(), 0, STOPWATCH_LINE_SPACE, NAME_W, LV_TEXT_FLAG_NONE);
        y += w.y > STOPWATCH_FONT_LINE_H ? 2 * STOPWATCH_TEXT_PITCH + 6 : STOPWATCH_TEXT_PITCH + 12;
    }
    lv_text_get_size(&w, c.note, stopwatch_reply_font(), 0, STOPWATCH_LINE_SPACE, NOTE_W, LV_TEXT_FLAG_NONE);
    bool large = y + w.y <= NOTE_Y + NOTE_H && w.y <= 2 * STOPWATCH_TEXT_PITCH;
    lv_obj_set_style_text_font(v->note, large ? stopwatch_reply_font() : stopwatch_a_font20(), 0);
    lv_obj_set_y(v->note, large ? y : NOTE_Y);
    lv_obj_set_height(v->note, large ? 2 * STOPWATCH_TEXT_PITCH : NOTE_H);
    put(v->note, c.note);
    return true;
}
