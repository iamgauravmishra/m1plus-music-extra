/* M1+ Music Album End card (patch/albumend.c, docs/modules/albumend.md). Copyright (c) 2026 Xin. MIT licence (see LICENSE). */
#ifndef ALBUMEND_H
#define ALBUMEND_H
/* Now Playing's lit tick, with the page in front: 1 once when an album played to its end has just stopped and the card is for it (Now Playing then opens its More sheet). */
int ae_watch(void);
/* The More sheet's init: 1 when it is to open on the end page (asked by ae_watch), once. */
int ae_take(void);
/* The end page's Play Again: the queue from its first row. */
void ae_again(void);
#endif
