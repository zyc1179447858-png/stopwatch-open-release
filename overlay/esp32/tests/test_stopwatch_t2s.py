#!/usr/bin/env python3
"""1.2.37: dictation in traditional characters reaches the screen and Muse in
simplified ones. The shipped stopwatch_t2s.h (ASan/UBSan), the table's shape,
and where stopwatch_stt.c calls it."""
import os, pathlib, re, subprocess, sys, tempfile
E = pathlib.Path(os.environ.get("SW_ROOT", pathlib.Path(__file__).resolve().parents[1])); M = E / "components/muse"
fails = []
def ck(name, ok):
    print(("PASS " if ok else "FAIL ") + name)
    if not ok: fails.append(name)
def fn(src, sig):
    i = src.index(sig); i = src.index("{", i + len(sig) - 1); k, n = i + 1, 1
    while n: n += (src[k] == "{") - (src[k] == "}"); k += 1
    return src[i:k]
C = r"""
#include <stdio.h>
#include <string.h>
#include "stopwatch_t2s.h"
#include "stopwatch_stt_core.h"
static int bad; static void ok(const char *n, int v) { printf("%s %s\n", v ? "PASS" : "FAIL", n); bad += !v; }
static int conv(const char *in, const char *want) {
    char b[512]; snprintf(b, sizeof b, "%s", in); size_t before = strlen(b);
    sw_t2s_inplace(b); int good = !strcmp(b, want) && strlen(b) == before;
    if (!good) printf("  got '%s' want '%s'\n", b, want);
    return good;
}
static void put3(char *o, unsigned cp) { o[0] = (char)(0xE0 | cp >> 12); o[1] = (char)(0x80 | (cp >> 6 & 63)); o[2] = (char)(0x80 | (cp & 63)); o[3] = 0; }
int main(void) {
    ok("a sentence", conv("請幫我開燈，謝謝", "请帮我开灯，谢谢"));
    ok("a question", conv("今天天氣怎麼樣？", "今天天气怎么样？"));
    ok("mixed with English, digits and emoji", conv("幫我看一下 StopWatch 的電量 1.2.36 😀", "帮我看一下 StopWatch 的电量 1.2.36 😀"));
    ok("simplified is left alone", conv("帮我看一下电量，好的", "帮我看一下电量，好的"));
    ok("one to one, first choice", conv("後來髮發臺灣", "后来发发台湾"));
    ok("character by character: kept where the table keeps it", conv("著作", "著作"));
    ok("empty", conv("", ""));
    char b[16];
    memcpy(b, "\xe8\x0a\xe5\xe5\x80\xe5\x80", 8); sw_t2s_inplace(b); ok("broken bytes are never read as a character", !memcmp(b, "\xe8\x0a\xe5\xe5\x80\xe5\x80", 8));
    memcpy(b, "\xe8\xaa", 3); sw_t2s_inplace(b); ok("a cut-off character at the end", !memcmp(b, "\xe8\xaa", 3));
    memcpy(b, "\xe0\x81\x81", 4); sw_t2s_inplace(b); ok("an overlong form is not a character", !memcmp(b, "\xe0\x81\x81", 4));
    ok("NULL", sw_t2s_inplace(NULL) == 0);
    int sorted = 1, wide = 1, once = 1, every = 1;
    for (int i = 0; i < SW_T2S_COUNT; i++) {
        if (i && SW_T2S[i][0] <= SW_T2S[i - 1][0]) sorted = 0;
        if (SW_T2S[i][0] < 0x800 || SW_T2S[i][1] < 0x800 || (SW_T2S[i][0] >= 0xD800 && SW_T2S[i][0] < 0xE000) || (SW_T2S[i][1] >= 0xD800 && SW_T2S[i][1] < 0xE000)) wide = 0;
        if (sw_t2s_char(SW_T2S[i][1]) != SW_T2S[i][1]) once = 0;
        char c[4]; put3(c, SW_T2S[i][0]); sw_t2s_inplace(c);
        char w[4]; put3(w, SW_T2S[i][1]); if (strcmp(c, w)) every = 0;
    }
    ok("the table is sorted, one row per character", sorted && SW_T2S_COUNT > 2000);
    ok("every swap is 3 bytes for 3", wide);
    ok("a second pass changes nothing", once);
    ok("every row converts", every);
    /* the words path: what is shown and what is sent */
    static sw_stt_words_t w; char show[SW_STT_TEXT], said[64], out[256];
    snprintf(said, sizeof said, "%s", "開燈");
    sw_t2s_inplace(said); sw_stt_hear(&w, true, said, show, sizeof show);
    sw_stt_tidy(w.said, out, sizeof out);
    ok("shown and sent simplified", !strcmp(show, "开灯") && !strcmp(out, "开灯") && sw_stt_whole(&w));
    return bad != 0;
}"""
with tempfile.TemporaryDirectory() as d:
    pathlib.Path(d, "t.c").write_text(C, encoding="utf-8")
    b = subprocess.run(["cc", "-std=gnu11", "-Wall", "-Wextra", "-Werror", "-Wno-unused-function", "-fsanitize=address,undefined", "-I", str(M), f"{d}/t.c", "-o", f"{d}/t"], capture_output=True, text=True)
    if b.returncode: print(b.stderr[:2500]); ck("compiles", False)
    else:
        r = subprocess.run([f"{d}/t"], capture_output=True, text=True, timeout=30); print(r.stdout, r.stderr[:1500]); ck("rules", r.returncode == 0)
t = (M / "stopwatch_stt.c").read_text(encoding="utf-8")
h = fn(t, "static void heard(uint32_t id, const char *json, char *text, size_t cap, bool *end)\n{")
ck("converted where the words come in, before anything keeps them",
   "sw_t2s_inplace(text);" in h and h.index("sw_stt_line(") < h.index("sw_t2s_inplace(text);") < h.index("sw_stt_hear("))
ck("only once on the way in", t.count("sw_t2s_inplace(") == 1)
ck("header-only: no build list change needed", "stopwatch_t2s" not in (M / "CMakeLists.txt").read_text())
tab = (M / "stopwatch_t2s_table.h").read_text(encoding="utf-8")
ck("the table says where it is from and that it is generated", "OpenCC" in tab and "Apache" in tab and "GENERATED" in tab)
src = os.environ.get("OPENCC_TS")   # optional: path to OpenCC's TSCharacters.txt
if src:
    g = subprocess.run([sys.executable, str(E / "tools/gen_stopwatch_t2s.py"), src, "--check"], capture_output=True, text=True)
    print(g.stdout.strip()); ck("the table is what the generator makes", g.returncode == 0)
else:
    print("SKIP generator check (set OPENCC_TS=/path/to/TSCharacters.txt)")
print(f"fails={len(fails)}"); sys.exit(bool(fails))
