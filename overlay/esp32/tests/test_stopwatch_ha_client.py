# Local StopWatch HA client: compile the PRODUCTION decision functions from
# stopwatch_ha.c (extracted verbatim) + stopwatch_ha.h constants on the host.
# Deadline contract: gateway 3 s signed budget inside the watch's 4 s POST;
# "failed" only when execution is known not to have happened, "?" when HA
# may have applied it. SSID + identity double check is the preflight below.
import re
import subprocess
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
MUSE = ROOT / "components/muse"


def function(source, name):
    m = re.search(r"static (?:const char \*|bool )" + name + r"\([^)]*\)\n\{", source)
    if not m:
        raise AssertionError(f"production function {name}() not found in "
                             "stopwatch_ha.c; refusing to test less")
    brace = source.index("{", m.start())
    depth, end = 1, brace + 1
    while depth:
        depth += (source[end] == "{") - (source[end] == "}")
        end += 1
    return source[m.start():end]


CODE_TAIL = r'''
static int failures, checks;
#define CHECK(name, cond) do { checks++; \
    printf("%s %s\n", (cond)?"PASS":"FAIL", name); if(!(cond)) failures++; } while(0)
#define HINT(name, st, body, want) CHECK(name, strcmp(toggle_hint(st, body), want)==0)
#ifndef STOPWATCH_HA_DEADLINE_MS
#define STOPWATCH_HA_DEADLINE_MS 0
#endif
#ifndef STOPWATCH_HA_POST_TIMEOUT_MS
#define STOPWATCH_HA_POST_TIMEOUT_MS 0
#endif
#ifndef STOPWATCH_HA_IDENTITY_TIMEOUT_MS
#define STOPWATCH_HA_IDENTITY_TIMEOUT_MS 0
#endif
int main(void){
    CHECK("gateway budget 3000ms < watch POST 4000ms, identity bounded",
          STOPWATCH_HA_DEADLINE_MS==3000 && STOPWATCH_HA_POST_TIMEOUT_MS==4000
          && STOPWATCH_HA_IDENTITY_TIMEOUT_MS>0
          && STOPWATCH_HA_IDENTITY_TIMEOUT_MS<=2000);
    HINT("200 night on", 200, "{\"group\": \"night\", \"execution\": \"done\", \"state\": \"on\"}", "Night light on");
    HINT("200 all off", 200, "{\"group\": \"all\", \"execution\": \"done\", \"state\": \"off\"}", "Lights off");
    HINT("200 dry-run", 200, "{\"group\": \"all\", \"dry_run\": true, \"state\": \"unknown\"}", "Lights dry-run");
    HINT("200 done but re-read unknown -> ?", 200, "{\"group\": \"all\", \"execution\": \"done\", \"state\": \"unknown\"}", "Lights ?");
    HINT("409 busy (not queued)", 409, "{\"error\": \"busy\", \"execution\": \"none\"}", "Lights busy");
    HINT("504 deadline, never dispatched -> failed is true", 504,
         "{\"error\": \"deadline_expired\", \"execution\": \"none\", \"state\": \"unknown\"}", "Lights failed");
    HINT("502 service unknown -> ? never failed", 502,
         "{\"error\": \"ha_service_unknown\", \"execution\": \"unknown\", \"state\": \"unknown\"}", "Lights ?");
    HINT("transport timeout/no reply -> ? (may have applied)", -1, "", "Lights ?");
    HINT("503 none available -> failed", 503, "{\"error\": \"no_available_lights\", \"execution\": \"none\"}", "Lights failed");
    HINT("401 -> failed", 401, "{\"error\": \"unauthorized\"}", "Lights failed");
    HINT("502 read error execution none -> failed", 502,
         "{\"error\": \"ha_unreachable\", \"execution\": \"none\"}", "Lights failed");
    /* ha_preflight(has_key, has_host, has_ssid, connected, ssid_match, now) */
    CHECK("preflight ok at home with clock", ha_preflight(true,true,true,true,true,1800000000LL)==NULL);
    CHECK("SSID mismatch -> Not home, nothing sent",
          strcmp(ha_preflight(true,true,true,true,false,1800000000LL),"Not home")==0);
    CHECK("not connected -> Not home",
          strcmp(ha_preflight(true,true,true,false,true,1800000000LL),"Not home")==0);
    CHECK("no clock -> No clock yet",
          strcmp(ha_preflight(true,true,true,true,true,1000LL),"No clock yet")==0);
    CHECK("no key", strcmp(ha_preflight(false,true,true,true,true,1800000000LL),"No device key")==0);
    CHECK("no host/ssid", strcmp(ha_preflight(true,false,true,true,true,1800000000LL),"Lights not set up")==0);
    /* ha_away(has_ssid, connected, ssid_match): another network -> Muse passes on "off" */
    CHECK("away only on another network", ha_away(true,true,false) && !ha_away(true,true,true)
          && !ha_away(true,false,false) && !ha_away(false,true,false));
    CHECK("away words: off, never guarded light", strstr(HA_AWAY_ASK,"只关不开") && strstr(HA_AWAY_ASK,"away_off 里列好的灯")
          && strstr(HA_AWAY_ASK,"不碰没列进去"));
    CHECK("away: only an ack claims it was asked", strcmp(away_hint(MUSE_ASK_TAKEN),"Asked Muse: lights off")==0
          && strcmp(away_hint(MUSE_ASK_FAILED),"Couldn't ask Muse")==0);
    CHECK("away: sent but no ack is unknown, never \"not done\"", strcmp(away_hint(MUSE_ASK_UNKNOWN),"Lights ?")==0);
    CHECK("identity: 200 + exact proof only",
          ha_identity_ok(200, "{\"proof\": \"abc123\"}", "abc123")
          && !ha_identity_ok(200, "{\"proof\": \"other\"}", "abc123")
          && !ha_identity_ok(401, "abc123", "abc123")
          && !ha_identity_ok(-1, "", "abc123"));
    printf("RESULT %d/%d %s\n", checks-failures, checks, failures?"FAIL":"PASS");
    return failures ? 1 : 0;
}
'''


class HaClient(unittest.TestCase):
    def test_a_missing_production_function_fails_loudly(self):
        # Review 2026-12-11 #6: extraction used to return "" and the
        # suite quietly ran 7 fewer checks, still green.
        with self.assertRaises(AssertionError):
            function("static bool something_else(void)\n{ return true; }",
                     "ha_preflight")

    def test_production_ha_decisions(self):
        src = (MUSE / "stopwatch_ha.c").read_text()
        pre = function(src, "ha_preflight")
        code = ("#include <stdbool.h>\n#include <stdio.h>\n#include <string.h>\n"
                + (MUSE / "stopwatch_ha.h").read_text()
                + function(src, "skip_json_space") + "\n"
                + function(src, "json_field_is") + "\n"
                + function(src, "toggle_hint") + "\n" + pre + "\n"
                + function(src, "ha_identity_ok") + "\n"
                + re.search(r"typedef enum \{[^}]*\} muse_ask_t;", (MUSE / "muse_chat.h").read_text())[0] + "\n"
                + re.search(r"#define HA_AWAY_ASK .*", src)[0] + "\n"
                + function(src, "ha_away") + "\n" + function(src, "away_hint") + CODE_TAIL)
        with tempfile.TemporaryDirectory() as d:
            c, exe = Path(d) / "t.c", Path(d) / "t"
            c.write_text(code)
            b = subprocess.run(["cc", "-std=c11", "-Wall", "-Wextra",
                                "-Wno-unused-function",
                                "-fsanitize=address,undefined", str(c), "-o", str(exe)],
                               capture_output=True, text=True)
            self.assertEqual(b.returncode, 0, b.stderr)
            r = subprocess.run([str(exe)], capture_output=True, text=True)
            print(r.stdout)
            self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
            # the signed body the firmware actually sends must carry the budget
            self.assertIn("deadline_ms", src)
            self.assertIn("STOPWATCH_HA_DEADLINE_MS", src)
            # away: the lock is checked again before anything is asked, and
            # the toggle is never what goes out
            away = src[src.index("if (hint && away)"):src.index("memset(key, 0, sizeof(key));\n    ESP_LOGI(TAG, \"lights")]
            self.assertLess(away.index("muse_passcode_locked()"), away.index("muse_hatch_ask("))
            self.assertNotIn("home-lights/toggle", away)
            chat = (MUSE / "muse_chat_session.cpp").read_text()
            self.assertIn("ask_result(MUSE_ASK_TAKEN)", chat[chat.index("static void on_chat_ack("):][:1200])


if __name__ == "__main__":
    unittest.main(verbosity=2)
