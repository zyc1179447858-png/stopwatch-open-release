#pragma once
/* Local (1.2.41): the watch's pages as apps. Swipe left
 * from the AI for the list, tap one. Two rules, the same everywhere:
 *   right blue key: the AI, from any app. A tap only goes back there (it is
 *     never also a call); held, it goes back and talks at once.
 *   left yellow key: the app's own. AI: the lights. Map: tap the next step,
 *     double the one before, long the first. Quota: hold to talk to the Mac.
 *     The list and Settings: nothing. (1.2.43) With a Mac paired, held it
 *     talks to the Mac from every one of them.
 * In a call blue still hangs up, and on a passcode screen it does nothing. */
#include <stdbool.h>
#include "lvgl.h"

typedef enum { SW_APP_AI, SW_APP_LIST, SW_APP_MAP, SW_APP_QUOTA, SW_APP_OTHER } sw_app_t;

/* Any task: the app in front (muse_ui.c). */
sw_app_t muse_ui_app(void);
/* Any task: bring the AI to the front. */
void muse_ui_go_ai(void);
/* Any task: that, and nothing over the cats: a picture or a kept reply closes. */
void muse_ui_go_cats(void);

/* The list. open(app) runs on the LVGL task. */
typedef void (*stopwatch_apps_open_t)(sw_app_t app);
lv_obj_t *stopwatch_apps_build(lv_obj_t *tileview, int column, const lv_font_t *font, stopwatch_apps_open_t open);
void stopwatch_apps_tick(bool visible);
