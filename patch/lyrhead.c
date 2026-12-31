/* The lyrics page's head: the cover small at the top left with the title and the artist beside it, and the big cover shrinking into it as the page is swiped to the lyrics
 * (docs/modules/lyrics.md "Head").
 *
 * Copyright (c) 2026 Xin. MIT licence (see LICENSE).
 * After upstream M1+ Music 1.14's lyrics side (patch/lvgl/lvnow.c: the cover between its place and a small one beside the title and the artist, as far as the swipe has gone; MIT, imfing);
 * the code is ours, on stock's slide view.
 *
 * No gesture of its own: the swipe is the slide view's page swipe, as it always was (its drag, its settle to the nearer page, the close drag, the left-edge Back and the lyrics' scroll lock
 * all stay as they are). Each paint of the slide view reads how far it has moved (its page and its "xoffset") and, between the cover page and the lyrics page, skips the cover widget and its
 * shadow for that paint and draws the cover's kept picture (np_cover_pic: the cover as last painted whole) from the cover's place to the head's, through the canvas. The head's own small
 * cover is a resident LH_ART px picture (mb_art), drawn once the lyrics page is in place. Without a kept picture (none yet, a turn running) the page slides as before.
 */
#include "offsets.inc"
#include "stock.h"
#include "common.h"
#include "entries.h"
#include "lyrics.h"
#include "minibar.h"

_Static_assert(LH_CUT == LH_Y + LH_ART + LH_GAP - LY_BOX_Y, "LH_CUT");

#define LH_PAGE (NP_ART_PAGE + 1) /* the lyrics page */
#define LH_BOX 7 /* the most kept pixels a side one drawn pixel covers (NP_ART / LH_ART, rounded up, + 1) */
_Static_assert(LH_BOX *LH_ART >= NP_ART + LH_ART && LH_BOX * LH_BOX * 255 < 65536, "LH_BOX");

enum { LH_COVER, LH_TITLE, LH_ARTIST, LH_N };
static const char *const lh_names[LH_N] = {"np_lh_art", "np_lh_title", "np_lh_artist"};

static struct {
    void *win, *sv, *art, *shadow, *w[LH_N];
    mb_art_t a; /* the small cover */
    int on; /* the head shown (not while spoken audio puts its notes in the lyrics slot) */
    int moving; /* this paint of the slide view draws the cover on its way */
    unsigned char aop, sop; /* the cover's and the shadow's opacity, put back after the paint */
    void *
        fb; /* the moving cover at the size it is drawn (lh_frame): the kept picture's side square, its top left used */
    int fs, fr; /* fb's side; the radius ft holds */
    unsigned char
        ft[NP_KEEP_R_MAX * NP_KEEP_R_MAX]; /* the corner coverage outside the arc at radius fr (m1_corner_fill) */
} lh __attribute__((section(".scratch")));

/* How far the slide view has gone from the cover page to the lyrics page, 0..256 (0 at the cover page and every page left of it, 256 at the lyrics page and right of it). The drag's
 * offset is the finger's x less where it went down: negative towards the next page. */
static int lh_progress(void) {
    int v = widget_get_prop_int(lh.sv, "value", NP_ART_PAGE), xo = widget_get_prop_int(lh.sv, "xoffset", 0),
        w = I(lh.sv, W_W), p;
    if (w <= 0) return v >= LH_PAGE ? 256 : 0;
    if (v == NP_ART_PAGE)
        p = xo < 0 ? -xo * 256 / w : 0;
    else if (v == LH_PAGE)
        p = xo > 0 ? 256 - xo * 256 / w : 256;
    else
        p = v < NP_ART_PAGE ? 0 : 256;
    return p < 0 ? 0 : p > 256 ? 256 : p;
}

static int lh_mix(int a, int b, int e) { return a + ((b - a) * e + (b > a ? 128 : -128)) / 256; }

/* The cover's and the shadow's opacity back as they were before the paint that took them off. */
/* The kept picture pic at d px a side, as far as the swipe has gone (p of 256), in lh.fb's top left: each pixel the mean of the kept pixels it covers, the corners cut at the radius going
 * evenly from the kept picture's to LH_ART_R, and the covers' faint inside edge (m1_cover_edge_at) coming in with p, so the way ends as the head's own picture (mb_art: LH_ART_R corners, the
 * edge) and starts as the big cover (its radius, no edge). Done in the paint, about the kept picture's pixel count of reads a frame; 0 when it cannot be made. */
static void *lh_frame(void *pic, int d, int p) {
    const unsigned *src;
    unsigned *dst;
    int s = I(pic, 0), r, x, y, k, i, j;
    short bx[NP_ART + 1];
    unsigned inv[LH_BOX * LH_BOX + 1]; /* 65536 / n, rounded up: a mean as a multiply (exact for n x 255 < 65536) */
    if (d < 2 || d > s || s > LH_BOX * d || s > NP_ART || I(pic, 4) != s ||
        bitmap_get_line_length(pic) != (unsigned)s * 4 ||
        *(unsigned short *)((char *)pic + BITMAP_FORMAT) != BITMAP_RGBA8888)
        return (void *)0;
    if (lh.fb && lh.fs != s) bitmap_destroy(lh.fb), lh.fb = (void *)0;
    if (!lh.fb && !(lh.fb = bitmap_create_ex(s, s, s * 4, BITMAP_RGBA8888))) return (void *)0;
    lh.fs = s;
    r = lh_mix(np_cover_pic_r(), LH_ART_R, p);
    if (r > NP_KEEP_R_MAX) r = NP_KEEP_R_MAX;
    if (r * 2 > d) r = d / 2;
    if (r != lh.fr) m1_corner_fill(lh.ft, (unsigned)r), lh.fr = r;
    src = (const unsigned *)bitmap_lock_buffer_for_read(pic);
    dst = src ? (unsigned *)bitmap_lock_buffer_for_write(lh.fb) : (unsigned *)0;
    if (!dst) {
        if (src) bitmap_unlock_buffer(pic);
        return (void *)0;
    }
    for (x = 0; x <= d; ++x) bx[x] = (short)(x * s / d);
    for (i = 1; i <= LH_BOX * LH_BOX; ++i) inv[i] = (65535u + (unsigned)i) / (unsigned)i;
    for (y = 0; y < d; ++y)
        for (x = 0; x < d; ++x) {
            unsigned sr = 0, sg = 0, sb = 0, sa = 0, n;
            for (j = bx[y]; j < bx[y + 1]; ++j)
                for (i = bx[x]; i < bx[x + 1]; ++i) {
                    unsigned c = src[j * s + i];
                    sr += c & 255, sg += c >> 8 & 255, sb += c >> 16 & 255, sa += c >> 24;
                }
            n = inv[(bx[y + 1] - bx[y]) * (bx[x + 1] - bx[x])];
            dst[y * s + x] = (sr * n >> 16) | (sg * n >> 16) << 8 | (sb * n >> 16) << 16 | (sa * n >> 16) << 24;
        }
    bitmap_unlock_buffer(pic);
    m1_cover_edge_at(dst, (unsigned)d, (unsigned)s, (unsigned)r, (unsigned)(M1_EDGE_A * p / 256));
    for (k = 0; k < 4; ++k)
        for (y = 0; y < r; ++y)
            for (x = 0; x < r; ++x) {
                unsigned *q = dst + (k & 2 ? d - 1 - y : y) * s + (k & 1 ? d - 1 - x : x), a = *q >> 24,
                         c = 255u - lh.ft[y * r + x];
                *q = (*q & 0xffffffu) | (c < a ? c : a) << 24;
            }
    bitmap_unlock_buffer(lh.fb);
    return lh.fb;
}

/* The moving cover at (x, y), d px a side, as far as the swipe has gone (p): 1 when drawn. */
static int lh_draw(void *canvas, void *pic, int x, int y, int d, int p) {
    int src[4], dst[4];
    void *b = lh_frame(pic, d, p);
    if (!b) return 0;
    src[0] = src[1] = 0, src[2] = src[3] = d;
    dst[0] = x, dst[1] = y, dst[2] = dst[3] = d; /* (at its size: no scaling in the canvas) */
    canvas_draw_image(canvas, b, src, dst);
    return 1;
}

static void lh_put_back(void) {
    if (!lh.moving) return;
    lh.moving = 0;
    B(lh.art, WIDGET_OPACITY) = lh.aop;
    if (lh.shadow) B(lh.shadow, WIDGET_OPACITY) = lh.sop;
}

/* The slide view's EVT_BEFORE_PAINT: on the way, the cover and its shadow are skipped for this paint (an opacity under 9 is not painted, widget_paint @0x671e58). A paint whose
 * after-paint never came (none is known: the two are one function's) cannot leave them hidden: they are put back first. */
static int lh_on_before(void *ctx, void *e) {
    int p;
    (void)ctx, (void)e;
    lh_put_back();
    if (!lh.on || !lh.art) return RET_OK;
    p = lh_progress();
    if (p <= 0 || p >= 256 || !np_cover_pic()) return RET_OK;
    lh.moving = p;
    lh.aop = B(lh.art, WIDGET_OPACITY), B(lh.art, WIDGET_OPACITY) = 0;
    if (lh.shadow) lh.sop = B(lh.shadow, WIDGET_OPACITY), B(lh.shadow, WIDGET_OPACITY) = 0;
    return RET_OK;
}

/* The slide view's EVT_AFTER_PAINT: the opacities back, and the kept picture drawn between the cover's place (the widget's, on the cover page) and the head's, in the slide view's own
 * coordinates (the pages sit at its origin), over the pages. */
static int lh_on_after(void *ctx, void *e) {
    void *canvas = e ? *(void **)((char *)e + EVENT_PAINT_CANVAS) : (void *)0, *pic;
    int p = lh.moving, s;
    (void)ctx;
    if (!p) return RET_OK;
    lh_put_back();
    pic = np_cover_pic();
    s = I(lh.art, W_W);
    if (!canvas || !pic || s < LH_ART || I(pic, 0) != s) return RET_OK;
    lh_draw(canvas, pic, lh_mix(I(lh.art, W_X), LH_X, p), lh_mix(I(lh.art, W_Y), LH_Y, p), lh_mix(s, LH_ART, p),
            p); /* (canvas_draw_image adds the canvas' origin, the slide view's) */
    return RET_OK;
}

/* The small cover's EVT_AFTER_PAINT (its view is clear): the picture, unless the big one is on its way into it. A track without a picture of its own (stock's placeholder on the
 * cover page) gets the kept picture scaled down, so the head shows what the big cover shrank into. */
static int lh_on_cover(void *ctx, void *e) {
    void *canvas = e ? *(void **)((char *)e + EVENT_PAINT_CANVAS) : (void *)0, *pic;
    (void)ctx;
    if (!canvas || !lh.win || lh.moving) return RET_OK;
    if (lh.a.bmp) {
        mb_art_paint_at(&lh.a, canvas, 0, 0);
        return RET_OK;
    }
    pic = np_cover_pic();
    if (!pic || I(pic, 0) < LH_ART) return RET_OK;
    lh_draw(canvas, pic, 0, 0, LH_ART, 256); /* (the view's own coordinates; the way's end) */
    return RET_OK;
}

static void lh_show(int on) {
    int i;
    lh.on = on;
    for (i = 0; i < LH_N; ++i) widget_set_visible(lh.w[i], on, 0); /* (insensitive in the asset) */
}

void lh_start(void *win, void *art, void *shadow, void *sv) {
    int i;
    lh_stop(); /* (an earlier page's picture) */
    if (!win || !art || !sv) return;
    for (i = 0; i < LH_N; ++i)
        if (!(lh.w[i] = widget_lookup(win, lh_names[i], 1))) return; /* an asset without the head: the page as before */
    if (ly_view_top(LH_CUT) < 0) return; /* the stock list (no engine): it keeps its place, no head */
    mb_art_size(&lh.a, LH_ART, LH_ART_R);
    widget_on(lh.w[LH_COVER], EVT_AFTER_PAINT, lh_on_cover, (void *)0);
    if (widget_on(sv, EVT_AFTER_PAINT, lh_on_after,
                  (void *)0)) /* the after first: a refused bind never leaves the cover skipped */
        widget_on(sv, EVT_BEFORE_PAINT, lh_on_before, (void *)0);
    lh.win = win, lh.sv = sv, lh.art = art, lh.shadow = shadow;
    lh_show(1);
}

void lh_stop(void) {
    if (lh.win) mb_art_free(&lh.a);
    if (lh.fb) bitmap_destroy(lh.fb);
    memset(&lh, 0, sizeof lh);
}

void lh_header(void *t, const char *title, const char *artist, int changed, int spoken) {
    if (!lh.win) return;
    widget_set_text_utf8(lh.w[LH_TITLE], title ? title : "");
    widget_set_text_utf8(lh.w[LH_ARTIST], artist ? artist : "");
    if (changed || !lh.a.bmp) {
        if (t)
            mb_art_cover(&lh.a, lh.win, t, 1);
        else
            mb_art_free(&lh.a);
    }
    if ((spoken == 0) != lh.on) lh_show(spoken == 0);
    widget_invalidate_force(lh.w[LH_COVER], (void *)0);
}

void lh_settle(void *t) {
    if (lh.win && lh.a.settle > 0 && mb_art_settle(&lh.a, lh.win, t))
        widget_invalidate_force(lh.w[LH_COVER], (void *)0);
}
