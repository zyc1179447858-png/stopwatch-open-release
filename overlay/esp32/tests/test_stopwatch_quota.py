#!/usr/bin/env python3
"""The AI quota page: the shipped parser and wording (under ASan, in
UTC), and that it asks only when it may."""
import os, pathlib, re, subprocess, sys, tempfile
E = pathlib.Path(os.environ.get("SW_ROOT", pathlib.Path(__file__).resolve().parents[1])); M = E / "components/muse"
J = E / "managed_components/espressif__cjson/cJSON"
fails = []
def ck(name, ok):
    print(("PASS " if ok else "FAIL ") + name)
    if not ok: fails.append(name)
C = r'''
#include <stdio.h>
#include <string.h>
#include <stdlib.h>
#include "stopwatch_quota_core.h"
static int bad; static sw_quota_t q; static sw_quota_view_t v;
static void ok(const char *n, int c) { printf("%s %s\n", c ? "PASS" : "FAIL", n); if (!c) printf("   value=%s note=%s bar=%d high=%d stale=%d\n", v.value, v.note, v.bar, v.high, v.stale); bad += !c; }
static void is(const char *n, int row, long long now, const char *val, const char *note, int bar, int high, int stale) {
    sw_quota_view(&q, row, now, &v); ok(n, !strcmp(v.value, val) && !strcmp(v.note, note) && v.bar == bar && v.high == high && v.stale == stale); }
int main(void) {
    const long long N = 1786017600; /* 2026-08-06 12:00 UTC */ char j[900];
    sw_quota_unknown(&q); ok("nothing known is no row", q.n == 0);
    snprintf(j, sizeof j, "{\"v\":1,\"rows\":[{\"id\":\"codex\",\"used\":25.0,\"reset\":%lld,\"week\":41.4,\"at\":%lld},{\"id\":\"claude\",\"used\":80.6,\"reset\":%lld,\"at\":%lld},"
        "{\"id\":\"muse\",\"used\":60,\"reset\":%lld,\"at\":%lld},{\"id\":\"duet\",\"left\":123.9,\"total\":500,\"at\":%lld},{\"id\":\"new\",\"used\":1}]}", N + 7200, N - 60, N + 86400, N - 60, N + 5 * 86400, N - 7200, N - 10);
    ok("parses, and an unknown id is no row", sw_quota_parse(j, &q) && q.n == 4 && !strcmp(q.row[0].name, "Codex/GPT"));
    is("today", 0, N, "25%", "14:00 重置  本周 41%", 25, 0, 0);
    is("tomorrow, over 80", 1, N, "81%", "明天 12:00 重置", 81, 1, 0);
    is("old number is grey and dated", 2, N, "60%", "8月11日 重置  10:00 的数", 60, 0, 1);
    is("dollars round down", 3, N, "$123", "剩余，共 $500", 75, 0, 0);
    is("window over: not presented as current", 0, N + 7200, "25%", "已重置  11:59 的数", 25, 0, 1);
    is("clock never set", 0, 0, "25%", "时间不明", 25, 0, 1);
    is("yesterday's number", 0, N + 86400, "25%", "已重置  昨天 11:59 的数", 25, 0, 1);
    sw_quota_t was = q; const char *no[] = {"", "{", "[]", "{\"v\":2,\"rows\":[]}", "{\"v\":1}", "{\"rows\":[]}", "null", "<html>"};
    for (int i = 0; i < 8; i++) ok("refused whole", !sw_quota_parse(no[i], &q) && !memcmp(&was, &q, sizeof q)); ok("null", !sw_quota_parse(NULL, &q));
    ok("odd values parse", sw_quota_parse("{\"v\":1,\"rows\":[{\"id\":\"codex\",\"used\":null},{\"id\":\"claude\",\"used\":\"60\"},{\"id\":\"muse\",\"used\":140},{\"id\":\"duet\",\"left\":600,\"total\":500,\"used\":-3},7,null,{\"id\":5}]}", &q));
    ok("nameless rows take no place", q.n == 4);
    is("null", 0, N, "—", "读不到", -1, 0, 1); is("text", 1, N, "—", "读不到", -1, 0, 1); is("over 100", 2, N, "—", "读不到", -1, 0, 1);
    is("no date, no bar from nonsense", 3, N, "$600", "余额  时间不明", -1, 0, 1);
    snprintf(j, sizeof j, "{\"v\":1,\"rows\":[{\"name\":\"DeepSeek\",\"left\":49.589,\"money\":\"¥\",\"at\":%lld},{\"name\":\"\\u667a\\u8c31\",\"note\":\"查不了余额\"},{\"name\":\"Kimi\",\"left\":0,\"money\":\"¥\",\"at\":%lld},"
        "{\"name\":\"一二三四五六七八九十\",\"left\":406.5,\"total\":500,\"money\":\"$\",\"at\":%lld},{\"name\":\"fifth\",\"used\":1}]}", N - 60, N - 60, N - 7200);
    ok("any service by its own name", sw_quota_parse(j, &q) && q.n == 4 && !strcmp(q.row[0].name, "DeepSeek") && !strcmp(q.row[1].name, "智谱"));
    ok("a long name is cut between characters", !strcmp(q.row[3].name, "一二三四五六七八九"));
    is("a balance, cents rounded down", 0, N, "¥49.58", "余额", -1, 0, 0);
    is("why there is no number", 1, N, "—", "查不了余额", -1, 0, 1);
    is("nothing left is red", 2, N, "¥0", "余额", -1, 1, 0);
    is("left of a cap, old", 3, N, "$406", "剩余，共 $500  10:00 的数", 19, 0, 1);
    ok("no rows is an answer", sw_quota_parse("{\"v\":1,\"rows\":[]}", &q) && q.n == 0);
    ok("a control character is no name", sw_quota_parse("{\"v\":1,\"rows\":[{\"name\":\"a\\nb\",\"used\":1}]}", &q) && q.n == 0);
    unsigned s = 5; for (int i = 0; i < 20000; i++) { char k[900]; strcpy(k, j); for (int n = 0; n < 4; n++) { s = s * 1103515245 + 12345; k[(s >> 16) % strlen(j)] = (char)(s >> 8 | 1); }
        if (sw_quota_parse(k, &q)) for (int r = 0; r < q.n; r++) { sw_quota_view(&q, r, N, &v); if (v.bar < -1 || v.bar > 100 || strlen(v.note) > 62) { ok("damaged answer", 0); return 1; } } }
    return bad != 0; }'''
with tempfile.TemporaryDirectory() as d:
    open(f"{d}/m.c", "w").write(C)
    subprocess.run(["cc", "-std=gnu11", "-Wall", "-Wextra", "-Werror", "-fsanitize=address,undefined", "-Wno-deprecated-declarations", "-I", str(M), "-I", str(J), f"{d}/m.c", str(M / "stopwatch_quota_core.c"), "-o", f"{d}/m", str(J / "cJSON.c"), "-lm"], check=True)
    r = subprocess.run([f"{d}/m"], capture_output=True, text=True, env={**os.environ, "TZ": "UTC0"}); print(r.stdout, r.stderr[:2000]); ck("core", r.returncode == 0)
q, ha, ui, cm = (M / "stopwatch_quota.c").read_text(), (M / "stopwatch_ha.c").read_text(), (M / "muse_ui.c").read_text(), (M / "CMakeLists.txt").read_text()
tick = q[q.index("void stopwatch_quota_tick("):]
ck("asks only while shown and unlocked", tick.index("if (!visible) return;") < tick.index("muse_passcode_locked()") < tick.index("xTaskCreate("))
get = ha[ha.index("const char *stopwatch_ha_sign("):ha.index("static void lights_task(")]   # the signing, then the read that uses it
ck("home and identity checked first, key wiped", get.index("at_home(") < get.index("hmac_hex(") < get.index("memset(key, 0") < get.index("stopwatch_ha_sign(\"GET\"") < get.index("request("))
ck("no key, host or number logged", not re.search(r"ESP_LOG[^;]*\b(key|host|url|sig|s_json|body)\b", q + get))
ck("no address or key in source", not re.search(r"\d+\.\d+\.\d+\.\d+|[0-9a-f]{32}", q + ha))
font = {int(x, 16) for x in re.findall(r"/\* U\+([0-9A-F]+)", (M / "fonts/stopwatch_font_a_20.c").read_text())}
words = "".join(re.findall(r'"([^"]*)"', (M / "stopwatch_quota_core.c").read_text() + q[q.index("lv_label_set_text(s_empty"):].split("\n")[0]))
ck("every note glyph is in the 20px face", not [c for c in words if ord(c) > 127 and c != "—" and ord(c) not in font])
ck("no service is built into the page", not re.search(r"Codex|Claude|Muse\b|Duet", q))
ck("between the map and Settings", "stopwatch_quota_build(s_tv, after + 2," in ui and "after + 3, 0, LV_DIR_LEFT" in ui)
ck("in the build", '"stopwatch_quota.c"' in cm and '"stopwatch_quota_core.c"' in cm)
print(f"fails={len(fails)}"); sys.exit(bool(fails))
