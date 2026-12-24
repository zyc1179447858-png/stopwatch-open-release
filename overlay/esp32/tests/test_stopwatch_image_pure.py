#!/usr/bin/env python3
"""Image surface owns the whole StopWatch screen: no chrome root over it."""
import pathlib, re, sys
root = pathlib.Path(__file__).resolve().parents[1]
ui = (root/"components/muse/muse_ui.c").read_text()
fails=[]
def chk(name, ok):
    print(("OK  " if ok else "FAIL"), name)
    if not ok: fails.append(name)
chk("dedicated surface", "s_image_surface" in ui and "s_image_surface_shown" in ui)
m=re.search(r"stopwatch_image_surface_sync\(bool show\)\s*\{(.*?)\n\}", ui, re.S)
body=m.group(1) if m else ""
for r in ("s_stopwatch_face_chrome","s_stopwatch_screen_chrome","s_stopwatch_top_chrome","s_review_surface"):
    chk(f"root mutual {r}", r in body)
chk("restore by review state", "s_review_surface_shown" in body)
chk("image parent is surface", "lv_image_create(s_image_surface" in ui or "lv_image_create(image_parent" in ui)
chk("sync called from image_sync", ui.count("stopwatch_image_surface_sync(")>=2)
chk("locked/passcode held off", "muse_passcode_ui_covering()" in ui.split("static void image_sync")[1].split("face_bg_sync")[0] if "static void image_sync" in ui else False)
chk("flush gated", "s_review_surface_shown) || atomic_load(&s_image_surface_shown)" in ui)
print(f"image_pure {10-len(fails)}/10" if not fails else f"FAIL {fails}")
sys.exit(1 if fails else 0)
