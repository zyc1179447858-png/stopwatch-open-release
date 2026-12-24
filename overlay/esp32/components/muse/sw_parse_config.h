#ifndef SW_PARSE_CONFIG_H
#define SW_PARSE_CONFIG_H

/* Input scan limit, rule thresholds, and fixed output capacities. */
#define SW_PARSE_INPUT_MAX 2048u
#define SW_PARSE_MAX_CODEPOINTS SW_PARSE_INPUT_MAX
#define SW_PARSE_UTF8_MAX_WIDTH 4u
#define SW_PARSE_SHORT_MAX_CP 44u
#define SW_PARSE_ACTION_MAX_CP 24u
#define SW_PARSE_HERO_MAX_CHARS 4u
#define SW_PARSE_LONG_LINES 3u
#define SW_PARSE_TRIGGER_MAX_OFFSET 6u
#define SW_PARSE_IMPERATIVE_MAX_CP 8u
#define SW_PARSE_ACTION_PREFIX_PASSES 3u
#define SW_PARSE_ACTION_MIN_BODY_CP 3u
#define SW_PARSE_NEGATION_LOOKBACK 3u
#define SW_PARSE_REWRITE_MIN_CP 2u
#define SW_PARSE_ID_MIN_DIGITS 6u

#define SW_PARSE_TITLE_CAP 32u
#define SW_PARSE_HERO_VALUE_CAP (SW_PARSE_HERO_MAX_CHARS + 2u)
#define SW_PARSE_HERO_UNIT_CAP 32u
#define SW_PARSE_BODY_CAP (SW_PARSE_INPUT_MAX + 1u)
#define SW_PARSE_ACTION_CAP (SW_PARSE_ACTION_MAX_CP * SW_PARSE_UTF8_MAX_WIDTH + 1u)
#define SW_PARSE_MAX_SPANS 64u

#ifdef SW_PARSE_DEFINE_RULES
/* Local 1.2.11: plain literals, not u8 -- C23 makes u8 unsigned char and
 * ESP-IDF -Werror=pointer-sign rejects it; source and exec charset are UTF-8. */

#define SW_DEFAULT_TITLE "回复"
#define SW_ROUND_UNIT "round"
#define SW_ROUND_PREFIX "round "
#define SW_TEMP_UNIT "度"
#define SW_PERCENT_UNIT "%"

static const char *const sw_units[] = {
    "分钟", "小时", "公里", "公斤", "毫克", "厘米", "毫米", "轮",
    "次", "个", "天", "秒", "分", SW_TEMP_UNIT, "步", "颗",
    "片", "只", "张", "件", "台", "本", "元", "块",
    "盏", "层", "人", "年", "刀",
};
static const char *const sw_en_units[] = {
    "minutes", "minute", "rounds", SW_ROUND_UNIT, "hours", "hour",
    "days", "day", "steps", "items", "km", "mg", "ml",
};

static const char *const sw_titles_pet[] = {"阳台", "buddy"};
static const char *const sw_titles_factory[] = {
    "工厂", "codex", "gpt", "中继", "编译", "固件",
    "stopwatch", "factory",
};
static const char *const sw_titles_orders[] = {
    "订单", "快递", "包裹", "配送", "order",
};
static const char *const sw_titles_shifts[] = {
    "班表", "排班", "上班", "下班", "shift",
};
static const char *const sw_titles_weather[] = {
    "天气", "下雨", "下雪", "温度", "气温", "rain", "snow",
};
static const char *const sw_titles_money[] = {
    "返现", "退款", "账单", "信用卡", "工资", "还款", "$", "¥",
};
static const char *const sw_titles_cat[] = {"plants", "植物", "浇花"};
static const char *const sw_titles_home[] = {
    "灯", "空调", "暖气", "厨房", "家里", "门锁",
};
static const char *const sw_titles_reminder[] = {"闹钟", "提醒"};

#define SW_COUNT(array) (sizeof(array) / sizeof((array)[0]))
#define SW_TITLE(name, words) {name, words, SW_COUNT(words)}
static const struct {
    const char *name;
    const char *const *words;
    size_t count;
} sw_titles[] = {
    SW_TITLE("阳台", sw_titles_pet),
    SW_TITLE("工厂", sw_titles_factory),
    SW_TITLE("订单", sw_titles_orders),
    SW_TITLE("班表", sw_titles_shifts),
    SW_TITLE("天气", sw_titles_weather),
    SW_TITLE("钱", sw_titles_money),
    SW_TITLE("植物", sw_titles_cat),
    SW_TITLE("家里", sw_titles_home),
    SW_TITLE("提醒", sw_titles_reminder),
};
#undef SW_TITLE

static const char *const sw_red[] = {
    "阳台", "订单", "浇花", "失败", "警告", "注意", "断电", "漏水",
    "周一", "周二", "周三", "周四", "周五", "周六", "周日",
    "failed", "warning",
};
static const char *const sw_action_triggers[] = {
    "记得", "别忘了", "别忘", "务必", "提醒你", "需要你", "请你",
    "麻烦你", "回家后", "到家后", "remember",
};
static const char *const sw_action_starts[] = {
    "先别", "先", "别", "睡前", "你要", "please",
};
static const char *const sw_first_action_starts[] = {
    "先别", "别忘了", "记得", "务必", "remember",
};
static const char *const sw_temporal[] = {
    "周一", "周二", "周三", "周四", "周五", "周六", "周日",
    "明天", "今晚", "今天", "回家后", "到家后", "睡前",
};
static const char *const sw_correction[] = {
    "不是", "不对", "更正", "其实是", "改成", "改为",
};
static const struct {
    uint_least32_t cp;
    int value;
} sw_cn[] = {
    {U'零', 0}, {U'一', 1}, {U'二', 2}, {U'两', 2}, {U'三', 3}, {U'四', 4},
    {U'五', 5}, {U'六', 6}, {U'七', 7}, {U'八', 8}, {U'九', 9}, {U'十', 10},
};

#define SW_SEPS U"，,。；;！!\n"
#define SW_TERM U"。．.!！?？ "
#define SW_QUESTION_MARKS U"？?"
#define SW_QUESTION_SUFFIX U'吗'
#define SW_ACTION_SUFFIX U'吧'
#define SW_TAIL_BEFORE_TRIM U"，,；; "
#define SW_TRIGGER_BEFORE_TRIM U"，,。；; "
#define SW_NEGATION U"没未无"
#define SW_REWRITE_KEEP_SUFFIX U"后前内里"
#define SW_REWRITE_TRAILING U"是为：:，, "
#define SW_REWRITE_LEADING U"，, "
#define SW_ORDINAL_PREFIX U'第'
#define SW_CURRENCY U"$¥"
#define SW_MONEY_SEPARATORS U",."
#define SW_TEMP_TWO_CP "°C"
#define SW_TEMP_ONE_CP U'℃'
#define SW_CN_TEN U'十'
/* 刀 is money slang only after an Arabic number, and not when it starts
 * a word (刀具/刀流/刀法...): 一刀/3刀具/3刀流 stay whole in the body. */
#define SW_DAO_UNIT "刀"
#define SW_DAO_WORD_SUFFIX U"具流法刃锋口片架套工"

#endif
#endif
