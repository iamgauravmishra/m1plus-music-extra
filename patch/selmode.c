/* The multi-select every page shares: see patch/selmode.h and docs/modules/selmode.md.
 *
 * Copyright (c) 2026 Xin. MIT licence (see LICENSE).
 */
#include "offsets.inc"
#include "stock.h"
#include "common.h"
#include "grid.h"
#include "azlist.h"
#include "i18n.h"
#include "selmode.h"

static int sm_can(const m1_sel_t *s, int i) { return !s->can || s->can(s->ctx, i); }

int m1_sel_init(m1_sel_t *s, void *win, void *back, void *title, void *btn_selall, void *bar, void *pill0, void *pill1,
                int (*can)(void *ctx, int i), void *ctx) {
    memset(s, 0, sizeof *s);
    s->back = back, s->title = title, s->btn_selall = btn_selall, s->bar = bar;
    s->pill[0] = pill0, s->pill[1] = pill1;
    s->can = can, s->ctx = ctx;
    s->win = win ? widget_get_window(win) : (void *)0;
    return m1_make_marks(win, s->mark);
}

void m1_sel_free(m1_sel_t *s) {
    int i;
    if (s->own) free(s->bits);
    s->bits = (unsigned char *)0, s->count = s->nsel = s->nmark = 0, s->own = 0;
    for (i = 0; i < 2; ++i) {
        if (s->mark[i]) bitmap_destroy(s->mark[i]);
        s->mark[i] = (void *)0;
    }
}

static void sm_count(m1_sel_t *s) {
    unsigned i;
    s->nsel = s->nmark = 0;
    for (i = 0; i < s->count; ++i)
        if (sm_can(s, (int)i)) ++s->nmark;
}

int m1_sel_reset(m1_sel_t *s, unsigned count) {
    if (s->own) free(s->bits);
    s->bits = (unsigned char *)0, s->own = 0, s->count = s->nsel = s->nmark = 0;
    if (!count) return 1;
    s->bits = calloc((count + 7) / 8, 1);
    if (!s->bits) return 0;
    s->own = 1, s->count = count;
    sm_count(s);
    return 1;
}

int m1_sel_bind(m1_sel_t *s, unsigned char *bits, unsigned count) {
    if (s->own) free(s->bits);
    s->bits = bits, s->own = 0, s->count = count;
    if (bits) memset(bits, 0, (count + 7) / 8);
    sm_count(s);
    return bits != (unsigned char *)0;
}

void m1_sel_clear(m1_sel_t *s) {
    if (s->bits) memset(s->bits, 0, (s->count + 7) / 8);
    s->nsel = 0;
}

int m1_sel_is(const m1_sel_t *s, int i) {
    return s->bits && i >= 0 && (unsigned)i < s->count && (s->bits[i >> 3] >> (i & 7) & 1);
}

/* The tick fade's repaints: the window while it runs; then once more, and the timer ends. */
/* The fade's length: one tick, or Select All's ripple (its last row starts SEL_RIPPLE_ROWS steps late). */
static unsigned sm_len(const m1_sel_t *s) {
    return SEL_TICK_MS + (s->fade_i < 0 ? SEL_RIPPLE_ROWS * SEL_RIPPLE_STEP_MS : 0);
}

static int sm_tick(const void *timer) {
    m1_sel_t *s = *(m1_sel_t *const *)((const char *)timer + TIMER_CTX);
    if (s->fade_t0 && (int)(time_now_ms() - s->fade_t0) >= (int)sm_len(s)) s->fade_t0 = 0;
    if (s->win) widget_invalidate_force(s->win, (void *)0);
    if (s->fade_t0) return RET_REPEAT;
    s->fade_timer = 0;
    return RET_REMOVE;
}

int m1_sel_toggle(m1_sel_t *s, int i) {
    if (!s->bits || i < 0 || (unsigned)i >= s->count || !sm_can(s, i)) return 0;
    s->bits[i >> 3] ^= (unsigned char)(1 << (i & 7));
    s->nsel += m1_sel_is(s, i) ? 1 : (unsigned)-1;
    s->fade_t0 = 0;
    if (m1_sel_is(s, i) && s->win) { /* marked: its tick fades in */
        s->fade_i = i, s->fade_t0 = time_now_ms() | 1;
        if (!s->fade_timer) s->fade_timer = widget_add_timer(s->win, sm_tick, M1_FADE_MS);
        if (!s->fade_timer) s->fade_t0 = 0; /* (no timer: at once) */
    }
    return 1;
}

static int m1_sel_every(const m1_sel_t *s) { return s->nmark && s->nsel >= s->nmark; }

void m1_sel_move(m1_sel_t *s, int from, int to) {
    unsigned char *b = s->bits;
    int i, step = to > from ? 1 : -1, keep;
    if (!b || from < 0 || to < 0 || from >= (int)s->count || to >= (int)s->count) return;
#define SM_BIT(i) ((b[(i) >> 3] >> ((i) & 7)) & 1)
#define SM_SETBIT(i, v) (b[(i) >> 3] = (unsigned char)((b[(i) >> 3] & ~(1 << ((i) & 7))) | ((v) << ((i) & 7))))
    keep = SM_BIT(from);
    for (i = from; i != to; i += step) SM_SETBIT(i, SM_BIT(i + step));
    SM_SETBIT(to, keep);
#undef SM_BIT
#undef SM_SETBIT
}

void m1_sel_toggle_all(m1_sel_t *s) {
    if (!s->bits) return;
    s->nsel = m1_sel_all_can(s->bits, s->count, s->nsel, s->nmark, s->can, s->ctx);
    s->fade_t0 = 0;
    if (s->win) { /* all marked: the ticks fade in, rippling down the rows in view; none (Deselect All): they fade out, rippling up from the bottom row in view */
        s->fade_i = s->nsel ? -1 : -2, s->rip_lo = 0x7fffffff, s->fade_t0 = time_now_ms() | 1;
        if (!s->fade_timer) s->fade_timer = widget_add_timer(s->win, sm_tick, M1_FADE_MS);
        if (!s->fade_timer) s->fade_t0 = 0; /* (no timer: at once) */
    }
}

void m1_selall_fit(void *btn) {
    const unsigned *t = widget_get_text(btn);
    int w = (t && *t ? m1_text_w(btn, t) : 0) + 2 * SG_SELALL_PAD;
    widget_move(btn, SG_SELALL_R - w, SG_SELALL_Y);
    widget_resize(btn, w, SG_SELALL_H);
}

void m1_sel_head(m1_sel_t *s) {
    char buf[64];
    int i, any = s->nsel != 0;
    if (!s->on) return;
    if (any) {
        m1_fmt(buf, sizeof buf, TR("%d Selected"), (int)s->nsel);
        widget_set_text_utf8(s->title, buf);
    } else
        widget_set_text_utf8(s->title, TR("Select Items"));
    widget_set_tr_text(s->btn_selall, m1_sel_every(s) ? "Deselect All" : "Select All");
    m1_selall_fit(s->btn_selall);
    for (i = 0; i < 2; ++i)
        if (s->pill[i]) { /* enable picks the disable style (dimmed glyph and label); sensitive drops the taps */
            widget_set_prop_int(s->pill[i], "enable", any);
            widget_set_sensitive(s->pill[i], any);
        }
}

void m1_sel_enter(m1_sel_t *s, int on, int off_end) {
    s->on = on;
    m1_sel_clear(s);
    m1_show(s->btn_selall, on);
    m1_show(s->bar, on);
    grid_icons(s->back, on ? "ah_nav_close" : "ah_nav_back", on ? "ah_nav_close_down" : "ah_nav_back_down");
    grid_title_end(s->title, on ? SG_SELALL_X : off_end);
    m1_sel_head(s);
}

void m1_sel_paint(const m1_sel_t *s, void *canvas, int i, int y, int rh, int w, int mark_x, int view_h) {
    if (!s->on || !s->mark[0] || !sm_can(s, i)) return;
    unsigned dt = time_now_ms() - s->fade_t0, saved, late;
    if ((int)dt < 0) dt = 0; /* (the start is the clock | 1: a frame in that same millisecond) */
    if (m1_sel_is(s, i)) az_fill_h(canvas, 0, y, y + rh - 1, w, LIST_SEL_FILL, view_h);
    if (s->fade_t0 && (s->fade_i == -1 ? m1_sel_is(s, i) : s->fade_i == -2 && !m1_sel_is(s, i))) {
        /* Select All: this row's fade starts a step per row below the top; Deselect All: a step per row above the bottom row in view */
        int k;
        if (s->rip_lo == 0x7fffffff)
            ((m1_sel_t *)s)->rip_lo =
                i; /* (the rows are painted top down: the first is the top, fixed for the ripple, so a scroll does not restart it) */
        k = s->fade_i == -1 ? i - s->rip_lo : s->rip_lo + (rh > 0 ? view_h / rh : 1) - 1 - i;
        if (k < 0) k = 0;
        if (k > SEL_RIPPLE_ROWS) k = SEL_RIPPLE_ROWS;
        late = (unsigned)k * SEL_RIPPLE_STEP_MS;
        dt = dt > late ? dt - late : 0;
    }
    if (s->fade_t0 && s->fade_i == -2 && !m1_sel_is(s, i) &&
        dt < SEL_TICK_MS) { /* Deselect All: the tick over the ring fading out (eased in) */
        unsigned left = (SEL_TICK_MS - dt) * 255 / SEL_TICK_MS;
        grid_mark_draw(canvas, s->mark[0], mark_x, y + (rh - SG_MARK) / 2, view_h);
        saved = grid_alpha_push(canvas, left * left / 255);
        grid_mark_draw(canvas, s->mark[1], mark_x, y + (rh - SG_MARK) / 2, view_h);
        grid_reveal_end(canvas, saved);
        return;
    }
    if (s->fade_t0 && (i == s->fade_i || s->fade_i == -1) && m1_sel_is(s, i) &&
        dt < SEL_TICK_MS) { /* just marked: the ring, the tick over it fading in (eased out) */
        unsigned left = (SEL_TICK_MS - dt) * 255 / SEL_TICK_MS;
        grid_mark_draw(canvas, s->mark[0], mark_x, y + (rh - SG_MARK) / 2, view_h);
        saved = grid_alpha_push(canvas, 255 - left * left / 255 * left / 255);
        grid_mark_draw(canvas, s->mark[1], mark_x, y + (rh - SG_MARK) / 2, view_h);
        grid_reveal_end(canvas, saved);
        return;
    }
    grid_mark_draw(canvas, s->mark[m1_sel_is(s, i)], mark_x, y + (rh - SG_MARK) / 2, view_h);
}
