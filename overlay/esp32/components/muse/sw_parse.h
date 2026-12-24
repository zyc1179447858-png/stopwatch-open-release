#ifndef SW_PARSE_H
#define SW_PARSE_H

#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>

#include "sw_parse_config.h"

typedef enum {
    SW_PARSE_PLAIN,
    SW_PARSE_SHORT,
    SW_PARSE_HERO,
    SW_PARSE_LONG,
} sw_parse_mode;

typedef enum {
    SW_PARSE_WARM,
    SW_PARSE_AMBER,
    SW_PARSE_RED,
} sw_parse_color;

typedef struct {
    uint_least16_t offset;
    uint_least16_t length;
    sw_parse_color color;
} sw_parse_span;

typedef struct {
    sw_parse_span spans[SW_PARSE_MAX_SPANS];
    size_t count;
    bool truncated;
} sw_parse_span_table;

typedef struct {
    char title[SW_PARSE_TITLE_CAP];
    char hero_value[SW_PARSE_HERO_VALUE_CAP];
    char hero_unit[SW_PARSE_HERO_UNIT_CAP];
    char body[SW_PARSE_BODY_CAP];
    char action[SW_PARSE_ACTION_CAP];
    sw_parse_mode mode;
    bool fallback;
    bool input_truncated;
    bool invalid_utf8;
    sw_parse_span_table body_spans;
    sw_parse_span_table action_spans;
} sw_parse_result;

/*
 * Parses the first SW_PARSE_INPUT_MAX bytes of a NUL-terminated UTF-8 string.
 * Malformed bytes are skipped. A UTF-8 sequence cut by the input byte limit is
 * dropped. NULL input means empty input. A NULL result pointer is ignored.
 * Input and result must occupy disjoint storage.
 * It is not reentrant: the scratch is one shared PSRAM buffer (LVGL task only).
 *
 * All strings are NUL-terminated. Absent hero and action strings are empty.
 * Span offsets and lengths are UTF-8 bytes relative to the associated output
 * string. The tables include warm ranges and retain adjacent colored matches
 * as distinct spans. An uncovered suffix after table truncation is warm.
 */
void sw_parse(const char *input, sw_parse_result *result);

#endif
