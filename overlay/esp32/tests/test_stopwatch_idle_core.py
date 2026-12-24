#!/usr/bin/env python3
"""Idle face core: pack checks, differential frames, timing, state choice and
the Chinese status table, on the shipped stopwatch_idle_core.c.
Run from esp32/ : python3 tests/test_stopwatch_idle_core.py [esp32_root]"""
import os, re, struct, subprocess, sys, tempfile, zlib

ROOT = sys.argv[1] if len(sys.argv) > 1 else os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
M = f"{ROOT}/components/muse"
PX = 466

def pack(frames, **bad):
    """frames: (state, frame, (x,y,w,h), raw)"""
    pos, index, body = 20 + 12 * len(frames), b"", b""
    for s, f, box, raw in frames:
        z = zlib.compress(raw, 9)
        rec = struct.pack("<4H2I", *box, len(raw), len(z)) + z
        index += struct.pack("<BBHII", s, int(f > 0), f, pos, len(rec)); body += rec; pos += len(rec)
    return struct.pack("<4s4H2I", b"BANI", 1, PX, PX, 6, len(frames), 20) + index + body

def solid(v, n): return struct.pack("<H", v) * n

base = [(s, 0, (0, 0, PX, PX), solid(0x100 + s, PX * PX)) for s in range(6)]
diffs = [(0, 1, (10, 10, 40, 30), solid(0xAAAA, 1200)), (0, 2, (30, 20, 50, 60), solid(0xBBBB, 3000)),
         (2, 1, (0, 0, 5, 5), solid(0xCCCC, 25))]
good = pack(base + diffs)
def poke(at, data): return good[:at] + data + good[at + len(data):]
first_diff = struct.unpack("<I", good[20 + 12 * 6 + 4:20 + 12 * 6 + 8])[0]
packs = {
    "good": good, "magic": poke(0, b"SWBG"), "version": poke(4, b"\2\0"), "width": poke(6, b"\0\1"),
    "count0": poke(12, b"\0" * 4), "count_big": poke(12, b"\xff" * 4), "index_far": poke(16, b"\xff" * 4),
    "state9": poke(20, b"\x09"), "dup": poke(20 + 12, b"\0"), "offset_far": poke(24, b"\xff\xff\xff\x7f"),
    "bytes_far": poke(28, b"\xff\xff\xff\x7f"), "rect_out": poke(first_diff, struct.pack("<H", 450)),
    "no_sleep": pack(base[:5]), "short": good[:30],
}
def reel(ms=(100, 50, 40, 0, 30, 200), n=5, cut=0, index=None, far=0, wide=0):
    """Frame i: colour number i everywhere but a top row that counts; state s colour c = s * 1000 + c."""
    at = 20 + 12 + 12 * 512; pos, idx, body = at + 104 * n, b"", b""
    head = struct.pack("<6H", *ms) + b"".join(struct.pack("<H", s * 1000 + c) for s in range(6) for c in range(256)) + b"".join(struct.pack("<H", 10000 + s * 1000 + c) for s in range(6) for c in range(256))
    for i in range(n):
        z = zlib.compress(bytes(x % 256 for x in range(PX)) + bytes([i]) * (PX * PX - PX - 1) + b"\xff", 9)
        idx += struct.pack("<2I", pos + far, len(z)); body += z; pos += len(z)
    for s in range(6):
        for i in range(n):   # state 3 alone has faces: 4 x 2 at (460 - i, 100), one corner see-through
            z = zlib.compress(bytes([i, 1, 2, 3, 4, 5, 6, 255]), 9) if s == 3 else b""
            idx += struct.pack("<2I4H", pos if z else 0, len(z), 460 - i + wide, 100, 4, 2); body += z; pos += len(z)
    b = struct.pack("<4s4H2I", b"BANI", 2, PX, PX, 6, n, at if index is None else index) + head + idx + body
    return b[:len(b) - cut]
packs |= {"reel": reel(), "reel_none": reel(n=0), "reel_many": reel(n=97), "reel_cut": reel(cut=9), "reel_index": reel(index=40), "reel_far": reel(far=0x7fffffff), "reel_wide": reel(wide=3)}
def spoil(at):   # the stream an index entry names, its check sum broken
    b = bytearray(packs["reel"]); off, z = struct.unpack_from("<2I", b, at); b[off + z - 1] ^= 0xFF; return bytes(b)
packs["reel_bad"] = spoil(20 + 12 + 12 * 512 + 4 * 8); packs["face_bad"] = spoil(20 + 12 + 12 * 512 + 5 * 8 + 16 * (3 * 5 + 4))
corrupt = bytearray(good); corrupt[first_diff + 16 + 4] ^= 0xFF; packs["corrupt"] = bytes(corrupt)

SRC = r'''
#include "stopwatch_idle_core.h"
#include "stopwatch_face_patterns.h"
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <zlib.h>
static uint8_t *f; static long n; static int fail_alloc = -1; static int live;
static bool rd(void *c, uint32_t o, void *d, uint32_t l){(void)c; if((long)o+(long)l>n) return false; memcpy(d,f+o,l); return true;}
static bool inf(const uint8_t *z, uint32_t zl, uint8_t *d, uint32_t raw){uLongf g=raw; return uncompress(d,&g,z,zl)==Z_OK && g==raw;}
static void *al(size_t s){ if(fail_alloc==0) return NULL; if(fail_alloc>0) fail_alloc--; live++; return malloc(s);}
static void rl(void *p){ live--; free(p);}
static void load(const char *d,const char *p){char b[512];snprintf(b,512,"%s/%s",d,p);FILE*h=fopen(b,"rb");fseek(h,0,2);n=ftell(h);rewind(h);free(f);f=malloc(n);fread(f,1,n,h);fclose(h);}
static int fails;
#define CHK(name,c) do{int ok_=!!(c);printf("%s %s\n",ok_?"PASS":"FAIL",name);fails+=!ok_;}while(0)
static uint16_t at(sw_facepack_t*b,int x,int y){return b->canvas[y*466+x];}
static bool pure(sw_facepack_t*b,uint16_t v){for(int i=0;i<466*466;i++)if(b->canvas[i]!=v)return false;return true;}
int main(int c,char**v){
  static sw_facepack_t b; sw_facepack_io_t io={rd,inf,al,rl,NULL}; sw_rect_t d;
  for(int i=2;i<c;i++){ load(v[1],v[i]); char m[64]; snprintf(m,64,"reject %s",v[i]); CHK(m,!sw_facepack_open(&b,&io,n)); CHK("rejected pack never draws",sw_facepack_show(&b,0,0,&d)==SW_SHOW_BAD);}
  load(v[1],"good"); CHK("good opens",sw_facepack_open(&b,&io,n));
  fail_alloc=0; CHK("no memory is retryable",sw_facepack_show(&b,0,0,&d)==SW_SHOW_NOMEM); fail_alloc=-1;
  CHK("then draws base",sw_facepack_show(&b,0,0,&d)==SW_SHOW_DREW&&pure(&b,0x100)&&d.w==466&&d.h==466);
  CHK("same frame is free",sw_facepack_show(&b,0,0,&d)==SW_SHOW_SAME);
  CHK("diff 1",sw_facepack_show(&b,0,1,&d)==SW_SHOW_DREW&&at(&b,10,10)==0xAAAA&&at(&b,49,39)==0xAAAA&&at(&b,50,39)==0x100&&d.x==10&&d.w==40&&d.h==30);
  CHK("overlapping diff 2 leaves nothing of 1",sw_facepack_show(&b,0,2,&d)==SW_SHOW_DREW&&at(&b,10,10)==0x100&&at(&b,31,21)==0xBBBB&&d.x==10&&d.y==10&&d.w==70&&d.h==70);
  CHK("back to frame 0 exactly",sw_facepack_show(&b,0,0,&d)==SW_SHOW_DREW&&pure(&b,0x100)&&d.x==30&&d.w==50);
  fail_alloc=0; CHK("no memory mid animation",sw_facepack_show(&b,0,1,&d)==SW_SHOW_NOMEM&&pure(&b,0x100)); fail_alloc=-1;
  sw_facepack_show(&b,0,1,&d);
  CHK("state change from a diff",sw_facepack_show(&b,2,0,&d)==SW_SHOW_DREW&&pure(&b,0x102));
  CHK("straight into a diff",sw_facepack_show(&b,0,2,&d)==SW_SHOW_DREW&&at(&b,31,21)==0xBBBB&&d.w==466);
  CHK("missing frame shows frame 0",sw_facepack_show(&b,5,2,&d)==SW_SHOW_DREW&&pure(&b,0x105));
  CHK("only the two buffers are held",live==2);
  load(v[1],"corrupt"); memset(&b,0,sizeof b); CHK("corrupt opens",sw_facepack_open(&b,&io,n));
  sw_facepack_show(&b,0,0,&d); CHK("corrupt diff is bad, picture whole",sw_facepack_show(&b,0,1,&d)==SW_SHOW_BAD&&pure(&b,0x100));
  load(v[1],"good"); memset(&b,0,sizeof b); sw_facepack_open(&b,&io,n); sw_facepack_show(&b,0,1,&d); void *same=b.canvas;
  load(v[1],"reel"); CHK("a reel opens in the same canvas",sw_facepack_reopen(&b,&io,n)&&b.reel==5&&b.canvas==same);
  CHK("reel end is the file's",sw_facepack_pack_end(&io,n)==(uint32_t)n);
  fail_alloc=0; CHK("reel: no memory is retryable",sw_facepack_show(&b,0,0,&d)==SW_SHOW_NOMEM); fail_alloc=-1;
  int wrong=0; for(int s=0;s<6;s++) for(int f=0;f<5;f++){ if(sw_facepack_show(&b,s,f,&d)!=SW_SHOW_DREW||d.w!=466||d.h!=466) wrong++;
    for(int x=0;x<466;x++) wrong+=at(&b,x,0)!=s*1000+x%256; for(int i=466;i<466*466-1;i++) { int x=i%466-(460-f),y=i/466-100; int in=s==3&&x>=0&&x<4&&(y==0||y==1)&&!(x==3&&y==1); wrong+=b.canvas[i]!=(in?13000+(y*4+x?y*4+x:f):s*1000+f); } wrong+=at(&b,465,465)!=s*1000+255; }
  CHK("every reel frame in every state's colours",!wrong); CHK("reel: same is free",sw_facepack_show(&b,5,4,&d)==SW_SHOW_SAME);
  CHK("reel: past the end is the first",sw_facepack_show(&b,5,9,&d)==SW_SHOW_DREW&&b.frame==0);
  CHK("reel pace",sw_facepack_frame(&b,0,99)==0&&sw_facepack_frame(&b,0,100)==1&&sw_facepack_frame(&b,0,500)==0&&sw_facepack_frame(&b,1,100)==2&&sw_facepack_frame(&b,3,99999)==0&&sw_facepack_frame(&b,0,-5)==0);
  load(v[1],"reel_bad"); CHK("bad reel opens",sw_facepack_reopen(&b,&io,n)); sw_facepack_show(&b,0,0,&d); CHK("its bad frame is refused",sw_facepack_show(&b,0,4,&d)==SW_SHOW_BAD&&b.state==-1);
  load(v[1],"face_bad"); CHK("bad face opens",sw_facepack_reopen(&b,&io,n)); CHK("a bad face is refused, the rest is fine",sw_facepack_show(&b,3,4,&d)==SW_SHOW_BAD&&b.state==-1&&sw_facepack_show(&b,2,4,&d)==SW_SHOW_DREW);
  load(v[1],"good"); CHK("and back to an old pack",sw_facepack_reopen(&b,&io,n)&&!b.reel&&sw_facepack_show(&b,2,0,&d)==SW_SHOW_DREW&&pure(&b,0x102)&&sw_facepack_frame(&b,0,2400)==1);
  struct{int s;int ms;int f;}t[]={{0,0,0},{0,2399,0},{0,2400,1},{0,2499,1},{0,2500,0},{0,4300,2},{0,4479,2},{0,4480,0},{0,6880,1},
    {1,1299,0},{1,1300,1},{1,1540,0},{2,649,0},{2,650,1},{2,760,2},{2,895,1},{2,1005,2},{2,1140,0},{3,99999,0},
    {4,379,0},{4,380,1},{4,549,1},{4,550,0},{4,999999,0},{5,5000,0}};
  int bad=0; for(size_t i=0;i<sizeof t/sizeof*t;i++) if(sw_facepack_frame_at(t[i].s,t[i].ms)!=t[i].f){bad++;printf("  frame s%d t%d\n",t[i].s,t[i].ms);} CHK("frame table",!bad);
  CHK("listening",sw_facepack_pick(SW_ACT_LISTENING,0,1,1,3)==SW_FACEPACK_LISTENING);
  CHK("thinking at night",sw_facepack_pick(SW_ACT_THINKING,0,0,0,3)==SW_FACEPACK_THINKING);
  CHK("error cries",sw_facepack_pick(SW_ACT_ERROR,0,0,0,12)==SW_FACEPACK_ERROR&&sw_facepack_pick(SW_ACT_IDLE,1,1,1,3)==SW_FACEPACK_ERROR);
  CHK("finished is happy",sw_facepack_pick(SW_ACT_IDLE,0,0,1,2)==SW_FACEPACK_HAPPY);
  CHK("night sleeps 23-06",sw_facepack_pick(SW_ACT_IDLE,0,0,0,23)==SW_FACEPACK_SLEEP&&sw_facepack_pick(SW_ACT_IDLE,0,0,0,0)==SW_FACEPACK_SLEEP&&sw_facepack_pick(SW_ACT_IDLE,0,0,0,5)==SW_FACEPACK_SLEEP);
  CHK("day and unset clock idle",sw_facepack_pick(SW_ACT_IDLE,0,0,0,6)==SW_FACEPACK_IDLE&&sw_facepack_pick(SW_ACT_IDLE,0,0,0,22)==SW_FACEPACK_IDLE&&sw_facepack_pick(SW_ACT_IDLE,0,0,0,-1)==SW_FACEPACK_IDLE);
  bool e; CHK("zh any case",!strcmp(sw_idle_zh("DIDN'T CATCH THAT",&e),"没听清，再说一次")&&e);
  CHK("zh with a status code",!strcmp(sw_idle_zh("MUSE DIDN'T TAKE THE CALL (503)",&e),"Muse 没接通话")&&e&&!strcmp(sw_idle_zh("(x)",&e),"(x)")&&!strcmp(sw_idle_zh("Hello (503)",&e),"Hello (503)"));
  CHK("zh info",!strcmp(sw_idle_zh("Lights on",&e),"灯已开")&&!e);
  CHK("zh unknown unchanged",!strcmp(sw_idle_zh("Xyz",&e),"Xyz")&&!e&&!strcmp(sw_idle_zh(NULL,&e),""));
  printf("core_fails=%d\n",fails); return fails!=0;}
'''
fails = []
def chk(name, ok):
    print(("PASS " if ok else "FAIL ") + name)
    if not ok: fails.append(name)
def read(p):
    try: return open(p, errors="ignore").read()
    except OSError: return ""

with tempfile.TemporaryDirectory() as d:
    for k, v in packs.items(): open(f"{d}/{k}", "wb").write(v)
    open(f"{d}/t.c", "w").write(SRC)
    r = subprocess.run(["cc", "-std=gnu11", "-Wall", "-Wextra", "-Werror", "-fsanitize=address,undefined", "-g", "-I", M,
                        f"{d}/t.c", f"{M}/stopwatch_idle_core.c", "-lz", "-o", f"{d}/t"], capture_output=True, text=True)
    if r.returncode: print(r.stderr[:1500])
    chk("core compiles", r.returncode == 0)
    if not r.returncode:
        r = subprocess.run([f"{d}/t", d] + [k for k in packs if k not in ("good", "corrupt", "reel", "reel_bad", "face_bad")], capture_output=True, text=True)
        print(r.stdout, r.stderr[:1500]); chk("core behaviour", r.returncode == 0)

# Every Chinese line must exist in the 20px face and fit the round screen's foot.
src = read(f"{M}/stopwatch_idle_core.c")
zh = re.findall(r'\{ "[^"]+", "([^"]+)", (?:true|false) \}', src)
font = {int(x, 16) for x in re.findall(r"/\* U\+([0-9A-F]+)", read(f"{M}/fonts/stopwatch_font_a_20.c"))}
chk("status table present", len(zh) > 50)
chk("every status glyph is in the 20px face", not [c for s in zh for c in s if ord(c) not in font])
chk("every status fits 176 px", not [s for s in zh if sum(20 if ord(c) > 0x2E7F else 11 for c in s) > 176])
known = {e.lower() for e in re.findall(r'\{ "([^"]+)", "', src)}
used = set()
for f in ("stopwatch_ha.c", "muse_voice.c", "muse_chat_session.cpp"):
    t = read(f"{M}/{f}")
    used |= set(re.findall(r'(?:hint = |return night \? |: |return )"((?:Lights|Night light|Not home|Locked|No clock|No device)[^"]*)"', t))
    used |= set(re.findall(r'(?:go_idle|too_short|turn_fail)\("([^"]+)"\)', t))
used |= set(re.findall(r'case MUSE_VC_END_\w+: return "([^"]+)"', read(f"{M}/muse_voice_call_core.c")))
used |= set(re.findall(r'strlcpy\(s_error, "([^"]+)"', read(f"{M}/muse_voice_call.cpp")))
missing = {u for u in used if u.lower() not in known and not u.startswith("probe-")}
print("missing:", sorted(missing)); chk("every hint and failure has its Chinese", not missing)
print(f"fails={len(fails)}"); sys.exit(bool(fails))
