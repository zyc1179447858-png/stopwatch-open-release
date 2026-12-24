#pragma once
/* Text-page chrome shared by the live reply, review and Latest faces:
 * the right decorative arc and the battery label, so no face can drift
 * into its own geometry. Parameters: stopwatch_text_layout.h. */
#include <math.h>
#include <stdio.h>
#include <string.h>
#include "lvgl.h"
#include "muse_state.h"
#include "muse_theme_lvgl.h"
#include "stopwatch_text_color.h"
#include "stopwatch_text_layout.h"
#include "stopwatch_user.h"

static inline lv_obj_t *stopwatch_right_arc(lv_obj_t *parent)
{
    lv_obj_t *arc = lv_arc_create(parent);
    if (!arc) return NULL;
    lv_obj_set_size(arc, STOPWATCH_ARC_BOX, STOPWATCH_ARC_BOX);
    lv_obj_center(arc);
    lv_arc_set_bg_angles(arc, 0, 360);
    lv_arc_set_rotation(arc, 270);   /* 0 at the top, clockwise */
    lv_arc_set_angles(arc, STOPWATCH_ARC_START, STOPWATCH_ARC_END);
    lv_obj_remove_style(arc, NULL, LV_PART_KNOB);
    lv_obj_remove_flag(arc, LV_OBJ_FLAG_CLICKABLE | LV_OBJ_FLAG_SCROLLABLE);
    lv_obj_set_style_arc_width(arc, 0, LV_PART_MAIN);
    lv_obj_set_style_arc_width(arc, STOPWATCH_ARC_WIDTH, LV_PART_INDICATOR);
    lv_obj_set_style_arc_rounded(arc, false, LV_PART_INDICATOR);
    muse_theme_set_style_arc_color(arc, lv_color_hex(STOPWATCH_ARC_COLOR), LV_PART_INDICATOR);
    return arc;
}

LV_FONT_DECLARE(stopwatch_font_a_20)
static inline lv_obj_t *stopwatch_battery_label(lv_obj_t *parent, int y)
{
    lv_obj_t *label = lv_label_create(parent);
    if (!label) return NULL;
    lv_obj_remove_style_all(label);
    lv_obj_set_style_text_font(label, &stopwatch_font_a_20, 0);
    lv_obj_set_style_text_color(label, lv_color_hex(STOPWATCH_COLOR_GREY), 0);
    lv_obj_set_style_text_align(label, LV_TEXT_ALIGN_RIGHT, 0);
    lv_label_set_text_static(label, "");
    lv_obj_set_pos(label, STOPWATCH_BATTERY_X, y);
    lv_obj_set_size(label, STOPWATCH_BATTERY_W, STOPWATCH_BATTERY_H);
    lv_label_set_long_mode(label, LV_LABEL_LONG_MODE_CLIP);
    lv_obj_remove_flag(label, LV_OBJ_FLAG_CLICKABLE | LV_OBJ_FLAG_SCROLLABLE);
    return label;
}

/* The wearer's name on the rim; `bottom`: read along the lower edge, feet out.
 * Kept track of (stopwatch_deco.c), so a name that changes is drawn again everywhere. */
void stopwatch_name(lv_obj_t *parent, uint32_t color, float mid, bool bottom);
void stopwatch_names_again(void);

static inline void stopwatch_name_letters(lv_obj_t *parent, uint32_t color, float mid, bool bottom)
{
    const int r = bottom ? STOPWATCH_NAME_R : STOPWATCH_NAME_IDLE_R;
    const char *name = stopwatch_user_name();
    const int half = STOPWATCH_NAME_BOX / 2;
    float whole = 0, at = 0;   /* degrees; a Chinese character is wider */
    for (const char *p = name; *p; p += (*p & 0x80) ? 3 : 1) whole += (*p & 0x80) ? STOPWATCH_NAME_STEP_ZH : STOPWATCH_NAME_STEP;
    for (const char *p = name; *p;) {
        const int len = (*p & 0x80) ? 3 : 1;   /* stopwatch_user.c lets nothing else in */
        const float step = len > 1 ? STOPWATCH_NAME_STEP_ZH : STOPWATCH_NAME_STEP;
        float deg = mid + (bottom ? -1 : 1) * (at + step / 2 - whole / 2), t = deg * 3.14159265f / 180;
        char one[4] = { 0 };
        memcpy(one, p, len);
        at += step;
        p += len;
        lv_obj_t *l = lv_label_create(parent);
        if (!l) return;
        lv_obj_remove_style_all(l);
        lv_obj_set_style_text_font(l, &stopwatch_font_a_20, 0);
        lv_obj_set_style_text_color(l, lv_color_hex(color), 0);
        lv_obj_set_style_text_align(l, LV_TEXT_ALIGN_CENTER, 0);
        lv_obj_set_size(l, STOPWATCH_NAME_BOX, STOPWATCH_NAME_BOX);
        lv_obj_set_pos(l, (int)lroundf(STOPWATCH_SCREEN_PX / 2 + r * cosf(t)) - half,
                       (int)lroundf(STOPWATCH_SCREEN_PX / 2 + r * sinf(t)) - half);
        lv_label_set_text(l, one);
        lv_obj_set_style_transform_pivot_x(l, half, 0);
        lv_obj_set_style_transform_pivot_y(l, half, 0);
        lv_obj_set_style_transform_rotation(l, (int)lroundf((bottom ? deg - 90 : deg + 90) * 10), 0);
        lv_obj_remove_flag(l, LV_OBJ_FLAG_CLICKABLE | LV_OBJ_FLAG_SCROLLABLE);
    }
}

/* "%" / "+%" / USB, full just "100%" (a plus would not fit its box); empty when there is no reading (never invented). */
static inline void stopwatch_battery_sync(lv_obj_t *label)
{
    if (!label) return;
    muse_power_t p = muse_state_power();
    char battery[16];
    if (p.battery_pct < 0) snprintf(battery, sizeof(battery), "%s", p.usb ? "USB" : "");
    else snprintf(battery, sizeof(battery), "%s%d%%", p.charging && p.battery_pct < 100 ? "+" : "", p.battery_pct);
    const char *old = lv_label_get_text(label);
    if (!old || strcmp(battery, old) != 0) lv_label_set_text(label, battery);
}
