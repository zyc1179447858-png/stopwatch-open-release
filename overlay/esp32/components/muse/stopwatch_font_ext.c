/* Local (1.2.26): see stopwatch_font_ext.h and stopwatch_swgf.h. The pack is
 * mapped once at boot and read as memory from then on. Never through
 * esp_partition_read() when a glyph is asked for: muse_voice measures captions
 * on a PSRAM stack, and a flash read from such a task aborts
 * (esp_task_stack_is_sane_cache_disabled()). */
#include "stopwatch_font_ext.h"

#include <string.h>

#include "esp_log.h"
#include "esp_partition.h"
#include "stopwatch_swgf.h"
#include "stopwatch_text_layout.h"

/* After the idle face pack, which starts the same raw partition. */
#define EXT_PARTITION "files"
#define EXT_OFFSET 0x40000

static const char *TAG = "sw_font";
static const uint8_t *s_pack;   /* s_bytes of it */
static const swgf_rec_t *s_index;
static int s_count;
static uint32_t s_bytes;

static bool pack_read(void *ctx, uint32_t off, void *dst, uint32_t len)
{
    (void)ctx;
    if (!s_pack || off > s_bytes || len > s_bytes - off) return false;
    memcpy(dst, s_pack + off, len);
    return true;
}

static bool get_dsc(const lv_font_t *font, lv_font_glyph_dsc_t *out, uint32_t letter, uint32_t next)
{
    (void)font;
    (void)next;
    const swgf_rec_t *g = swgf_find(s_index, s_count, letter);
    if (!g) return false;
    out->adv_w = g->adv;
    out->box_w = g->w;
    out->box_h = g->h;
    out->ofs_x = g->x;
    out->ofs_y = g->y;
    out->stride = 0;
    out->format = LV_FONT_GLYPH_FORMAT_A4;
    out->is_placeholder = false;
    out->gid.index = (uint32_t)(g - s_index) + 1;
    return true;
}

static const void *get_bitmap(lv_font_glyph_dsc_t *dsc, lv_draw_buf_t *buf)
{
    uint32_t i = dsc->gid.index;
    if (!i || i > (uint32_t)s_count || !buf || dsc->req_raw_bitmap) return NULL;
    const swgf_rec_t *g = &s_index[i - 1];
    if (!swgf_draw(g, pack_read, NULL, s_bytes, buf->data, lv_draw_buf_width_to_stride(g->w, LV_COLOR_FORMAT_A8)))
        return NULL;
    lv_draw_buf_flush_cache(buf, NULL);
    return buf;
}

void stopwatch_font_ext_init(void)
{
    if (s_pack) return;
    uint8_t h[SWGF_HDR];
    uint32_t bytes = 0;
    const void *at = NULL;
    esp_partition_mmap_handle_t map = 0;
    const esp_partition_t *part = esp_partition_find_first(ESP_PARTITION_TYPE_DATA, ESP_PARTITION_SUBTYPE_ANY, EXT_PARTITION);
    int n = part && part->size > EXT_OFFSET && esp_partition_read(part, EXT_OFFSET, h, sizeof(h)) == ESP_OK
        ? swgf_count(h, part->size - EXT_OFFSET, &bytes) : 0;
    if (n && esp_partition_mmap(part, EXT_OFFSET, bytes, ESP_PARTITION_MMAP_DATA, &at, &map) != ESP_OK) n = 0;
    const swgf_rec_t *index = at ? (const swgf_rec_t *)((const uint8_t *)at + SWGF_HDR) : NULL;
    if (!n || !index || !swgf_index_ok(index, n, bytes)) {
        if (at) esp_partition_munmap(map);
        ESP_LOGW(TAG, "no glyph pack: rare characters use the 16 px font");
        return;
    }
    s_index = index;
    s_bytes = bytes;
    s_count = n;
    s_pack = at;   /* mapped for good */
    ESP_LOGI(TAG, "%d more glyphs", n);
}

lv_font_t stopwatch_font_rare = {
    .get_glyph_dsc = get_dsc,
    .get_glyph_bitmap = get_bitmap,
    .line_height = STOPWATCH_FONT_LINE_H,
    .base_line = STOPWATCH_FONT_BASE_LINE,
};

const lv_font_t *stopwatch_font_ext(const lv_font_t *next)
{
    static lv_font_t font;
    if (!font.get_glyph_dsc) {
        font.get_glyph_dsc = get_dsc;
        font.get_glyph_bitmap = get_bitmap;
        font.line_height = STOPWATCH_FONT_LINE_H;
        font.base_line = STOPWATCH_FONT_BASE_LINE;
        font.fallback = next;
    }
    return &font;
}
