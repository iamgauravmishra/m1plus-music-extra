/* Key effects: a press of a side key (previous, play/pause, next) slides a small dark tab out of the screen's edge level with that key, showing what the press does (the Symbol tab), and the
 * volume wheel's steps roll a column of notches at the other edge, one notch a step (docs/modules/keyripple.md).
 *
 * Copyright (c) 2026 Xin. MIT licence (see LICENSE).
 *
 * Only while the screen is lit, and never under the kill switch or the bad-boot note (home_off). Each edge has its own view, made on the top main window when it is also the top window (a dialog or a
 * popup in front holds the page under its snapshot: nothing), and not on a page drawn turned a quarter (the cassette, the VU page's landscape view, Cover Flow in landscape: held sideways,
 * an upright symbol would show on its side), the last child (over the page), insensitive (touches pass to the page under it) and painted in its own EVT_BEFORE_PAINT; it is only as big
 * as its effect (the tab, KR_TAB_W x KR_TAB_H, moved to the key pressed; the notches, KR_NOTCH_W x KR_NOTCH_H at the wheel), so a frame repaints that spot of the page and no more. One tab: a press
 * while it shows keeps it out and changes its symbol in place (another key moves it there). Shapes are drawn as rows with a partly covered pixel at each end (no vector canvas). One frame timer per
 * view while its effect runs; no timer: nothing. The views go with their window (EVT_DESTROY), and a press over another window moves them. Under Screen Rotation (ROTATEMODE 1, 180 degrees) the keys
 * are on the other edge, upside down: the places are mirrored (the symbols stay upright, and show the action stock's rotation swap gives the key). Sizes are KR_* in offsets.inc. */
#include "offsets.inc"
#include "stock.h"
#include "common.h"
#include "home.h"
#include "entries.h"
#include "palette.h"

#define KR_SYM_PLAY 0
#define KR_SYM_PAUSE 1
#define KR_SYM_PREV 2
#define KR_SYM_NEXT 3

static struct {
    void *win, *view;
    unsigned anim;
    int right; /* the screen edge it is at (after the rotation): 0 left, 1 right */
    int top, w, h; /* the view's screen y and size */
    unsigned t0; /* the tab: its show's start (| 1), 0 none; the notches: the turn's first step */
    int sym; /* the tab's symbol (KR_SYM_*) */
    unsigned last, prev; /* the notches: the last step's time, the last frame's */
    int roll, to; /* the notches: where the column is, where its steps take it (1/256 of a notch) */
} kr[2] __attribute__((section(".scratch")));

static int kr_rotated(void) { return *(volatile int *)ROTATEMODE == 1; }

static int kr_gone(void *ctx, void *e) {
    int i;
    (void)e;
    for (i = 0; i < 2; i++)
        if (kr[i].view == ctx) memset(&kr[i], 0, sizeof kr[i]);
    return RET_OK;
}

/* ---- Drawing: rows in view coordinates, with x measured from the edge the view is at (u: 1/256 px). ---- */

/* c (a color_t word, its own alpha) at a / 256 of that alpha. */
static unsigned kr_alpha(unsigned c, unsigned a) {
    return (c & 0xffffffu) | ((c >> 24) * (a > 256 ? 256 : a) / 256) << 24;
}

static void kr_px(void *canvas, int k, int x, int y, int w, unsigned c) {
    if (w <= 0 || !(c >> 24)) return;
    if (x < 0) w += x, x = 0;
    if (x + w > kr[k].w) w = kr[k].w - x;
    if (w <= 0 || y < 0 || y >= kr[k].h) return;
    canvas_set_fill_color(canvas, c);
    canvas_fill_rect(canvas, kr[k].right ? kr[k].w - x - w : x, y, w, 1);
}

/* Row y from u0 to u1 (from the edge, 1/256 px) in c, its alpha at cov / 256 (a row partly covered); the end pixels at the part they cover. */
static void kr_span(void *canvas, int k, int y, int u0, int u1, unsigned c, unsigned cov) {
    int a = u0 >> 8, b = u1 >> 8;
    if (u1 <= u0 || !cov) return;
    c = kr_alpha(c, cov);
    if (a == b) {
        kr_px(canvas, k, a, y, 1, kr_alpha(c, (unsigned)(u1 - u0)));
        return;
    }
    if (u0 & 255) kr_px(canvas, k, a, y, 1, kr_alpha(c, 256u - (unsigned)(u0 & 255))), ++a;
    kr_px(canvas, k, a, y, b - a, c);
    if (u1 & 255) kr_px(canvas, k, b, y, 1, kr_alpha(c, (unsigned)(u1 & 255)));
}

/* A rounded rectangle from u (the edge's side, 1/256 px) w px long, rows y .. y + h - 1, corner radius r: each row's span cut by the corner's circle at the row's middle. */
static void kr_rrect(void *canvas, int k, int u, int y, int w, int h, int r, unsigned c) {
    int i;
    for (i = 0; i < h; ++i) {
        int d = 0, m = 2 * i + 1 < h ? r - i : i - (h - r - 1); /* rows into the corner zone */
        if (m > 0) { /* the circle's inset at the row's middle: r - sqrt(r^2 - (m - 0.5)^2), in 1/256 px */
            int dy2 = (2 * m - 1) * (2 * m - 1);
            d = r * 256 - (int)(m1_isqrt((unsigned)(4 * r * r - dy2) << 14));
        }
        kr_span(canvas, k, y + i, u + d, u + w * 256 - d, c, 256);
    }
}

/* A triangle 18 px tall centred on row cy, its upright side at u (1/256 px), its point l px the way dir (1 away from the edge, -1 toward it). */
static void kr_tri(void *canvas, int k, int u, int cy, int l, int dir, unsigned c) {
    int i;
    for (i = -9; i < 9; ++i) {
        int m = 2 * i + 1,
            len = l * (18 - (m < 0 ? -m : m)) * 256 / 18; /* (the row's middle is (2i + 1) / 2 from the centre) */
        if (dir > 0)
            kr_span(canvas, k, cy + i, u, u + len, c, 256);
        else
            kr_span(canvas, k, cy + i, u - len, u, c, 256);
    }
}

/* The symbol with its middle cx px from the edge, on row cy; dir is the screen's rightward way from the edge (1 at the left edge, -1 at the right), where play and next point. */
static void kr_sym(void *canvas, int k, int cx, int cy, int sym, int dir) {
    unsigned w = 0xffffffffu;
    if (sym == KR_SYM_PAUSE) {
        kr_rrect(canvas, k, (cx - 7) * 256, cy - 9, 5, 18, 1, w);
        kr_rrect(canvas, k, (cx + 2) * 256, cy - 9, 5, 18, 1, w);
    } else if (sym == KR_SYM_PLAY)
        kr_tri(canvas, k, (cx - 6 * dir) * 256, cy, 14, dir, w);
    else {
        int s = sym == KR_SYM_NEXT ? dir : -dir;
        kr_tri(canvas, k, (cx - 9 * s) * 256, cy, 10, s, w);
        kr_tri(canvas, k, (cx + 1 * s) * 256, cy, 10, s, w);
    }
}

/* How far the tab is out (0..256) t ms into its show. */
static int kr_tab_out(unsigned t) {
    if (t < KR_TAB_IN_MS) return (int)m1_ease(t, KR_TAB_IN_MS);
    if (t < KR_TAB_HOLD_MS) return 256;
    if (t < KR_TAB_MS) return 256 - (int)m1_ease(t - KR_TAB_HOLD_MS, KR_TAB_MS - KR_TAB_HOLD_MS);
    return 0;
}

static void kr_tab_paint(void *canvas) {
    unsigned t = time_now_ms() - kr[0].t0;
    int out, x;
    if (!kr[0].t0) return;
    out = kr_tab_out((int)t < 0 ? 0 : t);
    if (out <= 0) return;
    x = -KR_TAB_SLIDE * (256 - out); /* (1/256 px from the edge: the tab's outer end is at x / 256 + KR_TAB_W) */
    kr_rrect(canvas, 0, x - KR_TAB_HID * 256, 0, KR_TAB_W + KR_TAB_HID, KR_TAB_H, KR_TAB_R,
             KR_TAB_RGB | (unsigned)KR_TAB_A << 24);
    kr_rrect(canvas, 0, x - KR_BAR_HID * 256, (KR_TAB_H - KR_BAR_H) / 2, KR_BAR_W, KR_BAR_H, KR_BAR_R,
             pal_fill() | 0xff000000u);
    kr_sym(canvas, 0, (x >> 8) + KR_SYM_X, KR_TAB_H / 2, kr[0].sym, kr[0].right ? -1 : 1);
}

/* cos(d * pi / 2) * 256 for d = i / 16 (the notches' lengths along the column). */
static const unsigned short kr_cos[17] = {256, 255, 251, 245, 237, 226, 213, 198, 181,
                                          162, 142, 121, 98,  74,  50,  25,  0};

/* How far the notches are shown (0..256): in from the turn's first step, out after the last. */
static int kr_notch_vis(unsigned now) {
    unsigned n = now - kr[1].t0, a = now - kr[1].last;
    int in = (int)n < 0 ? 0 : (int)m1_ease(n, KR_NOTCH_IN_MS), out;
    if ((int)a < 0) a = 0;
    out = a < KR_NOTCH_HOLD_MS ? 256 : 256 - (int)m1_ease(a - KR_NOTCH_HOLD_MS, KR_NOTCH_OUT_MS);
    return in * out / 256;
}

static void kr_notch_paint(void *canvas) {
    unsigned now = time_now_ms(), fill = ui_ink(pal_fill() | 0xff000000u),
             ink = ui_ink(
                 0xffffffffu); /* (the page's ink: black notches on Light Mode's paper, as the grid's accent dot) */
    int p = kr[1].t0 ? kr_notch_vis(now) : 0, f, i, sign = kr_rotated() ? -1 : 1, mid = kr[1].h / 2;
    if (p <= 0) return;
    f = kr[1].roll & 255; /* the column's offset in a notch (1/256): it moves up the screen as roll grows */
    for (i = -KR_NOTCH_SIDE; i <= KR_NOTCH_SIDE; ++i) {
        int q = i * 256 - f, d = (q < 0 ? -q : q) / KR_NOTCH_SIDE, len, y0, r,
            j; /* d: 0..256 over KR_NOTCH_SIDE notches */
        unsigned c;
        if (d >= 256) continue;
        j = d >> 4;
        len = (KR_NOTCH_MIN * 256 + KR_NOTCH_ADD * (kr_cos[j] + (kr_cos[j + 1] - kr_cos[j]) * (d & 15) / 16)) * p / 256;
        c = (q > -128 && q < 128) ? kr_alpha(fill, (unsigned)p)
                                  : kr_alpha(ink, (unsigned)(KR_NOTCH_A * p / 255 * (256 - d) / 256));
        y0 = mid * 256 + sign * q * KR_NOTCH_GAP - KR_NOTCH_T * 128; /* the notch's top edge, 1/256 px */
        for (r = y0 >> 8; r * 256 < y0 + KR_NOTCH_T * 256; ++r) { /* each row at the part of it the notch covers */
            int lo, hi;
            if (kr[1].top + r < VH_H)
                continue; /* never over the volume strip (patch/volume.c, VH_H at the screen's top, shown at each step): on a page from the screen's top it is
                           * the page's child, made before the notches; under the status bar the bar's, over them */
            lo = r * 256 > y0 ? r * 256 : y0,
            hi = (r + 1) * 256 < y0 + KR_NOTCH_T * 256 ? (r + 1) * 256 : y0 + KR_NOTCH_T * 256;
            kr_span(canvas, 1, r, 0, len, c, (unsigned)(hi - lo));
        }
    }
}

/* The view's EVT_BEFORE_PAINT. Nothing while another window is in front of the view's: stock paints the page into the picture it keeps of the page beneath a new window
 * (window_manager_default_snap_prev_window @0x694e4c, with the new window already the top one: a dialog's highlighter, a window's open slide, the Volume drawer's glass) and shows
 * that picture while the window is up, so an effect caught in it would stand frozen until the window goes. */
static int kr_paint(void *ctx, void *e) {
    void *canvas = e ? *(void **)((char *)e + EVENT_PAINT_CANVAS) : (void *)0, *wm = window_manager();
    int k = ctx == kr[0].view ? 0 : 1;
    if (!canvas || !wm || window_manager_get_top_window(wm) != kr[k].win) return RET_OK;
    if (ctx == kr[0].view)
        kr_tab_paint(canvas);
    else if (ctx == kr[1].view)
        kr_notch_paint(canvas);
    return RET_OK;
}

static int kr_anim(const void *timer) {
    void *v = *(void *const *)((const char *)timer + TIMER_CTX);
    unsigned now = time_now_ms();
    int k = v == kr[0].view ? 0 : v == kr[1].view ? 1 : 2, more;
    if (k == 2) return RET_REMOVE;
    if (!k)
        more = kr[0].t0 && now - kr[0].t0 < KR_TAB_MS;
    else {
        unsigned dt = now - kr[1].prev;
        int left = kr[1].to - kr[1].roll;
        if (dt > 60) dt = 60;
        kr[1].prev = now;
        {
            /* eased toward the steps (dt / (dt + tau), about 1 - e^(-dt / tau)), the last 1/256 too; a late frame or quick steps never move it more than KR_NOTCH_STEP at
             * once (half a notch would read as a roll the other way) */
            int step = left * (int)dt / ((int)dt + KR_NOTCH_TAU);
            if (!step && left) step = left > 0 ? 1 : -1;
            if (step > KR_NOTCH_STEP) step = KR_NOTCH_STEP;
            if (step < -KR_NOTCH_STEP) step = -KR_NOTCH_STEP;
            kr[1].roll += step;
        }
        more = kr[1].t0 && now - kr[1].last < KR_NOTCH_HOLD_MS + KR_NOTCH_OUT_MS;
    }
    widget_invalidate_force(v, (void *)0);
    if (more) return RET_REPEAT;
    kr[k].anim = 0, kr[k].t0 = 0;
    widget_set_visible(v, 0, 0); /* (hidden, it paints nothing) */
    return RET_REMOVE;
}

/* Edge k's view on win, w x h at the screen y top at its edge; 0 when it cannot be made. */
static void *kr_view(int k, void *win, int right, int top, int w, int h) {
    unsigned n;
    void *v = kr[k].view;
    int wx = *(int *)((char *)win + W_X), wy = *(int *)((char *)win + W_Y);
    if (v && kr[k].win != win) {
        kr_gone(v, (void *)0); /* (state first, whatever the destroy does) */
        widget_destroy(v);
        v = (void *)0;
    }
    if (!v) {
        v = view_create(win, 0, 0, w, h);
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
    if (kr[k].right != right || kr[k].top != top) {
        widget_invalidate_force(v, (void *)0); /* (the old spot repainted without it) */
        if (kr[k].right != right) kr[k].t0 = 0; /* (the rotation changed: the effect in flight is dropped) */
    }
    kr[k].right = right, kr[k].top = top, kr[k].w = w, kr[k].h = h;
    widget_move(v, (right ? SCREEN_W - w : 0) - wx, top - wy);
    widget_resize(v, w, h);
    n = widget_count_children(win);
    if (n > 1 && widget_get_child(win, n - 1) != v) widget_restack(v, n - 1);
    return v;
}

/* Edge k's view for an effect centred at screen y (before the rotation), w x h; 0: none now. */
static void *kr_begin(int k, int y, int w, int h) {
    void *wm = window_manager(), *win;
    int rot = kr_rotated(), top;
    if (!m1_screen_lit() || home_off() || !wm) return (void *)0;
    win = window_manager_get_top_main_window(wm);
    if (!win || window_manager_get_top_window(wm) != win || m1_sliding()) return (void *)0;
    if (tape_window(win) || vupage_landscape(win) || cf_landscape(win))
        return (void *)0; /* a page turned a quarter (held sideways): an upright symbol would show on its side */
    if (rot) y = SCREEN_H - y; /* 180 degrees: the other edge, upside down */
    top = y - h / 2;
    return kr_view(k, win, k ^ rot, top, w, h);
}

/* The view shown and its frame timer running; 0: no timer, nothing shows. */
static int kr_run(int k, void *v) {
    widget_set_visible(v, 1, 0);
    if (!kr[k].anim) kr[k].anim = widget_add_timer(v, kr_anim, M1_FADE_MS);
    if (!kr[k].anim) { /* no timer: nothing */
        kr[k].t0 = 0;
        widget_set_visible(v, 0, 0);
        return 0;
    }
    widget_invalidate_force(v, (void *)0);
    return 1;
}

/* A side key pressed (its code as the event carries it; swapped is 1 when Swap Prev / Next mapped it, so the physical key is the other). The tab shows what the press does: stock's rotation swap
 * applied to the code (as on_wm_keyup_fun does), and for play / pause what the player is about to do. */
void kr_key(int key, int swapped) {
    int y, phys = key, act = key, sym, same;
    unsigned now = time_now_ms(), t;
    void *v;
    if (swapped && (key == KEY_PREV || key == KEY_NEXT)) phys ^= KEY_PREV ^ KEY_NEXT;
    if (kr_rotated() && (key == KEY_PREV || key == KEY_NEXT)) act ^= KEY_PREV ^ KEY_NEXT;
    y = phys == KEY_PREV ? KR_Y_PREV : phys == KEY_NEXT ? KR_Y_NEXT : phys == KEY_PLAY_PAUSE ? KR_Y_PLAY : -1;
    if (y < 0) return;
    sym = act == KEY_PREV                    ? KR_SYM_PREV
          : act == KEY_NEXT                  ? KR_SYM_NEXT
          : mclGetPlayStatus() == MB_PLAYING ? KR_SYM_PAUSE
                                             : KR_SYM_PLAY;
    same = kr[0].view && kr[0].t0 && kr[0].top == (kr_rotated() ? SCREEN_H - y : y) - KR_TAB_H / 2 &&
           kr[0].right == kr_rotated() && now - kr[0].t0 < KR_TAB_MS;
    t = same ? now - kr[0].t0 : 0;
    v = kr_begin(0, y, KR_TAB_W, KR_TAB_H);
    if (!v) return;
    kr[0].sym = sym;
    /* a new show comes out from the edge; one out already, or going back in, goes on out from where it is (the time on the way out that is as far), then holds */
    if (!same || !kr[0].t0)
        kr[0].t0 = now | 1;
    else if (t >= KR_TAB_IN_MS) {
        int at = kr_tab_out(t), lo = 0, hi = KR_TAB_IN_MS;
        while (lo < hi) {
            int mid = (lo + hi) / 2;
            if ((int)m1_ease((unsigned)mid, KR_TAB_IN_MS) < at)
                lo = mid + 1;
            else
                hi = mid;
        }
        kr[0].t0 = (now - (unsigned)lo) | 1;
    }
    kr_run(0, v);
}

/* A step of the volume wheel: up 1 rolls the column one notch up the screen, else down. */
void kr_wheel(int up) {
    unsigned now = time_now_ms();
    int fresh = !kr[1].t0 || now - kr[1].last >= KR_NOTCH_HOLD_MS + KR_NOTCH_OUT_MS;
    void *v = kr_begin(1, KR_Y_WHEEL, KR_NOTCH_W, KR_NOTCH_H);
    if (!v) return;
    if (fresh || !kr[1].t0) kr[1].t0 = now | 1, kr[1].prev = now, kr[1].roll = kr[1].to = 0;
    kr[1].to += up ? 256 : -256;
    kr[1].last = now;
    kr_run(1, v);
}
