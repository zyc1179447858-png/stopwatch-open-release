/* Local (1.2.26): see stopwatch_idle_core.h. */
#include "stopwatch_idle_core.h"
#include "stopwatch_face_patterns.h"   /* (1.2.37) */

#include <string.h>
#include <strings.h>

static uint16_t u16(const uint8_t *p) { return (uint16_t)(p[0] | p[1] << 8); }
static uint32_t u32(const uint8_t *p) { return u16(p) | (uint32_t)u16(p + 2) << 16; }

/* A reel's frame i: where its zlib stream is. False: outside the pack. */
static bool reel_entry(const sw_facepack_io_t *io, uint32_t index, uint32_t i, uint32_t size, uint32_t *off, uint32_t *z)
{
    uint8_t e[8];
    if (!io->read(io->ctx, index + i * sizeof(e), e, sizeof(e))) return false;
    *off = u32(e);
    *z = u32(e + 4);
    return *off >= SW_FACEPACK_REEL_HDR && *off <= size && *z && *z <= size - *off && *z <= SW_FACEPACK_BASE_RAW;
}

/* The face laid over frame i in a state; *z 0: none. */
static bool reel_face(const sw_facepack_io_t *io, uint32_t index, uint32_t count, int state, uint32_t i, uint32_t size,
                      uint32_t *off, uint32_t *z, sw_rect_t *r)
{
    uint8_t e[16];
    if (!io->read(io->ctx, index + count * 8 + ((uint32_t)state * count + i) * sizeof(e), e, sizeof(e))) return false;
    *off = u32(e);
    *z = u32(e + 4);
    *r = (sw_rect_t){ u16(e + 8), u16(e + 10), u16(e + 12), u16(e + 14) };
    return !*z || (*off >= SW_FACEPACK_REEL_HDR && *off <= size && *z <= size - *off && *z <= SW_FACEPACK_BASE_RAW &&
                   r->w && r->h && r->x + r->w <= SW_FACEPACK_PX && r->y + r->h <= SW_FACEPACK_PX);
}

/* h: the header, its magic and sizes already checked. */
static bool reel_ok(const uint8_t *h, uint32_t size)
{
    uint32_t count = u32(h + 12), index = u32(h + 16);
    return count && count <= SW_FACEPACK_REEL_MAX && index >= SW_FACEPACK_REEL_HDR && index <= size && count * SW_FACEPACK_REEL_ROW <= size - index;
}

static bool reel_open(sw_facepack_t *b, const uint8_t *h, uint32_t size)
{
    uint8_t ms[2 * SW_FACEPACK_STATES];
    uint32_t count = u32(h + 12), index = u32(h + 16), off, z;
    if (!reel_ok(h, size) || !b->io.read(b->io.ctx, SW_FACEPACK_HDR, ms, sizeof(ms))) return false;
    for (uint32_t i = 0; i < count; i++) {
        sw_rect_t r;
        if (!reel_entry(&b->io, index, i, size, &off, &z)) return false;
        for (int s = 0; s < SW_FACEPACK_STATES; s++) if (!reel_face(&b->io, index, count, s, i, size, &off, &z, &r)) return false;
    }
    for (int s = 0; s < SW_FACEPACK_STATES; s++) b->reel_ms[s] = u16(ms + 2 * s);
    b->reel = (uint16_t)count;
    b->reel_index = index;
    b->usable = true;
    return true;
}

bool sw_facepack_open(sw_facepack_t *b, const sw_facepack_io_t *io, uint32_t size)
{
    memset(b, 0, sizeof(*b));
    b->io = *io;
    b->state = b->frame = -1;
    uint8_t h[SW_FACEPACK_HDR];
    if (size < sizeof(h) || !io->read(io->ctx, 0, h, sizeof(h))) return false;
    uint32_t count = u32(h + 12), index = u32(h + 16);
    if (memcmp(h, "BANI", 4)) return false;
    if (u16(h + 4) == 2) return u16(h + 6) == SW_FACEPACK_PX && u16(h + 8) == SW_FACEPACK_PX &&
                                u16(h + 10) == SW_FACEPACK_STATES && reel_open(b, h, size);
    if (u16(h + 4) != 1 || u16(h + 6) != SW_FACEPACK_PX ||
        u16(h + 8) != SW_FACEPACK_PX || u16(h + 10) != SW_FACEPACK_STATES ||
        !count || count > SW_FACEPACK_STATES * SW_FACEPACK_FRAMES ||
        index < SW_FACEPACK_HDR || index > size || count * SW_FACEPACK_IDX > size - index) return false;
    uint32_t biggest = 0;
    for (uint32_t i = 0; i < count; i++) {
        uint8_t e[SW_FACEPACK_IDX], r[SW_FACEPACK_REC];
        if (!io->read(io->ctx, index + i * SW_FACEPACK_IDX, e, sizeof(e))) return false;
        uint32_t state = e[0], kind = e[1], frame = u16(e + 2), off = u32(e + 4), bytes = u32(e + 8);
        if (state >= SW_FACEPACK_STATES || frame >= SW_FACEPACK_FRAMES || kind != (frame ? 1u : 0u) ||
            b->rec[state][frame].present || off < SW_FACEPACK_HDR || off > size ||
            bytes <= SW_FACEPACK_REC || bytes > size - off) return false;
        if (!io->read(io->ctx, off, r, sizeof(r))) return false;
        sw_rect_t q = { u16(r), u16(r + 2), u16(r + 4), u16(r + 6) };
        uint32_t raw = u32(r + 8), z = u32(r + 12);
        if (!q.w || !q.h || q.x + q.w > SW_FACEPACK_PX || q.y + q.h > SW_FACEPACK_PX ||
            raw != (uint32_t)q.w * q.h * 2 || z != bytes - SW_FACEPACK_REC || z > SW_FACEPACK_BASE_RAW ||
            (!frame && raw != SW_FACEPACK_BASE_RAW)) return false;
        b->rec[state][frame] = (sw_facepack_rec_t){ off + SW_FACEPACK_REC, z, q, true };
        if (frame && raw > biggest) biggest = raw;
    }
    for (int s = 0; s < SW_FACEPACK_STATES; s++) if (!b->rec[s][0].present) return false;
    b->under_bytes = biggest;
    b->usable = true;
    return true;
}

/* toward: canvas -> buf (false) or buf -> canvas (true). */
static void move_rect(uint16_t *canvas, uint16_t *buf, sw_rect_t r, bool toward)
{
    for (int y = 0; y < r.h; y++) {
        uint16_t *c = canvas + (size_t)(r.y + y) * SW_FACEPACK_PX + r.x, *o = buf + (size_t)y * r.w;
        memcpy(toward ? c : o, toward ? o : c, (size_t)r.w * 2);
    }
}

static sw_show_t unpack(sw_facepack_t *b, const sw_facepack_rec_t *rec, void *dst)
{
    uint8_t *z = b->io.alloc(rec->zlib);
    if (!z) return SW_SHOW_NOMEM;
    bool ok = b->io.read(b->io.ctx, rec->data, z, rec->zlib) &&
              b->io.inflate(z, rec->zlib, dst, (uint32_t)rec->r.w * rec->r.h * 2);
    b->io.release(z);
    return ok ? SW_SHOW_DREW : SW_SHOW_BAD;
}

static void join(sw_rect_t *a, sw_rect_t b)
{
    if (!a->w) { *a = b; return; }
    int x2 = a->x + a->w, y2 = a->y + a->h;
    if (b.x + b.w > x2) x2 = b.x + b.w;
    if (b.y + b.h > y2) y2 = b.y + b.h;
    if (b.x < a->x) a->x = b.x;
    if (b.y < a->y) a->y = b.y;
    a->w = (uint16_t)(x2 - a->x); a->h = (uint16_t)(y2 - a->y);
}

/* The whole picture every time, and no room of its own: the colour numbers are
 * unpacked into the canvas's second half, then turned into colours from its
 * start. What is written never passes what is still to be read (2i <= n + i). */
static sw_show_t reel_show(sw_facepack_t *b, int state, int frame, sw_rect_t *dirty)
{
    const uint32_t n = (uint32_t)SW_FACEPACK_PX * SW_FACEPACK_PX;
    uint32_t off, zlen;
    if (frame < 0 || frame >= b->reel) frame = 0;
    if (state == b->state && frame == b->frame) return SW_SHOW_SAME;
    uint32_t foff, fz;
    sw_rect_t r;
    if (!reel_entry(&b->io, b->reel_index, (uint32_t)frame, UINT32_MAX, &off, &zlen) ||
        !reel_face(&b->io, b->reel_index, b->reel, state, (uint32_t)frame, UINT32_MAX, &foff, &fz, &r)) return SW_SHOW_BAD;
    const uint32_t area = fz ? (uint32_t)r.w * r.h : 0, most = fz > zlen ? fz : zlen;
    uint8_t *z = b->io.alloc(SW_FACEPACK_COLOURS + most + area);   /* colours, what is packed, the face unpacked */
    if (!z) return SW_SHOW_NOMEM;
    uint8_t *num = (uint8_t *)b->canvas + n;
    b->state = b->frame = -1;   /* until the whole picture is in */
    bool ok = b->io.read(b->io.ctx, SW_FACEPACK_HDR + 2 * SW_FACEPACK_STATES + (uint32_t)state * SW_FACEPACK_COLOURS, z, SW_FACEPACK_COLOURS) &&
              b->io.read(b->io.ctx, off, z + SW_FACEPACK_COLOURS, zlen) &&
              b->io.inflate(z + SW_FACEPACK_COLOURS, zlen, num, n);
    if (ok) {
        uint16_t colour[SW_FACEPACK_COLOURS / 2];
        for (int i = 0; i < SW_FACEPACK_COLOURS / 2; i++) colour[i] = u16(z + 2 * i);
        for (uint32_t i = 0; i < n; i++) b->canvas[i] = colour[num[i]];
    }
    if (ok && fz) {
        uint8_t *face = z + SW_FACEPACK_COLOURS + most;
        ok = b->io.read(b->io.ctx, SW_FACEPACK_HDR + 2 * SW_FACEPACK_STATES + (uint32_t)(SW_FACEPACK_STATES + state) * SW_FACEPACK_COLOURS, z, SW_FACEPACK_COLOURS) &&
             b->io.read(b->io.ctx, foff, z + SW_FACEPACK_COLOURS, fz) &&
             b->io.inflate(z + SW_FACEPACK_COLOURS, fz, face, area);
        for (uint32_t y = 0; ok && y < r.h; y++) {
            uint16_t *to = b->canvas + (size_t)(r.y + y) * SW_FACEPACK_PX + r.x;
            for (uint32_t x = 0; x < r.w; x++, face++) if (*face != 255) to[x] = u16(z + 2 * *face);
        }
    }
    if (ok) {
        b->state = state;
        b->frame = frame;
        *dirty = (sw_rect_t){ 0, 0, SW_FACEPACK_PX, SW_FACEPACK_PX };
    }
    b->io.release(z);
    return ok ? SW_SHOW_DREW : SW_SHOW_BAD;
}

sw_show_t sw_facepack_show(sw_facepack_t *b, int state, int frame, sw_rect_t *dirty)
{
    *dirty = (sw_rect_t){ 0 };
    if (!b->usable || state < 0 || state >= SW_FACEPACK_STATES) return SW_SHOW_BAD;
    if (!b->canvas) b->canvas = b->io.alloc(SW_FACEPACK_BASE_RAW);
    if (!b->under && b->under_bytes) b->under = b->io.alloc(b->under_bytes);
    if (!b->canvas || (b->under_bytes && !b->under)) return SW_SHOW_NOMEM;
    if (b->reel) return reel_show(b, state, frame, dirty);
    if (frame < 0 || frame >= SW_FACEPACK_FRAMES || !b->rec[state][frame].present) frame = 0;
    if (state == b->state && frame == b->frame) return SW_SHOW_SAME;
    if (state != b->state) {
        b->state = b->frame = -1;   /* until the whole picture is in */
        b->covered = (sw_rect_t){ 0 };
        sw_show_t got = unpack(b, &b->rec[state][0], b->canvas);
        if (got != SW_SHOW_DREW) return got;
        b->state = state;
        b->frame = 0;
        *dirty = b->rec[state][0].r;
        if (!frame) return SW_SHOW_DREW;
    }
    uint16_t *px = NULL;
    const sw_facepack_rec_t *rec = &b->rec[state][frame];
    if (frame) {   /* unpacked before the picture is touched: a failure leaves it whole */
        px = b->io.alloc((size_t)rec->r.w * rec->r.h * 2);
        sw_show_t got = px ? unpack(b, rec, px) : SW_SHOW_NOMEM;
        if (got != SW_SHOW_DREW) {
            if (px) b->io.release(px);
            return got;
        }
    }
    if (b->covered.w) {
        move_rect(b->canvas, b->under, b->covered, true);
        join(dirty, b->covered);
        b->covered = (sw_rect_t){ 0 };
    }
    if (frame) {
        move_rect(b->canvas, b->under, rec->r, false);
        move_rect(b->canvas, px, rec->r, true);
        b->io.release(px);
        b->covered = rec->r;
        join(dirty, rec->r);
    }
    b->frame = frame;
    return SW_SHOW_DREW;
}

typedef struct { uint8_t frame; uint16_t ms; } step_t;
int sw_facepack_frame_at(int state, int64_t ms)
{
    static const step_t idle[] = { {0, 2400}, {1, 100}, {0, 1800}, {2, 180} };
    static const step_t listening[] = { {0, 1300}, {1, 240} };
    static const step_t thinking[] = { {0, 650}, {1, 110}, {2, 135}, {1, 110}, {2, 135} };
    static const step_t happy[] = { {0, 380}, {1, 170}, {0, 0} };   /* 0 ms: stays */
    const step_t *s; int n;
    switch (state) {
    case SW_FACEPACK_IDLE: s = idle; n = 4; break;
    case SW_FACEPACK_LISTENING: s = listening; n = 2; break;
    case SW_FACEPACK_THINKING: s = thinking; n = 5; break;
    case SW_FACEPACK_HAPPY: s = happy; n = 3; break;
    default: return 0;
    }
    int64_t total = 0;
    for (int i = 0; i < n; i++) total += s[i].ms;
    if (ms < 0) ms = 0;
    if (s[n - 1].ms) ms %= total;
    for (int i = 0; i < n; i++) {
        if (!s[i].ms || ms < s[i].ms) return s[i].frame;
        ms -= s[i].ms;
    }
    return 0;
}

int sw_facepack_frame(const sw_facepack_t *b, int state, int64_t ms)
{
    if (!b->reel) return sw_facepack_frame_at(state, ms);
    if (state < 0 || state >= SW_FACEPACK_STATES || !b->reel_ms[state] || ms < 0) return 0;
    return (int)(ms / b->reel_ms[state] % b->reel);
}

int sw_facepack_pick(sw_act_t act, bool busy, bool sad, bool happy, int hour)
{
    switch (act) {
    case SW_ACT_LISTENING: return SW_FACEPACK_LISTENING;
    case SW_ACT_THINKING: return SW_FACEPACK_THINKING;
    case SW_ACT_ERROR: return SW_FACEPACK_ERROR;
    case SW_ACT_OFF: return SW_FACEPACK_SLEEP;
    default: break;
    }
    if (sad) return SW_FACEPACK_ERROR;
    if (happy) return SW_FACEPACK_HAPPY;
    if (busy) return SW_FACEPACK_THINKING;
    if (hour >= 23 || (hour >= 0 && hour < 6)) return SW_FACEPACK_SLEEP;
    return SW_FACEPACK_IDLE;
}

const char *sw_idle_zh(const char *en, bool *bad)
{
    static const struct { const char *en, *zh; bool bad; } t[] = {
        /* connection and state */
        { "Ready", "已连接", false }, { "Waking up", "正在启动", false },
        { "Wi-Fi off", "无线已关", false }, { "Set up Wi-Fi", "请设置无线", false },
        { "No Wi-Fi", "无网络", false }, { "Reconnecting", "重新连接中", false },
        { "Connecting", "连接中", false }, { "Can't reach Muse", "连不上 Muse", true },
        { "Error", "出错了", true }, { "Goodbye", "再见", false }, { "Goodbye!", "再见", false },
        { "Working", "处理中", false }, { "Needs approval", "等你确认", false },
        { "Out of credits", "额度用完了", true },
        /* lights (stopwatch_ha.c) */
        { "Lights on", "灯已开", false }, { "Lights off", "灯已关", false },
        { "Night light on", "夜灯已开", false }, { "Night light off", "夜灯已关", false },
        { "Lights mixed", "部分灯开着", false }, { "Night light mixed", "夜灯部分开着", false },
        { "Lights ?", "灯的状态不明", true }, { "Lights busy", "灯正在切换", false },
        { "Lights failed", "灯没切换成", true }, { "Lights dry-run", "灯在演练模式", false },
        { "Lights not set up", "灯还没设置", false }, { "No device key", "灯还没设置", false },
        { "Lights gateway silent", "网关没回应", true },
        { "Not home", "不在家里网络", false }, { "No clock yet", "时间还没同步", false },
        /* (1.2.37) left double tap / long press */
        { "Main light on", "主灯已开", false }, { "Main light already on", "主灯已经开着", false },
        { "Both groups on", "主灯和副灯已开", false },
        { "Away: off only", "离家模式只关不开", false },
        { "Guarded light stays off", "受保护的灯不开", false },
        { "Night: night light only", "夜间只动夜灯", false },
        { "Lights gesture not set up", "双击长按还没接", false },
        /* (1.2.37) a reply's picture */
        { "Photo on phone", "图片请看手机", false }, { "Photo shown", "图片已显示", false },
        { "Photo failed", "图片没取到", true },
        { "Locked", "已锁定", false },
        { "Asking Muse", "正在请 Muse 关灯", false }, { "Asked Muse: lights off", "已请 Muse 关灯", false },
        { "Couldn't ask Muse", "没发出去，没关灯", true },
        /* voice notes */
        { "Hold to talk", "按住说话", false }, { "Record a longer note", "说长一点", false },
        { "Didn't catch that", "没听清，再说一次", true },
        { "Not written down, not sent", "没转成，没发送", true },
        { "Not sent, unlock first", "没发送，先输密码", true },
        /* (1.2.39) the quota page's microphone (stopwatch_mac_core.c) */
        { "Sent to Claude", "已发给 Claude", false }, { "Sent to Codex", "已发给 Codex", false },
        { "Sent to Duet", "已发给 Duet", false }, { "Sent to Muse on Mac", "已发给电脑 Muse", false },
        { "Sent on your Mac", "已在电脑上发出", false }, { "Typed on Mac, not sent", "字已贴上，没发送", false },
        { "Mac is locked, not sent", "电脑锁着，没发送", true }, { "Mac needs permission", "电脑还没给权限", true },
        { "Mac refused, not sent", "电脑没收，没发送", true }, { "Mac not found, not sent", "没找到电脑没发送", true },
        { "Mac didn't answer, check it", "电脑没回话请看看", true }, { "Mac not set up", "还没和电脑配对", false },
        { "Speech key refused", "听写钥匙失效", true }, { "Speech credit used up", "听写额度用完", true },
        { "Microphone error, try again", "麦克风出错", true },
        { "Audio didn't start", "声音没启动", true },
        { "Set up Muse first", "请先设置 Muse", true }, { "Muse not set up", "请先设置 Muse", true },
        { "Lost connection to Muse", "和 Muse 断开了", true },
        { "No reply from Muse", "Muse 没有回复", true },
        { "Muse stopped listening", "Muse 停止接听", true },
        { "Muse couldn't listen", "Muse 没法接听", true },
        { "Muse didn't take it", "Muse 没有接收", true },
        /* the wearer's own AI (stopwatch_ai_core.c) */
        { "Computer not set up", "还没接好电脑", true }, { "Computer didn't answer", "电脑没回应", true },
        { "Computer refused", "电脑不认这块表", true }, { "Computer is offline", "电脑没连上网", true },
        { "No AI on the computer", "电脑上没设 AI", true }, { "AI credit used up", "AI 没余额了", true },
        { "AI key refused", "AI 钥匙不对", true }, { "AI is busy, try later", "AI 在忙，等会儿", true },
        { "AI model not available", "AI 模型用不了", true }, { "AI won't answer that", "AI 不回答这个", true },
        { "AI didn't answer", "AI 没有回应", true }, { "AI failed", "AI 出错了", true },
        { "Not with your own AI", "自己的 AI 用不了", false },
        { "Interrupted", "被打断了", false }, { "Cancelled", "已取消", false },
        { "Settings changed", "设置已更改", false }, { "Out of memory", "内存不够", true },
        { "Couldn't save the note", "录音没存下", true }, { "Couldn't record", "没法录音", true },
        { "Saved, will try again", "已存，稍后重发", false },
        { "Saved, sends when online", "已存，联网后发", false },
        { "Sending saved note", "正在补发", false }, { "Saved note sent", "已补发", false },
        { "Saved note: will try again", "稍后再补发", false },
        { "Couldn't send a saved note", "补发失败", true },
        { "Notes still waiting to send", "还有录音待发", false },
        { "May have sent - see Muse app", "可能已发出", false },
        { "Reply too long", "回复太长", true },
        { "Reply too long: see Muse app", "回复太长", true },
        { "Reply buffer limit - try again", "内存不够，再试", true },
        { "Muse reply access denied (403)", "没有权限 403", true },
        { "Muse reply auth required (401)", "需要登录 401", true },
        { "Can't subscribe to Muse", "收不到回复", true }, { "Can't keep up", "处理不过来", true },
        /* calls */
        { "Call ended", "通话结束", false }, { "Call failed", "通话出错", true },
        { "Muse ended the call", "Muse 挂断了", false },
        { "Muse didn't take the call", "Muse 没接通话", true }, { "Muse didn't answer", "Muse 没有接听", true },
        { "Call ended: all quiet", "太久没说话已挂断", false }, { "Call time limit", "通话到时长上限", false },
        { "Call full, call again", "通话已满，请再拨", true },
        { "Input lost, press again", "请再按一次", false }, { "Hanging up...", "正在挂断", false },
        /* device */
        { "Speaker on", "声音已开", false }, { "Speaker off", "已静音", false },
        { "Hold to mute", "长按静音", false }, { "Hold to unmute", "长按开声音", false },
        { "Hold to power off", "长按关机", false }, { "Couldn't power off", "没法关机", true },
        { "Unplug first", "请先拔充电线", false }, { "Restarting...", "正在重启", false },
        { "Phone setup on", "手机设置已开", false }, { "Phone setup off", "手机设置已关", false },
        { "Saved for your phone", "已存到手机", false },
        /* a turn or call under way, before there are words to show */
        { "Sending voice note", "正在发送", false }, { "Note sent, waiting for Muse", "已送到，等回复", false },
        { "Delivered, Muse is busy", "已送到，Muse 在忙", false },
        { "No words, sent the recording", "已发录音，等出字", false },
        { "Muse has an answer", "有回复了", false }, { "Recording...", "正在听", false },
        { "Recording for later", "正在录音", false },
        { "Connecting to Muse...", "正在接通", false }, { "In a call, press to hang up", "通话中，按键挂断", false },
        { "One moment...", "稍等", false },
        { "Still thinking", "还在想，好了叫你", false },
        { "Not now", "稍后再说", false }, { "No reply yet", "还没有回复", false },
    };
    *bad = false;
    if (!en) return "";
    for (size_t i = 0; i < sizeof(t) / sizeof(t[0]); i++)
        if (!strcasecmp(en, t[i].en)) { *bad = t[i].bad; return t[i].zh; }
    const char *code = strstr(en, " (");   /* "... (503)": the same words without it */
    for (size_t i = 0; code && en[strlen(en) - 1] == ')' && i < sizeof(t) / sizeof(t[0]); i++)
        if (strlen(t[i].en) == (size_t)(code - en) && !strncasecmp(en, t[i].en, code - en)) { *bad = t[i].bad; return t[i].zh; }
    return en;
}

/* ---- (1.2.37) More than one pattern: stopwatch_face_patterns.h ---- */

static bool at_read(void *ctx, uint32_t off, void *dst, uint32_t len)
{
    sw_face_at_t *a = ctx;
    return off <= UINT32_MAX - a->base && a->under.read(a->under.ctx, a->base + off, dst, len);
}

void sw_face_io(sw_face_at_t *at, const sw_facepack_io_t *under, uint32_t base, sw_facepack_io_t *out)
{
    at->under = *under;
    at->base = base;
    *out = *under;
    out->read = at_read;
    out->ctx = at;
}

uint32_t sw_facepack_pack_end(const sw_facepack_io_t *io, uint32_t size)
{
    uint8_t h[SW_FACEPACK_HDR];
    if (size < sizeof(h) || !io->read(io->ctx, 0, h, sizeof(h)) || memcmp(h, "BANI", 4)) return 0;
    uint32_t count = u32(h + 12), index = u32(h + 16);
    if (u16(h + 4) == 2) {
        if (!reel_ok(h, size)) return 0;
        uint32_t end = index + count * SW_FACEPACK_REEL_ROW, off, z;
        sw_rect_t r;
        for (uint32_t i = 0; i < count; i++) {
            if (!reel_entry(io, index, i, size, &off, &z)) return 0;
            if (off + z > end) end = off + z;
            for (int s = 0; s < SW_FACEPACK_STATES; s++) {
                if (!reel_face(io, index, count, s, i, size, &off, &z, &r)) return 0;
                if (z && off + z > end) end = off + z;
            }
        }
        return end;
    }
    if (!count || count > SW_FACEPACK_STATES * SW_FACEPACK_FRAMES || index < SW_FACEPACK_HDR || index > size ||
        count * SW_FACEPACK_IDX > size - index) return 0;
    uint32_t end = index + count * SW_FACEPACK_IDX;
    for (uint32_t i = 0; i < count; i++) {
        uint8_t e[SW_FACEPACK_IDX];
        if (!io->read(io->ctx, index + i * SW_FACEPACK_IDX, e, sizeof(e))) return 0;
        uint32_t off = u32(e + 4), bytes = u32(e + 8);
        if (off > size || bytes > size - off) return 0;
        if (off + bytes > end) end = off + bytes;
    }
    return end;
}

int sw_face_discover(const sw_facepack_io_t *io, uint32_t size, sw_facepack_t *probe, uint32_t bases[SW_FACE_MAX])
{
    int n = 0;
    uint32_t base = 0;
    while (n < SW_FACE_MAX && base < size) {
        sw_face_at_t at;
        sw_facepack_io_t here;
        sw_face_io(&at, io, base, &here);
        if (!sw_facepack_open(probe, &here, size - base)) break;
        bases[n++] = base;
        uint32_t end = sw_facepack_pack_end(&here, size - base);
        if (!end || end > size - base) break;
        uint32_t next = sw_face_align(base + end);
        if (next <= base) break;   /* never round back */
        base = next;
    }
    memset(probe, 0, sizeof(*probe));   /* it held only what open() read: no buffers */
    return n;
}

bool sw_facepack_reopen(sw_facepack_t *b, const sw_facepack_io_t *io, uint32_t size)
{
    __typeof__(b->canvas) canvas = b->canvas;
    __typeof__(b->under) under = b->under;
    __typeof__(b->under_bytes) had = b->under_bytes;
    __typeof__(b->io.release) release = b->io.release;
    bool ok = sw_facepack_open(b, io, size);   /* starts from nothing: state -1, a whole picture next */
    b->canvas = canvas;
    if (!ok) {
        b->under = under;
        b->under_bytes = had;
        b->usable = false;
        return false;
    }
    if (under && b->under_bytes <= had) {
        b->under = under;
        b->under_bytes = had;   /* the room it has */
    } else if (under) {
        release(under);   /* too small for this pack's frames: show() makes a new one */
        b->under = NULL;
    }
    return true;
}
