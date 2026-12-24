#define SW_PARSE_DEFINE_RULES
#include "sw_parse.h"
#undef SW_PARSE_DEFINE_RULES

#include <string.h>

_Static_assert(SW_PARSE_INPUT_MAX <= UINT_LEAST16_MAX,
               "byte offsets must fit in sw_parse_span");
_Static_assert(SW_PARSE_MAX_CODEPOINTS >= SW_PARSE_INPUT_MAX,
               "the code-point array must hold the full ASCII input prefix");
_Static_assert(SW_PARSE_UTF8_MAX_WIDTH == 4u, "UTF-8 has a four-byte maximum");

typedef uint_least32_t Rune;

/* Scratch for sw_parse()/build_spans(): file-scope PSRAM, never the stack.
 * 1.2.12 kept Rune codepoints[2048] (8 KB) plus marks[2048] on the stack;
 * the sw_parse frame alone was 8752 B on the 8192 B LVGL task stack, so a
 * long reply wrote its code points through the saved registers (panic PC
 * was the code point for the battery character). The only caller is the
 * LVGL frame tick (muse_ui.c stopwatch_a_show), so one shared scratch is
 * enough; sw_parse is not reentrant. Host builds get plain statics. */
#if defined(CONFIG_SPIRAM_ALLOW_BSS_SEG_EXTERNAL_MEMORY) && CONFIG_SPIRAM_ALLOW_BSS_SEG_EXTERNAL_MEMORY && __has_include("esp_attr.h")
#include "esp_attr.h"
#define SW_PARSE_PSRAM EXT_RAM_BSS_ATTR
#else
#define SW_PARSE_PSRAM
#endif
static Rune s_codepoints[SW_PARSE_MAX_CODEPOINTS] SW_PARSE_PSRAM;
static unsigned char s_marks[SW_PARSE_MAX_CODEPOINTS] SW_PARSE_PSRAM;

typedef struct {
    const Rune *cp;
    size_t len;
} Text;

typedef enum {
    NUMBER_PLAIN,
    NUMBER_MONEY,
    NUMBER_DATE,
    NUMBER_TIME,
    NUMBER_PERCENT,
    NUMBER_TEMPERATURE,
    NUMBER_ID,
} NumberKind;

typedef struct {
    NumberKind kind;
    size_t start;
    size_t end;
    size_t value_end;
    size_t amber_end;
    size_t phrase_start;
    const char *unit;
    int chinese_value;
} Number;

static Text slice(Text text, size_t start, size_t end)
{
    return (Text){text.cp + start, end - start};
}

static bool is_ascii_digit(Rune cp)
{
    return cp >= U'0' && cp <= U'9';
}

static bool is_ascii_alpha(Rune cp)
{
    return (cp >= U'a' && cp <= U'z') || (cp >= U'A' && cp <= U'Z');
}

static Rune lower_for_rules(Rune cp)
{
    if (cp >= U'A' && cp <= U'Z') {
        return cp + (U'a' - U'A');
    }
    /* The Kelvin sign lowercases to an ASCII letter in the dictionaries. */
    return cp == 0x212au ? U'k' : cp;
}

static bool is_space(Rune cp)
{
    /* Python str.isspace(), including the four ASCII information separators. */
    return (cp >= 0x09u && cp <= 0x0du) || (cp >= 0x1cu && cp <= 0x20u) ||
           cp == 0x85u || cp == 0xa0u || cp == 0x1680u ||
           (cp >= 0x2000u && cp <= 0x200au) || cp == 0x2028u ||
           cp == 0x2029u || cp == 0x202fu || cp == 0x205fu || cp == 0x3000u;
}

static bool in_set(Rune cp, const Rune *set)
{
    for (; *set != 0; ++set) {
        if (cp == *set) {
            return true;
        }
    }
    return false;
}

static Text strip(Text text)
{
    while (text.len > 0 && is_space(text.cp[0])) {
        ++text.cp;
        --text.len;
    }
    while (text.len > 0 && is_space(text.cp[text.len - 1])) {
        --text.len;
    }
    return text;
}

static Text rstrip_set(Text text, const Rune *set)
{
    while (text.len > 0 && in_set(text.cp[text.len - 1], set)) {
        --text.len;
    }
    return text;
}

/* Width on success, zero for a malformed byte, -1 for a valid partial prefix. */
static int decode_utf8(const unsigned char *bytes, size_t available, Rune *cp)
{
    unsigned char lead = bytes[0];
    int width;
    Rune value;

    if (lead <= 0x7f) {
        *cp = lead;
        return 1;
    }
    if (lead >= 0xc2 && lead <= 0xdf) {
        width = 2;
        value = lead & 0x1fu;
    } else if (lead >= 0xe0 && lead <= 0xef) {
        width = 3;
        value = lead & 0x0fu;
    } else if (lead >= 0xf0 && lead <= 0xf4) {
        width = 4;
        value = lead & 0x07u;
    } else {
        return 0;
    }

    for (int i = 1; i < width; ++i) {
        if ((size_t)i >= available) {
            return -1;
        }
        unsigned char byte = bytes[i];
        if ((byte & 0xc0u) != 0x80u) {
            return 0;
        }
        if (i == 1 && ((lead == 0xe0 && byte < 0xa0) ||
                       (lead == 0xed && byte >= 0xa0) ||
                       (lead == 0xf0 && byte < 0x90) ||
                       (lead == 0xf4 && byte >= 0x90))) {
            return 0;
        }
        value = (value << 6) | (byte & 0x3fu);
    }
    *cp = value;
    return width;
}

static Text read_input(const char *input, Rune *buffer, sw_parse_result *result)
{
    size_t bytes = 0;
    size_t count = 0;
    if (input == NULL) {
        return (Text){buffer, 0};
    }
    while (bytes < SW_PARSE_INPUT_MAX && input[bytes] != '\0') {
        ++bytes;
    }
    result->input_truncated = bytes == SW_PARSE_INPUT_MAX && input[bytes] != '\0';
    for (size_t i = 0; i < bytes;) {
        Rune cp;
        int width = decode_utf8((const unsigned char *)input + i, bytes - i, &cp);
        if (width > 0) {
            buffer[count++] = cp;
            i += (size_t)width;
        } else {
            if (width < 0 && result->input_truncated) {
                break;
            }
            result->invalid_utf8 = true;
            ++i;
        }
    }
    return (Text){buffer, count};
}

static size_t utf8_width(Rune cp)
{
    if (cp <= 0x7fu) {
        return 1;
    }
    if (cp <= 0x7ffu) {
        return 2;
    }
    return cp <= 0xffffu ? 3u : 4u;
}

/* The caller supplies room for all decoded code points plus the terminator. */
static void write_text(char *output, Text text)
{
    static const unsigned char lead[] = {0, 0, 0xc0, 0xe0, 0xf0};
    for (size_t i = 0; i < text.len; ++i) {
        Rune cp = text.cp[i];
        size_t width = utf8_width(cp);
        unsigned char bytes[SW_PARSE_UTF8_MAX_WIDTH];
        for (size_t j = width - 1; j > 0; --j) {
            bytes[j] = (unsigned char)(0x80u | (cp & 0x3fu));
            cp >>= 6;
        }
        bytes[0] = (unsigned char)(lead[width] | cp);
        memcpy(output, bytes, width);
        output += width;
    }
    *output = '\0';
}

static void copy_label(char *output, size_t cap, const char *label)
{
    size_t bytes = strlen(label);
    if (bytes >= cap) {
        bytes = cap - 1;
        while (((unsigned char)label[bytes] & 0xc0u) == 0x80u) {
            --bytes;
        }
    }
    memcpy(output, label, bytes);
    output[bytes] = '\0';
}

static size_t word_codepoints(const char *word)
{
    size_t count = 0;
    for (const unsigned char *p = (const unsigned char *)word; *p != 0; ++p) {
        count += (*p & 0xc0u) != 0x80u;
    }
    return count;
}

/* A match returns the number of input code points it consumes. */
static size_t prefix_length(Text text, const char *word, bool fold)
{
    const unsigned char *p = (const unsigned char *)word;
    size_t available = strlen(word);
    size_t i = 0;
    while (available > 0 && i < text.len) {
        Rune cp;
        int width = decode_utf8(p, available, &cp);
        if (width <= 0 || (fold ? lower_for_rules(text.cp[i]) : text.cp[i]) != cp) {
            return 0;
        }
        p += (size_t)width;
        available -= (size_t)width;
        ++i;
    }
    return available == 0 ? i : 0;
}

static size_t suffix_length(Text text, const char *word, bool fold)
{
    size_t length = word_codepoints(word);
    if (length > text.len) {
        return 0;
    }
    return prefix_length(slice(text, text.len - length, text.len), word, fold);
}

static bool contains_word(Text text, const char *word, bool fold)
{
    for (size_t i = 0; i < text.len; ++i) {
        if (prefix_length(slice(text, i, text.len), word, fold) != 0) {
            return true;
        }
    }
    return false;
}

static bool contains_any(Text text, const char *const *words, size_t count, bool fold)
{
    for (size_t i = 0; i < count; ++i) {
        if (contains_word(text, words[i], fold)) {
            return true;
        }
    }
    return false;
}

static bool at(Text text, size_t i, Rune cp)
{
    return i < text.len && text.cp[i] == cp;
}

static bool digit_at(Text text, size_t i)
{
    return i < text.len && is_ascii_digit(text.cp[i]);
}

static size_t after_digits(Text text, size_t i)
{
    while (digit_at(text, i)) {
        ++i;
    }
    return i;
}

static int cn_digit(Rune cp)
{
    for (size_t i = 0; i < SW_COUNT(sw_cn); ++i) {
        if (cp == sw_cn[i].cp) {
            return sw_cn[i].value;
        }
    }
    return -1;
}

static int cn_value(Text text)
{
    for (size_t i = 0; i < text.len; ++i) {
        if (text.cp[i] == SW_CN_TEN) {
            size_t right = text.len - i - 1;
            if (i > 1 || right > 1) {
                return -1;
            }
            int tens = i == 0 ? 1 : cn_digit(text.cp[0]);
            int ones = right == 0 ? 0 : cn_digit(text.cp[i + 1]);
            return tens * 10 + ones;
        }
    }
    return text.len == 1 ? cn_digit(text.cp[0]) : -1;
}

static const char *match_unit(Text text, size_t start, size_t *end, bool arabic)
{
    size_t pos = start + (at(text, start, U' ') ? 1u : 0u);
    const char *unit = NULL;
    size_t best = 0;
    Text suffix = slice(text, pos, text.len);

    for (size_t i = 0; i < SW_COUNT(sw_units); ++i) {
        size_t length = prefix_length(suffix, sw_units[i], true);
        if (length && strcmp(sw_units[i], SW_DAO_UNIT) == 0 &&
            (!arabic || (length < suffix.len &&
                         in_set(suffix.cp[length], SW_DAO_WORD_SUFFIX)))) {
            continue;   /* 一刀/3刀具/3刀流: not the money unit */
        }
        if (length > best) {
            unit = sw_units[i];
            best = length;
        }
    }
    for (size_t i = 0; i < SW_COUNT(sw_en_units); ++i) {
        size_t length = prefix_length(suffix, sw_en_units[i], true);
        if (length > best &&
            (length == suffix.len || !is_ascii_alpha(suffix.cp[length]))) {
            unit = sw_en_units[i];
            best = length;
        }
    }
    *end = unit == NULL ? start : pos + best;
    return unit;
}

static Number make_number(NumberKind kind, size_t start, size_t end,
                          size_t value_end, size_t amber_end)
{
    return (Number){kind, start, end, value_end, amber_end, start, NULL, -1};
}

static Number scan_money(Text text, size_t start)
{
    size_t i = after_digits(text, start + 1);
    while (i < text.len && in_set(text.cp[i], SW_MONEY_SEPARATORS) &&
           digit_at(text, i + 1)) {
        i = after_digits(text, i + 1);
    }
    return make_number(NUMBER_MONEY, start, i, i, i);
}

static Number scan_arabic(Text text, size_t start, bool negative)
{
    size_t first_digit = start + (negative ? 1u : 0u);
    size_t end = after_digits(text, first_digit);
    size_t digits = end - first_digit;

    if (!negative && digits == 4 && text.len - end >= 5 &&
        at(text, end, U'-') && digit_at(text, end + 1) &&
        digit_at(text, end + 2) && at(text, end + 3, U'-') &&
        digit_at(text, end + 4) &&
        (end + 5 == text.len || digit_at(text, end + 5))) {
        /* Python accepts a final one-digit day, but sets end two digits out. */
        size_t date_end = end + 6;
        return make_number(NUMBER_DATE, start, date_end, date_end, date_end);
    }
    if (!negative && at(text, end, U'月')) {
        size_t day_end = after_digits(text, end + 1);
        if (day_end > end + 1 && at(text, day_end, U'日')) {
            return make_number(NUMBER_DATE, start, day_end + 1, day_end + 1, day_end + 1);
        }
    }
    if (!negative && at(text, end, U':') &&
        digit_at(text, end + 1) && digit_at(text, end + 2)) {
        return make_number(NUMBER_TIME, start, end + 3, end + 3, end + 3);
    }
    if (at(text, end, U'.') && digit_at(text, end + 1)) {
        end = after_digits(text, end + 1);
    }
    if (at(text, end, U'%')) {
        Number num = make_number(NUMBER_PERCENT, start, end + 1, end, end + 1);
        num.unit = SW_PERCENT_UNIT;
        return num;
    }

    size_t temp_width = prefix_length(slice(text, end, text.len), SW_TEMP_TWO_CP, false);
    if (temp_width != 0 || at(text, end, SW_TEMP_ONE_CP)) {
        size_t temp_end = end + (temp_width != 0 ? temp_width : 1u);
        Number num = make_number(NUMBER_TEMPERATURE, start, temp_end, end, temp_end);
        num.unit = SW_TEMP_UNIT;
        return num;
    }

    Number num = make_number(NUMBER_PLAIN, start, end, end, end);
    num.unit = match_unit(text, end, &num.end, true);
    if (start > 0 && text.cp[start - 1] == SW_ORDINAL_PREFIX) {
        num.phrase_start = start - 1;
    }
    if (num.unit == NULL) {
        size_t prefix = suffix_length(slice(text, 0, start), SW_ROUND_PREFIX, true);
        if (prefix != 0) {
            num.unit = SW_ROUND_UNIT;
            num.phrase_start = start - prefix;
        } else if (digits >= SW_PARSE_ID_MIN_DIGITS) {
            num.kind = NUMBER_ID;
        }
    } else if (strcmp(num.unit, SW_TEMP_UNIT) == 0) {
        num.kind = NUMBER_TEMPERATURE;
        num.amber_end = num.end;
    }
    return num;
}

static bool next_number(Text text, size_t *cursor, Number *number)
{
    for (size_t i = *cursor; i < text.len;) {
        Rune cp = text.cp[i];
        if (in_set(cp, SW_CURRENCY) && digit_at(text, i + 1)) {
            *number = scan_money(text, i);
            *cursor = number->end;
            return true;
        }
        bool negative = cp == U'-' && digit_at(text, i + 1) &&
                        (i == 0 || !(is_ascii_alpha(text.cp[i - 1]) ||
                                     is_ascii_digit(text.cp[i - 1])));
        if (is_ascii_digit(cp) || negative) {
            *number = scan_arabic(text, i, negative);
            *cursor = number->end;
            return true;
        }
        if (cn_digit(cp) >= 0) {
            size_t j = i + 1;
            while (j < text.len && cn_digit(text.cp[j]) >= 0) {
                ++j;
            }
            int value = cn_value(slice(text, i, j));
            size_t end = j;
            const char *unit = value >= 0 ? match_unit(text, j, &end, false) : NULL;
            if (unit != NULL) {
                bool temp = strcmp(unit, SW_TEMP_UNIT) == 0;
                *number = make_number(temp ? NUMBER_TEMPERATURE : NUMBER_PLAIN,
                                      i, end, j, temp ? end : j);
                number->chinese_value = value;
                number->unit = unit;
                if (i > 0 && text.cp[i - 1] == SW_ORDINAL_PREFIX) {
                    number->phrase_start = i - 1;
                }
                *cursor = end;
                return true;
            }
            i = j;
        } else {
            ++i;
        }
    }
    *cursor = text.len;
    return false;
}

static bool starts_with_any(Text text, const char *const *words, size_t count)
{
    for (size_t i = 0; i < count; ++i) {
        if (prefix_length(text, words[i], true) != 0) {
            return true;
        }
    }
    return false;
}

static bool is_action(Text candidate)
{
    for (size_t i = 0; i < candidate.len && i <= SW_PARSE_TRIGGER_MAX_OFFSET; ++i) {
        if (starts_with_any(slice(candidate, i, candidate.len), sw_action_triggers,
                            SW_COUNT(sw_action_triggers))) {
            return true;
        }
    }
    return (candidate.len <= SW_PARSE_IMPERATIVE_MAX_CP &&
            candidate.len > 0 && candidate.cp[candidate.len - 1] == SW_ACTION_SUFFIX) ||
           starts_with_any(candidate, sw_action_starts, SW_COUNT(sw_action_starts));
}

static size_t rewind_temporal(Text text, size_t start)
{
    for (size_t pass = 0; pass < SW_PARSE_ACTION_PREFIX_PASSES; ++pass) {
        size_t previous = start;
        for (size_t i = 0; i < SW_COUNT(sw_temporal); ++i) {
            start -= suffix_length(slice(text, 0, start), sw_temporal[i], false);
        }
        Text prefix = slice(text, 0, start);
        size_t cursor = 0;
        Number num;
        while (next_number(prefix, &cursor, &num)) {
            if (num.end == start && (num.kind == NUMBER_TIME || num.kind == NUMBER_DATE)) {
                start = num.start;
                break;
            }
        }
        if (start == previous) {
            break;
        }
    }
    return start;
}

static Text extract_action(Text text, Text *action)
{
    Text trimmed = rstrip_set(text, SW_TERM);
    size_t first = trimmed.len;
    size_t last = trimmed.len;
    for (size_t i = 0; i < trimmed.len; ++i) {
        if (in_set(trimmed.cp[i], SW_SEPS)) {
            if (first == trimmed.len) {
                first = i;
            }
            last = i;
        }
    }
    if (last < trimmed.len) {
        Text candidate = strip(slice(trimmed, last + 1, trimmed.len));
        Text before = rstrip_set(slice(trimmed, 0, last), SW_TAIL_BEFORE_TRIM);
        if (before.len > 0 && candidate.len > 0 &&
            candidate.len <= SW_PARSE_ACTION_MAX_CP && is_action(candidate)) {
            *action = candidate;
            return before;
        }
    }
    if (first > 0 && first < trimmed.len) {
        Text candidate = strip(slice(trimmed, 0, first));
        Text rest = strip(slice(trimmed, first + 1, trimmed.len));
        if (rest.len > 0 && candidate.len <= SW_PARSE_ACTION_MAX_CP &&
            starts_with_any(candidate, sw_first_action_starts, SW_COUNT(sw_first_action_starts))) {
            *action = candidate;
            return rest;
        }
    }
    for (size_t i = trimmed.len; i > 1;) {
        --i;
        if (starts_with_any(slice(trimmed, i, trimmed.len), sw_action_triggers,
                            SW_COUNT(sw_action_triggers))) {
            size_t start = rewind_temporal(trimmed, i);
            Text before = rstrip_set(slice(trimmed, 0, start), SW_TRIGGER_BEFORE_TRIM);
            Text candidate = strip(slice(trimmed, start, trimmed.len));
            if (before.len >= SW_PARSE_ACTION_MIN_BODY_CP && candidate.len > 0 &&
                candidate.len <= SW_PARSE_ACTION_MAX_CP) {
                *action = candidate;
                return before;
            }
            return text;
        }
    }
    return last == trimmed.len ? trimmed : text;
}

static bool is_long(Text text)
{
    size_t count = 0;
    size_t lines = 0;
    bool has_content = false;
    for (size_t i = 0; i < text.len; ++i) {
        Rune cp = text.cp[i];
        count += cp != U' ' && cp != U'\n';
        if (cp == U'\n') {
            has_content = false;
        } else if (!has_content && !is_space(cp)) {
            ++lines;
            has_content = true;
        }
    }
    return count > SW_PARSE_SHORT_MAX_CP || lines >= SW_PARSE_LONG_LINES;
}

static const char *title_for(Text text)
{
    for (size_t i = 0; i < SW_COUNT(sw_titles); ++i) {
        if (contains_any(text, sw_titles[i].words, sw_titles[i].count, true)) {
            return sw_titles[i].name;
        }
    }
    return NULL;
}

static bool negated(Text body, size_t start)
{
    size_t first = start > SW_PARSE_NEGATION_LOOKBACK ? start - SW_PARSE_NEGATION_LOOKBACK : 0;
    for (size_t i = first; i < start; ++i) {
        if (in_set(body.cp[i], SW_NEGATION)) {
            return true;
        }
    }
    return false;
}

static size_t decimal_digits(unsigned value)
{
    size_t count = 1;
    while (value >= 10u) {
        value /= 10u;
        ++count;
    }
    return count;
}

static size_t hero_chars(Text body, Number num)
{
    if (num.chinese_value >= 0) {
        return decimal_digits((unsigned)num.chinese_value);
    }
    return num.value_end - num.start - (at(body, num.start, U'-') ? 1u : 0u);
}

static bool select_hero(Text body, Number *hero, bool *fallback)
{
    size_t cursor = 0;
    size_t count = 0;
    bool has_unit = false;
    Number num;
    while (next_number(body, &cursor, &num)) {
        ++count;
        if (num.unit != NULL) {
            has_unit = true;
            *hero = num;
        }
        if (count > 1 && has_unit) {
            *fallback = true;
            return false;
        }
    }
    if (!has_unit) {
        return false;
    }
    *fallback = hero_chars(body, *hero) > SW_PARSE_HERO_MAX_CHARS ||
                negated(body, hero->start);
    return !*fallback;
}

static void write_hero(sw_parse_result *result, Text body, Number num)
{
    if (num.chinese_value >= 0) {
        unsigned value = (unsigned)num.chinese_value;
        size_t length = decimal_digits(value);
        result->hero_value[length] = '\0';
        do {
            result->hero_value[--length] = (char)('0' + value % 10u);
            value /= 10u;
        } while (length > 0);
    } else {
        write_text(result->hero_value, slice(body, num.start, num.value_end));
    }
    copy_label(result->hero_unit, sizeof(result->hero_unit), num.unit);
}

static Text rewrite_hero(Text body, Number num, Rune *buffer)
{
    if (num.end < body.len && in_set(body.cp[num.end], SW_REWRITE_KEEP_SUFFIX)) {
        return body;
    }

    size_t len = 0;
    bool pending_space = false;
    for (size_t i = 0; i < body.len; ++i) {
        if (i >= num.phrase_start && i < num.end) {
            continue;
        }
        Rune cp = body.cp[i];
        if (is_space(cp)) {
            pending_space = len > 0;
        } else {
            if (pending_space) {
                buffer[len++] = U' ';
                pending_space = false;
            }
            buffer[len++] = cp;
        }
    }
    Text rewritten = rstrip_set((Text){buffer, len}, SW_REWRITE_TRAILING);
    while (rewritten.len > 0 && in_set(rewritten.cp[0], SW_REWRITE_LEADING)) {
        ++rewritten.cp;
        --rewritten.len;
    }
    return rewritten.len >= SW_PARSE_REWRITE_MIN_CP ? rewritten : body;
}

enum SpanMark {
    MARK_WARM,
    MARK_CONTINUATION,
    MARK_AMBER,
    MARK_RED,
};

static void mark_span(unsigned char *marks, size_t start, size_t end, enum SpanMark mark)
{
    marks[start] = (unsigned char)mark;
    memset(marks + start + 1, MARK_CONTINUATION, end - start - 1);
}

static bool span_is_warm(const unsigned char *marks, size_t start, size_t end)
{
    for (size_t i = start; i < end; ++i) {
        if (marks[i] != MARK_WARM) {
            return false;
        }
    }
    return true;
}

static void mark_red(Text text, unsigned char *marks)
{
    size_t lengths[SW_COUNT(sw_red)];
    size_t longest = 0;
    for (size_t i = 0; i < SW_COUNT(sw_red); ++i) {
        lengths[i] = word_codepoints(sw_red[i]);
        if (lengths[i] > longest) {
            longest = lengths[i];
        }
    }
    for (size_t length = longest; length > 0; --length) {
        if (length > text.len) {
            continue;
        }
        for (size_t w = 0; w < SW_COUNT(sw_red); ++w) {
            if (lengths[w] != length) {
                continue;
            }
            for (size_t i = 0; i <= text.len - length; ++i) {
                if (prefix_length(slice(text, i, text.len), sw_red[w], true) != 0 &&
                    span_is_warm(marks, i, i + length)) {
                    mark_span(marks, i, i + length, MARK_RED);
                }
            }
        }
    }
}

static void build_spans(Text text, sw_parse_span_table *table)
{
    if (text.len == 0) {
        return;
    }
    unsigned char *marks = s_marks;
    memset(marks, MARK_WARM, text.len);

    size_t cursor = 0;
    Number num;
    while (next_number(text, &cursor, &num)) {
        size_t end = num.amber_end < text.len ? num.amber_end : text.len;
        mark_span(marks, num.start, end, MARK_AMBER);
    }
    mark_red(text, marks);

    size_t offset = 0;
    for (size_t i = 0; i < text.len;) {
        if (table->count == SW_PARSE_MAX_SPANS) {
            table->truncated = true;
            break;
        }
        unsigned char mark = marks[i];
        sw_parse_color color = SW_PARSE_WARM;
        if (mark == MARK_AMBER) {
            color = SW_PARSE_AMBER;
        } else if (mark == MARK_RED) {
            color = SW_PARSE_RED;
        }
        unsigned char continuation = mark == MARK_WARM ? MARK_WARM : MARK_CONTINUATION;
        size_t length = 0;
        do {
            length += utf8_width(text.cp[i++]);
        } while (i < text.len && marks[i] == continuation);

        table->spans[table->count++] = (sw_parse_span){
            (uint_least16_t)offset, (uint_least16_t)length, color,
        };
        offset += length;
    }
}

void sw_parse(const char *input, sw_parse_result *result)
{
    if (result == NULL) {
        return;
    }
    memset(result, 0, sizeof(*result));
    Rune *codepoints = s_codepoints;
    Text text = strip(read_input(input, codepoints, result));
    if (text.len == 0) {
        result->mode = SW_PARSE_PLAIN;
        result->fallback = true;
        copy_label(result->title, sizeof(result->title), SW_DEFAULT_TITLE);
        return;
    }

    Text body = text;
    Text action = {text.cp, 0};
    /* One normalized space at most between successive non-space code points. */
    Rune rewritten[2u * SW_PARSE_SHORT_MAX_CP + 1u];
    if (is_long(text)) {
        result->mode = SW_PARSE_LONG;
        result->fallback = true;
    } else {
        Text termless = rstrip_set(text, SW_TERM);
        bool question = (termless.len > 0 && termless.cp[termless.len - 1] == SW_QUESTION_SUFFIX) ||
                        in_set(text.cp[text.len - 1], SW_QUESTION_MARKS);
        bool correction = contains_any(text, sw_correction, SW_COUNT(sw_correction), false);

        body = question ? termless : extract_action(text, &action);
        if (action.len > 0) {
            body = rstrip_set(body, SW_TERM);
        }
        result->mode = SW_PARSE_SHORT;
        result->fallback = question || correction;
        Number hero = {0};
        if (!result->fallback && select_hero(body, &hero, &result->fallback)) {
            result->mode = SW_PARSE_HERO;
            write_hero(result, body, hero);
            body = rewrite_hero(body, hero, rewritten);
        }
    }

    const char *title = title_for(body);
    if (title == NULL && result->mode != SW_PARSE_LONG) {
        title = title_for(text);
    }
    copy_label(result->title, sizeof(result->title), title != NULL ? title : SW_DEFAULT_TITLE);
    write_text(result->body, body);
    write_text(result->action, action);
    build_spans(body, &result->body_spans);
    build_spans(action, &result->action_spans);
}
