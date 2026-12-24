#!/usr/bin/env python3
# StopWatch integration: the wired console's update.arm sits BEFORE the
# locked console dispatch gate (muse_input.c), and core_ask honours an arm
# before the lock. While the passcode is locked it must not arm.
# Production muse_local_press.c + core, host fakes, BLE_AUDIO+StopWatch.
import subprocess, tempfile, unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
COMP = ROOT / "components" / "muse_restart"

FAKES = {
 "sdkconfig.h": "#pragma once\n#define CONFIG_MUSE_GADGET_BLE_AUDIO 1\n#define CONFIG_MUSE_BOARD_M5STACK_STOPWATCH 1\n",
 "esp_log.h": "#pragma once\n#define ESP_LOGI(t,...) do{(void)(t);}while(0)\n#define ESP_LOGW(t,...) do{(void)(t);}while(0)\n",
 "esp_timer.h": "#pragma once\n#include <stdint.h>\nint64_t esp_timer_get_time(void);\n",
 "freertos/FreeRTOS.h": "#pragma once\ntypedef int portMUX_TYPE;\n#define portMUX_INITIALIZER_UNLOCKED 0\n#define portENTER_CRITICAL(x) do{(void)(x);}while(0)\n#define portEXIT_CRITICAL(x) do{(void)(x);}while(0)\n",
}
MAIN = r'''
#include <stdio.h>
#include <string.h>
#include "muse_local_press.h"
int64_t esp_timer_get_time(void){ return 1000000; }
static int s_locked;
static bool locked_fn(void){ return s_locked; }
int main(int argc,char**argv){
    muse_local_press_set_ui(locked_fn,0);
    s_locked = argc>1 && !strcmp(argv[1],"locked");
    int consumed = muse_local_press_console("update.arm");
    int other = muse_local_press_console("status");
    muse_update_req_t r; memset(&r,0,sizeof r); r.kind=MUSE_UPDATE_CHANGE;
    printf("consumed=%d other=%d ask=%d\n",consumed,other,(int)muse_local_press_ask(&r));
    return 0;
}
'''
class UpdateArmLock(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory(); d = Path(cls.tmp.name)
        for name, body in FAKES.items():
            p = d/name; p.parent.mkdir(parents=True, exist_ok=True); p.write_text(body)
        (d/"main.c").write_text(MAIN)
        cls.exe = d/"t"
        r=subprocess.run(["cc","-std=c11","-Wall","-Werror","-DESP_PLATFORM",
                        f"-I{d}", f"-I{COMP/'include'}", str(d/"main.c"),
                        str(COMP/"muse_local_press.c"), str(COMP/"muse_local_press_core.c"),
                        "-o", str(cls.exe)], capture_output=True, text=True)
        assert r.returncode==0, r.stderr
    def run_case(self, arg):
        out = subprocess.run([str(self.exe), arg], check=True, capture_output=True, text=True).stdout
        return dict(kv.split("=") for kv in out.split() if "=" in kv)
    def test_locked_arm_does_not_open(self):
        r = self.run_case("locked")
        self.assertEqual(r["consumed"], "1")   # consumed, never falls through
        self.assertEqual(r["other"], "0")
        self.assertNotEqual(r["ask"], "0")     # 0 = MUSE_UPDATE_OPEN
    def test_unlocked_arm_opens(self):
        r = self.run_case("unlocked")
        self.assertEqual((r["consumed"], r["ask"]), ("1", "0"))
if __name__ == "__main__":
    unittest.main()
