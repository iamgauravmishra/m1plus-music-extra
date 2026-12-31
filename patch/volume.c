/* The Volume page: our full-page volume screen for the status bar tap (docs/modules/volume.md).
 *
 * Copyright (c) 2026 Xin. MIT licence (see LICENSE).
 *
 * Stock opens its volume dialog (dialog/volume_dialog, modal) when the status bar's top strip is tapped (on_wm_tsup_fun 0x4cdb7c, `navigator_to_with_context(name, 2)` at 0x4cdc04). That call becomes vol_tap_open
 * (tools/pod.py VOLUME_SITE, payload hook 33, tap only, never on the boot path): our page is left alone when it is in front, brought to the front (its sub-pages closed) when it is in the stack, opened when it is
 * not, and stock's own call is made when it will not open or when stock's volume dialog is the window in front (its strip, opened by a volume key when the HUD cannot show, keeps stock's behaviour).
 * The hardware volume keys show stock's strip redrawn as a live view instead of stock's modal dialog (payload hook 46, the Key HUD at the end of this file); while a band is picked on the 10-Band editor in front they move that band (patch/tenband.c tenband_volkey).
 *
 * The page holds the dialog's widgets by stock's names (vol_label, vol_slider, btn_dec, btn_add) and stock's own handlers are bound to them with the window as their context, as stock's dialog init binds them
 * (VOLUME_PINS): the slider's EVT_VALUE_CHANGING, the two buttons' EVT_CLICK, the window's EVT_KEY_UP (the hardware volume keys; the key handler is wrapped). The steps, the Max Volume cap, the Bluetooth volume,
 * set_devicevolume, the saves and reset_poweroptions_timer are stock's code; nothing of them is repeated here. Stock's refresh (0x47e0c4) writes vol_label and sets the slider from the volume word; the number
 * (pod_volnum) and the grey line (pod_volinfo) are ours, written from the same words after stock's code ran.
 *
 * Two traps of running the dialog's code on another window. Stock's refresh branches on the word volume_showpage (1: the key strip's widgets, otherwise the page's), so the page stores 2 before every refresh (the
 * only write of ours into stock's state). And every stock handler ends in the reset 0x47e88c, which adds the dialog's 3 s auto-close timer to the window (its callback closes the window, id in the property
 * "timer_idex"): our handler is bound to the same events first, so it runs after stock's, and removes that timer with stock's own stop (0x47e458); the key wrapper does it itself because stock's key handler
 * returns RET_STOP. If our handler cannot be bound, stock's is not bound either. The dialog's own timer, 0x12c / 0x12d and pointer-up handlers are never bound.
 *
 * The bar: vol_slider is stock's and invisible (it keeps the touch and the drag); over it pod_volbar, an insensitive view, is painted in its own EVT_BEFORE_PAINT from four baked images (a capsule track, a capsule fill
 * blitted up to the value so its edge is a straight cut, the speaker glyph in white and in black, split at the edge) and a Max tick. Every refresh invalidates it. Under the card, four rows (Max Volume, Channel Balance,
 * Volume & Sound, Output) are the generic Settings rows (patch/m1plus.c); volpage_go opens their pages without a second window. The page is a drawer on glass (vd_*, below).
 */
#include "offsets.inc"
#include "stock.h"
#include "common.h"
#include "home.h"
#include "i18n.h"
#include "peqout.h"
#include "entries.h"
#include "tenband.h"
#include "palette.h"
#include "ccfrost.h" /* gl_*: the glass */

#define volume_word (*(volatile int *)G_VOLUME)
#define bt_volume (*(volatile int *)BT_VOLUME)
#define max_volume (*(volatile int *)MAX_VOLUME)
#define headset_output (*(volatile int *)HEADSET_OUTPUT)
#define vol_showpage (*(volatile int *)VOLP_SHOWPAGE)
#define VOLP_WINDOW "m1plus_volume_page" /* the page's window (the asset's root name) */
#define VOLP_BLUETOOTH 2 /* headset_output: stock's Bluetooth output */

const char *vol_out_key(void) {
    int out = peqout_current();
    return headset_output == VOLP_BLUETOOTH ? "Bluetooth"
           : out == PO_LINEOUT              ? "Line Out"
           : out == PO_USB                  ? "USB DAC"
                                            : "Headphones";
}

/* The number and the grey line: "Headphones", or "Headphones · Max 80" while Max Volume is below 100 (stock does not apply Max Volume on Bluetooth, so no Max there). */
static void vp_text(void *win) {
    void *num = widget_lookup(win, "pod_volnum", 1), *info = widget_lookup(win, "pod_volinfo", 1);
    char buf[80];
    int bt = headset_output == VOLP_BLUETOOTH, n;
    if (num) {
        snprintf(buf, sizeof buf, "%d", bt ? bt_volume : volume_word);
        widget_set_text_utf8(num, buf);
    }
    if (!info) return;
    n = snprintf(buf, sizeof buf, "%s", TR(vol_out_key()));
    if (n > 0 && (unsigned)n < sizeof buf && !bt && max_volume < 100)
        snprintf(buf + n, sizeof buf - (unsigned)n, " \xc2\xb7 %s %d", TR("Max"), max_volume);
    widget_set_text_utf8(info, buf);
}

/* The bar's images (none: no memory or an asset that is not ours: nothing is painted). */
static struct {
    void *win, *track, *fill, *ink, *glyph;
} vb __attribute__((section(".scratch")));

static int vp_value(void) {
    int v = headset_output == VOLP_BLUETOOTH ? bt_volume : volume_word;
    return v < 0 ? 0 : v > 100 ? 100 : v;
}

/* One 1:1 blit of the part [sx, sx + w) of an image of height h at x, y. */
static void vp_blit(void *canvas, void *bmp, int sx, int w, int h, int x, int y) {
    int src[4], dst[4];
    if (!bmp || w <= 0) return;
    src[0] = sx, src[1] = 0, src[2] = w, src[3] = h;
    dst[0] = x, dst[1] = y, dst[2] = w, dst[3] = h;
    canvas_draw_image(canvas, bmp, src, dst);
}

/* Half the tick's length in pixel column c of a w x h capsule: h / 2 - inset in the straight part; in the half circles of the capsule's ends (radius h / 2) the half chord at the column's centre, less 1 px, so the tick
 * stays inside the outline. 0: none fits. */
static int vp_chord(int c, int w, int h2, int inset) {
    int r = h2 / 2, half = r - inset, d = c < w - 1 - c ? c : w - 1 - c, dx2, v, h = 0;
    if (d >= r) return half;
    dx2 = 2 * r - (2 * d + 1); /* twice the distance from the circle's centre */
    v = r * r - dx2 * dx2 / 4; /* the half chord squared (floor) */
    while ((h + 1) * (h + 1) <= v) h++;
    return h - 1 < half ? h - 1 : half;
}

/* The Max tick on a w x h capsule (VB_TICK_W wide, inset short of the top and bottom, shortened in the ends) at max_volume * w / 100, kept inside; none on Bluetooth (stock does not apply Max Volume there) or at 100. */
static void vol_tick(void *canvas, int w, int h, int inset) {
    int tx, half, h2;
    if (headset_output == VOLP_BLUETOOTH || max_volume < 0 || max_volume >= 100) return;
    tx = max_volume * w / 100 - VB_TICK_W / 2;
    tx = tx < 0 ? 0 : tx > w - VB_TICK_W ? w - VB_TICK_W : tx;
    half = vp_chord(tx, w, h, inset), h2 = vp_chord(tx + VB_TICK_W - 1, w, h, inset);
    half = h2 < half ? h2 : half; /* (the shorter of the tick's columns: it stays inside the capsule's end) */
    if (half <= 0) return;
    ui_fill_color(canvas, VB_TICK);
    canvas_fill_rect(canvas, tx, h / 2 - half, VB_TICK_W, 2 * half);
}

/* pod_volbar's EVT_BEFORE_PAINT: the track, the fill up to the value (a straight cut: the capsule's rounded ends come from the image), the Max tick (not on Bluetooth, where stock does not apply Max Volume), and the
 * speaker glyph: black where it is over the fill, white over the track. */
static int vp_paint(void *ctx, void *e) {
    void *canvas = e ? *(void **)((char *)e + EVENT_PAINT_CANVAS) : (void *)0;
    int fw, ix = VB_ICON_CX - VB_ICON / 2, iy = (VB_H - VB_ICON) / 2, cut;
    (void)ctx;
    if (!canvas || !vb.win || !vb.track || !vb.fill) return RET_OK;
    fw = vp_value() * VB_W / 100;
    vp_blit(canvas, vb.track, 0, VB_W, VB_H, 0, 0);
    vp_blit(canvas, vb.fill, 0, fw, VB_H, 0, 0);
    vol_tick(canvas, VB_W, VB_H, VB_TICK_INSET);
    cut = fw - ix < 0 ? 0 : fw - ix > VB_ICON ? VB_ICON : fw - ix;
    vp_blit(canvas, vb.ink, 0, cut, VB_ICON, ix, iy);
    vp_blit(canvas, vb.glyph, cut, VB_ICON - cut, VB_ICON, ix + cut, iy);
    return RET_OK;
}

static int vp_gone(void *ctx, void *e) {
    (void)e;
    if (ctx != vb.win) return RET_OK;
    if (vb.track) bitmap_destroy(vb.track);
    if (vb.fill) bitmap_destroy(vb.fill);
    if (vb.ink) bitmap_destroy(vb.ink);
    if (vb.glyph) bitmap_destroy(vb.glyph);
    memset(&vb, 0, sizeof vb);
    return RET_OK;
}

/* Stock's refresh, then ours; the bar is painted again from the same words. */
static void vp_refresh(void *win) {
    void *bar = widget_lookup(win, "pod_volbar", 1);
    vol_showpage = 2;
    ((void (*)(void *))VOLP_REFRESH)(win);
    vp_text(win);
    if (bar) widget_invalidate_force(bar, (void *)0);
}

/* After stock's handler on the same event (ours is bound first): stock's reset has added the 3 s auto-close timer; stop it, then refresh. */
static int vp_after(void *win, void *e) {
    (void)e;
    ((void (*)(void *))VOLP_STOP)(win);
    vp_refresh(win);
    return RET_OK;
}

/* The window's EVT_KEY_UP: stock's key handler, which steps the volume on the volume keys and returns RET_STOP for them (else 0, the key is not ours). */
static int vp_key(void *win, void *e) {
    int ret;
    if (!e) return RET_OK;
    ret = ((int (*)(void *, void *))VOLP_KEY)(win, e);
    if (ret == RET_STOP) vp_after(win, e);
    return ret;
}

static int vp_fg(void *win, void *e) {
    (void)e;
    vp_refresh(win); /* a picker or Volume & Sound may have changed the volume, or a strip left volume_showpage at 1 */
    return RET_OK;
}

/* Our handler first, then stock's: a refused bind of ours leaves stock's unbound (it would add a timer nothing removes). */
static void vp_bind(void *w, int evt, unsigned stock, void *win) {
    if (w && widget_on(w, evt, (void *)vp_after, win)) widget_on(w, evt, (void *)stock, win);
}

/* The drawer (docs/modules/volume.md "Page"): the panel on glass over the page beneath (a sharp picture of that page and the glass made from it, patch/ccfrost.c gl_*), its slide in and out
 * (the content moved by off, the glass's alpha with it, as the Control Center's grows with its pull), the drag up that follows the finger, the grabber, and the taps below the last row that
 * close it. With no glass (no picture, no memory, a format the blur does not take) the page is as before: black, stock's slide (M1_PULL), no drag. */
static struct {
    void *win, *grab, *list, *below, *glass;
    unsigned ubmp
        [2]
        [BITMAP_T_SIZE /
         4]; /* the page beneath, sharp (window_manager_snap_prev_window fills it): the one shown, ubmp[cur], and the one a new picture is taken into */
    int cur, under; /* under: 1 while ubmp[cur] holds a picture */
    int x0, y0, wy,
        on; /* on: 1 pressed, 2 dragging up (the moves are ours), 3 a press during a slide (swallowed to its release), 4 a press on the volume bar */
    int off, to, closing, ly,
        py; /* the content's offset (0 in place, -VD_TRAVEL out of view); where the slide goes; the last two moves' y for the flick */
    int shown; /* 1 once a frame showed the slide (it moves from then: its first frame is its start) */
    unsigned g0, timer, lt, pt,
        tint; /* when the slide was asked for (it moves by VD_SHOW_WAIT_MS even unshown: a window over ours); its timer; the last two moves' times; the glass's tint */
    unsigned retake, tries; /* the timer that makes the glass again once nothing slides (vd_fg), and its tries left */
    int self; /* 1 while our own EVT_POINTER_ABORT goes down the window (vd_cancel_press) */
} vd __attribute__((section(".scratch")));

static int vd_abs(int v) { return v < 0 ? -v : v; }

static void vd_glass_free(void) {
    if (vd.glass) bitmap_destroy(vd.glass);
    if (vd.under) bitmap_destroy(vd.ubmp[vd.cur]);
    vd.glass = (void *)0, vd.under = 0, vd.below = (void *)0;
    memset(vd.ubmp[vd.cur], 0, sizeof vd.ubmp[0]);
}

/* The window's own colour in each of its states: clear under the glass, the page's black without it. */
static void vd_bg(unsigned c) {
    static const char *const st[] = {"normal:bg_color", "focused:bg_color", "disable:bg_color"};
    unsigned v[4], i; /* value_t */
    for (i = 0; i < sizeof st / sizeof st[0]; ++i) {
        memset(v, 0, sizeof v);
        value_set_uint32(v, c);
        widget_set_style(vd.win, st[i], v);
    }
}

/* The nearest window under ours that shows, as a slide picks it (none: ours is not the top window, or nothing shows under it). */
static void *vd_below(void) {
    void *wm = window_manager(), *w;
    unsigned n = wm ? widget_count_children(wm) : 0;
    if (!n || widget_get_child(wm, --n) != vd.win) return (void *)0;
    while (n--) {
        w = widget_get_child(wm, n);
        if (widget_is_normal_window(w) && widget_get_visible(w)) return w;
    }
    return (void *)0;
}

/* The glass: a picture of the page beneath (the whole screen, that page at its place) and the glass made from a copy of it, strongest VG_KMAX and less over a bright page (the texts' rows).
 * 1 made (any glass before it freed); 0 not tried (ours not the top window, a slide on the way, a highlighter: the glass before it kept); -1 refused (no picture, no memory, a format the blur
 * does not take: none kept). */
static int vd_glass_make(void) {
    void *wm = window_manager(), *w = vd_below(), *g;
    unsigned *b = vd.ubmp[vd.cur ^ 1], t;
    if (!w || m1_sliding() || *(void **)((char *)wm + WM_HIGHLIGHTER)) return 0;
    memset(b, 0, sizeof vd.ubmp[0]);
    window_manager_snap_prev_window(wm, w, b);
    if (b[0] != SCREEN_W || b[1] != SCREEN_H || vd.wy < 0 || vd.wy + VD_WIN_H > SCREEN_H) {
        bitmap_destroy(b);
        memset(b, 0, sizeof vd.ubmp[0]);
        vd_glass_free();
        return -1;
    }
    t = ui_ink(0xff000000u) & 255u;
    g = gl_copy(b);
    if (!g || !gl_frost(g, vd.wy, vd.wy + VD_PANEL_H, t, VG_KMAX, VG_VMAX)) {
        if (g) bitmap_destroy(g);
        bitmap_destroy(b);
        memset(b, 0, sizeof vd.ubmp[0]);
        vd_glass_free();
        return -1;
    }
    vd_glass_free(); /* the old picture and glass, in ubmp[cur] */
    vd.cur ^= 1;
    vd.glass = g, vd.under = 1, vd.below = w, vd.tint = t;
    return 1;
}

/* The sharp picture taken again (the glass kept), as the content starts to leave: the page beneath as it is now (a playing page's progress, the clock), so the window's close shows no jump.
 * Kept as it was when the picture cannot be taken. */
static void vd_sharp_again(void) {
    void *wm = window_manager();
    unsigned *b = vd.ubmp[vd.cur ^ 1];
    if (!vd.glass || !vd.under || vd_below() != vd.below || m1_sliding() || *(void **)((char *)wm + WM_HIGHLIGHTER))
        return;
    memset(b, 0, sizeof vd.ubmp[0]);
    window_manager_snap_prev_window(wm, vd.below, b);
    if (b[0] != SCREEN_W || b[1] != SCREEN_H) {
        bitmap_destroy(b);
        memset(b, 0, sizeof vd.ubmp[0]);
        return;
    }
    bitmap_destroy(vd.ubmp[vd.cur]);
    memset(vd.ubmp[vd.cur], 0, sizeof vd.ubmp[0]);
    vd.cur ^= 1;
}

/* The glass's alpha: 0 with the content out of view, 255 in place. */
static unsigned vd_alpha(void) { return (unsigned)(VD_TRAVEL + vd.off) * 255u / VD_TRAVEL; }

static void vd_set_off(int off) {
    off = off > 0 ? 0 : off < -VD_TRAVEL ? -VD_TRAVEL : off;
    if (off == vd.off) return;
    vd.off = off;
    if (vd.list) widget_move(vd.list, widget_get_prop_int(vd.list, "x", 0), off);
    widget_invalidate_force(vd.win, (void *)0); /* (the glass changes over the whole window) */
}

static int vd_frame(const void *timer);

/* The content slides to `to` as the Control Center's panel does (stock's slide timer 0x47596c: VD_STEP px a tick of a VD_FRAME_MS timer, at an even speed); closing: then the window
 * closes, as it is (nothing slides again). It moves from the next frame shown. */
static void vd_go(int to, int closing) {
    vd.to = to, vd.closing = closing, vd.shown = 0, vd.g0 = time_now_ms();
    if (!vd.timer) vd.timer = timer_add(vd_frame, (void *)0, VD_FRAME_MS);
    if (!vd.timer) { /* (no timer: there at once) */
        vd_set_off(to);
        if (closing) m1_close_still(vd.win);
        return;
    }
    widget_invalidate_force(vd.win, (void *)0);
}

static int vd_frame(const void *timer) {
    int d;
    (void)timer;
    if (!vd.win) return RET_REMOVE;
    if (!vd.shown && (int)(time_now_ms() - vd.g0) < VD_SHOW_WAIT_MS) return RET_REPEAT; /* (not shown yet) */
    d = vd.to - vd.off;
    vd_set_off(d > VD_STEP ? vd.off + VD_STEP : d < -VD_STEP ? vd.off - VD_STEP : vd.to);
    if (vd.off != vd.to) return RET_REPEAT;
    vd.timer = 0;
    if (vd.closing) m1_close_still(vd.win);
    return RET_REMOVE;
}

static void vd_retake_start(void);

/* The window's EVT_BEFORE_PAINT: the page beneath, the glass over it at the content's alpha (the window's own colour is clear while there is glass). Another tint than the glass's (Light Mode
 * switched by the clock while the drawer is open) makes the glass again, from a timer (never inside a paint). */
static int vd_paint_bg(void *win, void *e) {
    void *canvas = e ? *(void **)((char *)e + EVENT_PAINT_CANVAS) : (void *)0;
    if (!canvas || win != vd.win || !vd.glass) return RET_OK;
    if (vd.timer) vd.shown = 1; /* (a slide moves from the frame that shows it) */
    if (!vd.retake && (ui_ink(0xff000000u) & 255u) != vd.tint) vd_retake_start();
    gl_draw(canvas, vd.ubmp, vd.glass, vd_alpha(), vd.wy, 0, SCREEN_W, VD_WIN_H);
    return RET_OK;
}

static int vd_paint(void *win, void *e) {
    void *canvas = e ? *(void **)((char *)e + EVENT_PAINT_CANVAS) : (void *)0;
    if (canvas && win == vd.win && vd.grab)
        vp_blit(canvas, vd.grab, 0, VD_GRAB_W, VD_GRAB_H, (widget_get_prop_int(win, "w", 320) - VD_GRAB_W) / 2,
                VD_GRAB_Y + vd.off);
    return RET_OK;
}

/* The press under the finger cancelled as a scroll_view cancels one (the pointer event, 0x30 bytes, as EVT_POINTER_ABORT down the window's target chain): no click, no pressed row left
 * when the drag gives the drawer back (patch/edgeback.c eb_abort). */
static void vd_cancel_press(void *e) {
    unsigned ev[12];
    int i;
    for (i = 0; i < 12; i++) ev[i] = ((unsigned *)e)[i];
    ev[0] = EVT_POINTER_ABORT;
    vd.self = 1;
    widget_dispatch_event_to_target_recursive(vd.win, ev);
    vd.self = 0;
}

static int vd_up_swipe(int dx, int dy) { return -dy >= VD_SWIPE_PX && -dy >= 2 * vd_abs(dx); }

/* 1: window y is on the volume bar (stock's slider: a drag there is the volume's). */
static int vd_on_bar(int y) {
    void *s = widget_lookup(vd.win, "vol_slider", 1), *p;
    int top = 0;
    if (!s) return 0;
    for (p = s; p && p != vd.win; p = *(void **)((char *)p + W_PARENT)) top += I(p, 4);
    return p == vd.win && y >= top && y < top + I(s, 0xc);
}

/* Closes the drawer: on glass the content slides up from where it is (sharp: the picture of the page beneath taken again first, as a drag's claim does), else stock's
 * slide back up. */
static void vd_close(int sharp) {
    if (!vd.glass) {
        m1_close_up(vd.win);
        return;
    }
    if (sharp) vd_sharp_again();
    vd_go(-VD_TRAVEL, 1);
}

static int vd_touch(void *win, void *e) {
    int type = e ? *(int *)e : 0, x, y, dx, dy, on = vd.on;
    unsigned now = time_now_ms();
    if (!e || win != vd.win || vd.self) return RET_OK;
    if (type == EVT_POINTER_ABORT) {
        vd.on = 0;
        if (on == 2) vd_go(0, 0); /* (a drag taken away: back in place) */
        return RET_OK;
    }
    x = *(int *)((char *)e + PE_X);
    y = *(int *)((char *)e + PE_Y) - vd.wy;
    if (type == EVT_POINTER_DOWN_BEFORE) {
        /* The grabber sits in stock's bottom 20 px swipe-up-to-Home zone (docs/modules/gestures.md) (on_wm_before_tsdown_fun stored this press's y
         * first): a press on the drawer is never a Home swipe, so a push-up from the grabber closes the drawer only
         * (patch/coverflow.c on_scrub). */
        *(volatile int *)BEFORE_PRESS_Y = 0;
        if (vd.timer) { /* the content on its way: the press is nobody's */
            vd.on = 3;
            return RET_STOP;
        }
        vd.on = 1, vd.x0 = x, vd.y0 = y, vd.ly = vd.py = y, vd.lt = vd.pt = now;
        if (vd_on_bar(y)) vd.on = 4; /* (the volume's drag: never the drawer's) */
        return RET_OK;
    }
    if (on == 3) {
        if (type == EVT_POINTER_UP_BEFORE) vd.on = 0;
        return RET_STOP;
    }
    if (!on || on == 4) {
        if (type == EVT_POINTER_UP_BEFORE) vd.on = 0;
        return RET_OK;
    }
    dx = x - vd.x0, dy = y - vd.y0;
    if (type == EVT_POINTER_MOVE_BEFORE) {
        if (on == 1 && vd_up_swipe(dx, dy)) {
            vd.on = on = 2; /* from here the moves are the drawer's: the row under the finger lets go */
            vd_cancel_press(e);
            vd_sharp_again();
        }
        if (on != 2) return RET_OK;
        vd.py = vd.ly, vd.pt = vd.lt, vd.ly = y, vd.lt = now;
        if (vd.glass)
            vd_set_off(dy + VD_SWIPE_PX); /* (the content follows the finger from where the drag was taken: no jump) */
        return RET_STOP;
    }
    if (type != EVT_POINTER_UP_BEFORE) return RET_OK;
    vd.on = 0;
    if (on == 2 && vd.glass) { /* a drag: far enough, or a flick up, closes; else back in place */
        unsigned dt = now - vd.pt;
        int v = dt ? (vd.py - y) * 1000 / (int)dt : 0;
        if (-vd.off >= VD_CLOSE_PX || (v >= VD_FLICK_V && -vd.off >= VD_FLICK_PX))
            vd_close(0);
        else
            vd_go(0, 0);
        return RET_STOP;
    }
    if (on == 2 || vd_up_swipe(dx, dy) || (vd.y0 >= VD_PANEL_H && vd_abs(dx) <= VD_TAP_PX && vd_abs(dy) <= VD_TAP_PX)) {
        vd_close(on != 2);
        return RET_STOP;
    }
    return RET_OK;
}

/* The glass made again (vd_fg): tried at once, then every VD_RETAKE_MS while anything slides or is over the page, VD_RETAKE_TRIES times at most (the glass before it shown meanwhile). A refusal
 * leaves the page's black: a picture of the page that was beneath is never shown over another. */
static int vd_retake_try(void) {
    int r = vd_glass_make();
    if (!r) return 0;
    if (r < 0) vd_bg(0xff000000u);
    widget_invalidate_force(vd.win, (void *)0);
    return 1;
}

/* 1: the glass is of the page beneath, in the tint of now. */
static int vd_fresh(void) { return vd_below() == vd.below && (ui_ink(0xff000000u) & 255u) == vd.tint; }

static int vd_retake_tick(const void *timer) {
    (void)timer;
    if (!vd.win || !vd.glass || vd_fresh() || vd_retake_try() || !--vd.tries) {
        vd.retake = 0;
        return RET_REMOVE;
    }
    return RET_REPEAT;
}

static void vd_retake_start(void) {
    vd.tries = VD_RETAKE_TRIES;
    vd.retake = timer_add(vd_retake_tick, (void *)0, VD_RETAKE_MS);
}

/* Back in front (a page it opened closed, or it was restacked over another page): another page beneath, or another tint (Light Mode by the clock), makes the glass again. */
static int vd_fg(void *win, void *e) {
    (void)e;
    if (win != vd.win || !vd.glass || vd.retake || vd_fresh()) return RET_OK;
    if (!vd_retake_try()) vd_retake_start();
    return RET_OK;
}

static int vd_gone(void *win, void *e) {
    (void)e;
    if (win != vd.win) return RET_OK;
    if (vd.grab) bitmap_destroy(vd.grab);
    m1_timer_stop(&vd.timer);
    m1_timer_stop(&vd.retake);
    vd_glass_free();
    memset(&vd, 0, sizeof vd);
    return RET_OK;
}

/* The page as a drawer under the status bar: no navbar (hidden, insensitive: names kept), the list at the window's top down to VD_LIST_H, the grabber under it, the glass under all of it with the
 * content sliding in (else stock's slide, M1_PULL, patch/m1plus.c open_page), the drag up and the tap below to close. DOWN last: a listener that cannot be bound leaves no gesture half bound. */
static void vd_start(void *win) {
    void *nav = widget_lookup(win, "navigationbar_view", 1), *list = widget_lookup(win, "pod_listview", 1);
    if (vd.win) vd_gone(vd.win, (void *)0);
    if (!nav || !list) return;
    m1_show(nav, 0);
    widget_move(list, widget_get_prop_int(list, "x", 0), 0);
    widget_resize(list, widget_get_prop_int(list, "w", 320),
                  VD_LIST_H); /* the rows end above the grabber (the list holds all of them) */
    vd.win = win, vd.list = list;
    vd.wy = widget_get_prop_int(win, "y", 0);
    vd.grab = m1_asset_rgba(win, "drop_grabber", VD_GRAB_W, VD_GRAB_H, 0);
    if (!widget_on(win, EVT_DESTROY, (void *)vd_gone, win)) {
        memset(&vd, 0, sizeof vd);
        return;
    }
    widget_on(win, EVT_AFTER_PAINT, (void *)vd_paint, win);
    if (vd_glass_make() > 0 && widget_on(win, EVT_BEFORE_PAINT, (void *)vd_paint_bg, win)) {
        vd_bg(0); /* the window's own colour clear: the glass is under everything */
        widget_set_prop_str(win, "open_anim_hint", ""); /* (the content slides in over the glass instead) */
        vd.off = 0;
        vd_set_off(-VD_TRAVEL);
        vd_go(0, 0);
        widget_on(win, EVT_WINDOW_TO_FG, (void *)vd_fg, win);
    } else
        vd_glass_free();
    if (widget_on(win, EVT_POINTER_MOVE_BEFORE, (void *)vd_touch, win) &&
        widget_on(win, EVT_POINTER_UP_BEFORE, (void *)vd_touch, win) &&
        widget_on(win, EVT_POINTER_ABORT, (void *)vd_touch, win))
        widget_on(win, EVT_POINTER_DOWN_BEFORE, (void *)vd_touch, win);
}

void volpage_opened(void *win) {
    void *bar;
    if (!win) return;
    vd_start(win);
    if (vb.win) vp_gone(vb.win, (void *)0); /* (a window of ours that was never told: not expected) */
    bar = widget_lookup(win, "pod_volbar", 1);
    if (bar) {
        vb.win = win;
        vb.track = m1_asset_rgba(win, "pod_vol_track", VB_W, VB_H, 0);
        vb.fill = m1_asset_rgba(win, "pod_vol_fill", VB_W, VB_H, 0);
        vb.ink = m1_asset_rgba(win, "pod_vol_ink", VB_ICON, VB_ICON, 0);
        vb.glyph = m1_asset_rgba(win, "pod_ci_volume", VB_ICON, VB_ICON, 0);
        widget_on(bar, EVT_BEFORE_PAINT, (void *)vp_paint, (void *)0);
        widget_on(win, EVT_DESTROY, (void *)vp_gone, win);
    }
    vp_refresh(win); /* before the handlers are bound: setting the slider is not a change to save */
    vp_bind(widget_lookup(win, "vol_slider", 1), EVT_VALUE_CHANGING, VOLP_SLIDER, win);
    vp_bind(widget_lookup(win, "btn_add", 1), EVT_CLICK, VOLP_ADD, win);
    vp_bind(widget_lookup(win, "btn_dec", 1), EVT_CLICK, VOLP_DEC, win);
    widget_on(win, EVT_KEY_UP, (void *)vp_key, win);
    widget_on(win, EVT_WINDOW_TO_FG, (void *)vp_fg, win);
}

/* The second card's rows (k: 0 Max Volume, 1 Channel Balance, 2 Volume & Sound, 3 Output; the generic row handler of patch/m1plus.c calls this for the Volume page's rows): the target page by its window, as the
 * pull-down's tiles do: in the stack, its sub-pages are closed and it is restacked; else it is opened. */
void volpage_go(int k) {
    static const struct {
        const char *win;
        int (*open)(void);
    } go[] = {{"m1plus_psmaxvol_page", pod_open_psmaxvol},
              {"m1plus_psbal_page", pod_open_psbal},
              {"m1plus_psvolume_page", pod_open_psvolume},
              {"m1plus_psoutput_page", pod_open_psoutput}};
    if (k >= 0 && k < (int)(sizeof go / sizeof go[0])) pd_open_page(go[k].win, go[k].open, 0);
}

static int vp_top_is(const char *name) {
    void *wm = window_manager(), *top = wm ? window_manager_get_top_window(wm) : (void *)0;
    const char *nm = top ? *(const char **)((char *)top + WIDGET_NAME) : (const char *)0;
    return nm && !strcmp(nm, name);
}

/* Tap for Volume (VOLTAP_FILE, ours): 0 off, anything else on (the default). */
int vol_tap_on(void) { return set_read(VOLTAP_FILE, '1') != '0'; }

int vol_tap_toggle(void) { return home_set_digit(VOLTAP_FILE, !vol_tap_on(), 1); }

/* The hook at on_wm_tsup_fun's navigator_to_with_context("dialog/volume_dialog", 2) (the arguments are stock's: the delay slot still loads the name).
 * Stock's strip in front: stock's call. Tap for Volume off, or the VU Meter or Vinyl page in front (their top strip holds their own controls, and an
 * accidental tap there must not cover them): nothing. Else our page, or stock's call if it will not open. */
int vol_tap_open(const char *name, int ctx) {
    if (vp_top_is("volume_dialog")) return navigator_to_with_context(name, (const void *)(long)ctx);
    if (!vol_tap_on() || vupage_front() || vinyl_front()) return RET_OK;
    if (pd_open_page(VOLP_WINDOW, pod_open_volume, 1)) return RET_OK;
    return navigator_to_with_context(name, (const void *)(long)ctx);
}

/* The Key HUD (docs/modules/volume.md "Key HUD"): a hardware volume key steps the volume and shows stock's strip (black, the speaker, a thin bar, the number) over the status bar for VH_MS after the last press, instead of
 * stock's modal dialog (which freezes the page under it and takes every touch). The strip is a view added as the last child of the status bar window (or, when the top main window covers the bar, of that window, at the
 * same screen place), insensitive, painted in its own EVT_BEFORE_PAINT, with the number a label child; the page under it stays live. One at a time (vh); a press with another host moves it. The step is stock's:
 * VOLP_ADD / VOLP_DEC with the view as the window (their refresh looks up the dialog's widget names in it and finds none, so no page's own widget of those names is touched), then VOLP_STOP removes the 3 s auto-close
 * timer they add to it. The strip slides down into place when it shows and back up when the timer ends (then it is hidden), and the fill glides to each new level (vh_anim, one frame timer
 * while either moves; no timer: at once). It is destroyed with its host. */
static struct {
    void *win, *view, *label, *ink, *glyph;
    unsigned timer, anim; /* the hide timer (VH_MS after the last press) and the frame timer (0 none) */
    int x0, y0; /* the view's resting place in its host (screen (0, 0)) */
    int up; /* shown, or sliding in (0: hidden, or sliding out) */
    int s_dir, s_from; /* the slide: 1 in, -1 out, 0 none; the y it started from */
    unsigned s_t0;
    int g_from; /* the fill's glide: from this width (px) to the value's, from g_t0 (0: none) */
    unsigned g_t0;
} vh __attribute__((section(".scratch")));

static void vh_free(void) {
    if (vh.ink) bitmap_destroy(vh.ink);
    if (vh.glyph) bitmap_destroy(vh.glyph);
    memset(&vh, 0, sizeof vh);
}

/* The host went (children are destroyed with it): the images are freed and the timer ends. Called directly before the destroy of a strip on another host (the destroy's own event then finds ctx != vh.view). */
static int vh_gone(void *ctx, void *e) {
    (void)e;
    if (ctx != vh.view) return RET_OK;
    if (vh.timer) widget_remove_timer(ctx, vh.timer);
    if (vh.anim) widget_remove_timer(ctx, vh.anim);
    vh_free();
    return RET_OK;
}

/* The fill's width now: the value's, or on its way there from g_from. */
static int vh_fw(void) {
    int to = vp_value() * VH_BAR_W / 100;
    unsigned dt = time_now_ms() - vh.g_t0;
    if (!vh.g_t0 || (int)dt >= VH_GLIDE_MS) return to;
    return vh.g_from + (to - vh.g_from) * (int)m1_ease(dt, VH_GLIDE_MS) / 256;
}

/* The frame timer: the slide's y (a slide out ends hidden, back at its resting place) and the glide's repaints. */
static int vh_anim(const void *timer) {
    unsigned now = time_now_ms(), e;
    int more = 0, to;
    (void)timer;
    if (!vh.view) return RET_REMOVE;
    if (vh.s_dir) {
        e = m1_ease(now - vh.s_t0, VH_SLIDE_MS);
        to = vh.s_dir > 0 ? vh.y0 : vh.y0 - VH_H;
        widget_move(vh.view, vh.x0, vh.s_from + (to - vh.s_from) * (int)e / 256);
        if (e < 256)
            more = 1;
        else {
            if (vh.s_dir < 0) widget_set_visible(vh.view, 0, 0), widget_move(vh.view, vh.x0, vh.y0);
            vh.s_dir = 0;
        }
    }
    if (vh.g_t0) {
        if ((int)(now - vh.g_t0) < VH_GLIDE_MS)
            more = 1;
        else
            vh.g_t0 = 0;
        widget_invalidate_force(vh.view, (void *)0);
    }
    if (more) return RET_REPEAT;
    vh.anim = 0;
    return RET_REMOVE;
}

/* The frame timer running (0 when it will not start: the caller puts things at their end). */
static int vh_anim_arm(void) {
    if (!vh.anim) vh.anim = widget_add_timer(vh.view, vh_anim, M1_FADE_MS);
    return vh.anim != 0;
}

/* A slide from where the view is now: in (1) to its resting place, out (-1) to just above it. */
static int vh_slide(int dir) {
    vh.s_dir = dir, vh.s_t0 = time_now_ms(), vh.s_from = widget_get_prop_int(vh.view, "y", vh.y0);
    if (vh_anim_arm()) return 1;
    vh.s_dir = 0;
    widget_move(vh.view, vh.x0, vh.y0);
    return 0;
}

/* The hide timer ends: the strip slides up and is then hidden (hidden, it paints nothing and takes no touch); it, its label and the images stay until the host goes (vh_gone), and the
 * next press on the same host shows it again. No frame timer: hidden at once. */
static int vh_tick(const void *timer) {
    (void)timer;
    vh.timer = 0;
    vh.up = 0;
    if (vh.view && !vh_slide(-1)) widget_set_visible(vh.view, 0, 0);
    return RET_REMOVE;
}

/* The bar's fill: the accent, or stock's orange under Neutral. */
static unsigned vh_fill(void) { return pal_accent() != PAL_NEUTRAL ? pal_fill() : VH_ORANGE; }

/* vh.view's EVT_BEFORE_PAINT: the strip, the speaker (white, dark in Light Mode where the strip is light), the track, the fill up to the value (square ends, as stock's) and the Max tick (not on Bluetooth, where stock
 * does not apply Max Volume, nor at 100). */
static int vh_paint(void *ctx, void *e) {
    void *canvas = e ? *(void **)((char *)e + EVENT_PAINT_CANVAS) : (void *)0;
    int fw, tx;
    if (!canvas || ctx != vh.view || !vh.ink || !vh.glyph) return RET_OK;
    ui_fill_color(canvas, VH_BG);
    canvas_fill_rect(canvas, 0, 0, VH_W, VH_H);
    vp_blit(canvas, pal_light() ? vh.ink : vh.glyph, 0, VB_ICON, VB_ICON, VH_ICON_X, (VH_H - VB_ICON) / 2);
    ui_fill_color(canvas, VH_TRACK);
    canvas_fill_rect(canvas, VH_BAR_X, VH_BAR_Y, VH_BAR_W, VH_BAR_H);
    fw = vh_fw();
    if (fw > 0) {
        canvas_set_fill_color(canvas, vh_fill());
        canvas_fill_rect(canvas, VH_BAR_X, VH_BAR_Y, fw, VH_BAR_H);
    }
    if (headset_output != VOLP_BLUETOOTH && max_volume >= 0 && max_volume < 100) {
        tx = max_volume * VH_BAR_W / 100 - VB_TICK_W / 2;
        tx = tx < 0 ? 0 : tx > VH_BAR_W - VB_TICK_W ? VH_BAR_W - VB_TICK_W : tx;
        ui_fill_color(canvas, VB_TICK);
        canvas_fill_rect(canvas, VH_BAR_X + tx, VH_BAR_Y - VH_TICK_OUT, VB_TICK_W, VH_BAR_H + 2 * VH_TICK_OUT);
    }
    return RET_OK;
}

/* The number, right aligned to VH_NUM_R: the label is as wide as its text, so its alignment does not matter. */
static void vh_number(void) {
    char buf[16];
    int tw;
    snprintf(buf, sizeof buf, "%d", vp_value());
    widget_set_text_utf8(vh.label, buf);
    tw = m1_text_w(vh.label, widget_get_text(vh.label));
    widget_move(vh.label, VH_NUM_R - tw - 1, 0);
    widget_resize(vh.label, tw + 2, VH_H);
}

static void vh_style(void *w, const char *prop, unsigned val) {
    static const char *const state[3] = {"normal", "disable", "focused"};
    unsigned v[4]; /* value_t: type at 0, the uint32 at 8 */
    char name[32];
    int i;
    for (i = 0; i < 3; ++i) {
        memset(v, 0, sizeof v);
        value_set_uint32(v, val);
        snprintf(name, sizeof name, "%s:%s", state[i], prop);
        widget_set_style(w, name, v);
    }
}

/* The strip's host: the status bar window, or the top main window when it starts above the bar's bottom (full screen: it covers the bar). */
static void *vh_host(void *win) {
    void *bar = m1_status_bar();
    if (!bar || *(int *)((char *)win + W_Y) < *(int *)((char *)bar + W_Y) + *(int *)((char *)bar + W_H)) return win;
    return bar;
}

/* The view on host at screen (0, 0) (converted by the host's own position), its label and images; 0 and nothing left behind when any of them fails. */
static int vh_make(void *host) {
    void *view = view_create(host, -*(int *)((char *)host + W_X), -*(int *)((char *)host + W_Y), VH_W, VH_H);
    if (!view) return 0;
    memset(&vh, 0, sizeof vh);
    vh.win = host, vh.view = view;
    vh.x0 = -*(int *)((char *)host + W_X), vh.y0 = -*(int *)((char *)host + W_Y);
    if (!widget_on(view, EVT_DESTROY, (void *)vh_gone, view)) {
        vh_free();
        widget_destroy(view);
        return 0;
    }
    widget_set_name(view, "pod_volhud");
    widget_set_sensitive(view, 0);
    vh.label = label_create(view, 0, 0, VH_W, VH_H);
    vh.ink = m1_asset_rgba(host, "pod_vol_ink", VB_ICON, VB_ICON, 0);
    vh.glyph = m1_asset_rgba(host, "pod_ci_volume", VB_ICON, VB_ICON, 0);
    if (!vh.label || !vh.ink || !vh.glyph || !widget_on(view, EVT_BEFORE_PAINT, (void *)vh_paint, view)) {
        /* the images freed and the state clear before the destroy, as for a strip on another host */
        vh_gone(view, (void *)0);
        widget_destroy(view);
        return 0;
    }
    widget_set_sensitive(vh.label, 0);
    vh_style(vh.label, "font_size", VH_NUM_PX);
    vh_style(vh.label, "text_color", VH_NUM);
    return 1;
}

static int vh_stock(int ctx) { return navigator_to_with_context((const char *)VOLKEY_NAME, (const void *)(long)ctx); }

/* The hook at on_wm_keyup_fun's navigator_to_with_context("dialog/volume_dialog", 1) (tools/pod.py VOLKEY_SITE, payload hook 46; a press of a key, never the boot path): a0 is the key event (stock's loads of a0 are nopped),
 * a1 = 1. Anything but a volume key over the top main window itself (a dialog or a popup in front would hold the strip under its snapshot, stock's own strip is one) or a strip that cannot be made: stock's call, no step. */
/* The strip's rectangle in host's coordinates while it shows or slides on host (patch/common.c bar_scrim_paint leaves it out of the bar's dim); 0 when it is not there. */
int vol_hud_rect(void *host, int *r) {
    if (!host || !vh.view || vh.win != host || !(vh.up || vh.s_dir)) return 0;
    r[0] = *(int *)((char *)vh.view + W_X), r[1] = *(int *)((char *)vh.view + W_Y);
    r[2] = *(int *)((char *)vh.view + W_W), r[3] = *(int *)((char *)vh.view + W_H);
    return 1;
}

int vol_key_open(void *event, int ctx) {
    void *wm = window_manager(), *win, *host;
    int key = event ? *(int *)((char *)event + EV_KEY) : 0, fw, shown;
    unsigned n;
    if (access(KILL_SD, F_OK) == 0) return vh_stock(ctx); /* the kill switch: stock's dialog, as before the strip */
    if (!wm || (key != KEY_VOL_UP && key != KEY_VOL_DOWN)) return vh_stock(ctx);
    win = window_manager_get_top_main_window(wm);
    if (!win || window_manager_get_top_window(wm) != win) return vh_stock(ctx);
    if (tenband_volkey(key == KEY_VOL_UP ? 1 : -1))
        return RET_OK; /* a band picked on the 10-Band editor in front takes the key: no volume step */
    host = vh_host(win);
    if (vh.view && vh.win != host) {
        void *old =
            vh.view; /* a strip on another host: destroyed here (the window manager's key handler, not one of its own callbacks); vh_gone first so the state is clear whatever the destroy does */
        vh_gone(old, (void *)0);
        widget_destroy(old);
    }
    if (!vh.view && !vh_make(host)) return vh_stock(ctx);
    n = widget_count_children(host);
    if (n > 1 && widget_get_child(host, n - 1) != vh.view)
        widget_restack(vh.view,
                       n - 1); /* over a child the host made after the strip (the bar's clock and icons included) */
    fw = vh_fw(); /* (what the fill shows now: a strip in view glides from it) */
    if (!vh.up && !vh.s_dir) /* hidden, or just made: it comes from just above the screen */
        widget_move(vh.view, vh.x0, vh.y0 - VH_H), widget_set_visible(vh.view, 1, 0);
    shown = widget_get_prop_int(vh.view, "y", vh.y0) == vh.y0 && vh.up;
    ((int (*)(void *, void *))(key == KEY_VOL_UP ? VOLP_ADD : VOLP_DEC))(vh.view, (void *)0);
    ((void (*)(void *))VOLP_STOP)(vh.view);
    if (!vh.up) { /* hidden or sliding out: it slides down (from where it is) */
        vh.up = 1;
        vh.g_t0 = 0;
        vh_slide(1);
    } else if (shown || vh.s_dir) {
        vh.g_from = fw, vh.g_t0 = time_now_ms() | 1;
        if (!vh_anim_arm()) vh.g_t0 = 0;
    }
    vh_number();
    widget_invalidate_force(vh.view, (void *)0);
    kr_wheel(key == KEY_VOL_UP); /* the wheel's notches at the screen's other edge (patch/keyripple.c) */
    if (vh.timer) widget_remove_timer(vh.view, vh.timer);
    vh.timer = widget_add_timer(vh.view, vh_tick, VH_MS);
    if (!vh.timer) widget_set_visible(vh.view, 0, 0); /* (nothing would hide it) */
    return RET_OK;
}
