#include "stopwatch_quota.h"

#include <stdatomic.h>
#include <string.h>
#include <time.h>

#include "esp_attr.h"
#include "esp_heap_caps.h"
#include "esp_log.h"
#include "esp_timer.h"
#include "freertos/FreeRTOS.h"
#include "freertos/task.h"
#include "muse_passcode.h"
#include "nvs.h"
#include "stopwatch_ha.h"
#include "stopwatch_quota_core.h"
#include "stopwatch_text_chrome.h"

#define ASK_EVERY_US (60 * 1000000LL)
#define CLOCK_SET 1700000000LL
#define BAR_H 5
#define BAR_OFF 0x2A2722
#define ROW_PITCH 78
#define ROW_TOP 78   /* the first row's text; its rows end at 78 + 4 * 78 */

static const char *TAG = "sw_quota";
typedef struct { lv_obj_t *name, *value, *track, *fill, *note; int w; } row_t;
static lv_obj_t *s_tile, *s_battery, *s_empty;
static row_t s_row[SW_QUOTA_ROWS];
static sw_quota_t s_quota;
static bool s_loaded, s_was_visible;
static int64_t s_next_us, s_drawn_min = -1;
/* The asking task writes s_json, then sets s_ready; the LVGL task reads it,
 * then clears s_busy, and only then may another task start. */
EXT_RAM_BSS_ATTR static char s_json[SW_QUOTA_JSON_MAX];
static atomic_bool s_busy, s_ready;

static void keep(const char *json, bool load, char *out, size_t cap)
{
    nvs_handle_t h;
    if (nvs_open("sw_quota", load ? NVS_READONLY : NVS_READWRITE, &h) != ESP_OK) return;
    if (load) { if (nvs_get_str(h, "last", out, &cap) != ESP_OK) out[0] = '\0'; }
    else if (nvs_set_str(h, "last", json) == ESP_OK) nvs_commit(h);
    nvs_close(h);
}

static void ask_task(void *arg)
{
    (void)arg;
    if (!stopwatch_ha_get("/v1/quota", s_json, sizeof(s_json))) s_json[0] = '\0';
    atomic_store(&s_ready, true);
    vTaskDelete(NULL);
}

static lv_obj_t *label(const lv_font_t *font, int x, int y, int w, int h, lv_text_align_t align)
{
    lv_obj_t *l = lv_label_create(s_tile);
    lv_obj_remove_style_all(l);
    lv_obj_set_style_text_font(l, font, 0);
    lv_obj_set_style_text_align(l, align, 0);
    lv_obj_set_pos(l, x, y);
    lv_obj_set_size(l, w, h);
    lv_label_set_long_mode(l, LV_LABEL_LONG_MODE_CLIP);
    lv_label_set_text(l, "");
    lv_obj_remove_flag(l, LV_OBJ_FLAG_CLICKABLE | LV_OBJ_FLAG_SCROLLABLE);
    return l;
}

static lv_obj_t *bar(int x, int y, int w, uint32_t color)
{
    lv_obj_t *o = lv_obj_create(s_tile);
    lv_obj_remove_style_all(o);
    lv_obj_set_pos(o, x, y);
    lv_obj_set_size(o, w, BAR_H);
    lv_obj_set_style_radius(o, BAR_H / 2, 0);
    lv_obj_set_style_bg_opa(o, LV_OPA_COVER, 0);
    lv_obj_set_style_bg_color(o, lv_color_hex(color), 0);
    lv_obj_remove_flag(o, LV_OBJ_FLAG_CLICKABLE | LV_OBJ_FLAG_SCROLLABLE);
    return o;
}

static void draw(void)
{
    time_t now = time(NULL);
    int first = s_quota.n <= 2 ? 1 : 0;   /* one or two rows stand in the middle */
    lv_obj_set_hidden(s_empty, s_quota.n > 0);
    for (int at = 0; at < SW_QUOTA_ROWS; at++) {
        row_t *r = &s_row[at];
        sw_quota_view_t v = { .bar = -1 };
        int i = at - first;
        bool used = i >= 0 && i < s_quota.n;
        lv_obj_set_hidden(r->name, !used);
        lv_obj_set_hidden(r->value, !used);
        lv_obj_set_hidden(r->note, !used);
        if (used) sw_quota_view(&s_quota, i, now > CLOCK_SET ? now : 0, &v);
        lv_obj_set_hidden(r->track, v.bar < 0);
        lv_obj_set_hidden(r->fill, v.bar <= 0);
        if (!used) continue;
        uint32_t c = v.stale ? STOPWATCH_COLOR_GREY : v.high ? STOPWATCH_COLOR_RED : STOPWATCH_COLOR_AMBER;
        lv_label_set_text(r->name, v.name);
        lv_label_set_text(r->value, v.value);
        lv_label_set_text(r->note, v.note);
        lv_obj_set_style_text_color(r->name, lv_color_hex(v.stale ? STOPWATCH_COLOR_GREY : STOPWATCH_COLOR_WARM), 0);
        lv_obj_set_style_text_color(r->value, lv_color_hex(c), 0);
        lv_obj_set_style_bg_color(r->fill, lv_color_hex(c), 0);
        if (v.bar > 0) lv_obj_set_width(r->fill, r->w * v.bar / 100 > BAR_H ? r->w * v.bar / 100 : BAR_H);
    }
}

lv_obj_t *stopwatch_quota_build(lv_obj_t *tv, int column, const lv_font_t *font20, const lv_font_t *font32)
{
    s_tile = lv_tileview_add_tile(tv, column, 0, LV_DIR_HOR);
    lv_obj_set_style_bg_color(s_tile, lv_color_black(), 0);
    lv_obj_set_style_bg_opa(s_tile, LV_OPA_COVER, 0);
    lv_obj_set_scrollbar_mode(s_tile, LV_SCROLLBAR_MODE_OFF);
    for (int i = 0; i < SW_QUOTA_ROWS; i++) {
        /* Each row as wide as the circle is where the row stands. */
        stopwatch_band_t band = { ROW_TOP + i * ROW_PITCH, ROW_TOP + i * ROW_PITCH + 66, 66, 4, 62 };
        int w = 0;
        stopwatch_band_rows(&band, 1, &w);
        w -= 16;
        int x = (STOPWATCH_SCREEN_PX - w) / 2, y = band.top;
        row_t *r = &s_row[i];
        r->w = w;
        r->name = label(font32, x, y, w * 3 / 5, 36, LV_TEXT_ALIGN_LEFT);
        r->value = label(font32, x + w * 3 / 5, y, w - w * 3 / 5, 36, LV_TEXT_ALIGN_RIGHT);
        r->track = bar(x, y + 37, w, BAR_OFF);
        r->fill = bar(x, y + 37, w, STOPWATCH_COLOR_AMBER);
        r->note = label(font20, x, y + 44, w, 24, LV_TEXT_ALIGN_LEFT);
        lv_obj_set_style_text_color(r->note, lv_color_hex(STOPWATCH_COLOR_GREY), 0);
    }
    s_empty = label(font20, 60, STOPWATCH_SCREEN_PX / 2 - 26, STOPWATCH_SCREEN_PX - 120, 52, LV_TEXT_ALIGN_CENTER);
    lv_label_set_text(s_empty, "还没有额度\n在电脑的网关里放好钥匙就会显示");
    lv_obj_set_style_text_color(s_empty, lv_color_hex(STOPWATCH_COLOR_GREY), 0);
    s_battery = stopwatch_battery_label(s_tile, STOPWATCH_BATTERY_Y);
    stopwatch_name(s_tile, STOPWATCH_COLOR_AMBER, STOPWATCH_NAME_PAGE_MID, true);
    stopwatch_right_arc(s_tile);
    return s_tile;
}

void stopwatch_quota_tick(bool visible)
{
    if (!s_tile) return;
    bool entered = visible && !s_was_visible;
    s_was_visible = visible;
    if (atomic_load(&s_ready)) {
        sw_quota_t got;
        static char kept[SW_QUOTA_JSON_MAX];
        if (s_json[0] && sw_quota_parse(s_json, &got)) {
            s_quota = got;
            s_loaded = true;
            s_drawn_min = -1;
            if (strcmp(kept, s_json)) {   /* for the next start; numbers only, no secrets */
                strcpy(kept, s_json);
                keep(s_json, false, NULL, 0);
            }
        }
        atomic_store(&s_ready, false);
        atomic_store(&s_busy, false);
    }
    if (!visible) return;
    stopwatch_battery_sync(s_battery);
    if (!s_loaded) {
        char *last = heap_caps_malloc(SW_QUOTA_JSON_MAX, MALLOC_CAP_SPIRAM | MALLOC_CAP_8BIT);
        sw_quota_unknown(&s_quota);
        if (last) {
            last[0] = '\0';
            keep(NULL, true, last, SW_QUOTA_JSON_MAX);
            sw_quota_parse(last, &s_quota);
            heap_caps_free(last);
        }
        s_loaded = true;
    }
    int64_t t = esp_timer_get_time();
    if (entered || t / 60000000 != s_drawn_min) { s_drawn_min = t / 60000000; draw(); }
    if (t < s_next_us || muse_passcode_locked() || atomic_load(&s_busy)) return;
    s_next_us = t + ASK_EVERY_US;
    atomic_store(&s_busy, true);
    if (xTaskCreate(ask_task, "sw_quota", 8192, NULL, 3, NULL) != pdPASS) {
        ESP_LOGW(TAG, "no memory to ask");
        atomic_store(&s_busy, false);
    }
}
