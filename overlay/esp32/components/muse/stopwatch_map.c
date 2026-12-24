/* Local (1.2.41): see stopwatch_map.h. */
#include "stopwatch_map.h"
#include <stdatomic.h>
#include <stdio.h>
#include <string.h>
#include <time.h>
#include "esp_attr.h"
#include "esp_heap_caps.h"
#include "esp_log.h"
#include "muse_chat_priv.h"
#include "muse_review.h"
#include "nvs.h"
#include "stopwatch_map_core.h"
#include "stopwatch_nav.h"
#include "stopwatch_nav_core.h"
#include "stopwatch_text_chrome.h"

#define SWIPE_PX 40
static const char *TAG = "sw_map";
static lv_obj_t *s_tile, *s_text, *s_none, *s_at, *s_age, *s_battery;
static stopwatch_nav_t s_nav;
EXT_RAM_BSS_ATTR static char s_route[SW_MAP_CAP];
static int64_t s_route_at;   /* when it came, 0: the clock was not set */
static int s_page, s_pages;
static uint32_t s_seen;      /* the reply last looked at (its revision) */
static bool s_loaded, s_was_front, s_tracking;
static bool s_undated;       /* it came this boot, before the clock was set */
static int64_t s_drawn_min;
static lv_point_t s_from;
static atomic_int s_key;
static atomic_bool s_drop;

static int64_t clock_now(void) { time_t t = time(NULL); return t > SW_MAP_CLOCK_SET ? t : 0; }

static void flash_put(void)
{
    nvs_handle_t h;
    if (nvs_open("sw_map", NVS_READWRITE, &h) != ESP_OK) return;
    esp_err_t e = s_route[0] ? nvs_set_str(h, "route", s_route) : nvs_erase_all(h);
    if (e == ESP_OK && s_route[0]) e = nvs_set_i64(h, "at", s_route_at);
    if (e == ESP_OK) e = nvs_commit(h);
    if (e != ESP_OK) ESP_LOGW(TAG, "route not saved for a restart: %s", esp_err_to_name(e));   /* still kept in memory */
    nvs_close(h);
}

static void flash_get(void)
{
    nvs_handle_t h;
    size_t n = sizeof(s_route);
    if (nvs_open("sw_map", NVS_READONLY, &h) != ESP_OK) return;
    if (nvs_get_str(h, "route", s_route, &n) != ESP_OK || nvs_get_i64(h, "at", &s_route_at) != ESP_OK || !sw_nav_steps(s_route)) {
        s_route[0] = '\0';
        s_route_at = 0;
    }
    nvs_close(h);
}

static void show(lv_obj_t *o, bool on) { if (o) lv_obj_set_hidden(o, !on); }

static void draw(int page)
{
    EXT_RAM_BSS_ATTR static char text[MUSE_CAPTION_MAX];
    char line[48];
    s_pages = s_route[0] ? sw_nav_reply_page(s_route, page, text, sizeof(text)) : 0;
    s_page = s_pages ? (page < s_pages ? page : s_pages - 1) : 0;
    bool card = s_pages && stopwatch_nav_show(&s_nav, text);
    if (!card) stopwatch_nav_hide(&s_nav);
    if (s_pages && !card) {   /* what Muse said besides the steps */
        lv_point_t size;
        lv_text_get_size(&size, text, lv_obj_get_style_text_font(s_text, 0), 0, STOPWATCH_LINE_SPACE, STOPWATCH_TEXT_W, LV_TEXT_FLAG_EXPAND);
        lv_label_set_text(s_text, text);
        lv_obj_set_height(s_text, size.y + STOPWATCH_LABEL_PAD_PX);
        lv_obj_align(s_text, LV_ALIGN_CENTER, 0, STOPWATCH_LABEL_PAD_PX / 2);
    }
    show(s_text, s_pages && !card);
    show(s_none, !s_pages);
    snprintf(line, sizeof(line), "%d/%d", s_page + 1, s_pages);
    lv_label_set_text(s_at, s_pages > 1 ? line : "");
    sw_map_age(s_route_at, clock_now(), line, sizeof(line));
    lv_label_set_text(s_age, s_pages ? line : "");
}

static void on_touch(lv_event_t *e)
{
    lv_event_code_t code = lv_event_get_code(e);
    lv_indev_t *in = lv_indev_active();
    if (!in) return;
    lv_point_t at;
    lv_indev_get_point(in, &at);
    if (code == LV_EVENT_PRESSED) {
        s_from = at;
        s_tracking = true;
    } else if (code == LV_EVENT_RELEASED || code == LV_EVENT_PRESS_LOST) {
        int dx = LV_ABS(at.x - s_from.x), dy = at.y - s_from.y;
        bool flick = s_tracking && LV_ABS(dy) >= SWIPE_PX && LV_ABS(dy) > dx;
        s_tracking = false;
        if (flick) draw(sw_map_step(s_page, s_pages, dy < 0 ? SW_LEFT_TAP : SW_LEFT_DOUBLE));
    }
}

static lv_obj_t *label(const lv_font_t *font, uint32_t color, lv_text_align_t align, int x, int y, int w, int h)
{
    lv_obj_t *l = lv_label_create(s_tile);
    lv_obj_remove_style_all(l);
    lv_obj_set_style_text_font(l, font, 0);
    lv_obj_set_style_text_color(l, lv_color_hex(color), 0);
    lv_obj_set_style_text_align(l, align, 0);
    lv_label_set_long_mode(l, LV_LABEL_LONG_MODE_CLIP);
    lv_label_set_text(l, "");
    lv_obj_set_pos(l, x, y);
    if (w) lv_obj_set_size(l, w, h);
    lv_obj_remove_flag(l, LV_OBJ_FLAG_CLICKABLE | LV_OBJ_FLAG_SCROLLABLE);
    return l;
}

lv_obj_t *stopwatch_map_build(lv_obj_t *tv, int column, const lv_font_t *font)
{
    s_tile = lv_tileview_add_tile(tv, column, 0, LV_DIR_HOR);
    lv_obj_set_style_bg_color(s_tile, lv_color_black(), 0);
    lv_obj_set_style_bg_opa(s_tile, LV_OPA_COVER, 0);
    lv_obj_set_scrollbar_mode(s_tile, LV_SCROLLBAR_MODE_OFF);
    lv_obj_add_flag(s_tile, LV_OBJ_FLAG_CLICKABLE);
    lv_obj_add_event_cb(s_tile, on_touch, LV_EVENT_ALL, NULL);
    s_text = label(font, STOPWATCH_COLOR_WARM, LV_TEXT_ALIGN_CENTER, STOPWATCH_TEXT_X, STOPWATCH_TEXT_Y, STOPWATCH_TEXT_W, STOPWATCH_TEXT_H);
    lv_obj_set_style_text_line_space(s_text, STOPWATCH_LINE_SPACE, 0);
    s_none = label(font, STOPWATCH_COLOR_GREY, LV_TEXT_ALIGN_CENTER, 0, 0, 0, 0);
    lv_obj_set_style_text_line_space(s_none, STOPWATCH_LINE_SPACE, 0);
    lv_label_set_text(s_none, "还没有路线\n按住蓝键\n说你要去哪里");
    lv_obj_center(s_none);
    stopwatch_nav_build(&s_nav, s_tile);
    s_at = label(&stopwatch_font_a_20, STOPWATCH_COLOR_GREY, LV_TEXT_ALIGN_LEFT, STOPWATCH_PAGE_X, STOPWATCH_PAGE_Y, STOPWATCH_PAGE_W, STOPWATCH_PAGE_H);
    s_age = label(&stopwatch_font_a_20, STOPWATCH_COLOR_GREY, LV_TEXT_ALIGN_LEFT, STOPWATCH_PAGE_X + STOPWATCH_PAGE_W, STOPWATCH_PAGE_Y, 170, STOPWATCH_PAGE_H);
    s_battery = stopwatch_battery_label(s_tile, STOPWATCH_BATTERY_Y);
    stopwatch_name(s_tile, STOPWATCH_COLOR_AMBER, STOPWATCH_NAME_PAGE_MID, true);
    stopwatch_right_arc(s_tile);
    return s_tile;
}

void stopwatch_map_dest(char *out, size_t cap)
{
    EXT_RAM_BSS_ATTR static char text[MUSE_CAPTION_MAX];
    EXT_RAM_BSS_ATTR static sw_nav_card_t c;
    out[0] = '\0';
    if (s_route[0] && sw_nav_reply_page(s_route, 0, text, sizeof(text)) && sw_nav_card(text, &c)) strlcpy(out, c.dest, cap);
}

void stopwatch_map_key(sw_left_act_t act) { if (act != SW_LEFT_NONE) atomic_store(&s_key, (int)act); }
void stopwatch_map_forget(void) { atomic_store(&s_drop, true); }

static void drop(void)
{
    memset(s_route, 0, sizeof(s_route));
    s_route_at = 0;
    flash_put();
}

/* A route in the newest reply becomes the one kept; anything else leaves it. */
static bool look(void)
{
    muse_review_snapshot_t now;
    muse_review_snapshot(NULL, 0, &now);
    if (now.revision == s_seen) return false;
    s_seen = now.revision;
    if (!now.available) return false;
    char *reply = heap_caps_malloc(MUSE_REVIEW_CAP, MALLOC_CAP_SPIRAM | MALLOC_CAP_8BIT);
    char *got = heap_caps_malloc(SW_MAP_CAP, MALLOC_CAP_SPIRAM | MALLOC_CAP_8BIT);
    bool fresh = reply && got && muse_review_display_copy(reply, MUSE_REVIEW_CAP, NULL) && sw_map_pick(reply, got, SW_MAP_CAP);
    if (fresh) {
        s_route_at = clock_now();
        s_undated = !s_route_at;
        if (strcmp(got, s_route)) s_page = 0;
        strcpy(s_route, got);
        flash_put();
    }
    heap_caps_free(reply);
    heap_caps_free(got);
    return fresh;
}

void stopwatch_map_tick(bool front)
{
    if (!s_tile) return;
    bool changed = front && !s_was_front;
    s_was_front = front;
    if (!s_loaded) { s_loaded = true; flash_get(); changed = true; }
    if (atomic_exchange(&s_drop, false)) { drop(); changed = true; }
    if (look()) changed = true;
    /* One that came before the clock was set gets its time once there is one;
     * read back undated after a restart its age can't be known: it goes. */
    if (s_route[0] && !s_route_at && clock_now()) {
        if (s_undated) { s_undated = false; s_route_at = clock_now(); flash_put(); }
        else drop();
        changed = true;
    }
    if (s_route[0] && sw_map_over(s_route_at, clock_now())) { drop(); changed = true; }
    sw_left_act_t key = (sw_left_act_t)atomic_exchange(&s_key, 0);
    if (!front) return;
    stopwatch_battery_sync(s_battery);
    int64_t minute = clock_now() / 60;
    if (key != SW_LEFT_NONE || changed || minute != s_drawn_min) {
        s_drawn_min = minute;
        draw(sw_map_step(s_page, s_route[0] ? (s_pages ? s_pages : 1 << 20) : 0, key));
    }
}
