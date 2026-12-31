/* The Albums page (patch/albums.c) for callers that open it on a library source (patch/libsrc.h).
 *
 * Copyright (c) 2026 Xin. MIT licence (see LICENSE).
 */
#pragma once
#include "libsrc.h"

/* The page on src's albums: artist NULL every album, else src's artist record (the caller keeps it) and that artist's. NULL or &lib_stock is the stock page. 0 once up, -1 window did not open, -2 asset not ours. */
int albums_open_src(const lib_src_t *src, void *artist);

int albums_open(void); /* Albums, our page in the mode used last (grid or list) */
int albums_page_up(void); /* the window is not destroyed yet */
/* The album page's colour before it opens (the grow, patch/cardgrow.c) for a library album's cache key: its tone shaded as the page's header tint, decoded from the cover file on a
 * miss (win: the window decoding); black through the palette without one. Cover Flow's grow (patch/coverflow.c) shares it with the Albums grid. */
unsigned albums_grow_rgb(void *win, unsigned key);
unsigned albums_page_tone(
    void *win,
    unsigned key); /* the album page's tone for key as it will show it, 0 none (patch/cardgrow.c cg_fly_page) */
/* albums_open_artist, but an Albums page in the stack is closed first and the open follows its destroy (m1_reopen): 0 up, 1 pending, -1 immediate failure. */
int albums_reopen_artist(void *artists, unsigned index, unsigned scope);
int albums_open_artist(void *artists, unsigned index, unsigned scope); /* 0 once up, -1 when the window will not open */
