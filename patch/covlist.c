/* M1+ Music cover lists: the plain list of the albums that have no art, or no cache file at all (Settings > Developer > Cache, docs/modules/homecover.md "Cache page").
 *
 * Copyright (c) 2026 Xin. MIT licence (see LICENSE).
 *
 * Nothing new is built for it: the page is the Albums page's own asset (ui/m1plus_covlist.bin is tools/pod_ui.py build_grid_page without the toggle and the Cover Flow
 * button: the plain navbar, a stock list_view > scroll_view holding the one content view view_grid, the hidden text-style labels) and the Albums list mode's code path:
 * the rows are painted by the content view's own EVT_AFTER_PAINT with the shared list painter (patch/grid.c grid_list_paint: the press fill, the hairline, the title in
 * label_row_title and the artist in label_row_sub), moved left over the cover's room (a negative shift) and with no bitmap anywhere, so nothing is decoded and no
 * placeholder is drawn. A row is its album's title and, under it, the artist. The stock scroll_view does the scrolling (patch/scroll.c's gesture hook included). A tap (a release
 * within SC_DRAG_PX of the press on the same row) opens the album through cc_open_album, the Albums page's own call, so Back returns here.
 *
 * The rows are display positions of the album list (the order Albums shows, cc_album_order), made by the Cache page's count (patch/homecover.c) and copied here; the
 * album list is loaded again once at open (cc_albums), held while the page is up and freed with the window. No timer, no hook.
 *
 * Kind 2 is Settings Files' Unsupported Files: the same page with file rows. The rows are the retired files still there at the last check (setfiles.c, in
 * its table order): the title is the file name, the grey line under it the folder. A tap asks, then deletes that file (setfiles_old_delete) and takes its row
 * away; the last row going shows "No unsupported files" in the status label. The album list is not loaded for it.
 */
#include "offsets.inc"
#include "stock.h"
#include "home.h"
#include "covercache.h"
#include "common.h"
#include "grid.h"
#include "i18n.h"
#include "entries.h"
#include "libsrc.h"

#define CV_W 320 /* the content's width: the list_view's */
#define CV_RING 12 /* tiles: the rows in view are at most GRID_VIEW_H / LIST_ROW_H + 2 */
#define CV_TEXT_X 16 /* the rows' text starts where the menu rows' do (no cover) */

static struct {
    void *win, *view, *sv, *status, *fade, *st_title, *st_sub;
    void *albums; /* cc_albums, for the rows' texts and cc_open_album */
    unsigned *order; /* cc_album_order: display position -> stock row (NULL: stock order) */
    unsigned short *idx; /* the rows: display positions, in order */
    unsigned n;
    int files; /* kind 2: the rows are retired entries (setfiles.c) and a tap deletes one */
    int press, down; /* the pressed row + 1 (fill), the row a press began on + 1 */
    m1_tap_t tap; /* and where */
    grid_t
        g; /* all zero: no bitmaps, no placeholder (grid_blit draws nothing); the painter only wants it for the cover */
    grid_tile_t ring[CV_RING];
    grid_close_t
        gc; /* Unsupported Files: a row that left fades and the rows after it close up (patch/grid.c grid_close_*) */
    ls_es_t es; /* the empty-state block (patch/libsrc.h): Unsupported Files with none */
} cv __attribute__((section(".scratch")));

/* No rows: Unsupported Files has the empty-state block under the navbar (no pill: nothing to do), else (or without the block) the grey line. */
static void cv_empty(void) {
    int es;
    ls_es_show(&cv.es, LS_ROOM_NAV, "pod_ic_es_check", cv.files ? "No Unsupported Files" : (const char *)0,
               "Every music file on the card can play.", (const char *)0);
    es = cv.files && cv.es.title;
    widget_set_visible(cv.status, !es, 0);
    widget_set_sensitive(cv.status, !es);
    widget_set_tr_text(cv.status, cv.files ? "No unsupported files" : "No albums");
}

/* The tile of row r: its texts made when the ring slot held another row. */
static grid_tile_t *cv_tile(void *ctx, int r) {
    grid_tile_t *t = &cv.ring[r % CV_RING];
    (void)ctx;
    if (t->album != r + 1) {
        if (cv.files) { /* a retired file: its name, and under it the folder */
            char path[96], dir[96], *base = path, *p;
            setfiles_old_name(cv.idx[r], path, sizeof path);
            for (p = path; *p; p++)
                if (*p == '/') base = p; /* the last slash: the name starts after it */
            memset(t, 0, sizeof *t);
            memcpy(dir, path, (unsigned)(base - path));
            dir[base - path] = 0;
            grid_set(t, base + 1, dir, 0);
        } else {
            void *rec = cc_row(cv.albums, cv.order, cv.idx[r]);
            memset(t, 0, sizeof *t);
            grid_set(t, cc_str(rec, REC_ALBUM), cc_str(rec, REC_ARTIST), 0);
        }
        t->album = r + 1;
    }
    return t;
}

static grid_tile_t *cv_ghost(void *ctx, int r) {
    (void)ctx;
    (void)r;
    return &cv.gc.ghost;
}

static int cv_on_paint(void *ctx, void *e) {
    void *canvas = e ? *(void **)((char *)e + EVENT_PAINT_CANVAS) : (void *)0;
    int off = grid_sv_off(cv.sv), r0, r1;
    (void)ctx;
    if (!canvas || !cv.view || !cv.n) return RET_OK;
    r0 = off / LIST_ROW_H, r1 = (off + GRID_VIEW_H - 1) / LIST_ROW_H;
    if (r0 < 0) r0 = 0; /* the offset is outside [0, max] while a drag pulls past an end: rows stay inside [0, n - 1] */
    if (r1 > (int)cv.n - 1) r1 = (int)cv.n - 1;
    if (r1 < r0) return RET_OK;
    I(canvas, CANVAS_OY) += off;
    if (grid_close_alpha(&cv.gc)) { /* the row that left, fading where it was (the rows after it still a row lower) */
        unsigned as = grid_alpha_push(canvas, grid_close_alpha(&cv.gc));
        grid_list_paint(canvas, &cv.g, cv.st_title, cv.st_sub, 0, 0, off - cv.gc.gy, GRID_VIEW_H, 0,
                        CV_TEXT_X - LIST_TEXT_X, 1, cv_ghost, (void *)0);
        grid_alpha_pop(canvas, as);
    }
    if (grid_close_on(&cv.gc)) { /* each row at its offset while they come up (one more under the last in view) */
        if (r1 < (int)cv.n - 1) ++r1;
        for (; r0 <= r1; ++r0)
            grid_list_paint(canvas, &cv.g, cv.st_title, cv.st_sub, r0, r0, off - grid_close_dy(&cv.gc, r0), GRID_VIEW_H,
                            cv.press, CV_TEXT_X - LIST_TEXT_X, 1, cv_tile, (void *)0);
    } else
        grid_list_paint(canvas, &cv.g, cv.st_title, cv.st_sub, r0, r1, off, GRID_VIEW_H, cv.press,
                        CV_TEXT_X - LIST_TEXT_X, 1, cv_tile, (void *)0);
    I(canvas, CANVAS_OY) -= off;
    return RET_OK;
}

/* The navbar's fade (an insensitive image, built hidden) shows while the list is scrolled. */
static int cv_on_scroll(void *ctx, void *e) {
    (void)ctx;
    (void)e;
    if (!cv.fade) return RET_OK;
    grid_fade(cv.fade, grid_sv_off(cv.sv) > 0);
    return RET_OK;
}

static int cv_row_of(void *e) {
    int pt[2], r;
    pt[0] = I(e, PE_X), pt[1] = I(e, PE_Y);
    widget_to_local(cv.view, pt); /* includes the scroll offset */
    r = pt[1] < 0 ? -1 : pt[1] / LIST_ROW_H;
    return r < (int)cv.n ? r : -1;
}

static int cv_on_down(void *ctx, void *e) {
    int r;
    (void)ctx;
    cv.down = 0;
    if (!e || !cv.view) return RET_OK;
    grid_close_stop(&cv.gc); /* (rows still coming up land at once) */
    r = cv_row_of(e);
    cv.down = r + 1, m1_tap_at(&cv.tap, e);
    grid_set_press(&cv.press, r + 1, cv.sv);
    return RET_OK;
}

/* The scroll_view's virtual_h setter keeps the offset as it was: after the rows shrink, the offset moves back into [0, rows - the view's height]
 * (the same clamp folders.c and albums.c make; 0 when everything fits). */
static void cv_clamp_off(void) {
    int max = (int)cv.n * LIST_ROW_H - widget_get_prop_int(cv.sv, "h", 0), off = grid_sv_off(cv.sv), at;
    if (max < 0) max = 0;
    at = off < 0 ? 0 : off > max ? max : off;
    if (at != off) widget_set_prop_int(cv.sv, "yoffset", at);
}

/* The rows changed (cv.n): the view resized, or hidden with the empty state when none is left; shown again when one came back. */
static void cv_rows_changed(void) {
    memset(cv.ring, 0, sizeof cv.ring); /* the tiles are keyed by row: the rows moved */
    if (cv.n) {
        widget_set_visible(cv.status, 0, 0);
        widget_set_sensitive(cv.status, 0);
        widget_set_visible(cv.view, 1, 0);
        widget_set_sensitive(cv.view, 1);
        widget_resize(cv.view, CV_W, (int)cv.n * LIST_ROW_H);
        widget_set_prop_int(cv.sv, "virtual_h", (int)cv.n * LIST_ROW_H);
    } else {
        widget_set_visible(cv.view, 0, 0);
        widget_set_sensitive(cv.view, 0);
        cv_empty();
    }
    cv_clamp_off();
    grid_sv_redraw(cv.sv);
}

/* Row r leaves the list (its file stays until the commit): its look kept for the close-up, the rows after it come up. */
static void cv_drop_row(int r) {
    grid_tile_t keep;
    unsigned i;
    grid_close_stop(&cv.gc);
    grid_close_take(&keep, cv_tile((void *)0, r));
    for (i = (unsigned)r; i + 1 < cv.n; i++) cv.idx[i] = cv.idx[i + 1];
    cv.n--;
    cv_rows_changed();
    if (cv.n)
        grid_close_start(&cv.gc, cv.view, cv.sv, r, LIST_ROW_H, &keep, r * LIST_ROW_H);
    else
        grid_free_art(&keep);
}

/* The Undo toast's ends (patch/undotoast.c): the key is the retired entry's number, its identity in setfiles.c's fixed table. The commit unlinks that entry (no page state: it may run from the
 * window's destroy); Undo puts its row back where table order puts it. */
static int cv_file_commit(const void *key) { return setfiles_old_delete(*(const unsigned short *)key) == 0; }

static void cv_file_undo(const void *key) {
    unsigned short k = *(const unsigned short *)key;
    unsigned i, at;
    if (!cv.win || !cv.files || !cv.idx || cv.n >= setfiles_old_n()) return;
    for (i = 0; i < cv.n; i++)
        if (cv.idx[i] == k) return;
    for (at = 0; at < cv.n && cv.idx[at] < k; ++at) {
    }
    for (i = cv.n; i > at; i--) cv.idx[i] = cv.idx[i - 1];
    cv.idx[at] = k;
    cv.n++;
    grid_close_stop(&cv.gc);
    cv_rows_changed();
}

/* Unsupported Files: a tap on row r takes its row away at once and shows the Undo toast "Deleted “name”"; the file is unlinked when the toast ends without Undo. Under the kill switch
 * (or with no toast) the confirm is asked first and the file goes at once, as before. */
static void cv_file_ask(int r) {
    char path[96], *base = path, *p;
    unsigned short k = cv.idx[r];
    setfiles_old_name(k, path, sizeof path);
    for (p = path; *p; p++)
        if (*p == '/') base = p + 1;
    if (ut_offer(cv.win, base, cv_file_commit, cv_file_undo, &k, sizeof k)) {
        cv_drop_row(r);
        return;
    }
    if (!pod_confirm(TR("Delete this unsupported file?"))) return;
    if (setfiles_old_delete(k) != 0) {
        pod_toast(TR("Storage unavailable"));
        return;
    }
    cv_drop_row(r);
}

static int cv_on_up(void *ctx, void *e) {
    int r = cv.down - 1;
    (void)ctx;
    cv.down = 0;
    grid_set_press(&cv.press, 0, cv.sv);
    if (r < 0 || !e || !cv.view) return RET_OK;
    if (m1_tap_near(&cv.tap, e) && cv_row_of(e) == r) {
        unsigned d = cv.idx[r];
        if (cv.files)
            cv_file_ask(r);
        else
            cc_open_album((void *)0, 0, (int)(cv.order ? cv.order[d] : d)); /* the stock row, as Albums opens it */
    }
    return RET_OK;
}

/* The scroll_view took the gesture as a drag, or the window went to the background: the press is forgotten. */
static int cv_on_abort(void *ctx, void *e) {
    (void)ctx;
    (void)e;
    cv.down = 0;
    grid_set_press(&cv.press, 0, cv.sv);
    return RET_OK;
}

static int cv_on_destroy(void *ctx, void *e) {
    (void)ctx;
    (void)e;
    grid_close_stop(&cv.gc);
    if (cv.albums) deque_destroy(cv.albums);
    free(cv.order);
    free(cv.idx);
    memset(&cv, 0, sizeof cv);
    return RET_OK;
}

/* The list page: kind 0 No Art, 1 Missing Covers; idx[0..n) are display positions of the album list (copied). Kind 2 Unsupported Files (idx unused,
 * the retired entries that were there at the last check). 0 once it is up, -1 when it could not open. */
int covlist_open(int kind, const unsigned short *idx, unsigned n) {
    unsigned m, i;
    void *title;
    if (cv.win) return -1;
    memset(&cv, 0, sizeof cv);
    cv.win = window_open("m1plus_covlist");
    if (!cv.win) return -1;
    widget_on(cv.win, EVT_DESTROY, cv_on_destroy, (void *)0);
    m1_bind(cv.win, "btn_return", m1_on_back, (void *)0);
    m1_bind(cv.win, "btn_backtoplayer", m1_on_player, (void *)0);
    cv.view = widget_lookup(cv.win, "view_grid", 1);
    cv.sv = widget_lookup(cv.win, "covlist_scrollview", 1);
    cv.status = widget_lookup(cv.win, "label_status", 1);
    ls_es_bind(&cv.es, cv.win, (int (*)(void *, void *))0); /* optional: without it the empty list keeps its line */
    cv.fade = widget_lookup(cv.win, "img_nb_fade", 1); /* optional */
    cv.st_title = widget_lookup(cv.win, "label_row_title", 1);
    cv.st_sub = widget_lookup(cv.win, "label_row_sub", 1);
    if (!cv.view || !cv.sv || !cv.status || !cv.st_title || !cv.st_sub) {
        navigator_back(); /* an asset that is not ours */
        return -1;
    }
    title = widget_lookup(cv.win, "label_title", 1);
    if (kind == 2)
        widget_set_tr_text(title, "Unsupported Files");
    else if (kind)
        widget_set_tr_text(title, "Missing Covers");
    else
        widget_set_tr_text(title, "No Art");
    cv.files = kind == 2;
    if (cv.files) {
        cv.idx = calloc(setfiles_old_n(), sizeof *cv.idx);
        for (i = 0; cv.idx && i < setfiles_old_n(); ++i)
            if (setfiles_old_present(i)) cv.idx[cv.n++] = (unsigned short)i;
    } else {
        cv.albums = cc_albums();
        cv.order = cc_album_order(cv.albums);
        m = cv.albums ? deque_size(cv.albums) : 0;
        cv.idx = n ? calloc(n, sizeof *cv.idx) : (unsigned short *)0;
        for (i = 0; cv.idx && i < n; ++i)
            if (idx[i] < m) cv.idx[cv.n++] = idx[i]; /* (a position the library no longer has is dropped) */
    }
    if (!cv.n) {
        widget_set_visible(cv.view, 0, 0);
        widget_set_sensitive(cv.view, 0);
        cv_empty();
        return 0;
    }
    widget_set_visible(cv.status, 0, 0);
    widget_set_sensitive(cv.status, 0);
    widget_resize(cv.view, CV_W, (int)cv.n * LIST_ROW_H);
    widget_set_prop_int(cv.sv, "virtual_h", (int)cv.n * LIST_ROW_H);
    widget_on(cv.sv, EVT_SCROLL, cv_on_scroll, (void *)0);
    widget_on(cv.sv, EVT_SCROLL_END, cv_on_scroll, (void *)0);
    widget_on(cv.win, EVT_WINDOW_TO_BG, cv_on_abort, (void *)0);
    widget_on(cv.view, EVT_POINTER_DOWN, cv_on_down, (void *)0);
    widget_on(cv.view, EVT_POINTER_UP, cv_on_up, (void *)0);
    widget_on(cv.view, EVT_POINTER_ABORT, cv_on_abort, (void *)0);
    widget_on(cv.view, EVT_AFTER_PAINT, cv_on_paint, (void *)0);
    return 0;
}
