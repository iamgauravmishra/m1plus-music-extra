/* Left-edge Back: a press at the screen's left edge that moves to the right is the top page's Back (docs/modules/gestures.md "Left-edge Back").
 *
 * Bound once on the window manager (eb_boot, from home_boot), as Hold to Seek's keys are (patch/keyspower.c): its EVT_POINTER_*_BEFORE handlers run before
 * any window's. A press is looked at only when it lands within EB_EDGE_PX of the left edge, below the status bar and above stock's swipe-up-to-Home zone, on a
 * top main window with nothing over it and no slide running, and that window has a btn_return that is shown and sensitive up to the window (the Home menu's
 * navbar is hidden, so Home has none).
 *
 * The moves are the page's until the finger has gone EB_CLAIM_PX right and at least twice as far as up or down. Then the press is claimed: it is cancelled
 * under the finger as a scroll_view cancels one (EVT_POINTER_ABORT down the window's target chain: no click, no scroll, nothing left grabbed; patch/volume.c
 * vd_cancel_press) and the moves and the release are ours (RET_STOP). A claimed release EB_BACK_PX or more to the right, and no further up or down than right,
 * clicks btn_return, so the page's own Back runs (its saves, its select mode, its slide). A shorter one does nothing. A move left or a mostly vertical one
 * before the claim gives the press back to the page for good.
 *
 * A control under the finger that drags sideways keeps the press (eb_kept, at the claim): a horizontal slider, a slide_view past its first page, a scroll_view
 * that slides sideways and is scrolled right. A page's own surface says so with eb_cancel on its press (Cover Flow's shelf and scrubber, the 10-Band sliders).
 * The kill switch is read once, at the bind: with it nothing is bound.
 *
 * From the claim the page follows the finger: the window's children move right and the strip they leave shows the page beneath (the picture a slide takes of it,
 * window_manager_snap_prev_window, painted after the window's children as Now Playing's close drag does). A Back release lets the page go on to the edge, where
 * the picture covers the whole window, then clicks btn_return: the page's slide out then moves a picture of the page beneath over that page. A Back that leaves
 * the page open (select mode) and a short release ease it back to its place. No picture (memory, a window with too many children): no follow, as before.
 *
 * A page that followed the finger to the edge closes with no slide: the slide out may snap the window again after a layout (window_animator_prepare's
 * window_manager_check_and_layout puts the moved children back) and show the page a second time. Only for that click and that window: its close_anim_hint is ""
 * while btn_return's click runs (eb_closing answers 1 for it, so m1_close_as and cg_back do not set their own), then its own hint again when the page is still
 * there (a Back that closes nothing: select mode, a level up, a confirm).
 */
#include "offsets.inc"
#include "stock.h"
#include "common.h"
#include "covercache.h"
#include "grid.h"
#include "home.h"
#include "entries.h"

enum { EB_IDLE, EB_PRESSED, EB_CLAIMED };

static struct {
    void *win, *btn; /* the page pressed at its edge, and its Back button */
    int on, x0, y0, bound;
    /* the follow: the window's children and their x, the page's offset, the claim's x, the picture of the page beneath and the window's y on the screen */
    void *kid[EB_KIDS];
    int kx[EB_KIDS], nk, off, cx, under, uy;
    unsigned bmp[BITMAP_T_SIZE / 4];
    void *fwin; /* the window that follows (its children moved), 0 when none */
    void *
        quiet; /* the window whose Back click runs after a follow to the edge: it closes with no slide (eb_closing), 0 when none */
    char hint[EB_HINT]; /* its close_anim_hint before that click */
    unsigned tm; /* the ease's timer (on fwin), 0 when none */
    int from, to; /* the ease, offsets */
    unsigned t0, ms;
} eb __attribute__((section(".scratch")));

static int eb_abs(int v) { return v < 0 ? -v : v; }

/* A page surface that drags sideways itself takes this press: no Back from it (called from its EVT_POINTER_DOWN, after ours). */
void eb_cancel(void) {
    if (eb.on == EB_PRESSED) eb.on = EB_IDLE;
}

/* w and every parent up to win are shown and sensitive. */
static int eb_shown(void *w, void *win) {
    int depth;
    for (depth = 0; w && depth < EB_DEPTH; ++depth, w = *(void **)((char *)w + W_PARENT)) {
        if (!widget_get_prop_int(w, "visible", 1) || !widget_get_prop_int(w, "sensitive", 1)) return 0;
        if (w == win) return 1;
    }
    return 0;
}

/* The Back button of the page in front, when an edge press may be a Back: a top main window with nothing over it, no slide running, its btn_return shown,
 * sensitive and enabled. 0 otherwise. */
static void *eb_back(void **win_out) {
    void *wm = window_manager(), *win, *btn;
    if (!wm || m1_sliding() || grid_level_sliding()) return (void *)0;
    win = window_manager_get_top_main_window(wm);
    if (!win || window_manager_get_top_window(wm) != win) return (void *)0;
    btn = widget_lookup(win, "btn_return", 1);
    if (!btn || !widget_get_prop_int(btn, "enable", 1) || !eb_shown(btn, win)) return (void *)0;
    *win_out = win;
    return btn;
}

/* A control under the finger that drags sideways keeps the press: the window manager's target chain as the press left it (grab first, as AWTK follows it). */
static int eb_kept(void) {
    void *w = window_manager(), *next;
    int depth;
    for (depth = 0; w && depth < EB_DEPTH; ++depth, w = next) {
        next = *(void **)((char *)w + W_GRAB);
        if (!next) next = *(void **)((char *)w + W_TARGET);
        if (!next) break;
        if (m1_is_type(next, "slider") && !widget_get_prop_int(next, "vertical", 0)) return 1;
        if (m1_is_type(next, "slide_view") && widget_get_prop_int(next, "value", 0) > 0) return 1;
        if (m1_is_type(next, "scroll_view") && widget_get_prop_int(next, "xslidable", 0) &&
            widget_get_prop_int(next, "xoffset", 0) > 0)
            return 1;
    }
    return 0;
}

/* The press under the finger is cancelled as a scroll_view cancels one: the pointer event (0x30 bytes) as EVT_POINTER_ABORT down the window's target chain. */
static void eb_abort(void *e) {
    unsigned ev[12];
    int i;
    for (i = 0; i < 12; i++) ev[i] = ((unsigned *)e)[i];
    ev[0] = EVT_POINTER_ABORT;
    widget_dispatch_event_to_target_recursive(eb.win, ev);
}

/* btn_return's click, as AWTK's button sends it (pointer_event_init(EVT_CLICK, button, x, y)): the page's own Back. */
static void eb_click(void *btn) {
    unsigned ev[12];
    unsigned long long now = (unsigned long long)time_now_ms();
    memset(ev, 0, sizeof ev);
    ev[0] = EVT_CLICK, ev[1] = sizeof ev;
    memcpy(&ev[2], &now, sizeof now);
    ev[4] = (unsigned)btn;
    ev[PE_X / 4] = (unsigned)(widget_get_prop_int(btn, "w", 0) / 2);
    ev[PE_Y / 4] = (unsigned)(widget_get_prop_int(btn, "h", 0) / 2);
    widget_dispatch(btn, ev);
}

/* The window closes with no slide: its Back click runs after a follow to the edge (m1_close_as, cg_back). */
int eb_closing(void *win) { return win && win == eb.quiet; }

/* btn_return's click once the page has followed the finger to the edge: no slide for this close of this window; its own hint again when it is still there. */
static void eb_click_quiet(void *btn, void *win) {
    const char *h = widget_get_prop_str(win, "close_anim_hint", (const char *)0);
    unsigned i;
    for (i = 0; h && h[i] && i < EB_HINT - 1; ++i) eb.hint[i] = h[i];
    eb.hint[i] = 0;
    eb.quiet = win;
    widget_set_prop_str(win, "close_anim_hint", "");
    eb_click(btn);
    eb.quiet = (void *)0;
    if (eb.fwin == win)
        widget_set_prop_str(win, "close_anim_hint", eb.hint); /* (eb_gone clears fwin when the window went) */
}

/* -- the follow -------------------------------------------------------------------------------------------------------------------------------------------- */

static void eb_put(int off) {
    int i;
    if (off < 0) off = 0;
    if (off > SCREEN_W) off = SCREEN_W;
    if (!eb.fwin || off == eb.off) return;
    eb.off = off;
    for (i = 0; i < eb.nk; ++i) widget_move(eb.kid[i], eb.kx[i] + off, widget_get_prop_int(eb.kid[i], "y", 0));
    widget_invalidate_force(eb.fwin, (void *)0);
}

/* The follow ends: the children are back in their place and the picture goes. */
static void eb_home(void) {
    int i;
    void *w = eb.fwin;
    if (!w) return;
    if (eb.tm) widget_remove_timer(w, eb.tm);
    eb.tm = 0;
    for (i = 0; i < eb.nk; ++i) widget_move(eb.kid[i], eb.kx[i], widget_get_prop_int(eb.kid[i], "y", 0));
    eb.fwin = (void *)0, eb.off = 0, eb.nk = 0;
    if (eb.under) bitmap_destroy(eb.bmp);
    eb.under = 0;
    memset(eb.bmp, 0, sizeof eb.bmp);
    widget_invalidate_force(w, (void *)0);
}

/* ctx: the window. The strip the moved children leave shows the page beneath, which comes back in with the page a third as fast (parallax, after upstream M1+ Music 1.14):
 * its picture EB_PAR_DIV-th of the way the page has still to go to the left, so it is in its place when the page reaches the edge. */
static int eb_paint(void *ctx, void *e) {
    void *canvas = e ? *(void **)((char *)e + EVENT_PAINT_CANVAS) : (void *)0;
    int src[4], dst[4];
    if (ctx != eb.fwin || !eb.under || !eb.off || !canvas) return RET_OK;
    dst[0] = dst[1] = 0, src[1] = eb.uy;
    src[0] = eb.off < SCREEN_W ? (SCREEN_W - eb.off) / EB_PAR_DIV : 0;
    src[2] = dst[2] = eb.off, src[3] = dst[3] = SCREEN_H - eb.uy;
    canvas_draw_image(canvas, eb.bmp, src, dst);
    return RET_OK;
}

static int eb_gone(void *ctx, void *e) {
    (void)e;
    if (ctx == eb.fwin) { /* (its children and timer went with it) */
        eb.fwin = (void *)0, eb.tm = 0, eb.nk = 0, eb.off = 0;
        if (eb.under) bitmap_destroy(eb.bmp);
        eb.under = 0;
    }
    if (ctx == eb.win) eb.win = (void *)0, eb.on = EB_IDLE;
    return RET_OK;
}

/* The follow starts at the claim (finger at x): the picture of the nearest shown page beneath, the window's children. 0: no follow. */
static int eb_follow(int x) {
    void *wm = window_manager(), *win = eb.win, *w = (void *)0;
    unsigned n = wm ? widget_count_children(wm) : 0, k = widget_count_children(win), i;
    if (eb.fwin || !n || k > EB_KIDS || widget_get_child(wm, n - 1) != win || *(void **)((char *)wm + WM_HIGHLIGHTER))
        return 0;
    for (--n; n && !w; --n) {
        w = widget_get_child(wm, n - 1);
        if (!widget_is_normal_window(w) || !widget_get_visible(w)) w = (void *)0;
    }
    if (!w) return 0;
    if (!widget_get_prop_int(win, "m1_eb_p", 0)) {
        if (!widget_on(win, EVT_AFTER_PAINT, eb_paint, win) || !widget_on(win, EVT_DESTROY, eb_gone, win)) return 0;
        widget_set_prop_int(win, "m1_eb_p", 1);
    }
    eb.uy = widget_get_prop_int(win, "y", 0);
    memset(eb.bmp, 0, sizeof eb.bmp);
    window_manager_snap_prev_window(wm, w, eb.bmp);
    eb.under = 1;
    if (eb.bmp[0] != SCREEN_W || eb.bmp[1] != SCREEN_H || eb.uy < 0 || eb.uy >= SCREEN_H) {
        bitmap_destroy(eb.bmp);
        memset(eb.bmp, 0, sizeof eb.bmp);
        eb.under = 0;
        return 0;
    }
    for (i = 0; i < k; ++i) eb.kid[i] = widget_get_child(win, i), eb.kx[i] = widget_get_prop_int(eb.kid[i], "x", 0);
    eb.nk = (int)k, eb.fwin = win, eb.off = 0, eb.cx = x;
    return 1;
}

static void eb_ease(int to, unsigned ms);

static int eb_tick(const void *timer) {
    unsigned el;
    (void)timer;
    if (!eb.fwin || !eb.tm) return RET_REMOVE;
    el = time_now_ms() - eb.t0;
    eb_put(eb.from + (eb.to - eb.from) * (int)m1_ease(el, eb.ms) / 256);
    if (el < eb.ms && eb.off != eb.to) return RET_REPEAT;
    eb.tm = 0;
    if (!eb.to) {
        eb_home();
        return RET_REMOVE;
    }
    if (eb_back(&eb.win) == eb.btn && eb.win == eb.fwin) eb_click_quiet(eb.btn, eb.fwin);
    /* still the page in front with no slide: its Back did not close it (select mode): it comes back */
    if (eb.fwin && !m1_sliding() && window_manager_get_top_main_window(window_manager()) == eb.fwin)
        eb_ease(0, EB_HOME_MS);
    return RET_REMOVE;
}

/* The page eases from where it is to `to` in at most ms (scaled by the way left); no timer: there at once. */
static void eb_ease(int to, unsigned ms) {
    unsigned d = (unsigned)eb_abs(to - eb.off);
    eb.from = eb.off, eb.to = to, eb.t0 = time_now_ms();
    eb.ms = ms * d / SCREEN_W + ms / 4;
    if (!eb.tm) eb.tm = widget_add_timer(eb.fwin, eb_tick, EB_FRAME_MS);
    if (eb.tm) return;
    eb_put(to);
    if (!to)
        eb_home();
    else if (eb_back(&eb.win) == eb.btn && eb.win == eb.fwin)
        eb_click_quiet(eb.btn, eb.fwin);
}

static int eb_touch(void *ctx, void *e) {
    int type = e ? *(int *)e : 0, x, y, dx, dy, on = eb.on;
    void *win = (void *)0, *btn;
    (void)ctx;
    if (!e) return RET_OK;
    if (type ==
        EVT_POINTER_ABORT) { /* the press is cancelled (the screen went off: patch/keyspower.c): a page that follows goes back to its place, at once */
        eb.on = EB_IDLE;
        if (on == EB_CLAIMED && eb.fwin && !eb.tm) eb_home();
        return RET_OK;
    }
    x = *(int *)((char *)e + PE_X), y = *(int *)((char *)e + PE_Y);
    if (type == EVT_POINTER_DOWN_BEFORE) {
        eb.on = EB_IDLE;
        if (eb.tm)
            return RET_STOP; /* the page is easing: the press waits for it, as the window manager drops input during a slide */
        if (eb.fwin) eb_home();
        if (x < 0 || x >= EB_EDGE_PX || y < EB_TOP_PX || y >= EB_BOTTOM_PX) return RET_OK;
        btn = eb_back(&win);
        if (btn) eb.win = win, eb.btn = btn, eb.x0 = x, eb.y0 = y, eb.on = EB_PRESSED;
        return RET_OK;
    }
    if (on == EB_IDLE) return RET_OK;
    dx = x - eb.x0, dy = y - eb.y0;
    if (type == EVT_POINTER_MOVE_BEFORE) {
        if (on == EB_CLAIMED) {
            void *wm = window_manager();
            if (window_manager_get_top_window(wm) !=
                eb.win) { /* another window came over the page: the drag ends, the page eases back */
                eb.on = EB_IDLE;
                if (eb.fwin) eb_ease(0, EB_HOME_MS);
                return RET_OK;
            }
            if (eb.fwin == eb.win) eb_put(x - eb.cx);
            return RET_STOP;
        }
        if (dx < 0 || eb_abs(dy) > dx) { /* left, or more up or down than right: the page's */
            if (dx < 0 || eb_abs(dy) >= EB_CLAIM_PX) eb.on = EB_IDLE;
            return RET_OK;
        }
        if (dx < EB_CLAIM_PX || dx < 2 * eb_abs(dy)) return RET_OK;
        if (eb_kept() || window_manager_get_top_main_window(window_manager()) != eb.win) {
            eb.on = EB_IDLE;
            return RET_OK;
        }
        eb.on = EB_CLAIMED;
        eb_abort(e);
        eb_follow(x);
        return RET_STOP;
    }
    if (type != EVT_POINTER_UP_BEFORE) return RET_OK;
    eb.on = EB_IDLE;
    if (on != EB_CLAIMED) return RET_OK;
    if (dx >= EB_BACK_PX && eb_abs(dy) <= dx && eb_back(&win) == eb.btn && win == eb.win) {
        if (eb.fwin == eb.win)
            eb_ease(SCREEN_W, EB_ON_MS);
        else
            eb_click(eb.btn);
    } else if (eb.fwin) {
        eb_ease(0, EB_HOME_MS);
    }
    return RET_STOP;
}

/* home_boot: the handlers on the window manager, once; DOWN last, so a refused bind leaves no half gesture. Nothing with the kill switch. */
void eb_boot(void) {
    void *wm = window_manager();
    if (eb.bound || !wm || access(KILL_SD, F_OK) == 0) return;
    eb.bound = 1;
    if (widget_on(wm, EVT_POINTER_MOVE_BEFORE, eb_touch, (void *)0) &&
        widget_on(wm, EVT_POINTER_UP_BEFORE, eb_touch, (void *)0) &&
        widget_on(wm, EVT_POINTER_ABORT, eb_touch, (void *)0))
        widget_on(wm, EVT_POINTER_DOWN_BEFORE, eb_touch, (void *)0);
}
