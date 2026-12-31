/* Line Out guard (docs/modules/lineout.md "Line Out guard").
 *
 * Copyright (c) 2026 Xin. MIT licence (see LICENSE).
 *
 * While Line Out is on (stock's byte 0xa0a1c7), a plug going in or out of either jack, the player powering on, or the player waking from standby turns it off before anything else can
 * play: the sound is muted (a plug change on the jacks), playback is paused, Line Out goes off as the pull-down's Output tile turns it off (stock's own headphone gain back, the byte, the
 * saved OUTPUTWAY), the volume is left at most LG_SAFE_VOL and set through stock's set_devicevolume, then the sound comes back on at that level. A full-screen red warning then asks what is
 * plugged in: Use Headphones closes it (Line Out stays off), a LG_HOLD_MS hold of its round button turns Line Out on at the chosen level, still paused. Nothing else brings Line Out back:
 * the play key, a headset or Bluetooth control, DLNA, AirPlay and Resume all play at the headphone level, since the byte is off.
 *
 * Where it runs:
 * - payload hook 56, on_wm_idle_status's check_headset_status call (every idle pass): while the byte is set, both detect pins are read here first (stock reads the 3.5 mm one only while
 *   the 4.4 mm jack is empty), and any change from the last pass trips the guard before stock's own check switches the output; with the byte clear it is one load and stock's call.
 * - payload hook 47 (patch/btsync.c btsync_dispatch, first): config_init's set_devicevolume at boot (its return address LG_RA_BOOT) with the byte set from config.ini trips the guard
 *   there, so config_init's own call already sends the headphone volume and its later mclSetGainMode(1) is skipped (it rereads the byte).
 * - payload hook 57, into_standby's toolsIntoStandby call: right after the player wakes (before stock restarts the player), with the byte set.
 * The warning owed is kept in LG_FILE until it is answered or closed, so a power cut brings it back at the next boot. Under the kill switch nothing of this runs (stock's behaviour).
 */
#include "offsets.inc"
#include "stock.h"
#include "common.h"
#include "home.h"
#include "i18n.h"
#include "entries.h"
#include "lineout.h"
#include "loguard.h"
#include "lyrics.h"

#define lineout_byte (*(volatile unsigned char *)LINEOUT_FLAG)
#define volume_word (*(volatile int *)G_VOLUME)
#define LG_WINDOW "m1plus_lowarn_page"

enum { LG_JACK, LG_BOOT, LG_WAKE };

static struct {
    int bal, po; /* the detect pins as last read while the byte was set */
    int armed; /* bal / po hold a reading (the byte was set at the last pass) */
    int loaded, owed; /* LG_FILE read; the warning is owed */
    int show,
        boot; /* open the warning at an idle pass; it came from boot (wait LG_SHOW_DELAY_MS after the first pass) */
    unsigned first, since, last_try; /* the first idle pass; when the first open was tried; the last try */
    void *win, *view, *cap, *disc;
    unsigned timer, pins_timer, t0;
    int down; /* 1: Use Headphones pressed, 2: the hold */
    int jack; /* a jack is plugged (the hold is enabled) */
    int answered; /* the warning was answered: its close is not a second answer */
    m1_tap_t tap;
} lg __attribute__((section(".scratch")));

static int lg_live(void) { return access(KILL_SD, F_OK) != 0; }

static int lg_owed(void) {
    if (!lg.loaded) {
        lg.owed = set_read(LG_FILE, '0') == '1';
        lg.loaded = 1;
    }
    return lg.owed;
}

static void lg_owe(int on) {
    if (lg_owed() == on) return; /* (read first: an answer clears a warning owed from before a power cut) */
    lg.owed = on;
    home_write_atomic(LG_FILE, on ? "1\n" : "0\n");
}

/* Line Out off as the pull-down's Output tile turns it off (0x4750a4): stock's own gain mode back (not stored), the byte, the saved OUTPUTWAY. clamp: the volume at most LG_SAFE_VOL (saved).
 * Then stock's set_devicevolume while the output is not Bluetooth (the tile's condition), except at boot, where config_init's own call follows. */
static void lg_lo_off(int clamp, int boot) {
    mclSetGainMode(mclGetGainMode(), 0);
    lineout_byte = 0;
    write_int_config(0, "SYSSET", "OUTPUTWAY");
    if (clamp && volume_word > LG_SAFE_VOL) {
        volume_word = LG_SAFE_VOL;
        write_int_config(LG_SAFE_VOL, "PLAYSET", "VOLUME");
    }
    if (!boot && *(volatile int *)HEADSET_OUTPUT != 2) set_devicevolume(volume_word);
}

/* Line Out on as the tile turns it on after its question (0x474f88): the gain (hook 53's body: the rise starts from the volume as it was), the byte, the saved OUTPUTWAY, stock's
 * set_devicevolume (the Line Out branch, at the chosen level). */
static void lg_lo_on(void) {
    lo_gain_on(1, 0);
    lineout_byte = 1;
    write_int_config(1, "SYSSET", "OUTPUTWAY");
    if (*(volatile int *)HEADSET_OUTPUT != 2) set_devicevolume(volume_word);
}

static void lg_want_show(int boot) { lg.show = 1, lg.boot = boot, lg.since = 0, lg.last_try = 0; }

/* Pause when playing, as stock's unplug pauses (set_hs_po_output): the player and every listener told. */
static void lg_pause_playing(void) {
    if (mclGetPlayStatus() != LG_PLAYING) return;
    mclSetPause();
    notifyPlayStatus();
    dmrNotifyPlayStatus();
    sendBtHeadsetPlayStatus();
}

/* The trip: 1 when the sound was muted here (the caller turns it back on after stock's own check). */
static int lg_trip(int how) {
    int jacks = mclGetOutputWay() == 0 && *(volatile int *)HEADSET_OUTPUT != 2, muted = 0;
    if (how == LG_JACK && jacks) {
        mclSetMute(1);
        muted = 1;
    }
    if (how != LG_BOOT && jacks) lg_pause_playing();
    lg_lo_off(1, how == LG_BOOT);
    lg_owe(1);
    lg_want_show(how == LG_BOOT);
    return muted;
}

static void *lg_top(void) {
    void *wm = window_manager();
    return wm ? window_manager_get_top_window(wm) : (void *)0;
}

/* The owed warning, at an idle pass: opened (or brought back in front) when nothing else is in the way, for LG_RAISE_MS after the first try; a dialog in front (the pull-down, a
 * question) waits. At most one try every 500 ms. */
static void lg_show_tick(void) {
    unsigned now;
    void *top;
    if (!lg.show) return;
    now = (unsigned)time_now_ms();
    if (!lg.first) lg.first = now | 1;
    if (lg.boot && (int)(now - lg.first) < LG_SHOW_DELAY_MS) return; /* (signed: the stamps carry | 1, one past now) */
    if (!lg_live() || !lg_owed()) {
        lg.show = 0;
        return;
    }
    if (!lg.since) lg.since = now | 1;
    if ((int)(now - lg.since) > LG_RAISE_MS) {
        lg.show = 0;
        return;
    }
    if (lg.last_try && (int)(now - lg.last_try) < 500) return;
    lg.last_try = now | 1;
    top = lg_top();
    if (lg.win && top == lg.win) return; /* up and in front: kept in front until LG_RAISE_MS */
    if (top && widget_is_dialog(top)) return;
    if (!m1_screen_lit()) awake_screen();
    pd_open_page(LG_WINDOW, pod_open_lowarn, 1);
}

/* Payload hook 56: on_wm_idle_status's check_headset_status call. */
int lg_poll(void) {
    int bal, po, muted = 0, r;
    if (!lineout_byte || !lg_live()) {
        lg.armed = 0;
        r = check_headset_status();
        lg_show_tick();
        return r;
    }
    bal = toolsGpioGetValue(LG_PIN_BAL);
    po = toolsGpioGetValue(LG_PIN_PO);
    if (!lg.armed) { /* the first pass with the byte set: against stock's own last reading (a plug changed since the last pass, before Line Out went on) */
        lg.armed = 1;
        lg.bal = *(volatile int *)LG_BAL_STATE;
        lg.po = lg.bal ? po
                       : *(volatile int *)LG_PO_STATE; /* (stock keeps no 3.5 mm reading while the 4.4 mm jack is in) */
    }
    if (bal != lg.bal || po != lg.po) {
        muted = lg_trip(LG_JACK);
        lg.armed = 0;
    }
    lg.bal = bal, lg.po = po;
    r = check_headset_status(); /* stock's switch of the output, now at the headphone level */
    if (muted) mclSetMute(0);
    lg_show_tick();
    return r;
}

/* Payload hook 47, first (patch/btsync.c): the volume its call goes on with. At boot (config_init) with the byte set: the trip, and the call sends the headphone volume. */
int lg_volume_call(int vol, unsigned ra) {
    if (ra != LG_RA_BOOT || !lg_live()) return vol;
    if (lineout_byte) {
        lg_trip(LG_BOOT);
        return volume_word;
    }
    if (lg_owed()) lg_want_show(1); /* a warning nobody answered before the power went */
    return vol;
}

/* Payload hook 57: into_standby's toolsIntoStandby call, which returns when the player wakes. */
int lg_standby(void) {
    int r = toolsIntoStandby();
    if (lineout_byte && lg_live()) lg_trip(LG_WAKE);
    return r;
}

/* ---------------------------------------------------------------------------
 * Settings > Playback > Playback Settings > Output > Line Out: the tile's switch. On asks stock's own question (msg_lowarn, the tile's), off is the tile's off (no clamp). */
int lg_setting(void) { return lineout_byte != 0; }

/* The tile's own question (its kind and text: 0x474f1c .. 0x474f50), modal through patch/m1plus.c pod_confirm_dialog (the scrim). 1 for Yes. */
static int lg_confirm(void) {
    struct {
        int kind, ms;
        char text[MSGINFO_TEXT], text2[MSGINFO_TEXT];
    } info;
    const char *t = TR("msg_lowarn");
    unsigned i;
    memset(&info, 0, sizeof info);
    info.kind = LG_CONFIRM_KIND;
    for (i = 0; t[i] && i < sizeof info.text - 1; ++i) info.text[i] = t[i];
    return pod_confirm_dialog(&info) == CONFIRM_YES;
}

int lg_toggle(void) {
    if (lineout_byte) {
        lg_lo_off(0, 0);
        return 0;
    }
    if (!lg_confirm()) return 0;
    lg_lo_on();
    lg_owe(0);
    return lineout_byte != 0;
}

/* ---------------------------------------------------------------------------
 * The warning page. */

/* sin of 0, 5, .. 90 degrees, times 1024 (the ring's dots: the test checks the table). */
static const short lg_sin[19] = {0,   89,  178, 265, 350, 433, 512,  587,  658, 724,
                                 784, 839, 887, 928, 962, 989, 1008, 1020, 1024};

static int lg_sin5(int i) { /* sin(i * 5 degrees) * 1024, any i */
    i %= 72;
    if (i < 0) i += 72;
    if (i <= 18) return lg_sin[i];
    if (i <= 36) return lg_sin[36 - i];
    if (i <= 54) return -lg_sin[i - 36];
    return -lg_sin[72 - i];
}

static int lg_jack_in(void) { return toolsGpioGetValue(LG_PIN_BAL) == 1 || toolsGpioGetValue(LG_PIN_PO) == 1; }

static void lg_style(void *w, const char *prop, unsigned val) {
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

static void *lg_label(void *view, int x, int y, int w, int h, int px, unsigned ink, const char *text, int wrap) {
    void *l = label_create(view, x, y, w, h);
    if (!l) return l;
    widget_set_sensitive(l, 0);
    lg_style(l, "font_size", (unsigned)px);
    lg_style(l, "text_color", ink);
    lg_style(l, "text_align_h", 1); /* centre */
    lg_style(l, "text_align_v", 1); /* middle */
    if (wrap) {
        label_set_line_wrap(l, 1);
        widget_set_prop_bool(l, "word_wrap", 1);
    }
    widget_set_text_utf8(l, text);
    return l;
}

/* The hold's progress, 0 .. LG_RING_N dots. */
static int lg_progress(void) {
    unsigned dt;
    if (lg.down != 2) return 0;
    dt = (unsigned)time_now_ms() - lg.t0;
    return dt >= LG_HOLD_MS ? LG_RING_N : (int)(dt * LG_RING_N / LG_HOLD_MS);
}

static int lg_paint(void *ctx, void *e) {
    void *canvas = e ? *(void **)((char *)e + EVENT_PAINT_CANVAS) : (void *)0;
    int i, n = lg_progress(), d = LG_RING_DOT;
    (void)ctx;
    if (!canvas) return RET_OK;
    canvas_set_fill_color(canvas, LG_BG);
    canvas_fill_rect(canvas, 0, 0, LG_W, LG_H);
    canvas_set_fill_color(canvas, LG_BAND);
    canvas_fill_rect(canvas, 0, LG_BAND_Y, LG_W, LG_BAND_H);
    m1_capsule(canvas, LG_H, LG_PAD, LG_BTN_Y, LG_W - 2 * LG_PAD, LG_BTN_H, LG_BTN_H / 2,
               lg.down == 1 ? 0xffdddddd : LG_INK);
    m1_capsule(canvas, LG_H, LG_HOLD_CX - LG_HOLD_R, LG_HOLD_CY - LG_HOLD_R, 2 * LG_HOLD_R, 2 * LG_HOLD_R, LG_HOLD_R,
               lg.jack ? LG_BTN_INK : LG_BAND);
    for (i = 0; i < LG_RING_N; ++i) {
        int x = LG_HOLD_CX + LG_RING_R * lg_sin5(i) / 1024, y = LG_HOLD_CY - LG_RING_R * lg_sin5(i + 18) / 1024;
        m1_capsule(canvas, LG_H, x - d / 2, y - d / 2, d, d, d / 2, i < n ? LG_INK : LG_DIM);
    }
    return RET_OK;
}

static void lg_caption(void) {
    if (!lg.cap) return;
    widget_set_text_utf8(lg.cap, lg.jack ? TR("Hold 3 seconds for Line Out") : TR("Plug in the amplifier first"));
    lg_style(lg.cap, "text_color", lg.jack ? LG_INK : LG_DIM);
}

static void lg_close(void) {
    void *win = lg.win;
    lg.answered = 1;
    lg.show = 0;
    lg_owe(0);
    if (win) m1_close_down(win);
}

static void lg_hold_stop(void) {
    if (lg.timer && lg.view) widget_remove_timer(lg.view, lg.timer);
    lg.timer = 0;
    if (lg.down) {
        lg.down = 0;
        if (lg.view) widget_invalidate_force(lg.view, (void *)0);
    }
}

static int lg_hold_tick(const void *timer) {
    (void)timer;
    if (lg.down != 2 || !lg.view) {
        lg.timer = 0;
        return RET_REMOVE;
    }
    if (!lg_jack_in()) { /* the plug came out under the finger */
        lg.timer = 0;
        lg.jack = 0;
        lg_caption();
        lg_hold_stop();
        return RET_REMOVE;
    }
    if ((unsigned)time_now_ms() - lg.t0 >= LG_HOLD_MS) {
        lg.timer = 0, lg.down = 0;
        lg_pause_playing(); /* music started while the page was up (Play, Resume) waits for Play, never rising to Line Out's level */
        lg_lo_on();
        lg_close();
        return RET_REMOVE;
    }
    widget_invalidate_force(lg.view, (void *)0);
    return RET_REPEAT;
}

/* The jacks every 300 ms while the page is up: the hold is enabled only with something plugged in. */
static int lg_pins_tick(const void *timer) {
    int j;
    (void)timer;
    if (!lg.view) {
        lg.pins_timer = 0;
        return RET_REMOVE;
    }
    j = lg_jack_in();
    if (j != lg.jack) {
        lg.jack = j;
        lg_caption();
        if (!j) lg_hold_stop();
        widget_invalidate_force(lg.view, (void *)0);
    }
    return RET_REPEAT;
}

static void lg_local(void *e, int *pt) {
    pt[0] = I(e, PE_X), pt[1] = I(e, PE_Y);
    widget_to_local(lg.view, pt);
}

static int lg_in_btn(const int *pt) {
    return pt[0] >= LG_PAD && pt[0] < LG_W - LG_PAD && pt[1] >= LG_BTN_Y && pt[1] < LG_BTN_Y + LG_BTN_H;
}

static int lg_in_hold(const int *pt, int r) {
    int dx = pt[0] - LG_HOLD_CX, dy = pt[1] - LG_HOLD_CY;
    return dx * dx + dy * dy <= r * r;
}

static int lg_on_down(void *ctx, void *e) {
    int pt[2];
    (void)ctx;
    lg_hold_stop();
    if (!e || !lg.view) return RET_STOP;
    lg_local(e, pt);
    if (lg_in_btn(pt)) {
        lg.down = 1;
        m1_tap_at(&lg.tap, e);
    } else if (lg_in_hold(pt, LG_HOLD_R) && lg.jack) {
        lg.down = 2, lg.t0 = (unsigned)time_now_ms();
        lg.timer = widget_add_timer(lg.view, lg_hold_tick, LG_FRAME_MS);
        if (!lg.timer) lg.down = 0;
    }
    widget_invalidate_force(lg.view, (void *)0);
    return RET_STOP;
}

static int lg_on_move(void *ctx, void *e) {
    int pt[2];
    (void)ctx;
    if (!e || !lg.view || !lg.down) return RET_STOP;
    lg_local(e, pt);
    if ((lg.down == 2 && !lg_in_hold(pt, LG_HOLD_HIT)) || (lg.down == 1 && !m1_tap_near(&lg.tap, e))) lg_hold_stop();
    return RET_STOP;
}

static int lg_on_up(void *ctx, void *e) {
    int pt[2], tap = lg.down == 1;
    (void)ctx;
    if (tap && e && lg.view) {
        lg_local(e, pt);
        tap = lg_in_btn(pt) && m1_tap_near(&lg.tap, e);
    }
    lg_hold_stop(); /* the hold let go early: nothing */
    if (tap) {
        if (lineout_byte) lg_lo_off(1, 0); /* (turned on meanwhile from the tile: headphones means off) */
        lg_close();
    }
    return RET_STOP;
}

static int lg_on_abort(void *ctx, void *e) {
    (void)ctx;
    (void)e;
    lg_hold_stop();
    return RET_OK;
}

/* The window gone, however it closed (Use Headphones, the hold, Back, Home): the warning was heard, Line Out stays as it is. */
static int lg_gone(void *ctx, void *e) {
    (void)e;
    if (ctx != lg.win) return RET_OK;
    if (!lg.answered) lg_owe(0);
    lg.show = 0;
    lg.win = lg.view = lg.cap = lg.disc = (void *)0;
    lg.timer = lg.pins_timer = 0, lg.down = 0; /* (the timers go with the view) */
    return RET_OK;
}

/* open_page's branch for the warning (patch/m1plus.c): no navbar, no list, one full-window view painted here with its labels. */
void lowarn_opened(void *win) {
    void *v;
    if (!win) return;
    m1_show(widget_lookup(win, "navigationbar_view", 1), 0);
    m1_show(widget_lookup(win, "pod_listview", 1), 0);
    if (lg.win && lg.win != win) lg_gone(lg.win, (void *)0);
    lg.win = win, lg.answered = 0, lg.down = 0;
    widget_on(win, EVT_DESTROY, (void *)lg_gone, win);
    v = view_create(win, 0, 0, LG_W, LG_H);
    if (!v) return;
    lg.view = v;
    widget_set_name(v, "pod_lowarn");
    lg.jack = lg_jack_in();
    {
        void *t =
            lg_label(v, LG_PAD, LG_TITLE_Y, LG_W - 2 * LG_PAD, LG_TITLE_H, LG_TITLE_PX, LG_INK, TR("Very loud"), 0);
        if (t) ly_title_face(t, TR("Very loud"));
    }
    lg_label(v, LG_PAD, LG_BAND_Y, LG_W - 2 * LG_PAD, LG_BAND_H, LG_BAND_PX, LG_INK, TR("Can damage your hearing"), 0);
    lg_label(v, LG_PAD, LG_BODY_Y, LG_W - 2 * LG_PAD, LG_BODY_H, LG_BODY_PX, LG_INK,
             TR("Never use with earphones. Is an amplifier connected?"), 1);
    lg_label(v, LG_PAD, LG_BTN_Y, LG_W - 2 * LG_PAD, LG_BTN_H, LG_BTN_PX, LG_BTN_INK, TR("Use Headphones"), 0);
    lg.disc = lg_label(v, LG_HOLD_CX - LG_HOLD_R, LG_HOLD_CY - LG_HOLD_R, 2 * LG_HOLD_R, 2 * LG_HOLD_R, LG_HOLD_PX,
                       LG_INK, TR("Line Out"), 1);
    lg.cap = lg_label(v, LG_PAD, LG_CAP_Y, LG_W - 2 * LG_PAD, LG_CAP_H, LG_CAP_PX, LG_INK, "", 1);
    lg_caption();
    widget_on(v, EVT_BEFORE_PAINT, (void *)lg_paint, v);
    widget_on(v, EVT_POINTER_DOWN, lg_on_down, v);
    widget_on(v, EVT_POINTER_MOVE, lg_on_move, v);
    widget_on(v, EVT_POINTER_UP, lg_on_up, v);
    widget_on(v, EVT_POINTER_ABORT, lg_on_abort, v);
    lg.pins_timer = widget_add_timer(v, lg_pins_tick, 300);
}
