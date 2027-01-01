/* The Undo toast of a deferred delete (docs/modules/ui-rules.md "Confirm dialog").
 *
 * Copyright (c) 2026 Xin. MIT licence (see LICENSE).
 *
 * A page that deletes one item without a confirm hides the item at once and calls ut_offer: a UT_W x UT_H card at the bottom of its window reads "Deleted “name”" with Undo in the
 * accent, over a thin accent bar that shrinks to nothing over UT_MS. The real delete is the page's commit(key), run once when the toast ends without Undo: after UT_MS, at once when the
 * window is no longer the top main window (another page opened over it, or it closed), when the screen goes dark, when another toast is offered, and from ut_flush (every close
 * through patch/common.c m1_close_as, the power-off page's init, patch/power.c). A tap of Undo calls undo(key) and nothing is deleted. The key is copied here, so the commit needs no
 * page state; it must not touch the page's widgets (the window's destroy commits too). The player losing power inside the window deletes nothing.
 *
 * One toast at a time, one view per window (made on the first offer, the window's last child, hidden between toasts: a view is never destroyed from its own callbacks) and one widget
 * timer, UT_FRAME_MS a frame, while a toast shows. Under the kill switch or the bad-boot note (home_off), or when the view, its labels or the timer cannot be made, ut_offer answers
 * 0 and the page asks its confirm dialog as before.
 */
#include "offsets.inc"
#include "stock.h"
#include "common.h"
#include "home.h"
#include "i18n.h"
#include "entries.h"
#include "palette.h"

static struct {
    void *win, *view, *msg, *undo;
    unsigned timer, t0;
    int (*commit)(const void *key);
    void (*undo_fn)(const void *key);
    unsigned char key[UT_KEY];
    m1_tap_t tap;
    int down;
} ut __attribute__((section(".scratch")));

static void ut_style(void *w, const char *prop, unsigned val) {
    static const char *const state[3] = {"normal", "disable", "focused"};
    unsigned v[4];
    char name[32];
    int i;
    for (i = 0; i < 3; ++i) {
        memset(v, 0, sizeof v);
        value_set_uint32(v, val);
        snprintf(name, sizeof name, "%s:%s", state[i], prop);
        widget_set_style(w, name, v);
    }
}

static unsigned ut_accent(void) { return (pal_fill() & 0xffffffu) | 0xff000000u; }

/* The toast taken down: the timer removed, the view hidden (and insensitive), the pending delete forgotten. Answers the delete that was pending (commit NULL: none) and its key in key. */
static int (*ut_take(unsigned char *key))(const void *) {
    int (*commit)(const void *) = ut.commit;
    if (ut.timer && ut.view) widget_remove_timer(ut.view, ut.timer);
    ut.timer = 0, ut.down = 0;
    if (ut.view) {
        widget_set_visible(ut.view, 0, 0);
        widget_set_sensitive(ut.view, 0);
    }
    memcpy(key, ut.key, UT_KEY);
    ut.commit = 0, ut.undo_fn = 0;
    memset(ut.key, 0, sizeof ut.key);
    return commit;
}

static int ut_commit(void) {
    unsigned char key[UT_KEY];
    int (*commit)(const void *) = ut_take(key);
    return commit ? commit(key) : 1;
}

void ut_flush(void) { ut_commit(); }

void ut_closing(void *win) {
    if (win && win == ut.win) ut_commit();
}

static int ut_gone(void *ctx, void *e) {
    (void)e;
    if (ut.view != ctx) return RET_OK;
    ut.timer = 0, ut.view = (void *)0; /* (the timer goes with the view) */
    ut_commit();
    memset(&ut, 0, sizeof ut);
    return RET_OK;
}

static int ut_paint(void *ctx, void *e) {
    void *canvas = e ? *(void **)((char *)e + EVENT_PAINT_CANVAS) : (void *)0;
    unsigned dt = time_now_ms() - ut.t0;
    int w = UT_W - 2 * UT_PAD;
    (void)ctx;
    if (!canvas || !ut.commit) return RET_OK;
    m1_capsule(canvas, UT_H, 0, 0, UT_W, UT_H, UT_R, UT_CARD);
    w = dt >= UT_MS ? 0 : (int)((unsigned)w * (UT_MS - dt) / UT_MS);
    if (w > 0) {
        canvas_set_fill_color(canvas, ut_accent());
        canvas_fill_rect(canvas, UT_PAD, UT_BAR_Y, w, UT_BAR_H);
    }
    return RET_OK;
}

static int ut_tick(const void *timer) {
    void *wm = window_manager();
    (void)timer;
    if (!ut.commit) return RET_REMOVE;
    if (time_now_ms() - ut.t0 >= UT_MS || !m1_screen_lit() || !wm || window_manager_get_top_main_window(wm) != ut.win) {
        int lit = m1_screen_lit(), front = wm && window_manager_get_top_main_window(wm) == ut.win;
        ut.timer = 0; /* (RET_REMOVE ends it) */
        if (!ut_commit() && lit && front) pod_toast(TR("Storage unavailable"));
        return RET_REMOVE;
    }
    widget_invalidate_force(ut.view, (void *)0);
    return RET_REPEAT;
}

static int ut_in_undo(void *e) {
    int pt[2];
    pt[0] = I(e, PE_X), pt[1] = I(e, PE_Y);
    widget_to_local(ut.view, pt);
    return pt[0] >= UT_W - UT_BTN_W && pt[0] < UT_W && pt[1] >= 0 && pt[1] < UT_H;
}

static int ut_on_down(void *ctx, void *e) {
    (void)ctx;
    ut.down = e && ut.commit && ut_in_undo(e);
    if (ut.down) m1_tap_at(&ut.tap, e);
    return RET_STOP;
}

static int ut_on_up(void *ctx, void *e) {
    unsigned char key[UT_KEY];
    void (*undo)(const void *) = ut.undo_fn;
    (void)ctx;
    if (!ut.down || !e || !ut.commit || !m1_tap_near(&ut.tap, e) || !ut_in_undo(e)) {
        ut.down = 0;
        return RET_STOP;
    }
    ut_take(key);
    if (undo) undo(key);
    return RET_STOP;
}

static int ut_on_abort(void *ctx, void *e) {
    (void)ctx;
    (void)e;
    ut.down = 0;
    return RET_OK;
}

/* The view on win: the one made before when it is on win, else made (one on another window is destroyed first; it is not running a callback of its own now). */
static int ut_make(void *win) {
    void *v;
    if (ut.view && ut.win == win) return 1;
    if (ut.view) {
        v = ut.view;
        ut_gone(v, (void *)0);
        widget_destroy(v);
    }
    memset(&ut, 0, sizeof ut);
    v = view_create(win, 0, 0, UT_W, UT_H);
    if (!v) return 0;
    if (!widget_on(v, EVT_DESTROY, (void *)ut_gone, v)) {
        widget_destroy(v);
        return 0;
    }
    ut.win = win, ut.view = v;
    widget_set_name(v, "pod_undotoast");
    ut.msg = label_create(v, UT_PAD, 0, UT_W - UT_PAD - UT_BTN_W, UT_H - UT_BAR_H);
    ut.undo = label_create(v, UT_W - UT_BTN_W, 0, UT_BTN_W - UT_PAD, UT_H - UT_BAR_H);
    if (!ut.msg || !ut.undo || !widget_on(v, EVT_BEFORE_PAINT, (void *)ut_paint, v) ||
        !widget_on(v, EVT_POINTER_DOWN, ut_on_down, v) || !widget_on(v, EVT_POINTER_UP, ut_on_up, v) ||
        !widget_on(v, EVT_POINTER_ABORT, ut_on_abort, v)) {
        ut_gone(v, (void *)0);
        widget_destroy(v);
        return 0;
    }
    widget_set_sensitive(ut.msg, 0);
    widget_set_sensitive(ut.undo, 0);
    ut_style(ut.msg, "font_size", UT_TEXT_PX);
    ut_style(ut.msg, "text_color", UT_INK);
    ut_style(ut.undo, "font_size", UT_TEXT_PX);
    widget_set_visible(v, 0, 0);
    widget_set_sensitive(v, 0);
    return 1;
}

/* label w holds `pre name post`, the name cut (with "...") until the whole is at most room px wide. */
static void ut_fit(void *w, const char *pre, unsigned npre, const char *name, const char *post, int room) {
    char buf[UT_KEY * 2];
    unsigned n = strlen(name), all = n;
    for (;;) {
        unsigned k = 0, i;
        for (i = 0; i < npre && k < sizeof buf - 1; ++i) buf[k++] = pre[i];
        for (i = 0; i < n && k < sizeof buf - 1; ++i) buf[k++] = name[i];
        for (i = 0; n < all && i < 3 && k < sizeof buf - 1; ++i) buf[k++] = '.';
        for (i = 0; post[i] && k < sizeof buf - 1; ++i) buf[k++] = post[i];
        buf[k] = 0;
        widget_set_text_utf8(w, buf);
        if (!n || m1_text_w(w, widget_get_text(w)) <= room) return;
        while (n && m1_utf8_cont(name, --n)) {
        }
        while (n && name[n - 1] == ' ') --n;
    }
}

int ut_offer(void *win, const char *name, int (*commit)(const void *key), void (*undo)(const void *key),
             const void *key, unsigned n) {
    const char *f = TR("Deleted “%s”"), *s;
    unsigned wn, h, tw;
    int room, mw;
    if (!win || !commit || !undo || n > UT_KEY || home_off()) return 0;
    ut_flush(); /* (another toast's delete happens now) */
    if (!ut_make(win)) return 0;
    for (s = f; *s && !(s[0] == '%' && s[1] == 's'); ++s) {
    }
    widget_set_text_utf8(ut.undo, TR("Undo"));
    ut_style(ut.undo, "text_color",
             (pal_accent_ink() & 0xffffffu) | 0xff000000u); /* (text: the accent's darker twin in Light) */
    tw = (unsigned)m1_text_w(ut.undo, widget_get_text(ut.undo));
    if ((int)tw <= 0 || tw > UT_BTN_W - UT_PAD) tw = UT_BTN_W - UT_PAD;
    widget_move(ut.undo, UT_W - UT_PAD - (int)tw - 1, 0);
    widget_resize(ut.undo, (int)tw + 2, UT_H - UT_BAR_H);
    room = UT_W - UT_PAD - UT_GAP - (int)tw - UT_PAD;
    ut_fit(ut.msg, f, (unsigned)(s - f), name ? name : "", *s ? s + 2 : "", room);
    mw = m1_text_w(ut.msg, widget_get_text(ut.msg)); /* the label as wide as its text: its alignment does not matter */
    widget_resize(ut.msg, mw > 0 && mw < room ? mw + 2 : room, UT_H - UT_BAR_H);
    wn = (unsigned)*(int *)((char *)win + W_W), h = (unsigned)*(int *)((char *)win + W_H);
    widget_move(ut.view, ((int)wn - UT_W) / 2, (int)h - UT_H - UT_BOTTOM);
    if (widget_count_children(win) > 1 && widget_get_child(win, widget_count_children(win) - 1) != ut.view)
        widget_restack(ut.view, widget_count_children(win) - 1);
    ut.timer = widget_add_timer(ut.view, ut_tick, UT_FRAME_MS);
    if (!ut.timer) return 0;
    memset(ut.key, 0, sizeof ut.key);
    memcpy(ut.key, key, n);
    ut.commit = commit, ut.undo_fn = undo, ut.t0 = time_now_ms();
    widget_set_visible(ut.view, 1, 0);
    widget_set_sensitive(ut.view, 1);
    widget_invalidate_force(ut.view, (void *)0);
    return 1;
}
