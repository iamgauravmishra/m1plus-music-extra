/* Signal Path: a read-only playback-status page. No audio samples are read or changed. */
#include "offsets.inc"
#include "stock.h"
#include "common.h"
#include "covercache.h"
#include "entries.h"
#include "minibar.h"
#include "palette.h"
#include "peqout.h"
#include "sbnet.h"
#include "stereo.h"
#include "xfade.h"

static struct {
    void *win, *np, *view, *rail, *glow, *dot, *track, *artist, *source, *format, *processing, *output, *status,
        *cards[4], *badges[4];
    unsigned timer, key, step, period, ticks, info_after;
    int idle, foreground, down, x, y, lamp, dark_hold;
    mb_art_t art;
} sp __attribute__((section(".scratch")));

static void sp_text(void *w, const char *s) {
    if (w) widget_set_text_utf8(w, s);
}

static void sp_color(void) {
    unsigned value[4];
    unsigned accent = pal_accent_color(pal_accent_saved());
    int i;
    memset(value, 0, sizeof value);
    value_set_uint32(value, accent);
    widget_set_style(sp.dot, "normal:bg_color", value);
    widget_set_style(sp.rail, "normal:bg_color", value);
    value_set_uint32(value, (accent & 0x00ffffffu) | 0x44000000u);
    widget_set_style(sp.glow, "normal:bg_color", value);
    value_set_uint32(value, 0xff181818u + ((accent & 0x00f8f8f8u) >> 3));
    for (i = 0; i < 4; ++i) widget_set_style(sp.cards[i], "normal:bg_color", value);
    value_set_uint32(value, 0xff222222u + ((accent & 0x00f8f8f8u) >> 3));
    for (i = 0; i < 4; ++i) widget_set_style(sp.badges[i], "normal:bg_color", value);
    value_set_uint32(value, 0xff101010u + ((accent & 0x00f0f0f0u) >> 4));
    widget_set_style(sp.view, "normal:bg_color", value);
}

static void sp_advance(void) {
    sp.step = (sp.step + 1) % 200;
    widget_move(sp.glow, 31, 128 + (int)sp.step);
    widget_move(sp.dot, 36, 133 + (int)sp.step);
}

static void sp_refresh(void) {
    int info[PLAYINFO_SIZE / 4], status, output;
    void *rec = cc_playing();
    unsigned key = rec ? mb_track_key(rec) : 0;
    char buf[96], *fmt = (char *)info + PLAYINFO_FMT;
    const char *path = rec ? cc_str(rec, REC_PATH) : "";
    if (key != sp.key) {
        const char *title = rec ? cc_str(rec, REC_TITLE) : "";
        if (rec && !*title) title = cc_str(rec, REC_NAME);
        sp.key = key;
        sp.info_after = (unsigned)time_now_ms() + 600u;
        sp_text(sp.track, title);
        sp_text(sp.artist, rec ? cc_str(rec, REC_ARTIST) : "");
        if (rec)
            mb_art_cover(&sp.art, sp.win, rec, 1);
        else
            mb_art_free(&sp.art);
        widget_invalidate_force(sp.view, (void *)0);
    } else if (rec && sp.art.settle > 0 && mb_art_settle(&sp.art, sp.win, rec)) {
        widget_invalidate_force(sp.view, (void *)0);
    }
    status = mclGetPlayStatus();
    snprintf(buf, sizeof buf, "%s  Mono %s  Fade %s",
             status == 2   ? "Playing"
             : status == 3 ? "Paused"
                           : "Stopped",
             stereo_mono() ? "On" : "Off", xfade_on() ? "On" : "Off");
    sp_text(sp.status, buf);
    sp_text(sp.source, !rec ? "Unknown" : sbn_http_url(path) ? "Network stream" : "Local file");
    memset(info, 0, sizeof info);
    mclGetInfo(info);
    fmt[PLAYINFO_BITS - PLAYINFO_FMT - 1] = 0;
    if (rec && (int)((unsigned)time_now_ms() - sp.info_after) >= 0 && info[PLAYINFO_POS / 4] > 0 &&
        info[PLAYINFO_RATE / 4] > 0) {
        int rate = info[PLAYINFO_RATE / 4], bits = info[PLAYINFO_BITS / 4];
        if (bits > 1 && bits <= 64)
            snprintf(buf, sizeof buf, "%s  %d-bit  %d Hz", *fmt ? fmt : "Audio", bits, rate);
        else
            snprintf(buf, sizeof buf, "%s  %d Hz", *fmt ? fmt : "Audio", rate);
    } else
        snprintf(buf, sizeof buf, "Unknown");
    sp_text(sp.format, buf);
    snprintf(buf, sizeof buf, "EQ %s  Crossfeed %s", *(volatile unsigned char *)EQ_FLAG ? "On" : "Off",
             stereo_crossfeed() ? "On" : "Off");
    sp_text(sp.processing, buf);
    output = mclGetOutputWay();
    sp_text(sp.output, output == 2   ? "USB Audio"
                       : output == 1 ? "Bluetooth"
                       : output == 0 ? (peqout_current() == PO_LINEOUT ? "Line Out" : "Headphones")
                                     : "Unknown");
    if (status == 2) sp_advance();
}

static int sp_tick(const void *timer) {
    unsigned want;
    (void)timer;
    if (!sp.win || (!sp.foreground && !sp.dark_hold)) {
        sp.timer = 0;
        return RET_OK;
    }
    if (np_window() != sp.np) {
        window_close(sp.win);
        return RET_REPEAT;
    }
    if (sp.lamp) vu_lamp_tick();
    want = m1_screen_lit() && !sp.dark_hold ? 100u : sp.lamp ? VU_LED_DARK_MS : 1000u;
    if (want != sp.period && timer_modify(sp.timer, want) == RET_OK) sp.period = want;
    if (want == 100u) {
        if (++sp.ticks >= 10) {
            sp.ticks = 0;
            sp_refresh();
        } else if (mclGetPlayStatus() == 2)
            sp_advance();
    }
    return RET_REPEAT;
}
static int sp_paint(void *ctx, void *e) {
    void *canvas = e ? *(void **)((char *)e + EVENT_PAINT_CANVAS) : (void *)0;
    if (ctx == sp.win) mb_art_paint_at(&sp.art, canvas, 16, 60);
    return RET_OK;
}
static int sp_touch(void *ctx, void *e) {
    int type, x, y;
    if (!sp.win || ctx != sp.win || !e) return RET_OK;
    type = *(int *)e;
    x = *(int *)((char *)e + PE_X);
    y = *(int *)((char *)e + PE_Y);
    if (type == EVT_POINTER_DOWN)
        sp.down = 1, sp.x = x, sp.y = y;
    else if (type == EVT_POINTER_UP && sp.down) {
        sp.down = 0;
        if (m1_abs(x - sp.x) < 12 && m1_abs(y - sp.y) < 12 && (sp.idle || sp.y < 52)) window_close(sp.win);
    } else if (type == EVT_POINTER_ABORT)
        sp.down = 0;
    return RET_OK;
}
static int sp_destroy(void *ctx, void *e) {
    (void)e;
    if (ctx != sp.win) return RET_OK;
    m1_timer_stop(&sp.timer);
    if (sp.lamp) vu_lamp_close();
    mb_art_free(&sp.art);
    memset(&sp, 0, sizeof sp);
    return RET_OK;
}
static int sp_background(void *ctx, void *e) {
    (void)e;
    if (ctx == sp.win) {
        sp.foreground = 0;
        if (sp.dark_hold && sp.lamp) return RET_OK;
        m1_timer_stop(&sp.timer);
        if (sp.lamp) vu_lamp_close(), sp.lamp = 0;
    }
    return RET_OK;
}
void signalpath_on_dark(void) {
    if (sp.win && sp.foreground && sp.lamp) sp.dark_hold = 1;
}
void signalpath_on_wake(void) {
    if (!sp.win || !sp.dark_hold) return;
    sp.dark_hold = 0;
    if (!sp.foreground) {
        m1_timer_stop(&sp.timer);
        if (sp.lamp) vu_lamp_close(), sp.lamp = 0;
    }
}
static int sp_foreground(void *ctx, void *e) {
    (void)e;
    if (ctx == sp.win) {
        sp.foreground = 1;
        sp_color();
        if (!sp.lamp) sp.lamp = vu_lamp_open();
        sp.period = 100;
        if (!sp.timer) sp.timer = timer_add(sp_tick, (void *)0, sp.period);
        if (!sp.timer && sp.lamp) vu_lamp_close(), sp.lamp = 0;
    }
    return RET_OK;
}

static int sp_open(int idle) {
    void *np;
    if (sp.win) return 0;
    np = np_window();
    if (!np) return -1;
    memset(&sp, 0, sizeof sp);
    sp.np = np;
    sp.win = window_open("m1plus_signalpath");
    if (!sp.win) return -1;
    sp.idle = idle;
    sp.foreground = 1;
    sp.view = widget_lookup(sp.win, "sp_view", 1);
    sp.rail = widget_lookup(sp.win, "sp_rail", 1);
    sp.glow = widget_lookup(sp.win, "sp_glow", 1);
    sp.dot = widget_lookup(sp.win, "sp_dot", 1);
    sp.track = widget_lookup(sp.win, "sp_track", 1);
    sp.artist = widget_lookup(sp.win, "sp_artist", 1);
    sp.source = widget_lookup(sp.win, "sp_source", 1);
    sp.format = widget_lookup(sp.win, "sp_format", 1);
    sp.processing = widget_lookup(sp.win, "sp_processing", 1);
    sp.output = widget_lookup(sp.win, "sp_output", 1);
    sp.status = widget_lookup(sp.win, "sp_status", 1);
    sp.cards[0] = widget_lookup(sp.win, "sp_card0", 1);
    sp.cards[1] = widget_lookup(sp.win, "sp_card1", 1);
    sp.cards[2] = widget_lookup(sp.win, "sp_card2", 1);
    sp.cards[3] = widget_lookup(sp.win, "sp_card3", 1);
    sp.badges[0] = widget_lookup(sp.win, "sp_badge0", 1);
    sp.badges[1] = widget_lookup(sp.win, "sp_badge1", 1);
    sp.badges[2] = widget_lookup(sp.win, "sp_badge2", 1);
    sp.badges[3] = widget_lookup(sp.win, "sp_badge3", 1);
    if (!sp.view || !sp.rail || !sp.glow || !sp.dot || !sp.track || !sp.artist || !sp.source || !sp.format ||
        !sp.processing || !sp.output || !sp.status || !sp.cards[0] || !sp.cards[1] || !sp.cards[2] || !sp.cards[3] ||
        !sp.badges[0] || !sp.badges[1] || !sp.badges[2] || !sp.badges[3] ||
        !widget_on(sp.win, EVT_DESTROY, sp_destroy, sp.win) ||
        !widget_on(sp.win, EVT_WINDOW_TO_BG, sp_background, sp.win) ||
        !widget_on(sp.win, EVT_WINDOW_TO_FG, sp_foreground, sp.win) ||
        !widget_on(sp.view, EVT_AFTER_PAINT, sp_paint, sp.win) ||
        !widget_on(sp.view, EVT_POINTER_DOWN, sp_touch, sp.win) ||
        !widget_on(sp.view, EVT_POINTER_UP, sp_touch, sp.win) ||
        !widget_on(sp.view, EVT_POINTER_ABORT, sp_touch, sp.win)) {
        void *w = sp.win;
        sp.win = 0;
        window_close(w);
        memset(&sp, 0, sizeof sp);
        return -1;
    }
    sp_color();
    mb_art_size(&sp.art, 42, 5);
    sp.timer = timer_add(sp_tick, (void *)0, 100);
    sp.period = 100;
    if (!sp.timer) {
        void *w = sp.win;
        sp.win = 0;
        mb_art_free(&sp.art);
        window_close(w);
        memset(&sp, 0, sizeof sp);
        return -1;
    }
    if (!sp.lamp) sp.lamp = vu_lamp_open();
    sp_refresh();
    return 0;
}

int signalpath_open(void) { return sp_open(0); }
int signalpath_open_idle(void) { return sp_open(1); }
