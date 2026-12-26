/* The close drag of a page that rises from the bottom (patch/pagedrag.c, docs/modules/nowplaying.md "Close drag"): Now Playing's and Radio Now Playing's. A drag down moves the page's
 * content with the finger; the rows above it show the page beneath (a picture of it taken at the first move); the release drops the page out of view and closes it, or eases it back up.
 * The page keeps the press logic (which press may become a drag, the grab, the cancelled press) and binds dg_paint to its window's EVT_AFTER_PAINT.
 *
 * Copyright (c) 2026 Xin. MIT licence (see LICENSE).
 */
#pragma once

typedef struct {
    void *win, *move; /* the window; the view the drag moves (the page's content) */
    int (*frame)(const void *); /* the page's frame timer: calls dg_frame on this */
    void (*shut)(void); /* closes the page (its grabber's click, its Back) */
    void (*home)(void); /* optional: the page is in its place again (its status bar) */
    void (*under_rgb)(
        unsigned
            rgb); /* optional: the picture of the page beneath is taken; the colour of its row under the window's top (0: not one colour) */
    int uok, under, uy, coff, cfrom,
        cto; /* the paint is bound; ubmp holds the page beneath; the window's y; how far down the page is; the way after the release */
    int cdx, cdy, cly, cvy; /* the press point (screen), the last sample's y and the flick's reference y */
    unsigned clt, cvt, ct0, ctimer, cms,
        cshut; /* their times; the way's start, its frame timer (0 none), its length; time_now_ms | 1 of the close (0 none) */
    unsigned ubmp[BITMAP_T_SIZE / 4]; /* the picture, a bitmap_t of ours */
} dg_t;

int dg_frame(dg_t *p); /* the frame timer's work: RET_REPEAT while the way goes on */
void dg_paint(dg_t *p, void *e); /* the window's EVT_AFTER_PAINT */
void dg_under_free(dg_t *p);
void dg_put(dg_t *p, int off); /* the page off px below its place (0 .. NP_WIN_H) */
void dg_back(dg_t *p, int animate); /* back to its place: eased over NP_CLOSE_BACK_MS, or at once */
int dg_down(dg_t *p, int x, int y, unsigned t); /* a press that may become a drag; 0 when none can start now */
void dg_sample(dg_t *p, int y, unsigned t);
void dg_end(dg_t *p, int y, unsigned t); /* the release of a claimed drag: on down and closed, or back up */
void dg_stop(dg_t *p); /* the page is over: the timer and the picture go */
