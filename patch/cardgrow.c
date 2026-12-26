/* The card that grows into its page: a page opens from a card (the Daily Mix card on Home, an album's tile in the Albums grid or Home's Recently Played shelf, Cover Flow's centre
 * cover, a playlist's tile; a show's or a book's cover, whose level then switches in place in the same window) and goes back into it
 * (docs/modules/dailymix.md "Opening from the card").
 *
 * Everything is painted live on the window that holds the card (the source): no picture of the screen is taken. cg_grow(card, rect, rgb, open) binds the source window's
 * EVT_AFTER_PAINT and one widget timer on it; for CG_OPEN_MS the paint dims the window around a rounded rectangle that dips a little from the card (the press) and then grows
 * to the whole window, and fills the rectangle with the page's colour rgb, fading in over the card. At the end the timer calls open(): the page's window opens over the
 * source with no slide (cg_opening() is 1 meanwhile: m1_slide_in leaves it alone) and the page calls cg_opened(page, tick), from where its content arrives in the Home
 * cascade's rhythm (cg_alpha(k, &dy): item k's opacity and rise; one widget timer on the page calls tick and repaints it).
 *
 * cg_back(page) is the page's Back: when the page was opened so and its source is the window right under it, the page closes at once with no slide (from Back's own click,
 * never from a timer of its window) and the source's paint shrinks the filled rectangle back into the card over CG_BACK_MS, the colour fading out over it and the dimming
 * going. It answers 0 otherwise: the caller goes back as before. cg_grow answers 0 when it cannot run (a window sliding, a grow already running, the card mostly off the
 * screen or not in a window): the caller opens the page as before. cg_still(still) after a grow that runs: Back shrinks only while still() answers 1 (the card can change under the page), else the slide.
 */
#include "offsets.inc"
#include "stock.h"
#include "common.h"
#include "entries.h"
#include "palette.h"

static struct {
    void *src, *page,
        *gone; /* gone: the page cg_back closed (until its end a second Back answers 1 and does nothing) */
    int (*open)(void);
    int (*still)(void); /* cg_still: whether the card is still the one grown from (Back shrinks into it only then) */
    void (*tick)(void);
    int r[4]; /* the card's rectangle in the source window: x, y, w, h */
    int ww, wh; /* the source window's size */
    unsigned rgb; /* the rectangle's colour, a color_t word */
    int on, back, opening, casc;
    unsigned t0, tc; /* the grow's (or the shrink's) start; the content cascade's */
} cg __attribute__((section(".scratch")));
static void *cg_bound
    __attribute__((section(".scratch"))); /* the source window the paint and the end are bound on (they go with it) */
static void *cg_pbound __attribute__((section(".scratch"))); /* the page window whose end is bound */

/* 0..256 eased out (1 - (1 - t)^3) for dt of len ms. */
static unsigned cg_ease(int dt, int len) {
    unsigned left;
    if (dt <= 0) return 0;
    if (dt >= len) return 256;
    left = (unsigned)(len - dt) * 256 / (unsigned)len;
    return 256 - left * left / 256 * left / 256;
}

/* 0..256 straight between the percents a and b of len. */
static unsigned cg_lin(int dt, int len, int a, int b) {
    int t0 = len * a / 100, t1 = len * b / 100;
    if (dt <= t0) return 0;
    if (dt >= t1) return 256;
    return (unsigned)((dt - t0) * 256 / (t1 - t0));
}

static int cg_mix(int a, int b, unsigned e) { return a + (b - a) * (int)e / 256; }

/* The rectangle (x, y, w, h) of widget w (rect: a rectangle in w, NULL: all of w) in its window's coordinates, as the scroll views have moved it, into out (and the window's
 * size into cg.ww, cg.wh); the window, or NULL when too little of it shows or it is in no window. */
static void *cg_place(void *w, const int *rect, int *out) {
    void *p = w;
    int x = rect ? rect[0] : 0, y = rect ? rect[1] : 0, ww, wh, d = 0;
    if (!w || !widget_get_visible(w)) return (void *)0;
    ww = rect ? rect[2] : *(int *)((char *)w + W_W), wh = rect ? rect[3] : *(int *)((char *)w + W_H);
    for (;; p = *(void **)((char *)p + W_PARENT)) {
        void *up = *(void **)((char *)p + W_PARENT);
        if (!up || ++d > 16) return (void *)0; /* (not in a window) */
        if (*(void **)((char *)up + W_PARENT) == (void *)0) break; /* p is the window */
        x += *(int *)((char *)p + W_X), y += *(int *)((char *)p + W_Y);
        x -= widget_get_prop_int(up, "xoffset", 0), y -= widget_get_prop_int(up, "yoffset", 0);
    }
    cg.ww = *(int *)((char *)p + W_W), cg.wh = *(int *)((char *)p + W_H);
    if (y < 0) wh += y, y = 0;
    if (y + wh > cg.wh) wh = cg.wh - y;
    if (x < 0) ww += x, x = 0;
    if (x + ww > cg.ww) ww = cg.ww - x;
    if (wh < CG_MIN_H || ww < CG_MIN_H) return (void *)0;
    out[0] = x, out[1] = y, out[2] = ww, out[3] = wh;
    return p;
}

static int cg_isqrt(int n) {
    int r = 0;
    while ((r + 1) * (r + 1) <= n) ++r;
    return r;
}

/* A fill at (x, y, w, h) in c at the opacity a (of 255). */
static void cg_fill(void *canvas, int x, int y, int w, int h, unsigned c, unsigned a) {
    if (w <= 0 || h <= 0 || !a) return;
    canvas_set_global_alpha(canvas, (unsigned char)a);
    canvas_set_fill_color(canvas, c);
    canvas_fill_rect(canvas, x, y, w, h);
}

/* The rectangle at the time dt, its corners' radius, the dimming around it and the colour's opacity in it. */
static void cg_frame(int dt, int *r, int *rad, unsigned *dim, unsigned *fill) {
    int i, k[4], f[4];
    unsigned e;
    f[0] = 0, f[1] = 0, f[2] = cg.ww, f[3] = cg.wh;
    if (!cg.back) {
        int press = CG_OPEN_MS * CG_PRESS_PCT / 100, dx = cg.r[2] * CG_PRESS_INSET / 200,
            dy = cg.r[3] * CG_PRESS_INSET / 200;
        k[0] = cg.r[0] + dx, k[1] = cg.r[1] + dy, k[2] = cg.r[2] - 2 * dx, k[3] = cg.r[3] - 2 * dy;
        if (dt < press) {
            e = cg_ease(dt, press);
            for (i = 0; i < 4; ++i) r[i] = cg_mix(cg.r[i], k[i], e);
            *rad = CG_RADIUS;
        } else {
            e = cg_ease(dt - press, CG_OPEN_MS - press);
            for (i = 0; i < 4; ++i) r[i] = cg_mix(k[i], f[i], e);
            *rad = CG_RADIUS - (int)(e * CG_RADIUS / 256);
        }
        *dim = cg_ease(dt, CG_OPEN_MS) * CG_DIM / 256;
        *fill = cg_lin(dt, CG_OPEN_MS, CG_MELT_FROM, CG_MELT_TO) * 255 / 256;
    } else {
        e = cg_ease(dt, CG_BACK_MS);
        for (i = 0; i < 4; ++i) r[i] = cg_mix(f[i], cg.r[i], e);
        *rad = (int)(e * CG_RADIUS / 256);
        *dim = (256 - e) * CG_DIM / 256;
        *fill = 255 - cg_lin(dt, CG_BACK_MS, CG_UNMELT_FROM, 100) * 255 / 256;
    }
}

/* The source window's EVT_AFTER_PAINT: black at dim around the rectangle, its colour at fill inside it, the corners rounded. */
static int cg_paint(void *win, void *e) {
    void *canvas = e ? *(void **)((char *)e + EVENT_PAINT_CANVAS) : (void *)0;
    int r[4], rad, k, dt;
    unsigned dim, fill;
    if (!canvas || win != cg.src || !cg.on) return RET_OK;
    dt = (int)(time_now_ms() - cg.t0);
    if (dt < 0 || dt > CG_STALE_MS) return RET_OK;
    cg_frame(dt, r, &rad, &dim, &fill);
    if (rad > r[3] / 2) rad = r[3] / 2;
    if (rad > r[2] / 2) rad = r[2] / 2;
    cg_fill(canvas, 0, 0, cg.ww, r[1], 0xff000000u, dim);
    cg_fill(canvas, 0, r[1] + r[3], cg.ww, cg.wh - r[1] - r[3], 0xff000000u, dim);
    cg_fill(canvas, 0, r[1], r[0], r[3], 0xff000000u, dim);
    cg_fill(canvas, r[0] + r[2], r[1], cg.ww - r[0] - r[2], r[3], 0xff000000u, dim);
    cg_fill(canvas, r[0], r[1] + rad, r[2], r[3] - 2 * rad, cg.rgb, fill);
    for (k = 0; k < rad; ++k) { /* the corner rows: a row's inset is r - sqrt(r^2 - (r - k - 1/2)^2) */
        int d = 2 * (rad - k) - 1, in = rad - cg_isqrt(4 * rad * rad - d * d) / 2, top = r[1] + k,
            bot = r[1] + r[3] - 1 - k;
        if (in < 0) in = 0;
        cg_fill(canvas, r[0], top, in, 1, 0xff000000u, dim);
        cg_fill(canvas, r[0] + r[2] - in, top, in, 1, 0xff000000u, dim);
        cg_fill(canvas, r[0], bot, in, 1, 0xff000000u, dim);
        cg_fill(canvas, r[0] + r[2] - in, bot, in, 1, 0xff000000u, dim);
        cg_fill(canvas, r[0] + in, top, r[2] - 2 * in, 1, cg.rgb, fill);
        cg_fill(canvas, r[0] + in, bot, r[2] - 2 * in, 1, cg.rgb, fill);
    }
    canvas_set_global_alpha(canvas, 0xff);
    return RET_OK;
}

static void cg_stop(void) {
    cg.on = 0, cg.back = 0;
    if (cg.src) widget_invalidate_force(cg.src, (void *)0); /* (the window without the rectangle) */
}

/* The source window's timer: the grow's or the shrink's frames; at the grow's end the page opens. */
static int cg_on_tick(const void *timer) {
    void *win = *(void *const *)((const char *)timer + TIMER_CTX);
    int dt, r;
    if (win != cg.src || !cg.on) return RET_REMOVE;
    dt = (int)(time_now_ms() - cg.t0);
    if (dt < 0 || dt > CG_STALE_MS) dt = CG_STALE_MS;
    if (cg.back) {
        if (dt < CG_BACK_MS) {
            widget_invalidate_force(win, (void *)0);
            return RET_REPEAT;
        }
        cg_stop();
        cg.src = (void *)0;
        return RET_REMOVE;
    }
    if (dt < CG_OPEN_MS) {
        widget_invalidate_force(win, (void *)0);
        return RET_REPEAT;
    }
    cg.opening = 1, cg.page = (void *)0;
    r = cg.open ? cg.open() : -1;
    cg.opening = 0;
    cg_stop(); /* (the page is over it now; without a page the window as it was) */
    if (r != 0 || !cg.page) cg.page = (void *)0, cg.src = (void *)0;
    return RET_REMOVE;
}

static int cg_on_src_destroy(void *ctx, void *e) {
    (void)e;
    if (ctx == cg_bound) cg_bound = (void *)0;
    if (ctx == cg.src) cg.on = 0, cg.src = (void *)0, cg.page = (void *)0;
    return RET_OK;
}

static int cg_on_page_destroy(void *ctx, void *e) {
    (void)e;
    if (ctx == cg_pbound) cg_pbound = (void *)0;
    if (ctx == cg.page) cg.page = (void *)0, cg.casc = 0, cg.tick = (void (*)(void))0;
    if (ctx == cg.gone) cg.gone = (void *)0;
    return RET_OK;
}

/* The grow (back 0) or the shrink on the source window from now; 0 when it cannot run. */
static int cg_run(void *src, int back) {
    if (cg_bound != src) { /* (a first run on this window: its paint and its end) */
        if (!widget_on(src, EVT_AFTER_PAINT, (void *)cg_paint, src) ||
            !widget_on(src, EVT_DESTROY, cg_on_src_destroy, src))
            return 0;
        cg_bound = src;
    }
    if (!widget_add_timer(src, cg_on_tick, M1_FADE_MS)) return 0;
    cg.src = src, cg.back = back, cg.on = 1, cg.t0 = time_now_ms();
    widget_invalidate_force(src, (void *)0);
    return 1;
}

int cg_grow(void *card, const int *rect, unsigned rgb, int (*open)(void)) {
    int r[4];
    void *src;
    if (cg.on || cg.opening || !open || m1_sliding()) return 0;
    src = cg_place(card, rect, r);
    if (!src) return 0;
    memset(&cg, 0, sizeof cg);
    cg_place(card, rect, cg.r); /* (and the window's size again) */
    cg.rgb = rgb | 0xff000000u, cg.open = open;
    if (!cg_run(src, 0)) {
        memset(&cg, 0, sizeof cg);
        return 0;
    }
    return 1;
}

int cg_opening(void) { return cg.opening; }

/* A page's colour from the tone cache's key, shaded as the page's tint is halfway down its header (the album page's gradient); black without one. */
unsigned cg_key_rgb(unsigned key) {
    unsigned tone;
    return cg_tone_rgb(key && m1_tone_get(key, &tone) ? tone : 0);
}

unsigned cg_tone_rgb(unsigned tone) {
    if (!tone) return pal_map(0xff000000u);
    return 0xff000000u |
           m1_shade(pal_tone(tone) & 0xffffff, AH_TINT_ROWS / 2, AH_TINT_A_TOP, AH_TINT_A_BOT, AH_TINT_ROWS);
}

int cg_busy(void) { return cg.on && !cg.back; }

void cg_still(int (*still)(void)) {
    if (cg.on && !cg.back) cg.still = still;
}

/* The page's content cascade: every frame the page's tick and a repaint, until the last item is in. */
static int cg_on_page_tick(const void *timer) {
    void *win = *(void *const *)((const char *)timer + TIMER_CTX);
    void (*tick)(void) = cg.tick;
    int dt;
    if (win != cg.page || !cg.casc) return RET_REMOVE;
    dt = (int)(time_now_ms() - cg.tc);
    if (dt < 0 || dt > CG_STALE_MS) dt = CG_STALE_MS;
    if (dt >= HCA_STEP_MS * CG_ITEMS + HCA_ROW_MS) cg.casc = 0, cg.tick = (void (*)(void))0;
    if (tick) tick(); /* (the last one at full opacity, also after a jumped clock) */
    widget_invalidate_force(win, (void *)0);
    return cg.casc ? RET_REPEAT : RET_REMOVE;
}

void cg_opened(void *page, void (*tick)(void)) {
    if (!cg.opening || !page) return;
    if (cg_pbound != page && widget_on(page, EVT_DESTROY, cg_on_page_destroy, page)) cg_pbound = page;
    if (cg_pbound != page) return; /* (nothing would clear it: Back slides) */
    cg.page = page, cg.tick = tick, cg.tc = time_now_ms();
    if (!tick) return; /* (a page without the cascade: only its Back goes into the card) */
    cg.casc = widget_add_timer(page, cg_on_page_tick, M1_FADE_MS) != 0;
    if (!cg.casc) cg.tick = (void (*)(void))0;
}

/* Item k of the page's content (k < 0: one that starts off the screen, at once): its opacity and its rise in px. */
unsigned cg_alpha(int k, int *dy) {
    int t;
    unsigned e;
    if (dy) *dy = 0;
    if (!cg.casc || k < 0) return 255;
    t = (int)(time_now_ms() - cg.tc) - HCA_STEP_MS * k;
    e = cg_ease(t, HCA_ROW_MS);
    if (dy) *dy = (int)((256 - e) * (k ? HCA_RISE_PX : CG_HEAD_RISE_PX) / 256);
    return e * 255 / 256;
}

int cg_back(void *page) {
    void *wm = window_manager(), *src = cg.src;
    if (page && page == cg.gone) return 1; /* (already going back) */
    if (eb_closing(page))
        return 0; /* it followed a Left-edge Back to the edge: no shrink into the card, it closes with no slide (patch/edgeback.c) */
    if (!page || page != cg.page || !src || cg.on || m1_sliding() || !wm || window_manager_get_prev_window(wm) != src)
        return 0;
    if (cg.still && !cg.still()) { /* the card under the page is not the one it grew from any more: the slide */
        cg.page = (void *)0, cg.src = (void *)0, cg.still = (int (*)(void))0;
        return 0;
    }
    if (!cg_run(src, 1)) return 0;
    cg.page = (void *)0, cg.casc = 0, cg.tick = (void (*)(void))0, cg.gone = page;
    widget_set_prop_str(page, "close_anim_hint", "");
    window_close(page);
    return 1;
}
