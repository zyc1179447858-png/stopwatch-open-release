#!/usr/bin/env python3
"""1.2.37: pictures. The shipped stopwatch_photo_core.h (strips, ASan), the
frame tool and the smallest gateway (Pillow, a local server), and the
wiring: never while locked, nothing of the picture or its URL in a log."""
import os, pathlib, re, subprocess, sys, tempfile, threading, urllib.request
E = pathlib.Path(os.environ.get("SW_ROOT", pathlib.Path(__file__).resolve().parents[1])); M = E / "components/muse"
sys.path.insert(0, str(E / "tools"))
fails = []
def ck(name, ok):
    print(("PASS " if ok else "FAIL ") + name)
    if not ok: fails.append(name)
C = r"""
#include <stdio.h>
#include <stdlib.h>
#include "stopwatch_photo_core.h"
static int bad; static void ok(const char *n, int v) { printf("%s %s\n", v ? "PASS" : "FAIL", n); bad += !v; }
static uint8_t *pic, *seen; static int next_y, calls, fail_at = -1;
static bool draw(void *ctx, int y, int rows, const uint8_t *px)
{
    (void)ctx; if (calls++ == fail_at) return false;
    if (y != next_y || rows < 1 || rows > SW_PHOTO_STRIP_ROWS) return false;
    memcpy(seen + (size_t)y * SW_PHOTO_ROW, px, (size_t)rows * SW_PHOTO_ROW); next_y += rows; return true;
}
static int run(size_t step, int fail)
{
    static uint8_t strip[SW_PHOTO_STRIP]; sw_photo_rx_t r; sw_photo_rx_init(&r, strip);
    memset(seen, 0, SW_PHOTO_BYTES); next_y = calls = 0; fail_at = fail;
    for (size_t at = 0; at < SW_PHOTO_BYTES;) { size_t n = SW_PHOTO_BYTES - at < step ? SW_PHOTO_BYTES - at : step; if (!sw_photo_rx_feed(&r, pic + at, n, draw, NULL)) return 0; at += n; }
    return sw_photo_rx_done(&r) && !memcmp(pic, seen, SW_PHOTO_BYTES);
}
int main(void)
{
    pic = malloc(SW_PHOTO_BYTES); seen = malloc(SW_PHOTO_BYTES);
    for (uint32_t i = 0; i < SW_PHOTO_BYTES; i++) pic[i] = (uint8_t)(i * 131 + (i >> 9));
    ok("the size is 466 x 466 x 2", SW_PHOTO_BYTES == 434312 && sw_photo_length_ok(434312) && !sw_photo_length_ok(434311) && !sw_photo_length_ok(-1));
    ok("whole rows in order, whatever the read size", run(1, -1) && run(4096, -1) && run(931, -1) && run(SW_PHOTO_BYTES, -1));
    ok("the last strip is the rows left", next_y == SW_PHOTO_PX);
    ok("a strip that can't be drawn ends it", !run(4096, 3));
    static uint8_t strip[SW_PHOTO_STRIP]; sw_photo_rx_t r; sw_photo_rx_init(&r, strip); next_y = calls = 0; fail_at = -1;
    ok("more than a picture is refused", sw_photo_rx_feed(&r, pic, SW_PHOTO_BYTES, draw, NULL) && !sw_photo_rx_feed(&r, pic, 1, draw, NULL));
    sw_photo_rx_init(&r, strip); next_y = calls = 0;
    sw_photo_rx_feed(&r, pic, 1000, draw, NULL); ok("less than a picture is not done", !sw_photo_rx_done(&r));
    free(pic); free(seen); return bad != 0;
}"""
with tempfile.TemporaryDirectory() as d:
    pathlib.Path(d, "t.c").write_text(C)
    b = subprocess.run(["cc", "-std=gnu11", "-Wall", "-Wextra", "-Werror", "-fsanitize=address,undefined", "-I", str(M), f"{d}/t.c", "-o", f"{d}/t"], capture_output=True, text=True)
    if b.returncode: print(b.stderr[:2500]); ck("compiles", False)
    else:
        r = subprocess.run([f"{d}/t"], capture_output=True, text=True, timeout=60); print(r.stdout, r.stderr[:1500]); ck("rules", r.returncode == 0)
try:
    from PIL import Image
    import sw_photo_frame as F, sw_photo_gateway_min as G
    im = Image.new("RGB", (1200, 800), (255, 0, 0))
    fr = F.frame(im); raw = F.rgb565_be(fr)
    ck("frame: 466 x 466, 434,312 bytes", fr.size == (466, 466) and len(raw) == 434312)
    ck("frame: black outside the circle, the picture inside", fr.getpixel((0, 0)) == (0, 0, 0) and fr.getpixel((465, 0)) == (0, 0, 0) and fr.getpixel((233, 233))[0] > 200)
    ck("frame: RGB565 big-endian (red is F8 00)", raw[233 * 932 + 466:233 * 932 + 468] == b"\xf8\x00")
    with tempfile.TemporaryDirectory() as d:
        srv = G.ThreadingHTTPServer(("127.0.0.1", 0), G.handler("test-key-not-real", d)); port = srv.server_address[1]
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        def get(key):
            q = urllib.request.Request(f"http://127.0.0.1:{port}/sw/photo/latest", headers={"X-StopWatch-Key": key} if key else {})
            try:
                with urllib.request.urlopen(q, timeout=5) as r: return r.status, r.read()
            except urllib.error.HTTPError as e: return e.code, b""
        ck("gateway: wrong key or none, 401", get("nope")[0] == 401 and get(None)[0] == 401)
        ck("gateway: nothing waiting, 204", get("test-key-not-real")[0] == 204)
        pathlib.Path(d, "a.rgb565").write_bytes(raw)
        s, body = get("test-key-not-real")
        ck("gateway: the frame, once", s == 200 and body == raw and get("test-key-not-real")[0] == 204)
        pathlib.Path(d, "short.rgb565").write_bytes(raw[:100])
        ck("gateway: a wrong-sized file is never sent", get("test-key-not-real")[0] == 204)
        srv.shutdown()
except ImportError as e:
    print(f"SKIP frame/gateway ({e})")
sess, ph, prov = (M / "muse_chat_session.cpp").read_text(), (M / "stopwatch_photo.c").read_text(), (M / "stopwatch_photo.h").read_text()
seen_fn = sess[sess.index("static void photo_seen(const char *kind)"):]; seen_fn = seen_fn[:seen_fn.index("\n}\n")]
ck("seen: only a short name is printed, never a URL or data", "k[n] = (c >= 'a' && c <= 'z') || (c >= '0' && c <= '9') || c == '_' ? c : '?';" in seen_fn and "url" not in seen_fn.lower())
ck("seen: nothing while locked", seen_fn.index("muse_passcode_locked()") < seen_fn.index("stopwatch_photo_fetch()"))
ck("looked for once per message", "if (!m.photo) {" in sess and "m.photo = true; photo_seen(kind);" in sess)
ck("fetch: locked is refused, and a lock mid-way stops the drawing", "if (muse_passcode_locked() || atomic_exchange(&s_busy, true)) return false;" in ph and "if (muse_passcode_locked()) return false;" in ph)
ck("fetch: never half a picture", "if (say && drew) muse_ui_image_hide();" in ph)
ck("fetch: the key only on the home network, wiped after", "esp_wifi_sta_get_ap_info" in ph and ph.count("wipe(key, sizeof(key));") >= 2)
logs = re.findall(r"ESP_LOG\w\((?:[^;\"]|\"[^\"]*\")*;", ph)
ck("fetch: no URL, key or host in a log", not any(re.search(r"\b(url|key|host|buf|strip)\b", re.sub(r'"[^"]*"', "", l)) for l in logs))
ck("off until the wearer turns it on", "#define STOPWATCH_PHOTO_ENABLE 0" in prov)
ck("built", '"stopwatch_photo.c"' in (M / "CMakeLists.txt").read_text())
print(f"fails={len(fails)}"); sys.exit(bool(fails))
