#!/usr/bin/env python3
"""Page turn: no rim icons mid-slide, no long blurry snap, tap opens the reply.

Real-device report (2026-12-12, 1.2.26): paging is very blurry, three
dot-like things appear while paging, and tapping the picture loses the
reply while not tapping means waiting a long time.

Root causes pinned in muse_ui.c:
- update_control_hints() un-hides the three rim hints every frame when the
  face tile is active; update_status() hides them again, but the sliding
  path in frame_tick_body() (scroll_x != face x) skips update_status().
- LVGL tileview snap: lv_obj_scroll_by(LV_ANIM_ON) at 233 px/s clamped to
  200-400 ms ease-out on a panel whose full write is ~26 ms.
- A drawn picture blocks review (!s_image_dsc.data) and its tap only hid
  it; a tap on the idle face did nothing, so a stored reply that was not
  active could only be found on the leftmost page.
"""
import pathlib, re, sys

root = pathlib.Path(__file__).resolve().parents[1]
ui = (root / "components/muse/muse_ui.c").read_text()
fails = []

def chk(name, ok):
    print(("OK  " if ok else "FAIL"), name)
    if not ok:
        fails.append(name)

def body(sig):
    i = ui.find(sig + "\n{")
    if i < 0:
        return ""
    j = ui.find("\n}\n", i)
    return ui[i:j] if j > i else ""

hints = body("static void update_control_hints(muse_mode_t mode)")
chk("rim hints never un-hidden on StopWatch",
    "CONFIG_MUSE_BOARD_M5STACK_STOPWATCH" in hints and "LV_OBJ_FLAG_HIDDEN, true" in hints)
chk("slide path still skips update_status (the trap)",
    "lv_obj_get_scroll_x(s_tv) != lv_obj_get_x(s_face)" in ui)

chk("tileview scroll-begin hook present",
    "on_stopwatch_tile_scroll_begin" in ui and "LV_EVENT_SCROLL_BEGIN" in ui)
hook = body("static void on_stopwatch_tile_scroll_begin(lv_event_t *e)")
chk("snap animation made instant, null-safe",
    "lv_event_get_param(e)" in hook and "lv_anim_set_duration" in hook
    and "STOPWATCH_PAGE_SNAP_MS" in hook)
m = re.search(r"#define STOPWATCH_PAGE_SNAP_MS (\d+)", ui)
chk("snap <= 16 ms (one panel refresh)", bool(m) and 1 <= int(m.group(1)) <= 16)

img = body("static void on_image_clicked(lv_event_t *e)")
chk("picture tap hides picture and opens stored reply",
    "image_hide_locked()" in img and "muse_review_step(0)" in img)
swipe = body("static void on_stopwatch_page_swipe(lv_event_t *e)")
# 1.2.37: a tap on the idle face changes the pattern, never brings the text back
chk("idle face tap changes the pattern, not the stored reply",
    "page_go(PAGE_PATTERN)" in swipe and "PAGE_OPEN" not in swipe and "sw_face_tap(" in swipe
    and "stopwatch_idle_face_next_pattern()" in body("static void page_do(int act)"))
chk("stored reply never cleared by tap paths",
    "muse_review_forget" not in img and "muse_review_forget" not in swipe
    and "muse_review_close" not in img)
chk("leftmost history page still rereads kept reply",
    "muse_latest_reply_build(s_tv" in ui)

print(f"page_turn {9-len(fails)}/9" if not fails else f"FAIL {fails}")
sys.exit(1 if fails else 0)
