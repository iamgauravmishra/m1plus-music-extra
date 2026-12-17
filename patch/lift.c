/* A list row lifted by its handle in an Edit mode (patch/lift.h, docs/modules/selmode.md "Reorder").
 *
 * Copyright (c) 2026 Xin. MIT licence (see LICENSE).
 */
#include "offsets.inc"
#include "stock.h"
#include "scroll.h"
#include "common.h"
#include "grid.h"
#include "lift.h"

static m1_lift_t *lf_cur __attribute__((section(".scratch"))); /* the one lift there can be, for the edge timer */

static void *lf_wl __attribute__((section(".scratch"))); /* the page of widget rows being lifted (wl_float) */

static int lf_off(const m1_lift_t *l) { return grid_sv_off(l->sv); }

int m1_lift_zone(void *view, void *e) {
    int pt[2];
    if (!view || !e) return 0;
    grid_ev_local(view, e, pt);
    return pt[0] >= SG_HANDLE_X && pt[0] < SG_HANDLE_X + SG_HANDLE_W;
}

int m1_lift_vrow(const m1_lift_t *l, int r) { return l->on ? r == l->on - 1 ? r : m1_moved(r, l->on - 1, l->slot) : r; }

int m1_lift_row_at(const m1_lift_t *l, int p) {
    int a = l->on - 1, s = l->slot;
    if (!l->on) return p;
    if (p == s) return -1;
    if (a < s && p >= a && p < s) return p + 1;
    if (s < a && p > s && p <= a) return p - 1;
    return p;
}

/* ---- the glide: one frame timer on l->view (found again by the view's prop m1_lf, as grid_close_* does) while the fill eases in, a neighbour slides or the dropped row lands */

/* 0 .. 256 along len ms from t0 (256: done). */
static unsigned lf_k(unsigned t0, unsigned len) {
    unsigned dt = time_now_ms() - t0;
    if ((int)dt < 0) dt = 0;
    return dt >= len ? 256 : m1_ease(dt, len);
}

static int lf_busy(const m1_lift_t *l) {
    int i;
    if (l->on && lf_k(l->t_lift, M1_LIFT_IN_MS) < 256) return 1;
    if (l->gl && lf_k(l->gl_t0, M1_LIFT_GLIDE_MS) < 256) return 1;
    for (i = 0; i < l->nt; i++)
        if (lf_k(l->tr[i].t, M1_LIFT_SLIDE_MS) < 256) return 1;
    return 0;
}

/* The timer removed: every row in its place (a drop not yet landed keeps its slides for m1_lift_glide; without the timer they move nothing). */
static void lf_anim_stop(m1_lift_t *l) {
    if (l->at && l->view) widget_remove_timer(l->view, l->at);
    l->at = 0, l->gl = 0;
    if (!l->drop) l->nt = 0;
}

/* The rows that move, repainted: the positions the slides cross and the floating row's way (window y, the list's top 0); a page of widget rows places them itself (moved). */
static void lf_inval(m1_lift_t *l) {
    int off = lf_off(l), y0 = 1 << 20, y1 = -(1 << 20), i, r[4], h = widget_get_prop_int(l->sv, "h", GRID_VIEW_H);
    for (i = 0; i < l->nt; i++) {
        int lo = l->tr[i].s0 < l->tr[i].s1 ? l->tr[i].s0 : l->tr[i].s1,
            hi = l->tr[i].s0 < l->tr[i].s1 ? l->tr[i].s1 : l->tr[i].s0;
        if (l->top + lo * l->row - off < y0) y0 = l->top + lo * l->row - off;
        if (l->top + (hi + 1) * l->row - off > y1) y1 = l->top + (hi + 1) * l->row - off;
    }
    if (m1_lift_fl(l)) {
        int a = m1_lift_y(l), b = l->gl ? l->gl_y0 - off : a;
        if (l->gl && l->top + (l->gl - 1) * l->row - off < a) a = l->top + (l->gl - 1) * l->row - off;
        if (b < a) i = a, a = b, b = i;
        if (a < y0) y0 = a;
        if (b + l->row > y1) y1 = b + l->row;
    }
    if (y0 < 0) y0 = 0;
    if (y1 > h) y1 = h;
    if (y1 <= y0) return;
    r[0] = 0, r[1] = y0, r[2] = widget_get_prop_int(l->sv, "w", 320), r[3] = y1 - y0;
    widget_invalidate_force(l->sv, r);
}

static int lf_anim_tick(const void *timer) {
    void *view = *(void *const *)((const char *)timer + TIMER_CTX);
    m1_lift_t *l = (m1_lift_t *)(unsigned)widget_get_prop_int(view, "m1_lf", 0);
    if (!l || l->view != view || !l->at) return RET_REMOVE;
    if (!m1_screen_lit() || !lf_busy(l)) { /* done (or a dark screen): the last frame is the rows in their places */
        l->at = 0; /* (removed by the return) */
        lf_anim_stop(l);
        if (l->moved) l->moved();
        grid_sv_redraw(l->sv);
        return RET_REMOVE;
    }
    if (l->moved)
        l->moved();
    else
        lf_inval(l);
    return RET_REPEAT;
}

/* The frame timer, when there is none yet (0: refused or a dark screen: the rows are in their places at once). */
static unsigned lf_anim_arm(m1_lift_t *l) {
    if (l->at || !l->view || !m1_screen_lit()) return l->at;
    widget_set_prop_int(l->view, "m1_lf", (int)(unsigned)l);
    l->at = widget_add_timer(l->view, lf_anim_tick, M1_FADE_MS);
    return l->at;
}

/* The slot went from s0 to s1: the rows between slide one place (the oldest slide ends where it is going when there are M1_LIFT_NT). */
static void lf_push(m1_lift_t *l, int s0, int s1) {
    int i, k = 0;
    for (i = 0; i < l->nt; i++) /* (the slides that are over go) */
        if (lf_k(l->tr[i].t, M1_LIFT_SLIDE_MS) < 256) l->tr[k++] = l->tr[i];
    l->nt = k;
    if (!lf_anim_arm(l)) {
        l->nt = 0;
        return;
    }
    if (l->nt == M1_LIFT_NT) {
        for (i = 1; i < l->nt; i++) l->tr[i - 1] = l->tr[i];
        l->nt--;
    }
    l->tr[l->nt].s0 = s0, l->tr[l->nt].s1 = s1, l->tr[l->nt].t = time_now_ms();
    l->nt++;
}

/* Row r of the lifted list (not the lifted row): its offset from the slides still running. */
static int lf_tr_dy(const m1_lift_t *l, int r) {
    int i, dy = 0;
    for (i = 0; i < l->nt; i++) {
        unsigned k = lf_k(l->tr[i].t, M1_LIFT_SLIDE_MS);
        int d = m1_moved(r, l->a, l->tr[i].s0) - m1_moved(r, l->a, l->tr[i].s1);
        if (k < 256 && d) dy += d * l->row * (int)(256 - k) / 256;
    }
    return dy;
}

int m1_lift_fl(const m1_lift_t *l) { return l->on ? l->on : l->at ? l->gl : 0; }

int m1_lift_y(const m1_lift_t *l) {
    int off, to, from;
    if (l->on || !l->at || !l->gl) return l->fy - l->grab;
    off = lf_off(l), to = l->top + (l->gl - 1) * l->row - off, from = l->gl_y0 - off;
    return from + (to - from) * (int)lf_k(l->gl_t0, M1_LIFT_GLIDE_MS) / 256;
}

unsigned m1_lift_bg(const m1_lift_t *l) {
    unsigned k = 256, c = SG_FLOAT_BG, out = c & 0xff000000u, sh;
    if (l->at) k = l->on ? lf_k(l->t_lift, M1_LIFT_IN_MS) : 256 - lf_k(l->gl_t0, M1_LIFT_GLIDE_MS);
    if (k >= 256) return c;
    for (sh = 0; sh < 24; sh += 8) out |= ((c >> sh & 0xff) * k / 256) << sh; /* (from black: the list around it) */
    return out;
}

int m1_lift_dy(const m1_lift_t *l, int r) {
    if (!l->at) return 0;
    if (l->on) return r == l->on - 1 ? 0 : lf_tr_dy(l, r);
    if (!l->gl || r == l->gl - 1) return 0;
    return lf_tr_dy(l, l->gl_moved ? m1_moved(r, l->gl_s, l->a) : r); /* (the row's index in the lifted list) */
}

void m1_lift_glide(m1_lift_t *l, int moved) {
    if (!l->drop || l->on) return;
    l->drop = 0;
    if (!moved) lf_push(l, l->gl_s, l->a); /* (the list as it was: the neighbours go back too) */
    if (!lf_anim_arm(l)) {
        l->nt = 0;
        return;
    }
    l->gl_moved = moved != 0, l->gl = (moved ? l->gl_s : l->a) + 1, l->gl_t0 = time_now_ms();
    if (l->moved) l->moved();
    grid_sv_redraw(l->sv);
}

void m1_lift_settle(m1_lift_t *l) {
    if (l->on || !l->at) return;
    lf_anim_stop(l);
    if (l->moved) l->moved();
    grid_sv_redraw(l->sv);
}

/* The slot the lifted row's middle is over (clamped to the list); a new slot slides the rows it crossed. */
static void lf_slot(m1_lift_t *l) {
    int s = l->fy - l->grab + lf_off(l) + l->row / 2 - l->top;
    s = s < 0 ? 0 : s / l->row;
    if (s > l->count - 1) s = l->count - 1;
    if (s != l->slot) lf_push(l, l->slot, s);
    l->slot = s;
}

/* Which way the finger asks the list to scroll: -1 near the top, 1 near the select bar, 0 else; and where one tick takes the list (the offset when it is at an end). */
static int lf_edge_dir(const m1_lift_t *l) {
    return l->fy < SG_EDGE ? -1 : l->fy >= GRID_VIEW_H - SG_BAR_H - SG_EDGE ? 1 : 0;
}
static int lf_edge_to(const m1_lift_t *l, int d) {
    int to = lf_off(l) + d * SG_EDGE_STEP;
    return to < 0 ? 0 : to > l->max ? l->max : to;
}

static int lf_on_edge(const void *unused) {
    m1_lift_t *l = lf_cur;
    int d, to;
    (void)unused;
    if (!l) return RET_OK;
    d = l->on ? lf_edge_dir(l) : 0, to = lf_edge_to(l, d);
    if (!d ||
        to ==
            lf_off(
                l)) { /* not near an edge or at the end of the list: the timer ends (a move near the edge starts it again) */
        l->timer = 0;
        return RET_OK;
    }
    widget_set_prop_int(l->sv, "yoffset", to);
    lf_slot(l);
    if (l->moved) l->moved();
    grid_sv_redraw(l->sv);
    return RET_REPEAT;
}

static void lf_edge_arm(m1_lift_t *l) {
    int d = lf_edge_dir(l);
    if (l->timer || !l->on || !d || lf_edge_to(l, d) == lf_off(l)) return;
    l->timer = timer_add(lf_on_edge, (void *)0, SG_EDGE_MS);
}

void m1_lift_start(m1_lift_t *l, int a, void *e) {
    int pt[2];
    if (lf_cur && lf_cur != l) m1_lift_end(lf_cur, 0);
    l->drop = 0;
    lf_anim_stop(l); /* (a landing still running ends in its place) */
    grid_ev_local(l->view, e, pt);
    l->on = a + 1, l->slot = a, l->a = a, l->grab = pt[1] - (l->top + a * l->row), l->fy = pt[1] - lf_off(l);
    l->t_lift = time_now_ms();
    lf_anim_arm(l); /* (the fill eases in; no timer: it is there at once) */
    l->slide = widget_get_prop_int(l->sv, "yslidable", 1);
    widget_set_prop_int(l->sv, "yslidable", 0);
    lf_cur = l;
    m1_lift_sv = l->sv;
    widget_grab(l->sv,
                l->view); /* (stock refuses it when the list has another grab: the sliding is off all the same) */
    grid_sv_redraw(l->sv);
}

static void lf_follow(m1_lift_t *l, void *e) {
    int pt[2];
    grid_ev_local(l->view, e, pt);
    l->fy = pt[1] - lf_off(l);
    lf_slot(l);
    grid_sv_redraw(l->sv);
}

void m1_lift_follow(m1_lift_t *l, void *e) {
    if (!l->on || !e) return;
    lf_follow(l, e);
    lf_edge_arm(l);
}

/* The touch given back (the frame timer is the caller's). */
static void lf_release(m1_lift_t *l, int repaint) {
    l->on = 0;
    m1_timer_stop(&l->timer);
    if (lf_cur == l) lf_cur = (m1_lift_t *)0;
    if (m1_lift_sv == l->sv) m1_lift_sv = (void *)0;
    if (l->sv) {
        widget_ungrab(l->sv, l->view);
        widget_set_prop_int(l->sv, "yslidable", l->slide);
    }
    if (repaint) grid_sv_redraw(l->sv);
}

void m1_lift_end(m1_lift_t *l, int repaint) {
    int was = l->at != 0;
    lf_anim_stop(l);
    if (l->on)
        lf_release(l, repaint);
    else if (was && repaint)
        grid_sv_redraw(l->sv);
}

int m1_lift_drop(m1_lift_t *l, void *e, int *from, int *to) {
    if (!l->on) return 0;
    if (e && l->view) lf_follow(l, e);
    *from = l->on - 1, *to = l->slot;
    l->gl_s = l->slot, l->gl_y0 = m1_lift_y(l) + lf_off(l), l->drop = 1; /* (m1_lift_glide lands it from here) */
    lf_anim_stop(l); /* (the slides are kept for the landing; until then nothing moves) */
    lf_release(l, 1);
    return *to != *from;
}

/* ---- a page of widget rows (patch/lift.h m1_wl_t) */

#define WL_TOP POD_EXTRAS_HDR_H /* the first shown row: under the first caption */

static void *wl_find(void *win, const char *base, unsigned i) {
    char name[24];
    snprintf(name, sizeof name, "%s%u", base, i);
    return widget_lookup(win, name, 1);
}

/* A caption (tools/pod_ui.py extras_header): at y or parked, shown or hidden, and never sensitive: a touch on it falls to the list. */
static void wl_header(void *w, int y) {
    widget_move(w, 0, y);
    widget_set_visible(w, 1, 0);
    widget_set_sensitive(w, 0);
}

static int wl_height(const m1_wl_t *wl) { return (wl->single ? 1 : 2) * POD_EXTRAS_HDR_H + (int)wl->total * POD_ROW_H; }

/* The y of the row at position pos: the shown ones under the first caption, the hidden ones under the second. */
static int wl_y(const m1_wl_t *wl, unsigned pos) {
    return WL_TOP + (int)pos * POD_ROW_H + (pos < wl->n ? 0 : POD_EXTRAS_HDR_H);
}

static int wl_open(m1_wl_t *wl, void *win, unsigned total, unsigned single) {
    unsigned i;
    memset(wl, 0, sizeof *wl);
    if (total > M1_WL_MAX) return 0;
    for (i = 0; i < total; i++) {
        wl->row[i] = wl_find(win, "pod_row", i);
        wl->mark[i] = wl_find(win, "pod_mark", i);
        wl->handle[i] = wl_find(win, "pod_handle", i);
        wl->dim[i] = wl_find(win, "pod_dim", i);
        if (!wl->row[i] || !wl->mark[i] || !wl->handle[i] || !wl->dim[i])
            goto bad; /* not our asset: leave it as it is */
    }
    for (i = 0; i < 2 - single; i++) wl->cap[i] = wl_find(win, "pod_hdr", i);
    wl->sv = widget_lookup(win, "pod_scrollview", 1);
    if (!wl->cap[0] || (!single && !wl->cap[1]) || !wl->sv) goto bad;
    wl->win = win;
    wl->total = total;
    wl->single = single;
    if (single) wl->n = total;
    return 1;
bad:
    memset(wl, 0, sizeof *wl);
    return 0;
}

int m1_wl_open(m1_wl_t *wl, void *win, unsigned total) { return wl_open(wl, win, total, 0); }
int m1_wl_open_list(m1_wl_t *wl, void *win, unsigned total) { return wl_open(wl, win, total, 1); }

void m1_wl_layout(m1_wl_t *wl, unsigned focus) {
    unsigned pos, k = 0;
    void *seq[M1_WL_MAX + 2];
    wl_header(wl->cap[0], 0);
    seq[k++] = wl->cap[0];
    for (pos = 0; pos < wl->total; pos++) {
        unsigned id = wl->order[pos];
        int on = wl->single ? (int)(wl->on_bits >> id & 1) : pos < wl->n;
        if (!wl->single && pos == wl->n) {
            wl_header(wl->cap[1], WL_TOP + (int)wl->n * POD_ROW_H);
            seq[k++] = wl->cap[1];
        }
        widget_move(wl->row[id], 0, wl_y(wl, pos));
        image_base_set_image(wl->mark[id], on ? "selected" : "unselect");
        widget_set_visible(wl->handle[id], pos < wl->n, 0); /* a picture only: never a touch target */
        widget_set_sensitive(wl->handle[id], 0);
        widget_set_visible(wl->dim[id], !on, 0);
        widget_set_sensitive(wl->dim[id], 0);
        seq[k++] = wl->row[id];
    }
    if (!wl->single && wl->n == wl->total) { /* every row shown: the second caption sits at the end */
        wl_header(wl->cap[1], WL_TOP + (int)wl->total * POD_ROW_H);
        seq[k++] = wl->cap[1];
    }
    for (pos = 0; pos < k; pos++) widget_restack(seq[pos], pos); /* the children in page order: a relayout keeps it */
    {
        int vh = widget_get_prop_int(wl->sv, "h", 0), off = widget_get_prop_int(wl->sv, "yoffset", 0), top = 0,
            max = wl_height(wl) - vh;
        widget_set_prop_int(wl->sv, "virtual_h", wl_height(wl));
        if (focus < wl->total)
            for (pos = 0; pos < wl->total; pos++)
                if (wl->order[pos] == focus) top = wl_y(wl, pos);
        if (vh > 0) {
            if (focus < wl->total) {
                if (top < off) off = top;
                if (top + POD_ROW_H > off + vh) off = top + POD_ROW_H - vh;
            }
            if (off > max) off = max;
            if (off < 0) off = 0;
            widget_set_prop_int(wl->sv, "yoffset", off);
        }
    }
    widget_invalidate_force(wl->win, (void *)0);
}

/* The lift: the rows are widgets, so the page places them (wl_float) after every move of the finger, every tick of the edge timer and every glide frame; the lifted (or landing)
 * row is the last child, over the others; the lifted one is in its pressed look (the stock row's own press: #242426, SG_FLOAT_BG). The glide over: the page laid out again. */
static void wl_float(void) {
    m1_wl_t *wl = (m1_wl_t *)lf_wl;
    m1_lift_t *l;
    int a, p;
    if (!wl) return;
    l = &wl->lift;
    a = m1_lift_fl(l) - 1;
    if (a < 0) {
        if (wl->raised && !l->on) wl->raised = 0, m1_wl_layout(wl, 255);
        return;
    }
    if (!wl->raised) {
        widget_restack(wl->row[wl->order[a]], wl->total + 1);
        wl->raised = 1;
    }
    for (p = 0; p < (int)wl->n; p++)
        widget_move(wl->row[wl->order[p]], 0,
                    p == a ? m1_lift_y(l) + grid_sv_off(wl->sv)
                           : l->top + m1_lift_vrow(l, p) * POD_ROW_H + m1_lift_dy(l, p));
    widget_invalidate_force(wl->win, (void *)0);
}

/* The lift is over: every row back in its place, the lifted one in its normal look. */
static void wl_over(m1_wl_t *wl, unsigned id) {
    widget_set_state(wl->row[id], "normal");
    m1_wl_layout(wl, 255);
}

static void wl_start(m1_wl_t *wl, unsigned id, void *e) {
    unsigned a;
    int max = wl_height(wl) - widget_get_prop_int(wl->sv, "h", 0);
    for (a = 0; a < wl->n && wl->order[a] != id; a++) {
    }
    wl->lift.sv = wl->sv, wl->lift.view = wl->cap[0];
    wl->lift.row = POD_ROW_H, wl->lift.top = WL_TOP, wl->lift.count = (int)wl->n, wl->lift.max = max < 0 ? 0 : max;
    wl->lift.moved = wl_float;
    wl->raised = 0;
    wl->skip = id + 1;
    lf_wl = wl;
    m1_lift_start(&wl->lift, (int)a, e);
}

/* The lifted touch (the scroll_view's own events): a move, the release, an abort. */
static int wl_on_move(void *ctx, void *e) {
    m1_wl_t *wl = ctx;
    if (wl->lift.on) {
        m1_lift_follow(&wl->lift, e);
        wl_float();
    }
    return RET_OK;
}

static int wl_on_up(void *ctx, void *e) {
    m1_wl_t *wl = ctx;
    int from, to;
    unsigned id;
    if (!wl->lift.on) return RET_OK;
    id = wl->order[wl->lift.on - 1];
    if (m1_lift_drop(&wl->lift, e, &from, &to)) {
        if (wl->reorder(from, to)) {
            widget_set_state(wl->row[id], "normal");
            wl->raised = 0;
            m1_lift_glide(&wl->lift, 1); /* (the page laid the rows out in their new places: they glide there) */
            return RET_OK;
        }
    }
    wl_over(wl, id); /* released where it was, or a save that did not run: the row is back */
    wl->raised = 0;
    m1_lift_glide(&wl->lift, 0);
    return RET_OK;
}

static int wl_on_abort(void *ctx, void *e) {
    m1_wl_t *wl = ctx;
    unsigned id;
    (void)e;
    if (!wl->lift.on) return RET_OK;
    id = wl->order[wl->lift.on - 1];
    m1_lift_end(&wl->lift, 0);
    wl_over(wl, id);
    return RET_OK;
}

/* The row's pointer DOWN: in a shown row's handle zone the row lifts at once. */
static int wl_on_touch(void *ctx, void *e) {
    struct m1_wl *wl = *(struct m1_wl **)ctx;
    unsigned id = ((unsigned *)ctx)[1], pos;
    wl->skip = 0;
    m1_lift_settle(&wl->lift); /* (rows still landing: in their places at once, the press goes through) */
    for (pos = 0; pos < wl->n && wl->order[pos] != id; pos++) {
    }
    if (e && pos < wl->n && m1_lift_zone(wl->cap[0], e)) wl_start(wl, id, e);
    return RET_OK;
}

/* A tap on the row (anywhere on it). The click of a press that lifted the row is none. */
static int wl_on_row(void *ctx, void *e) {
    struct m1_wl *wl = *(struct m1_wl **)ctx;
    unsigned id = ((unsigned *)ctx)[1];
    (void)e;
    if (wl->skip == id + 1) {
        wl->skip = 0;
        return RET_OK;
    }
    wl->toggle(id);
    return RET_OK;
}

static int wl_on_destroy(void *ctx, void *e) {
    m1_wl_t *wl = ctx;
    (void)e;
    m1_lift_end(&wl->lift, 0);
    if (lf_wl == wl) lf_wl = 0;
    memset(wl, 0, sizeof *wl);
    return RET_OK;
}

void m1_wl_bind(m1_wl_t *wl) {
    unsigned i;
    for (i = 0; i < wl->total; i++) {
        wl->bind[i].wl = wl, wl->bind[i].id = i;
        widget_on(wl->row[i], EVT_CLICK, wl_on_row, &wl->bind[i]);
        widget_on(wl->row[i], EVT_POINTER_DOWN, wl_on_touch, &wl->bind[i]);
    }
    /* The lift's moves, release and abort are the list's own events: stock's DOWN grabs the row it began on (so m1_lift_start's grab is refused) and that row takes no move once the finger is outside it,
     * while the scroll_view's own emitter gets every one. */
    widget_on(wl->sv, EVT_POINTER_MOVE, wl_on_move, wl);
    widget_on(wl->sv, EVT_POINTER_UP, wl_on_up, wl);
    widget_on(wl->sv, EVT_POINTER_ABORT, wl_on_abort, wl);
    widget_on(wl->win, EVT_DESTROY, wl_on_destroy, wl);
}
