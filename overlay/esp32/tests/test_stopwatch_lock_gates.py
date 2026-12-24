#!/usr/bin/env python3
"""1.2.37: locked means no microphone, no call, no message out, no lights and
no old message read, by every way in; and nothing locks during a call.
Static wiring over the production sources (the rules themselves run in
stopwatch_lock_policy_harness.c). Also: nothing the WebSocket transport masks
in place is read-only (the 1.2.35 crash), boot is locked before input, and
proximity can never unlock."""
import os, pathlib, re, sys
E = pathlib.Path(os.environ.get("SW_ROOT", pathlib.Path(__file__).resolve().parents[1])); M = E / "components/muse"
fails = []
def ck(name, ok):
    print(("PASS " if ok else "FAIL ") + name)
    if not ok: fails.append(name)
def fn(src, sig):   # a function's body; "" when it isn't there (that check then fails)
    if sig not in src: return ""
    i = src.index(sig); i = src.index("{", i + len(sig) - 1); k, n = i + 1, 1
    while n: n += (src[k] == "{") - (src[k] == "}"); k += 1
    return src[i:k]
rd = lambda f: (M / f).read_text(encoding="utf-8")
voice, sess, call, ui, pas, inp, app, prox, pol = (rd(f) for f in (
    "muse_voice.c", "muse_chat_session.cpp", "muse_voice_call.cpp", "muse_ui.c", "muse_passcode.c",
    "muse_input.c", "muse_app.c", "stopwatch_proximity.c", "stopwatch_lock_policy.h"))

# --- locked: no microphone, note or call, whoever posted the press ---
ck("post() still drops a locked DOWN", "if (type == MUSE_PTT_DOWN && muse_passcode_locked()) return;" in fn(inp, "static void post(muse_ptt_t type, bool wake)\n{"))
i = voice.find("synthetic = ev_synthetic(&ev);\n        }")
gate = voice[i:voice.index("s_barge_owed = true;", i)] if i >= 0 else ""
ck("voice task: the last gate sits between taking a press and claiming the turn",
   "if (muse_passcode_locked()) {" in gate and "continue;" in gate and "muse_input_clear_call_pending(s_press_mark);" in gate)
ck("voice task: a locked wake word's turn is closed, not left open", "if (synthetic) muse_wakeword_turn_ended();" in gate)
ck("voice task: saved notes don't go out while locked", re.search(r"if \(held_due\(\) && !press_waiting\(\)\s*\n#if CONFIG_MUSE_BOARD_M5STACK_STOPWATCH\s*\n\s*&& !muse_passcode_locked\(\)", voice) is not None)
bc = fn(call, "static bool begin_call(uint32_t gen)\n{")
ck("call: never dialled while locked", "muse_passcode_locked()" in bc and bc.index("muse_passcode_locked()") < bc.index("muse_session_call_connect()"))

# --- locked: no message out, no old reply read or question shown ---
hi = fn(sess, 'extern "C" bool muse_hatch_incoming(void)\n{')
ck("held/late replies and Muse's questions wait for the unlock",
   "if (muse_passcode_locked()) return false;" in hi and hi.index("muse_passcode_locked()") < hi.index("muse_options_pending()") < hi.index("s_incoming.exchange"))
ct = sess[sess.index("    case CMD_TEXT:"):sess.index("    case CMD_TEXT_CANCEL:")]
ck("a typed/asked message is refused while locked", "muse_passcode_locked()" in ct and ct.index("muse_passcode_locked()") < ct.index("text_begin("))
ci = sess[sess.index("    case CMD_INCOMING:"):sess.index("    case CMD_OPTION:")]
ck("locked between asking and playing: held, not played", "muse_passcode_locked()" in ci and ci.index("muse_passcode_locked()") < ci.index("incoming_play("))
uc = fn(ui, "static void update_chrome(float now)\n{")
ck("a lock on another page goes to the face", re.search(r"if \(muse_passcode_locked\(\) && active != s_face\) \{\s*muse_menu_close\(\);\s*lv_tileview_set_tile\(s_tv, s_face, LV_ANIM_OFF\);", uc) is not None)
ck("the review closes when locked", "if (stopwatch_review_locked()) muse_review_close();" in ui)
ck("the quota page is not ticked behind the lock", "stopwatch_quota_tick(active == s_quota && !locked);" in uc)

# --- locked: no lights ---
i = inp.find("static sw_left_t s_left;")
dbs = inp[i:inp.index("#endif", i)] if i >= 0 else ""
ck("lights: the press opens the keypad when locked, before any gesture starts",
   "muse_passcode_locked_at_press()" in dbs and dbs.index("muse_passcode_locked_at_press()") < dbs.index("sw_left_edges(&s_left, now"))
ck("lights: every action (tap, double, long) re-checks the lock when it goes",
   "!muse_passcode_locked() && !muse_state_asleep();" in dbs and dbs.index("if (!left_ok) {") < dbs.index("stopwatch_left_go(left);") and dbs.index("if (left_ok && (pressed || released)) {") < dbs.index("stopwatch_left_go(got[i]);")
   and dbs.count("stopwatch_left_go(") == 2 and "stopwatch_ha_lights" not in dbs)

# --- (1.2.37) pictures and patterns: nothing while locked ---
if (M / "stopwatch_photo.c").exists():
    ph = rd("stopwatch_photo.c")
    ck("pictures: never fetched or drawn while locked", "if (muse_passcode_locked() || atomic_exchange(&s_busy, true)) return false;" in ph and "if (muse_passcode_locked()) return false;" in ph)
    ps = fn(sess, "static void photo_seen(const char *kind)\n{")
    ck("pictures: a locked watch only notes one came", "muse_passcode_locked()" in ps and ps.index("muse_passcode_locked()") < ps.index("stopwatch_photo_fetch()"))
ck("patterns: never changed while locked", "stopwatch_idle_face_patterns() > 1 && !muse_passcode_locked()" in ui)

# --- never locked in a call ---
ck("policy: the cap never fires in a call", "!in_call && pin_age_ms >=" in pol)
ck("policy: screen-on and press take busy", "sw_lock_screen_on(muse_pass_t *p, int64_t now, bool busy, sw_prox_decision_t prox)" in pol and "sw_lock_press(muse_pass_t *p, int64_t now, bool busy, sw_prox_decision_t prox)" in pol)
for w, sig in (("press", "bool muse_passcode_locked_at_press(void)\n{"), ("screen-off", "void muse_passcode_screen_off(bool busy)\n{"),
               ("screen-on", "void muse_passcode_screen_on(void)\n{"), ("tick", "void muse_passcode_tick(uint32_t idle_ms, bool stays_on, bool busy)\n{")):
    b = fn(pas, sig)
    ck(f"passcode {w}: the call is read before the mutex", "note_call();" in b and b.index("note_call();") < b.index("take();"))
ck("passcode: press and screen-on pass busy_now()", "sw_lock_press(&s_p, now_ms(), busy_now(), prox_decision())" in pas and "sw_lock_screen_on(&s_p, now_ms(), busy_now(), prox_decision())" in pas)
ck("passcode: the cap passes the call", "busy_now(), atomic_load(&s_call))" in fn(pas, "static void cap_lock(void)"))
nc = fn(pas, "static void note_call(void)\n{")
ck("passcode: a call is the voice task's or the phone's", "muse_voice_in_call()" in nc and "muse_call_owner_active()" in nc)
ck("a press in a call still hangs up when locked", "post(MUSE_PTT_END_CALL, false);" in fn(inp, "static void talk_input(unsigned ev)\n{"))

# --- boot follows the official rule: on means locked before any input ---
r = fn(app, "void muse_app_run(const muse_board_t *board)\n{")
ck("boot: passcode first, then proximity (disarmed), then the UI, then input and voice",
   r.index("muse_passcode_init();") < r.index("stopwatch_proximity_init();") < r.index("muse_ui_start()") < r.index("muse_input_start(q)") < r.index("muse_voice_start(q)"))
ck("boot: the UI marks the lock supported (Settings > Passcode)", "muse_passcode_set_supported(s_passcode_panel);" in ui)

# --- proximity: never unlocks ---
ck("proximity calls no unlock", not re.search(r"muse_passcode_(check|set|turn_off|clear|forget)\(|muse_pass_check\(", prox))
pc = M / "stopwatch_prox_core.h"
if pc.exists():
    ck("proximity has no unlock decision", "UNLOCK" not in pc.read_text(encoding="utf-8"))
ck("proximity's only passcode action is a lock", set(re.findall(r"muse_passcode_\w+", prox)) <= {"muse_passcode_lock_now", "muse_passcode_on", "muse_passcode_locked", "muse_passcode_busy",
                                                                                           "muse_passcode_request_keypad", "muse_passcode_proximity_lock", "muse_passcode_pin_age_ms"})   # (1.2.39) shows the keypad after a lock; opens nothing

pcc = (M / "muse_passcode.c").read_text(); pl = pcc[pcc.index("bool muse_passcode_proximity_lock(void)"):]; pl = pl[:pl.index("\n}\n")]
ck("(1.2.43) the lock is decided again and done under one mutex", pl.index("take();") < pl.index("prox_decision() == SW_PROX_LOCK") < pl.index("muse_pass_lock_now(&s_p);") < pl.index("give();") and "muse_passcode_lock_now" not in prox[prox.index("static void task(void *arg)"):prox.index("static void task_start(void)")])
on = prox[prox.index("bool stopwatch_proximity_owner_near(void)"):]; on = on[:on.index("\n}\n")]
ck("(1.2.43) a scan that is down proves nobody", "s_scan_failed" not in on and "if (!s_mu || !any_irk() || !muse_passcode_on()) return true;" in on and on.count("return true") == 1)
ck("(1.2.43) a sighting counts as it comes", "sw_prox_core_sight(&s_core, now_ms(), ev->disc.rssi)" in prox[prox.index("static int scan_event("):prox.index("void stopwatch_proximity_measure(")])
ck("(1.2.43) a cancel that failed is tried again", prox.count("ble_gap_disc_cancel()") == 1 and prox.count("s_scanning = false") == 3)

# --- the 1.2.35 crash, everywhere: the transport masks what it sends in place ---
allowed = {("stopwatch_stt.c", "(char *)chunk"), ("stopwatch_stt.c", "bye")}
found = set()
for f in sorted(list(M.rglob("*.c")) + list(M.rglob("*.cpp"))):
    s = f.read_text(encoding="utf-8", errors="replace")
    for m in re.finditer(r"esp_transport_ws_send_raw\(\s*[^,]+,\s*[^,]+,\s*([^,]+),|esp_websocket_client_send_\w+\(\s*[^,]+,\s*([^,]+),", s):
        found.add((f.name, (m.group(1) or m.group(2)).strip()))
ck("every WebSocket send is a reviewed, writable buffer: " + ", ".join(f"{a}:{b}" for a, b in sorted(found - allowed)), found <= allowed)
ck("the end command is sent from a stack copy, never the literal", "char bye[] = SW_STT_END;" in rd("stopwatch_stt.c") and not re.search(r"send_raw\([^;]*SW_STT_END", rd("stopwatch_stt.c")))
print(f"fails={len(fails)}"); sys.exit(bool(fails))
