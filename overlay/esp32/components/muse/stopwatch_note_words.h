#pragma once
/* Local (1.2.33): a recording's words, as Muse's server writes them down.
 * Pure, host-tested. */
#include <stdbool.h>
#include <stddef.h>
#include <string.h>

/* The words in a recording's chat row: "<words>\n[file:audio/wav ...]", or
 * "[Voice note]" until the server has written it down. False: none yet. */
static inline bool sw_note_words(const char *row, char *out, size_t cap)
{
    if (!row || !cap) return false;
    const char *end = !strncmp(row, "[file:", 6) ? row : strstr(row, "\n[file:");
    size_t n = end ? (size_t)(end - row) : strlen(row);
    while (n && (row[n - 1] == ' ' || row[n - 1] == '\n' || row[n - 1] == '\r')) n--;
    if (!n || (n == 12 && !strncmp(row, "[Voice note]", 12))) return false;
    if (n > cap - 1) {
        n = cap - 1;
        while (n && ((unsigned char)row[n] & 0xc0) == 0x80) n--;
    }
    memcpy(out, row, n);
    out[n] = '\0';
    return n > 0;
}
