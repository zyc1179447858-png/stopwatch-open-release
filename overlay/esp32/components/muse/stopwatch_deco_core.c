/* Local (1.2.28): see stopwatch_deco_core.h. */
#include "stopwatch_deco_core.h"
#include "stopwatch_user_config.h"

#include <math.h>
#include <stdio.h>
#include <string.h>

#define RAD(deg) ((deg) * 3.14159265f / 180)
#define CENTRE 233.0f

/* Signed distances, negative inside. */
static float disc(float x, float y, float cx, float cy, float r) { return hypotf(x - cx, y - cy) - r; }
static float bar(float x, float y, float x0, float x1, float r)   /* along x, round ends */
{
    float dx = x < x0 ? x0 - x : x > x1 ? x - x1 : 0;
    return hypotf(dx, y) - r;
}
static float oval(float x, float y, float cx, float cy, float rx, float ry)
{
    float k = hypotf((x - cx) / rx, (y - cy) / ry);
    return (k - 1) * (rx < ry ? rx : ry);
}

static float distance(sw_shape_t shape, float x, float y)
{
    float d;
    switch (shape) {
    case SW_SHAPE_SUN:
        d = disc(x, y, 0, 0, 5.6f);
        for (int i = 0; i < 8; i++) {
            float c = cosf(RAD(45.0f * i)), s = sinf(RAD(45.0f * i));
            d = fminf(d, bar(x * c + y * s, y * c - x * s, 9, 11.6f, 1.1f));
        }
        return d;
    case SW_SHAPE_MOON:
        return fmaxf(disc(x, y, 0, 0, 9), -disc(x, y, 4.6f, -3.6f, 8.2f));
    default:   /* the paw: one pad, four toes */
        d = oval(x, y, 0, 3.4f, 5.8f, 4.6f);
        d = fminf(d, oval(fabsf(x), y, 8, -2, 2.4f, 3));
        return fminf(d, oval(fabsf(x), y, 3, -6.4f, 2.4f, 3));
    }
}

void sw_shape_draw(sw_shape_t shape, float deg, float fx, float fy, uint8_t *a8)
{
    float c = cosf(RAD(deg)), s = sinf(RAD(deg)), mid = SW_SHAPE_PX / 2.0f;
    for (int j = 0; j < SW_SHAPE_PX; j++) {
        for (int i = 0; i < SW_SHAPE_PX; i++) {
            float x = i + 0.5f - mid - fx, y = j + 0.5f - mid - fy;
            float in = 0.5f - distance(shape, x * c + y * s, y * c - x * s);
            *a8++ = (uint8_t)(255 * (in < 0 ? 0 : in > 1 ? 1 : in) + 0.5f);
        }
    }
}

/* The halberd (fangtian huaji). x forward along the ring from the minute, y
 * outward, in pixels; both sides are the same, so one half is drawn and y folded. */
typedef struct { float x, y; } pt_t;
#define TIP_N 7
#define MOON_N 18
#define HALBERD_MAX 11.5f   /* nothing of it further than this from its line, its edge included */

static pt_t curve(pt_t a, pt_t b, pt_t c, float t)
{
    float u = 1 - t;
    return (pt_t){ u * u * a.x + 2 * u * t * b.x + t * t * c.x, u * u * a.y + 2 * u * t * b.y + t * t * c.y };
}

/* A stroke from a to b, r0 thick at a and r1 at b. */
static float stroke(float x, float y, pt_t a, pt_t b, float r0, float r1)
{
    float dx = b.x - a.x, dy = b.y - a.y, t = ((x - a.x) * dx + (y - a.y) * dy) / (dx * dx + dy * dy);
    t = t < 0 ? 0 : t > 1 ? 1 : t;
    return hypotf(x - a.x - t * dx, y - a.y - t * dy) - (r0 + (r1 - r0) * t);
}

static float polygon(float x, float y, const pt_t *p, int n)
{
    float best = 1e9f;
    bool in = false;
    for (int i = 0, j = n - 1; i < n; j = i++) {
        float d = stroke(x, y, p[j], p[i], 0, 0);
        if (d < best) best = d;
        if ((p[i].y > y) != (p[j].y > y) && x < (p[j].x - p[i].x) * (y - p[i].y) / (p[j].y - p[i].y) + p[i].x) in = !in;
    }
    return in ? -best : best;
}

/* The spear head, and the crescent blade beside it: horns out, back to the shaft. */
static void halberd_outline(pt_t tip[TIP_N], pt_t moon[MOON_N])
{
    static const pt_t head[TIP_N] = { { 9, -3 }, { 9, 1.6f }, { 13, 4.2f }, { 17, 3.6f }, { 27.5f, 0.3f }, { 27.5f, -0.3f }, { 17, -3 } };
    memcpy(tip, head, sizeof(head));
    for (int i = 0; i < MOON_N / 2; i++) {
        float u = i / (MOON_N / 2 - 1.0f);
        moon[i] = curve((pt_t){ 20, 9.6f }, (pt_t){ 8, 0.6f }, (pt_t){ -4, 9.6f }, u);
        moon[MOON_N - 1 - i] = curve((pt_t){ 20, 9.6f }, (pt_t){ 8, 7.4f }, (pt_t){ -4, 9.6f }, u);
    }
}

/* Blades, gilt shaft and fittings, red tassel: each its own distance. */
static void halberd(float x, float h, const pt_t *tip, const pt_t *moon, float d[3])
{
    d[0] = fminf(polygon(x, h, tip, TIP_N), polygon(x, h, moon, MOON_N));
    d[1] = fminf(stroke(x, h, (pt_t){ -27, 0 }, (pt_t){ 6, 0 }, 1.5f, 1.5f), stroke(x, h, (pt_t){ 5, 0 }, (pt_t){ 10, 0 }, 2.6f, 2.2f));
    d[1] = fminf(fminf(d[1], disc(x, h, -27, 0, 2.2f)), stroke(x, h, (pt_t){ 8, 0 }, (pt_t){ 8, 5.6f }, 1.3f, 1.3f));
    d[2] = fminf(stroke(x, h, (pt_t){ 2, 1 }, (pt_t){ -8, 5.4f }, 1.6f, 0.5f), stroke(x, h, (pt_t){ 2, 0 }, (pt_t){ -11, 2.6f }, 1.5f, 0.5f));
}

static float cover(float d) { return d < -0.5f ? 1 : d > 0.5f ? 0 : 0.5f - d; }

/* Light along the middle, darker to both edges. */
static void silver(float y, float rgb[3])
{
    static const struct { float y; uint8_t c[3]; } at[] = {
        { -9, { 112, 122, 136 } }, { -3, { 176, 184, 194 } }, { 1.5f, { 250, 252, 255 } },
        { 4, { 224, 229, 236 } }, { 9, { 150, 160, 174 } },
    };
    y = y < -9 ? -9 : y > 9 ? 9 : y;
    int i = 0;
    while (i < 3 && y > at[i + 1].y) i++;
    float t = (y - at[i].y) / (at[i + 1].y - at[i].y);
    for (int k = 0; k < 3; k++) rgb[k] = at[i].c[k] + (at[i + 1].c[k] - at[i].c[k]) * t;
}

void sw_halberd_draw(int minute, uint32_t *argb, int *x0, int *y0)
{
    static const float gold[3] = { 244, 186, 82 }, red[3] = { 226, 52, 40 };
    float t = RAD(minute * 6 - 90), c = cosf(t), s = sinf(t);
    *x0 = (int)lroundf(CENTRE + SW_HALBERD_R * c) - SW_HALBERD_PX / 2;
    *y0 = (int)lroundf(CENTRE + SW_HALBERD_R * s) - SW_HALBERD_PX / 2;
    pt_t tip[TIP_N], moon[MOON_N];
    halberd_outline(tip, moon);
    for (int j = 0; j < SW_HALBERD_PX; j++) {
        for (int i = 0; i < SW_HALBERD_PX; i++, argb++) {
            float px = *x0 + i + 0.5f - CENTRE, py = *y0 + j + 0.5f - CENTRE;
            float y = sqrtf(px * px + py * py) - SW_HALBERD_R;
            *argb = 0;
            if (fabsf(y) > HALBERD_MAX) continue;
            float x = SW_HALBERD_R * atan2f(py * c - px * s, px * c + py * s);
            if (x < -31 || x > 30) continue;
            float d[3], rgb[3] = { 0, 0, 0 }, steel[3];
            halberd(x, fabsf(y), tip, moon, d);
            float edge = cover(fminf(d[0], fminf(d[1], d[2])) - 1.3f);
            if (edge <= 0) continue;
            silver(y, steel);
            const float *const ink[3] = { red, steel, gold };   /* the shaft lies on top */
            const float on[3] = { cover(d[2]), cover(d[0]), cover(d[1]) };
            for (int k = 0; k < 3; k++)
                for (int l = 0; l < 3; l++) rgb[l] += (ink[k][l] - rgb[l]) * on[k];
            uint32_t v = (uint32_t)(255 * edge + 0.5f);
            for (int l = 0; l < 3; l++) {
                float q = rgb[l] / edge + 0.5f;
                v = v << 8 | (uint32_t)(q > 255 ? 255 : q);
            }
            *argb = v;
        }
    }
}

/* The fish bone: the hand of the faces that aren't Lü Bu's. x forward along the
 * ring from the minute, y outward; everything but the eye and the mouth is the same
 * on both sides. */
#define FIN_N 13
#define HEAD_N 23
#define FISH_MAX 11.0f

/* Halves that cross the middle line, so no seam shows there. */
static void fish_outline(pt_t head[HEAD_N], pt_t fin[FIN_N])
{
    int n = 0;
    for (int i = 0; i <= 12; i++) head[n++] = curve((pt_t){ 7, 8 }, (pt_t){ 17, 8.6f }, (pt_t){ 25, 0.6f }, i / 12.0f);
    head[n++] = (pt_t){ 25, -4 };
    head[n++] = (pt_t){ 9.25f, -4 };
    for (int i = 0; i < 8; i++) head[n++] = curve((pt_t){ 7, -8 }, (pt_t){ 11.5f, 0 }, (pt_t){ 7, 8 }, 0.5f + i / 16.0f);
    n = 0;
    for (int i = 0; i <= 5; i++) fin[n++] = curve((pt_t){ -18, 0 }, (pt_t){ -21, 2 }, (pt_t){ -28.5f, 8.6f }, i / 5.0f);
    for (int i = 1; i <= 5; i++) fin[n++] = curve((pt_t){ -28.5f, 8.6f }, (pt_t){ -25.4f, 3 }, (pt_t){ -24, 0 }, i / 5.0f);
    fin[n++] = (pt_t){ -24, -3 };
    fin[n++] = (pt_t){ -18, -3 };
}

static float fish(float x, float y, const pt_t *head, const pt_t *fin)
{
    static const float rib[] = { 8.6f, 8, 6.8f, 5.3f, 3.7f };
    float h = fabsf(y), d = stroke(x, h, (pt_t){ 9, 0 }, (pt_t){ -20, 0 }, 1.5f, 1);
    if (x > 4) d = fminf(d, polygon(x, h, head, HEAD_N));
    if (x < -15) d = fminf(d, polygon(x, h, fin, FIN_N));
    for (int i = 0; i < 5; i++) {
        float at = 3.4f - 4.5f * i;
        if (x > at + 4 || x < at - 8) continue;
        pt_t a = { at, 0 }, b = { at + 0.3f, rib[i] * 0.62f }, c = { at - 3.4f, rib[i] }, p = a;
        for (int k = 1; k <= 5; k++) {
            pt_t q = curve(a, b, c, k / 5.0f);
            d = fminf(d, stroke(x, h, p, q, 1.25f - 0.11f * (k - 1), 1.25f - 0.11f * k));
            p = q;
        }
    }
    return d;
}

/* Its eye, looking out, and its mouth: both cut out of the head. */
static float features(float x, float y)
{
    float d = disc(x, y, 15.4f, 2.6f, 2.1f);
    pt_t p = { 26, -1.5f };
    for (int k = 1; k <= 4; k++) {
        pt_t q = curve((pt_t){ 26, -1.5f }, (pt_t){ 21.5f, -1.6f }, (pt_t){ 19, -3.6f }, k / 4.0f);
        d = fminf(d, stroke(x, y, p, q, 0.65f, 0.65f));
        p = q;
    }
    return d;
}

void sw_fish_draw(int minute, uint32_t *argb, int *x0, int *y0)
{
    float t = RAD(minute * 6 - 90), c = cosf(t), s = sinf(t);
    *x0 = (int)lroundf(CENTRE + SW_HALBERD_R * c) - SW_HALBERD_PX / 2;
    *y0 = (int)lroundf(CENTRE + SW_HALBERD_R * s) - SW_HALBERD_PX / 2;
    pt_t head[HEAD_N], fin[FIN_N];
    fish_outline(head, fin);
    for (int j = 0; j < SW_HALBERD_PX; j++) {
        for (int i = 0; i < SW_HALBERD_PX; i++, argb++) {
            float px = *x0 + i + 0.5f - CENTRE, py = *y0 + j + 0.5f - CENTRE;
            float y = sqrtf(px * px + py * py) - SW_HALBERD_R;
            *argb = 0;
            if (fabsf(y) > FISH_MAX) continue;
            float x = SW_HALBERD_R * atan2f(py * c - px * s, px * c + py * s);
            if (x < -31 || x > 28) continue;
            float d = fish(x, y, head, fin), edge = cover(d - 1.5f), rgb[3];
            if (edge <= 0) continue;
            float lit = cover(fmaxf(d, -features(x, y))) / edge;
            silver(y, rgb);
            *argb = (uint32_t)(255 * edge + 0.5f) << 24 | (uint32_t)(rgb[0] * lit + 0.5f) << 16 |
                    (uint32_t)(rgb[1] * lit + 0.5f) << 8 | (uint32_t)(rgb[2] * lit + 0.5f);
        }
    }
}

int sw_ring_end(int minute)
{
    return minute < 2 ? 0 : minute * 6 - 8;
}

/* Mid-month sunrise and sunset by the local clock (stopwatch_user_config.h). */
static short s_sun[12][2] = { SW_USER_SUN };

void sw_sun_set(const short sun[12][2]) { memcpy(s_sun, sun, sizeof(s_sun)); }

bool sw_is_day(int month, int minutes)
{
    const short *day = s_sun[month >= 1 && month <= 12 ? month - 1 : 2];
    return minutes >= day[0] && minutes < day[1];
}

void sw_date_text(int month, int mday, int wday, char *out, size_t cap)
{
    static const char *const day[] = { "日", "一", "二", "三", "四", "五", "六" };
    if (!cap) return;
    out[0] = '\0';
    if (month < 1 || month > 12 || mday < 1 || mday > 31 || wday < 0 || wday > 6) return;
    snprintf(out, cap, "%d月%d日 周%s", month, mday, day[wday]);
}
