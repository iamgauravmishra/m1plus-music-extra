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
 * blitted up to the value so its edge is a straight cut, the speaker glyph in white and in black, split at the edge) and a Max tick. Every refresh invalidates it. Under the card, three rows (Max Volume, Equalizer, Volume &
 * Sound) are the generic Settings rows (patch/m1plus.c); volpage_go opens their pages without a second window.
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

#define volume_word (*(volatile int *)G_VOLUME)
#define bt_volume (*(volatile int *)BT_VOLUME)
#define max_volume (*(volatile int *)MAX_VOLUME)
#define headset_output (*(volatile int *)HEADSET_OUTPUT)
#define vol_showpage (*(volatile int *)VOLP_SHOWPAGE)
#define VOLP_WINDOW "m1plus_volume_page" /* the page's window (the asset's root name) */
#define VOLP_BLUETOOTH 2 /* headset_output: stock's Bluetooth output */

/* The number and the grey line: "Headphones", or "Headphones · Max 80" while Max Volume is below 100 (stock does not apply Max Volume on Bluetooth, so no Max there). */
static void vp_text(void *win) {
    void *num = widget_lookup(win, "pod_volnum", 1), *info = widget_lookup(win, "pod_volinfo", 1);
    char buf[80];
    int bt = headset_output == VOLP_BLUETOOTH, out, n;
    const char *name;
    if (num) {
        snprintf(buf, sizeof buf, "%d", bt ? bt_volume : volume_word);
        widget_set_text_utf8(num, buf);
    }
    if (!info) return;
    out = peqout_current();
    name = bt ? TR("Bluetooth") : out == PO_LINEOUT ? TR("Line Out") : out == PO_USB ? TR("USB DAC") : TR("Headphones");
    n = snprintf(buf, sizeof buf, "%s", name);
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

/* The drawer: the grabber, its touch (a press, then an upward swipe or a tap below the panel) and its look. */
static struct {
    void *win, *grab;
    int x0, y0, wy, on; /* on: 1 pressed, 2 swiping up (the moves are ours) */
} vd __attribute__((section(".scratch")));

static int vd_abs(int v) { return v < 0 ? -v : v; }

static int vd_paint(void *win, void *e) {
    void *canvas = e ? *(void **)((char *)e + EVENT_PAINT_CANVAS) : (void *)0;
    if (canvas && win == vd.win && vd.grab)
        vp_blit(canvas, vd.grab, 0, VD_GRAB_W, VD_GRAB_H, (widget_get_prop_int(win, "w", 320) - VD_GRAB_W) / 2,
                VD_GRAB_Y);
    return RET_OK;
}

static int vd_up_swipe(int dx, int dy) { return -dy >= VD_SWIPE_PX && -dy >= 2 * vd_abs(dx); }

static int vd_touch(void *win, void *e) {
    int type = e ? *(int *)e : 0, x, y, dx, dy, on = vd.on;
    if (!e || win != vd.win) return RET_OK;
    if (type == EVT_POINTER_ABORT) {
        vd.on = 0;
        return RET_OK;
    }
    x = *(int *)((char *)e + PE_X);
    y = *(int *)((char *)e + PE_Y) - vd.wy;
    if (type == EVT_POINTER_DOWN_BEFORE) {
        /* The grabber sits in stock's bottom 20 px swipe-up-to-Home zone (docs/modules/gestures.md) (on_wm_before_tsdown_fun stored this press's y
         * first): a press on the drawer is never a Home swipe, so a push-up from the grabber closes the drawer only
         * (patch/coverflow.c on_scrub). */
        *(volatile int *)BEFORE_PRESS_Y = 0;
        vd.on = 1, vd.x0 = x, vd.y0 = y;
        return RET_OK;
    }
    if (!on) return RET_OK;
    dx = x - vd.x0, dy = y - vd.y0;
    if (type == EVT_POINTER_MOVE_BEFORE) {
        if (on == 1 && vd_up_swipe(dx, dy))
            vd.on = on = 2; /* from here the moves are the drawer's: the bar under the finger stops following */
        return on == 2 ? RET_STOP : RET_OK;
    }
    if (type != EVT_POINTER_UP_BEFORE) return RET_OK;
    vd.on = 0;
    if (on == 2 || vd_up_swipe(dx, dy) || (vd.y0 >= VD_PANEL_H && vd_abs(dx) <= VD_TAP_PX && vd_abs(dy) <= VD_TAP_PX)) {
        m1_close_up(win);
        return RET_STOP;
    }
    return RET_OK;
}

static int vd_gone(void *win, void *e) {
    (void)e;
    if (win != vd.win) return RET_OK;
    if (vd.grab) bitmap_destroy(vd.grab);
    memset(&vd, 0, sizeof vd);
    return RET_OK;
}

/* The page as a drawer under the status bar: no navbar (hidden, insensitive: names kept), the list at the window's top down to VD_LIST_H, the grabber in the strip under it, the swipe up and the tap below to close. Its open is M1_PULL
 * (patch/m1plus.c open_page). DOWN last: a listener that cannot be bound leaves no gesture half bound. */
static void vd_start(void *win) {
    void *nav = widget_lookup(win, "navigationbar_view", 1), *list = widget_lookup(win, "pod_listview", 1);
    if (vd.win) vd_gone(vd.win, (void *)0);
    if (!nav || !list) return;
    m1_show(nav, 0);
    widget_move(list, widget_get_prop_int(list, "x", 0), 0);
    widget_resize(list, widget_get_prop_int(list, "w", 320),
                  VD_LIST_H); /* the rows stop above the grabber's strip (they scroll) */
    vd.win = win;
    vd.wy = widget_get_prop_int(win, "y", 0);
    vd.grab = m1_asset_rgba(win, "drop_grabber", VD_GRAB_W, VD_GRAB_H, 0);
    widget_on(win, EVT_DESTROY, (void *)vd_gone, win);
    widget_on(win, EVT_AFTER_PAINT, (void *)vd_paint, win);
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

/* The second card's rows (k: 0 Gain, 1 Max Volume, 2 Channel Balance, 3 Equalizer, 4 Volume & Sound; the generic row handler of patch/m1plus.c calls this for the Volume page's rows): the target page by its window, as the
 * pull-down's tiles do: in the stack, its sub-pages are closed and it is restacked; else it is opened. */
void volpage_go(int k) {
    static const struct {
        const char *win;
        int (*open)(void);
    } go[] = {{"m1plus_psgain_page", pod_open_psgain},
              {"m1plus_psmaxvol_page", pod_open_psmaxvol},
              {"m1plus_psbal_page", pod_open_psbal},
              {"m1plus_peq_page", pod_open_peq},
              {"m1plus_psvolume_page", pod_open_psvolume}};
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
    kr_wheel(key == KEY_VOL_UP); /* the wheel's ripple at the screen's other edge (patch/keyripple.c) */
    if (vh.timer) widget_remove_timer(vh.view, vh.timer);
    vh.timer = widget_add_timer(vh.view, vh_tick, VH_MS);
    if (!vh.timer) widget_set_visible(vh.view, 0, 0); /* (nothing would hide it) */
    return RET_OK;
}
