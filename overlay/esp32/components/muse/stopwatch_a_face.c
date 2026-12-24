/* Local: the A face (stopwatch_a_face.h), moved whole out of muse_ui.c in
 * 1.2.26 so that it can be changed and rendered on its own. */
#include "stopwatch_a_face.h"
#include "esp_attr.h"

#include <stdint.h>
#include "muse_chat_priv.h"
#include "muse_review.h"
#include "muse_state.h"
#include "stopwatch_text_color.h"
#include "stopwatch_text_layout.h"
#include "sw_parse.h"
#include "src/misc/lv_text_private.h"   /* same marker filtering as LVGL's label */

/* A glyph's kerned advance, and its ink from the pen. */
int stopwatch_glyph_ink(const lv_font_t *font, uint32_t letter, uint32_t next, int *left, int *right)
{
    *left = *right = 0;
    if (lv_text_is_marker(letter)) return 0;
    lv_font_glyph_dsc_t glyph;
    lv_font_get_glyph_dsc(font, &glyph, letter, next);
    if (glyph.box_w && glyph.box_h) {
        *left = glyph.ofs_x;
        *right = glyph.ofs_x + glyph.box_w;
    }
    return glyph.adv_w;
}

LV_FONT_DECLARE(stopwatch_font_cjk_40)
/* Local (line C): native 40 px for a short body that measurably fits
 * (stopwatch_text_layout.h). No fallback chain on purpose: coverage is
 * checked whole first, so a missing glyph demotes the body to 32 px
 * instead of mixing a 16 px glyph into a 40 px line. */
const lv_font_t *stopwatch_big_font(void)
{
    static lv_font_t font;
    if (!font.get_glyph_dsc) {
        font = stopwatch_font_cjk_40;
        font.line_height = STOPWATCH_A_BIG_LINE_H;
        font.base_line = STOPWATCH_A_BIG_BASE_LINE;
        font.fallback = NULL;
    }
    return &font;
}
bool stopwatch_big_covers(const char *text)
{
    const uint8_t *p = (const uint8_t *)text;
    while (*p) {
        uint32_t cp; int n;
        if (*p < 0x80) { cp = *p; n = 1; }
        else if ((*p & 0xE0) == 0xC0) { cp = *p & 0x1F; n = 2; }
        else if ((*p & 0xF0) == 0xE0) { cp = *p & 0x0F; n = 3; }
        else if ((*p & 0xF8) == 0xF0) { cp = *p & 0x07; n = 4; }
        else return false;
        for (int i = 1; i < n; i++) {
            if ((p[i] & 0xC0) != 0x80) return false;
            cp = (cp << 6) | (p[i] & 0x3F);
        }
        p += n;
        if (cp == '\n' || cp == ' ') continue;
        lv_font_glyph_dsc_t g;
        if (!lv_font_get_glyph_dsc(stopwatch_big_font(), &g, cp, 0) || g.is_placeholder)
            return false;
    }
    return true;
}
/* The one A-colour entrance for a paged StopWatch label (1.2.9): review
 * and the voice note's own page while it shows. Colour last, on the page
 * the pager already broke: recolor commands are zero width, so breaks and
 * coordinates stand. A literal '#' falls back to the original warm text.
 * The buffer holds a whole caption plus every span's markup, so text is
 * never truncated; lv_label_set_text copies it. Live call captions do not
 * come here (streaming text keeps the plain face, A-SPEC). */
void stopwatch_label_set_colored(lv_obj_t *lbl, const char *text)
{
    EXT_RAM_BSS_ATTR static char coloured[MUSE_CAPTION_MAX + STOPWATCH_COLOR_MAX_SPANS * 9];
    bool markup = stopwatch_color_markup(text, coloured, sizeof(coloured)) > 0;
    lv_obj_set_style_text_color(lbl, lv_color_hex(STOPWATCH_COLOR_WARM), 0);
    lv_label_set_recolor(lbl, markup);
    lv_label_set_text(lbl, markup ? coloured : text);
}

lv_obj_t *stopwatch_review_label(lv_obj_t *parent, const lv_font_t *font, uint32_t color,
                                        lv_text_align_t align)
{
    lv_obj_t *label = lv_label_create(parent);
    if (!label) return NULL;
    lv_obj_remove_style_all(label);
    lv_obj_set_style_text_font(label, font, 0);
    lv_obj_set_style_text_color(label, lv_color_hex(color), 0);
    lv_obj_set_style_text_align(label, align, 0);
    lv_obj_set_style_text_letter_space(label, 0, 0);
    lv_label_set_text_static(label, "");
    return label;
}

/* ---- A information hierarchy (1.2.11): deterministic rules, one renderer
 * for review and the voice note's own reply. The parser (sw_parse.c, host
 * corpus tested) splits the FULL text; a page is never guessed from.
 * Anything the rules are unsure of, or that does not fit the frozen
 * geometry, falls back to the original paged page with slice3 colours:
 * a hero that does not fit is not demoted to a short body, because that
 * body already had the number phrase removed and would lose it. Long
 * text keeps the 32px paging and is text alone. The title is always 回复:
 * the parser's own guess ("编译" = 工厂) named replies wrongly. Live call captions never come here. ---- */
LV_FONT_DECLARE(stopwatch_font_a_20)
LV_FONT_DECLARE(stopwatch_font_a_48)
LV_FONT_DECLARE(stopwatch_font_a_96)
const lv_font_t *stopwatch_a_font20(void)
{
    static lv_font_t font;
    if (!font.get_glyph_dsc) {
        font = stopwatch_font_a_20;   /* level-1 hanzi: the action is free text */
        font.fallback = stopwatch_reply_font()->fallback;
    }
    return &font;
}

void stopwatch_a_hide(stopwatch_a_t *a)
{
    lv_obj_t *all[] = { a->title, a->rule, a->hero, a->unit, a->body, a->action };
    for (size_t i = 0; i < sizeof(all) / sizeof(all[0]); i++)
        if (all[i]) lv_obj_add_flag(all[i], LV_OBJ_FLAG_HIDDEN);
}

void stopwatch_a_build(stopwatch_a_t *a, lv_obj_t *parent)
{
    if (!parent || a->title) return;
    a->title = stopwatch_review_label(parent, stopwatch_a_font20(), STOPWATCH_COLOR_GREY,
                                      LV_TEXT_ALIGN_CENTER);
    stopwatch_shape_build(&a->paw, parent, SW_SHAPE_PAW, STOPWATCH_COLOR_AMBER, STOPWATCH_SCREEN_PX / 2, STOPWATCH_A_PAW_Y);
    a->rule = a->paw.img;
    a->hero = stopwatch_review_label(parent, &stopwatch_font_a_96, STOPWATCH_COLOR_AMBER,
                                     LV_TEXT_ALIGN_LEFT);
    a->unit = stopwatch_review_label(parent, &stopwatch_font_a_48, STOPWATCH_COLOR_AMBER,
                                     LV_TEXT_ALIGN_LEFT);
    a->body = stopwatch_review_label(parent, stopwatch_reply_font(), STOPWATCH_COLOR_WARM,
                                     LV_TEXT_ALIGN_CENTER);
    a->action = stopwatch_review_label(parent, stopwatch_a_font20(), STOPWATCH_COLOR_RED,
                                       LV_TEXT_ALIGN_CENTER);
    if (!a->title || !a->rule || !a->hero || !a->unit || !a->body || !a->action) return;
    lv_obj_set_pos(a->title, STOPWATCH_A_TITLE_X, STOPWATCH_A_TITLE_Y);
    lv_obj_set_size(a->title, STOPWATCH_A_TITLE_W, STOPWATCH_A_TITLE_H);
    lv_obj_set_style_text_letter_space(a->title, STOPWATCH_A_TITLE_LETTER_SPACE, 0);
    lv_label_set_long_mode(a->title, LV_LABEL_LONG_MODE_CLIP);
    lv_label_set_long_mode(a->hero, LV_LABEL_LONG_MODE_CLIP);
    lv_label_set_long_mode(a->unit, LV_LABEL_LONG_MODE_CLIP);
    lv_label_set_long_mode(a->body, LV_LABEL_LONG_MODE_CLIP);   /* its rows are already broken */
    lv_obj_set_style_text_line_space(a->body, STOPWATCH_LINE_SPACE, 0);
    lv_label_set_long_mode(a->action, LV_LABEL_LONG_MODE_WRAP);
    lv_obj_set_style_text_letter_space(a->action, STOPWATCH_A_ACTION_LETTER_SPACE, 0);
    lv_obj_set_style_text_line_space(a->action, STOPWATCH_A_ACTION_LINE_SPACE, 0);
    lv_obj_set_pos(a->action, STOPWATCH_A_ACTION_X, STOPWATCH_A_ACTION_Y);
    lv_obj_set_size(a->action, STOPWATCH_A_ACTION_W, STOPWATCH_A_ACTION_H);
    lv_obj_t *all[] = { a->title, a->rule, a->hero, a->unit, a->body, a->action };
    for (size_t i = 0; i < sizeof(all) / sizeof(all[0]); i++)
        lv_obj_remove_flag(all[i], LV_OBJ_FLAG_CLICKABLE | LV_OBJ_FLAG_SCROLLABLE);
    stopwatch_a_hide(a);
}

EXT_RAM_BSS_ATTR static char s_text[SW_PARSE_INPUT_MAX + 1];   /* the reply as review shows it */
static bool stopwatch_a_parse(sw_parse_result *r, int *chars)
{
    if (!muse_review_display_copy(s_text, sizeof(s_text), chars)) return false;
    sw_parse(s_text, r);
    return true;
}

static const lv_font_t *s_measure;
static int measure_glyph(uint32_t letter, uint32_t next, int *left, int *right)
{
    return stopwatch_glyph_ink(s_measure, letter, next, left, right);
}

/* True when the A short/hero face is up (the caller hides its paged page). */
bool stopwatch_a_show(stopwatch_a_t *a)
{
    stopwatch_a_hide(a);
    if (!a->title || !a->body) return false;
    EXT_RAM_BSS_ATTR static sw_parse_result r;
    int chars = 0;
    if (!stopwatch_a_parse(&r, &chars)) return false;
    if (r.mode == SW_PARSE_LONG || chars > STOPWATCH_A_SHORT_MAX_CHARS) {
        return false;
    }
    if (r.fallback || r.input_truncated || r.invalid_utf8 ||
        r.mode == SW_PARSE_PLAIN || !r.body[0]) return false;
    bool hero = r.mode == SW_PARSE_HERO && r.hero_value[0];
    /* Under a big number stands the whole reply: the parser's body has the
     * number taken out, and "用了17分钟，没有" became "用了，没有". */
    const char *sentence = hero ? s_text : r.body, *action = hero ? "" : r.action;
    lv_point_t as = { 0, 0 }, hs = { 0, 0 }, us = { 0, 0 };
    if (action[0]) {
        lv_text_get_size(&as, action, stopwatch_a_font20(), STOPWATCH_A_ACTION_LETTER_SPACE,
                         STOPWATCH_A_ACTION_LINE_SPACE, STOPWATCH_A_ACTION_W, LV_TEXT_FLAG_NONE);
        if (as.y > STOPWATCH_A_ACTION_H) return false;
    }
    int top = STOPWATCH_A_SHORT_BODY_Y, hero_y = -1;
    int bottom = action[0] ? STOPWATCH_A_BODY_BOTTOM_ACTION : STOPWATCH_A_BODY_BOTTOM;
    /* Large type first, for a body without a hero whose every glyph it has;
     * then 32 px. Each row is fitted to the circle where it will stand. */
    EXT_RAM_BSS_ATTR static char body[MUSE_CAPTION_MAX];
    stopwatch_band_t band = { top, bottom, STOPWATCH_A_BIG_LINE_H, STOPWATCH_A_BIG_INK_TOP, STOPWATCH_A_BIG_INK_BOTTOM };
    s_measure = stopwatch_big_font();
    int rows = !hero && stopwatch_big_covers(sentence)
        ? muse_chat_round_text(sentence, &band, measure_glyph, body, sizeof(body)) : 0;
    if (hero) {
        s_measure = stopwatch_reply_font();
        for (int k = 1; !rows && (hero_y = stopwatch_hero_top(top, bottom, k)) >= 0; k++) {
            int y = hero_y + STOPWATCH_A_HERO_H + STOPWATCH_A_HERO_UNDER;
            band = (stopwatch_band_t){ y, y + k * STOPWATCH_TEXT_PITCH - STOPWATCH_LINE_SPACE,
                                       STOPWATCH_FONT_LINE_H, STOPWATCH_INK_TOP, STOPWATCH_INK_BOTTOM };
            rows = muse_chat_round_text(sentence, &band, measure_glyph, body, sizeof(body));
            if (rows != k) rows = 0;   /* fewer rows stand lower: they had their turn */
        }
    } else if (!rows) {
        band = (stopwatch_band_t){ top, bottom, STOPWATCH_FONT_LINE_H, STOPWATCH_INK_TOP, STOPWATCH_INK_BOTTOM };
        s_measure = stopwatch_reply_font();
        rows = muse_chat_round_text(sentence, &band, measure_glyph, body, sizeof(body));
    }
    if (!rows) return false;
    int hero_w = 0;
    if (hero) {
        lv_text_get_size(&hs, r.hero_value, &stopwatch_font_a_96, 0, 0,
                         STOPWATCH_SCREEN_PX, LV_TEXT_FLAG_EXPAND);
        if (r.hero_unit[0])
            lv_text_get_size(&us, r.hero_unit, &stopwatch_font_a_48, 0, 0,
                             STOPWATCH_SCREEN_PX, LV_TEXT_FLAG_EXPAND);
        hero_w = hs.x + (us.x ? STOPWATCH_A_HERO_GAP + us.x : 0);
        if (hero_w > STOPWATCH_A_HERO_MAX_W) return false;
    }
    lv_label_set_text(a->title, "回复");
    lv_obj_remove_flag(a->title, LV_OBJ_FLAG_HIDDEN);
    lv_obj_remove_flag(a->rule, LV_OBJ_FLAG_HIDDEN);
    if (hero) {
        int x = (STOPWATCH_SCREEN_PX - hero_w) / 2;
        lv_label_set_text(a->hero, r.hero_value);
        lv_obj_set_pos(a->hero, x, hero_y);
        lv_obj_set_size(a->hero, hs.x + 20, hs.y + STOPWATCH_LABEL_PAD_PX);
        lv_obj_remove_flag(a->hero, LV_OBJ_FLAG_HIDDEN);
        if (us.x) {
            lv_label_set_text(a->unit, r.hero_unit);
            lv_obj_set_pos(a->unit, x + hs.x + STOPWATCH_A_HERO_GAP, hero_y + STOPWATCH_A_UNIT_DY);
            lv_obj_set_size(a->unit, us.x + 20, us.y + STOPWATCH_LABEL_PAD_PX);
            lv_obj_remove_flag(a->unit, LV_OBJ_FLAG_HIDDEN);
        }
    }
    lv_obj_set_style_text_font(a->body, s_measure, 0);
    stopwatch_label_set_colored(a->body, body);
    lv_obj_set_pos(a->body, STOPWATCH_TEXT_X, stopwatch_band_top(&band, rows));
    lv_obj_set_size(a->body, STOPWATCH_TEXT_W, stopwatch_band_height(&band, rows) + STOPWATCH_LABEL_PAD_PX);
    lv_obj_remove_flag(a->body, LV_OBJ_FLAG_HIDDEN);
    if (action[0]) {
        lv_label_set_recolor(a->action, false);
        lv_label_set_text(a->action, action);
        lv_obj_remove_flag(a->action, LV_OBJ_FLAG_HIDDEN);
    }
    return true;
}

