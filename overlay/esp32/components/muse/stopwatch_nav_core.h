/* Local StopWatch (1.2.40): a route in a reply, one step a card.
 * Muse plans it (the watch has no GPS and no map) and answers in a fixed
 * shape; anything that is not exactly that shape stays ordinary text, whole:
 *
 *   【导航】Alpha 站｜约 48 分钟
 *   左转｜300 米｜Cedar St｜过马路后右手边
 *   地铁｜1 号线｜往 Alpha 方向｜坐 15 站，Alpha 下车
 *   到达｜｜目的地｜在右手边
 *
 * A step is 动作｜大字｜名字｜说明, the last three may be left out. The action
 * is one of sw_nav_act()'s words. Steps end at the first blank line; text
 * before or after them follows the cards as ordinary pages, never dropped.
 * It is the plan, not where you are. Kept only where replies are kept (RAM). */
#pragma once
#include <stdbool.h>
#include <stddef.h>
#ifdef __cplusplus
extern "C" {
#endif
#define SW_NAV_MAX_STEPS 20
#define SW_NAV_HEAD 150      /* the first line, bytes: with a step it is one page (MUSE_CAPTION_MAX 400) */
#define SW_NAV_LINE 240      /* a step */
#define SW_NAV_REST 4096     /* what is not the route */
typedef enum { SW_NAV_NOT, SW_NAV_UP, SW_NAV_LEFT, SW_NAV_RIGHT, SW_NAV_UTURN, SW_NAV_WORD, SW_NAV_ARRIVE } sw_nav_arrow_t;
typedef struct { char dest[SW_NAV_HEAD], when[96], act[16], big[96], name[SW_NAV_LINE], note[SW_NAV_LINE]; sw_nav_arrow_t arrow; } sw_nav_card_t;

sw_nav_arrow_t sw_nav_act(const char *word);
/* Steps in the reply's route; 0: no route, or not exactly one. */
int sw_nav_steps(const char *text);
/* (1.2.41) Where that route stands in the reply: its first line to the end of its last step. False: none. */
bool sw_nav_span(const char *text, const char **from, const char **to);
/* A reply's page: a step's card text first, then the rest through the round
 * pager. Same contract as muse_chat_caption_page(). */
int sw_nav_reply_page(const char *text, int page, char *out, size_t cap);
/* A page made by the above back into its card; false for any other page. */
bool sw_nav_card(const char *page, sw_nav_card_t *card);
#ifdef __cplusplus
}
#endif
