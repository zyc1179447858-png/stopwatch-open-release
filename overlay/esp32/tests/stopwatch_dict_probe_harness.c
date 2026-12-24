/* Host behaviour tests: wired dictation PCM probe pure logic + lock gate. */
#include <stdio.h>
#include <string.h>
#include "stopwatch_dict_probe.h"
#include "stopwatch_lock_policy.h"
static int checks, failures;
#define CHECK(c) do { checks++; if (!(c)) { failures++; \
    printf("FAIL %s:%d %s\n", __FILE__, __LINE__, #c); } } while (0)
int main(void)
{
    uint8_t out[SW_DICT_CHUNK_MAX_BYTES];
    /* PCM16LE frames 0x0001,0xFF7F,-2 -> bytes 01 00 7f ff fe ff */
    CHECK(sw_dict_b64_decode("AQB///7/", out, sizeof(out)) == 6);
    CHECK(out[0]==0x01 && out[1]==0x00 && out[2]==0x7f && out[3]==0xff && out[4]==0xfe && out[5]==0xff);
    CHECK(sw_dict_b64_decode("AQI=", out, sizeof(out)) == 2 && out[0]==1 && out[1]==2);
    CHECK(sw_dict_b64_decode("AQ==", out, sizeof(out)) == 1);      /* odd: decode ok, accept refuses */
    CHECK(sw_dict_b64_decode("", out, sizeof(out)) == -1);
    CHECK(sw_dict_b64_decode("AQI", out, sizeof(out)) == -1);      /* not /4 */
    CHECK(sw_dict_b64_decode("AQ*=", out, sizeof(out)) == -1);     /* alphabet */
    CHECK(sw_dict_b64_decode("A=QI", out, sizeof(out)) == -1);     /* pad mid */
    CHECK(sw_dict_b64_decode("AQI=AAAA", out, sizeof(out)) == -1); /* pad not at end */
    CHECK(sw_dict_b64_decode("AQ I=", out, sizeof(out)) == -1);    /* whitespace */
    CHECK(sw_dict_b64_decode("AAAA", out, 2) == -1);               /* cap */
    CHECK(sw_dict_b64_decode(NULL, out, sizeof(out)) == -1);
    /* Accept: only while listening, whole frames, chunk + 15 s caps. */
    CHECK(sw_dict_pcm_accept(true, 0, 576));
    CHECK(!sw_dict_pcm_accept(false, 0, 576));          /* no probe: never into a voice note */
    CHECK(!sw_dict_pcm_accept(true, 0, 0));
    CHECK(!sw_dict_pcm_accept(true, 0, 3));             /* odd byte */
    CHECK(!sw_dict_pcm_accept(true, 0, 578));           /* chunk cap */
    CHECK(sw_dict_pcm_accept(true, SW_DICT_MAX_FRAMES - 288, 576));
    CHECK(!sw_dict_pcm_accept(true, SW_DICT_MAX_FRAMES - 287, 576));
    CHECK(!sw_dict_pcm_accept(true, SW_DICT_MAX_FRAMES, 2));
    CHECK(SW_DICT_MAX_FRAMES == 15 * 16000);
    /* A 576 B chunk base64s to 768 chars: ">dict.pcm=" + 768 + LF fits SERIAL_LINE 1024. */
    CHECK(10 + (SW_DICT_CHUNK_MAX_BYTES / 3) * 4 + 1 < 1024);
    /* Locked default-deny: every dict word refused, read-only unchanged. */
    CHECK(!sw_lock_console_allowed(true, "dict.begin"));
    CHECK(!sw_lock_console_allowed(true, "dict.pcm=AAAA"));
    CHECK(!sw_lock_console_allowed(true, "dict.end"));
    CHECK(!sw_lock_console_allowed(true, "dict.cancel"));
    CHECK(sw_lock_console_allowed(false, "dict.begin"));
    CHECK(sw_lock_console_allowed(true, "status"));
    printf("dict_probe checks=%d failures=%d\n", checks, failures);
    return failures ? 1 : 0;
}
