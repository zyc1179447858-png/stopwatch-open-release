#!/usr/bin/env python3
"""Mode change must refresh the caption face once (1.2.18).

Old 1.2.17: fresh only on caption version / locked / answer change, so a
voice-note reply whose text was already set while THINKING never got the
SPEAKING A face (stopwatch_a_show sits inside if (fresh)).
"""
import pathlib, subprocess, sys, tempfile

r = pathlib.Path(__file__).resolve().parents[1]
M = r / "components/muse"
s = (M / "muse_ui.c").read_text()
f = []
def c(x, o):
    print(("OK  " if o else "FAIL"), x)
    if not o: f.append(x)

c("header exists", (M / "stopwatch_caption_refresh.h").exists())
c("muse_ui includes header", '#include "stopwatch_caption_refresh.h"' in s)
c("update_status uses pure fn", "stopwatch_caption_refresh(" in s)
c("prev mode tracked+updated", "s_caption_prev_mode" in s and "s_caption_prev_mode = (int)mode" in s)

if (M / "stopwatch_caption_refresh.h").exists():
    with tempfile.TemporaryDirectory() as d:
        d = pathlib.Path(d)
        (d / "h.c").write_text(
            '#include <stdio.h>\n#include "stopwatch_caption_refresh.h"\n'
            # BOOT0 IDLE1 LISTENING2 THINKING3 SPEAKING4 (muse_state.h)
            'int main(void){struct{const char*n;int p,m,fr,a,l,want;} t[]={\n'
            '{"thinking->speaking same text",3,4,0,0,0,1},\n'
            '{"speaking->speaking same text",4,4,0,0,0,0},\n'
            '{"caption changed",4,4,1,0,0,1},\n'
            '{"speaking->idle same text",4,1,0,0,0,1},\n'
            '{"speaking->thinking same text",4,3,0,0,0,1},\n'
            '{"answer changed",3,3,0,1,0,1},\n'
            '{"locked changed",3,3,0,0,1,1},\n'
            '{"first frame",-1,1,0,0,0,1},\n'
            '{"idle steady",1,1,0,0,0,0},\n'
            '{"listening->thinking same text",2,3,0,0,0,1}};\n'
            'int bad=0;for(unsigned i=0;i<sizeof t/sizeof*t;i++){'
            'int got=stopwatch_caption_refresh(t[i].p,t[i].m,t[i].fr,t[i].a,t[i].l);'
            'printf("%s %s got=%d want=%d\\n",got==t[i].want?"OK  ":"FAIL",t[i].n,got,t[i].want);'
            'if(got!=t[i].want)bad++;}return bad;}\n')
        subprocess.run(["cc", "-std=gnu11", "-Wall", "-Wextra", "-Werror",
                        "-I", str(M), str(d / "h.c"), "-o", str(d / "h")], check=True)
        o = subprocess.run([str(d / "h")], capture_output=True, text=True)
        print(o.stdout, end="")
        c("host cases", o.returncode == 0)
else:
    c("thinking->speaking same text refreshes (no fn in old tree)", False)

print("FAIL", f) if f else print("caption_refresh PASS")
sys.exit(1 if f else 0)
