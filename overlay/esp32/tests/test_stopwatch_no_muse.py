#!/usr/bin/env python3
"""1.2.36: the official character is never decoded, drawn or shown on the
StopWatch, and the wearer's face is what lies at the bottom: at boot, and in
the frame that puts a reply, the review or a picture away."""
import pathlib, re
M = pathlib.Path(__file__).resolve().parents[1] / "components/muse"
u, b = (M / "muse_ui.c").read_text(), (M / "stopwatch_idle_face.c").read_text()
i = u.index("static void set_full_reply(bool on)"); u = u[:i] + u[u.index("\n}\n", i):]   # compact screens only: not built here
bad = 0
def ck(n, v):
    global bad; print("PASS" if v else "FAIL", n); bad += not v
ck("off on this board only", "#if STOPWATCH_REVIEW\n#define MUSE_DRAWN 0\n#else\n#define MUSE_DRAWN 1\n#endif" in u)
for o in ("s_canvas", "s_face_bg"):
    flags = re.findall(r"lv_obj_set_flag\(%s, LV_OBJ_FLAG_HIDDEN, (.+?)\);" % o, u)
    ck(o + ": every place that could show it cannot here", len(flags) >= 2 and all(f.startswith("!MUSE_DRAWN || ") for f in flags))
    ck(o + ": nothing else unhides it", not re.search(r"lv_obj_remove_flag\(%s, LV_OBJ_FLAG_HIDDEN|lv_obj_set_hidden\(%s" % (o, o), u))
ck("hidden from its creation", "else lv_obj_add_flag(s_canvas, LV_OBJ_FLAG_HIDDEN);" in u)
dev = M.parents[1] / "devices"
ck("the compact screens' reply is not built here", "CONFIG_MUSE_SMALL_FULL_REPLY=y" not in (dev / "sdkconfig.muse-m5stack-stopwatch").read_text() + (dev / "sdkconfig.muse").read_text())
ck("no decoder", u.count("muse_image_init();") == 1 and "if (MUSE_DRAWN) muse_image_init();" in u)
tick = u[u.index("static void frame_tick_body(void)"):]
ck("no drawing: the frame ends before the first pose", 0 < tick.index("if (!MUSE_DRAWN) {") < tick.index("muse_pose_t pose") < tick.index("muse_pixel_render("))
ck("official rim chrome stays away", "chrome[i], LV_OBJ_FLAG_HIDDEN, !MUSE_DRAWN || !idle_face" in u)
build = b[b.index("void stopwatch_idle_face_build("):b.index("static void animate(")]
ck("the wearer's face is up from the first frame", "lv_obj_add_flag(s_face, LV_OBJ_FLAG_HIDDEN)" not in build)
ck("and opaque", "lv_obj_set_style_bg_opa(s_face, LV_OPA_COVER, 0)" in build)
t = b[b.index("void stopwatch_idle_face_tick("):]
ck("it stays in place under a review or picture", "lv_obj_set_flag(s_face, LV_OBJ_FLAG_HIDDEN, !v->cover);" in t)
ck("only words on the face put it away", ".cover = !text_face && (!s_reply_a.body ||" in u)
print(f"fails={bad}"); raise SystemExit(bool(bad))
