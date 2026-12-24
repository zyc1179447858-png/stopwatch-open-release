/* stopwatch_ai.c and stopwatch_ha.c, the production files as they are, on a
 * computer: threads for tasks, sockets for esp_http_client, and this file for
 * the voice task. tests/test_stopwatch_ai.py builds it and runs it against the
 * real gateway/gateway.py. Every fake header is "fake.h", below in FAKE. */
#include <arpa/inet.h>
#include <netdb.h>
#include <netinet/in.h>
#include <poll.h>
#include <pthread.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <strings.h>
#include <sys/socket.h>
#include <time.h>
#include <unistd.h>
#include "fake.h"
#include "stopwatch_ai.h"

/* --- settings, from the environment --- */
static const char *env(const char *k) { const char *v = getenv(k); return v ? v : ""; }
int nvs_open(const char *ns, int mode, nvs_handle_t *h) { (void)mode; *h = !strcmp(ns, "sw_ai") ? 1 : 2; return 0; }
int nvs_get_u8(nvs_handle_t h, const char *k, uint8_t *v) { (void)h; (void)k; *v = (uint8_t)atoi(env("AI_ON")); return 0; }
int nvs_set_u8(nvs_handle_t h, const char *k, uint8_t v) { (void)h; (void)k; (void)v; return 0; }
int nvs_commit(nvs_handle_t h) { (void)h; return 0; }
void nvs_close(nvs_handle_t h) { (void)h; }
int nvs_get_u16(nvs_handle_t h, const char *k, uint16_t *v) { (void)h; (void)k; *v = (uint16_t)atoi(env("HA_PORT")); return 0; }
int nvs_get_str(nvs_handle_t h, const char *k, char *out, size_t *n)
{
    (void)h;
    const char *v = env(!strcmp(k, "key") ? "HA_KEY" : !strcmp(k, "host") ? "HA_HOST" : "HA_SSID");
    if (!*v) return 1;
    snprintf(out, *n, "%s", v);
    return 0;
}
void muse_wifi_status(muse_wifi_status_t *w)
{
    memset(w, 0, sizeof(*w));
    w->state = MUSE_WIFI_CONNECTED;
    snprintf(w->ssid, sizeof(w->ssid), "%s", "home");
}
static atomic_bool s_locked, s_near = true, s_speak;
bool muse_passcode_locked(void) { return s_locked; }
bool stopwatch_proximity_owner_near(void) { return s_near; }
void stopwatch_proximity_owner_unproven(int why) { (void)why; s_locked = true; }
bool stopwatch_speak_allowed(void) { return s_speak; }
void muse_state_set_hint(const char *t) { (void)t; }
muse_ask_t muse_hatch_ask(const char *t, int ms) { (void)t; (void)ms; return MUSE_ASK_FAILED; }
void muse_hatch_tail_words(const char *s, char *out, size_t cap) { snprintf(out, cap, "%.60s", s); }
bool muse_hatch_caption_at(const char *t, size_t at, char *out, size_t cap) { (void)at; snprintf(out, cap, "%s", t); return *t; }
static char s_kept[65536];
uint32_t muse_review_turn(void) { static uint32_t n; return ++n; }
void muse_review_store_complete(uint32_t turn, const char *t, bool cut) { (void)turn; (void)cut; snprintf(s_kept, sizeof(s_kept), "%s", t); }

/* --- FreeRTOS on threads --- */
static atomic_int s_tasks;
typedef struct { void (*fn)(void *); void *arg; } start_t;
static void *run(void *p) { start_t s = *(start_t *)p; free(p); s.fn(s.arg); return NULL; }
int xTaskCreate(void (*fn)(void *), const char *n, uint32_t stack, void *arg, int prio, void *h)
{
    (void)n; (void)stack; (void)prio; (void)h;
    if (atoi(env("NO_TASK"))) return 0;
    start_t *s = malloc(sizeof(*s)); *s = (start_t){ fn, arg };
    pthread_t t; s_tasks++;
    pthread_create(&t, NULL, run, s); pthread_detach(t);
    return 1;
}
void vTaskDelete(void *t) { (void)t; s_tasks--; pthread_exit(NULL); }
void vTaskDelay(int ms) { usleep((useconds_t)ms * 1000); }
SemaphoreHandle_t xSemaphoreCreateMutex(void) { pthread_mutex_t *m = malloc(sizeof(*m)); pthread_mutex_init(m, NULL); return m; }
int xSemaphoreTake(SemaphoreHandle_t m, int t) { (void)t; return !pthread_mutex_lock(m); }
int xSemaphoreGive(SemaphoreHandle_t m) { return !pthread_mutex_unlock(m); }
struct sb { pthread_mutex_t m; uint8_t *b; size_t cap, at, n; };
StreamBufferHandle_t xStreamBufferCreateWithCaps(size_t cap, size_t trig, int caps)
{
    (void)trig; (void)caps;
    struct sb *s = calloc(1, sizeof(*s)); pthread_mutex_init(&s->m, NULL); s->b = malloc(cap); s->cap = cap; return s;
}
size_t xStreamBufferSpacesAvailable(StreamBufferHandle_t s) { pthread_mutex_lock(&s->m); size_t r = s->cap - s->n; pthread_mutex_unlock(&s->m); return r; }
int xStreamBufferIsEmpty(StreamBufferHandle_t s) { return xStreamBufferSpacesAvailable(s) == s->cap; }
int xStreamBufferReset(StreamBufferHandle_t s) { pthread_mutex_lock(&s->m); s->at = s->n = 0; pthread_mutex_unlock(&s->m); return 1; }
size_t xStreamBufferSend(StreamBufferHandle_t s, const void *p, size_t n, int t)
{
    (void)t; pthread_mutex_lock(&s->m);
    if (n > s->cap - s->n) n = s->cap - s->n;
    for (size_t i = 0; i < n; i++) s->b[(s->at + s->n++) % s->cap] = ((const uint8_t *)p)[i];
    pthread_mutex_unlock(&s->m); return n;
}
size_t xStreamBufferReceive(StreamBufferHandle_t s, void *p, size_t n, int t)
{
    for (;; t -= 5) {
        pthread_mutex_lock(&s->m);
        if (s->n || t <= 0) break;
        pthread_mutex_unlock(&s->m); usleep(5000);
    }
    if (n > s->n) n = s->n;
    for (size_t i = 0; i < n; i++) { ((uint8_t *)p)[i] = s->b[s->at]; s->at = (s->at + 1) % s->cap; s->n--; }
    pthread_mutex_unlock(&s->m); return n;
}
int64_t esp_timer_get_time(void) { struct timespec t; clock_gettime(CLOCK_MONOTONIC, &t); return t.tv_sec * 1000000LL + t.tv_nsec / 1000; }
void esp_fill_random(void *p, size_t n) { arc4random_buf(p, n); }

/* --- SHA-256 --- */
static uint32_t ror(uint32_t x, int n) { return x >> n | x << (32 - n); }
static void block(uint32_t h[8], const uint8_t *p)
{
    static uint32_t k[64];
    if (!k[0]) {   /* cube roots of the first 64 primes */
        for (int n = 2, i = 0; i < 64; n++) {
            bool prime = true;
            for (int d = 2; d * d <= n; d++) if (n % d == 0) prime = false;
            if (!prime) continue;
            unsigned __int128 lo = 0, hi = (unsigned __int128)8 << 32, want = (unsigned __int128)n << 96;
            while (hi - lo > 1) { unsigned __int128 m = (lo + hi) / 2; if (m * m * m <= want) lo = m; else hi = m; }
            k[i++] = (uint32_t)lo;
        }
    }
    uint32_t w[64], v[8];
    for (int i = 0; i < 16; i++) w[i] = (uint32_t)p[4*i] << 24 | (uint32_t)p[4*i+1] << 16 | (uint32_t)p[4*i+2] << 8 | p[4*i+3];
    for (int i = 16; i < 64; i++) w[i] = w[i-16] + w[i-7] + (ror(w[i-15],7) ^ ror(w[i-15],18) ^ w[i-15] >> 3) + (ror(w[i-2],17) ^ ror(w[i-2],19) ^ w[i-2] >> 10);
    memcpy(v, h, 32);
    for (int i = 0; i < 64; i++) {
        uint32_t a = v[7] + (ror(v[4],6) ^ ror(v[4],11) ^ ror(v[4],25)) + ((v[4] & v[5]) ^ (~v[4] & v[6])) + k[i] + w[i];
        uint32_t b = (ror(v[0],2) ^ ror(v[0],13) ^ ror(v[0],22)) + ((v[0] & v[1]) ^ (v[0] & v[2]) ^ (v[1] & v[2]));
        memmove(v + 1, v, 28); v[4] += a; v[0] = a + b;
    }
    for (int i = 0; i < 8; i++) h[i] += v[i];
}
int psa_crypto_init(void) { return 0; }
int psa_hash_setup(psa_hash_operation_t *o, int alg)
{
    static const uint32_t h[8] = { 0x6a09e667, 0xbb67ae85, 0x3c6ef372, 0xa54ff53a, 0x510e527f, 0x9b05688c, 0x1f83d9ab, 0x5be0cd19 };
    (void)alg; memcpy(o->h, h, 32); o->n = 0; return 0;
}
int psa_hash_update(psa_hash_operation_t *o, const uint8_t *p, size_t n)
{
    while (n--) { o->b[o->n++ % 64] = *p++; if (o->n % 64 == 0) block(o->h, o->b); }
    return 0;
}
int psa_hash_finish(psa_hash_operation_t *o, uint8_t *out, size_t cap, size_t *got)
{
    uint64_t bits = o->n * 8; uint8_t x = 0x80;
    (void)cap; psa_hash_update(o, &x, 1); x = 0;
    while (o->n % 64 != 56) psa_hash_update(o, &x, 1);
    for (int i = 7; i >= 0; i--) { x = (uint8_t)(bits >> 8 * i); psa_hash_update(o, &x, 1); }
    for (int i = 0; i < 32; i++) out[i] = (uint8_t)(o->h[i / 4] >> (24 - 8 * (i % 4)));
    *got = 32; return 0;
}

/* --- esp_http_client, plain HTTP --- */
struct http { esp_http_client_config_t cfg; char head[2048], in[4096], path[256], host[64]; size_t hn, in_n; int port, fd, status; int64_t length, seen; bool headed; const char *post; int post_n; };
esp_http_client_handle_t esp_http_client_init(const esp_http_client_config_t *c)
{
    struct http *h = calloc(1, sizeof(*h)); h->cfg = *c; h->fd = -1; h->status = -1;
    if (sscanf(c->url, "http://%63[^:]:%d%255[^\n]", h->host, &h->port, h->path) != 3) { free(h); return NULL; }
    return h;
}
int esp_http_client_set_header(esp_http_client_handle_t h, const char *k, const char *v) { h->hn += (size_t)snprintf(h->head + h->hn, sizeof(h->head) - h->hn, "%s: %s\r\n", k, v); return 0; }
int esp_http_client_set_post_field(esp_http_client_handle_t h, const char *p, int n) { h->post = p; h->post_n = n; return 0; }
int esp_http_client_set_timeout_ms(esp_http_client_handle_t h, int ms) { h->cfg.timeout_ms = ms; return 0; }
int esp_http_client_write(esp_http_client_handle_t h, const char *p, int n) { return (int)send(h->fd, p, (size_t)n, 0); }
int esp_http_client_open(esp_http_client_handle_t h, int len)
{
    struct sockaddr_in a = { .sin_family = AF_INET, .sin_port = htons((uint16_t)h->port) };
    inet_pton(AF_INET, h->host, &a.sin_addr);
    h->fd = socket(AF_INET, SOCK_STREAM, 0);
    if (connect(h->fd, (void *)&a, sizeof(a))) return -1;
    char t[2600]; int n = snprintf(t, sizeof(t), "%s %s HTTP/1.1\r\nHost: %s\r\nContent-Length: %d\r\n%s\r\n", h->cfg.method == HTTP_METHOD_POST ? "POST" : "GET", h->path, h->host, len, h->head);
    return send(h->fd, t, (size_t)n, 0) == n ? 0 : -1;
}
static int more(struct http *h, void *p, size_t n)
{
    struct pollfd f = { h->fd, POLLIN, 0 };
    if (poll(&f, 1, h->cfg.timeout_ms) == 0) return -ESP_ERR_HTTP_EAGAIN;
    return (int)recv(h->fd, p, n, 0);
}
int64_t esp_http_client_fetch_headers(esp_http_client_handle_t h)
{
    char *end;
    while (!(h->in[h->in_n] = 0, end = strstr(h->in, "\r\n\r\n"))) {
        int n = more(h, h->in + h->in_n, sizeof(h->in) - 1 - h->in_n);
        if (n == -ESP_ERR_HTTP_EAGAIN) return n;
        if (n <= 0) return -1;
        h->in_n += (size_t)n;
    }
    h->status = atoi(h->in + 9);
    char *l = strcasestr(h->in, "content-length:");
    h->length = l ? atoll(l + 15) : 0;
    size_t used = (size_t)(end + 4 - h->in);
    memmove(h->in, end + 4, h->in_n -= used);
    return h->length;
}
int esp_http_client_read(esp_http_client_handle_t h, char *out, int len)
{
    int n;
    if (h->seen >= h->length) return 0;
    if (h->in_n) { n = len < (int)h->in_n ? len : (int)h->in_n; memcpy(out, h->in, (size_t)n); memmove(h->in, h->in + n, h->in_n -= (size_t)n); }
    else if ((n = more(h, out, (size_t)len)) <= 0) return n == 0 ? -1 : n;
    h->seen += n; return n;
}
int esp_http_client_get_status_code(esp_http_client_handle_t h) { return h->status; }
int esp_http_client_cleanup(esp_http_client_handle_t h) { if (h->fd >= 0) close(h->fd); free(h); return 0; }
int esp_http_client_perform(esp_http_client_handle_t h)
{
    if (esp_http_client_open(h, h->post_n) || (h->post_n && esp_http_client_write(h, h->post, h->post_n) != h->post_n) || esp_http_client_fetch_headers(h) < 0) return -1;
    char b[512]; int n;
    while ((n = esp_http_client_read(h, b, sizeof(b))) > 0)
        if (h->cfg.event_handler) { esp_http_client_event_t e = { HTTP_EVENT_ON_DATA, b, n, h->cfg.user_data }; h->cfg.event_handler(&e); }
    return n < 0 ? -1 : 0;
}

/* --- the voice task: "say SECONDS", "cancel", "reply" (until it ends), "wait MS", "hush", and the switches --- */
static void reply(void)
{
    static const char *const NAME[] = { "none", "HEARD", "REPLY", "DONE", "ERROR", "SENT" };
    int16_t pcm[320]; char text[96], page[4096]; size_t played = 0; long long sum = 0; bool end = false;
    for (int64_t t0 = esp_timer_get_time(); esp_timer_get_time() - t0 < 60000000;) {
        muse_hatch_ev_t e;
        while ((e = stopwatch_ai_event(text, sizeof(text)))) {
            printf("%s %s\n", NAME[e], e == MUSE_HATCH_EV_REPLY && stopwatch_ai_caption(page, sizeof(page)) ? page : text);
            if (e == MUSE_HATCH_EV_ERROR) return;
            if (e == MUSE_HATCH_EV_DONE) end = true;
        }
        size_t n = stopwatch_ai_read(pcm, 320, end ? 0 : 20);
        for (size_t i = 0; i < n; i++) sum += abs(pcm[i]);
        played += n;
        if (n) usleep((useconds_t)(n * 1000000 / 16000 / 8));   /* said eight times as fast */
        if (!n && end) { int m; float p = stopwatch_ai_progress(played, &m); printf("SOUND %zu %lld %.2f %d\n", played, played ? sum / (long long)played : 0, p, m); return; }
    }
    printf("STUCK\n");
}
int main(int argc, char **argv)
{
    s_speak = atoi(env("SPEAK"));
    stopwatch_ai_init();
    for (int i = 1; i < argc; i++) {
        const char *a = argv[i];
        if (!strcmp(a, "say")) {
            size_t n = (size_t)(atof(argv[++i]) * 16000);
            int16_t pcm[320];
            stopwatch_ai_begin();
            for (size_t k = 0; k < n; k += 320) { for (int j = 0; j < 320; j++) pcm[j] = (int16_t)(k + (size_t)j); if (stopwatch_ai_audio(pcm, 320) != 320) printf("SHORT\n"); }
            stopwatch_ai_end();
        } else if (!strcmp(a, "reply")) reply();
        else if (!strcmp(a, "cancel")) stopwatch_ai_cancel();
        else if (!strcmp(a, "wait")) usleep((useconds_t)atoi(argv[++i]) * 1000);
        else if (!strcmp(a, "hush")) printf("HUSH %d\n", stopwatch_ai_hush());
        else if (!strcmp(a, "lock")) s_locked = true;
        else if (!strcmp(a, "away")) s_near = false;
        else if (!strcmp(a, "heard")) { char t[4096]; printf("WHOLE %s\n", stopwatch_ai_heard(t, sizeof(t)) ? t : "-"); }
        else if (!strcmp(a, "kept")) printf("KEPT %s\n", s_kept);
        else if (!strcmp(a, "on")) printf("ON %d\n", stopwatch_ai_on());
    }
    for (int i = 0; s_tasks && i < 200; i++) usleep(50000);
    printf("TASKS %d\n", (int)s_tasks);
    return 0;
}
