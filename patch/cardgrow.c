/* The card that grows into its page: the Daily Mix page opens from its Home card and goes back into it (docs/modules/dailymix.md "Opening from the card").
 *
 * cg_open(win, card, tick) runs once the page's window is open and built (patch/dailymix.c dp_open). It takes a picture of the screen under the new window (stock's
 * window_manager_snap_prev_window, as the Volume drawer's push-up does) and the card's place on it. For CG_OPEN_MS the window's EVT_AFTER_PAINT then paints the picture
 * everywhere but a rounded rectangle that grows from the card (after a small dip, the press) to the whole window, darkening it as it goes; the page shows through the
 * rectangle, and for a moment the card's own picture fades out over it. The page's content arrives after it in the Home cascade's rhythm: cg_alpha(k, &dy) gives the
 * page's paint each item's opacity and rise.
 *
 * cg_back(win, card, tick) is the page's Back: a fresh picture of the screen under it, the content fades out over CG_OUT_MS, the rectangle shrinks back into the card over
 * CG_BACK_MS, the card's picture fades in again over it, and the window closes with no slide. Either one answers 0 when it cannot run (a window sliding, no picture, the
 * card mostly off the screen): the caller opens or goes back as before.
 *
 * One widget timer on the window (M1_FADE_MS), which repaints it and calls the page's tick; the picture is freed when the grow ends and when the window goes.
 */
#include "offsets.inc"
#include "stock.h"
#include "common.h"
#include "entries.h"

static struct {
    void *win, *prev;
    void (*tick)(void);
    unsigned img[BITMAP_T_SIZE / 4]; /* a bitmap_t */
    int snap, wy, py, ww, wh; /* wy, py: the window's and the one under it's top on the screen */
    int card[4]; /* x, y, w, h in the coordinates of the window under ours */
    int back, on;
    unsigned t0;
} cg __attribute__((section(".scratch")));
static void *cg_bound
    __attribute__((section(".scratch"))); /* the window the paint and the end are bound on (they go with it) */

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

static void cg_unsnap(void) {
    if (cg.snap) bitmap_destroy(cg.img); /* (the struct is ours: bitmap_destroy frees the pixels only) */
    cg.snap = 0;
}

/* The picture of the screen under the window, as big as the screen down to the window's foot; its rows from wy. */
static int cg_take(void *win) {
    void *wm = window_manager(), *prev = wm ? window_manager_get_prev_window(wm) : (void *)0;
    cg_unsnap();
    if (!prev || m1_sliding()) return 0;
    memset(cg.img, 0, sizeof cg.img);
    if (window_manager_snap_prev_window(wm, prev, cg.img) != RET_OK) return 0;
    cg.snap = 1, cg.prev = prev;
    cg.ww = *(int *)((char *)win + W_W), cg.wh = *(int *)((char *)win + W_H);
    cg.py = *(int *)((char *)prev + W_Y);
    if ((int)cg.img[0] < cg.ww || cg.wh <= 0 || (int)cg.img[1] < cg.py + cg.wh) {
        cg_unsnap();
        return 0;
    }
    return 1;
}

/* The card's place in its window (the window under ours: same place on the screen), as the scroll views have moved it; 0 when too little of it shows. */
static int cg_place(void *card) {
    void *p = card;
    int x = 0, y = 0, w, h, d = 0;
    if (!card || !widget_get_visible(card)) return 0;
    w = *(int *)((char *)card + W_W), h = *(int *)((char *)card + W_H);
    for (;; p = *(void **)((char *)p + W_PARENT)) {
        void *up = *(void **)((char *)p + W_PARENT);
        if (!up || ++d > 16) return 0; /* (not in a window) */
        if (*(void **)((char *)up + W_PARENT) == (void *)0) { /* p is the window: the one in the picture */
            if (p != cg.prev) return 0;
            break;
        }
        x += *(int *)((char *)p + W_X), y += *(int *)((char *)p + W_Y);
        x -= widget_get_prop_int(up, "xoffset", 0), y -= widget_get_prop_int(up, "yoffset", 0);
    }
    if (y < 0) h += y, y = 0;
    if (y + h > cg.wh) h = cg.wh - y;
    if (x < 0) w += x, x = 0;
    if (x + w > cg.ww) w = cg.ww - x;
    if (h < CG_MIN_H || w < CG_MIN_H) return 0;
    cg.card[0] = x, cg.card[1] = y, cg.card[2] = w, cg.card[3] = h;
    return 1;
}

static int cg_isqrt(int n) {
    int r = 0;
    while ((r + 1) * (r + 1) <= n) ++r;
    return r;
}

/* The picture's piece at (x, y, w, h), darkened by dim. */
static void cg_bit(void *canvas, int x, int y, int w, int h, unsigned dim) {
    int src[4], dst[4];
    if (w <= 0 || h <= 0) return;
    src[0] = x, src[1] = cg.wy + y, src[2] = w, src[3] = h;
    dst[0] = x, dst[1] = y, dst[2] = w, dst[3] = h;
    canvas_draw_image(canvas, cg.img, src, dst);
    if (!dim) return;
    canvas_set_global_alpha(canvas, (unsigned char)dim);
    canvas_set_fill_color(canvas, 0xff000000u);
    canvas_fill_rect(canvas, x, y, w, h);
    canvas_set_global_alpha(canvas, 0xff);
}

/* The rectangle (x, y, w, h) at the time dt, its corners' radius, Home's darkening and the card's picture over the page. */
static void cg_frame(int dt, int *r, int *rad, unsigned *dim, unsigned *melt) {
    int i, k[4], c[4];
    c[0] = cg.card[0], c[1] = cg.card[1] + cg.py - cg.wy, c[2] = cg.card[2],
    c[3] = cg.card[3]; /* (in our window's coordinates) */
    unsigned e;
    if (!cg.back) {
        int press = CG_OPEN_MS * CG_PRESS_PCT / 100, dx = c[2] * CG_PRESS_INSET / 200, dy = c[3] * CG_PRESS_INSET / 200;
        k[0] = c[0] + dx, k[1] = c[1] + dy, k[2] = c[2] - 2 * dx, k[3] = c[3] - 2 * dy;
        if (dt < press) {
            e = cg_ease(dt, press);
            for (i = 0; i < 4; ++i) r[i] = cg_mix(c[i], k[i], e);
            *rad = CG_RADIUS;
        } else {
            int f[4] = {0, 0, cg.ww, cg.wh};
            e = cg_ease(dt - press, CG_OPEN_MS - press);
            for (i = 0; i < 4; ++i) r[i] = cg_mix(k[i], f[i], e);
            *rad = CG_RADIUS - (int)(e * CG_RADIUS / 256);
        }
        *dim = cg_ease(dt, CG_OPEN_MS) * CG_DIM / 256;
        *melt = 255 - cg_lin(dt, CG_OPEN_MS, CG_MELT_FROM, CG_MELT_TO) * 255 / 256;
    } else {
        int f[4] = {0, 0, cg.ww, cg.wh}, t = dt - CG_BACK_DELAY_MS;
        e = cg_ease(t, CG_BACK_MS);
        for (i = 0; i < 4; ++i) r[i] = cg_mix(f[i], c[i], e);
        *rad = (int)(e * CG_RADIUS / 256);
        *dim = (256 - e) * CG_DIM / 256;
        *melt = cg_lin(t, CG_BACK_MS, CG_UNMELT_FROM, 100) * 255 / 256;
    }
}

/* The window's EVT_AFTER_PAINT: the picture around the rectangle (the page shows inside it), darkened, its corners rounded; the card's picture over it while it melts. */
static int cg_paint(void *win, void *e) {
    void *canvas = e ? *(void **)((char *)e + EVENT_PAINT_CANVAS) : (void *)0;
    int r[4], rad, k, dt;
    unsigned dim, melt;
    if (!canvas || win != cg.win || !cg.on || !cg.snap) return RET_OK;
    dt = (int)(time_now_ms() - cg.t0);
    if (!cg.back && dt >= CG_OPEN_MS) return RET_OK;
    cg.wy = *(int *)((char *)win + W_Y); /* (laid out by now) */
    if ((int)cg.img[1] < cg.wy + cg.wh) return RET_OK;
    cg_frame(dt, r, &rad, &dim, &melt);
    cg_bit(canvas, 0, 0, cg.ww, r[1], dim);
    cg_bit(canvas, 0, r[1] + r[3], cg.ww, cg.wh - r[1] - r[3], dim);
    cg_bit(canvas, 0, r[1], r[0], r[3], dim);
    cg_bit(canvas, r[0] + r[2], r[1], cg.ww - r[0] - r[2], r[3], dim);
    if (rad > r[3] / 2) rad = r[3] / 2;
    for (k = 0; k < rad;
         ++k) { /* the corners: a row's inset is r - sqrt(r^2 - (r - k - 1/2)^2), in quarter pixels squared */
        int d = 2 * (rad - k) - 1, in = rad - cg_isqrt(4 * rad * rad - d * d) / 2;
        if (in <= 0) continue;
        cg_bit(canvas, r[0], r[1] + k, in, 1, dim);
        cg_bit(canvas, r[0] + r[2] - in, r[1] + k, in, 1, dim);
        cg_bit(canvas, r[0], r[1] + r[3] - 1 - k, in, 1, dim);
        cg_bit(canvas, r[0] + r[2] - in, r[1] + r[3] - 1 - k, in, 1, dim);
    }
    if (melt) { /* the card as it was on the screen, at its place, fading */
        int src[4], dst[4];
        src[0] = cg.card[0], src[1] = cg.py + cg.card[1], src[2] = cg.card[2], src[3] = cg.card[3];
        dst[0] = r[0], dst[1] = r[1], dst[2] = r[2], dst[3] = r[3];
        canvas_set_global_alpha(canvas, (unsigned char)melt);
        canvas_draw_image(canvas, cg.img, src, dst);
        canvas_set_global_alpha(canvas, 0xff);
    }
    return RET_OK;
}

static void cg_stop(void) {
    cg_unsnap();
    cg.on = 0, cg.win = (void *)0, cg.tick = (void (*)(void))0;
}

/* Item k of the page's content (k < 0: one that starts off the screen, at once): its opacity and its rise in px. */
unsigned cg_alpha(int k, int *dy) {
    int dt, t;
    unsigned e;
    if (dy) *dy = 0;
    if (!cg.on) return 255;
    dt = (int)(time_now_ms() - cg.t0);
    if (cg.back) return 255 - cg_lin(dt, CG_OUT_MS, 0, 100) * 255 / 256;
    if (k < 0) return 255;
    t = dt - CG_CONTENT_MS - HCA_STEP_MS * k;
    e = cg_ease(t, HCA_ROW_MS);
    if (dy) *dy = (int)((256 - e) * (k ? HCA_RISE_PX : CG_HEAD_RISE_PX) / 256);
    return e * 255 / 256;
}

int cg_busy(void) { return cg.on && cg.back; }

static int cg_on_tick(const void *timer) {
    void *win = *(void *const *)((const char *)timer + TIMER_CTX);
    int dt;
    if (win != cg.win || !cg.on) return RET_REMOVE;
    dt = (int)(time_now_ms() - cg.t0);
    if (dt < 0 || dt > CG_STALE_MS) dt = CG_STALE_MS;
    if (cg.back && dt >= CG_BACK_DELAY_MS + CG_BACK_MS) {
        cg_stop();
        widget_set_prop_str(win, "close_anim_hint", "");
        window_close(win);
        return RET_REMOVE;
    }
    if (!cg.back && dt >= CG_OPEN_MS) cg_unsnap(); /* the grow is over: the content's cascade goes on */
    if (cg.tick) cg.tick();
    widget_invalidate_force(win, (void *)0);
    if (!cg.back && dt >= CG_CONTENT_MS + HCA_STEP_MS * CG_ITEMS + HCA_ROW_MS) {
        void (*tick)(void) = cg.tick;
        cg_stop();
        if (tick) tick(); /* (everything at full opacity now, also after a jumped clock) */
        return RET_REMOVE;
    }
    return RET_REPEAT;
}

static int cg_on_destroy(void *ctx, void *e) {
    (void)e;
    if (ctx == cg_bound) cg_bound = (void *)0;
    if (ctx == cg.win) cg_stop();
    return RET_OK;
}

static int cg_start(void *win, void *card, int back) {
    if (!cg_take(win) || !cg_place(card)) {
        cg_unsnap();
        return 0;
    }
    if (cg_bound != win) { /* (a first start on this window: its paint and its end) */
        if (!widget_on(win, EVT_AFTER_PAINT, (void *)cg_paint, win) ||
            !widget_on(win, EVT_DESTROY, cg_on_destroy, win)) {
            cg_unsnap();
            return 0;
        }
        cg_bound = win;
    }
    if (!cg.on && !widget_add_timer(win, cg_on_tick, M1_FADE_MS)) {
        cg_unsnap();
        return 0;
    }
    cg.win = win, cg.back = back, cg.on = 1, cg.t0 = time_now_ms();
    widget_invalidate_force(win, (void *)0);
    return 1;
}

int cg_open(void *win, void *card, void (*tick)(void)) {
    if (!win || cg.on) return 0;
    memset(&cg, 0, sizeof cg);
    if (!cg_start(win, card, 0)) {
        memset(&cg, 0, sizeof cg);
        return 0;
    }
    cg.tick = tick;
    return 1;
}

int cg_back(void *win, void *card, void (*tick)(void)) {
    if (!win) return 0;
    if (cg.on && cg.back) return cg.win == win; /* already going */
    if (cg.on && cg.win != win) return 0;
    if (!cg_start(win, card, 1)) return 0;
    cg.tick = tick;
    return 1;
}
