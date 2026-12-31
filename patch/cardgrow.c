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
#include "covercache.h"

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
    unsigned t0,
        tc; /* the grow's (or the shrink's) start; the content cascade's (both moved to the first frame painted when it comes late: CG_LATE_MS) */
    int painted,
        cpainted; /* the grow's (or the shrink's) first frame is on the screen; the page's (until then its content is not drawn: cg_alpha 0) */
    void *
        leave; /* the page whose content fades out before it closes and the cover flies home (cg_back of a flown page with a cascade), 0 none */
    unsigned lt0; /* its start */
    void (*ltick)(void); /* the page's cascade tick, kept for the fade out */
} cg __attribute__((section(".scratch")));
static void *cg_bound
    __attribute__((section(".scratch"))); /* the source window the paint and the end are bound on (they go with it) */
static void *cg_pbound __attribute__((section(".scratch"))); /* the page window whose end is bound */

/* The flying cover (cg_fly, cg_fly_file): a cover goes from its card to its place in the page (the album page's header, AH_ART at AH_ART_X, AH_ART_Y; Now Playing's cover)
 * while the page's colour fades in over the whole window, and back from there (cg_fly_head) into the card on Back. bmp: the cover as an s x s RGBA8888 bitmap, its corners
 * rounded in the alpha (radius dr), kept while the page is up. It is drawn with canvas_draw_image, scaled to the frame's size, as every grid tile is: never written into the
 * lcd's buffer (the player's lcd is not the 565 memory lcd, so a direct write showed nothing there while the colour did). */
static struct {
    void *bmp;
    int on, round,
        hy; /* on: this grow (and its page's Back) flies; round: the card's corner radius at its size; hy: the place's y at Back */
    int s, dx, dy, dr; /* px's side (the place's size); the place's x and y in the window, its corners */
    int small; /* cg_fly_file's grow: a cover smaller than CG_MIN_H may fly when all of it shows */
    int pagebg, bar,
        barfree; /* cg_fly_page: the album page's own background fades in behind the cover (rows), not a colour and a dim; the status bar was tinted for the flight;
                  * no window held the bar as the flight began, so the source may hold it on Back */
    unsigned rows
        [CG_ROWS]; /* the page's background row by row (its tone under the gradient, as m1_shade models the asset's ah_tint) */
} cgf __attribute__((section(".scratch")));

static void cgf_free(void) {
    int small = cgf.small;
    if (cgf.bar && cg.src)
        m1_bar_black(cg.src); /* (a flight that tinted the bar and ended without a page that took it) */
    if (cgf.bmp) bitmap_destroy(cgf.bmp);
    memset(&cgf, 0, sizeof cgf);
    cgf.small = small; /* (cg_grow frees it between its two looks at the card) */
}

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
    if ((wh < CG_MIN_H || ww < CG_MIN_H) && !(cgf.small && wh == ww))
        return (void *)0; /* (cg_fly_file: a small cover all on the screen) */
    out[0] = x, out[1] = y, out[2] = ww, out[3] = wh;
    return p;
}

static int cg_isqrt(int n) {
    int r = 0;
    while ((r + 1) * (r + 1) <= n) ++r;
    return r;
}

static unsigned cg_ga __attribute__((section(
    ".scratch"))); /* the canvas's global alpha when cg_paint began: put back after it, and its fills are at their opacity times it */

/* A fill at (x, y, w, h) in c at the opacity a (of 255). */
static void cg_fill(void *canvas, int x, int y, int w, int h, unsigned c, unsigned a) {
    if (w <= 0 || h <= 0 || !a) return;
    canvas_set_global_alpha(canvas, (unsigned char)(cg_ga * a / 255));
    canvas_set_fill_color(canvas, c);
    canvas_fill_rect(canvas, x, y, w, h);
}

/* The rectangle at the time dt, its corners' radius, the dimming around it and the colour's opacity in it. */
static void cg_frame(int dt, int *r, int *rad, unsigned *dim, unsigned *fill) {
    int i, k[4], f[4];
    unsigned e;
    f[0] = 0, f[1] = 0, f[2] = cg.ww, f[3] = cg.wh;
    if (cgf.on) { /* the flight: the colour fills the whole window, fading in (out on Back); the cover is drawn over it (cg_cover) */
        e = cg_ease(dt, cg.back ? CG_BACK_MS : CG_OPEN_MS);
        if (cg.back) e = 256 - e;
        for (i = 0; i < 4; ++i) r[i] = f[i];
        *rad = 0, *dim = e * CG_DIM / 256, *fill = e * 255 / 256;
        return;
    }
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

/* The flying cover at (x, y) in the canvas' coordinates, o px a side: the bitmap through the canvas (scaled, its rounded corners in the alpha). 0 when there is none. */
static int cg_put(void *canvas, int x, int y, int o) {
    int src[4], dst[4];
    if (!cgf.bmp || o < 2) return 0;
    src[0] = src[1] = 0, src[2] = src[3] = cgf.s;
    dst[0] = x, dst[1] = y, dst[2] = dst[3] = o;
    canvas_draw_image(canvas, cgf.bmp, src, dst);
    return 1;
}

static void cg_cover(void *canvas, int dt) {
    int e = (int)cg_ease(dt, cg.back ? CG_BACK_MS : CG_OPEN_MS);
    if (cg.back) e = 256 - e;
    if (cg.back && cgf.hy + cgf.s <= 0)
        return; /* (the header scrolled out of view: no cover from above the screen, the page's background fades alone) */
    cg_put(canvas, cg_mix(cg.r[0], cgf.dx, (unsigned)e), cg_mix(cg.r[1], cg.back ? cgf.hy : cgf.dy, (unsigned)e),
           cg_mix(cg.r[2], cgf.s, (unsigned)e));
}

/* The flown cover where the page's header shows it (x, y in the canvas' coordinates), until the page's own picture is ready: 0 when there is none. */
int cg_flown_paint(void *canvas, int x, int y) {
    if (!cgf.on || !cgf.bmp || !canvas) return 0;
    return cg_put(canvas, x, y, cgf.s);
}

/* The source window's EVT_AFTER_PAINT: black at dim around the rectangle, its colour at fill inside it, the corners rounded. */
static int cg_paint(void *win, void *e) {
    void *canvas = e ? *(void **)((char *)e + EVENT_PAINT_CANVAS) : (void *)0;
    int r[4], rad, k, dt;
    unsigned dim, fill;
    if (!canvas || win != cg.src || !cg.on) return RET_OK;
    cg_ga = *((unsigned char *)canvas + CANVAS_ALPHA);
    dt = (int)(time_now_ms() - cg.t0);
    if (!cg.painted) { /* the first frame: when the tap's own work kept it from the screen, the way starts now, so all of it is seen */
        cg.painted = 1;
        if (dt > CG_LATE_MS) cg.t0 = time_now_ms(), dt = 0;
    }
    if (dt < 0 || dt > CG_STALE_MS) return RET_OK;
    cg_frame(dt, r, &rad, &dim, &fill);
    if (cgf.on && cgf.pagebg) { /* the album page's background, row by row, fading in (out on Back) behind the cover */
        int y;
        canvas_set_global_alpha(canvas, (unsigned char)(cg_ga * fill / 255));
        for (y = 0; y < cg.wh; ++y) {
            canvas_set_fill_color(canvas, 0xff000000u | cgf.rows[y < CG_ROWS ? y : CG_ROWS - 1]);
            canvas_fill_rect(canvas, 0, y, cg.ww, 1);
        }
        canvas_set_global_alpha(canvas, (unsigned char)cg_ga);
        cg_cover(canvas, dt);
        return RET_OK;
    }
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
    canvas_set_global_alpha(canvas, (unsigned char)cg_ga);
    if (cgf.on) cg_cover(canvas, dt);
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
        cgf_free(); /* (before the source is forgotten: the bar it held goes back to black) */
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
    if (r != 0 || !cg.page)
        cgf_free(), cg.page = (void *)0, cg.src = (void *)0;
    else
        cgf.bar = 0; /* (the page took the bar: its own tint, or its black at its end) */
    return RET_REMOVE;
}

static int cg_on_src_destroy(void *ctx, void *e) {
    (void)e;
    if (ctx == cg_bound) cg_bound = (void *)0;
    if (ctx == cg.src) cgf_free(), cg.on = 0, cg.src = (void *)0, cg.page = (void *)0, cg.leave = (void *)0;
    return RET_OK;
}

static int cg_on_page_destroy(void *ctx, void *e) {
    (void)e;
    if (ctx == cg_pbound) cg_pbound = (void *)0;
    if (ctx == cg.page) cg.page = (void *)0, cg.casc = 0, cg.tick = cg.ltick = (void (*)(void))0, cgf_free();
    if (ctx == cg.leave) cg.leave = (void *)0;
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
    cg.src = src, cg.back = back, cg.on = 1, cg.painted = 0, cg.t0 = time_now_ms();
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
    cgf_free();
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

/* The square side px at (sx, sy) of the RGBA8888 pixels p (pitch bytes a line) into cgf.bmp at n x n, nearest-neighbour, its corners of radius r cut in the alpha (the
 * source's own alpha kept where it is less, none when opaque: a picture whose alpha bytes mean nothing); the place (x, y, n px, corners r). 0: no memory. */
static int cgf_copy(const unsigned char *p, int pitch, int sx, int sy, int side, int n, int x, int y, int r,
                    int opaque) {
    static unsigned char tab[CG_CORNER_MAX * CG_CORNER_MAX] __attribute__((section(".scratch")));
    unsigned *px;
    int i, j, k = r > n / 2 ? n / 2 : r;
    if (k > CG_CORNER_MAX) k = CG_CORNER_MAX;
    if (k < 0) k = 0;
    if (cgf.bmp && cgf.s != n) bitmap_destroy(cgf.bmp), cgf.bmp = (void *)0;
    if (!cgf.bmp) cgf.bmp = bitmap_create_ex((unsigned)n, (unsigned)n, (unsigned)n * 4, BITMAP_RGBA8888);
    if (!cgf.bmp) return 0;
    px = (unsigned *)bitmap_lock_buffer_for_write(cgf.bmp);
    if (!px || bitmap_get_line_length(cgf.bmp) != (unsigned)n * 4) {
        if (px) bitmap_unlock_buffer(cgf.bmp);
        bitmap_destroy(cgf.bmp), cgf.bmp = (void *)0;
        return 0;
    }
    if (k) m1_corner_fill(tab, (unsigned)k);
    for (j = 0; j < n; ++j) {
        const unsigned char *row = p + (sy + j * side / n) * pitch;
        int cy = j < k ? j : j >= n - k ? n - 1 - j : -1;
        for (i = 0; i < n; ++i) {
            const unsigned char *c = row + (sx + i * side / n) * 4; /* r, g, b, a */
            int cx = i < k ? i : i >= n - k ? n - 1 - i : -1;
            unsigned a = opaque ? 255u : c[3];
            if (cx >= 0 && cy >= 0 && 255u - tab[cy * k + cx] < a) a = 255u - tab[cy * k + cx];
            px[j * n + i] = (unsigned)c[0] | (unsigned)c[1] << 8 | (unsigned)c[2] << 16 | a << 24;
        }
    }
    bitmap_unlock_buffer(cgf.bmp);
    cgf.s = n, cgf.dx = x, cgf.dy = y, cgf.hy = y, cgf.dr = r;
    return 1;
}

void cg_fly(void *bmp, int sx, int sy, int side, int round) {
    const unsigned char *p;
    int pitch, bw, bh, ok;
    if (!cg.on || cg.back || !bmp || side <= 0 || cg.r[2] != cg.r[3])
        return; /* (a card cut by the window's edge: the grow as before) */
    bw = I(bmp, 0), bh = I(bmp, 4);
    if (*(unsigned short *)((char *)bmp + BITMAP_FORMAT) != BITMAP_RGBA8888 || sx < 0 || sy < 0 || sx + side > bw ||
        sy + side > bh)
        return;
    pitch = (int)bitmap_get_line_length(bmp);
    if (pitch < bw * 4) return;
    p = (const unsigned char *)bitmap_lock_buffer_for_read(bmp);
    if (!p) return;
    ok = cgf_copy(p, pitch, sx, sy, side, AH_ART, AH_ART_X, AH_ART_Y, AH_CORNER,
                  *(unsigned short *)((char *)bmp + BITMAP_FLAGS) & 1); /* (Cover Flow's frame is OPAQUE)*/
    bitmap_unlock_buffer(bmp);
    if (ok) cgf.on = 1, cgf.round = round * cg.r[2] / side;
}

/* cg_fly for a card whose picture is not decoded yet: the cover file url (decoded now by win's image loader at the header's size); round: the card's corners at its size. */
void cg_fly_url(void *win, const char *url, int round) {
    unsigned *tmp;
    int ok = 0;
    if (!cg.on || cg.back || !win || !url || cg.r[2] != cg.r[3]) return;
    tmp = (unsigned *)calloc(AH_ART * AH_ART, 4);
    if (tmp && cc_decode(win, url, 1, AH_ART, 1, tmp))
        ok = cgf_copy((const unsigned char *)tmp, AH_ART * 4, 0, 0, AH_ART, AH_ART, AH_ART_X, AH_ART_Y, AH_CORNER, 1);
    if (tmp) free(tmp);
    if (ok) cgf.on = 1, cgf.round = round;
}

int cg_fly_file(void *card, const int *rect, unsigned rgb, int (*open)(void), void *win, const char *url, int round,
                const int *to) {
    unsigned *tmp;
    int ok = 0;
    if (!url || !win || !to || to[2] <= 0 || to[2] > SCREEN_W) return 0;
    cgf.small = 1;
    ok = cg_grow(card, rect, rgb, open);
    cgf.small = 0;
    if (!ok) return 0;
    ok = 0;
    if (cg.r[2] == cg.r[3]) {
        tmp = (unsigned *)calloc((unsigned)(to[2] * to[2]), 4);
        if (tmp && cc_decode(win, url, 1, (unsigned)to[2], 1, tmp))
            ok = cgf_copy((const unsigned char *)tmp, to[2] * 4, 0, 0, to[2], to[2], to[0], to[1], to[3], 1);
        if (tmp) free(tmp);
    }
    if (!ok) { /* (no picture: no grow either, the page opens as before; the timer ends at its next tick) */
        cg.on = 0, cg.src = (void *)0;
        cgf_free();
        return 0;
    }
    cgf.on = 1, cgf.round = round;
    return 1;
}

int cg_flown(void) { return cgf.on; }

/* The flight's page is an album page of tone (0x..BBGGRR as pal_tone gives it, 0 unknown: the colour and the dim as before): its own background fades in behind the cover, and the
 * status bar, when no page holds it, eases to the page's first row with it. */
void cg_fly_page(unsigned tone) {
    int y;
    if (!cgf.on || cg.back || !tone) return;
    for (y = 0; y < CG_ROWS; ++y) cgf.rows[y] = m1_shade(tone, (unsigned)y, AH_TINT_A_TOP, AH_TINT_A_BOT, AH_TINT_ROWS);
    cgf.pagebg = 1;
    cgf.barfree = !m1_bar_owned();
    if (cg.src && cgf.barfree && m1_bar_tint(cg.src, cgf.rows[0])) cgf.bar = 1;
}

void cg_fly_head(int y) { cgf.hy = y; }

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

/* The page's first frame on the screen: a cascade whose page took long to build (its list read, its pictures) starts now, so it is seen from its first item. */
static int cg_on_page_paint(void *ctx, void *e) {
    (void)e;
    if (ctx != cg.page || cg.cpainted || !cg.casc) return RET_OK;
    cg.cpainted = 1;
    if ((int)(time_now_ms() - cg.tc) > CG_LATE_MS) {
        cg.tc = time_now_ms();
        if (cg.tick) cg.tick(); /* (the header's widgets back to their first frame for the next paint) */
    }
    return RET_OK;
}

void cg_opened(void *page, void (*tick)(void)) {
    if (!cg.opening || !page) return;
    if (cg_pbound != page && widget_on(page, EVT_DESTROY, cg_on_page_destroy, page) &&
        widget_on(page, EVT_AFTER_PAINT, cg_on_page_paint, page))
        cg_pbound = page;
    if (cg_pbound != page) return; /* (nothing would clear it: Back slides) */
    cg.page = page, cg.tick = tick, cg.ltick = tick, cg.tc = time_now_ms(), cg.cpainted = 0;
    if (!tick) return; /* (a page without the cascade: only its Back goes into the card) */
    cg.casc = widget_add_timer(page, cg_on_page_tick, M1_FADE_MS) != 0;
    if (!cg.casc) cg.tick = (void (*)(void))0;
}

/* Item k of the page's content (k < 0: one that starts off the screen, at once): its opacity and its rise in px. */
unsigned cg_alpha(int k, int *dy) {
    int t;
    unsigned e, a = 255;
    if (dy) *dy = 0;
    if (cg.casc && k >= 0) {
        if (!cg.cpainted) { /* (before the page's first frame: nothing of the content yet, each item at its full rise) */
            if (dy) *dy = k ? HCA_RISE_PX : CG_HEAD_RISE_PX;
            return 0;
        }
        t = (int)(time_now_ms() - cg.tc) - HCA_STEP_MS * k;
        e = cg_ease(t, HCA_ROW_MS);
        if (dy) *dy = (int)((256 - e) * (k ? HCA_RISE_PX : CG_HEAD_RISE_PX) / 256);
        a = e * 255 / 256;
    }
    if (cg.leave) { /* Back: every item fades out over CG_LEAVE_MS (eased out), where it is */
        t = (int)(time_now_ms() - cg.lt0);
        a = a * (256 - cg_ease(t < 0 ? 0 : t, CG_LEAVE_MS)) / 256;
    }
    return a;
}

/* Back of a page whose background the flight drew: the status bar keeps the page's first row while that background fades out (the source owns it; cgf_free gives it back black). */
static void cg_bar_keep(void *src) {
    if (cgf.pagebg && cgf.barfree && !cgf.bar && m1_bar_tint(src, cgf.rows[0])) cgf.bar = 1;
}

/* The content's fade out (a widget timer of the source window, never of the page's: the page is closed from it): the page's tick and a repaint each frame, then the page closes
 * with no slide and the cover flies home. */
static int cg_on_leave_tick(const void *timer) {
    void *win = *(void *const *)((const char *)timer + TIMER_CTX), *page = cg.leave;
    int dt;
    if (win != cg.src || !page) return RET_REMOVE;
    dt = (int)(time_now_ms() - cg.lt0);
    if (dt >= 0 && dt < CG_LEAVE_MS) {
        if (cg.ltick) cg.ltick();
        widget_invalidate_force(page, (void *)0);
        return RET_REPEAT;
    }
    cg.leave = (void *)0, cg.page = (void *)0, cg.casc = 0, cg.tick = cg.ltick = (void (*)(void))0;
    cg_bar_keep(win);
    widget_set_prop_str(page, "close_anim_hint", "");
    window_close(page);
    if (!cg_run(win, 1)) cgf_free(), cg.src = (void *)0;
    return RET_REMOVE;
}

int cg_back(void *page) {
    void *wm = window_manager(), *src = cg.src;
    if (page && page == cg.gone) return 1; /* (already going back) */
    if (eb_closing(page))
        return 0; /* it followed a Left-edge Back to the edge: no shrink into the card, it closes with no slide (patch/edgeback.c) */
    if (!page || page != cg.page || !src || cg.on || cg.leave || m1_sliding() || !wm ||
        window_manager_get_prev_window(wm) != src)
        return 0;
    if (cg.still && !cg.still()) { /* the card under the page is not the one it grew from any more: the slide */
        cg.page = (void *)0, cg.src = (void *)0, cg.still = (int (*)(void))0;
        return 0;
    }
    if (cgf.on && cg.ltick &&
        m1_screen_lit()) { /* a flown page with a cascade: its content fades out first, then it closes and the cover flies home */
        if (!widget_add_timer(src, cg_on_leave_tick, M1_FADE_MS)) return 0;
        cg.leave = page, cg.lt0 = time_now_ms(), cg.gone = page;
        widget_set_sensitive(page, 0); /* (nothing on it is tapped while it goes) */
        return 1;
    }
    if (!cg_run(src, 1)) return 0;
    cg.page = (void *)0, cg.casc = 0, cg.tick = cg.ltick = (void (*)(void))0, cg.gone = page;
    cg_bar_keep(src);
    widget_set_prop_str(page, "close_anim_hint", "");
    window_close(page);
    return 1;
}
