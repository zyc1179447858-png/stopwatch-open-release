#!/usr/bin/env python3
"""sw_parse scratch must not live on the 8KB LVGL task stack (1.2.12 long-text panic)."""
import pathlib,re,sys
root=pathlib.Path(__file__).resolve().parents[1]
s=(root/"components/muse/sw_parse.c").read_text()
h=(root/"components/muse/sw_parse.h").read_text()
fails=[]
def chk(n,ok):
 print(("OK  " if ok else "FAIL"),n)
 if not ok:fails.append(n)
chk("no stack codepoints", not re.search(r"^\s+Rune codepoints\[",s,re.M))
chk("no stack marks", not re.search(r"^\s+unsigned char marks\[",s,re.M))
chk("psram static codepoints", bool(re.search(r"^static Rune s_codepoints\[SW_PARSE_MAX_CODEPOINTS\] SW_PARSE_PSRAM;",s,re.M)))
chk("psram static marks", bool(re.search(r"^static unsigned char s_marks\[SW_PARSE_MAX_CODEPOINTS\] SW_PARSE_PSRAM;",s,re.M)))
chk("ext ram attr gated", "EXT_RAM_BSS_ATTR" in s and "CONFIG_SPIRAM_ALLOW_BSS_SEG_EXTERNAL_MEMORY" in s)
chk("not reentrant documented", "not reentrant" in h)
print(f"parse_stack {6-len(fails)}/6" if not fails else f"FAIL {fails}")
sys.exit(1 if fails else 0)
