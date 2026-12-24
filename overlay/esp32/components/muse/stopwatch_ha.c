/* Local StopWatch lights client; see stopwatch_ha.h. Plain HTTP on the home
 * LAN: HMAC gives request auth/integrity and the identity challenge proves
 * the gateway knows the device key; it is not confidentiality, and toggle
 * responses are not signed (same floor the gateway documents). */
#include "stopwatch_ha.h"

#include <stdatomic.h>
#include <stdint.h>
#include <stdio.h>
#include <string.h>
#include <time.h>

#include "esp_http_client.h"
#include "esp_log.h"
#include "esp_random.h"
#include "freertos/FreeRTOS.h"
#include "freertos/task.h"
#include "psa/crypto.h"
#include "muse_chat.h"
#include "muse_passcode.h"
#include "muse_state.h"
#include "muse_wifi.h"
#include "nvs.h"
#include "stopwatch_keys.h"   /* sw_left_act_t; declares stopwatch_ha_lights_intent() */

static const char *TAG = "sw_ha";
static atomic_bool s_in_flight;

typedef struct { char body[1024]; int len; } resp_t;
static esp_err_t on_data(esp_http_client_event_t *e)
{
    resp_t *r = e->user_data;
    if (e->event_id == HTTP_EVENT_ON_DATA && r) {
        int n = e->data_len;
        if (r->len + n > (int)sizeof(r->body) - 1) n = (int)sizeof(r->body) - 1 - r->len;
        if (n > 0) { memcpy(r->body + r->len, e->data, n); r->len += n; r->body[r->len] = '\0'; }
    }
    return ESP_OK;
}

static void hex_of(const unsigned char *in, int n, char *out)
{
    for (int i = 0; i < n; i++) snprintf(out + 2 * i, 3, "%02x", in[i]);
}
static void sha256(const unsigned char *a, size_t na, const unsigned char *b, size_t nb, unsigned char out[32])
{
    psa_hash_operation_t op = PSA_HASH_OPERATION_INIT;
    size_t got = 0;
    psa_crypto_init();
    psa_hash_setup(&op, PSA_ALG_SHA_256);
    if (na) psa_hash_update(&op, a, na);
    if (nb) psa_hash_update(&op, b, nb);
    psa_hash_finish(&op, out, 32, &got);
}
static void hmac_hex(const char *key, const char *msg, char out[65])
{
    /* HMAC-SHA256 over PSA (mbedTLS 4 dropped mbedtls_md_hmac). */
    unsigned char k[64] = {0}, pad[64], inner[32], mac[32];
    size_t n = strlen(key);
    if (n > 64) { sha256((const unsigned char *)key, n, NULL, 0, k); }
    else memcpy(k, key, n);
    for (int i = 0; i < 64; i++) pad[i] = k[i] ^ 0x36;
    sha256(pad, 64, (const unsigned char *)msg, strlen(msg), inner);
    for (int i = 0; i < 64; i++) pad[i] = k[i] ^ 0x5c;
    sha256(pad, 64, inner, 32, mac);
    memset(k, 0, sizeof(k));
    hex_of(mac, 32, out);
}
static void rand_hex(char *out, int bytes)
{
    unsigned char b[16];
    esp_fill_random(b, bytes < 16 ? bytes : 16);
    hex_of(b, bytes < 16 ? bytes : 16, out);
}

/* GET/POST one gateway path; returns HTTP status or -1 (no reply: the
 * request may or may not have been applied). body may be NULL. */
static int request(const char *url, bool post, const char *ts, const char *nonce,
                   const char *sig, const char *body, int timeout_ms, resp_t *r)
{
    memset(r, 0, sizeof(*r));
    esp_http_client_config_t cfg = { .url = url, .event_handler = on_data, .user_data = r,
                                     .timeout_ms = timeout_ms,
                                     .method = post ? HTTP_METHOD_POST : HTTP_METHOD_GET };
    esp_http_client_handle_t c = esp_http_client_init(&cfg);
    if (!c) return -1;
    if (sig) {
        esp_http_client_set_header(c, "X-Timestamp", ts);
        esp_http_client_set_header(c, "X-Nonce", nonce);   /* also the request id */
        esp_http_client_set_header(c, "X-Signature", sig);
    }
    if (post) {
        esp_http_client_set_header(c, "Content-Type", "application/json");
        esp_http_client_set_post_field(c, body ? body : "", body ? (int)strlen(body) : 0);
    }
    esp_err_t err = esp_http_client_perform(c);
    int status = err == ESP_OK ? esp_http_client_get_status_code(c) : -1;
    esp_http_client_cleanup(c);
    return status;
}

static bool nvs_str(nvs_handle_t h, const char *k, char *out, size_t cap)
{
    size_t n = cap;
    return nvs_get_str(h, k, out, &n) == ESP_OK && out[0];
}

/* One top-level field equals one literal? The gateway sends json.dumps()
 * defaults ("state": "on"), but accept any spacing around the colon so a
 * separators change there can never silently break the hint. Its responses
 * carry each key once, with no nested state keys. value is the raw JSON
 * token, e.g. "\"on\"" or "true". */
static const char *skip_json_space(const char *at)
{
    while (*at == ' ' || *at == '\t' || *at == '\r' || *at == '\n') at++;
    return at;
}
static bool json_field_is(const char *body, const char *key, const char *value)
{
    char needle[32];
    snprintf(needle, sizeof(needle), "\"%s\"", key);
    const char *at = strstr(body, needle);
    if (!at) return false;
    at += strlen(needle);
    at = skip_json_space(at);
    if (*at++ != ':') return false;
    at = skip_json_space(at);
    size_t n = strlen(value);
    if (strncmp(at, value, n) != 0) return false;
    char c = at[n];   /* bare literals must end here ("truex" is not true) */
    return !((c >= 'a' && c <= 'z') || (c >= 'A' && c <= 'Z') ||
             (c >= '0' && c <= '9') || c == '_');
}

/* The screen hint for one toggle reply; unknown never claims a switch. */
static const char *toggle_hint(int status, const char *body)
{
    bool night = json_field_is(body, "group", "\"night\"");
    if (status < 0) return "Lights ?";   /* no reply: HA may have applied it */
    if (status == 409) return "Lights busy";   /* one in flight there; never queued */
    if (json_field_is(body, "execution", "\"unknown\"")) return "Lights ?";
    if (status != 200) return "Lights failed";   /* execution=none/503/401: truly not done */
    if (json_field_is(body, "dry_run", "true")) return "Lights dry-run";
    if (json_field_is(body, "state", "\"on\"")) return night ? "Night light on" : "Lights on";
    if (json_field_is(body, "state", "\"off\"")) return night ? "Night light off" : "Lights off";
    if (json_field_is(body, "state", "\"mixed\"")) return night ? "Night light mixed" : "Lights mixed";
    return "Lights ?";
}

/* (round-1) The double tap and the long press: only the gesture's name goes
 * to the gateway, whose rules (gateway/gesture_rules.py) pick the entities
 * and only ever turn on. NULL: the tap, exactly as before. */
static const char *gesture_name(sw_left_act_t act)
{
    return act == SW_LEFT_DOUBLE ? "double" : act == SW_LEFT_LONG ? "long" : NULL;
}

/* The screen hint for one gesture reply (pure; host-tested). Same floor as
 * toggle_hint: a switch is claimed only when the gateway re-read it on;
 * anything HA may have applied is "Lights ?". A gateway without the route
 * (404, i.e. today's) or without its config says what 1.2.37 said. */
static const char *gesture_hint(int status, const char *body)
{
    if (status < 0) return "Lights ?";   /* no reply: HA may have applied it */
    if (status == 404 || json_field_is(body, "error", "\"gesture_not_configured\"")) return "Lights gesture not set up";
    if (status == 409) return "Lights busy";
    if (json_field_is(body, "execution", "\"unknown\"")) return "Lights ?";
    if (status != 200) return "Lights failed";   /* execution none: truly not done */
    if (json_field_is(body, "dry_run", "true")) return "Lights dry-run";
    if (json_field_is(body, "result", "\"refused_night\"")) return "Night: night light only";
    if (json_field_is(body, "result", "\"refused_guard\"")) return "Guarded light stays off";
    if (json_field_is(body, "result", "\"refused_away\"")) return "Away: off only";
    /* (round-2) Some of the gesture's entities were not readable: never claim
     * they are on (a long press with a side light unavailable must not say
     * "Both groups on"). */
    if (json_field_is(body, "degraded", "true")) return "Lights ?";
    if (json_field_is(body, "result", "\"double_already_on\"")) return "Main light already on";
    if (json_field_is(body, "result", "\"long_already_on\"")) return "Both groups on";
    bool on = json_field_is(body, "state", "\"on\""), mixed = json_field_is(body, "state", "\"mixed\"");
    if (json_field_is(body, "result", "\"double_on\"")) return on ? "Main light on" : "Lights ?";
    if (json_field_is(body, "result", "\"long_on\"")) return on ? "Both groups on" : mixed ? "Lights mixed" : "Lights ?";
    return "Lights ?";
}

/* Everything decidable before any byte is sent (pure; host-tested).
 * NULL: may ask the gateway to prove itself. The SSID match alone is never
 * enough -- ha_identity_ok is the second half of the home check. */
static const char *ha_preflight(bool has_key, bool has_host, bool has_ssid,
                                bool connected, bool ssid_match, long long now)
{
    if (!has_key) return "No device key";
    if (!has_host || !has_ssid) return "Lights not set up";
    if (!connected || !ssid_match) return "Not home";
    if (now < 1700000000LL) return "No clock yet";   /* HMAC window needs real time */
    return NULL;
}
/* Connected, and to some other network than home's. No network at all is not
 * this: nothing can be asked, and nothing is kept for later. */
static bool ha_away(bool has_ssid, bool connected, bool ssid_match)
{
    return has_ssid && connected && !ssid_match;
}
/* What Muse is asked then; it runs the gateway's away-off, which can only
 * turn lights off and has nothing in it that isn't listed (muse/away-off-candidate-*). */
#define HA_AWAY_ASK "【手表左键·离家关灯】请现在执行 away_off：只关 away_off 里列好的灯。只关不开，不碰没列进去的灯和插座。做完用一句话告诉我结果。"
#define HA_AWAY_WAIT_MS 15000   /* the session may have to connect first */
static const char *away_hint(muse_ask_t r)
{
    return r == MUSE_ASK_TAKEN ? "Asked Muse: lights off" : r == MUSE_ASK_FAILED ? "Couldn't ask Muse" : "Lights ?";
}
static bool ha_identity_ok(int status, const char *body, const char *proof)
{
    return status == 200 && proof[0] && strstr(body, proof) != NULL;
}

/* The home check both requests begin with; NULL: the gateway is reachable and
 * proved it knows the device key. The caller wipes key. */
static const char *at_home(char key[129], char host[64], uint16_t *port, resp_t *r, bool *away)
{
    char ssid[33] = "";
    *port = 8765;
    nvs_handle_t h;
    if (nvs_open("sw_ha", NVS_READONLY, &h) == ESP_OK) {
        nvs_str(h, "key", key, 129);
        nvs_str(h, "host", host, 64);
        nvs_str(h, "ssid", ssid, sizeof(ssid));
        nvs_get_u16(h, "port", port);
        nvs_close(h);
    }
    muse_wifi_status_t w;
    muse_wifi_status(&w);
    if (away) *away = ha_away(ssid[0] != 0, w.state == MUSE_WIFI_CONNECTED, strcmp(w.ssid, ssid) == 0);
    const char *hint = ha_preflight(key[0] != 0, host[0] != 0, ssid[0] != 0,
                                    w.state == MUSE_WIFI_CONNECTED,
                                    strcmp(w.ssid, ssid) == 0, (long long)time(NULL));
    if (hint) return hint;
    /* Home check 2: the gateway proves it knows the device key. */
    char url[224], challenge[33], msg[80], proof[65];
    rand_hex(challenge, 16);
    snprintf(url, sizeof(url), "http://%s:%u/v1/identity?challenge=%s", host, *port, challenge);
    snprintf(msg, sizeof(msg), "stopwatch-gateway-v1\n%s", challenge);
    hmac_hex(key, msg, proof);
    int st = request(url, false, NULL, NULL, NULL, NULL, STOPWATCH_HA_IDENTITY_TIMEOUT_MS, r);
    if (ha_identity_ok(st, r->body, proof)) return NULL;
    return st <= 0 ? "Lights gateway silent" : "Not home";   /* this is the home Wi-Fi, so say which */
}

const char *stopwatch_ha_sign(const char *method, const char *path, const void *a, size_t na,
                              const void *b, size_t nb, sw_ha_signed_t *out)
{
    char key[129] = "", host[64] = "", msg[192], hash[65];
    uint16_t port;
    unsigned char digest[32];
    resp_t r;
    const char *why = at_home(key, host, &port, &r, NULL);
    if (!why) {
        sha256(a, na, b, nb, digest);
        hex_of(digest, 32, hash);
        snprintf(out->ts, sizeof(out->ts), "%lld", (long long)time(NULL));
        rand_hex(out->nonce, 16);
        snprintf(msg, sizeof(msg), "%s\n%s\n%s\n%s\n%s", method, path, out->ts, out->nonce, hash);
        hmac_hex(key, msg, out->sig);
        snprintf(out->url, sizeof(out->url), "http://%s:%u%s", host, port, path);
    }
    memset(key, 0, sizeof(key));
    return why;
}

bool stopwatch_ha_get(const char *path, char *out, size_t cap)
{
    sw_ha_signed_t q;
    resp_t r;
    if (stopwatch_ha_sign("GET", path, NULL, 0, NULL, 0, &q) || muse_passcode_locked()) return false;
    int status = request(q.url, false, q.ts, q.nonce, q.sig, NULL, STOPWATCH_HA_POST_TIMEOUT_MS, &r);
    bool ok = status == 200 && r.len > 0 && r.len < (int)sizeof(r.body) - 1 && (size_t)r.len < cap;
    if (ok) memcpy(out, r.body, (size_t)r.len + 1);
    ESP_LOGI(TAG, "%s: HTTP %d", path, status);
    return ok;
}

static void lights_task(void *arg)
{
    const char *gesture = gesture_name((sw_left_act_t)(intptr_t)arg);   /* NULL: the tap */
    char key[129] = "", host[64] = "", url[224];
    uint16_t port;
    resp_t r;
    bool away = false;
    const char *hint = at_home(key, host, &port, &r, &away);
    if (!hint && muse_passcode_locked()) hint = "Locked";   /* rechecked in-task, before the POST */
    if (!hint) {
        /* No alias, entity or time of day from the watch: the gateway
         * clock (local) picks the group, HA's actual states
         * decide on/off. The only body field is the signed relative
         * deadline; the nonce is the request id. See stopwatch_ha.h. */
        const char *path = gesture ? "/v1/home-lights/gesture" : "/v1/home-lights/toggle";
        char ts[16], nonce[33], msg[192], sig[65], body_hash[65], body[64];
        unsigned char digest[32];
        if (gesture)   /* the name is signed with the budget: the gateway reads nothing else */
            snprintf(body, sizeof(body), "{\"deadline_ms\": %d, \"gesture\": \"%s\"}", STOPWATCH_HA_DEADLINE_MS, gesture);
        else
            snprintf(body, sizeof(body), "{\"deadline_ms\": %d}", STOPWATCH_HA_DEADLINE_MS);
        sha256((const unsigned char *)body, strlen(body), NULL, 0, digest);
        hex_of(digest, 32, body_hash);
        snprintf(ts, sizeof(ts), "%lld", (long long)time(NULL));
        rand_hex(nonce, 16);
        snprintf(msg, sizeof(msg), "POST\n%s\n%s\n%s\n%s", path, ts, nonce, body_hash);
        hmac_hex(key, msg, sig);
        snprintf(url, sizeof(url), "http://%s:%u%s", host, port, path);
        int status = request(url, true, ts, nonce, sig, body, STOPWATCH_HA_POST_TIMEOUT_MS, &r);
        hint = gesture ? gesture_hint(status, r.body) : toggle_hint(status, r.body);
    }
    if (hint && away) {   /* never a toggle: from outside the key only turns off */
        if (muse_passcode_locked()) {
            hint = "Locked";
        } else if (gesture) {
            hint = "Away: off only";   /* double/long only turn on: from outside nothing is asked */
        } else {
            muse_state_set_hint("Asking Muse");
            hint = away_hint(muse_hatch_ask(HA_AWAY_ASK, HA_AWAY_WAIT_MS));
        }
    }
    memset(key, 0, sizeof(key));
    ESP_LOGI(TAG, "lights%s%s: %s", gesture ? " " : "", gesture ? gesture : "", hint);
    muse_state_set_hint(hint);
    atomic_store(&s_in_flight, false);
    vTaskDelete(NULL);
}

bool stopwatch_ha_lights_tap(void)
{
    bool was = false;
    if (!atomic_compare_exchange_strong(&s_in_flight, &was, true)) return false;
    if (xTaskCreate(lights_task, "sw_ha", 8192, NULL, 4, NULL) != pdPASS) {
        atomic_store(&s_in_flight, false);
        return false;
    }
    return true;
}

/* (round-1) The strong one: muse_input.c's weak stub ("Lights gesture not
 * set up") is what links without this file. One request in flight at most,
 * shared with the tap; a gesture while one is under way is said, not queued. */
bool stopwatch_ha_lights_intent(sw_left_act_t act)
{
    if (!gesture_name(act)) return false;
    bool was = false;
    if (!atomic_compare_exchange_strong(&s_in_flight, &was, true)) {
        muse_state_set_hint("Lights busy");
        return false;
    }
    if (xTaskCreate(lights_task, "sw_ha", 8192, (void *)(intptr_t)act, 4, NULL) != pdPASS) {
        atomic_store(&s_in_flight, false);
        muse_state_set_hint("Lights failed");   /* nothing was sent */
        return false;
    }
    return true;
}
