#!/usr/bin/env python3
import pathlib,sys,subprocess,tempfile
r=pathlib.Path(__file__).resolve().parents[1]
app=(r/"main/app.c").read_text(); c=(r/"components/muse/muse_clock.c").read_text()
h=(r/"components/muse/muse_clock.h").read_text(); f=[]
def ck(x,o):
 print(("OK  " if o else "FAIL"),x);  f.append(x) if not o else None
ck("guard stopwatch+not-devicekey","CONFIG_MUSE_BOARD_M5STACK_STOPWATCH" in app and "!CONFIG_HOMEHUB_DEVICE_KEY_AUTH" in app)
ck("official sntp+cfg server","esp_netif_sntp_init" in app and "CONFIG_HOMEHUB_SNTP_SERVER" in app)
ck("spare servers","ntp.aliyun.com" in app and "pool.ntp.org" in app and "CONFIG_LWIP_SNTP_MAX_SERVERS=3" in (r/"devices/sdkconfig.muse-m5stack-stopwatch").read_text())
ck("asks again with an address","IP_EVENT_STA_GOT_IP, clock_sntp_on_ip" in app)
ck("nonblocking","wait_for_sync = false" in app)
ck("start after wifi_mgr_init", app.rfind("wifi_mgr_init();") < app.rfind("clock_sntp_start();") and "clock_sntp_start();" in app)
ck("cb atomic only","muse_clock_note_sntp" in app and "atomic_store" in c)
ck("apply once in get","atomic_exchange" in c and "CLOCK_SNTP unix_ms=" in c)
ck("no nvs/offset","muse_clock_set(pending, false, 0, false, 0, false)" in c)
ck("devicekey path untouched","noise_device_key_time_init();" in app)
src='#include "muse_clock.h"\n#include <stdio.h>\nint main(){int ok=muse_clock_unix_ms_plausible(1797047805000LL)&&muse_clock_unix_ms_plausible(1704067200000LL)&&!muse_clock_unix_ms_plausible(1704067199999LL)&&!muse_clock_unix_ms_plausible(0)&&!muse_clock_unix_ms_plausible(-1)&&!muse_clock_unix_ms_plausible(4102444800000LL)&&muse_clock_unix_ms_plausible(4102444799999LL);printf("bounds %s\\n",ok?"OK":"FAIL");return ok?0:1;}'
with tempfile.TemporaryDirectory() as d:
 p=pathlib.Path(d);(p/"t.c").write_text(src)
 q=subprocess.run(["cc","-std=c11","-Wall","-Wextra","-Werror","-I",str(r/"components/muse"),str(p/"t.c"),"-o",str(p/"t")],capture_output=True,text=True)
 ck("host C bounds compile",q.returncode==0)
 if q.returncode: print(q.stderr[:500])
 else:
  q=subprocess.run([str(p/"t")],capture_output=True,text=True);print(q.stdout.strip());ck("host C bounds run",q.returncode==0)
print("FAIL",f) if f else print("clock_source PASS");sys.exit(1 if f else 0)
