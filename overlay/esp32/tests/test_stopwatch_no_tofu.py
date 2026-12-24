#!/usr/bin/env python3
"""1.2.37: never a white box on the watch. A missing glyph
draws nothing (LV_USE_FONT_PLACEHOLDER off, enforced at build time), and
traditional characters are made simplified everywhere text comes in, so they
show. With the font sources present it also says what still can't be drawn."""
import os, pathlib, re, subprocess, sys
E = pathlib.Path(os.environ.get("SW_ROOT", pathlib.Path(__file__).resolve().parents[1])); M = E / "components/muse"
fails = []
def ck(name, ok):
    print(("PASS " if ok else "FAIL ") + name)
    if not ok: fails.append(name)
def fn(src, sig):
    i = src.index(sig); i = src.index("{", i + len(sig) - 1); k, n = i + 1, 1
    while n: n += (src[k] == "{") - (src[k] == "}"); k += 1
    return src[i:k]
ui, sess, call, stt = ((M / f).read_text(encoding="utf-8") for f in ("muse_ui.c", "muse_chat_session.cpp", "muse_voice_call.cpp", "stopwatch_stt.c"))
ck("the build stops if a missing glyph could draw a box", re.search(r"#if LV_USE_FONT_PLACEHOLDER\n#error", ui) is not None)
for cfg in (E / "devices/sdkconfig.muse-m5stack-stopwatch", E / "sdkconfig.defaults"):
    if cfg.exists():
        t = cfg.read_text()
        ck(f"{cfg.name}: placeholders off", "CONFIG_LV_USE_FONT_PLACEHOLDER=y" not in t and "# CONFIG_LV_USE_FONT_PLACEHOLDER is not set" in t if cfg.name.startswith("sdkconfig.muse") else "CONFIG_LV_USE_FONT_PLACEHOLDER=y" not in t)
built = list(E.glob("build*/config/sdkconfig.h"))
for h in built:
    ck(f"{h.parent.parent.name}: built without placeholders", "#define CONFIG_LV_USE_FONT_PLACEHOLDER 1" not in h.read_text())
# simplified wherever text comes in
ck("dictation", "sw_t2s_inplace(text);" in fn(stt, "static void heard(uint32_t id, const char *json, char *text, size_t cap, bool *end)\n{"))
av = fn(sess, "static void append_visible(msg_t &m, const char *text, size_t add)\n{")
ck("a reply as it streams (and its caption tail)", "sw_t2s_from(full, used >= 2 ? used - 2 : 0);" in av and av.count("sw_t2s_inplace(m.tail);") == 2)
md = fn(sess, "static void message_done(int i, const char *final_text)\n{")
ck("the kept reply (Latest Reply)", "sw_t2s_inplace(simple);" in md and md.index("review = simple;") < md.index("muse_review_store_complete("))
ck("a call's captions, both sides", "sw_t2s_inplace(text);" in fn(call, "static const char *decode_caption(muse_vc_span_t raw)\n{"))
# nothing of our own draws a stand-in glyph
own = [f.name for f in M.glob("*.c") if re.search(r"is_placeholder\s*=\s*(1|true)|LV_SYMBOL_DUMMY", f.read_text(encoding="utf-8", errors="replace"))]
ck("no source of ours draws a stand-in box: " + ", ".join(own), not own)
fonts = sorted((M / "fonts").glob("stopwatch_font_*.c")) if (M / "fonts").exists() else []
if fonts:
    tool = E / "tools/sw_glyph_coverage.py"
    r = subprocess.run([sys.executable, str(tool), *map(str, fonts), "--ui"], capture_output=True, text=True); print(r.stdout.strip())
    ck("the watch's own Chinese words are all in its fonts", r.returncode == 0)
    r = subprocess.run([sys.executable, str(tool), *map(str, fonts), "--t2s"], capture_output=True, text=True)
    print("INFO simplified targets of t2s: " + r.stdout.strip().splitlines()[0] + " (missing ones draw nothing; add them to the font build to show them)")
else:
    print("SKIP font coverage (components/muse/fonts not here)")
print(f"fails={len(fails)}"); sys.exit(bool(fails))
