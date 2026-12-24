#include "stopwatch_prov.h"
#include <stdio.h>
#include <string.h>
#include "cJSON.h"
#include "muse_restart.h"
#include "muse_passcode.h"
#include "nvs.h"
#include "stopwatch_ai.h"
#include "stopwatch_lock_policy.h"
#include "stopwatch_mac.h"
#include "stopwatch_proximity.h"
#include "stopwatch_stt.h"
#include "stopwatch_user.h"

static void reply(const char *s) { printf("%s\n", s); fflush(stdout); }
static bool write_allowed(void)
{
    return sw_lock_prov_write_allowed(muse_passcode_on(), muse_passcode_locked(),
                                      muse_passcode_pin_age_ms());
}

static bool host_char(unsigned char c)
{
    return (c >= 'a' && c <= 'z') || (c >= 'A' && c <= 'Z') ||
           (c >= '0' && c <= '9') || c == '.' || c == '-';
}

static bool text_ok(const char *s, size_t lo, size_t hi, bool host)
{
    if (!s) return false;
    size_t n = strlen(s);
    if (n < lo || n > hi) return false;
    for (size_t i = 0; i < n; i++) {
        unsigned char c = (unsigned char)s[i];
        if (c < 0x20 || c == 0x7f || (host && !host_char(c))) return false;
    }
    return true;
}

static bool ha_store(cJSON *j)
{
    cJSON *key = cJSON_GetObjectItemCaseSensitive(j, "key");
    cJSON *host = cJSON_GetObjectItemCaseSensitive(j, "host");
    cJSON *port = cJSON_GetObjectItemCaseSensitive(j, "port");
    cJSON *ssid = cJSON_GetObjectItemCaseSensitive(j, "ssid");
    if (!cJSON_IsString(key) || !cJSON_IsString(host) || !cJSON_IsNumber(port) || !cJSON_IsString(ssid)) return false;
    if (!text_ok(key->valuestring, 32, 128, false) || !text_ok(host->valuestring, 1, 63, true) ||
        !text_ok(ssid->valuestring, 1, 32, false) || port->valueint < 1 || port->valueint > 65535) return false;
    nvs_handle_t h;
    if (nvs_open("sw_ha", NVS_READWRITE, &h) != ESP_OK) return false;
    bool ok = nvs_set_str(h, "key", key->valuestring) == ESP_OK &&
              nvs_set_str(h, "host", host->valuestring) == ESP_OK &&
              nvs_set_str(h, "ssid", ssid->valuestring) == ESP_OK &&
              nvs_set_u16(h, "port", (uint16_t)port->valueint) == ESP_OK && nvs_commit(h) == ESP_OK;
    nvs_close(h);
    return ok;
}

static void ha_line(char *json)
{
    cJSON *j = write_allowed() ? cJSON_Parse(json) : NULL;
    bool ok = j && ha_store(j);
    if (j) {   /* wipe the key copy before the heap gets it back */
        cJSON *key = cJSON_GetObjectItemCaseSensitive(j, "key");
        if (cJSON_IsString(key)) memset(key->valuestring, 0, strlen(key->valuestring));
        cJSON_Delete(j);
    }
    reply(ok ? "SWPROV OK ha" : "SWPROV ERR ha");
}

static bool irk_write(char *rest)
{
    if (!strncmp(rest, " CLEAR ", 7)) {
        if (!sw_lock_prov_clear_allowed(muse_passcode_locked())) return false;
        const char *a = rest + 7;
        if (!strcmp(a, "all")) return stopwatch_proximity_irk_clear(-1);
        return (!strcmp(a, "0") || !strcmp(a, "1")) && stopwatch_proximity_irk_clear(a[0] - '0');
    }
    if (!write_allowed()) return false;
    if (rest[0] != ' ' || (rest[1] != '0' && rest[1] != '1') || rest[2] != ' ') return false;
    uint8_t irk[16];
    bool ok = sw_prox_parse_irk_hex(rest + 3, irk) && stopwatch_proximity_irk_set(rest[1] - '0', irk);
    memset(irk, 0, sizeof(irk));
    return ok;
}

static void irk_line(char *rest)
{
    if (!strcmp(rest, "?")) {
        bool p[2];
        stopwatch_proximity_irk_status(p);
        char out[64];
        snprintf(out, sizeof(out), "SWPROV IRK 0=%s 1=%s",
                 p[0] ? "present" : "absent", p[1] ? "present" : "absent");
        reply(out);
        return;
    }
    reply(irk_write(rest) ? "SWPROV OK irk" : "SWPROV ERR irk");
}

/* The dictation key only says whose account pays: the host is built in, so it
 * can't send what is said anywhere else. A watch with no PIN takes it too. */
static void stt_line(char *rest)
{
    if (!strcmp(rest, "?")) { reply(stopwatch_stt_ready() ? "SWPROV STT present" : "SWPROV STT absent"); return; }
    bool ok = false;
    if (!strcmp(rest, " CLEAR")) ok = sw_lock_prov_clear_allowed(muse_passcode_locked()) && stopwatch_stt_key_set(NULL);
    else if (rest[0] == ' ') ok = (write_allowed() || (!muse_passcode_on() && !muse_passcode_locked())) && stopwatch_stt_key_set(rest + 1);
    reply(ok ? "SWPROV OK stt" : "SWPROV ERR stt");
}

/* (1.2.39) The Mac that gets what is said on the quota page: it says where words go, so it needs a fresh PIN, like the IRKs. */
static void mac_line(char *rest)
{
    if (!strcmp(rest, "?")) { reply(stopwatch_mac_ready() ? "SWPROV MAC present" : "SWPROV MAC absent"); return; }
    bool ok = false;
    if (!strcmp(rest, " CLEAR")) ok = sw_lock_prov_clear_allowed(muse_passcode_locked()) && stopwatch_mac_key_set(NULL);
    else if (rest[0] == ' ') ok = write_allowed() && stopwatch_mac_key_set(rest + 1);
    reply(ok ? "SWPROV OK mac" : "SWPROV ERR mac");
}

/* Whether hold-to-talk goes to the wearer's own AI: it says where words go, so
 * turning it on needs a fresh PIN. Read at boot only, so the watch restarts. */
static void ai_line(const char *rest)
{
    if (!strcmp(rest, "?")) { reply(stopwatch_ai_on() ? "SWPROV AI on" : "SWPROV AI off"); return; }
    bool on = !strcmp(rest, " 1");
    bool ok = (on ? write_allowed() : !strcmp(rest, " 0") && sw_lock_prov_clear_allowed(muse_passcode_locked())) && stopwatch_ai_store(on);
    reply(ok ? "SWPROV OK ai" : "SWPROV ERR ai");
    if (ok) muse_restart_soon_after(MUSE_RESTART_CONSOLE, 500);   /* the answer gets out first */
}

/* The name on the rim, the time zone and the sun table. Nothing here says where
 * words go, so a watch with no PIN takes it too. Read at boot: the watch restarts. */
static void me_line(const char *rest)
{
    if (!strcmp(rest, "?")) {
        char out[96];
        snprintf(out, sizeof(out), "SWPROV ME name=%s tz=%s", stopwatch_user_name(), stopwatch_user_tz());
        reply(out);
        return;
    }
    bool ok = rest[0] == ' ' && (write_allowed() || (!muse_passcode_on() && !muse_passcode_locked())) &&
              (strcmp(rest, " CLEAR") ? stopwatch_user_store(rest + 1) : stopwatch_user_clear());
    reply(ok ? "SWPROV OK me" : "SWPROV ERR me");
    if (ok) muse_restart_soon_after(MUSE_RESTART_CONSOLE, 500);
}

bool stopwatch_prov_line(char *line)
{
    if (strncmp(line, "SWPROV", 6)) return false;
    if (!strcmp(line, "SWPROV? v1")) reply("SWPROV v1 ha=1");
    else if (!strcmp(line, "SWPROV? v1 irk")) reply(STOPWATCH_PROXIMITY_ENABLE ? "SWPROV v1 irk=1 ha=1" : "SWPROV v1 irk=0 ha=1");
    else if (!strncmp(line, "SWPROV HA ", 10)) ha_line(line + 10);
    else if (!strncmp(line, "SWPROV IRK", 10)) irk_line(line + 10);
    else if (!strncmp(line, "SWPROV STT", 10)) stt_line(line + 10);
    else if (!strncmp(line, "SWPROV MAC", 10)) mac_line(line + 10);
    else if (!strncmp(line, "SWPROV AI", 9)) ai_line(line + 9);
    else if (!strncmp(line, "SWPROV ME", 9)) me_line(line + 9);
    else if (!strcmp(line, "SWPROV RSSI 1") || !strcmp(line, "SWPROV RSSI 0")) {
        bool on = line[12] == '1', ok = !on || !muse_passcode_locked();
        if (ok) stopwatch_proximity_measure(on);
        reply(ok ? "SWPROV OK rssi" : "SWPROV ERR rssi");
    }
    else if (!strcmp(line, "SWPROV LOCKS?")) {   /* times and strengths only (stopwatch_lock_log.h): also while locked */
        char out[32];
        snprintf(out, sizeof(out), "SWPROV OK locks %d", stopwatch_proximity_print_locks());
        reply(out);
    }
    else reply("SWPROV ERR");
    return true;
}
