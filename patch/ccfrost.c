/* The frosted glass: Control Center's backdrop, the page under the pull-down blurred as the panel opens, and the Volume page's glass over the page beneath (docs/modules/pulldown.md "Backdrop").
 *
 * Copyright (c) 2026 Xin. MIT licence (see LICENSE).
 * The blur's recipe (a 4 x downsample, three passes of a 7-tap box per axis, a bilinear upsample) and its strength follow upstream M1+ Music 1.14's
 * Control Center (patch/lvcc.c lvcc_blur_rect, MIT, imfing); the code is ours, on stock's picture.
 *
 * The Control Center's glass: the whole page behind the panel, as upstream. When the dialog opens, a one-shot timer (outside any paint) paints the window under it
 * offscreen (widget_take_snapshot_rect: a bitmap of ours; stock's window_manager_snap_prev_window is never called, it would hand our picture to the highlighter) and
 * blurs it in place, dimmed by upstream's 112 / 255. It is drawn at the pull's alpha by the window under the dialog (after its children) when the window manager paints
 * that window, by the dialog (before its panel) when stock's highlighter stands in for it; the window is repainted whole as the pull crosses each of 16 steps.
 * Light Auto switched while the panel is open: the picture is taken again. No window under it, another size or format, or no memory: stock's look.
 * No lcd buffer is read or written.
 */
#include "offsets.inc"
#include "stock.h"
#include "common.h"
#include "ccfrost.h"
#include "grid.h" /* grid_alpha_push / grid_alpha_pop: the glass at its alpha */
#include "palette.h" /* ui_ink: the tint (black, or Light Mode's paper) */

static struct {
    void *dlg; /* the Control Center's dialog while it is open */
    void *below; /* the window under it that the glass pictures (0 none) */
    void *pic; /* our picture of it (widget_take_snapshot_rect), blurred and dimmed in place; ours alone */
    int state; /* 1 while pic is a glass; 2 while its one-shot timer is due */
    int tries; /* pictures it may still ask for (a failed take is not retried on every paint) */
    int lvl; /* the alpha step the window under it was last repainted for (-1 none) */
    int hlb; /* stock's highlighter picture: 0 untouched, 1 refused, 2 blurred */
    unsigned t; /* the tint the glass was made in */
    unsigned id, ip; /* our EVT_DESTROY and EVT_AFTER_PAINT on the window under it (0 none) */
} ccf __attribute__((section(".scratch")));

/* One pass: a CCF_R-radius box along rows (vertical 0) or columns (1) of the w x h low-resolution picture s into d, edges repeated. Channels 0x00CCBBAA. */
static void ccf_box(const unsigned *s, unsigned *d, int w, int h, int vertical) {
    int n = vertical ? h : w, lines = vertical ? w : h, step = vertical ? w : 1, line = vertical ? 1 : w, i, k;
    for (i = 0; i < lines; ++i) {
        const unsigned *p = s + i * line;
        unsigned *o = d + i * line, rb = 0, g = 0;
        for (k = -CCF_R; k <= CCF_R; ++k) {
            unsigned v = p[(k < 0 ? 0 : k >= n ? n - 1 : k) * step];
            rb += v & 0xff00ffu, g += v >> 8 & 0xffu;
        }
        for (k = 0; k < n; ++k) {
            int lo = k - CCF_R, hi = k + CCF_R + 1;
            unsigned a = p[(lo < 0 ? 0 : lo) * step], b = p[(hi >= n ? n - 1 : hi) * step];
            o[k * step] = ((rb & 0xffffu) / CCF_TAPS) | ((rb >> 16) / CCF_TAPS) << 16 | (g / CCF_TAPS) << 8;
            rb += (b & 0xff00ffu) - (a & 0xff00ffu), g += (b >> 8 & 0xffu) - (a >> 8 & 0xffu);
        }
    }
}

/* A pixel of the picture as 0x00CCBBAA (its three colour channels in memory order: the blur treats them alike), and back. */
static inline __attribute__((always_inline)) unsigned ccf_get(const unsigned char *row, int x, int bpp) {
    if (bpp == 2) {
        unsigned v = ((const unsigned short *)row)[x], a = v & 31, b = v >> 5 & 63, c = v >> 11;
        return (a << 3 | a >> 2) | (b << 2 | b >> 4) << 8 | (c << 3 | c >> 2) << 16;
    }
    return ((const unsigned *)row)[x] & 0xffffffu;
}
static inline __attribute__((always_inline)) void ccf_put(unsigned char *row, int x, int bpp, unsigned v) {
    if (bpp == 2)
        ((unsigned short *)row)[x] =
            (unsigned short)((v & 255) >> 3 | (v >> 8 & 255) >> 2 << 5 | (v >> 16 & 255) >> 3 << 11);
    else
        ((unsigned *)row)[x] =
            0xff000000u |
            (v & 0xffffffu); /* (solid: a page's see-through pixels would show the sharp page under the glass) */
}

/* The picture's w x h pixels (bpp 2 or 4, a constant at each call: the loops are made once per format) down into lo (the 4 x 4 blocks' means), or, up, from lo back
 * over them (bilinear, the low-resolution samples at the blocks' centres: a row's two source rows mixed once into tmp, then along it). */
static inline __attribute__((always_inline)) void ccf_pixels(unsigned char *px, unsigned stride, int w, int h,
                                                             unsigned *lo, unsigned *tmp, int bpp, int up) {
    int dw = w / CCF_DS, dh = h / CCF_DS, x, y, k;
    if (!up) {
        for (y = 0; y < dh; ++y)
            for (x = 0; x < dw; ++x) {
                unsigned rb = 0, g = 0;
                for (k = 0; k < CCF_DS * CCF_DS; ++k) {
                    unsigned v =
                        ccf_get(px + (unsigned)(y * CCF_DS + k / CCF_DS) * stride, x * CCF_DS + k % CCF_DS, bpp);
                    rb += v & 0xff00ffu, g += v >> 8 & 0xffu;
                }
                lo[y * dw + x] = ((rb & 0xffffu) + 8) / 16 | ((rb >> 16) + 8) / 16 << 16 | (g + 8) / 16 << 8;
            }
        return;
    }
    for (y = 0; y < h; ++y) {
        int v = (2 * y + 1) * 128 / CCF_DS - 128, y0, y1, fy, u;
        unsigned char *row = px + (unsigned)y * stride;
        if (v < 0) v = 0;
        y0 = v >> 8, fy = v & 255;
        if (y0 >= dh - 1) y0 = dh - 1, fy = 0;
        y1 = y0 < dh - 1 ? y0 + 1 : y0;
        for (x = 0; x < dw; ++x) tmp[x] = m1_mix(lo[y0 * dw + x], lo[y1 * dw + x], (unsigned)fy);
        tmp[dw] = tmp[dw - 1]; /* (the last samples' right neighbour) */
        for (x = 0, u = 128 / CCF_DS - 128; x < w; ++x, u += 256 / CCF_DS) {
            int c = u < 0 ? 0 : u, x0 = c >> 8;
            ccf_put(row, x, bpp, x0 >= dw - 1 ? tmp[dw - 1] : m1_mix(tmp[x0], tmp[x0 + 1], (unsigned)(c & 255)));
        }
    }
}

/* The low-resolution picture's brightest distance from the tint t over its rows y0 .. y1 - 1 (picture rows), then every sample moved toward t to k / 256 of its distance: k is kmax, or less so that
 * distance stays within vmax (0: no limit). Answers k. */
static int ccf_bake(unsigned *lo, int dw, int dh, int y0, int y1, unsigned t, int kmax, int vmax) {
    int r0 = y0 / CCF_DS, r1 = (y1 + CCF_DS - 1) / CCF_DS, i, c, k = kmax;
    unsigned d = 0;
    if (r0 < 0) r0 = 0;
    if (r1 > dh) r1 = dh;
    for (i = r0 * dw; i < r1 * dw; ++i)
        for (c = 0; c < 24; c += 8) {
            unsigned v = lo[i] >> c & 255u, e = v > t ? v - t : t - v;
            if (e > d) d = e;
        }
    if (vmax > 0 && d > 0 && (unsigned)vmax * 256u / d < (unsigned)k) k = (int)((unsigned)vmax * 256u / d);
    if (k < 1) k = 1;
    if (k >= 256) return 256;
    for (i = 0; i < dw * dh; ++i) {
        unsigned o = 0;
        for (c = 0; c < 24; c += 8) {
            int v = (int)(lo[i] >> c & 255u) - (int)t;
            o |= (unsigned)((int)t + v * k / 256) << c;
        }
        lo[i] = o;
    }
    return k;
}

/* Blurs the bitmap b in place, then moves it toward the tint (ccf_bake): k, or 0 left as it was (its format or size, or no memory). */
static int ccf_blur(void *b, int y0, int y1, unsigned t, int kmax, int vmax) {
    int w = I(b, 0), h = I(b, 4), fmt = *(unsigned short *)((char *)b + BITMAP_FORMAT), bpp, dw, dh, pass, k;
    unsigned stride, *lo, *tmp;
    unsigned char *px;
    bpp = fmt == BITMAP_BGR565 ? 2 : fmt == BITMAP_RGBA8888 || fmt == CCF_BGRA8888 ? 4 : 0;
    if (!bpp || w < CCF_DS || h < CCF_DS || w > SCREEN_W * 2 || h > SCREEN_H * 2)
        return 0; /* (any size: the last w % 4 columns and h % 4 rows take the edge's samples; a page under the status bar is 320 x 450) */
    stride = bitmap_get_line_length(b);
    if (stride < (unsigned)(w * bpp)) return 0;
    dw = w / CCF_DS, dh = h / CCF_DS;
    lo = (unsigned *)calloc((unsigned)(dw * dh), 4u);
    tmp = (unsigned *)calloc((unsigned)(dw * dh + 1), 4u);
    px = lo && tmp ? (unsigned char *)bitmap_lock_buffer_for_write(b) : (unsigned char *)0;
    if (!px) {
        free(lo), free(tmp);
        return 0;
    }
    if (bpp == 2)
        ccf_pixels(px, stride, w, h, lo, tmp, 2, 0);
    else
        ccf_pixels(px, stride, w, h, lo, tmp, 4, 0);
    for (pass = 0; pass < CCF_PASSES; ++pass) ccf_box(lo, tmp, dw, dh, 0), ccf_box(tmp, lo, dw, dh, 1);
    k = ccf_bake(lo, dw, dh, y0, y1, t, kmax, vmax);
    if (bpp == 2)
        ccf_pixels(px, stride, w, h, lo, tmp, 2, 1);
    else
        ccf_pixels(px, stride, w, h, lo, tmp, 4, 1);
    bitmap_unlock_buffer(b);
    free(lo), free(tmp);
    return k;
}

int gl_frost(void *b, int y0, int y1, unsigned t, int kmax, int vmax) {
    return b ? ccf_blur(b, y0, y1, t & 255u, kmax, vmax) : 0;
}

static int ccf_bpp(void *b) {
    int fmt = *(unsigned short *)((char *)b + BITMAP_FORMAT);
    return fmt == BITMAP_BGR565 ? 2 : fmt == BITMAP_RGBA8888 || fmt == CCF_BGRA8888 ? 4 : 0;
}

void *gl_copy(void *b) {
    int w, h, bpp, y;
    unsigned sl, dl;
    const unsigned char *s;
    unsigned char *d;
    void *c;
    if (!b || !(bpp = ccf_bpp(b))) return (void *)0;
    w = I(b, 0), h = I(b, 4);
    if (w <= 0 || h <= 0 || w % CCF_DS || h % CCF_DS || w > SCREEN_W * 2 || h > SCREEN_H * 2)
        return (void *)0; /* (what the blur takes) */
    sl = bitmap_get_line_length(b);
    if (sl < (unsigned)(w * bpp)) return (void *)0;
    c = bitmap_create_ex((unsigned)w, (unsigned)h, sl, *(unsigned short *)((char *)b + BITMAP_FORMAT));
    if (!c) return (void *)0;
    dl = bitmap_get_line_length(c);
    s = bitmap_lock_buffer_for_read(b);
    d = dl >= (unsigned)(w * bpp) && s ? (unsigned char *)bitmap_lock_buffer_for_write(c) : (unsigned char *)0;
    if (!d) {
        if (s) bitmap_unlock_buffer(b);
        bitmap_destroy(c);
        return (void *)0;
    }
    for (y = 0; y < h; ++y) memcpy(d + (unsigned)y * dl, s + (unsigned)y * sl, (unsigned)(w * bpp));
    bitmap_unlock_buffer(c);
    bitmap_unlock_buffer(b);
    return c;
}

void gl_draw(void *canvas, void *sharp, void *glass, unsigned a, int sy, int dy, int w, int h) {
    int r[4], d[4];
    unsigned was;
    if (!canvas || !glass || w <= 0 || h <= 0) return;
    r[0] = 0, r[1] = sy, r[2] = w, r[3] = h;
    d[0] = 0, d[1] = dy, d[2] = w, d[3] = h;
    if (a > 255) a = 255;
    if (a < 255 && sharp) canvas_draw_image(canvas, sharp, r, d);
    if (!a) return;
    was = grid_alpha_push(canvas, a);
    canvas_draw_image(canvas, glass, r, d);
    if (was < 256) grid_alpha_pop(canvas, was);
}

unsigned gl_f255(unsigned bits) {
    unsigned e = bits >> 23 & 255u, m = (bits & 0x7fffffu) | 0x800000u;
    if (bits >> 31 || !e) return 0;
    if (e >= 127) return 255;
    return 150 - e >= 32 ? 0 : (m * 255u) >> (150 - e);
}

/* The tint the glass moves toward: black, or Light Mode's paper (one channel: both are neutral). */
static unsigned ccf_tint(void) { return ui_ink(0xff000000u) & 255u; }

/* Stock's highlighter of the dialog, else 0. While it exists the window manager paints its picture instead of the windows under the dialog (window_manager_default's
 * on_paint_children @0x696c8c: dialog_highlighter_draw @0x696cec, then the windows from the dialog up); without it the windows under the dialog are painted. */
static void *ccf_hl(void) {
    void *wm = window_manager();
    return wm ? *(void **)((char *)wm + WM_HIGHLIGHTER) : (void *)0;
}
static void *ccf_hl_img(void *hl) {
    return hl && *(void **)((char *)hl + HL_IMG + BITMAP_DATA) ? (char *)hl + HL_IMG : (void *)0;
}

static void ccf_free(void);
static void ccf_step(void *dlg);
static int ccf_on_destroy(void *dlg, void *e) {
    (void)e;
    if (dlg != ccf.dlg) return RET_OK;
    ccf_free();
    ccf.dlg = (void *)0;
    return RET_OK;
}
/* The panel lighter over the glass (refused: as the asset has it). */
static void ccf_panel(void *dlg) {
    unsigned v[4]; /* value_t: type at 0, the uint32 at 8 */
    memset(v, 0, sizeof v);
    value_set_uint32(v, CCF_PANEL);
    widget_set_style(dlg, "normal:bg_color", v);
}
/* The nearest window under the dialog that shows (the one stock's highlighter pictures), else 0. */
static void *ccf_find_below(void *wm) {
    unsigned n = widget_count_children(wm);
    void *w;
    while (n && widget_get_child(wm, n - 1) != ccf.dlg) --n;
    if (!n) return (void *)0;
    for (--n; n--;) {
        w = widget_get_child(wm, n);
        if (widget_is_normal_window(w) && widget_get_visible(w)) return w;
    }
    return (void *)0;
}
/* The glass's step: how far the panel is pulled (its bottom edge over its height) in 16 steps, 0 .. 16; its alpha, one for the whole screen (the window under the dialog is
 * repainted whole at each step, so under the panel and below it match). */
static int ccf_level(void *dlg) {
    int y = I(dlg, 4), h = I(dlg, 0xc), b = y + h;
    if (h <= 0 || b <= 0) return 0;
    return b >= h ? 16 : b * 16 / h;
}
static unsigned ccf_alpha(void *dlg) { return (unsigned)ccf_level(dlg) * 255u / 16u; }
/* The whole glass at the window's place, at the pull's alpha: (ox, oy) is where the canvas's origin is on the screen. */
static void ccf_draw(void *canvas, void *dlg, int ox, int oy) {
    int s[4], d[4];
    unsigned a = ccf_alpha(dlg), was;
    if (!a || !canvas) return;
    s[0] = 0, s[1] = 0, s[2] = I(ccf.pic, 0), s[3] = I(ccf.pic, 4);
    d[0] = I(ccf.below, 0) - ox, d[1] = I(ccf.below, 4) - oy, d[2] = s[2], d[3] = s[3];
    was = grid_alpha_push(canvas, a);
    canvas_draw_image(canvas, ccf.pic, s, d);
    if (was < 256) grid_alpha_pop(canvas, was);
}
/* The window under the dialog's EVT_AFTER_PAINT (over its children): the glass, when no highlighter stands in for it. */
static int ccf_on_under(void *w, void *e) {
    void *canvas = e ? *(void **)((char *)e + EVENT_PAINT_CANVAS) : (void *)0;
    if (w != ccf.below || ccf.state != 1 || !ccf.dlg || ccf_hl()) return RET_OK;
    ccf_draw(canvas, ccf.dlg, I(w, 0), I(w, 4));
    return RET_OK;
}
/* The window under the dialog destroyed first: nothing of it is touched again. */
static int ccf_on_below_gone(void *w, void *e) {
    (void)e;
    if (w != ccf.below) return RET_OK;
    ccf.below = (void *)0, ccf.ip = ccf.id = 0;
    if (ccf.state == 1) bitmap_destroy(ccf.pic);
    ccf.pic = (void *)0, ccf.state = 0, ccf.tries = 0;
    return RET_OK;
}
static void ccf_free(void) {
    if (ccf.below) {
        if (ccf.ip) widget_off(ccf.below, ccf.ip);
        if (ccf.id) widget_off(ccf.below, ccf.id);
        if (ccf.state == 1) widget_invalidate_force(ccf.below, (void *)0); /* (the glass it drew goes with the panel) */
    }
    if (ccf.state == 1 && ccf.pic) bitmap_destroy(ccf.pic);
    ccf.pic = ccf.below = (void *)0, ccf.ip = ccf.id = 0, ccf.state = 0, ccf.lvl = -1, ccf.hlb = 0;
}
/* The picture, outside any paint (a one-shot timer): the window under the dialog painted offscreen into a bitmap of ours (widget_take_snapshot_rect: its own lcd; no
 * highlighter or window manager code), blurred and dimmed in place. Ours alone: freed once, by ccf_free. No window, another size or format, or no memory: stock's look. */
static int ccf_take(const void *timer) {
    void *wm = window_manager(), *w, *b;
    int k;
    (void)timer;
    if (ccf.state != 2) return RET_OK;
    ccf.state = 0;
    w = wm && ccf.dlg ? ccf_find_below(wm) : (void *)0;
    if (!w) return RET_OK;
    b = widget_take_snapshot_rect(w, (const void *)0);
    if (!b) return RET_OK;
    k = ccf_bpp(b) ? ccf_blur(b, 0, I(b, 4), ccf_tint(), CCF_DIM, 0) : 0;
    if (!k) {
        bitmap_destroy(b);
        return RET_OK;
    }
    ccf.id = widget_on(w, EVT_DESTROY, ccf_on_below_gone, w);
    if (!ccf.id) { /* (no destroy: nothing of ours may be bound to it) */
        bitmap_destroy(b);
        return RET_OK;
    }
    ccf.ip = widget_on(w, EVT_AFTER_PAINT, ccf_on_under, w);
    ccf.pic = b, ccf.below = w, ccf.state = 1, ccf.t = ccf_tint(), ccf.lvl = -1;
    ccf_panel(ccf.dlg);
    widget_invalidate_force(w, (void *)0); /* (the whole screen under the dialog: the glass below the panel too) */
    widget_invalidate_force(ccf.dlg, (void *)0);
    return RET_OK;
}
static void ccf_ask(void) {
    unsigned id;
    if (ccf.state || ccf.tries <= 0) return;
    --ccf.tries, ccf.state = 2;
    id = timer_add(ccf_take, (void *)0, 0);
    if (!id) ccf.state = 0;
}
/* The dialog's EVT_BEFORE_PAINT (before its panel): the whole glass while a highlighter stands in for the windows under it; the picture asked for when there is none.
 * A glass in another tint than now (Light Auto switched by the clock) is taken again. */
static int ccf_on_paint(void *dlg, void *e) {
    void *canvas = e ? *(void **)((char *)e + EVENT_PAINT_CANVAS) : (void *)0;
    if (dlg != ccf.dlg) return RET_OK;
    if (ccf.state == 1 && ccf_tint() != ccf.t) ccf_free(), ccf.tries = 1;
    if (ccf.state == 1) {
        if (ccf.below)
            ccf_step(
                dlg); /* (also when the dialog was moved without widget_move: the window under it follows a frame later) */
        if (!ccf_hl()) return RET_OK;
        ccf_draw(canvas, dlg, I(dlg, 0), I(dlg, 4));
    } else
        ccf_ask();
    return RET_OK;
}
/* The dialog moved (the pull, 60 px every 10 ms): when the glass's alpha crosses a step, the window under it is repainted whole, so the glass below the panel follows.
 * Fully pulled over a highlighter: its own picture (copied at its open, never shared) is blurred and dimmed in place as ours, so what it paints below stays glass. */
static void ccf_step(void *dlg) {
    int l = ccf_level(dlg);
    void *img;
    if (l == ccf.lvl) return;
    ccf.lvl = l;
    widget_invalidate_force(ccf.below, (void *)0);
    if (l == 16 && !ccf.hlb && (img = ccf_hl_img(ccf_hl())) != 0) {
        ccf.hlb = 1 + (ccf_bpp(img) ? ccf_blur(img, 0, I(img, 4), ccf_tint(), CCF_DIM, 0) > 0 : 0);
    }
}
static int ccf_on_move(void *dlg, void *e) {
    (void)e;
    if (dlg != ccf.dlg || ccf.state != 1 || !ccf.below) return RET_OK;
    ccf_step(dlg);
    return RET_OK;
}
void cc_frost_bind(void *dlg) {
    if (ccf.dlg) ccf_on_destroy(ccf.dlg, (void *)0); /* (an earlier panel never told: not expected) */
    memset(&ccf, 0, sizeof ccf);
    ccf.tries = CCF_TRIES, ccf.dlg = dlg, ccf.lvl = -1;
    if (!widget_on(dlg, EVT_DESTROY, ccf_on_destroy, dlg)) { /* (no destroy: nothing of ours may outlive it) */
        ccf.dlg = (void *)0;
        return;
    }
    widget_on(dlg, EVT_BEFORE_PAINT, ccf_on_paint, dlg); /* (a refused bind: stock's sharp page) */
    widget_on(dlg, EVT_MOVE_DONE, ccf_on_move, dlg);
    ccf_ask(); /* (the picture before the first paint: the pull starts on it) */
}
