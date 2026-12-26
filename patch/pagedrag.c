/* The close drag of a page that rises from the bottom (patch/pagedrag.h, docs/modules/nowplaying.md "Close drag").
 *
 * Copyright (c) 2026 Xin. MIT licence (see LICENSE).
 */
#include "offsets.inc"
#include "stock.h"
#include "common.h"
#include "pagedrag.h"

void dg_under_free(dg_t *p) {
    if (!p->under) return;
    p->under = 0;
    bitmap_destroy(p->ubmp);
    memset(p->ubmp, 0, sizeof p->ubmp);
}

/* The colour of the picture's row y if the whole row has one, else black: the status bar over the page beneath (an album page's tint goes on into the bar). */
static unsigned dg_under_row(dg_t *p, int y) {
    static const unsigned char at[4][4] = BITMAP_RGBA_AT;
    unsigned format = (unsigned)(*(unsigned short *)((char *)p->ubmp + BITMAP_FORMAT)) - 1u, x, v, c = 0;
    const unsigned char *b = format < 4 ? bitmap_lock_buffer_for_read(p->ubmp) : (const unsigned char *)0;
    if (!b) return 0;
    b += (unsigned)y * bitmap_get_line_length(p->ubmp);
    for (x = 0; x < SCREEN_W; ++x, b += 4) {
        v = b[at[format][0]] | (unsigned)b[at[format][1]] << 8 | (unsigned)b[at[format][2]] << 16;
        if (x && v != c) {
            c = 0;
            break;
        }
        c = v;
    }
    bitmap_unlock_buffer(p->ubmp);
    return c;
}

/* The page beneath this one, for the rows a close drag uncovers: the picture every window slide takes of it (window_manager_snap_prev_window: the whole screen, with that page painted at
 * its place into a canvas of its own). Taken as the drag first moves the page and freed when the page is back in its place or gone, so the memory is held only meanwhile. Not taken
 * while anything is over this window, and not kept when stock could not make it: the window's own colour then shows above the content, and the close is a tap's. */
static void dg_under_take(dg_t *p) {
    void *wm = window_manager(), *w = (void *)0;
    unsigned n = wm ? widget_count_children(wm) : 0;
    if (p->under || !p->uok || m1_sliding() || !n || widget_get_child(wm, --n) != p->win ||
        *(void **)((char *)wm + WM_HIGHLIGHTER))
        return;
    for (; n && !w; --n) { /* the nearest page under this one that shows, as a slide picks it */
        w = widget_get_child(wm, n - 1);
        if (!widget_is_normal_window(w) || !widget_get_visible(w)) w = (void *)0;
    }
    if (!w) return;
    p->uy = widget_get_prop_int(p->win, "y", 0);
    memset(p->ubmp, 0, sizeof p->ubmp);
    window_manager_snap_prev_window(wm, w, p->ubmp);
    p->under = 1;
    if (p->ubmp[0] != SCREEN_W || p->ubmp[1] != SCREEN_H || p->uy < 0 || p->uy + NP_WIN_H > SCREEN_H)
        dg_under_free(p);
    else if (p->under_rgb)
        p->under_rgb(dg_under_row(p, p->uy));
}

/* The rows above a page that is on its way show the page beneath: painted after the window's children, whose content starts p->coff px lower. */
void dg_paint(dg_t *p, void *e) {
    void *canvas = e ? *(void **)((char *)e + EVENT_PAINT_CANVAS) : (void *)0;
    int src[4], dst[4];
    if (!p->under || !p->coff || !canvas) return;
    src[0] = dst[0] = dst[1] = 0, src[1] = p->uy;
    src[2] = dst[2] = SCREEN_W, src[3] = dst[3] = p->coff;
    canvas_draw_image(canvas, p->ubmp, src, dst);
}

void dg_put(dg_t *p, int off) {
    if (off < 0) off = 0;
    if (off > NP_WIN_H) off = NP_WIN_H;
    if (off == p->coff || !p->move) return;
    if (!p->coff) dg_under_take(p);
    p->coff = off;
    widget_move(p->move, 0, off);
}

/* The page is in its place: the picture goes, and the page has its own again (its status bar). */
static void dg_home(dg_t *p) {
    dg_put(p, 0);
    if (!p->under) return;
    dg_under_free(p);
    if (p->home) p->home();
}

static void dg_shut(dg_t *p) {
    p->cshut = time_now_ms() | 1;
    p->shut();
}

int dg_frame(dg_t *p) {
    unsigned el;
    if (!p->win || !p->ctimer) return RET_OK;
    el = time_now_ms() - p->ct0;
    dg_put(p, p->cfrom + (p->cto - p->cfrom) * (int)m1_ease(el, p->cms) / 256);
    if (p->coff != p->cto) return RET_REPEAT; /* (the ease gets there by p->cms at the latest) */
    p->ctimer = 0; /* RET_OK ends this timer */
    if (p->cto)
        dg_shut(p);
    else
        dg_home(p);
    return RET_OK;
}

void dg_back(dg_t *p, int animate) {
    m1_timer_stop(&p->ctimer);
    p->cshut = 0;
    if (animate && p->coff) {
        p->cfrom = p->coff, p->cto = 0, p->cms = NP_CLOSE_BACK_MS, p->ct0 = time_now_ms();
        if ((p->ctimer = timer_add(p->frame, (void *)0, NP_FRAME_MS)) != 0) return;
    }
    dg_home(p);
}

/* The page goes on down from where the finger left it: the drop a tap gives (M1_DROP: the page's height in NP_DROP_MS, cubic out), joined where that drop is p->coff down. The page
 * paints it itself, so nothing waits at the release for new pictures; the close comes at the end (no frame timer: at once). */
static void dg_on(dg_t *p) {
    unsigned el = 0;
    while (el < NP_DROP_MS && NP_WIN_H * (int)m1_ease(el, NP_DROP_MS) / 256 < p->coff) ++el;
    p->cfrom = 0, p->cto = NP_WIN_H, p->cms = NP_DROP_MS, p->ct0 = time_now_ms() - el;
    if (!(p->ctimer = timer_add(p->frame, (void *)0, NP_FRAME_MS))) dg_shut(p);
}

/* The flick's samples: the reference is the sample before the newest once the newest is NP_FLICK_MS past it. */
void dg_sample(dg_t *p, int y, unsigned t) {
    if (t - p->cvt > NP_FLICK_MS) p->cvy = p->cly, p->cvt = p->clt;
    p->cly = y, p->clt = t;
}

int dg_down(dg_t *p, int x, int y, unsigned t) {
    if (!p->move || p->ctimer || p->cshut || m1_sliding()) return 0;
    p->cdx = x, p->cdy = y;
    p->cly = p->cvy = y, p->clt = p->cvt = t;
    return 1;
}

/* Far (NP_CLOSE_PX) or fast enough (NP_FLICK_PX at NP_FLICK_V px/s over about the last NP_FLICK_MS), the page goes on down and closes, else it eases back up. */
void dg_end(dg_t *p, int y, unsigned t) {
    int dy = y - p->cdy, dt, v;
    dg_sample(p, y, t);
    dt = (int)(t - p->cvt);
    v = dt > 0 ? (y - p->cvy) * 1000 / dt : 0;
    if (dy < NP_CLOSE_PX && (dy < NP_FLICK_PX || v < NP_FLICK_V)) {
        dg_back(p, 1);
    } else if (p->under) {
        dg_on(p);
    } else { /* no picture of the page beneath: a tap's drop, which takes its own of the page in its place */
        dg_put(p, 0);
        dg_shut(p);
    }
}

void dg_stop(dg_t *p) {
    m1_timer_stop(&p->ctimer);
    dg_under_free(p);
}
