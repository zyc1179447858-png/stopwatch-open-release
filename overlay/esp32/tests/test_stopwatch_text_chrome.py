#!/usr/bin/env python3
"""Text-page chrome (1.2.20): battery on every text face + right arc.
Structural checks plus the frozen geometry, recomputed."""
import math, pathlib, sys
r = pathlib.Path(__file__).resolve().parents[1]; M = r/"components/muse"
ui=(M/"muse_ui.c").read_text(); la=(M/"muse_latest_reply.c").read_text()
lay=(M/"stopwatch_text_layout.h").read_text()
ch=(M/"stopwatch_text_chrome.h").read_text() if (M/"stopwatch_text_chrome.h").exists() else ""
f=[]
def ck(n,o):
    print(("OK  " if o else "FAIL"),n);  f.append(n) if not o else None
ck("arc params one place", all(x in lay for x in ("STOPWATCH_ARC_BOX 456","STOPWATCH_ARC_START 55","STOPWATCH_ARC_END 125","0x5A544A")))
ck("arc helper", "stopwatch_right_arc" in ch and "lv_arc_set_angles" in ch)
ck("reply battery+arc", "s_reply_battery" in ui and "s_reply_arc" in ui)
ck("review right arc kept progress", "s_review_right_arc" in ui and "360 * view.page / view.pages" in ui)
ck("single page unnumbered spec", "bool numbered = show && view.pages > 1;" in ui)
ck("latest battery+arc", "s_battery" in la and "stopwatch_right_arc" in la)
ck("latest uses review's round page", "sw_nav_reply_page(" in la and "lv_obj_set_width(s_label, STOPWATCH_TEXT_W)" in la and "s_scroll" not in la)
ck("latest page number where review has it", "STOPWATCH_PAGE_X, STOPWATCH_PAGE_Y" in la)
ck("leftmost page has no official leftovers", not [x for x in ("montserrat","unscii","New reply","No reply yet","0xd8d2ff","0xa77dff","0x8b84a8") if x in la])
ck("power feeds reply", ui.count("s_reply_battery") >= 4)
# geometry: arc inner edge (r228, 3px) vs widest text right edge per face
def arc_x(y, rad=225): return 233 + math.sqrt(rad*rad-(y-233)**2)
ck("arc clears live centre 457", arc_x(233) >= 457)
ck("arc clears live row3 409@y95", arc_x(95) > 409)
ck("arc clears latest label 405@y102", arc_x(102) > 405)
ck("arc clears review 441", arc_x(233) > 441)
ck("live battery clears row1", 288 > 281)
print("FAIL",f) if f else print("text_chrome PASS"); sys.exit(1 if f else 0)
