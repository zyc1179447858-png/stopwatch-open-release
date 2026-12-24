#!/usr/bin/env python3
import pathlib,sys
r=pathlib.Path(__file__).resolve().parents[1];s=(r/"components/muse/muse_ui.c").read_text();f=[]
def c(n,o):
 print(("OK  " if o else "FAIL"),n); f.append(n) if not o else None
c("arc obj","s_review_arc" in s)
c("456 r228","lv_obj_set_size(s_review_arc, 456, 456)" in s)
c("color 3px","0x5A544A" in s)
c("value page/pages","360 * view.page / view.pages" in s)
c("hidden 1page","lv_obj_set_hidden(s_review_arc, !numbered)" in s)
print("FAIL",f) if f else print("progress_arc PASS");sys.exit(1 if f else 0)
