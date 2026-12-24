#!/usr/bin/env python3
"""1.2.35 lock review: the phone's identity key in the order the Bluetooth
Core Specification prints it (Vol 3 Part H, appendix D.7), and nothing secret
on the console. The vector is the specification's own; no real key is used."""
import pathlib, re, subprocess, sys, tempfile
ROOT = pathlib.Path(__file__).resolve().parents[1]; M = ROOT / "components/muse"
AES = r"""
static unsigned char sb[256];
static void aes_init(void) { unsigned char p = 1, q = 1; do { p = p ^ (unsigned char)(p << 1) ^ (p & 0x80 ? 0x1B : 0);
    q ^= q << 1; q ^= q << 2; q ^= q << 4; if (q & 0x80) q ^= 0x09;
    unsigned char x = q ^ (unsigned char)(q << 1 | q >> 7) ^ (unsigned char)(q << 2 | q >> 6) ^ (unsigned char)(q << 3 | q >> 5) ^ (unsigned char)(q << 4 | q >> 4);
    sb[p] = x ^ 0x63; } while (p != 1); sb[0] = 0x63; }
static unsigned char xt(unsigned char a) { return (unsigned char)(a << 1) ^ (a & 0x80 ? 0x1B : 0); }
static bool aes(const uint8_t key[16], const uint8_t in[16], uint8_t out[16]) {
    uint8_t w[176], s[16], t[16], rc = 1; memcpy(w, key, 16);
    for (int i = 16; i < 176; i += 4) { uint8_t k[4]; memcpy(k, w + i - 4, 4);
        if (i % 16 == 0) { uint8_t z = k[0]; k[0] = sb[k[1]] ^ rc; k[1] = sb[k[2]]; k[2] = sb[k[3]]; k[3] = sb[z]; rc = xt(rc); }
        for (int j = 0; j < 4; j++) w[i + j] = w[i - 16 + j] ^ k[j]; }
    for (int i = 0; i < 16; i++) s[i] = in[i] ^ w[i];
    for (int r = 1; r <= 10; r++) {
        for (int c = 0; c < 4; c++) for (int y = 0; y < 4; y++) t[4 * c + y] = sb[s[4 * ((c + y) % 4) + y]];
        for (int c = 0; c < 4; c++) { uint8_t *a = t + 4 * c, b[4]; memcpy(b, a, 4);
            if (r < 10) for (int y = 0; y < 4; y++) a[y] = xt(b[y]) ^ xt(b[(y + 1) % 4]) ^ b[(y + 1) % 4] ^ b[(y + 2) % 4] ^ b[(y + 3) % 4]; }
        for (int i = 0; i < 16; i++) s[i] = t[i] ^ w[16 * r + i]; }
    memcpy(out, s, 16); return true; }
"""
C = r"""
#include <stdio.h>
#include <string.h>
#include "stopwatch_prox_core.h"
""" + AES + r"""
static int bad; static void ok(const char *n, bool v) { printf("%s %s\n", v ? "PASS" : "FAIL", n); bad += !v; }
int main(void) {
    aes_init(); uint8_t k[16], in[16], o[16], rev[16];
    for (int i = 0; i < 16; i++) { k[i] = (uint8_t)i; in[i] = (uint8_t)(i * 17); }
    static const uint8_t fips[16] = { 0x69,0xc4,0xe0,0xd8,0x6a,0x7b,0x04,0x30,0xd8,0xcd,0xb7,0x80,0x70,0xb4,0xc5,0x5a };
    aes(k, in, o); ok("the test's AES (FIPS-197 C.1)", !memcmp(o, fips, 16));
    static const uint8_t addr[6] = { 0xaa, 0xfb, 0x0d, 0x94, 0x81, 0x70 }; uint8_t other[6]; memcpy(other, addr, 6); other[0] ^= 1;
    ok("the key as the specification prints it", sw_prox_parse_irk_hex("ec0234a357c8ad05341010a60a397d9b", k) && sw_prox_rpa_resolves(k, addr, aes));
    for (int i = 0; i < 16; i++) rev[i] = k[15 - i];
    ok("the same key backwards is refused", !sw_prox_rpa_resolves(rev, addr, aes));
    ok("another phone's address is refused", !sw_prox_rpa_resolves(k, other, aes));
    return bad != 0; }"""
bad = 0
with tempfile.TemporaryDirectory() as d:
    pathlib.Path(d, "t.c").write_text(C)
    b = subprocess.run(["cc", "-std=c11", "-Wall", "-Wextra", "-Werror", "-fsanitize=address,undefined", "-I", str(M), f"{d}/t.c", str(M / "stopwatch_prox_core.c"), "-o", f"{d}/t"], capture_output=True, text=True)
    if b.returncode: print("FAIL compiles\n", b.stderr[:2000]); sys.exit(1)
    r = subprocess.run([f"{d}/t"], capture_output=True, text=True); print(r.stdout, r.stderr[:500]); bad = r.returncode != 0
def calls(s):   # whole calls, over as many lines as they take
    for m in re.finditer(r"\b(ESP_LOG\w|ESP_LOG_BUFFER\w*|printf|ets_printf|puts|reply)\s*\(", s):
        i, n = m.end(), 1
        while n and i < len(s): n += (s[i] == "(") - (s[i] == ")"); i += 1
        yield s[m.start():i]
inp, prov, prox, stt, pas = ((M / f).read_text() for f in ("muse_input.c", "stopwatch_prov.c", "stopwatch_proximity.c", "stopwatch_stt.c", "muse_passcode.c"))
secret = re.compile(r"(?<![\w.])(irk|s_irk|rest|json|line|key|s_key|digits|salt|hash|addr|s_cache)\b(?!\w)")
def leaks(src): return [c for c in calls(src) if secret.search(re.sub(r'"(\\.|[^"\\])*"', "", c)) and not re.search(r"^reply\((ok|irk_write|stopwatch_stt_ready)", c)]
for f, s in (("stopwatch_prov.c", prov), ("stopwatch_proximity.c", prox), ("stopwatch_stt.c", stt), ("muse_passcode.c", pas)):
    l = leaks(s); print("PASS" if not l else "FAIL", "no secret printed or logged:", f, l[:2]); bad |= bool(l)
i = inp.index("c == '>'"); body = inp[i:inp.index("c == 'd' || c == 'u'", i)]
wipe = "volatile char *p = line; for (int i = 0; i < SERIAL_LINE; i++) p[i] = 0;"
for n, good in (("a provisioning line is wiped whichever way it came", body.count("stopwatch_prov_wired(line)") == 2 and body.count(wipe) == 2),
                ("and never echoed", not [c for c in calls(body) if "line" in c]),
                ("nor taken from Bluetooth", "stopwatch_prov" not in inp[inp.index("static bool console_command("):inp.index("static bool stopwatch_prov_wired")]),
                ("signal strength is off until asked, says nothing else", 'printf("SWPROX RSSI %d\\n"' in prox and "SW_PROX_MEASURE_MS" in prox),
                ("the scan flag is shared safely", "atomic_bool s_scanning" in prox),
                ("12 h is the passcode's own clock", "sw_lock_cap_due(" in pas)):
    print("PASS" if good else "FAIL", n); bad |= not good
sys.exit(bad)
