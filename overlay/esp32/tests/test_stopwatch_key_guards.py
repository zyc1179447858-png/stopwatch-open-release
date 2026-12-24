# Local StopWatch key guards: compile the PRODUCTION talk_input() and
# dedicated_buttons() bodies from muse_input.c (extracted verbatim, like
# test_stopwatch_controls.py) against host fakes, with the StopWatch family
# + realtime macros ON, so the local key map is what is tested -- not a
# re-implementation. Covers: blue key off the face (Settings / Latest Reply
# / option picker all make muse_ui_face_active() false), hang-up in a call
# from any page, and the left lights key re-checking its context on release.
import re
import subprocess
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
MUSE = ROOT / "components/muse"


def function(source, name):
    match = re.search(r"static void " + name + r"\([^)]*\)\n\{", source)
    assert match, name
    start, brace = match.start(), source.index("{", match.start())
    depth, end = 1, brace + 1
    while depth:
        depth += (source[end] == "{") - (source[end] == "}")
        end += 1
    return source[start:end]


PRELUDE = r'''
#include <stdbool.h>
#include <stdint.h>
#include <stdio.h>
#include <string.h>
#define MUSE_BTN_TALK_PRESS (1u<<0)
#define MUSE_BTN_TALK_RELEASE (1u<<1)
#define MUSE_BTN_POWER_PRESS (1u<<10)
#define MUSE_BTN_POWER_RELEASE (1u<<11)
#define MUSE_BTN_POWER_LONG (1u<<12)
#define MUSE_BTN_SPEAKER_PRESS (1u<<13)
#define MUSE_BTN_SPEAKER_RELEASE (1u<<14)
#define MUSE_LINK_CONFIRM 99
#define MUSE_MODE_OFF 1
#define MUSE_MODE_IDLE 2
#define MUSE_MENU_SELECT 3
#define MUSE_PASS_WHY_TOUCH 1
#define MUSE_PASS_WHY_TALK 2
typedef enum { MUSE_PTT_DOWN, MUSE_PTT_UP, MUSE_PTT_END_CALL } muse_ptt_t;
typedef struct { int audio_init, mic_init; bool pairing_on_screen, keyboard;
                 const char *talk_button, *power_button, *speaker_button; } board_t;
static board_t s_board = {1, 1, false, false, "blue", "red", "yellow"};
static board_t *muse_board = &s_board;
static bool s_talk_down, s_power_down, s_power_swallow, s_power_call;
static int64_t s_talk_released_us, now_us = 1000000, s_post_at_us, down_at, up_at; static bool f_review, down_mac; static bool muse_review_active(void){ return f_review; } static bool s_to_mac;
static uint32_t s_down_seq;
static bool f_face=true, f_in_call, f_asleep, f_locked, f_menu, f_confirm;
static int f_mode = MUSE_MODE_IDLE;
static int n_down, n_up, n_end, n_down_wake, n_menu, n_keypad, n_lights, n_poke, n_speaker, n_confirm, failures, checks;
static int64_t esp_timer_get_time(void){ return now_us; }
static void post(muse_ptt_t t, bool wake){
    if (t==MUSE_PTT_UP) up_at = s_post_at_us ? s_post_at_us : now_us;
    if (t==MUSE_PTT_DOWN){ down_mac = s_to_mac; down_at = s_post_at_us ? s_post_at_us : now_us; n_down++; if (wake) n_down_wake++; }
    if (t==MUSE_PTT_UP) n_up++;
    if (t==MUSE_PTT_END_CALL) n_end++;
}
static void set_asleep(bool a, const char *why){ (void)why; f_asleep=a; }
static void power_release(void){ s_power_down=false; }
static void power_off(void){}
static bool muse_ui_face_active(void){ return f_face; }
static bool f_quota, f_mac = true; static bool muse_ui_quota_active(void){ return f_quota; } static bool stopwatch_mac_ready(void){ return f_mac; }
static bool muse_voice_in_call(void){ return f_in_call; }
typedef enum { SW_APP_AI, SW_APP_LIST, SW_APP_MAP, SW_APP_QUOTA, SW_APP_OTHER } sw_app_t; static sw_app_t f_app; static int n_map[4]; static sw_app_t muse_ui_app(void){ return f_app; }
static bool f_code; static bool muse_passcode_ui_covering(void){ return f_code; }
static bool muse_state_asleep(void){ return f_asleep; }
static void muse_state_poke(void){ n_poke++; }
static int muse_state_mode(void *t){ (void)t; return f_mode; }
static void muse_state_set_hint(const char *h){ (void)h; }
static bool muse_passcode_locked(void){ return f_locked; }
static bool muse_passcode_locked_at_press(void){ return f_locked; }
static void muse_passcode_request_keypad(int why){ (void)why; n_keypad++; }
static bool muse_menu_is_open(void){ return f_menu; }
static void muse_menu_key(int k){ (void)k; n_menu++; }
static int muse_link_state(void){ return 0; }
static bool muse_link_confirm_press(int64_t a, uint32_t b){ (void)a;(void)b; n_confirm++; return f_confirm; }
static bool muse_settings_speaker_on(void){ return true; }
static void muse_settings_set_speaker_on(bool on){ (void)on; n_speaker++; }
static bool stopwatch_ha_lights_tap(void){ n_lights++; return true; }
static int n_double, n_long;
#define CHECK(name, cond) do { checks++; \
    printf("%s %s\n", (cond)?"PASS":"FAIL", name); if(!(cond)) failures++; } while(0)
static void reset(void){
    f_face=true; f_in_call=f_asleep=f_locked=f_menu=f_confirm=false;
    f_mode=MUSE_MODE_IDLE; f_code=f_review=false; f_mac=true;
    n_down=n_up=n_end=n_down_wake=n_menu=n_keypad=n_lights=n_poke=n_speaker=n_confirm=0;
    n_double=n_long=0; f_app=SW_APP_AI; memset(n_map,0,sizeof n_map);
}
'''

INTENT = r'''
static void stopwatch_map_key(sw_left_act_t a){ n_map[a]++; }
bool stopwatch_ha_lights_intent(sw_left_act_t act){ if (act==SW_LEFT_DOUBLE) n_double++; if (act==SW_LEFT_LONG) n_long++; return true; }
#define POLL(ms) do { for (int _i = 0; _i < (ms) / 10; _i++) { now_us += 10000; dedicated_buttons(0); } } while (0)
'''

MAIN = r'''
int main(void){
    /* --- (1.2.39) left on the AI quota page: the Mac's microphone --- */
    reset(); f_quota=true; f_face=false; dedicated_buttons(MUSE_BTN_SPEAKER_PRESS); POLL(3000);
    CHECK("quota page: left held talks, no lights", n_down==1 && !n_up && !n_lights && !n_long && !s_to_mac);
    f_quota=false; f_face=true; dedicated_buttons(MUSE_BTN_SPEAKER_RELEASE); POLL(1000);
    CHECK("let go on the face: it ends, still no lights", n_up==1 && !n_lights && !n_double && !n_long);
    dedicated_buttons(MUSE_BTN_SPEAKER_PRESS); now_us+=100000; dedicated_buttons(MUSE_BTN_SPEAKER_RELEASE); POLL(1000);
    CHECK("then a tap on the face is the lights again", n_lights==1);
    reset(); f_quota=true; f_face=false; f_mac=false; dedicated_buttons(MUSE_BTN_SPEAKER_PRESS); dedicated_buttons(MUSE_BTN_SPEAKER_RELEASE); POLL(1000);
    CHECK("no Mac paired: nothing, no lights", !n_down && !n_up && !n_lights); f_mac=true;
    reset(); f_quota=true; f_face=false; f_locked=true; dedicated_buttons(MUSE_BTN_SPEAKER_PRESS); dedicated_buttons(MUSE_BTN_SPEAKER_RELEASE);
    CHECK("locked: no microphone", !n_down && n_keypad==1);
    reset(); f_quota=true; f_face=false; f_in_call=true; dedicated_buttons(MUSE_BTN_SPEAKER_PRESS); dedicated_buttons(MUSE_BTN_SPEAKER_RELEASE); POLL(1000);
    CHECK("in a call: left never hangs up", !n_down && !n_end && !n_lights); f_quota=false;
    /* --- (1.2.41) left on the map: its steps, never a light --- */
#define MAP() do { reset(); f_app=SW_APP_MAP; f_face=false; } while (0)
#define TAP() do { dedicated_buttons(MUSE_BTN_SPEAKER_PRESS); now_us+=100000; dedicated_buttons(MUSE_BTN_SPEAKER_RELEASE); now_us+=100000; } while (0)
#define NOLIGHT (!n_lights && !n_double && !n_long)
    MAP(); TAP(); POLL(1000); CHECK("map: a tap is one step on, too short to be speech", n_map[SW_LEFT_TAP]==1 && NOLIGHT && up_at-down_at<250000);
    MAP(); TAP(); TAP(); POLL(1000); CHECK("map: a double is one back, not also a tap", n_map[SW_LEFT_DOUBLE]==1 && !n_map[SW_LEFT_TAP] && NOLIGHT);
    MAP(); f_mac=false; dedicated_buttons(MUSE_BTN_SPEAKER_PRESS); POLL(1500); dedicated_buttons(MUSE_BTN_SPEAKER_RELEASE); POLL(1000);
    CHECK("map: held is the first step, once", n_map[SW_LEFT_LONG]==1 && !n_map[SW_LEFT_TAP] && NOLIGHT);
    MAP(); dedicated_buttons(MUSE_BTN_SPEAKER_PRESS); f_app=SW_APP_AI; f_face=true; POLL(1500); dedicated_buttons(MUSE_BTN_SPEAKER_RELEASE); POLL(1000);
    CHECK("begun on the map, let go at the AI: no light", NOLIGHT && !n_map[SW_LEFT_LONG]);
    MAP(); TAP(); f_app=SW_APP_AI; f_face=true; POLL(1000); CHECK("a tap pending on the map dies at the AI", NOLIGHT && !n_map[SW_LEFT_TAP]);
    reset(); TAP(); f_app=SW_APP_MAP; f_face=false; POLL(1000); CHECK("and one pending at the AI dies on the map", NOLIGHT && !n_map[SW_LEFT_TAP]);
    MAP(); f_locked=true; TAP(); POLL(1000); CHECK("map, locked: the keypad only", !n_map[SW_LEFT_TAP] && NOLIGHT && n_keypad==1);
    MAP(); f_asleep=true; TAP(); POLL(1000); CHECK("map, dark: a tap only lights it", !n_map[SW_LEFT_TAP] && NOLIGHT && !f_asleep);
    reset(); f_app=SW_APP_LIST; f_face=false; TAP(); POLL(1000); CHECK("the list and Settings: nothing", NOLIGHT && !n_map[SW_LEFT_TAP]);
    reset(); TAP(); POLL(1000); CHECK("back at the AI: lights as ever", n_lights==1);
    /* --- blue (talk) key --- */
    reset(); talk_input(MUSE_BTN_TALK_PRESS);
    CHECK("face awake press posts DOWN (tap=call / hold=note decided in voice)", n_down==1 && !n_down_wake);
    talk_input(MUSE_BTN_TALK_RELEASE);
    CHECK("face release posts UP", n_up==1);

    reset(); f_face=false;              /* Settings / Latest Reply / picker */
    talk_input(MUSE_BTN_TALK_PRESS);
    CHECK("quota / Settings / history: blue talks there too", n_down==1 && !n_down_wake);
    talk_input(MUSE_BTN_TALK_RELEASE);
    CHECK("and its release posts UP", n_up==1);

    reset(); f_face=false; f_code=true;  /* setting a passcode */
    talk_input(MUSE_BTN_TALK_PRESS); talk_input(MUSE_BTN_TALK_RELEASE);
    CHECK("passcode screen: no mic, no call", n_down==0 && n_up==0);
    reset(); f_code=true; f_in_call=true;
    talk_input(MUSE_BTN_TALK_PRESS); talk_input(MUSE_BTN_TALK_RELEASE);
    CHECK("passcode screen mid-call: still hangs up", n_down==1);

    reset(); f_face=false; f_in_call=true;
    talk_input(MUSE_BTN_TALK_PRESS);
    CHECK("in call on Settings: press still posts DOWN (hang-up edge)", n_down==1);
    talk_input(MUSE_BTN_TALK_RELEASE);
    CHECK("in call on Settings: release posts UP", n_up==1);

    reset(); f_face=false; f_in_call=true; f_menu=true;
    talk_input(MUSE_BTN_TALK_PRESS);
    CHECK("in call with menu open: hang-up not eaten as menu Select", n_down==1 && n_menu==0);
    talk_input(MUSE_BTN_TALK_RELEASE);

    reset(); f_face=false; f_asleep=true;
    talk_input(MUSE_BTN_TALK_PRESS);
    CHECK("asleep on Settings: as on the face, tap wakes, hold records", n_down==1 && n_down_wake==1 && !f_asleep);
    talk_input(MUSE_BTN_TALK_RELEASE);
    CHECK("asleep on Settings: release posts UP", n_up==1);

    reset(); f_asleep=true;             /* face, asleep: official contract */
    talk_input(MUSE_BTN_TALK_PRESS);
    CHECK("asleep on face: waking DOWN preserved (tap wakes, hold records)", n_down==1 && n_down_wake==1);
    talk_input(MUSE_BTN_TALK_RELEASE);

    reset(); f_face=false; f_menu=true;
    talk_input(MUSE_BTN_TALK_PRESS);
    CHECK("menu open off face, awake: blue is still Select, no DOWN", n_menu==1 && n_down==0);
    talk_input(MUSE_BTN_TALK_RELEASE);

    reset(); f_face=false; f_locked=true;
    talk_input(MUSE_BTN_TALK_PRESS);
    CHECK("locked off face: keypad only", n_keypad==1 && n_down==0);
    talk_input(MUSE_BTN_TALK_RELEASE);

    reset(); f_face=false; f_confirm=true;
    talk_input(MUSE_BTN_TALK_PRESS);
    CHECK("pairing prompt off face: confirm press preserved, no DOWN", n_down==0);
    talk_input(MUSE_BTN_TALK_RELEASE);

    /* Review 2026-12-11 #7: locked (console pass lock / proximity) or a
       pairing prompt mid-call must not trap the call. Locked posts
       END_CALL -- hangs up in call_input whatever the call shape, never
       opens the mic (a DOWN would, in a PTT call), and post()'s lock
       gate drops DOWN only. */
    reset(); f_in_call=true; f_locked=true;
    talk_input(MUSE_BTN_TALK_PRESS);
    CHECK("locked mid-call: blue hangs up (END_CALL), no keypad, no DOWN",
          n_end==1 && n_down==0 && n_keypad==0);
    talk_input(MUSE_BTN_TALK_RELEASE);
    CHECK("locked mid-call: release swallowed with it", n_up==0 && n_end==1);

    reset(); f_in_call=true; f_locked=true; f_asleep=true;
    talk_input(MUSE_BTN_TALK_PRESS);
    CHECK("locked mid-call, dark panel: still hangs up", n_end==1 && n_down==0);
    talk_input(MUSE_BTN_TALK_RELEASE);

    reset(); f_in_call=true; f_confirm=true;
    talk_input(MUSE_BTN_TALK_PRESS);
    CHECK("pairing prompt mid-call: hang-up wins, prompt not confirmed",
          n_down==1 && n_end==0 && n_confirm==0);
    talk_input(MUSE_BTN_TALK_RELEASE);

    reset(); talk_input(MUSE_BTN_TALK_PRESS|MUSE_BTN_TALK_RELEASE);
    CHECK("face press+release same poll: DOWN then UP", n_down==1 && n_up==1);
    reset(); f_face=false; talk_input(MUSE_BTN_TALK_PRESS|MUSE_BTN_TALK_RELEASE);
    CHECK("Settings press+release same poll: DOWN then UP", n_down==1 && n_up==1);

    /* --- left (lights) key: context re-checked when each action goes --- */
    reset(); now_us+=2000000; dedicated_buttons(MUSE_BTN_SPEAKER_PRESS);
    now_us+=200000; dedicated_buttons(MUSE_BTN_SPEAKER_RELEASE);
    CHECK("left tap: nothing yet (a second press may come)", n_lights==0);
    POLL(400);
    CHECK("left tap on face: one lights request, once the double window passed", n_lights==1 && !n_double && !n_long);
    POLL(1000);
    CHECK("left tap: only once", n_lights==1);

    reset(); now_us=3000000; dedicated_buttons(MUSE_BTN_SPEAKER_PRESS);
    f_face=false; now_us+=200000; dedicated_buttons(MUSE_BTN_SPEAKER_RELEASE); POLL(400);
    CHECK("left: swiped to Settings before release -> no lights", n_lights==0);

    reset(); now_us=3500000; dedicated_buttons(MUSE_BTN_SPEAKER_PRESS);
    now_us+=200000; dedicated_buttons(MUSE_BTN_SPEAKER_RELEASE); f_face=false; POLL(400);
    CHECK("left: swiped to Settings inside the double window -> no lights", n_lights==0);

    reset(); now_us=4000000; dedicated_buttons(MUSE_BTN_SPEAKER_PRESS);
    f_menu=true; now_us+=200000; dedicated_buttons(MUSE_BTN_SPEAKER_RELEASE); POLL(400);
    CHECK("left: menu opened before release -> no lights", n_lights==0);

    reset(); now_us=5000000; dedicated_buttons(MUSE_BTN_SPEAKER_PRESS);
    f_asleep=true; now_us+=200000; dedicated_buttons(MUSE_BTN_SPEAKER_RELEASE); POLL(400);
    CHECK("left: screen slept before release -> no lights", n_lights==0);

    reset(); now_us=6000000; dedicated_buttons(MUSE_BTN_SPEAKER_PRESS);
    f_mode=MUSE_MODE_OFF; now_us+=200000; dedicated_buttons(MUSE_BTN_SPEAKER_RELEASE); POLL(400);
    CHECK("left: powering off before release -> no lights", n_lights==0);

    reset(); now_us=7000000; dedicated_buttons(MUSE_BTN_SPEAKER_PRESS);
    now_us+=700000; dedicated_buttons(MUSE_BTN_SPEAKER_RELEASE); POLL(1000);
    CHECK("left 600-1000 ms: nothing at all", n_lights==0 && !n_double && !n_long);

    reset(); f_in_call=true; now_us=8000000; dedicated_buttons(MUSE_BTN_SPEAKER_PRESS);
    now_us+=200000; dedicated_buttons(MUSE_BTN_SPEAKER_RELEASE); POLL(400);
    CHECK("left in a call on face: still lights", n_lights==1);

    reset(); f_face=false; now_us=9000000; dedicated_buttons(MUSE_BTN_SPEAKER_PRESS);
    f_face=true; now_us+=200000; dedicated_buttons(MUSE_BTN_SPEAKER_RELEASE); POLL(400);
    CHECK("left pressed off face, released on face: nothing", n_lights==0);

    /* (1.2.37) double tap and long press */
    reset(); now_us=10000000; dedicated_buttons(MUSE_BTN_SPEAKER_PRESS);
    now_us+=100000; dedicated_buttons(MUSE_BTN_SPEAKER_RELEASE);
    now_us+=150000; dedicated_buttons(MUSE_BTN_SPEAKER_PRESS);
    now_us+=100000; dedicated_buttons(MUSE_BTN_SPEAKER_RELEASE); POLL(1000);
    CHECK("double tap: the socket intent once, never also a tap", n_double==1 && n_lights==0 && !n_long);

    reset(); f_mac=false; now_us=12000000; dedicated_buttons(MUSE_BTN_SPEAKER_PRESS);
    POLL(500); CHECK("long: nothing at 0.5 s", !n_long);
    POLL(500); CHECK("long: the intent at 1 s, still held", n_long==1);
    POLL(2000); now_us+=10000; dedicated_buttons(MUSE_BTN_SPEAKER_RELEASE); POLL(1000);
    CHECK("long: never repeats, never also a tap", n_long==1 && n_lights==0 && !n_double);

    reset(); f_mac=false; now_us=16000000; dedicated_buttons(MUSE_BTN_SPEAKER_PRESS);
    POLL(500); f_face=false; POLL(800); f_face=true;
    now_us+=10000; dedicated_buttons(MUSE_BTN_SPEAKER_RELEASE); POLL(500);
    CHECK("long: leaving the face while held cancels it", !n_long && !n_lights);

    reset(); now_us=18000000; dedicated_buttons(MUSE_BTN_SPEAKER_PRESS);
    now_us+=100000; dedicated_buttons(MUSE_BTN_SPEAKER_RELEASE); POLL(400);
    now_us+=10000; dedicated_buttons(MUSE_BTN_SPEAKER_PRESS);
    now_us+=100000; dedicated_buttons(MUSE_BTN_SPEAKER_RELEASE); POLL(400);
    CHECK("two taps too far apart: two taps, no double", n_lights==2 && !n_double);

    reset(); now_us=20000000; dedicated_buttons(MUSE_BTN_SPEAKER_PRESS);
    now_us+=100000; dedicated_buttons(MUSE_BTN_SPEAKER_RELEASE);
    f_locked=true; now_us+=100000; dedicated_buttons(MUSE_BTN_SPEAKER_PRESS);
    now_us+=100000; dedicated_buttons(MUSE_BTN_SPEAKER_RELEASE); POLL(400);
    CHECK("locked between the two taps: keypad, no lights of any kind", n_keypad==1 && !n_lights && !n_double && !n_long);

    reset(); f_locked=true; now_us=22000000; dedicated_buttons(MUSE_BTN_SPEAKER_PRESS); POLL(1500);
    now_us+=10000; dedicated_buttons(MUSE_BTN_SPEAKER_RELEASE); POLL(400);
    CHECK("locked long press: keypad only", n_keypad==1 && !n_long && !n_lights);

    /* (1.2.40) both edges in one poll: one tap, never a long press a second later */
    reset(); now_us=23000000; dedicated_buttons(MUSE_BTN_SPEAKER_PRESS|MUSE_BTN_SPEAKER_RELEASE); POLL(2000);
    CHECK("press and release in one poll: one tap, no long press", n_lights==1 && !n_long && !n_double);

    reset(); f_asleep=true; now_us=24000000; dedicated_buttons(MUSE_BTN_SPEAKER_PRESS); POLL(1500);
    now_us+=10000; dedicated_buttons(MUSE_BTN_SPEAKER_RELEASE); POLL(400);
    CHECK("waking press held long: only wakes", !f_asleep && !n_long && !n_lights);

    /* --- (1.2.43) held at the AI: the Mac's microphone; tap and double stay the lights --- */
    reset(); now_us=30000000; dedicated_buttons(MUSE_BTN_SPEAKER_PRESS);
    CHECK("AI, held: the microphone opens at the press", n_down==1 && down_mac && !s_to_mac && down_at==30000000);
    POLL(3000); dedicated_buttons(MUSE_BTN_SPEAKER_RELEASE); POLL(1000);
    CHECK("AI, held: it ends at the release, no light of any kind", n_up==1 && n_down==1 && !n_lights && !n_double && !n_long && !s_post_at_us);
    for (int ms = 10; ms <= 1500; ms += 10) {
        reset(); now_us += 5000000; dedicated_buttons(MUSE_BTN_SPEAKER_PRESS); POLL(ms - 10); now_us += 10000;
        dedicated_buttons(MUSE_BTN_SPEAKER_RELEASE); POLL(1000);
        const bool talk = up_at - down_at >= 250000;   /* muse_voice.c's rule on the same times */
        if (n_down != 1 || n_up != 1 || n_lights != !talk || n_double || n_long) { printf("at %d ms\n", ms); CHECK("every length: speech or a light, never both or neither", false); break; }
        if (ms == 1500) CHECK("every length: speech or a light, never both or neither", true);
    }
    reset(); now_us+=5000000; dedicated_buttons(MUSE_BTN_SPEAKER_PRESS); POLL(100); dedicated_buttons(MUSE_BTN_SPEAKER_RELEASE); POLL(100);
    dedicated_buttons(MUSE_BTN_SPEAKER_PRESS); POLL(1500); dedicated_buttons(MUSE_BTN_SPEAKER_RELEASE); POLL(1000);
    CHECK("a tap, then held: speech, no light", n_down==2 && n_up==2 && !n_lights && !n_double && !n_long);
    reset(); now_us+=5000000; f_mode=MUSE_MODE_IDLE+5; dedicated_buttons(MUSE_BTN_SPEAKER_PRESS); POLL(100); dedicated_buttons(MUSE_BTN_SPEAKER_RELEASE); POLL(1000);
    CHECK("Muse is busy: a tap is the lights and doesn't touch the reply", n_lights==1 && !n_down);
    reset(); now_us+=5000000; f_review=true; dedicated_buttons(MUSE_BTN_SPEAKER_PRESS); POLL(100); dedicated_buttons(MUSE_BTN_SPEAKER_RELEASE); POLL(1000);
    CHECK("reading a reply: a tap is the lights and doesn't close it", n_lights==1 && !n_down);
    reset(); now_us+=5000000; f_review=true; const int64_t t0 = now_us; dedicated_buttons(MUSE_BTN_SPEAKER_PRESS); POLL(1500);
    CHECK("reading a reply: held it talks, timed from the press", n_down==1 && down_mac && down_at==t0);
    dedicated_buttons(MUSE_BTN_SPEAKER_RELEASE); POLL(1000); CHECK("and ends once, no light", n_up==1 && !n_lights && !n_long);
    reset(); now_us+=5000000; dedicated_buttons(MUSE_BTN_SPEAKER_PRESS); f_mode=MUSE_MODE_IDLE+3; POLL(600); f_mode=MUSE_MODE_OFF; dedicated_buttons(MUSE_BTN_SPEAKER_RELEASE); POLL(500);
    CHECK("whatever happens while held, the microphone closes", n_up==1 && !s_talk_down && !n_lights);
    reset(); now_us+=5000000; f_locked=true; dedicated_buttons(MUSE_BTN_SPEAKER_PRESS); POLL(1500); dedicated_buttons(MUSE_BTN_SPEAKER_RELEASE); POLL(500);
    CHECK("locked, held: no microphone, keypad", !n_down && n_keypad==1 && !n_lights);
    reset(); now_us+=5000000; f_asleep=true; dedicated_buttons(MUSE_BTN_SPEAKER_PRESS); POLL(1500); dedicated_buttons(MUSE_BTN_SPEAKER_RELEASE); POLL(500);
    CHECK("dark, held: only wakes", !f_asleep && !n_down && !n_lights);
    reset(); now_us+=5000000; f_in_call=true; dedicated_buttons(MUSE_BTN_SPEAKER_PRESS); POLL(1500); dedicated_buttons(MUSE_BTN_SPEAKER_RELEASE); POLL(500);
    CHECK("in a call, held: nothing", !n_down && !n_end && !n_lights && !n_long);
    for (int a = SW_APP_AI; a <= SW_APP_OTHER; a++) for (int busy = 0; busy < 3; busy++) {
        reset(); now_us+=5000000; f_app=(sw_app_t)a; f_face=a==SW_APP_AI; f_quota=a==SW_APP_QUOTA; f_review=busy==1; f_mode=busy==2?MUSE_MODE_IDLE+5:MUSE_MODE_IDLE;
        const int64_t at = now_us; dedicated_buttons(MUSE_BTN_SPEAKER_PRESS); POLL(300); f_app=SW_APP_AI; f_face=true; f_quota=false; f_mode=MUSE_MODE_IDLE+3;   /* listening: the face takes over */
        POLL(1500); dedicated_buttons(MUSE_BTN_SPEAKER_RELEASE); POLL(1000);
        char n[60]; snprintf(n, sizeof n, "held on page %d, state %d: speech for the Mac, nothing else", a, busy);
        CHECK(n, n_down==1 && n_up==1 && down_mac && down_at==at && NOLIGHT && !n_map[SW_LEFT_LONG] && !n_map[SW_LEFT_TAP]);
    }
    reset(); now_us+=5000000; f_code=true; f_face=false; f_app=SW_APP_OTHER; dedicated_buttons(MUSE_BTN_SPEAKER_PRESS); POLL(1500); dedicated_buttons(MUSE_BTN_SPEAKER_RELEASE); POLL(500);
    CHECK("setting the code, held: no microphone", !n_down && NOLIGHT);
    reset(); now_us+=5000000; f_menu=true; dedicated_buttons(MUSE_BTN_SPEAKER_PRESS); POLL(1500); dedicated_buttons(MUSE_BTN_SPEAKER_RELEASE); POLL(500);
    CHECK("the menu is open, held: nothing", !n_down && NOLIGHT);
    reset(); now_us+=5000000; f_review=true; dedicated_buttons(MUSE_BTN_SPEAKER_PRESS); POLL(100); f_locked=true; POLL(1500); dedicated_buttons(MUSE_BTN_SPEAKER_RELEASE); POLL(500);
    CHECK("locks before it counts as held: no microphone", !n_down && NOLIGHT);
    reset(); now_us+=5000000; talk_input(MUSE_BTN_TALK_PRESS); dedicated_buttons(MUSE_BTN_SPEAKER_PRESS); POLL(500); dedicated_buttons(MUSE_BTN_SPEAKER_RELEASE); talk_input(MUSE_BTN_TALK_RELEASE); POLL(500);
    CHECK("blue is down: left does nothing", n_down==1 && n_up==1 && !n_lights);

    printf("RESULT %d/%d %s\n", checks-failures, checks, failures?"FAIL":"PASS");
    return failures ? 1 : 0;
}
'''


class StopWatchKeyGuards(unittest.TestCase):
    def test_production_key_guards(self):
        src = (MUSE / "muse_input.c").read_text()
        keys = (MUSE / "stopwatch_keys.h").read_text()
        code = ("#define CONFIG_MUSE_BOARD_M5STACK_STOPWATCH_FAMILY 1\n"
                "#define CONFIG_MUSE_BOARD_M5STACK_STOPWATCH 1\n"
                "#define CONFIG_MUSE_REALTIME_VOICE 1\n" + PRELUDE + keys + INTENT + function(src, "talk_input")
                + "\nstatic void talk_button(unsigned ev){ talk_input(ev); }\n"
                + function(src, "stopwatch_left_go") + function(src, "dedicated_buttons") + MAIN)
        with tempfile.TemporaryDirectory() as d:
            c, exe = Path(d) / "t.c", Path(d) / "t"
            c.write_text(code)
            build = subprocess.run(
                ["cc", "-std=c11", "-Wall", "-Wextra", "-Wno-unused-parameter",
                 "-Wno-unused-function", "-Wno-unused-variable",
                 "-fsanitize=address,undefined", str(c), "-o", str(exe)],
                capture_output=True, text=True)
            self.assertEqual(build.returncode, 0, build.stderr)
            run = subprocess.run([str(exe)], capture_output=True, text=True)
            print(run.stdout)
            self.assertEqual(run.returncode, 0, run.stdout + run.stderr)


if __name__ == "__main__":
    unittest.main(verbosity=2)
