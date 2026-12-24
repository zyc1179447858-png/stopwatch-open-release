#!/usr/bin/env python3
"""The name, time zone and sun table stored over USB: the real stopwatch_user.c
with a pretend NVS. Needs the cJSON a build fetches; without it, says SKIP."""
import json, os, pathlib, shutil, subprocess, sys, tempfile
E = pathlib.Path(__file__).resolve().parents[1]; M = E / "components/muse"
J = pathlib.Path(os.environ.get("STOPWATCH_CJSON", E / "managed_components/espressif__cjson/cJSON"))
if not (J / "cJSON.c").exists(): print("SKIP no cJSON yet"); sys.exit(0)
NVS = r'''
#pragma once
#include <stddef.h>
#include <string.h>
typedef int esp_err_t; typedef int nvs_handle_t;
#define ESP_OK 0
enum { NVS_READONLY, NVS_READWRITE };
typedef struct { char k[16]; char v[128]; size_t n; } ent_t;
static ent_t E[8];
static inline ent_t *at(const char *k, int make) {
    for (int i = 0; i < 8; i++) if (!strcmp(E[i].k, k)) return &E[i];
    for (int i = 0; make && i < 8; i++) if (!E[i].k[0]) { strcpy(E[i].k, k); return &E[i]; }
    return NULL; }
static inline int nvs_open(const char *n, int m, nvs_handle_t *h) { (void)n; (void)m; *h = 1; return 0; }
static inline void nvs_close(nvs_handle_t h) { (void)h; }
static inline int nvs_commit(nvs_handle_t h) { (void)h; return 0; }
static inline int nvs_erase_all(nvs_handle_t h) { (void)h; memset(E, 0, sizeof(E)); return 0; }
static inline int nvs_set_blob(nvs_handle_t h, const char *k, const void *v, size_t n) { (void)h; ent_t *e = at(k, 1); memcpy(e->v, v, n); e->n = n; return 0; }
static inline int nvs_get_blob(nvs_handle_t h, const char *k, void *v, size_t *n) { (void)h; ent_t *e = at(k, 0); if (!e || e->n > *n) return 1; memcpy(v, e->v, e->n); *n = e->n; return 0; }
static inline int nvs_set_str(nvs_handle_t h, const char *k, const char *v) { return nvs_set_blob(h, k, v, strlen(v) + 1); }
static inline int nvs_get_str(nvs_handle_t h, const char *k, char *v, size_t *n) { return nvs_get_blob(h, k, v, n); }
'''
MAIN = r'''
#include <stdio.h>
#include "stopwatch_user.h"
#include "stopwatch_deco_core.h"
int main(int c, char **v) { for (int i = 1; i < c; i++) printf("%d ", strcmp(v[i], "CLEAR") ? stopwatch_user_store(v[i]) : stopwatch_user_clear());
  stopwatch_user_init(); printf("|%s|%s|%d%d\n", stopwatch_user_name(), stopwatch_user_tz(), sw_is_day(6, 330), sw_is_day(1, 400)); return 0; }
'''.replace("#include <stdio.h>", "#include <stdio.h>\n#include <string.h>")
d = pathlib.Path(tempfile.mkdtemp()); bad = 0
try:
    (d / "nvs.h").write_text(NVS); (d / "main.c").write_text(MAIN)
    for f in ("stopwatch_user.c", "stopwatch_user.h", "stopwatch_user_config.h", "stopwatch_deco_core.c", "stopwatch_deco_core.h"): shutil.copy(M / f, d)
    for f in ("cJSON.c", "cJSON.h"): shutil.copy(J / f, d)
    r = subprocess.run(["cc", "-std=gnu11", "-Wall", "-Wextra", "-Werror", "-Wno-unused-function", "-Wno-deprecated-declarations", "-fsanitize=address,undefined", f"-I{d}", *(str(d / f) for f in ("main.c", "stopwatch_user.c", "stopwatch_deco_core.c", "cJSON.c")), "-lm", "-o", str(d / "t")], capture_output=True, text=True)
    if r.returncode: print("FAIL build\n" + r.stderr[:3000]); sys.exit(1)
    def go(want, *lines):
        global bad
        p = subprocess.run([str(d / "t"), *lines], capture_output=True, text=True); ok = p.returncode == 0 and p.stdout.strip() == want.strip()
        print(("PASS " if ok else "FAIL ") + want + ("" if ok else "  got " + p.stdout + p.stderr[:600])); bad += not ok
    sun = [[420, 1000]] * 5 + [[300, 1200]] * 7
    go("|吕布|UTC0|01")
    go("1 |ABC1|CST-8|01", '{"name":"ABC1","tz":"CST-8"}')
    go("1 |吕布|UTC0|10", json.dumps({"sun": sun}))
    go("1 ||UTC0|01", '{"name":""}')
    go("1 |张三丰A1B|UTC0|01", '{"name":"张三丰A1B"}'); go("1 |诸葛孔明7|UTC0|01", json.dumps({"name": "诸葛孔明7"}))   # 9, the most
    go("1 1 |吕布|UTC0|01", '{"name":"ABC"}', "CLEAR")
    for line in ('{"name":"TOOLONGNAME"}', '{"name":"abc"}', '{"name":"诸葛孔明AB"}', '{"name":"一二三四五"}', '{"name":"あ"}', '{"name":"é"}', '{"name":"吕 布"}', '{"name":5}', '{"tz":"hello"}', '{"tz":"A\\nB0"}', '{"tz":"' + "A" * 60 + '1"}', "{}", "[]", "x", '{"name":"OK","more":1}',
                 '{"name":"OK","tz":"?"}', json.dumps({"sun": sun[:11]}), json.dumps({"sun": sun[:11] + [[900, 100]]}), json.dumps({"sun": sun[:11] + [[0, 99999]]}), json.dumps({"sun": sun[:11] + [5]})):
        go("0 |吕布|UTC0|01", line)
finally: shutil.rmtree(d)
print(f"fails={bad}"); sys.exit(bool(bad))
