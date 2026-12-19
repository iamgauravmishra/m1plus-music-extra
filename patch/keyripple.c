/* Key ripples: a press of a side key (previous, play/pause, next) sends a soft ring in from the screen's edge level with that key, and a step of the volume wheel one from the other edge that drifts the
 * way the wheel turned (docs/modules/keyripple.md).
 *
 * Copyright (c) 2026 Xin. MIT licence (see LICENSE).
 *
 * Only while the screen is lit, and never under the kill switch or the bad-boot note (home_off). Each edge has its own view, made on the top main window when it is also the top window (a dialog or a
 * popup in front holds the page under its snapshot: no ripple), the last child (over the page), insensitive (touches pass to the page under it) and painted in its own EVT_BEFORE_PAINT; it covers
 * only the band its ripples can reach, so a frame repaints that band of the page and no more. A ring grows from the edge over KR_MS (eased out), its disc faintly filled, both fading as it goes, in the
 * accent (pal_fill; Neutral's is the light fill). Up to KR_N rings at once per edge; one frame timer per view while any runs; no timer: no ripple. The views go with their window (EVT_DESTROY), and a
 * press over another window moves them. Under Screen Rotation (ROTATEMODE 1, 180 degrees) the keys are on the other edge, upside down: the geometry is mirrored. Positions are KR_* in offsets.inc. */
#include "offsets.inc"
#include "stock.h"
#include "common.h"
#include "home.h"
#include "entries.h"
#include "palette.h"

#define KR_N 3

struct kr_ring {
    unsigned t0; /* 0: none */
    int y, drift; /* the centre's screen y at the start and its travel (px, eased with the ring) */
};

static struct {
    void *win, *view;
    unsigned anim;
    int right; /* the screen edge it grows from (after the rotation): 0 left, 1 right */
    int top, h; /* the band's screen y and height */
    struct kr_ring r[KR_N];
    int next;
} kr[2] __attribute__((section(".scratch")));

static int kr_rotated(void) { return *(volatile int *)ROTATEMODE == 1; }

static unsigned kr_isqrt(unsigned v) {
    unsigned r = 0, b = 1u << 14;
    while (b) {
        if ((r + b) * (r + b) <= v) r += b;
        b >>= 1;
    }
    return r;
}

static int kr_gone(void *ctx, void *e) {
    int i;
    (void)e;
    for (i = 0; i < 2; i++)
        if (kr[i].view == ctx) memset(&kr[i], 0, sizeof kr[i]);
    return RET_OK;
}

/* The ring colour at alpha a: the accent's fill, as the volume strip's bar; on the Tinted background (an accent washes the page) lifted KR_TINT_LIFT % toward white, so the ring stands
 * off a page of its own hue. */
static int kr_tinted(void) { return pal_bg_mode() == 1 && pal_accent(); }
static unsigned kr_color(int a) {
    unsigned c = pal_fill(), r = c & 0xff, g = (c >> 8) & 0xff, b = (c >> 16) & 0xff;
    if (kr_tinted())
        r += (255 - r) * KR_TINT_LIFT / 100, g += (255 - g) * KR_TINT_LIFT / 100, b += (255 - b) * KR_TINT_LIFT / 100;
    return r | g << 8 | b << 16 | (unsigned)(a < 0 ? 0 : a > 255 ? 255 : a) << 24;
}

/* One ring in view coordinates (the edge at x 0 or w): its band of rows KR_STEP tall, the disc at a quarter of the ring's alpha. */
static void kr_ring_paint(void *canvas, int w, int right, int cy, int rad, int a) {
    int dy, ri = rad - KR_RING, ow, iw;
    if (rad <= 0 || a <= 0) return;
    for (dy = -rad; dy < rad; dy += KR_STEP) {
        int m = dy + KR_STEP / 2, y = cy + dy;
        if (m * m >= rad * rad) continue;
        ow = (int)kr_isqrt((unsigned)(rad * rad - m * m));
        iw = ri > 0 && m * m < ri * ri ? (int)kr_isqrt((unsigned)(ri * ri - m * m)) : 0;
        if (ow > w) ow = w;
        if (iw > ow) iw = ow;
        if (iw > 0) {
            canvas_set_fill_color(canvas, kr_color(a / 4));
            canvas_fill_rect(canvas, right ? w - iw : 0, y, iw, KR_STEP);
        }
        canvas_set_fill_color(canvas, kr_color(a));
        canvas_fill_rect(canvas, right ? w - ow : iw, y, ow - iw, KR_STEP);
    }
}

static int kr_paint(void *ctx, void *e) {
    void *canvas = e ? *(void **)((char *)e + EVENT_PAINT_CANVAS) : (void *)0;
    unsigned now = time_now_ms();
    int i, k;
    if (!canvas) return RET_OK;
    for (k = 0; k < 2 && kr[k].view != ctx; k++) {
    }
    if (k == 2) return RET_OK;
    for (i = 0; i < KR_N; i++) {
        struct kr_ring *r = &kr[k].r[i];
        unsigned dt = now - r->t0, ez;
        if (!r->t0 || (int)dt >= KR_MS) continue;
        ez = m1_ease((int)dt < 0 ? 0 : dt, KR_MS);
        kr_ring_paint(canvas, KR_W, kr[k].right, r->y + r->drift * (int)ez / 256 - kr[k].top, KR_R * (int)ez / 256,
                      (kr_tinted() ? KR_TINT_ALPHA : KR_ALPHA) * (256 - (int)ez) / 256);
    }
    return RET_OK;
}

static int kr_anim(const void *timer) {
    void *v = *(void *const *)((const char *)timer + TIMER_CTX);
    unsigned now = time_now_ms();
    int i, k, more = 0;
    for (k = 0; k < 2 && kr[k].view != v; k++) {
    }
    if (k == 2) return RET_REMOVE;
    for (i = 0; i < KR_N; i++) {
        if (!kr[k].r[i].t0) continue;
        if ((int)(now - kr[k].r[i].t0) >= KR_MS)
            kr[k].r[i].t0 = 0;
        else
            more = 1;
    }
    widget_invalidate_force(v, (void *)0);
    if (more) return RET_REPEAT;
    kr[k].anim = 0;
    widget_set_visible(v, 0, 0); /* (hidden, it paints nothing) */
    return RET_REMOVE;
}

/* Edge k's view on win, placed over the band [top, top + h) of the screen at its edge; 0 when it cannot be made. */
static void *kr_view(int k, void *win, int right, int top, int h) {
    unsigned n;
    void *v = kr[k].view;
    int wx = *(int *)((char *)win + W_X), wy = *(int *)((char *)win + W_Y);
    if (v && kr[k].win != win) {
        kr_gone(v, (void *)0); /* (state first, whatever the destroy does) */
        widget_destroy(v);
        v = (void *)0;
    }
    if (!v) {
        v = view_create(win, 0, 0, KR_W, h);
        if (!v) return (void *)0;
        if (!widget_on(v, EVT_DESTROY, (void *)kr_gone, v) || !widget_on(v, EVT_BEFORE_PAINT, (void *)kr_paint, v)) {
            widget_destroy(v);
            return (void *)0;
        }
        memset(&kr[k], 0, sizeof kr[k]);
        kr[k].win = win, kr[k].view = v;
        widget_set_name(v, k ? "pod_kripple1" : "pod_kripple0");
        widget_set_sensitive(v, 0);
    }
    if (kr[k].right != right || kr[k].top != top || kr[k].h != h)
        memset(kr[k].r, 0, sizeof kr[k].r); /* (the rotation changed: the rings in flight are dropped) */
    kr[k].right = right, kr[k].top = top, kr[k].h = h;
    widget_move(v, (right ? SCREEN_W - KR_W : 0) - wx, top - wy);
    widget_resize(v, KR_W, h);
    n = widget_count_children(win);
    if (n > 1 && widget_get_child(win, n - 1) != v) widget_restack(v, n - 1);
    return v;
}

/* A ring from edge k (0 the keys', 1 the wheel's) at screen y (before the rotation), drifting drift px; the band covers [lo, hi) of the screen (before the rotation). */
static void kr_start(int k, int y, int drift, int lo, int hi) {
    void *wm = window_manager(), *win, *v;
    int rot = kr_rotated(), right = k ^ rot, i;
    if (!m1_screen_lit() || home_off() || !wm) return;
    win = window_manager_get_top_main_window(wm);
    if (!win || window_manager_get_top_window(wm) != win || m1_sliding()) return;
    if (lo < 0) lo = 0; /* (the band stays on the screen: a ring near an end is cut there) */
    if (hi > SCREEN_H) hi = SCREEN_H;
    if (rot) { /* 180 degrees: y and the drift flip, the band with them */
        int t = lo;
        y = SCREEN_H - y, drift = -drift, lo = SCREEN_H - hi, hi = SCREEN_H - t;
    }
    v = kr_view(k, win, right, lo, hi - lo);
    if (!v) return;
    i = kr[k].next;
    kr[k].next = (i + 1) % KR_N;
    kr[k].r[i].t0 = time_now_ms() | 1;
    kr[k].r[i].y = y, kr[k].r[i].drift = drift;
    widget_set_visible(v, 1, 0);
    if (!kr[k].anim) kr[k].anim = widget_add_timer(v, kr_anim, M1_FADE_MS);
    if (!kr[k].anim) { /* no timer: no ripple */
        memset(kr[k].r, 0, sizeof kr[k].r);
        widget_set_visible(v, 0, 0);
        return;
    }
    widget_invalidate_force(v, (void *)0);
}

/* A side key pressed (its code as the event carries it; swapped is 1 when Swap Prev / Next mapped it, so the physical key is the other). */
void kr_key(int key, int swapped) {
    int y, lo, hi;
    if (swapped && (key == KEY_PREV || key == KEY_NEXT)) key ^= KEY_PREV ^ KEY_NEXT;
    y = key == KEY_PREV ? KR_Y_PREV : key == KEY_NEXT ? KR_Y_NEXT : key == KEY_PLAY_PAUSE ? KR_Y_PLAY : -1;
    if (y < 0) return;
    lo = KR_Y_PREV < KR_Y_NEXT ? KR_Y_PREV : KR_Y_NEXT, hi = KR_Y_PREV < KR_Y_NEXT ? KR_Y_NEXT : KR_Y_PREV;
    lo = KR_Y_PLAY < lo ? KR_Y_PLAY : lo, hi = KR_Y_PLAY > hi ? KR_Y_PLAY : hi;
    kr_start(0, y, 0, lo - KR_R, hi + KR_R);
}

/* A step of the volume wheel: up 1 drifts the ring up, else down. */
void kr_wheel(int up) {
    kr_start(1, KR_Y_WHEEL, up ? -KR_DRIFT : KR_DRIFT, KR_Y_WHEEL - KR_R - KR_DRIFT, KR_Y_WHEEL + KR_R + KR_DRIFT);
}
