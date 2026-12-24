#pragma once
/* Local (1.2.42): did the watch move? The BMI270's accelerometer alone, in its own low-power mode, looked at twice a
 * second by the proximity task (stopwatch_proximity.c), so a watch on a wrist and one on a table are told apart.
 * In boards/board_m5stack_stopwatch.c. */

/* The biggest change of pull on any axis since the last call, in mg; -1: not known (the first call, no sensor, a
 * failed read). One caller task only. The first call starts the sensor. */
int stopwatch_motion_mg(void);
