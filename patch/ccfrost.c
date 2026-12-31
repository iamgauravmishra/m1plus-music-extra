/* The frosted glass: Control Center's backdrop, the page under the pull-down blurred as the panel opens, and the Volume page's glass over the page beneath (docs/modules/pulldown.md "Backdrop").
 *
 * Copyright (c) 2026 Xin. MIT licence (see LICENSE).
 * The blur's recipe (a 4 x downsample, three passes of a 7-tap box per axis, a bilinear upsample) and its strength follow upstream M1+ Music 1.14's
 * Control Center (patch/lvcc.c lvcc_blur_rect, MIT, imfing); the code is ours, on stock's picture.
 *
 * Stock already draws the page under the dialog from one picture: the dialog's highlight "default(alpha=100)" makes the window manager take the windows below
 * it once as the dialog opens (window_manager_default_snap_prev_window: an offline canvas of the lcd's own format, so any screen) and draw that picture,
 * dimmed by alpha 100, under the dialog on every frame (the dialog highlighter at WM_HIGHLIGHTER, its bitmap_t at HL_IMG). The dialog's first paints look for
 * it: a sharp copy is kept, the picture is blurred and dimmed in place (gl_frost: less where the page is bright, so the captions keep their contrast), and this
 * one highlighter's draw becomes ours (its own vtable copy, word HL_VT_DRAW): the sharp copy, the glass over it at the panel's open part (the dialog's y, as stock's
 * drag and slide move it), the live status bar dimmed as the page. A move of the dialog repaints the screen (the whole page changes with it). No sharp copy
 * (no memory): the picture blurred alone under stock's draw, as before. Another format or size, no memory or no highlighter: stock's sharp dimmed page.
 * No lcd buffer is read or written, and no other highlighter or window is touched.
 */
#include "offsets.inc"
#include "stock.h"
#include "common.h"
#include "ccfrost.h"
#include "grid.h" /* grid_alpha_push / grid_alpha_pop: the glass at its alpha */
#include "palette.h" /* ui_ink: the tint (black, or Light Mode's paper) */

static struct {
    void *done; /* the picture's pixels once blurred (0: not yet); a new picture (another open) is blurred again */
    void *dlg, *hl,
        *sharp; /* the dialog, its highlighter while its draw is ours, the sharp copy (ours, freed with the dialog) */
    int tries; /* paints left that look for the picture */
    int k, a; /* the glass's strength (gl_frost); the alpha it was drawn at last */
    unsigned t; /* the tint the glass was made in */
    unsigned vt[HL_VT_WORDS]; /* the highlighter's vtable, its draw ours */
    unsigned own
        [BITMAP_T_SIZE /
         4]; /* our own picture of the page beneath when stock's is not there or not usable (window_manager_snap_prev_window fills it), blurred in place */
    int owned; /* 1 while own holds a glass; 2 while its one-shot timer is due */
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
        ((unsigned *)row)[x] = (((unsigned *)row)[x] & 0xff000000u) | (v & 0xffffffu);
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
    if (!bpp || w <= 0 || h <= 0 || w % CCF_DS || h % CCF_DS || w > SCREEN_W * 2 || h > SCREEN_H * 2) return 0;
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

/* The panel's open part as an alpha: 0 while the dialog is out of view above the screen, 255 at its place (y 0), times the animation's part when the window manager animates it. */
static unsigned ccf_open(unsigned percent) {
    int y = ccf.dlg ? I(ccf.dlg, 4) : 0, h = ccf.dlg ? I(ccf.dlg, 0xc) : 0, a;
    a = h > 0 ? (y + h) * 255 / h : 255;
    a = a < 0 ? 0 : a > 255 ? 255 : a;
    return (unsigned)a * gl_f255(percent) / 255u;
}

/* The highlighter's draw while it is ours: the sharp page, the glass over it at the panel's open part, then the live status bar dimmed as the glass (stock's draw paints it over its picture too). */
static int ccf_draw(void *hl, unsigned percent) {
    void *canvas = hl ? *(void **)((char *)hl + HL_CANVAS) : (void *)0, *img = (char *)hl + HL_IMG, *wm;
    unsigned a, d;
    if (!canvas || hl != ccf.hl) return RET_OK;
    a = ccf_open(percent);
    ccf.a = (int)a;
    gl_draw(canvas, ccf.sharp, img, a, 0, 0, I(img, 0), I(img, 4));
    wm = window_manager();
    if (!wm) return RET_OK;
    window_manager_paint_system_bar(wm, canvas);
    d = (256u - (unsigned)ccf.k) * a / 256u;
    if (d) {
        canvas_set_fill_color(canvas, (ccf_tint() * 0x010101u) | d << 24);
        canvas_fill_rect(canvas, 0, 0, SCREEN_W, NP_BAR_ROWS);
    }
    return RET_OK;
}

/* The dialog moved (stock's drag or slide): the glass's alpha changes over the whole page, so the whole screen is repainted. */
static int ccf_on_move(void *dlg, void *e) {
    void *wm = window_manager();
    (void)e;
    if (dlg == ccf.dlg && ccf.hl && wm && (int)ccf_open(0x3f800000u) != ccf.a) widget_invalidate_force(wm, (void *)0);
    return RET_OK;
}

static void ccf_own_free(void);
static int ccf_on_destroy(void *dlg, void *e) {
    (void)e;
    if (dlg != ccf.dlg) return RET_OK;
    if (ccf.sharp) bitmap_destroy(ccf.sharp);
    ccf_own_free();
    ccf.sharp = (void *)0, ccf.hl = (void *)0, ccf.dlg = (void *)0;
    return RET_OK;
}

/* The dialog's EVT_BEFORE_PAINT: the highlighter's picture, when it is there and not blurred yet: a sharp copy, the picture blurred into the glass, the draw ours, the screen repainted. */
/* The glass made again in another tint (Light Auto switched by the clock while the panel is open): the sharp copy back into the highlighter's picture, blurred again. 1 done. */
static int ccf_retint(void *img) {
    int h = I(img, 4), y, k;
    unsigned sl = bitmap_get_line_length(ccf.sharp), dl = bitmap_get_line_length(img), n = sl < dl ? sl : dl;
    const unsigned char *s;
    unsigned char *d;
    if (I(ccf.sharp, 0) != I(img, 0) || I(ccf.sharp, 4) != h ||
        *(unsigned short *)((char *)ccf.sharp + BITMAP_FORMAT) != *(unsigned short *)((char *)img + BITMAP_FORMAT))
        return 0;
    s = bitmap_lock_buffer_for_read(ccf.sharp);
    d = s ? (unsigned char *)bitmap_lock_buffer_for_write(img) : (unsigned char *)0;
    if (!d) {
        if (s) bitmap_unlock_buffer(ccf.sharp);
        return 0;
    }
    for (y = 0; y < h; ++y) memcpy(d + (unsigned)y * dl, s + (unsigned)y * sl, n);
    bitmap_unlock_buffer(img);
    bitmap_unlock_buffer(ccf.sharp);
    ccf.t = ccf_tint();
    k = ccf_blur(img, 0, CCF_TEXT_H, ccf.t, CCF_KMAX, CCF_VMAX);
    ccf.k = k ? k : 256; /* (no memory for the blur: the sharp page under the panel, undimmed: the status bar too) */
    return 1;
}

/* The panel lighter over the glass (refused: as the asset has it). */
static void ccf_panel(void *dlg) {
    unsigned v[4]; /* value_t: type at 0, the uint32 at 8 */
    memset(v, 0, sizeof v);
    value_set_uint32(v, CCF_PANEL);
    widget_set_style(dlg, "normal:bg_color", v);
}

/* The nearest window under the dialog that shows (the one stock's highlighter would have pictured), else 0. */
static void *ccf_below(void *wm) {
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

/* Our own picture, outside any paint (a one-shot timer after the dialog's first paint found none of stock's): the windows under the dialog painted offscreen, as the Volume page's glass
 * takes its picture, then blurred in place toward the tint. Drawn by the dialog's own EVT_BEFORE_PAINT under the panel only (the page below it stays as it is), so it grows with
 * the pull. No window under it, another size or format, or no memory: nothing (stock's look). */
static int ccf_own_take(const void *timer) {
    void *wm = window_manager(), *w;
    (void)timer;
    if (ccf.owned != 2) return RET_OK;
    ccf.owned = 0;
    w = wm && ccf.dlg ? ccf_below(wm) : (void *)0;
    if (!w) return RET_OK;
    memset(ccf.own, 0, sizeof ccf.own);
    window_manager_snap_prev_window(wm, w, ccf.own);
    if (ccf.own[0] != SCREEN_W || ccf.own[1] != SCREEN_H || !ccf_bpp(ccf.own) ||
        !ccf_blur(ccf.own, 0, CCF_TEXT_H, ccf_tint(), CCF_KMAX, CCF_VMAX)) {
        if (ccf.own[0]) bitmap_destroy(ccf.own);
        memset(ccf.own, 0, sizeof ccf.own);
        return RET_OK;
    }
    ccf.owned = 1, ccf.t = ccf_tint();
    ccf_panel(ccf.dlg);
    widget_invalidate_force(ccf.dlg, (void *)0);
    return RET_OK;
}

static void ccf_own_ask(void) {
    if (ccf.owned || ccf.hl) return;
    ccf.owned = 2;
    if (!timer_add(ccf_own_take, (void *)0, 0)) ccf.owned = 0;
}

static void ccf_own_free(void) {
    if (ccf.owned == 1) bitmap_destroy(ccf.own);
    memset(ccf.own, 0, sizeof ccf.own);
    ccf.owned = 0;
}

/* Our glass under the panel: the picture's rows the dialog covers on the screen (from its top, at most the screen's), at the dialog's own place. */
static void ccf_own_draw(void *dlg, void *canvas) {
    int y = I(dlg, 4), h = I(dlg, 0xc), top = y < 0 ? 0 : y, n = y + h - top, s[4], d[4];
    if (n > SCREEN_H - top) n = SCREEN_H - top;
    if (n <= 0) return;
    s[0] = 0, s[1] = top, s[2] = SCREEN_W, s[3] = n;
    d[0] = 0, d[1] = top - y, d[2] = SCREEN_W, d[3] = n;
    canvas_draw_image(canvas, ccf.own, s, d);
}

static int ccf_on_paint(void *dlg, void *e) {
    void *wm = window_manager(), *hl, *img, *data, *canvas = e ? *(void **)((char *)e + EVENT_PAINT_CANVAS) : (void *)0;
    unsigned *vt;
    if (ccf.owned == 1 && dlg == ccf.dlg && canvas) ccf_own_draw(dlg, canvas);
    if (ccf.hl && wm && dlg == ccf.dlg && ccf.sharp && ccf_tint() != ccf.t &&
        ccf.hl == *(void **)((char *)wm + WM_HIGHLIGHTER) && ccf_retint((char *)ccf.hl + HL_IMG))
        widget_invalidate_force(wm, (void *)0);
    if (ccf.tries <= 0 || !wm || dlg != ccf.dlg) return RET_OK;
    --ccf.tries;
    hl = *(void **)((char *)wm + WM_HIGHLIGHTER);
    img = hl ? (char *)hl + HL_IMG : (void *)0;
    data = img ? *(void **)((char *)img + BITMAP_DATA) : (void *)0;
    if (!data || data == ccf.done || !ccf_bpp(img)) {
        if (!ccf.tries || !hl || (data && !ccf_bpp(img)))
            ccf.tries = 0, ccf_own_ask(); /* (stock's picture missing or unusable: ours) */
        return RET_OK;
    }
    ccf.tries = 0;
    vt = *(unsigned **)((char *)hl + HL_VT);
    ccf.sharp = vt == (unsigned *)HL_VT_DEFAULT ? gl_copy(img)
                                                : (void *)0; /* (another highlighter's: blurred under its own draw) */
    ccf.t = ccf_tint();
    ccf.k = ccf_blur(img, 0, CCF_TEXT_H, ccf.t, ccf.sharp ? CCF_KMAX : 256, ccf.sharp ? CCF_VMAX : 0);
    if (!ccf.k) {
        if (ccf.sharp) bitmap_destroy(ccf.sharp);
        ccf.sharp = (void *)0;
        return RET_OK;
    }
    ccf.done = data;
    if (ccf.sharp) {
        memcpy(ccf.vt, vt, sizeof ccf.vt);
        ccf.vt[HL_VT_DRAW] = (unsigned)ccf_draw;
        ccf.hl = hl, ccf.a = -1;
        *(unsigned **)((char *)hl + HL_VT) = ccf.vt;
        ccf_panel(dlg);
    }
    widget_invalidate_force(wm, (void *)0); /* (the frame drawn meanwhile showed it sharp) */
    return RET_OK;
}

void cc_frost_bind(void *dlg) {
    if (ccf.dlg) ccf_on_destroy(ccf.dlg, (void *)0); /* (an earlier panel never told: not expected) */
    ccf.tries = CCF_TRIES, ccf.done = (void *)0, ccf.dlg = dlg;
    if (!widget_on(dlg, EVT_DESTROY, ccf_on_destroy, dlg)) { /* (no destroy: nothing of ours may outlive it) */
        ccf.dlg = (void *)0;
        return;
    }
    widget_on(dlg, EVT_MOVE_DONE, ccf_on_move, dlg);
    widget_on(dlg, EVT_BEFORE_PAINT, ccf_on_paint, dlg); /* (a refused bind: stock's sharp page) */
}
