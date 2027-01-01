/* The album grid, shared by the Albums page (patch/albums.c) and the Recently Played shelf of the menu (patch/recent.c).
 *
 * Copyright (c) 2026 Xin. MIT licence (see LICENSE).
 *
 * One cell is a GRID_COVER px cover, the album (GRID_TITLE_H high, GRID_TITLE_GAP under the cover) and the artist (GRID_SUB_H, under
 * the album), GRID_COLS cells a row GRID_GAP apart from x GRID_MARGIN, rows GRID_ROW_GAP apart (PITCH from row to row): the geometry of
 * offsets.inc GRID_*. This module is what both users do with a cell and neither owns:
 *   tiles    grid_tile_t: a cell's album text (wide chars, cut with an ellipsis ONCE, the first time it is drawn) and its cover, a bitmap the
 *            loader made once from the Cover Flow cache file (cc_url; box-reduced by cc_decode) or the placeholder.
 *   ring     grid_tile / grid_find: the tiles are a fixed ring keyed by the user's album number; the least recently used one outside the
 *            window the user protects is replaced (the shelf has as many tiles as cells, so its ring never replaces).
 *   loader   grid_art makes ONE cover (the user decides when: the Albums page one per 16 ms tick for the cell nearest the middle of its
 *            view, the shelf one per tick once it is in view). Paint never decodes.
 *   paint    grid_paint: the covers, then the album pass and the artist pass (one text style at a time, widget_prepare_text_style on the
 *            user's two hidden labels), for cells first..last in one view's EVT_AFTER_PAINT; grid_blit / grid_text for the Albums list mode.
 *   hit      grid_cell_at: the cell under a point: the cover or its two lines; the gaps and margins are dead.
 *   corners  g->round: the radius of the cover's corners in px (GRID_R for both grids, 0 for the Albums list's small covers), blended into black in the pixels: the tiles stay opaque
 *            (Light Mode: into paper, grid_under; grid_blit moves the tiles' corners when it changes).
 * The user supplies the albums (the Albums page its sorted stock list, the shelf its recent entries with their cover keys) and the position
 * (origin y of the first row in the view); the scrolling, the timers and the touch stay with the user.
 */
#pragma once

#include "plcover.h"

#define GRID_NAME_MIN 64 /* the smallest cover side that shows a playlist's name (the list rows' 52 px do not) */
#define GRID_TEXT 48 /* wide chars kept per text, the NUL included */
#define GRID_CELL_H (GRID_COVER + GRID_TITLE_GAP + GRID_TITLE_H + GRID_SUB_H)
#define GRID_PITCH (GRID_CELL_H + GRID_ROW_GAP) /* row to row */
#define GRID_COL_PITCH (GRID_COVER + GRID_GAP)
#define GRID_LIST_W 320 /* the list mode's fills: the content view's width */
#define GRID_FIT_TITLE 1
#define GRID_FIT_ARTIST 2
/* The wall's covers (offsets.inc GRID_WALL_*): the side and the gap between covers (and rows) for 3 or 4 a row. */
#define GRID_WALL_GAP(c) ((c) == 3 ? GRID_WALL_GAP3 : GRID_WALL_GAP4)
#define GRID_WALL_SIDE(c) ((GRID_LIST_W - 2 * GRID_WALL_EDGE - ((c) - 1) * GRID_WALL_GAP(c)) / (c))
#define GRID_PLACEHOLDER "p_default" /* the 254 px no-cover tile (tools/mod_icons.py nocover), as Cover Flow's */
#define GRID_FOLDER \
    "p_folder" /* the same tile with a folder glyph for the note: a pinned folder with no cover (tools/mod_icons.py FOLDER_COVER) */
#define GRID_GREY 0xff2b2b2bu
#define GRID_MAX_ROUND 22 /* the largest corner radius (the Search page's round artist thumbnails: half of 44) */

typedef struct {
    int album; /* the user's album number + 1; 0 = free */
    unsigned stamp;
    unsigned ckey; /* the cover key (cc_album_key of the album row: the cache file's name) */
    void *bmp; /* the cover, side x side RGBA, once decoded */
    int art; /* 0 not tried, 1 bmp is the cover, 2 no cache file / no picture: the placeholder */
    int fit; /* GRID_FIT_*: which texts have been cut to their width */
    int tw, aw; /* title / artist length, in wide chars */
    unsigned title[GRID_TEXT], artist[GRID_TEXT];
    unsigned qkey
        [4]; /* a mosaic tile (grid_mosaic): the distinct cover keys, nq of them (0..4), qi of them already placed in bmp */
    int nq, qi, qok; /* qok: how many of the qi placed decoded */
    int mid; /* list mode: the title alone in the row, centred vertically (the picker's New playlist row) */
    int xw; /* a source's row: the width its marks / state value take from the text (the text was cut for it; patch/albumpage.c, patch/songs.c cut it again when it changes) */
    int favw; /* a favourite's row: FS_STAR_ROOM, the width its star takes from the title (the title was cut for it; the page cuts it again when it changes; patch/favset.h) */
    int load; /* a source's cover on its way (the page sets it; with art not 1 the grid draws the spinner on the disc) */
    int subx; /* list mode: the grey line starts this far right of the text (a download ring sits before it); the owner clears GRID_FIT_ARTIST when it changes */
    unsigned
        cov; /* a playlist tile: the sig of the chosen cover it was made for (plc_t.sig), 0 the mosaic; the owner compares it to see a cover change */
    int nm; /* a chosen cover with the Name on Cover flag (grid_plc sets it, grid_free_art clears it): grid_plc_name draws the playlist's name on it */
    int nochev; /* list mode with chevrons: this row opens nothing (a dimmed Not available result): no chevron, the text runs to LIST_TEXT_W */
    unsigned
        born; /* time_now_ms | 1 at the cover's first paint (grid_cover_alpha), 0 before; the tile's reuse clears it */
    int markw; /* list mode without chevrons: > 0, the texts end this far after LIST_TEXT_X (the page paints a mark beyond them: the picker's tick); the owner clears fit when it changes */
} grid_tile_t;

typedef struct {
    void *win; /* the page's window (the image loader wants one) */
    void *st_title, *st_sub; /* the hidden labels whose styles are the album and artist text styles */
    int side; /* the cover size (GRID_COVER, or the Albums list mode's) */
    int round; /* corner radius in px, 0: square */
    int blend; /* 1: the corners are cut in the bitmap's alpha (drawn over a background that changes, the Albums list's
                                    * pressed row); 0: blended into black once, the tile opaque (both grids lie on black; Light Mode: paper, grid_under) */
    unsigned seen; /* what black was (grid_under) when grid_blit last moved the opaque tiles' corners to it */
    unsigned char corner[GRID_MAX_ROUND * GRID_MAX_ROUND]; /* the top left corner's coverage outside the arc, 0..255 */
    grid_tile_t *tiles; /* n tiles, heap */
    int n;
    void *placeholder; /* bitmap of the disc */
    void *chev; /* the list rows' chevron (m1_make_chevron), made on first use; freed by grid_free */
    const void *
        az; /* the Albums list's az_t (patch/azlist.h): grid_list_paint takes a row's y from az_row_y (the section headers between the rows); NULL: row r at r * LIST_ROW_H */
    unsigned clock;
    void *spin
        [M1_SPIN_FRAMES]; /* the cover spinner's frames (grid_spin_open), spin_px square, drawn by the clock (m1_spin_frame); spin_n counts the turns */
    int spin_px, spin_n;
    int person; /* 1: the pictures are artists' (the Artists page): a portrait file is cut as pv_square cuts it, from the top third (cc_decode box 2) */
    /* the file of a cover key as "file://<path>" into out (80 bytes), NULL when there is none; NULL here: the Cover Flow cache file (cc_url). A source's page sets it. */
    const char *(*url)(char *out, unsigned key);
    /* The cell geometry, the Albums grid's GRID_* from grid_init (every page but the Albums page keeps it); grid_wall changes it: cols covers a row colp apart from x margin,
     * rows pitch apart, the first row rgap under the origin, a cell cell_h high (the cover, and with text the two lines under it); text 0: the wall, covers only. */
    int cols, colp, margin, rgap, cell_h, pitch, text;
    unsigned fade; /* the fade's repaint timer (timer_add, ctx the grid), 0 none */
    unsigned reveal; /* time_now_ms | 1 when the page's rows came after a wait (grid_reveal), 0: none */
    int dirty
        [4]; /* x0, y0, x1, y1 (screen) of the fading covers painted since the fade's last tick, which repaints only them; x1 <= x0: none */
} grid_t;

/* n tiles on the heap; 0 when there is no memory (the grid is then unusable: grid_free it). side and round as above. */
int grid_init(grid_t *g, void *win, int n, int side, int round);
/* The cover size and corners (round clamped to GRID_MAX_ROUND; blend as above). Call grid_drop first when tiles exist: they were made for the old shape. */
void grid_shape(grid_t *g, int side, int round, int blend);
void grid_free(grid_t *g);
void grid_drop(grid_t *g); /* every tile and the placeholder dropped (the cover size changes) */
void grid_placeholder(grid_t *g); /* the placeholder bitmap: the theme's disc reduced like a cover, else flat grey */
void grid_free_art(grid_tile_t *t);
/* The colour black is behind the opaque tiles: 0, or Light Mode's paper (0x..BBGGRR). */
unsigned grid_under(void);
/* An opaque w x h picture's corners (radius r, tab its corner coverage outside the arc, m1_corner_fill) moved from being blended into `from` to `to`: each
 * channel less from's share outside the arc plus to's, exact both ways. grid_corners_sync moves a bitmap's to grid_under from the colour its pixel 0, 0 holds
 * (wholly outside the arc when r >= 4; a smaller r is left alone). The grid moves its own tiles in grid_blit; a page with a picture of its own calls sync before drawing it. */
void grid_corners_to(unsigned *px, int w, int h, const unsigned char *tab, int r, unsigned from, unsigned to);
void grid_corners_sync(void *bmp, int w, int h, const unsigned char *tab, int r);

/* The cover spinner a source's page draws on a tile whose cover is on its way (grid_tile_t.load, art not 1): the M1_SPIN_FRAMES frames "<prefix>0".. (wf_spin, 14 px; wf_spinL, 28 px)
 * made into grey bitmaps with alpha, once (a failed set is not retried); grid_free frees them. The frame drawn is the clock's (m1_spin_frame). grid_spin_turn counts a turn and returns how many tiles
 * are loading (the shared cover poll redraws the page every M1_SPIN_MS while it is not 0). Without grid_spin_open nothing is drawn. */
void grid_spin_open(grid_t *g, const char *prefix, int px);
int grid_spin_turn(grid_t *g);
/* The current frame at x, y (cut at the view's edges as grid_blit_from does); 0 when the frames are not open. A page that paints its own busy row redraws it on a timer of its own. */
int grid_spin_draw(void *canvas, grid_t *g, int x, int y, int view_h);
/* An empty level's status line (patch/podcasts.c, the Discover and search levels; the Audiobooks levels): `key` (already translated) in grey 20 px `style`, wrapped to the margins in at most four lines, the lines
 * centred as a block between content y top and bottom (and each across the page); busy puts the spinner (the frames of g, grid_spin_open) before the first line, the two centred as a group. off: the scroll offset. */
void grid_hint_paint(void *canvas, grid_t *g, void *style, const char *key, int busy, int top, int bottom, int off);
/* The empty-state block painted in a page's content (the widget block of patch/libsrc.c ls_es_show, for the levels that paint their state in their scrolling view): the glyph (an ES_ICON bitmap,
 * m1_asset_rgba of a pod_ic_es_* image; NULL: none), the title (one line, cut to ES_TITLE_W) in `ts`, the grey text (up to three lines wrapped to ES_TEXT_W) in `xs`, and the pill (ES_PILL_W x
 * ES_PILL_H, fill pill_argb, its word in `ps`), each centred across the page; the stack centred between content y top and bottom, as ls_es_show stacks it. Keys are untranslated (NULL: no
 * part; title NULL draws nothing). off: the scroll offset; clip_h: the view's height (what falls outside is not drawn). Returns the pill's top in content coordinates, -1 for none. */
typedef struct {
    void *glyph, *ts, *xs, *ps;
    unsigned pill_argb;
} grid_es_t;
int grid_es_paint(void *canvas, const grid_es_t *es, const char *title, const char *text, const char *pill, int top,
                  int bottom, int off, int clip_h);

grid_tile_t *grid_find(grid_t *g, int album);
/* The scroll_view sv is moving: a finger is dragging it (pressed and past the drag threshold) or its scroll animator (the fling) is running.
 * 0 for a null sv. The loaders decode nothing meanwhile (a decode is a few ms on the UI thread and the next touch would wait behind it). */
int grid_moving(void *sv);
/* The way a page's content went since its loader last looked: off its offset now, *seen the one it saw; *dir 1 down, -1 up (kept when it did not move). */
void grid_dir(int off, int *seen, int *dir);
/* The tile of album a: the one it has, else a free one, else the least recently used one outside [lo, hi] (the window). *fresh is 1 when
 * the tile was just reset: the caller then sets its texts and cover key (grid_set). */
grid_tile_t *grid_tile(grid_t *g, int a, int lo, int hi, int *fresh);
void grid_set(grid_tile_t *t, const char *album, const char *artist, unsigned ckey);

/* The cover from the cache file of t->ckey (t->art 1), else the placeholder (t->art 2); a bitmap that cannot be made also gives 2. */
void grid_art(grid_t *g, grid_tile_t *t);
/* The same from a picture file at url ("file://<path>", any size the stock loader takes; NULL: no picture, the placeholder): the Podcasts page's covers. The caller has checked the size (pc_cover_ok). */
void grid_art_url(grid_t *g, grid_tile_t *t, const char *url);
/* The cover from the asset image `name` (a resource such as "p_folder", not a file), reduced like a cover and rounded: t->art 1 with its own bitmap, else 2 (the shared placeholder). */
void grid_art_res(grid_t *g, grid_tile_t *t, const char *name);

/* A mosaic cover (the Playlists page): the tile's nq distinct cover keys qkey[] (the caller sets them, qi 0), ONE source decoded per call into
 * tmp (side / 2 squared words, the caller's) and placed in its quadrants; the covers repeat to fill four quadrants (1: the one cover full size,
 * 2: A B / B A, 3: A B / C A, 4: A B / C D). The tile's bitmap exists, unfinished, until the last call, which rounds the corners and sets
 * art 1; 0 keys, or a bitmap that cannot be made, give art 2 (the placeholder). A source that does not decode leaves its quadrants grey; when none
 * decoded the last call drops the bitmap and gives art 2 too (a grey square is no cover). */
void grid_mosaic(grid_t *g, grid_tile_t *t, unsigned *tmp);
/* A playlist's chosen cover (patch/plcover.h) as the whole tile in one call: plc_art at the grid's side, the rounded corners, art 1 (art 2 without memory). */
void grid_plc(grid_t *g, grid_tile_t *t, const plc_t *c);
/* The name (UTF-8, the owner's current one) in white on the tile's cover at (x, y), top left, up to two lines (g->st_title, wrapped by pw_wrap, a last line cut with an ellipsis), when the tile has
 * t->nm, a cover (art 1), g->side >= GRID_NAME_MIN and the style; lines not wholly inside 0..view_h (view_h > 0) are not drawn. Sets the canvas' text style. */
void grid_plc_name(void *canvas, grid_t *g, const grid_tile_t *t, const char *name, int x, int y, int view_h);
/* A name's initials into u (3 code points with the end): the first letter of its first two words, ASCII upper-cased; their count (0 for a blank name). */
int grid_initials(const char *name, unsigned *u);
/* The initials of name centred on a side x side square at (x, y) in style (widget_prepare_text_style); nothing unless the square is wholly inside 0..view_h. */
void grid_initials_at(void *canvas, void *style, const char *name, int x, int y, int side, int view_h);

/* Cell i (row-major, GRID_COLS a row): its top left in the view when the first row's top is at origin_y. */
int grid_cell_x(int i);
int grid_cell_y(int i, int origin_y);
/* The cell under view point (x, y) among count cells, or -1: the cover and the two lines, not the gaps, margins or air. */
int grid_cell_at(int x, int y, int origin_y, int count);
/* The same for a grid's own geometry (g->cols .. g->pitch: the Albums page, which has the wall): the cover alone is a cell of the wall. */
int grid_x(const grid_t *g, int i);
int grid_y(const grid_t *g, int i, int origin_y);
int grid_hit(const grid_t *g, int x, int y, int origin_y, int count);
/* The geometry and the covers' shape of `cols` a row: 2 the GRID_* grid with its two text lines (GRID_COVER, GRID_R), 3 and 4 the wall (GRID_WALL_*: covers only, GRID_WALL_R). Call grid_drop first when tiles exist. */
void grid_wall(grid_t *g, int cols);

/* The wall's name on a tile that has no cover (art 2, none on its way): the album's title in white on the placeholder at (x, y), top left, as grid_plc_name draws a playlist's; nothing in a grid with text,
 * on a cover or while the cover is on its way. The canvas' clip cuts the lines at the view's edges. Sets the canvas' text style. */
void grid_wall_name(void *canvas, grid_t *g, const grid_tile_t *t, int x, int y);

/* A cover of the tile (its bitmap, else the placeholder) at (x, y) in the view; rows beyond view_h (> 0) are cut by hand. */
void grid_blit(void *canvas, grid_t *g, grid_tile_t *t, int x, int y, int view_h);
/* A cover that just arrived fades in over the placeholder: grid_arrived(g, t) where a loader gives t its bitmap (it starts the grid's repaint timer; paint makes none),
 * grid_cover_alpha(t) its alpha in paint, GRID_FADE_MS from 0 to 255 (ease-out); 255 for a tile with no arrival time. */
void grid_arrived(grid_t *g, grid_tile_t *t);
unsigned grid_cover_alpha(const grid_tile_t *t);
/* A source page's rows that came after a wait fade in the same way: grid_reveal(g) when they arrive, and the page's row paint between saved = grid_reveal_begin(canvas, g) and
 * grid_reveal_end(canvas, saved) (the canvas' alpha times the fade's; nothing while none runs). */
void grid_reveal(grid_t *g);
unsigned grid_reveal_begin(void *canvas, const grid_t *g);
void grid_reveal_end(void *canvas, unsigned saved);
/* A page's level slides as a page does (docs/modules/rows.md "Level slide"): grid_level_snap(win) before anything the level's paint reads changes (it paints the window as it is now into a
 * picture, the one a page slide takes; nothing while the screen is dark, a slide or a dialog runs, or win is not the top main window), then grid_level_go(win, g, back) once the new level is
 * set (a second snap before it is free; snap and go may also be one after the other, before the change, as the paint comes later): the window's paint comes in from the right (back: from the left) over GRID_LEVEL_MS with the picture going out the other way, as M1_SLIDE does; with no picture (none taken, older than
 * GRID_LEVEL_SNAP_MS, no memory) the rows fade in (grid_reveal(g)). Touches wait out the slide, as a page slide's do. */
int grid_level_snap(void *win);
void grid_level_go(void *win, grid_t *g, int back);
int grid_level_sliding(void); /* a level slide runs (Left-edge Back leaves it alone) */
/* The playing marker (ah_wave, AB_WAVE px) as a bitmap in the accent or Neutral fill, the album page's: NULL when it did not decode; the caller destroys it. grid_wave_draw: at (x, top) of the window, only when wholly inside 0..view_h (a NULL wave draws nothing). */
void *grid_wave_make(void *win);
/* The wave of window win's paint is the playing bars when they can be had (grid_bars_draw), else the bitmap. */
void grid_wave_draw(void *canvas, void *win, void *wave, int x, int top, int view_h);
/* The playing bars (docs/modules/rows.md "The playing bars"): three bars in a side x side square at (x, y) of the canvas, in the accent's fill (Neutral's light fill), moving while the
 * player plays and the screen is lit, still at rest while paused. One widget timer for the whole screen, on the window that painted them last, repaints only their square, and
 * goes when a frame paints none (the row scrolled away, a page in front), the screen goes dark, Battery Saver is on or the window closes; the next paint that draws them starts it.
 * grid_bars_start(win): 1 when window win's paint may draw them now (lit, the timer had), 0: draw the still marker (the screen dark, Battery Saver, the kill switch, no timer).
 * grid_bars_paint draws them after a start of 1; grid_bars_draw is the two (0: nothing drawn). */
int grid_bars_start(void *win);
void grid_bars_paint(void *canvas, int x, int y, int side);
int grid_bars_draw(void *canvas, void *win, int x, int y, int side);
/* A playing row's or station's cover (x, y, side x side, the corners round): darkened (GB_SCRIM_A of black) with the bars in the middle (2/5 of the side, at most GB_COVER_MAX); still bars
 * where they cannot move (grid_bars_start 0: the screen dark, Battery Saver, stopped). Only when wholly inside 0..view_h, as the wave. */
void grid_bars_cover(void *canvas, void *win, int x, int y, int side, int view_h);
/* The bars alone at (x, y), side x side: moving where they can, else still (as on a cover). The caller keeps the square inside its view. */
void grid_bars_mark(void *canvas, void *win, int x, int y, int side);
/* A w x h piece of bmp from (sx, sy) at (x, y) of the window, the rows outside 0..view_h cut by hand (view_h 0: no bottom cut); NULL bmp draws nothing. */
void grid_blit_from(void *canvas, void *bmp, int sx, int sy, int w, int h, int x, int y, int view_h);
/* The SG_MARK x SG_MARK select mark bmp at (x, top), only when wholly inside 0..view_h. */
void grid_mark_draw(void *canvas, void *bmp, int x, int top, int view_h);
/* The tile's album (pass 0) or artist (pass 1) in rect (x, y, w, h), cut once; drawn only when wholly inside view_h (> 0); 0: always, for a paint inside a
 * scroll_view, whose canvas clip cuts it at the view's edges (as a cover). The canvas has the style. */
void grid_text(void *canvas, grid_tile_t *t, int pass, int x, int y, int w, int h, int view_h);
/* The list mode's rows [r0, r1] (row r is tile_of(ctx, r)) of a view scrolled `off` px: the pressed fill (row press - 1, 0 none), the cover, the hairline,
 * then the titles (style label st_title) and the subtitles (st_sub), cut at the view's edges by the scroll_view's canvas clip (the callers paint inside one). Shared by the Albums and Playlists lists. shift: the
 * cover, the texts (and their width) and the hairline's start move right by it (the Playlists page's select mode makes room for the mark; 0 elsewhere); the pressed fill stays.
 * The hairline runs from the text to LIST_HAIR_END (Apple's inset). A grid whose `az` is set (the Albums list) moves the hairline end, the chevron and the text end left by az_inset while the A-Z rail is shown. chev: the row opens a page: the shared grey chevron (m1_make_chevron) at LIST_CHEV_X and the texts end LIST_TEXT_W_CHEV after LIST_TEXT_X (0: no chevron, the texts to LIST_TEXT_W). */
void grid_list_paint(void *canvas, grid_t *g, void *st_title, void *st_sub, int r0, int r1, int off, int view_h,
                     int press, int shift, int chev, grid_tile_t *(*tile_of)(void *, int), void *ctx);

/* A playlist's mosaic: the first (up to) four distinct albums of its songs that have a Cover Flow cache file, as cache keys in key[4], and how many (0..4). From the
 * first PL_SCAN songs of the list `songs` (a stock song list); the key is the cc_album_key of the song (its artist and album as the playlist stored them), and when
 * that has no file the album of that name in `albums` (the library's copy, cc_albums; NULL: no lookup), whose record carries the artist the cache key was made from.
 * *miss (NULL: not wanted) is set to 1 when a scanned song's album had a key but no file under any of them (the file may be written later), else 0.
 * Shared by the Playlists page (one playlist a tick) and the Songs page's playlist header. */
int grid_mosaic_keys(void *songs, void *albums, unsigned *key, int *miss);

/* Cells [first, last): the covers, then the albums, then the artists. tile_of(ctx, a) gives cell a's tile. */
void grid_paint(void *canvas, grid_t *g, int first, int last, int origin_y, int view_h,
                grid_tile_t *(*tile_of)(void *, int), void *ctx);
/* The same for a run of cells that starts a row of its own: cell a sits at the position a - base of the run (column, row) from origin_y (the Albums grid's sections). The grid's own geometry (g->cols ...);
 * the wall draws no text, only the names of the tiles without a cover (grid_wall_name). */
void grid_paint_base(void *canvas, grid_t *g, int first, int last, int base, int origin_y, int view_h,
                     grid_tile_t *(*tile_of)(void *, int), void *ctx);

/* Page helpers of the list pages (the stock calls their copies made, in the same order). */
#define GRID_NAV_TITLE_H 22 /* the navbar's small title's height */

/* The scroll_view sv's yoffset, 0 for none. */
static inline int grid_sv_off(void *sv) { return sv ? I(sv, SC_YOFF) : 0; }
static inline void grid_sv_redraw(void *sv) { widget_invalidate_force(sv, (void *)0); }
/* The stock list `list` (count rows, the first record `first`) is still the one in *pdeq_showlist (cur). */
static inline int grid_list_same(void *cur, void *list, unsigned count, void *first) {
    return list && cur == list && deque_size(cur) == count && (!count || deque_at(cur, 0) == first);
}
/* A pressed row that was let go fades out over GRID_PRESS_MS (patch/grid.c): grid_press_fade(sv, the press value it had); a page paints the row's LIST_PRESS fill at
 * grid_press_a(its window, its press, the row's value) (255 while pressed, 0 for none) through GRID_PRESS_FILL. */
void grid_press_fade(void *sv, int row);
unsigned grid_press_a(void *win, int press, int row);
/* The canvas's global alpha times a / 255 (a < 255): the alpha to put back (grid_alpha_pop), 256 when nothing changed. */
unsigned grid_alpha_push(void *canvas, unsigned a);
/* A picture's tone: the average of a d x d RGBA picture's opaque pixels (alpha >= 128, every 4th pixel each way; line length ll pixels) through m1_tone; 0 when none is opaque. */
unsigned grid_tone_px(const unsigned *px, unsigned ll, int d);
/* A soft wash of color behind a header (window rows, top..end, the screen's width): GRID_WASH_STEP px bands, alpha a (of 255) level with mid, falling to clear at top and at end. */
void grid_wash(void *canvas, unsigned color, unsigned a, int top, int mid, int end, int view_h);
#define grid_alpha_pop grid_reveal_end
/* The ease-out alpha (0 .. 255) GRID_FADE_MS after t0 (255 for t0 0 or later). */
unsigned grid_alpha_since(unsigned t0);
#define GRID_PRESS_FILL(canvas, win, press, row, fill) \
    do { \
        unsigned pa_ = grid_press_a((win), (press), (row)); \
        if (pa_) { \
            unsigned ps_ = grid_alpha_push((canvas), pa_); \
            fill; \
            grid_alpha_pop((canvas), ps_); \
        } \
    } while (0)
/* A removed row closes up (the painted list pages: Queue, a playlist's songs, the Podcasts Downloads lists): the row the page took out fades where it was over GRID_CLOSE_FADE_MS (its tile kept
 * as the ghost), then the rows that followed it come up a row into their places over GRID_CLOSE_MS, eased out. One widget timer on the list's content view; the page paints the ghost
 * (grid_close_alpha) at the removed row's place and adds grid_close_dy to the rows from `at`. The edit and the list read again are the page's, as before: only the look moves. */
typedef struct {
    void *view, *sv; /* the content view (the timer's) and the scroll view redrawn each frame */
    int at, pitch; /* the first row that comes up (the removed row's index in the list read again), the rows' pitch */
    int gy; /* the ghost's top: the removed row's place before the edit, in the page's content coordinates */
    unsigned t0, timer,
        fade; /* the start, the frame timer (0: still), the ghost's fade (0: no ghost, the rows come up at once) */
    grid_tile_t ghost; /* the removed row's tile: its texts and its cover (owned; freed at the end) */
} grid_close_t;
/* Before the edit: *keep becomes a copy of tile t, whose cover it takes (t is reset: the ring makes it again for whatever row comes to that place). */
void grid_close_take(grid_tile_t *keep, grid_tile_t *t);
/* After the edit and the list read again: the motion of row at starts (pitch px rows); keep (may be NULL) is the ghost, taken over (freed at once when nothing moves), faded at gy. A refused timer or a
 * dark screen: the rows are in their places at once. */
void grid_close_start(grid_close_t *c, void *view, void *sv, int at, int pitch, grid_tile_t *keep, int gy);
/* The motion over: the timer removed, the ghost freed. Safe at any time: a press, a reload, the page's EVT_DESTROY (its views are still there then). */
void grid_close_stop(grid_close_t *c);
/* Row r's offset down from its place now (0: still), and the ghost's alpha (0: none to paint). */
int grid_close_dy(const grid_close_t *c, int r);
unsigned grid_close_alpha(const grid_close_t *c);
static inline int grid_close_on(const grid_close_t *c) { return c->timer != 0; }
/* A row pressed now fades in over GRID_PRESS_IN_MS (its own widget timer on the window; none: it is full at once). */
void grid_press_in(void *sv, int row);
/* *press = p, the view redrawn when it changed; a row pressed fades in, a row let go fades out. */
static inline void grid_set_press(int *press, int p, void *sv) {
    if (*press == p) return;
    if (*press) grid_press_fade(sv, *press);
    if (p) grid_press_in(sv, p);
    *press = p;
    grid_sv_redraw(sv);
}
/* The press ends: *down (the item the pointer went down on, plus 1) is 0 and the pressed row's fill goes. */
static inline void grid_press_end(int *down, int *press, void *sv) {
    *down = 0;
    grid_set_press(press, 0, sv);
}
/* The pointer event e in the coordinates of view (widget_to_local includes the scroll offset): pt[0] x, pt[1] y. */
static inline void grid_ev_local(void *view, void *e, int *pt) {
    pt[0] = I(e, PE_X), pt[1] = I(e, PE_Y);
    widget_to_local(view, pt);
}
/* Binds h to sv's EVT_SCROLL and EVT_SCROLL_END (the second only when the first bound); returns 1 when either failed: the large title's collapse needs the events, so
 * the navbar keeps its small title (title, when not NULL, is shown) and *title_on (when not NULL) is set to that flag. */
static inline int grid_scroll_bind(void *sv, int (*h)(void *, void *), void *title, int *title_on) {
    int noscroll = !widget_on(sv, EVT_SCROLL, h, (void *)0) || !widget_on(sv, EVT_SCROLL_END, h, (void *)0);
    if (noscroll && title) widget_set_visible(title, 1, 0);
    if (title_on) *title_on = noscroll;
    return noscroll;
}
/* The fade strip under the navbar: shown (on) or hidden, never touched. */
static inline void grid_fade(void *fade, int on) {
    m1_soft(fade, on);
    widget_set_sensitive(fade, 0);
}
/* The icon of a navbar button: normal and over the same, pressed its own. */
static inline void grid_icons(void *w, const char *normal, const char *pressed) {
    widget_set_prop_str(w, "style:normal:icon", normal);
    widget_set_prop_str(w, "style:over:icon", normal);
    widget_set_prop_str(w, "style:pressed:icon", pressed);
}
/* The navbar's small title ends at x end. */
static inline void grid_title_end(void *title, int end) { widget_resize(title, end - NAV_TITLE_X, GRID_NAV_TITLE_H); }
