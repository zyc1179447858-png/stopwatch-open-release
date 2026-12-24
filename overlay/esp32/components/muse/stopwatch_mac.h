#pragma once
/* The watch as a computer's microphone is unfinished and not in the open
 * version. The calls stay so the key and talk code reads the same: nothing is
 * ever paired, so a held left key is the lights', and no words go anywhere. */
#include <stdbool.h>
static inline void stopwatch_mac_init(void) {}
static inline bool stopwatch_mac_ready(void) { return false; }
static inline bool stopwatch_mac_key_set(const char *hex) { (void)hex; return false; }
static inline bool stopwatch_mac_send(const char *text) { (void)text; return false; }
static inline const char *stopwatch_mac_result(void) { return "Mac refused, not sent"; }
