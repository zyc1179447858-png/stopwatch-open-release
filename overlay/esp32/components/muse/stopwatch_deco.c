/* Local (1.2.28): see stopwatch_deco.h. */
#include "stopwatch_deco.h"

#include "src/image/lv_image_decoder_private.h"   /* lv_image_cache_drop, as stopwatch_idle_face.c */
#include "stopwatch_text_chrome.h"
#include "stopwatch_text_color.h"
#include "stopwatch_text_layout.h"

#define SKY_X 153   /* left of the clock, inside the halberd's way round */
#define SKY_Y 58

#if defined(CONFIG_SPIRAM_ALLOW_BSS_SEG_EXTERNAL_MEMORY) && CONFIG_SPIRAM_ALLOW_BSS_SEG_EXTERNAL_MEMORY
#include "esp_attr.h"
#define DECO_PSRAM EXT_RAM_BSS_ATTR
#else
#define DECO_PSRAM
#endif
static DECO_PSRAM stopwatch_shape_t s_sun, s_moon;
static DECO_PSRAM uint32_t s_halberd_px[SW_HALBERD_PX * SW_HALBERD_PX];
static lv_image_dsc_t s_halberd_dsc;
static lv_obj_t *s_halberd, *s_done, *s_stars[6];
static bool s_fish;         /* not Lü Bu: a fish bone goes round */
static int s_minute = -2;   /* what is drawn: month, hour and minute in one */

void stopwatch_shape_build(stopwatch_shape_t *s, lv_obj_t *parent, sw_shape_t shape, uint32_t color, int cx, int cy)
{
    sw_shape_draw(shape, 0, 0, 0, s->a8);
    s->dsc = (lv_image_dsc_t){ 0 };
    s->dsc.header.magic = LV_IMAGE_HEADER_MAGIC;
    s->dsc.header.cf = LV_COLOR_FORMAT_A8;
    s->dsc.header.w = s->dsc.header.h = s->dsc.header.stride = SW_SHAPE_PX;
    s->dsc.data_size = sizeof(s->a8);
    s->dsc.data = s->a8;
    s->img = lv_image_create(parent);
    if (!s->img) return;
    lv_image_set_src(s->img, &s->dsc);
    lv_obj_set_style_image_recolor(s->img, lv_color_hex(color), 0);
    lv_obj_set_style_image_recolor_opa(s->img, LV_OPA_COVER, 0);
    lv_obj_set_pos(s->img, cx - SW_SHAPE_PX / 2, cy - SW_SHAPE_PX / 2);
    lv_obj_remove_flag(s->img, LV_OBJ_FLAG_CLICKABLE | LV_OBJ_FLAG_SCROLLABLE);
}

static lv_obj_t *ring(lv_obj_t *parent, int width, uint32_t color)
{
    lv_obj_t *arc = lv_arc_create(parent);
    if (!arc) return NULL;
    lv_obj_remove_style_all(arc);
    lv_obj_set_size(arc, 2 * SW_RING_R + width, 2 * SW_RING_R + width);
    lv_obj_center(arc);
    lv_arc_set_rotation(arc, 270);
    lv_arc_set_bg_angles(arc, 0, 360);
    lv_arc_set_angles(arc, 0, 360);
    lv_obj_set_style_arc_opa(arc, LV_OPA_TRANSP, LV_PART_MAIN);
    lv_obj_set_style_arc_width(arc, width, LV_PART_INDICATOR);
    lv_obj_set_style_arc_color(arc, lv_color_hex(color), LV_PART_INDICATOR);
    lv_obj_remove_flag(arc, LV_OBJ_FLAG_CLICKABLE | LV_OBJ_FLAG_SCROLLABLE);
    return arc;
}

/* Each place the name is drawn: a clear box over its parent, the letters in it. */
static struct { lv_obj_t *box; uint32_t color; float mid; bool bottom; } s_names[8];

static void name_gone(lv_event_t *e)
{
    for (size_t i = 0; i < sizeof(s_names) / sizeof(s_names[0]); i++) if (s_names[i].box == lv_event_get_target(e)) s_names[i].box = NULL;
}

void stopwatch_name(lv_obj_t *parent, uint32_t color, float mid, bool bottom)
{
    lv_obj_t *box = lv_obj_create(parent);
    if (!box) return;
    lv_obj_remove_style_all(box);
    lv_obj_set_pos(box, 0, 0);
    lv_obj_set_size(box, STOPWATCH_SCREEN_PX, STOPWATCH_SCREEN_PX);
    lv_obj_remove_flag(box, LV_OBJ_FLAG_CLICKABLE | LV_OBJ_FLAG_SCROLLABLE);
    stopwatch_name_letters(box, color, mid, bottom);
    for (size_t i = 0; i < sizeof(s_names) / sizeof(s_names[0]); i++) {
        if (s_names[i].box) continue;
        s_names[i].box = box;
        s_names[i].color = color;
        s_names[i].mid = mid;
        s_names[i].bottom = bottom;
        lv_obj_add_event_cb(box, name_gone, LV_EVENT_DELETE, NULL);
        break;
    }
}

void stopwatch_names_again(void)
{
    for (size_t i = 0; i < sizeof(s_names) / sizeof(s_names[0]); i++) {
        if (!s_names[i].box) continue;
        lv_obj_clean(s_names[i].box);
        stopwatch_name_letters(s_names[i].box, s_names[i].color, s_names[i].mid, s_names[i].bottom);
    }
}

void stopwatch_ring_hand(bool fish)
{
    if (s_fish == fish) return;
    s_fish = fish;
    s_minute = -2;   /* drawn again on the next tick */
}

void stopwatch_ring_build(lv_obj_t *face)
{
    /* Clear of every idle face picture, the name and the battery. */
    static const struct { short x, y, r; } star[] = {
        { 61, 262, 3 }, { 41, 300, 2 }, { 419, 232, 3 }, { 431, 290, 2 }, { 403, 338, 3 }, { 65, 330, 2 },
    };
    s_done = ring(face, 3, STOPWATCH_COLOR_AMBER);
    for (size_t i = 0; i < sizeof(star) / sizeof(star[0]); i++) {
        lv_obj_t *o = s_stars[i] = lv_obj_create(face);
        if (!o) continue;
        lv_obj_remove_style_all(o);
        lv_obj_set_pos(o, star[i].x, star[i].y);
        lv_obj_set_size(o, star[i].r, star[i].r);
        lv_obj_set_style_radius(o, LV_RADIUS_CIRCLE, 0);
        lv_obj_set_style_bg_color(o, lv_color_hex(STOPWATCH_COLOR_WARM), 0);
        lv_obj_set_style_bg_opa(o, LV_OPA_COVER, 0);
        lv_obj_remove_flag(o, LV_OBJ_FLAG_CLICKABLE | LV_OBJ_FLAG_SCROLLABLE);
    }
    stopwatch_shape_build(&s_sun, face, SW_SHAPE_SUN, STOPWATCH_COLOR_AMBER, SKY_X, SKY_Y);
    stopwatch_shape_build(&s_moon, face, SW_SHAPE_MOON, STOPWATCH_COLOR_WARM, SKY_X, SKY_Y);
    s_halberd_dsc.header.magic = LV_IMAGE_HEADER_MAGIC;
    s_halberd_dsc.header.cf = LV_COLOR_FORMAT_ARGB8888;
    s_halberd_dsc.header.w = s_halberd_dsc.header.h = SW_HALBERD_PX;
    s_halberd_dsc.header.stride = SW_HALBERD_PX * 4;
    s_halberd_dsc.data_size = sizeof(s_halberd_px);
    s_halberd_dsc.data = (const uint8_t *)s_halberd_px;
    s_halberd = lv_image_create(face);
    if (s_halberd) {
        lv_image_set_src(s_halberd, &s_halberd_dsc);
        lv_obj_remove_flag(s_halberd, LV_OBJ_FLAG_CLICKABLE | LV_OBJ_FLAG_SCROLLABLE);
    }
    stopwatch_ring_sync(0, -1, -1);
}

static void show(lv_obj_t *o, bool on)
{
    if (o) lv_obj_set_flag(o, LV_OBJ_FLAG_HIDDEN, !on);
}

void stopwatch_ring_sync(int month, int hour, int minute)
{
    int stamp = minute < 0 ? -1 : (month * 24 + hour) * 60 + minute;
    if (stamp == s_minute) return;
    s_minute = stamp;
    bool known = stamp >= 0, day = known && sw_is_day(month, hour * 60 + minute);
    show(s_done, known && sw_ring_end(minute) > 0);
    show(s_halberd, known);
    show(s_sun.img, day);
    show(s_moon.img, known && !day);
    for (size_t i = 0; i < sizeof(s_stars) / sizeof(s_stars[0]); i++) show(s_stars[i], known && !day);
    if (!known) return;
    if (s_done && sw_ring_end(minute)) lv_arc_set_angles(s_done, 0, sw_ring_end(minute));
    if (!s_halberd) return;
    int x, y;
    (s_fish ? sw_fish_draw : sw_halberd_draw)(minute, s_halberd_px, &x, &y);
    lv_image_cache_drop(&s_halberd_dsc);
    lv_obj_set_pos(s_halberd, x, y);
    lv_obj_invalidate(s_halberd);
}
