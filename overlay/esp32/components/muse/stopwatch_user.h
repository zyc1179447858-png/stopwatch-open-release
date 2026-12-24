#pragma once
/* Local: the name on the rim, the time zone and the sun table, changed over USB
 * without building again (SWPROV ME, tools/sw_prov.py me). What is stored here
 * wins over stopwatch_user_config.h. Read once at boot; nothing here is secret. */
#include <stdbool.h>
#include <stddef.h>
void stopwatch_user_init(void);                    /* before the first face is built */
const char *stopwatch_user_name(void);             /* capitals, digits and Chinese: at most 9, a Chinese character counts as 2; "" for none */
const char *stopwatch_user_tz(void);               /* a POSIX TZ string */
void stopwatch_user_lvbu(bool up);                 /* whether he is the face up; while he isn't, his name, the default, reads STOPWATCH */
bool stopwatch_user_store(const char *json);       /* from the next boot: {"name":…,"tz":…,"sun":[[360,1080],…12]}, any of them; all or nothing */
bool stopwatch_user_clear(void);                   /* back to the built-in ones */
