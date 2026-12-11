/* The Home cascade: when the menu opens as Home (at start-up and after the swipe up to Home), the rows and tiles on screen rise into place one after another
 * and the mini player fades in last (docs/modules/menu.md "Home cascade").
 *
 * hca_start(win) runs as the Home instance opens (patch/home.c home_menu_opened, after the sections started). It clears every candidate at once, so the first
 * frame shows none of them: the shown rows of the list, the shown section cards, the shown tiles of the two tiled sections (Pins, Recently Played) and the
 * mini player. The window's first tick (M1_FADE_MS) takes their places from the layout and puts them in order, top to bottom and left to right. One that
 * starts below the list's foot is shown at once, in place. The others rise HCA_RISE_PX into place while their opacity eases from 0 to 255 over HCA_ROW_MS
 * (cubic ease out), HCA_STEP_MS apart, the step shortened so the last starts by HCA_FIRST_MS + HCA_SPAN_MS; the mini player fades in over HCA_PILL_MS,
 * HCA_PILL_GAP_MS after the last row started. Nothing is insensitive: a tap works from the first frame.
 *
 * One widget timer on the window, so it ends with it. A layout that moves an item meanwhile stops its rise (it keeps fading, at the layout's place), as the
 * cards' fades do (patch/common.c m1_card_in). Every item ends at full opacity, also when the clock jumps (HCA_STALE_MS).
 */
#include "offsets.inc"
#include "stock.h"
#include "common.h"
#include "entries.h"

static struct {
    void *win, *pill;
    void *item[HCA_MAX];
    int y[HCA_MAX], ylast[HCA_MAX], delay[HCA_MAX], n, placed, pill_delay, tries;
    unsigned t0;
} hca __attribute__((section(".scratch")));

/* 0..256 eased out (1 - (1 - t)^3) for dt of len ms. */
static unsigned hca_ease(unsigned dt, unsigned len) {
    unsigned left;
    if (dt >= len) return 256;
    left = (len - dt) * 256 / len;
    return 256 - left * left / 256 * left / 256;
}

static void hca_add(void *w) {
    if (!w || hca.n >= HCA_MAX || !widget_get_visible(w)) return;
    hca.item[hca.n++] = w;
    widget_set_opacity(w, 0);
}

/* The candidates: the shown children of the list's scroll view, the two tiled sections by their shown tiles. */
static void hca_collect(void *win) {
    void *sv = widget_lookup(win, "pod_scrollview", 1), *pins = widget_lookup(win, "pod_pins", 1),
         *shelf = widget_lookup(win, "pod_shelf", 1), *pad = widget_lookup(win, "pod_pad", 1), *c;
    unsigned i, j, n = sv ? widget_count_children(sv) : 0;
    for (i = 0; i < n; ++i) {
        c = widget_get_child(sv, i);
        if (!c || c == pad || !widget_get_visible(c))
            continue; /* (the spacer under the last row has nothing to show) */
        if (c == pins || c == shelf) {
            unsigned k = widget_count_children(c);
            for (j = 0; j < k; ++j) hca_add(widget_get_child(c, j));
        } else
            hca_add(c);
    }
}

/* An item's top in the list's coordinates (a tile's is its section's plus its own). */
static int hca_top(void *w, void *sv) {
    void *p = *(void **)((char *)w + W_PARENT);
    int y = widget_get_prop_int(w, "y", 0);
    return p && p != sv ? y + widget_get_prop_int(p, "y", 0) : y;
}

/* The first tick: the places from the layout, the order, the delays; an item below the list's foot is shown at once. 0 while the layout has not run. */
static int hca_place(void) {
    void *sv = widget_lookup(hca.win, "pod_scrollview", 1), *lv = widget_lookup(hca.win, "pod_listview", 1);
    int foot = lv ? widget_get_prop_int(lv, "h", WIN_H) : WIN_H, top[HCA_MAX], i, j, k, step, laid = 0;
    for (i = 0; i < hca.n; ++i) {
        top[i] = hca_top(hca.item[i], sv);
        if (top[i]) laid = 1;
    }
    if (!laid && hca.n > 1 && ++hca.tries < HCA_WAIT_TICKS) return 0;
    for (i = 1; i < hca.n; ++i) /* top to bottom, then left to right (a few dozen items: insertion) */
        for (j = i; j > 0; --j) {
            int a = top[j - 1], b = top[j];
            int xa = widget_get_prop_int(hca.item[j - 1], "x", 0), xb = widget_get_prop_int(hca.item[j], "x", 0);
            void *w;
            if (a < b || (a == b && xa <= xb)) break;
            top[j - 1] = b, top[j] = a;
            w = hca.item[j - 1], hca.item[j - 1] = hca.item[j], hca.item[j] = w;
        }
    for (i = k = 0; i < hca.n; ++i) {
        if (top[i] >= foot) {
            widget_set_opacity(hca.item[i], 255);
            hca.item[i] = (void *)0;
            continue;
        }
        hca.item[k] = hca.item[i], ++k;
    }
    hca.n = k;
    step = hca.n > 1 ? HCA_SPAN_MS / (hca.n - 1) : HCA_STEP_MS;
    if (step > HCA_STEP_MS) step = HCA_STEP_MS;
    for (i = 0; i < hca.n; ++i) {
        hca.delay[i] = HCA_FIRST_MS + step * i;
        hca.y[i] = hca.ylast[i] = widget_get_prop_int(hca.item[i], "y", 0);
        widget_move(hca.item[i], widget_get_prop_int(hca.item[i], "x", 0), hca.y[i] + HCA_RISE_PX);
        hca.ylast[i] += HCA_RISE_PX;
    }
    hca.pill_delay = (hca.n ? hca.delay[hca.n - 1] : HCA_FIRST_MS) + HCA_PILL_GAP_MS;
    hca.placed = 1;
    return 1;
}

/* Every item at full opacity and at its place (unless a layout moved it). */
static void hca_end(void) {
    int i;
    for (i = 0; i < hca.n; ++i) {
        void *w = hca.item[i];
        widget_set_opacity(w, 255);
        if (hca.placed && widget_get_prop_int(w, "y", 0) == hca.ylast[i] && hca.ylast[i] != hca.y[i])
            widget_move(w, widget_get_prop_int(w, "x", 0), hca.y[i]);
    }
    if (hca.pill) widget_set_opacity(hca.pill, 255);
    hca.n = 0, hca.pill = (void *)0, hca.win = (void *)0;
}

static int hca_tick(const void *timer) {
    void *win = *(void *const *)((const char *)timer + TIMER_CTX);
    unsigned dt, e;
    int i, live = 0, y;
    if (win != hca.win) return RET_REMOVE;
    dt = time_now_ms() - hca.t0;
    if ((int)dt < 0 || dt > HCA_STALE_MS) {
        hca_end();
        return RET_REMOVE;
    }
    if (!hca.placed && !hca_place()) return RET_REPEAT;
    for (i = 0; i < hca.n; ++i) {
        void *w = hca.item[i];
        int t = (int)dt - hca.delay[i];
        if (t < 0) {
            live = 1;
            continue;
        }
        e = hca_ease((unsigned)t, HCA_ROW_MS);
        if (e < 256) live = 1;
        widget_set_opacity(w, (int)(e * 255 / 256));
        if (widget_get_prop_int(w, "y", 0) != hca.ylast[i]) continue; /* a layout moved it: no rise */
        y = hca.y[i] + (int)((256 - e) * HCA_RISE_PX / 256);
        if (y != hca.ylast[i]) widget_move(w, widget_get_prop_int(w, "x", 0), y), hca.ylast[i] = y;
    }
    if (hca.pill) {
        int t = (int)dt - hca.pill_delay;
        e = t < 0 ? 0 : hca_ease((unsigned)t, HCA_PILL_MS);
        if (e < 256) live = 1;
        widget_set_opacity(hca.pill, (int)(e * 255 / 256));
    }
    if (live) return RET_REPEAT;
    hca_end();
    return RET_REMOVE;
}

void hca_start(void *win) {
    void *pill;
    if (!win) return;
    if (hca.win) hca_end(); /* (another Home instance's cascade: its items as they were) */
    memset(&hca, 0, sizeof hca);
    hca.win = win;
    hca_collect(win);
    pill = widget_lookup(win, "pod_minibar", 1);
    if (pill && widget_get_visible(pill)) hca.pill = pill, widget_set_opacity(pill, 0);
    hca.t0 = time_now_ms();
    if (!widget_add_timer(win, hca_tick, M1_FADE_MS)) hca_end(); /* no timer: all at once, as before */
}
