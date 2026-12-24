#!/usr/bin/env python3
import pathlib,sys,os,time
r=pathlib.Path(__file__).resolve().parents[1];u=(r/"components/muse/muse_ui.c").read_text()
a=(r/"components/muse/muse_chat_session.cpp").read_text();n=(r/"main/noise_control.cpp").read_text();f=[]
def c(x,o):
 print(("OK  " if o else "FAIL"),x); f.append(x) if not o else None
c("auth chat","CLOCK_AUTH" in a and "muse_clock_set" in a)
c("auth noise","CLOCK_AUTH" in n)
c("tz",'setenv("TZ", stopwatch_user_tz(), 1)' in u)
c("hide unset","INT64_MIN" in u and "s_clock_lbl" in u)
os.environ["TZ"]="CET-1CEST,M3.5.0,M10.5.0/3";time.tzset()
c("dst summer",time.localtime(1782907200).tm_hour==14)  # 2026-07-01 12UTC -> 14 CEST
c("dst winter",time.localtime(1767268800).tm_hour==13)  # 2026-01-01 12UTC -> 13 CET
print("FAIL",f) if f else print("clock PASS");sys.exit(1 if f else 0)
