/* Local (1.2.26): see stopwatch_idle_face.h. Decoding, timing and state choice
 * are stopwatch_idle_core.c; this file is LVGL, flash and the ROM inflater. */
#include "stopwatch_idle_face.h"

#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#include "esp_heap_caps.h"
#include "esp_log.h"
#include "esp_partition.h"
#include "esp_timer.h"
#include "miniz.h"
#include "src/image/lv_image_decoder_private.h"  /* lv_image_cache_drop, as muse_ui.c */

#include "nvs.h"
#include "stopwatch_deco.h"
#include "stopwatch_face_patterns.h"   /* (1.2.37) */
#include "stopwatch_text_chrome.h"
#include "stopwatch_text_color.h"

/* Raw pack at offset 0: this build has no littlefs or avatar sync, so
 * nothing mounts the partition; enabling avatar sync must move the pack
 * into the filesystem first. */
#define FACEPACK_PARTITION "files"
/* Whole characters, one up at a time, chosen in Settings and never by a tap: Lü Bu,
 * who moves all the time (a reel, stopwatch_idle_core.h), in "faces"; the cats in
 * "apps", the app store's, which this build has no store for. With neither, what is
 * in "files" as before. A tap goes round the patterns of the one that is up. */
#define REEL_PARTITION "faces"
#define PATTERN_PARTITION "apps"
/* (1.2.40) Further ones, after those: a partition today's table does not have
 * (partitions_more_cats.csv). Not there, or empty: nothing changes. */
#define MORE_PARTITION "cats"
#define SAD_MS 8000
#define HAPPY_MS 5000
#define HAPPY_WAIT_MS 120000   /* a reply read for longer than this is old news */
#define RETRY_MS 2000
#define DOT_PX 7

static const char *TAG = "sw_idle_face";
static lv_obj_t *s_face, *s_img, *s_clock, *s_battery, *s_line, *s_dot;
static lv_image_dsc_t s_dsc;
static sw_facepack_t s_facepack;
static bool s_tried, s_disabled;
static int s_state = -1;
static int64_t s_since_ms, s_retry_ms, s_sad_until, s_happy_by, s_happy_until;
static uint32_t s_happy_seq;
static bool s_seq_known;
static int s_hour = -1;   /* the last one shown */
static char s_caption[64];

static tinfl_decompressor *s_inflater;
/* (1.2.37) The patterns in the files partition, and the one up. */
static const esp_partition_t *s_part[3 * SW_FACE_MAX];   /* each pattern's own */
static sw_facepack_io_t s_flash;          /* the partition of the one up */
static sw_face_at_t s_at;               /* the pattern up, as its pack sees it */
static uint32_t s_base[3 * SW_FACE_MAX];
static int s_npat = 0, s_pat = 0;

static bool pack_read(void *ctx, uint32_t off, void *dst, uint32_t len)
{
    return ctx && esp_partition_read(ctx, off, dst, len) == ESP_OK;
}

/* Slack past the decompressor and HAS_MORE_INPUT, as muse_ui_fb.c: a cut
 * stream then fails instead of spinning. dst is exactly raw bytes. */
static bool pack_inflate(const uint8_t *z, uint32_t zlen, uint8_t *dst, uint32_t raw)
{
    tinfl_decompressor *dec = s_inflater;
    tinfl_init(dec);
    size_t in = zlen, got = raw;
    tinfl_status st = tinfl_decompress(dec, z, &in, dst, dst, &got,
                                       TINFL_FLAG_PARSE_ZLIB_HEADER | TINFL_FLAG_HAS_MORE_INPUT |
                                       TINFL_FLAG_USING_NON_WRAPPING_OUTPUT_BUF);
    return st == TINFL_STATUS_DONE && got == raw;
}

static void *pack_alloc(size_t n) { return heap_caps_malloc(n + 8, MALLOC_CAP_SPIRAM | MALLOC_CAP_8BIT); }

static void disable(const char *why)
{
    ESP_LOGW(TAG, "idle face off this boot: %s", why);
    s_disabled = true;
    if (s_img) lv_obj_add_flag(s_img, LV_OBJ_FLAG_HIDDEN);
}

static int saved_pattern(void)
{
    nvs_handle_t h;
    uint8_t v = 0;
    if (nvs_open("sw_face", NVS_READONLY, &h) == ESP_OK) {
        if (nvs_get_u8(h, "pat", &v) != ESP_OK) v = 0;
        nvs_close(h);
    }
    return v;
}

static void save_pattern(int k)
{
    nvs_handle_t h;
    if (nvs_open("sw_face", NVS_READWRITE, &h) != ESP_OK) return;
    if (nvs_set_u8(h, "pat", (uint8_t)k) == ESP_OK) nvs_commit(h);
    nvs_close(h);
}

/* Pattern k up, in the face's own buffers. */
static bool use_pattern(int k)
{
    if (k < 0 || k >= s_npat) return false;
    sw_facepack_io_t io;
    s_flash = (sw_facepack_io_t){ pack_read, pack_inflate, pack_alloc, free, (void *)s_part[k] };
    sw_face_io(&s_at, &s_flash, s_base[k], &io);
    if (!sw_facepack_reopen(&s_facepack, &io, s_part[k]->size - s_base[k])) return false;
    s_pat = k;
    s_state = -1;   /* the whole picture of the new one on the next frame */
    return true;
}

static const char *const SETS[STOPWATCH_FACE_SETS] = { REEL_PARTITION, PATTERN_PARTITION };
static int s_set = -1;   /* the one up; -1: neither is there */

static const esp_partition_t *partition(const char *label)
{
    return esp_partition_find_first(ESP_PARTITION_TYPE_DATA, ESP_PARTITION_SUBTYPE_ANY, label);
}

/* A partition's patterns, after those found already. */
static int discover(const esp_partition_t *part, sw_facepack_t *probe)
{
    if (!part || !probe) return 0;
    sw_facepack_io_t flash = { pack_read, pack_inflate, pack_alloc, free, (void *)part };
    int n = sw_face_discover(&flash, part->size, probe, s_base + s_npat);
    for (int k = 0; k < n; k++) s_part[s_npat + k] = part;
    s_npat += n;
    return n;
}

bool stopwatch_idle_face_has_set(int set)
{
    char head[4];
    const esp_partition_t *part = set >= 0 && set < STOPWATCH_FACE_SETS ? partition(SETS[set]) : NULL;
    return part && esp_partition_read(part, 0, head, sizeof(head)) == ESP_OK && !memcmp(head, "BANI", 4);
}

int stopwatch_idle_face_set(void)
{
    if (s_set >= 0) return s_set;
    nvs_handle_t h;
    uint8_t v = 0;
    if (nvs_open("sw_face", NVS_READONLY, &h) == ESP_OK) {
        if (nvs_get_u8(h, "set", &v) != ESP_OK) v = 0;
        nvs_close(h);
    }
    for (int i = 0; i < STOPWATCH_FACE_SETS; i++) {
        int set = (v + i) % STOPWATCH_FACE_SETS;
        if (stopwatch_idle_face_has_set(set)) return set;
    }
    return -1;
}

static bool load_pack(void)
{
    if (s_tried) return !s_disabled;
    if (!s_inflater) s_inflater = heap_caps_malloc(sizeof(*s_inflater) + 1024, MALLOC_CAP_SPIRAM | MALLOC_CAP_8BIT);
    if (!s_inflater) return false;   /* not now; asked again next tick */
    s_tried = true;
    sw_facepack_t *probe = heap_caps_calloc(1, sizeof(*probe), MALLOC_CAP_SPIRAM | MALLOC_CAP_8BIT);
    const esp_partition_t *files = partition(FACEPACK_PARTITION);
    s_npat = 0;
    s_set = stopwatch_idle_face_set();
    if (s_set >= 0 && !discover(partition(SETS[s_set]), probe)) s_set = -1;
    if (s_set < 0) discover(files, probe);
    if (s_npat && s_set != 0) discover(partition(MORE_PARTITION), probe);
    free(probe);
    if (!s_npat && !files) { disable("no files partition"); return false; }
    if (!probe) { s_npat = 1; s_base[0] = 0; s_part[0] = files; }   /* no room to look: the first, as before */
    int want = saved_pattern();
    if (!s_npat || !(use_pattern(want < s_npat ? want : 0) || use_pattern(0))) disable("no usable pack");
    else ESP_LOGI(TAG, "face patterns: %d in %s, showing %d", s_npat, s_part[0]->label, s_pat);
    return !s_disabled;
}

/* Lü Bu's halberd and name go with him only. */
static void dress(int set)
{
    stopwatch_user_lvbu(set == 0);
    stopwatch_ring_hand(set != 0);
}

bool stopwatch_idle_face_use_set(int set)
{
    if (s_disabled || !stopwatch_idle_face_has_set(set)) return false;
    if (s_tried && set == s_set) return true;
    nvs_handle_t h;
    if (nvs_open("sw_face", NVS_READWRITE, &h) != ESP_OK) return false;
    bool kept = nvs_set_u8(h, "set", (uint8_t)set) == ESP_OK && nvs_commit(h) == ESP_OK;
    nvs_close(h);
    if (!kept) return false;
    s_set = -1;
    s_tried = false;
    bool up = load_pack() && s_set == set;
    dress(s_set);
    stopwatch_names_again();
    return up;
}

int stopwatch_idle_face_patterns(void)
{
    return s_disabled ? 0 : s_npat;
}

static bool next_pattern(const char *why)
{
    if (!load_pack() || s_npat < 2) return false;
    int from = s_pat, to = sw_face_next(s_pat, s_npat);
    if (!use_pattern(to)) {
        ESP_LOGW(TAG, "pattern %d didn't open: staying on %d", to, from);
        if (!use_pattern(from)) disable("no usable pack");
        return false;
    }
    ESP_LOGI(TAG, "pattern %d -> %d (%s)", from, to, why);
    return true;
}

bool stopwatch_idle_face_next_pattern(void)
{
    if (!next_pattern("tap")) return false;
    save_pattern(s_pat);
    return true;
}

static lv_obj_t *label(const lv_font_t *font, uint32_t color, int x, int y, int w, int h)
{
    lv_obj_t *l = lv_label_create(s_face);
    if (!l) return NULL;
    lv_obj_remove_style_all(l);
    lv_obj_set_style_text_font(l, font, 0);
    lv_obj_set_style_text_color(l, lv_color_hex(color), 0);
    lv_obj_set_style_text_align(l, LV_TEXT_ALIGN_CENTER, 0);
    lv_obj_set_pos(l, x, y);
    lv_obj_set_size(l, w, h);
    lv_label_set_long_mode(l, LV_LABEL_LONG_MODE_DOTS);
    lv_label_set_text(l, "");
    lv_obj_remove_flag(l, LV_OBJ_FLAG_CLICKABLE | LV_OBJ_FLAG_SCROLLABLE);
    return l;
}

static void set_text(lv_obj_t *l, const char *text)
{
    if (l && strcmp(lv_label_get_text(l), text)) lv_label_set_text(l, text);
}

void stopwatch_idle_face_build(lv_obj_t *parent, const lv_font_t *font20, const lv_font_t *font48)
{
    if (!parent || s_face) return;
    s_face = lv_obj_create(parent);
    if (!s_face) return;
    lv_obj_remove_style_all(s_face);
    lv_obj_set_pos(s_face, 0, 0);
    lv_obj_set_size(s_face, SW_FACEPACK_PX, SW_FACEPACK_PX);
    lv_obj_set_style_bg_color(s_face, lv_color_black(), 0);
    lv_obj_set_style_bg_opa(s_face, LV_OPA_COVER, 0);
    lv_obj_remove_flag(s_face, LV_OBJ_FLAG_CLICKABLE | LV_OBJ_FLAG_SCROLLABLE);
    s_img = lv_image_create(s_face);
    if (s_img) {
        lv_obj_set_pos(s_img, 0, 0);
        lv_obj_remove_flag(s_img, LV_OBJ_FLAG_CLICKABLE | LV_OBJ_FLAG_SCROLLABLE);
        lv_obj_add_flag(s_img, LV_OBJ_FLAG_HIDDEN);
    }
    /* (1.2.36) Up from the first frame: boot shows nothing of the official face. */
    dress(stopwatch_idle_face_set());
    stopwatch_name(s_face, STOPWATCH_COLOR_AMBER, STOPWATCH_NAME_IDLE_MID, false);
    stopwatch_ring_build(s_face);
    s_clock = label(font48, STOPWATCH_COLOR_WARM, (SW_FACEPACK_PX - SW_IDLE_CLOCK_W) / 2, SW_IDLE_CLOCK_Y,
                    SW_IDLE_CLOCK_W, lv_font_get_line_height(font48));
    if (s_clock) lv_label_set_recolor(s_clock, true);   /* only ever digits and the colon */
    s_battery = stopwatch_battery_label(s_face, SW_IDLE_BATTERY_Y);
    if (s_battery) lv_obj_set_x(s_battery, SW_IDLE_BATTERY_X);
    s_line = label(font20, STOPWATCH_COLOR_GREY, (SW_FACEPACK_PX - SW_IDLE_LINE_W) / 2, SW_IDLE_LINE_Y,
                   SW_IDLE_LINE_W, SW_IDLE_LINE_H);
    s_dot = lv_obj_create(s_face);   /* connected, beside the date */
    if (s_dot) {
        lv_obj_remove_style_all(s_dot);
        lv_obj_set_size(s_dot, DOT_PX, DOT_PX);
        lv_obj_set_style_radius(s_dot, LV_RADIUS_CIRCLE, 0);
        lv_obj_set_style_bg_color(s_dot, lv_color_hex(STOPWATCH_COLOR_AMBER), 0);
        lv_obj_set_style_bg_opa(s_dot, LV_OPA_COVER, 0);
        lv_obj_remove_flag(s_dot, LV_OBJ_FLAG_CLICKABLE | LV_OBJ_FLAG_SCROLLABLE);
        lv_obj_add_flag(s_dot, LV_OBJ_FLAG_HIDDEN);
    }
}

static void animate(int state, int64_t now)
{
    if (!s_img || !load_pack()) return;
    if (state != s_state) {
        s_state = state;
        s_since_ms = now;   /* a reel goes on from the frame it is at: only the colours change */
        if (s_facepack.reel && s_facepack.frame > 0) s_since_ms -= (int64_t)s_facepack.frame * s_facepack.reel_ms[state];
    }
    if (now < s_retry_ms) return;
    sw_rect_t d;
    int64_t t0 = esp_timer_get_time();
    sw_show_t got = sw_facepack_show(&s_facepack, state, sw_facepack_frame(&s_facepack, state, now - s_since_ms), &d);
    if (got == SW_SHOW_NOMEM) { s_retry_ms = now + RETRY_MS; return; }
    if (got == SW_SHOW_BAD) { disable("bad record"); return; }
    if (got == SW_SHOW_DREW) {
        static int drawn;
        static int64_t spent;
        if (s_facepack.reel && drawn <= 50) {   /* once a boot: what a frame costs */
            spent += esp_timer_get_time() - t0;
            if (++drawn == 50) ESP_LOGI(TAG, "reel: %d us a frame", (int)(spent / 50));
        }
        bool first = s_dsc.data == NULL;
        s_dsc.header.magic = LV_IMAGE_HEADER_MAGIC;
        s_dsc.header.cf = LV_COLOR_FORMAT_RGB565;
        s_dsc.header.w = s_dsc.header.h = SW_FACEPACK_PX;
        s_dsc.header.stride = SW_FACEPACK_PX * 2;
        s_dsc.data_size = SW_FACEPACK_BASE_RAW;
        s_dsc.data = (const uint8_t *)s_facepack.canvas;
        lv_image_cache_drop(&s_dsc);
        if (first) lv_image_set_src(s_img, &s_dsc);
        lv_area_t a, at;
        lv_obj_get_coords(s_img, &at);
        a.x1 = at.x1 + d.x; a.y1 = at.y1 + d.y;
        a.x2 = a.x1 + d.w - 1; a.y2 = a.y1 + d.h - 1;
        lv_obj_invalidate_area(s_img, &a);   /* only what changed is sent to the panel */
    }
    lv_obj_remove_flag(s_img, LV_OBJ_FLAG_HIDDEN);
}

void stopwatch_idle_face_rotate(void)
{
    if (next_pattern("screen off")) animate(sw_facepack_pick(SW_ACT_IDLE, false, false, false, s_hour), esp_timer_get_time() / 1000);
}

/* The line under the idle face: what is going on, or when all is well the date
 * with a dot for the connection. */
static void set_line(const char *words, const sw_idle_view_t *v)
{
    char date[40] = "";
    if (!strcmp(words, "已连接")) sw_date_text(v->month, v->mday, v->wday, date, sizeof(date));
    set_text(s_line, date[0] ? date : words);
    if (!s_dot || !s_line) return;
    lv_obj_set_flag(s_dot, LV_OBJ_FLAG_HIDDEN, !date[0]);
    if (!date[0]) return;
    lv_point_t size;
    lv_text_get_size(&size, date, lv_obj_get_style_text_font(s_line, 0), 0, 0, LV_COORD_MAX, LV_TEXT_FLAG_NONE);
    lv_obj_set_pos(s_dot, (SW_FACEPACK_PX - size.x) / 2 - 8 - DOT_PX, SW_IDLE_LINE_Y + 8);
}

void stopwatch_idle_face_tick(bool up, const sw_idle_view_t *v)
{
    if (!s_face) return;
    int64_t now = esp_timer_get_time() / 1000;
    bool bad = false;
    const char *hint = sw_idle_zh(v->locked ? "" : v->caption, &bad);
    /* Moods come from real events only: a failure just shown, a turn just
     * completed. Both are noticed while text still owns the screen. */
    if (strncmp(s_caption, v->locked ? "" : v->caption, sizeof(s_caption) - 1)) {
        strlcpy(s_caption, v->locked ? "" : v->caption, sizeof(s_caption));
        s_sad_until = bad ? now + SAD_MS : 0;
    }
    if (!s_seq_known || v->happy_seq != s_happy_seq) {
        if (s_seq_known) { s_happy_by = now + HAPPY_WAIT_MS; s_happy_until = 0; }
        s_happy_seq = v->happy_seq;
        s_seq_known = true;
    }
    if (v->act != SW_ACT_IDLE) s_happy_by = s_happy_until = 0;
    if (!up) {
        lv_obj_set_flag(s_face, LV_OBJ_FLAG_HIDDEN, !v->cover);
        s_state = -1;   /* a state starts from its first frame when the face returns */
        return;
    }
    if (s_happy_by && !v->locked) {   /* first time the face shows since the turn */
        if (now < s_happy_by) s_happy_until = now + HAPPY_MS;
        s_happy_by = 0;
    }
    bool calm = v->locked;
    s_hour = v->hour;
    animate(sw_facepack_pick(v->act, v->busy && !calm, now < s_sad_until && !calm, now < s_happy_until && !calm,
                           v->hour), now);
    char clock[48] = "";   /* "HH:MM": the hour amber, the colon grey, the minute warm */
    if (strlen(v->clock) == 5)
        snprintf(clock, sizeof(clock), "#%06X %.2s##%06X :#%s", STOPWATCH_COLOR_AMBER, v->clock,
                 STOPWATCH_COLOR_GREY, v->clock + 3);
    set_text(s_clock, clock);
    stopwatch_ring_sync(v->month, v->hour, clock[0] ? v->minute : -1);
    stopwatch_battery_sync(s_battery);
    bool ignored;
    set_line(v->locked ? "已锁定" : hint[0] ? hint : sw_idle_zh(v->status, &ignored), v);
    lv_obj_remove_flag(s_face, LV_OBJ_FLAG_HIDDEN);
}
