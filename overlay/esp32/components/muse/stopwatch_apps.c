/* Local (1.2.41): see stopwatch_apps.h. */
#include "stopwatch_apps.h"
#include <stdint.h>
#include "stopwatch_map.h"
#include "stopwatch_text_chrome.h"

#define ROW_W 310
#define ICON_X 34
#define NAME_X 92
#define ROW_H 76
#define ROW_PITCH 88
#define ROW_TOP 107   /* three rows about the middle */

static lv_obj_t *s_battery, *s_to;
static bool s_was;
static stopwatch_apps_open_t s_open;

static void on_row(lv_event_t *e)
{
    if (s_open) s_open((sw_app_t)(intptr_t)lv_event_get_user_data(e));
}

lv_obj_t *stopwatch_apps_build(lv_obj_t *tv, int column, const lv_font_t *font, stopwatch_apps_open_t open)
{
    /* Each a single stroke in a 32 px square: a turn, a column chart, a nut. */
    static const struct { const char *name; sw_app_t app; uint8_t n; lv_point_precise_t xy[10]; } rows[] = {
        { "地图", SW_APP_MAP, 6, { { 4, 30 }, { 4, 12 }, { 28, 12 }, { 19, 3 }, { 28, 12 }, { 19, 21 } } },
        { "额度", SW_APP_QUOTA, 9, { { 3, 29 }, { 3, 16 }, { 3, 29 }, { 15, 29 }, { 15, 3 }, { 15, 29 }, { 28, 29 }, { 28, 10 }, { 28, 29 } } },
        { "设置", SW_APP_OTHER, 8, { { 16, 2 }, { 28, 9 }, { 28, 23 }, { 16, 30 }, { 4, 23 }, { 4, 9 }, { 16, 2 }, { 16, 2 } } },
    };
    lv_obj_t *tile = lv_tileview_add_tile(tv, column, 0, LV_DIR_HOR);
    s_open = open;
    lv_obj_set_style_bg_color(tile, lv_color_black(), 0);
    lv_obj_set_style_bg_opa(tile, LV_OPA_COVER, 0);
    lv_obj_set_scrollbar_mode(tile, LV_SCROLLBAR_MODE_OFF);
    for (int i = 0; i < (int)(sizeof(rows) / sizeof(rows[0])); i++) {
        lv_obj_t *b = lv_obj_create(tile), *l = lv_label_create(b);
        lv_obj_remove_style_all(b);
        lv_obj_set_pos(b, (STOPWATCH_SCREEN_PX - ROW_W) / 2, ROW_TOP + i * ROW_PITCH);
        lv_obj_set_size(b, ROW_W, ROW_H);
        lv_obj_set_style_radius(b, ROW_H / 2, 0);
        lv_obj_set_style_bg_opa(b, LV_OPA_COVER, 0);
        lv_obj_set_style_bg_color(b, lv_color_hex(0x1C1A17), 0);
        lv_obj_set_style_bg_color(b, lv_color_hex(0x3A352D), LV_STATE_PRESSED);
        lv_obj_remove_flag(b, LV_OBJ_FLAG_SCROLLABLE);
        lv_obj_add_flag(b, LV_OBJ_FLAG_CLICKABLE);
        lv_obj_add_event_cb(b, on_row, LV_EVENT_CLICKED, (void *)(intptr_t)rows[i].app);   /* a swipe that scrolls is no click */
        lv_obj_remove_style_all(l);
        lv_obj_set_style_text_font(l, font, 0);
        lv_obj_set_style_text_color(l, lv_color_hex(STOPWATCH_COLOR_WARM), 0);
        lv_label_set_text_static(l, rows[i].name);
        lv_obj_align(l, LV_ALIGN_LEFT_MID, NAME_X, 0);
        lv_obj_t *k = lv_line_create(b);
        lv_obj_remove_style_all(k);
        lv_obj_set_style_line_width(k, 5, 0);
        lv_obj_set_style_line_rounded(k, true, 0);
        lv_obj_set_style_line_color(k, lv_color_hex(STOPWATCH_COLOR_AMBER), 0);
        lv_line_set_points(k, rows[i].xy, rows[i].n);
        lv_obj_set_pos(k, ICON_X, (ROW_H - 32) / 2);
        lv_obj_remove_flag(k, LV_OBJ_FLAG_CLICKABLE);
        if (rows[i].app != SW_APP_MAP) continue;
        s_to = lv_label_create(b);   /* where the kept route goes */
        lv_obj_remove_style_all(s_to);
        lv_obj_set_style_text_font(s_to, &stopwatch_font_a_20, 0);
        lv_obj_set_style_text_color(s_to, lv_color_hex(STOPWATCH_COLOR_GREY), 0);
        lv_label_set_long_mode(s_to, LV_LABEL_LONG_MODE_DOTS);
        lv_label_set_text(s_to, "");
        lv_obj_set_size(s_to, ROW_W - NAME_X - 92, 26);
        lv_obj_align(s_to, LV_ALIGN_LEFT_MID, NAME_X + 76, 2);
    }
    s_battery = stopwatch_battery_label(tile, STOPWATCH_BATTERY_Y);
    stopwatch_name(tile, STOPWATCH_COLOR_AMBER, STOPWATCH_NAME_PAGE_MID, true);
    stopwatch_right_arc(tile);
    return tile;
}

void stopwatch_apps_tick(bool visible)
{
    bool came = visible && !s_was;
    s_was = visible;
    if (!visible) return;
    stopwatch_battery_sync(s_battery);
    char to[96];
    if (!came || !s_to) return;
    stopwatch_map_dest(to, sizeof(to));
    lv_label_set_text(s_to, to);
}
