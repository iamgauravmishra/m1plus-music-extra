/* The Continue card on Home (docs/modules/contcard.md): the audiobook or podcast episode left part-way, played most recently, as a card near the top of Home: its cover, "Continue · Audiobook"
 * or "Continue · Podcast", the book or show, the time left and the part or episode, a thin progress bar and a round play disc. A tap on the disc resumes it at its place (books_play_path,
 * podcasts_play_path: the calls the Audiobooks and Podcasts pages play a part or an episode with); a tap on the card opens its book or show (books_goto, podcasts_goto).
 *
 * Copyright (c) 2026 Xin. MIT licence (see LICENSE).
 *
 * A section of the menu's Home instance (tools/pod_ui.py cont(): pod_cont, hidden and insensitive in the asset; Settings > Home Screen > Sections orders it, first by default, and its switch
 * CONT_FILE hides it). The item is pc_resume_pick's (patch/pcmodel.c: the few items last started, kept in memory after one small read, checked against the resume ring; no folder is read). It is
 * looked up on a timer CN_MS after Home opens or comes back to the front, never before the first frame, and kept across Home windows (cn_cache) with the ring's revision and the list's generation
 * it was read at: a Home that finds them unchanged shows the cached card at once (so it joins the Home cascade) and reads nothing. The cover is made on the same tick (one picture decoded).
 * Any failure (no file, nothing in progress, the file gone, the kill switch, no memory) is no card. No audio path of its own.
 */
#include "offsets.inc"
#include "stock.h"
#include "common.h"
#include "i18n.h"
#include "entries.h"
#include "home.h"
#include "grid.h"
#include "peqpage.h"
#include "podcasts.h"
#include "books.h"

static struct {
    void *win, *sec, *card, *disc, *st_kind, *st_title, *st_sub, *bmp;
    unsigned timer;
    int fg, on, shown, down, art, gok;
    m1_tap_t tap;
    grid_t g;
} cn __attribute__((section(".scratch")));

/* The item as last looked up, across Home windows: valid once looked up, have when there is one; rev and gen: pc_rev and pc_resume_gen when it was. */
static struct {
    int valid, have;
    unsigned rev, gen;
    pc_resume_t r;
} cn_cache __attribute__((section(".scratch")));

int contcard_setting(void) { return set_read(CONT_FILE, '1') != '0'; }

int contcard_toggle(void) {
    int next = !contcard_setting();
    return home_write_atomic(CONT_FILE, next ? "1\n" : "0\n") == 0 ? next : -1;
}

static int cn_stale(void) { return !cn_cache.valid || cn_cache.rev != pc_rev() || cn_cache.gen != pc_resume_gen(); }

/* The card bitmap (BHC_W x CN_H): the settings card's fill (pressed: the raised grey), BHC_R corners in the alpha, and the progress bar: the track, the part played in the accent (white under
 * Neutral). */
static void cn_bake(void) {
    unsigned *px, acc = tb_acc(), fill = acc ? acc | 0xff000000u : 0xffffffffu, played;
    int x, y;
    if (!cn.bmp) cn.bmp = bitmap_create_ex(BHC_W, CN_H, BHC_W * 4, BITMAP_RGBA8888);
    if (!cn.bmp) return;
    px = (unsigned *)bitmap_lock_buffer_for_write(cn.bmp);
    if (!px || bitmap_get_line_length(cn.bmp) != (unsigned)(BHC_W * 4)) {
        if (px) bitmap_unlock_buffer(cn.bmp);
        bitmap_destroy(cn.bmp);
        cn.bmp = (void *)0;
        return;
    }
    for (y = 0; y < CN_H; ++y)
        for (x = 0; x < BHC_W; ++x) {
            double a = 1;
            if ((x < BHC_R || x >= BHC_W - BHC_R) && (y < BHC_R || y >= CN_H - BHC_R)) {
                double dx = x + 0.5 - (x < BHC_R ? BHC_R : BHC_W - BHC_R),
                       dy = y + 0.5 - (y < BHC_R ? BHC_R : CN_H - BHC_R),
                       d = BHC_R - __builtin_sqrt(dx * dx + dy * dy) + 0.5;
                a = d < 0 ? 0 : d > 1 ? 1 : d;
            }
            px[y * BHC_W + x] = cn.down ? (unsigned)(a * 255 + 0.5) << 24 | 0x2e2c2cu : tb_cpx(28, a);
        }
    played = cn_cache.r.len ? (unsigned)((double)CN_TEXT_W * cn_cache.r.pos / cn_cache.r.len) : 0;
    if (played > CN_TEXT_W) played = CN_TEXT_W;
    if (played < CN_BAR_H) played = CN_BAR_H; /* (a place is never nothing) */
    for (y = CN_BAR_Y; y < CN_BAR_Y + CN_BAR_H; ++y)
        for (x = 0; x < CN_TEXT_W; ++x) px[y * BHC_W + CN_TEXT_X + x] = (unsigned)x < played ? fill : CN_TRACK_RGB;
    bitmap_unlock_buffer(cn.bmp);
}

/* The UTF-8 text in the style of the label st at (x, y), w x h of the card, cut with an ellipsis to w. */
static void cn_text(void *canvas, void *st, const char *utf8, int x, int y, int w, int h) {
    unsigned t[PC_TITLE + 24];
    unsigned n = 0;
    int rect[4];
    while (utf8[n] && n < 4u * (sizeof t / sizeof *t)) ++n;
    t[0] = 0;
    tk_utf8_to_utf16_ex(utf8, n, t, sizeof t / sizeof *t);
    widget_prepare_text_style(st, canvas);
    n = ip_fit(canvas, t, w);
    rect[0] = x, rect[1] = y, rect[2] = w, rect[3] = h;
    if (n) canvas_draw_text_in_rect(canvas, t, n, rect);
}

/* The grey line: the time left, then the part or the episode. */
static void cn_sub(char *out, unsigned size) {
    const pc_resume_t *r = &cn_cache.r;
    unsigned n;
    pc_left_text(out, size, r->len > r->pos ? r->len - r->pos : 0);
    n = (unsigned)strlen(out);
    if (r->item[0] && n + 4 < size) {
        memcpy(out + n, " \xc2\xb7 ", 5);
        n += 4;
        snprintf(out + n, size - n, "%s", r->item);
    }
}

static int cn_on_paint(void *ctx, void *e) {
    void *canvas = e ? *(void **)((char *)e + EVENT_PAINT_CANVAS) : (void *)0;
    int src[4], dst[4];
    char sub[PC_TITLE + 40];
    (void)ctx;
    if (!canvas || !cn.win || !cn.shown) return RET_OK;
    if (cn.bmp) {
        src[0] = src[1] = 0, src[2] = BHC_W, src[3] = CN_H;
        dst[0] = dst[1] = 0, dst[2] = BHC_W, dst[3] = CN_H;
        canvas_draw_image(canvas, cn.bmp, src, dst);
    }
    if (cn.gok && cn.art)
        grid_blit(canvas, &cn.g, &cn.g.tiles[0], CN_PAD, CN_PAD, 0);
    else { /* the cover's place until it is made */
        canvas_set_fill_color(canvas, CN_TRACK_RGB);
        canvas_fill_rect(canvas, CN_PAD, CN_PAD, CN_ART, CN_ART);
    }
    cn_text(canvas, cn.st_kind, cn_cache.r.book ? TR("Continue · Audiobook") : TR("Continue · Podcast"), CN_TEXT_X,
            CN_KIND_Y, CN_TEXT_W, CN_KIND_H);
    cn_text(canvas, cn.st_title, cn_cache.r.name, CN_TEXT_X, CN_TITLE_Y, CN_TEXT_W, CN_TITLE_H);
    cn_sub(sub, sizeof sub);
    cn_text(canvas, cn.st_sub, sub, CN_TEXT_X, CN_SUB_Y, CN_TEXT_W, CN_SUB_H);
    return RET_OK;
}

/* The section as the switch and the item say: shown (and the card baked) with an item, else hidden and insensitive (menu_cont). */
static void cn_apply(void) {
    int want = cn.on && cn_cache.valid && cn_cache.have;
    if (want) {
        cn_bake();
        widget_invalidate_force(cn.card, (void *)0);
    }
    if (want != cn.shown) menu_cont(cn.win, want);
    cn.shown = want;
}

/* The item looked up again (pc_resume_pick: bounded, no folder read); a new item's cover is made again. */
static void cn_lookup(void) {
    pc_resume_t r;
    int have = !home_off() && pc_resume_pick(&r);
    if (have && (!cn_cache.have || strcmp(r.path, cn_cache.r.path))) cn.art = 0;
    if (have) memcpy(&cn_cache.r, &r, sizeof r);
    cn_cache.have = have, cn_cache.valid = 1;
    cn_cache.rev = pc_rev(), cn_cache.gen = pc_resume_gen();
}

/* The cover: the book's (bk_art_cover) or the show's picture (pc_show_cover), one decode; none, or one that does not decode: the grid's placeholder. */
static void cn_cover(void) {
    char url[PC_RECENT_PATH + 140];
    grid_tile_t *t = &cn.g.tiles[0];
    const char *u = cn_cache.r.book ? bk_art_cover(cn_cache.r.path, url, sizeof url)
                                    : pc_show_cover(cn_cache.r.path, url, sizeof url);
    grid_free_art(t);
    grid_art_url(&cn.g, t, u);
    if (t->art != 1 && !cn.g.placeholder) grid_placeholder(&cn.g);
    cn.art = 1;
}

/* One tick, CN_MS after Home opened or came back: the item when the cached one is stale, the cover when it is not made. */
static int cn_tick(const void *timer) {
    (void)timer;
    cn.timer = 0;
    if (!cn.win || !cn.fg || !cn.on) return RET_REMOVE;
    if (cn_stale()) cn_lookup();
    if (cn_cache.have && !cn.art && cn.gok) cn_cover();
    cn_apply();
    return RET_REMOVE;
}

static void cn_kick(void) {
    if (!cn.timer && cn.win && cn.fg && cn.on && (cn_stale() || (cn_cache.have && !cn.art)))
        cn.timer = timer_add(cn_tick, (void *)0, CN_MS);
}

/* Touch on the card (the disc takes its own): the pressed fill from the press to the release or an abort; a press and a release near it open the book or the show. */
static void cn_press(int on) {
    if (cn.down == on) return;
    cn.down = on;
    if (!cn.shown) return;
    cn_bake();
    widget_invalidate_force(cn.card, (void *)0);
}

static int cn_on_down(void *ctx, void *e) {
    (void)ctx;
    if (!cn.win) return RET_OK;
    cn_press(e && cn.shown);
    if (cn.down) m1_tap_at(&cn.tap, e);
    return RET_OK;
}

/* The book's or the show's page (books_goto, podcasts_goto): at the end of the cover's grow (patch/cardgrow.c), or at once. */
static int cn_grow_open(void) {
    if (!cn_cache.have) return -1;
    return cn_cache.r.book ? books_goto(cn_cache.r.path) : podcasts_goto(cn_cache.r.path, 0);
}

/* The drawn cover's tone (grid_tone_px), the grow's colour; 0 without a cover. */
static unsigned cn_tone(void) {
    grid_tile_t *t = cn.gok && cn.g.tiles ? &cn.g.tiles[0] : (grid_tile_t *)0;
    const unsigned *px;
    unsigned tone;
    if (!t || t->art != 1 || !t->bmp) return 0;
    px = (const unsigned *)bitmap_lock_buffer_for_read(t->bmp);
    if (!px) return 0;
    tone = grid_tone_px(px, bitmap_get_line_length(t->bmp) / 4, CN_ART);
    bitmap_unlock_buffer(t->bmp);
    return tone;
}

static int cn_on_up(void *ctx, void *e) {
    int was = cn.down;
    (void)ctx;
    if (!cn.win) return RET_OK;
    cn_press(0);
    if (was && e && cn.shown && m1_tap_near(&cn.tap, e) && !cg_busy()) {
        int r[4];
        r[0] = r[1] = CN_PAD, r[2] = r[3] = CN_ART;
        if (!cg_grow(cn.card, r, cg_tone_rgb(cn_tone()), cn_grow_open)) cn_grow_open();
    }
    return RET_OK;
}

static int cn_on_abort(void *ctx, void *e) {
    (void)ctx;
    (void)e;
    if (cn.win) cn_press(0);
    return RET_OK;
}

/* The play disc: the item from its place, as its page plays it. */
static int cn_on_play(void *ctx, void *e) {
    int rc;
    (void)ctx;
    (void)e;
    if (!cn.win || !cn.shown) return RET_OK;
    rc = cn_cache.r.book ? books_play_path(cn_cache.r.path) : podcasts_play_path(cn_cache.r.path);
    if (rc < 0) pod_toast(TR("Can't play"));
    return RET_OK;
}

static void cn_stop(void) {
    m1_timer_stop(&cn.timer);
    if (cn.bmp) bitmap_destroy(cn.bmp);
    if (cn.gok) grid_free(&cn.g);
    memset(&cn, 0, sizeof cn); /* (the cache stays for the next Home) */
}

static int cn_on_destroy(void *ctx, void *e) {
    (void)e;
    if (ctx == cn.win) cn_stop(); /* an earlier window's end leaves the new one alone */
    return RET_OK;
}

static int cn_on_background(void *ctx, void *e) {
    (void)e;
    if (!cn.win || ctx != cn.win) return RET_OK;
    cn.fg = 0;
    cn_press(0);
    return RET_OK;
}

/* Home in front again: the switch read again, the cached card shown, the item looked up on the timer when it may be stale (a place moved, an item started). */
static int cn_on_foreground(void *ctx, void *e) {
    (void)e;
    if (!cn.win || ctx != cn.win) return RET_OK;
    cn.fg = 1;
    cn.on = contcard_setting();
    cn_apply();
    cn_kick();
    return RET_OK;
}

/* The Home instance of the menu is up (patch/home.c): the section bound, the cached card shown at once, the lookup and the cover on the timer. Any widget or registration missing: no card. */
void contcard_start(void *win) {
    if (!win) return;
    if (cn.win) cn_stop(); /* an earlier window that never said it was gone */
    cn.sec = widget_lookup(win, "pod_cont", 1);
    cn.card = widget_lookup(win, "pod_cn_card", 1);
    cn.disc = widget_lookup(win, "pod_cn_play", 1);
    cn.st_kind = widget_lookup(win, "pod_cn_kind", 1);
    cn.st_title = widget_lookup(win, "pod_cn_title", 1);
    cn.st_sub = widget_lookup(win, "pod_cn_sub", 1);
    if (!cn.sec || !cn.card || !cn.disc || !cn.st_kind || !cn.st_title || !cn.st_sub) {
        memset(&cn, 0, sizeof cn);
        return;
    }
    cn.win = win;
    cn.fg = 1;
    if (!widget_on(win, EVT_DESTROY, cn_on_destroy, win) || !widget_on(win, EVT_WINDOW_TO_BG, cn_on_background, win) ||
        !widget_on(win, EVT_WINDOW_TO_FG, cn_on_foreground, win) ||
        !widget_on(cn.card, EVT_AFTER_PAINT, cn_on_paint, (void *)0) ||
        !widget_on(cn.card, EVT_POINTER_DOWN, cn_on_down, (void *)0) ||
        !widget_on(cn.card, EVT_POINTER_UP, cn_on_up, (void *)0) ||
        !widget_on(cn.card, EVT_POINTER_ABORT, cn_on_abort, (void *)0) ||
        !widget_on(cn.disc, EVT_CLICK, cn_on_play, (void *)0)) {
        cn_stop(); /* a handler that was registered finds no window of ours any more */
        return;
    }
    cn.gok = grid_init(&cn.g, win, 1, CN_ART, CN_ART_R);
    if (cn.gok)
        grid_shape(&cn.g, CN_ART, CN_ART_R, 1); /* (the corners in the alpha: the cover lies on the card's grey) */
    else
        grid_free(&cn.g); /* (no cover: the grey square stays) */
    cn.on = contcard_setting();
    cn_apply();
    cn_kick();
}
