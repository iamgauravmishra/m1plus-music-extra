/* Left-edge Back: a press at the screen's left edge that moves to the right is the top page's Back (docs/modules/gestures.md "Left-edge Back").
 *
 * Bound once on the window manager (eb_boot, from home_boot), as Hold to Seek's keys are (patch/keyspower.c): its EVT_POINTER_*_BEFORE handlers run before
 * any window's. A press is looked at only when it lands within EB_EDGE_PX of the left edge, below the status bar and above stock's swipe-up-to-Home zone, on a
 * top main window with nothing over it and no slide running, and that window has a btn_return that is shown and sensitive up to the window (the Home menu's
 * navbar is hidden, so Home has none).
 *
 * The moves are the page's until the finger has gone EB_CLAIM_PX right and at least twice as far as up or down. Then the press is claimed: it is cancelled
 * under the finger as a scroll_view cancels one (EVT_POINTER_ABORT down the window's target chain: no click, no scroll, nothing left grabbed; patch/volume.c
 * vd_follow) and the moves and the release are ours (RET_STOP). A claimed release EB_BACK_PX or more to the right, and no further up or down than right,
 * clicks btn_return, so the page's own Back runs (its saves, its select mode, its slide). A shorter one does nothing. A move left or a mostly vertical one
 * before the claim gives the press back to the page for good.
 *
 * A control under the finger that drags sideways keeps the press (eb_kept, at the claim): a horizontal slider, a slide_view past its first page, a scroll_view
 * that slides sideways and is scrolled right. A page's own surface says so with eb_cancel on its press (Cover Flow's shelf and scrubber, the 10-Band sliders).
 * The kill switch is read once, at the bind: with it nothing is bound.
 */
#include "offsets.inc"
#include "stock.h"
#include "common.h"
#include "home.h"
#include "entries.h"

enum { EB_IDLE, EB_PRESSED, EB_CLAIMED };

static struct {
    void *win, *btn; /* the page pressed at its edge, and its Back button */
    int on, x0, y0, bound;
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
    if (!wm || m1_sliding()) return (void *)0;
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

static int eb_touch(void *ctx, void *e) {
    int type = e ? *(int *)e : 0, x, y, dx, dy, on = eb.on;
    void *win = (void *)0, *btn;
    (void)ctx;
    if (!e) return RET_OK;
    x = *(int *)((char *)e + PE_X), y = *(int *)((char *)e + PE_Y);
    if (type == EVT_POINTER_DOWN_BEFORE) {
        eb.on = EB_IDLE;
        if (x < 0 || x >= EB_EDGE_PX || y < EB_TOP_PX || y >= EB_BOTTOM_PX) return RET_OK;
        btn = eb_back(&win);
        if (btn) eb.win = win, eb.btn = btn, eb.x0 = x, eb.y0 = y, eb.on = EB_PRESSED;
        return RET_OK;
    }
    if (on == EB_IDLE) return RET_OK;
    dx = x - eb.x0, dy = y - eb.y0;
    if (type == EVT_POINTER_MOVE_BEFORE) {
        if (on == EB_CLAIMED) return RET_STOP;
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
        return RET_STOP;
    }
    if (type != EVT_POINTER_UP_BEFORE) return RET_OK;
    eb.on = EB_IDLE;
    if (on != EB_CLAIMED) return RET_OK;
    if (dx >= EB_BACK_PX && eb_abs(dy) <= dx && eb_back(&win) == eb.btn && win == eb.win) eb_click(eb.btn);
    return RET_STOP;
}

/* home_boot: the four handlers on the window manager, once; DOWN last, so a refused bind leaves no half gesture. Nothing with the kill switch. */
void eb_boot(void) {
    void *wm = window_manager();
    if (eb.bound || !wm || access(KILL_SD, F_OK) == 0) return;
    eb.bound = 1;
    if (widget_on(wm, EVT_POINTER_MOVE_BEFORE, eb_touch, (void *)0) &&
        widget_on(wm, EVT_POINTER_UP_BEFORE, eb_touch, (void *)0))
        widget_on(wm, EVT_POINTER_DOWN_BEFORE, eb_touch, (void *)0);
}
