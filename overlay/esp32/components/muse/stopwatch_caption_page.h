#pragma once
/* Live-call caption page cut, pure and host tested. The StopWatch call
 * face is the full read layout (11 lines, 32 px), so the event text size
 * is the only limit: 240 bytes, 80 Chinese characters a page (1.2.26; it
 * was 71, a page turn every three seconds of speech). */
#include <stddef.h>
#define CAPTION_PAGE_BYTES 240
static inline size_t stopwatch_caption_page_end(const char *text, size_t from,
                                                size_t visible, size_t response)
{
    size_t end = visible;
    if (from < response && response < end) end = response;
    if (end - from <= CAPTION_PAGE_BYTES) return end;
    size_t cut = from + CAPTION_PAGE_BYTES;
    while (cut > from && (text[cut] & 0xc0) == 0x80) --cut;
    if (cut == from) cut = from + CAPTION_PAGE_BYTES;   /* not UTF-8 */
    size_t word = cut;
    while (word > from && text[word] != ' ' && text[word] != '\n') --word;
    return word > from ? word : cut;
}
