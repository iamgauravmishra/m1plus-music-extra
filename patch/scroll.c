/* M1+ Music list gestures: a swipe never plays a song, and a touch on a coasting list stops it.
 *
 * Copyright (c) 2026 Xin. MIT licence (see LICENSE).
 *
 * Every stock list is list_view > scroll_view > list_item rows. The stock code (docs/modules/gestures.md)
 * has two holes. (1) A row cancels its press (and the scroll_view cancels it for every child) only when a MOVE crosses
 * the 10 px threshold. The scroll_view sees the pointer-up after its rows: a release far from the press with no MOVE
 * past the threshold in between (sparse touch samples in a quick flick) reaches the row as a click while the list
 * flings. (2) A touch on a list that is still animating its fling presses and clicks the row under the finger, and the
 * drag that follows cannot move the list until the animation ends.
 *
 * One hook, and no code of the stock app is overwritten: the on_event_before_children slot of g_scroll_view_vtable
 * (0x97e9c0, zero in stock), which widget_on_event_before_children (0x66ae34) calls for every pointer event of a
 * scroll_view before the event goes down to its children. It runs only for touches inside a scroll_view; never at boot,
 * in paint or in the main loop. A MOVE costs three compares. No allocation, no syscall, no log: the kill switch
 * (/mnt/mmc/m1plus-off, or the flash one) is read once, at the first DOWN or UP, and the hook is a no-op for a session
 * that starts with it.
 *
 *  DOWN on a scroll_view whose scroll animator is running: the animator is destroyed and the stock end-of-animation
 *  handler runs (wa cleared, the end events), then the scroll_view takes the press itself (widget_dispatch: grab,
 *  velocity, press position) and the event is stopped, so the rows below never see this DOWN. The rest of the gesture
 *  is stock: a drag scrolls from here, a plain tap does nothing (the row was never pressed, so its UP is no click).
 *  UP after the finger moved the threshold from where it came down, without the stock MOVE path having noticed
 *  (dragged is still 0): the same EVT_POINTER_DOWN_ABORT the stock MOVE path sends, before the rows see the UP, so the
 *  row that was pressed drops its press and the release is no click.
 * The threshold is the stock one and the stock axes: slidable ones only, so a horizontal drag inside a vertical list (a
 * slider in a settings row) is left alone; a scroll_view that snaps to pages is left to stock.
 */
#include "offsets.inc"
#include "stock.h"
#include "scroll.h"
#include "home.h"
#include "entries.h"

#define B(w, off) (*(unsigned char *)((char *)(w) + (off)))
#define I(w, off) (*(int *)((char *)(w) + (off)))
#define P(w, off) (*(void **)((char *)(w) + (off)))

static int sc_state __attribute__((section(".scratch"))); /* 0 not read yet, 1 on, 2 kill switch */

/* The list a tile or row is lifted in (a Home pin, patch/pins.c; a playlist row in Edit mode, patch/songs.c), for the hook below: yslidable off at the lift does not last, a layout turns it back on each
 * time (scroll_view_set_yslidable(sv, 1), 0x60f3e4), so the hook turns it off again before every pointer event of the lift reaches the list. */
void *m1_lift_sv __attribute__((section(".scratch")));

static int sc_off(void) {
    if (!sc_state) sc_state = home_off() ? 2 : 1;
    return sc_state != 1;
}

/* ---------------------------------------------------------------------------
 * The glide (docs/modules/gestures.md "The glide"). One gesture at a time: the moves of the press on `sv` (the last
 * SC_GLIDE_SAMPLES, screen y and time), where the drag was claimed, and whether its start was moved there. One glide at a
 * time: the list, its timer, where it started, its target and when.
 */
static struct {
    void *sv; /* the list the finger is on (set at DOWN) */
    int y[SC_GLIDE_SAMPLES];
    unsigned t[SC_GLIDE_SAMPLES];
    int n; /* samples taken (the ring holds the last SC_GLIDE_SAMPLES) */
    int claim_y, rebased;
    void *gsv; /* the gliding list, 0 none */
    unsigned timer, t0;
    float from, to; /* the offsets at the start and at the end */
    int last; /* the offset the glide set last: another writer stops it */
    int carry; /* the glide's speed (px/s of offset) when a press stopped it, 0 none: a swipe the same way soon after adds it */
    unsigned carry_t; /* that press's time */
} sg __attribute__((section(".scratch")));

static void sc_sample(int y, unsigned t) {
    int i = sg.n % SC_GLIDE_SAMPLES;
    sg.y[i] = y, sg.t[i] = t, ++sg.n;
}

#define SY(j) sg.y[(j) % SC_GLIDE_SAMPLES]
#define ST(j) sg.t[(j) % SC_GLIDE_SAMPLES]

/* The least-squares slope (px/s) through the samples old .. hi, the times from the oldest and a burst spread SC_GLIDE_DT_MS apart; 0 with no spread. */
static int sc_slope(int old, int hi) {
    float t = 0, st = 0, sy = 0, stt = 0, sty = 0, d;
    int j, k;
    for (j = old, k = 0; j <= hi; ++j, ++k) {
        float u = (float)(int)(ST(j) - ST(old));
        if (k && u < t + SC_GLIDE_DT_MS) u = t + SC_GLIDE_DT_MS;
        t = u;
        st += t, sy += (float)SY(j), stt += t * t, sty += t * (float)SY(j);
    }
    d = (float)k * stt - st * st;
    return d > 0.0f ? (int)(((float)k * sty - st * sy) / d * 1000.0f) : 0;
}

/* The finger's speed in px/s along y (screen down positive) at the release, from the touch times (patch/keyspower.c kp_ts_dispatch stamps each sample as the
 * panel gives it). A finger that stood SC_GLIDE_STAND_MS or more before it lifted (no new place since) gives 0: no glide. Otherwise the slope of the
 * least-squares line through the samples of the last SC_GLIDE_WIN_MS up to the release, so one sample early or late moves it little. A release at the last
 * move's place within SC_GLIDE_LIFT_MS is the panel repeating that move as the finger lifts: the window ends at that move. Samples read in a burst share a
 * time: each is taken SC_GLIDE_DT_MS after the one before at least. No other sample in the window: the last step, when it moved SC_DRAG_PX (moves the queue
 * dropped). The speed of the moves of the last SC_GLIDE_TAIL_MS instead when it is under 3/4 of that: a finger slowing before it lifts. */
static int sc_speed(void) {
    int hi = sg.n - 1, lo = sg.n > SC_GLIDE_SAMPLES ? sg.n - SC_GLIDE_SAMPLES : 0, j, old, moved, k, v;
    if (hi <= lo) return 0;
    for (moved = hi; moved > lo && SY(moved) == SY(moved - 1); --moved) {
    }
    if ((int)(ST(hi) - ST(moved)) >= SC_GLIDE_STAND_MS) return 0; /* (it stood) */
    if (hi - 1 > lo && SY(hi) == SY(hi - 1) && (int)(ST(hi) - ST(hi - 1)) <= SC_GLIDE_LIFT_MS) --hi;
    for (old = hi, j = hi - 1; j >= lo && (int)(ST(hi) - ST(j)) <= SC_GLIDE_WIN_MS; --j) old = j;
    if (old == hi) {
        int dy = SY(hi) - SY(hi - 1);
        if (dy < SC_DRAG_PX && dy > -SC_DRAG_PX) return 0;
        old = hi - 1;
    }
    v = sc_slope(old, hi);
    for (j = hi; j > old && (int)(ST(hi) - ST(j - 1)) <= SC_GLIDE_TAIL_MS; --j) {
    }
    if (hi - j >= 2) { /* a finger slowing before the lift: the speed of its last moves when that is less */
        k = sc_slope(j, hi);
        if ((k > 0) == (v > 0) && 4 * (k < 0 ? -k : k) < 3 * (v < 0 ? -v : v))
            v = k; /* (clearly less: not one late sample) */
    }
    if (v > SC_GLIDE_MAX_PPS) v = SC_GLIDE_MAX_PPS;
    if (v < -SC_GLIDE_MAX_PPS) v = -SC_GLIDE_MAX_PPS;
    return v;
}

/* (1 - t / SC_GLIDE_END_MS)^3 at dt ms into the glide: 0 at its end and after it, and for a clock that went back. The offset is
 * to - (to - from) * (1 - u)^4 and its speed 4 (to - from) / END * (1 - u)^3: the finger's speed at the release (4 / END = 1 / TAU), none at END. */
static float sc_rest3(int dt) {
    float r;
    if (dt < 0 || dt >= SC_GLIDE_END_MS) return 0.0f;
    r = 1.0f - (float)dt / SC_GLIDE_END_MS;
    return r * r * r;
}

/* The glide's speed now, px/s of offset (signed); 0 when sv is not gliding. */
static int sc_glide_speed(void *sv) {
    if (!sv || sv != sg.gsv) return 0;
    return (int)((sg.to - sg.from) * sc_rest3((int)(time_now_ms() - sg.t0)) * (4000.0f / SC_GLIDE_END_MS));
}

static int sc_max(void *sv) {
    int m = I(sv, SC_VIRT_H) - I(sv, W_H);
    return m > 0 ? m : 0;
}

/* End the glide: its timer goes, and stock's end of a scroll animation runs (wa = 0, the end events) as after its own fling. */
static void sc_glide_end(int timer_too) {
    void *sv = sg.gsv;
    if (!sv) return;
    if (timer_too && sg.timer) widget_remove_timer(sv, sg.timer);
    sg.gsv = (void *)0, sg.timer = 0;
    stock_scroll_done(sv, (void *)0);
}

static int sc_glide_gone(void *ctx, void *e) {
    (void)e;
    if (sg.gsv == ctx) sg.gsv = (void *)0, sg.timer = 0; /* (its timer went with it) */
    if (sg.sv == ctx) sg.sv = (void *)0;
    return RET_OK;
}

static int sc_glide_tick(const void *timer) {
    void *sv = *(void *const *)((const char *)timer + TIMER_CTX);
    int dt, y, done;
    float f;
    if (sv != sg.gsv) return RET_REMOVE;
    if (I(sv, SC_YOFF) != sg.last || P(sv, SC_WA) ||
        B(sv, SC_PRESSED)) { /* another writer, a stock animation or a press: it stops where it is */
        sg.timer = 0;
        sc_glide_end(0);
        return RET_REMOVE;
    }
    dt = (int)(time_now_ms() - sg.t0);
    if (dt < 0) dt = SC_GLIDE_END_MS; /* (a clock that went back: the end) */
    f = sg.to + (sg.from - sg.to) * sc_rest3(dt) * (dt < SC_GLIDE_END_MS ? 1.0f - (float)dt / SC_GLIDE_END_MS : 0.0f);
    y = (int)(f + 0.5f);
    done = dt >= SC_GLIDE_END_MS || (f - sg.to < 0.5f && sg.to - f < 0.5f);
    if (done) y = (int)sg.to;
    if (y != sg.last) {
        scroll_view_set_offset(sv, I(sv, SC_XOFF), y);
        sg.last = I(sv, SC_YOFF);
        if (sg.last != y) done = 1; /* the list clamped it: its end */
    }
    if (!done) return RET_REPEAT;
    sg.timer = 0;
    sc_glide_end(0);
    return RET_REMOVE;
}

/* A gliding list moving faster than SC_GLIDE_DECODE_PPS (patch/grid.c grid_moving: covers wait until then). */
int m1_glide_fast(void *sv) {
    int v = sc_glide_speed(sv);
    return v > SC_GLIDE_DECODE_PPS || v < -SC_GLIDE_DECODE_PPS;
}

/* A coasting list stops where it is: stock's fling animator (destroyed, then stock's end of a scroll) or the glide. For the pages that
 * change a list under the finger (a mode switch, a reload, a jump). */
void m1_scroll_stop(void *sv) {
    void *wa;
    if (!sv) return;
    if (sv == sg.sv) sg.carry = 0; /* (a jump, the A-Z rail's: nothing of the glide goes on) */
    if (sv == sg.gsv) sc_glide_end(1);
    wa = P(sv, SC_WA);
    if (wa && I(wa, SC_AN_STATE) == SC_AN_RUNNING && P(wa, SC_AN_WIDGET) == sv) {
        widget_animator_destroy(wa);
        stock_scroll_done(sv, (void *)0);
    }
}

/* Payload hook (FLING_SITE): scroll_view_on_event's UP calls scroll_view_scroll_to(sv, x, y, 200) for its fling. A vertical list
 * the finger was on glides from the finger's speed instead; anything else, no speed or no timer is stock's call. */
int sc_fling(void *sv, int xt, int yt, int ms) {
    int v, from, to, max, c;
    if (sv != sg.sv || sc_off() || B(sv, SC_SNAP) || B(sv, SC_XSLIDE) || !B(sv, SC_YSLIDE) || P(sv, SC_WA))
        return scroll_view_scroll_to(sv, xt, yt, ms);
    v = sc_speed();
    max = sc_max(sv);
    from = I(sv, SC_YOFF);
    if (sg.n >= 2 && from >= 0 &&
        from <= max) { /* stock's UP leaves the offset of the last MOVE: the list goes to where the finger lifted first
                                                   * (inside the list only: a list pulled past an end keeps the pull stock springs back) */
        from -= SY(sg.n - 1) - SY(sg.n - 2);
        if (from < 0) from = 0;
        if (from > max) from = max;
        if (I(sv, SC_YOFF) != from) scroll_view_set_offset(sv, I(sv, SC_XOFF), from);
    }
    /* no fling in stock's time test (the release SC_FLING_MS after the last move, pinned @0x614c54), or no speed: it stays. Not stock's target: its velocity
     * reads 0 for a flick whose samples share a time or whose only move claimed the drag (yt is then the offset) */
    (void)yt;
    if ((int)(ST(sg.n - 1) - (unsigned)I(sv, SC_PRESS_T)) >= SC_FLING_MS ||
        (v < SC_GLIDE_MIN_PPS && v > -SC_GLIDE_MIN_PPS))
        return scroll_view_scroll_to(sv, I(sv, SC_XOFF), from, ms);
    v = -v; /* the finger down: the offset falls */
    c = sg.carry;
    if (c && (c > 0) == (v > 0) && (v >= SC_GLIDE_STACK_MIN_PPS || v <= -SC_GLIDE_STACK_MIN_PPS) &&
        (int)(ST(sg.n - 1) - sg.carry_t) <=
            SC_GLIDE_STACK_MS) { /* a fast swipe the same way soon after a press stopped the glide */
        v += c;
        if (v > SC_GLIDE_STACK_PPS) v = SC_GLIDE_STACK_PPS;
        if (v < -SC_GLIDE_STACK_PPS) v = -SC_GLIDE_STACK_PPS;
    }
    sg.carry = 0;
    to = from + v * SC_GLIDE_TAU_MS / 1000;
    if (to < 0) to = 0;
    if (to > max) to = max;
    if (to == from) return scroll_view_scroll_to(sv, I(sv, SC_XOFF), from, ms);
    if (!widget_get_prop_int(sv, "m1_gl_l", 0) && widget_on(sv, EVT_DESTROY, sc_glide_gone, sv))
        widget_set_prop_int(sv, "m1_gl_l", 1); /* one destroy listener a list, for its life */
    if (sg.gsv) sc_glide_end(1);
    sg.timer = widget_add_timer(sv, sc_glide_tick, SC_GLIDE_FRAME_MS);
    if (!sg.timer) return scroll_view_scroll_to(sv, xt, yt, ms);
    sg.gsv = sv, sg.t0 = (unsigned)time_now_ms(), sg.from = (float)from, sg.to = (float)to, sg.last = I(sv, SC_YOFF);
    return RET_OK;
}

/* A MOVE of the press on a vertical list: a sample, its time where stock's fling test reads the press time (so the test is "the finger was
 * moving at the release", not "the press was short"), and the start of the drag moved to where it was claimed, so the list follows
 * from the claim without the SC_DRAG_PX jump. */
__attribute__((noinline)) static void sc_move(void *w, void *e) {
    unsigned t = *(unsigned *)((char *)e + PE_TIME);
    if (B(w, SC_SNAP) || B(w, SC_XSLIDE) || !B(w, SC_YSLIDE) || sc_state != 1) return;
    sc_sample(I(e, PE_Y), t);
    I(w, SC_PRESS_T) = (int)t;
    if (!B(w, SC_DRAGGED))
        sg.claim_y = I(e, PE_Y); /* (the move that claims the drag is the last one seen undragged) */
    else if (!sg.rebased) {
        I(w, SC_DOWN_Y) = sg.claim_y;
        sg.rebased = 1;
    }
}

__attribute__((noinline)) static int sc_down(void *w,
                                             void *e) { /* noinline: a MOVE (the common event) stays frameless */
    void *wa = P(w, SC_WA);
    if (sc_off()) return RET_OK;
    sg.sv = w, sg.n = 0, sg.rebased = 0, sg.claim_y = I(e, PE_Y); /* a new gesture: the press is its first sample */
    sc_sample(I(e, PE_Y), *(unsigned *)((char *)e + PE_TIME));
    sg.carry = 0;
    if (w ==
        sg.gsv) { /* a touch on a gliding list stops it where it is and presses nothing; a swipe the same way soon after goes on with its speed */
        sg.carry = sc_glide_speed(w), sg.carry_t = *(unsigned *)((char *)e + PE_TIME);
        sc_glide_end(1);
        widget_dispatch(w, e);
        return SC_RET_STOP;
    }
    if (!wa || B(w, SC_SNAP)) return RET_OK;
    if (I(wa, SC_AN_STATE) != SC_AN_RUNNING || P(wa, SC_AN_WIDGET) != w)
        return RET_OK; /* not a live animator of this list: stock */
    widget_animator_destroy(wa);
    stock_scroll_done(w, (void *)0);
    widget_dispatch(w, e);
    return SC_RET_STOP;
}

__attribute__((noinline)) static int sc_up(void *w, void *e) {
    unsigned ev[12];
    int dx, dy, d, i;
    if (!B(w, SC_PRESSED) || B(w, SC_DRAGGED) || B(w, SC_SNAP)) return RET_OK;
    dx = I(e, PE_X) - I(w, SC_DOWN_X);
    dy = I(e, PE_Y) - I(w, SC_DOWN_Y);
    if (dx < 0) dx = -dx;
    if (dy < 0) dy = -dy;
    d = B(w, SC_YSLIDE) ? dy : 0;
    if (B(w, SC_XSLIDE) && dx > d) d = dx;
    if (d < SC_DRAG_PX || sc_off()) return RET_OK;
    for (i = 0; i < 12; i++)
        ev[i] = ((unsigned *)e)[i]; /* the stock MOVE path's copy of the pointer event (0x30 bytes) */
    ev[0] = EVT_POINTER_ABORT;
    widget_dispatch_event_to_target_recursive(w, ev);
    return RET_OK;
}

/* g_scroll_view_vtable.on_event_before_children (tools/pod.py patch_scroll): widget_on_event_before_children passes the
 * widget and the event, both non-null. Anything but a pointer DOWN or UP is stock. */
int m1plus_scroll_event(void *w, void *e) {
    unsigned type = *(unsigned *)e & 0xffff;
    if (w == m1_lift_sv)
        B(w, SC_YSLIDE) =
            0; /* a Home pin or a playlist row is lifted (patch/pins.c, patch/songs.c): the list does not slide with its drag or fling at its drop, whatever a layout set since the hold; no late-drag abort either */
    if (type == EVT_POINTER_MOVE) {
        if (w == sg.sv && B(w, SC_PRESSED)) sc_move(w, e);
        return RET_OK;
    }
    if (type == EVT_POINTER_DOWN) return sc_down(w, e);
    if (type == EVT_POINTER_UP) {
        if (w == sg.sv && B(w, SC_PRESSED)) sc_sample(I(e, PE_Y), *(unsigned *)((char *)e + PE_TIME));
        return sc_up(w, e);
    }
    return RET_OK;
}
