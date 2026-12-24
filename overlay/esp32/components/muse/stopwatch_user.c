#include "stopwatch_user.h"
#include <stdint.h>
#include <string.h>
#include "cJSON.h"
#include "nvs.h"
#include "stopwatch_deco_core.h"
#include "stopwatch_user_config.h"

#define NS "sw_me"
#define NAME_MAX_LEN 9      /* a Chinese character counts as two */
#define NAME_MAX_BYTES 13   /* four of them, three bytes each, and a capital */
#define TZ_MAX_LEN 48

static char s_name[NAME_MAX_BYTES + 1] = SW_USER_NAME;
static char s_tz[TZ_MAX_LEN + 1] = SW_USER_TZ;

static bool name_ok(const char *s)
{
    int n = 0;
    for (; *s; s++) {
        unsigned char a = (unsigned char)s[0];
        if ((a >= 'A' && a <= 'Z') || (a >= '0' && a <= '9')) { n++; continue; }
        if (a < 0xE4 || a > 0xE9 || ((unsigned char)s[1] & 0xC0) != 0x80 || ((unsigned char)s[2] & 0xC0) != 0x80) return false;
        unsigned c = (a & 0x0Fu) << 12 | ((unsigned char)s[1] & 0x3Fu) << 6 | ((unsigned char)s[2] & 0x3Fu);
        if (c < 0x4E00 || c > 0x9FFF) return false;
        n += 2;
        s += 2;
    }
    return n <= NAME_MAX_LEN;
}

static bool tz_ok(const char *s)
{
    size_t n = strlen(s);
    bool digit = false;
    if (n < 3 || n > TZ_MAX_LEN) return false;
    for (size_t i = 0; i < n; i++) {
        char c = s[i];
        bool num = c >= '0' && c <= '9';
        if (!num && !(c >= 'A' && c <= 'Z') && !(c >= 'a' && c <= 'z') && !strchr("<>+-:,./", c)) return false;
        digit |= num;
    }
    return digit;
}

static bool sun_ok(const short sun[12][2])
{
    for (int i = 0; i < 12; i++) {
        if (sun[i][0] < 0 || sun[i][0] > sun[i][1] || sun[i][1] > 1440) return false;
    }
    return true;
}

static bool sun_read(const cJSON *j, short sun[12][2])
{
    if (!cJSON_IsArray(j) || cJSON_GetArraySize(j) != 12) return false;
    for (int i = 0; i < 12; i++) {
        const cJSON *day = cJSON_GetArrayItem(j, i);
        if (!cJSON_IsArray(day) || cJSON_GetArraySize(day) != 2) return false;
        for (int k = 0; k < 2; k++) {
            const cJSON *v = cJSON_GetArrayItem(day, k);
            if (!cJSON_IsNumber(v) || v->valuedouble < 0 || v->valuedouble > 1440) return false;
            sun[i][k] = (short)v->valueint;
        }
    }
    return sun_ok((const short (*)[2])sun);
}

void stopwatch_user_init(void)
{
    nvs_handle_t h;
    if (nvs_open(NS, NVS_READONLY, &h) != ESP_OK) return;
    char name[sizeof(s_name)], tz[sizeof(s_tz)];
    short sun[12][2];
    size_t n = sizeof(name);
    if (nvs_get_str(h, "name", name, &n) == ESP_OK && name_ok(name)) strcpy(s_name, name);
    n = sizeof(tz);
    if (nvs_get_str(h, "tz", tz, &n) == ESP_OK && tz_ok(tz)) strcpy(s_tz, tz);
    n = sizeof(sun);
    if (nvs_get_blob(h, "sun", sun, &n) == ESP_OK && n == sizeof(sun) && sun_ok((const short (*)[2])sun)) sw_sun_set((const short (*)[2])sun);
    nvs_close(h);
}

static bool s_lvbu = true;
void stopwatch_user_lvbu(bool up) { s_lvbu = up; }
const char *stopwatch_user_name(void) { return !s_lvbu && !strcmp(s_name, "吕布") ? "STOPWATCH" : s_name; }
const char *stopwatch_user_tz(void) { return s_tz; }

bool stopwatch_user_store(const char *json)
{
    cJSON *j = cJSON_Parse(json);
    const cJSON *name = cJSON_GetObjectItemCaseSensitive(j, "name"), *tz = cJSON_GetObjectItemCaseSensitive(j, "tz"),
                *sun = cJSON_GetObjectItemCaseSensitive(j, "sun");
    short table[12][2];
    bool ok = cJSON_IsObject(j) && (name || tz || sun) && cJSON_GetArraySize(j) == !!name + !!tz + !!sun &&
              (!name || (cJSON_IsString(name) && name_ok(name->valuestring))) &&
              (!tz || (cJSON_IsString(tz) && tz_ok(tz->valuestring))) && (!sun || sun_read(sun, table));
    nvs_handle_t h;
    if (ok && (ok = nvs_open(NS, NVS_READWRITE, &h) == ESP_OK)) {
        ok = (!name || nvs_set_str(h, "name", name->valuestring) == ESP_OK) &&
             (!tz || nvs_set_str(h, "tz", tz->valuestring) == ESP_OK) &&
             (!sun || nvs_set_blob(h, "sun", table, sizeof(table)) == ESP_OK) && nvs_commit(h) == ESP_OK;
        nvs_close(h);
    }
    cJSON_Delete(j);
    return ok;
}

bool stopwatch_user_clear(void)
{
    nvs_handle_t h;
    if (nvs_open(NS, NVS_READWRITE, &h) != ESP_OK) return false;
    bool ok = nvs_erase_all(h) == ESP_OK && nvs_commit(h) == ESP_OK;
    nvs_close(h);
    return ok;
}
