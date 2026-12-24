/* Host behaviour tests for the StopWatch lock policy, compiled against
 * the production sources (see test_stopwatch_lock_policy.py). */
#include <stdio.h>
#include <string.h>
#include "stopwatch_lock_policy.h"
#include "muse_passcode_core.h"
#include "stopwatch_prox_core.h"

static int checks, failures;
#define CHECK(cond) do { checks++; if (!(cond)) { failures++; \
    printf("FAIL %s:%d %s\n", __FILE__, __LINE__, #cond); } } while (0)
static bool empty(const char *s) { return s && !s[0]; }

static void test_face(void)
{
    /* Locked, no home: caption/review/hint text must not reach a label. */
    CHECK(empty(sw_lock_face_text(true, "turn caption")));
    CHECK(empty(sw_lock_face_text(true, "review page")));
    CHECK(empty(sw_lock_face_text(true, "lights hint")));
    CHECK(empty(sw_lock_face_text(true, NULL)));
    CHECK(!sw_lock_presence_shown(true));
    CHECK(!sw_lock_server_text(true, true, true));
    /* Unlocked: unchanged. */
    CHECK(!strcmp(sw_lock_face_text(false, "turn caption"), "turn caption"));
    CHECK(sw_lock_face_text(false, NULL) == NULL);
    CHECK(sw_lock_presence_shown(false));
    CHECK(sw_lock_server_text(false, true, true));
    CHECK(!sw_lock_server_text(false, false, true));
    CHECK(!sw_lock_server_text(false, true, false));
}

static void test_prov(void)
{
    CHECK(!sw_lock_prov_write_allowed(false, false, -1));       /* no PIN: no planting */
    CHECK(!sw_lock_prov_write_allowed(true, true, 0));          /* locked */
    CHECK(!sw_lock_prov_write_allowed(true, false, -1));        /* never entered this boot */
    CHECK(!sw_lock_prov_write_allowed(true, false, SW_LOCK_PROV_FRESH_MS + 1));  /* stale unlock */
    CHECK(sw_lock_prov_write_allowed(true, false, 0));
    CHECK(sw_lock_prov_write_allowed(true, false, SW_LOCK_PROV_FRESH_MS));
    CHECK(sw_lock_prov_clear_allowed(false));
    CHECK(!sw_lock_prov_clear_allowed(true));
    CHECK(sw_lock_clear_irk_on_set(false));                      /* first set wipes planted IRKs */
    CHECK(!sw_lock_clear_irk_on_set(true));                      /* a change keeps them */
}

static void test_console(void)
{
    const char *denied[] = { "ptt=1", "chat=hi", "chat+=hi", "call", "shot", "shot.last",
        "shot.rows=0,9", "ui.dump", "tap=pass.1", "tap=pass.swipe.1,2", "press=1,2",
        "touch=1,2", "key=talk", "key=speaker", "page=settings", "swipe=left", "drag=1,2,3,4,5",
        "options.select=1,0", "options", "call.last?", "SWPROX", "setup.reset", "pair.confirm", "sub=text", "face=thinking",
        "dev=1", "power.reset", "restart", "pass clear", "wifi_ssid=x", "anything-unknown", "" };
    for (size_t i = 0; i < sizeof(denied)/sizeof(denied[0]); i++) {
        CHECK(!sw_lock_console_allowed(true, denied[i]));
        CHECK(sw_lock_console_allowed(false, denied[i]));
    }
    const char *allowed[] = { "status", "pass", "pass lock", "voice?", "wake?", "wake",
        "call?", "power", "tasks", "guard?", "version", "dev?",
        "ptt=0", "chat.cancel", "call=0" };
    for (size_t i = 0; i < sizeof(allowed)/sizeof(allowed[0]); i++)
        CHECK(sw_lock_console_allowed(true, allowed[i]));
    CHECK(!sw_lock_console_allowed(true, NULL));
    CHECK(!sw_lock_console_key_allowed(true, 'd'));   /* talk down */
    CHECK(!sw_lock_console_key_allowed(true, 'p'));   /* screenshot */
    CHECK(!sw_lock_console_key_allowed(true, 'm'));
    CHECK(!sw_lock_console_key_allowed(true, 'a'));
    CHECK(!sw_lock_console_key_allowed(true, 's'));
    CHECK(sw_lock_console_key_allowed(true, 'u'));    /* release only closes the mic */
    CHECK(sw_lock_console_key_allowed(true, 'w'));
    CHECK(sw_lock_console_key_allowed(true, 'z'));
    CHECK(sw_lock_console_key_allowed(false, 'd'));
}

#define MIN_MS 60000LL
static muse_pass_t unlocked(int mode)
{
    muse_pass_t p; muse_pass_init(&p, NULL, 0);
    p.rec.on = 1; p.rec.lock = (uint8_t)mode; p.locked = false;
    return p;
}
static void test_prox(void)
{
    /* Core: busy turn (not a call) past absence and the 12 h cap: no lock. */
    sw_prox_core_t c; sw_prox_core_pin_unlocked(&c, 0);
    CHECK(sw_prox_core_tick(&c, SW_PROX_GRACE_MS + SW_PROX_HARD_LOCK_MS + 1, true, true) == SW_PROX_HOLD);
    CHECK(sw_prox_core_tick(&c, SW_PROX_MAX_UNLOCK_MS + MIN_MS, true, true) == SW_PROX_HOLD);
    CHECK(sw_prox_core_tick(&c, SW_PROX_MAX_UNLOCK_MS + MIN_MS, false, true) == SW_PROX_LOCK);
    /* Core: scan unavailable is not absence; recovery gets a fresh clock. */
    sw_prox_core_pin_unlocked(&c, 0);
    int64_t t = SW_PROX_GRACE_MS + SW_PROX_HARD_LOCK_MS + 5000;
    CHECK(sw_prox_core_tick(&c, t, false, false) == SW_PROX_INACTIVE);
    bool none[2] = { false, false }; int rssi[2] = { 0, 0 };
    CHECK(sw_prox_core_observe(&c, t + 2000, none, rssi, false, false) == SW_PROX_INACTIVE);
    CHECK(sw_prox_core_tick(&c, t + 3000, false, true) == SW_PROX_HOLD);
    CHECK(sw_prox_core_observe(&c, t + 5000, none, rssi, false, true) == SW_PROX_HOLD);
    CHECK(sw_prox_core_tick(&c, t + 2000 + SW_PROX_HARD_LOCK_MS, false, true) == SW_PROX_LOCK);
    /* Nobody judged absent yet: the hard deadline alone is no evidence. */
    sw_prox_core_pin_unlocked(&c, 0);
    CHECK(sw_prox_core_tick(&c, SW_PROX_GRACE_MS + 1, false, true) == SW_PROX_INACTIVE);
    /* Looked for and not there: locks on the proximity clock. */
    CHECK(sw_prox_core_observe(&c, SW_PROX_GRACE_MS + 2, none, rssi, false, true) == SW_PROX_LOCK);
    /* The cap needs no working scan. */
    sw_prox_core_pin_unlocked(&c, 0);
    CHECK(sw_prox_core_tick(&c, SW_PROX_MAX_UNLOCK_MS - 1, false, false) == SW_PROX_INACTIVE);
    CHECK(sw_prox_core_tick(&c, SW_PROX_MAX_UNLOCK_MS, false, false) == SW_PROX_LOCK);
    CHECK(sw_prox_core_tick(&c, SW_PROX_MAX_UNLOCK_MS, true, false) != SW_PROX_LOCK);

    /* Merge: HOLD records the dark screen; disarm later still locks. */
    muse_pass_t p = unlocked(MUSE_PASS_LOCK_AFTER_5_MIN);
    sw_lock_screen_off(&p, 0, false, SW_PROX_HOLD);
    CHECK(p.dark && !p.locked);
    CHECK(!sw_lock_tick(&p, 6 * MIN_MS, 0, false, false, SW_PROX_HOLD) && !p.locked);
    CHECK(sw_lock_tick(&p, 6 * MIN_MS, 0, false, false, SW_PROX_INACTIVE) && p.locked);
    /* Immediate mode held by proximity: INACTIVE in the dark locks at once. */
    p = unlocked(MUSE_PASS_LOCK_SCREEN_OFF);
    sw_lock_screen_off(&p, 0, false, SW_PROX_HOLD);
    CHECK(p.dark && !p.locked);
    CHECK(sw_lock_tick(&p, MIN_MS, 0, false, false, SW_PROX_INACTIVE) && p.locked);
    /* Wake after the held 5 minutes, proximity gone: locked before a frame. */
    p = unlocked(MUSE_PASS_LOCK_AFTER_5_MIN);
    sw_lock_screen_off(&p, 0, false, SW_PROX_HOLD);
    CHECK(sw_lock_screen_on(&p, 6 * MIN_MS, false, SW_PROX_INACTIVE) && p.locked && !p.dark);
    p = unlocked(MUSE_PASS_LOCK_AFTER_5_MIN);
    sw_lock_screen_off(&p, 0, false, SW_PROX_HOLD);
    CHECK(!sw_lock_screen_on(&p, 4 * MIN_MS, false, SW_PROX_INACTIVE) && !p.locked && !p.dark);
    /* Wake while near: no lock, dark cleared (not swallowed). */
    p = unlocked(MUSE_PASS_LOCK_SCREEN_OFF);
    sw_lock_screen_off(&p, 0, false, SW_PROX_HOLD);
    CHECK(!sw_lock_screen_on(&p, 6 * MIN_MS, false, SW_PROX_HOLD) && !p.locked && !p.dark);
    /* Busy never locks: proximity LOCK, or a lapsed dark screen. */
    p = unlocked(MUSE_PASS_LOCK_AFTER_5_MIN);
    CHECK(!sw_lock_tick(&p, 0, 0, false, true, SW_PROX_LOCK) && !p.locked);
    sw_lock_screen_off(&p, 0, false, SW_PROX_INACTIVE);
    CHECK(!sw_lock_tick(&p, 6 * MIN_MS, 0, false, true, SW_PROX_INACTIVE) && !p.locked);
    CHECK(sw_lock_tick(&p, 6 * MIN_MS, 0, false, false, SW_PROX_INACTIVE) && p.locked);
    /* Scan unavailable fallback: INACTIVE dark locks at 5 min, not before. */
    p = unlocked(MUSE_PASS_LOCK_AFTER_5_MIN);
    sw_lock_screen_off(&p, 0, false, SW_PROX_INACTIVE);
    CHECK(!sw_lock_tick(&p, 5 * MIN_MS - 1000, 0, false, false, SW_PROX_INACTIVE));
    CHECK(sw_lock_tick(&p, 5 * MIN_MS, 0, false, false, SW_PROX_INACTIVE) && p.locked);
    /* Press: held dark screen, proximity gone past due. */
    p = unlocked(MUSE_PASS_LOCK_AFTER_5_MIN);
    sw_lock_screen_off(&p, 0, false, SW_PROX_HOLD);
    CHECK(!sw_lock_press(&p, 6 * MIN_MS, false, SW_PROX_HOLD) && !p.locked);
    CHECK(sw_lock_press(&p, 6 * MIN_MS, false, SW_PROX_INACTIVE) && p.locked);
    /* This board's fresh default: After 5 min (4:59 open, 5:00 locked). */
    muse_pass_init(&p, NULL, 0); sw_lock_fresh_default(&p);
    p.rec.on = 1; p.locked = false;
    sw_lock_screen_off(&p, 0, false, SW_PROX_INACTIVE);
    CHECK(!p.locked);
    CHECK(!sw_lock_tick(&p, 5 * MIN_MS - 1000, 0, false, false, SW_PROX_INACTIVE));
    CHECK(sw_lock_tick(&p, 5 * MIN_MS, 0, false, false, SW_PROX_INACTIVE) && p.locked);
}

/* The absolute 12 h: from the PIN, whatever Bluetooth, IRKs or the scan do. */
static void test_cap(void)
{
    const int64_t H = 60 * MIN_MS;
    CHECK(SW_LOCK_MAX_UNLOCK_MS == 12 * H);
    CHECK(!sw_lock_cap_due(true, false, 12 * H - 1, false, false));
    CHECK(sw_lock_cap_due(true, false, 12 * H, false, false));
    CHECK(!sw_lock_cap_due(true, false, 12 * H, true, false));      /* a turn finishes first */
    CHECK(!sw_lock_cap_due(true, false, 12 * H + SW_LOCK_CAP_BUSY_MS - 1, true, false));
    CHECK(sw_lock_cap_due(true, false, 12 * H + SW_LOCK_CAP_BUSY_MS, true, false));   /* but not for ever */
    /* (1.2.37) A call is never locked, however long past the cap; the first
     * decision after the hang-up locks. */
    CHECK(!sw_lock_cap_due(true, false, 12 * H, true, true));
    CHECK(!sw_lock_cap_due(true, false, 12 * H + SW_LOCK_CAP_BUSY_MS, true, true));
    CHECK(!sw_lock_cap_due(true, false, 48 * H, true, true));
    CHECK(sw_lock_cap_due(true, false, 48 * H, false, false));
    CHECK(!sw_lock_cap_due(false, false, 13 * H, false, false));    /* no PIN set */
    CHECK(!sw_lock_cap_due(true, true, 13 * H, false, false));      /* locked already */
    CHECK(!sw_lock_cap_due(true, false, -1, false, false));
}

/* (1.2.37) Nothing locks in a call: screen-on and a press take busy now. */
static void test_no_lock_in_call(void)
{
    /* Dark 6 min (after_due), a call lights it: no lock under the call. */
    muse_pass_t p = unlocked(MUSE_PASS_LOCK_AFTER_5_MIN);
    sw_lock_screen_off(&p, 0, false, SW_PROX_INACTIVE);
    CHECK(!sw_lock_screen_on(&p, 6 * MIN_MS, true, SW_PROX_INACTIVE) && !p.locked && !p.dark && !p.after_due);
    /* ...and nothing left over locks it on the next tick of that call or after it. */
    CHECK(!sw_lock_tick(&p, 7 * MIN_MS, 0, false, true, SW_PROX_INACTIVE) && !p.locked);
    CHECK(!sw_lock_tick(&p, 7 * MIN_MS, 0, false, false, SW_PROX_INACTIVE) && !p.locked);
    /* The next screen-off after the call counts again from there. */
    sw_lock_screen_off(&p, 8 * MIN_MS, false, SW_PROX_INACTIVE);
    CHECK(!sw_lock_tick(&p, 13 * MIN_MS - 1000, 0, false, false, SW_PROX_INACTIVE));
    CHECK(sw_lock_tick(&p, 13 * MIN_MS, 0, false, false, SW_PROX_INACTIVE) && p.locked);
    /* Immediate mode held dark by proximity, a call lights it: no lock. */
    p = unlocked(MUSE_PASS_LOCK_SCREEN_OFF);
    sw_lock_screen_off(&p, 0, false, SW_PROX_HOLD);
    CHECK(!sw_lock_screen_on(&p, MIN_MS, true, SW_PROX_INACTIVE) && !p.locked);
    /* Proximity says LOCK at screen-on during a call: still no lock. */
    p = unlocked(MUSE_PASS_LOCK_AFTER_5_MIN);
    CHECK(!sw_lock_screen_on(&p, MIN_MS, true, SW_PROX_LOCK) && !p.locked);
    /* A press in a call (hang-up, lights): never locks, held dark or LOCK. */
    p = unlocked(MUSE_PASS_LOCK_AFTER_5_MIN);
    sw_lock_screen_off(&p, 0, false, SW_PROX_HOLD);
    CHECK(!sw_lock_press(&p, 6 * MIN_MS, true, SW_PROX_INACTIVE) && !p.locked);
    CHECK(!sw_lock_press(&p, 6 * MIN_MS, true, SW_PROX_LOCK) && !p.locked);
    /* The same press out of a call still locks (unchanged). */
    CHECK(sw_lock_press(&p, 6 * MIN_MS, false, SW_PROX_INACTIVE) && p.locked);
    /* Locked stays locked: busy never unlocks, nor does HOLD. */
    CHECK(sw_lock_screen_on(&p, 7 * MIN_MS, true, SW_PROX_HOLD) && p.locked);
    CHECK(!sw_lock_press(&p, 7 * MIN_MS, true, SW_PROX_HOLD) && p.locked);
}

int main(void)
{
    test_cap();
    test_no_lock_in_call();
    test_face();
    test_prov();
    test_console();
    test_prox();
    printf("%d checks, %d failures\n", checks, failures);
    return failures ? 1 : 0;
}
