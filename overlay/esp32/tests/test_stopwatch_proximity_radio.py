#!/usr/bin/env python3
"""1.2.37: looking for the wearer's devices must not hang on Settings > Phone
setup, which is switched off at every boot of a watch that is set up."""
import pathlib
E = pathlib.Path(__file__).resolve().parents[1]
p = (E / "components/muse/stopwatch_proximity.c").read_text()
app, glue = (E / "main/app.c").read_text(), (E / "main/muse_glue.c").read_text()
bad = 0
def ck(n, v):
    global bad; print("PASS" if v else "FAIL", n); bad += not v
code = p.replace("Not muse_settings_ble_on():", "")
ck("the keeper does switch Phone setup off at boot", "muse_settings_set_ble_on(false);" in glue)
ck("proximity does not depend on it", "muse_settings_ble_on()" not in code)
ck("it follows the stack itself", "static bool radio_on(void) { return muse_link_ble_started(); }" in p and p.count("radio_on()") == 4)
ck("a scan still waits for the stack to be in sync", "if (!ble_hs_synced() || ble_gap_disc_active())" in p)
ck("the stack is started at boot beside Wi-Fi", "so bring the stack up now; it stays silent until advertising is on." in app)
ck("scanning stays passive: nothing is sent", ".passive = 1" in p)
print(f"fails={bad}"); raise SystemExit(bool(bad))
