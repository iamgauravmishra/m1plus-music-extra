/* Signal Path (docs/modules/signalpath.md): a read-only page that traces the playing track from its source to the output and says whether the samples reach
 * the DAC untouched (Bit-Perfect) or which setting changes them. No audio sample, decoder, DAC or power setting is read for writing or changed here: the page
 * reads the player's own report (mclGetInfo, mclGetOutputWay, mclGetPlayStatus) and the settings' getters. Layout: tools/pod_ui.py build_signalpath_page. */
#include "offsets.inc"
#include "stock.h"
#include "common.h"
#include "covercache.h"
#include "entries.h"
#include "minibar.h"
#include "palette.h"
#include "peqout.h"
#include "sbapi.h"
#include "i18n.h"
#include "sbnet.h"
#include "stereo.h"
#include "lineout.h"
#include "tracklamp.h"
#include "xfade.h"

#define SP_STAGES 4 /* Source, Decode, Processing, Output */
#define SP_RAIL_Y 220 /* the pulse's top on the rail (the first node's middle less 4), tools/pod_ui.py SP_RAIL */
#define SP_RAIL_LEN 180 /* to the last node's middle */
#define SP_SEG_TICKS \
    30 /* the pulse from one stage to the next: 30 ticks of 50 ms, eased out of the stage and into the next (smoothstep) */
#define SP_INFO_MS 600u /* a new track: the player's report of the last one is not trusted for this long */

enum { SP_IDLE, SP_OK, SP_WARN };

/* The verdict's colour (waiting, Bit-Perfect, changed): the verdict text and the 2 px ring of the verdict and of a stage (the asset's circle, its #2C2C2E disc 4 px smaller on top). Every
 * surface is a neutral (the page black, the card #1C1C1E, the discs), so the Background setting washes them like every other page, and the glyphs on the discs (pod_ci_*) take the accent like
 * every card glyph: the accent and the verdict colour never fill the same shape. Waiting / unknown: the disc's own grey, so no ring shows. */
static const unsigned sp_ring[3] = {0xff2c2c2eu, 0xff30d158u, 0xffff9f0au};

static struct {
    void *win, *np, *view, *rail, *glow, *dot, *track, *artist, *hero, *ring, *hero_icon, *verdict, *reason, *status;
    void *node[SP_STAGES], *icon[SP_STAGES], *val[SP_STAGES], *sub[SP_STAGES];
    unsigned timer, key, step, period, ticks, info_after;
    int idle, foreground, down, x, y, lamp, dark_hold,
        vseen; /* vseen: the verdict state shown + 1, 0 before the first */
    mb_art_t art;
} sp __attribute__((section(".scratch")));

static void sp_text(void *w, const char *s) {
    if (w) widget_set_text_utf8(w, s);
}

static void sp_fill(void *w, unsigned argb) {
    unsigned value[4];
    memset(value, 0, sizeof value);
    value_set_uint32(value, argb);
    widget_set_style(w, "normal:bg_color", value);
}

static void sp_ink(void *w, unsigned argb) {
    unsigned value[4];
    memset(value, 0, sizeof value);
    value_set_uint32(value, argb);
    widget_set_style(w, "normal:text_color", value);
}

/* The accent: the pulse on the rail (Neutral's #EEEEEC under no accent). The page itself stays black for the palette's Background wash. */
static void sp_color(void) {
    unsigned accent = pal_accent_color(pal_accent());
    sp_fill(sp.dot, accent);
    sp_fill(sp.glow, (accent & 0x00ffffffu) | 0x55000000u);
}

/* One tick of the pulse: three legs of SP_SEG_TICKS (one rail loop in 4.5 s, as the old 2 px a tick), each a third of the rail, slow at the stages and fast between them. */
static void sp_advance(void) {
    unsigned u, y;
    sp.step = (sp.step + 1) % (3 * SP_SEG_TICKS);
    u = sp.step % SP_SEG_TICKS;
    y = sp.step / SP_SEG_TICKS * (SP_RAIL_LEN / 3) +
        (SP_RAIL_LEN / 3) * u * u * (3 * SP_SEG_TICKS - 2 * u) / (SP_SEG_TICKS * SP_SEG_TICKS * SP_SEG_TICKS);
    widget_move(sp.glow, 28, SP_RAIL_Y - 4 + (int)y);
    widget_move(sp.dot, 32, SP_RAIL_Y + (int)y);
}

static void sp_stage(int i, int state, const char *icon, const char *val, const char *sub) {
    sp_fill(sp.node[i], sp_ring[state]);
    if (icon) image_base_set_image(sp.icon[i], icon);
    sp_text(sp.val[i], val);
    sp_text(sp.sub[i], sub);
}

/* "96 kHz", "44.1 kHz", "2.8 MHz" (a DSD rate). */
static void sp_rate(char *out, unsigned size, int rate) {
    if (rate >= 1000000)
        snprintf(out, size, "%d.%d MHz", rate / 1000000, rate % 1000000 / 100000);
    else if (rate % 1000 / 100)
        snprintf(out, size, "%d.%d kHz", rate / 1000, rate % 1000 / 100);
    else
        snprintf(out, size, "%d kHz", rate / 1000);
}

/* The file extension, upper case (at most 4 characters), "" without one. */
static void sp_ext(char *out, const char *path) {
    unsigned n = 0, dot = 0, i, k = 0;
    while (path[n]) {
        if (path[n] == '.') dot = n + 1;
        if (path[n] == '/') dot = 0;
        ++n;
    }
    for (i = dot; dot && path[i] && k < 4; ++i)
        out[k++] = path[i] >= 'a' && path[i] <= 'z' ? (char)(path[i] - 32) : path[i];
    out[k] = 0;
}

static int sp_prefix(const char *s, const char *p) {
    while (*p)
        if (*s++ != *p++) return 0;
    return 1;
}

/* Everything that can change the samples on their way, comma separated into out; the count. Settings that only act on PCM (EQ, Mono, Crossfeed, ReplayGain,
 * Crossfade) count for every format: the page never claims Bit-Perfect while one is on. */
static int sp_changes(char *out, unsigned size, int dsd, int output) {
    const char *name[8];
    char lo[24];
    int n = 0, i;
    unsigned k = 0;
    if (*(volatile unsigned char *)EQ_FLAG) name[n++] = "EQ";
    if (stereo_mono()) name[n++] = TR("Mono");
    if (stereo_crossfeed()) name[n++] = TR("Crossfeed");
    if (ps_replaygain()) name[n++] = TR("ReplayGain");
    if (xfade_on()) name[n++] = TR("Crossfade");
    if (dsd && output != 2 && ps_dsd() == 0) name[n++] = TR("DSD to PCM");
    if (output == 2 && ps_usbvol()) name[n++] = TR("USB volume");
    if (output == 0 &&
        lo_trim_vol()) { /* Line Out Level below Full: the DAC lowers the samples' level (patch/lineout.c) */
        snprintf(lo, sizeof lo, "%s %s", TR("Line Out"), lo_level_name());
        name[n++] = lo;
    }
    out[0] = 0;
    for (i = 0; i < n; ++i) {
        int w = snprintf(out + k, size - k, "%s%s", i ? ", " : "", name[i]);
        if (w < 0 || (unsigned)w >= size - k) break;
        k += (unsigned)w;
    }
    return n;
}

static void sp_refresh(void) {
    int info[PLAYINFO_SIZE / 4], status, output, known, rate, bits, kbps, dsd, lossless, changes, state;
    void *rec = cc_playing();
    unsigned key = rec ? mb_track_key(rec) : 0;
    char buf[96], sub[64], ext[8], hz[16], what[64], *codec = (char *)info + PLAYINFO_FMT;
    const char *path = rec ? cc_str(rec, REC_PATH) : "", *name;
    if (key != sp.key) {
        const char *title = rec ? cc_str(rec, REC_TITLE) : "";
        if (rec && !*title) title = cc_str(rec, REC_NAME);
        sp.key = key;
        sp.info_after = (unsigned)time_now_ms() + SP_INFO_MS;
        sp_text(sp.track, rec ? title : TR("Not Playing"));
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
    output = mclGetOutputWay();
    memset(info, 0, sizeof info);
    if (rec) mclGetInfo(info);
    codec[PLAYINFO_BITS - PLAYINFO_FMT - 1] = 0;
    rate = info[PLAYINFO_RATE / 4], bits = info[PLAYINFO_BITS / 4], kbps = info[PLAYINFO_BITRATE / 4] / 1000;
    known = rec && (int)((unsigned)time_now_ms() - sp.info_after) >= 0 && info[PLAYINFO_POS / 4] > 0 && rate > 0;
    sp_ext(ext, path);
    name = ext[0] ? ext : codec[0] ? codec : "Audio";
    dsd = known ? bits == 1 : !strcmp(ext, "DSF") || !strcmp(ext, "DFF");
    lossless = dsd || tape_lossless(ext) || (known && tape_lossless(codec));

    /* Source */
    if (!rec)
        sp_stage(0, SP_IDLE, "pod_ci_memory_stick", TR("Nothing playing"), "");
    else if (sbn_http_url(path))
        sp_stage(0, SP_OK, "pod_ci_network", *sba_rec_track(I(rec, REC_ID)) ? "Navidrome" : TR("Network stream"),
                 TR("Streamed over Wi-Fi"));
    else if (sp_prefix(path, SBA_MUSIC_DIR "/"))
        sp_stage(0, SP_OK, "pod_ci_memory_stick", TR("Local file"), TR("Downloaded from Navidrome"));
    else
        sp_stage(0, SP_OK, "pod_ci_memory_stick", TR("Local file"), TR("microSD card"));

    /* Decode */
    if (!known) {
        sp_stage(1, SP_IDLE, (const char *)0, rec ? name : TR("Unknown"), rec ? TR("Reading the stream") : "");
    } else {
        sp_rate(hz, sizeof hz, rate);
        if (dsd) {
            snprintf(buf, sizeof buf, "DSD%d · %s", (rate + 22050) / 44100, hz);
            snprintf(sub, sizeof sub, "1-bit · %s", name);
        } else if (lossless && bits > 1 && bits <= 64) {
            snprintf(buf, sizeof buf, "%s · %d-bit · %s", name, bits, hz);
            snprintf(sub, sizeof sub, "%s", TR("Lossless"));
        } else {
            snprintf(buf, sizeof buf, "%s · %s", name, hz);
            if (kbps > 0)
                snprintf(sub, sizeof sub, "%s · %d kbps", TR("Lossy"), kbps);
            else
                snprintf(sub, sizeof sub, "%s", TR("Lossy"));
        }
        sp_stage(1, SP_OK, (const char *)0, buf, sub);
    }

    /* Processing */
    changes = sp_changes(what, sizeof what, dsd, output);
    if (changes)
        sp_stage(2, SP_WARN, (const char *)0, what,
                 changes > 1 ? TR("These change the samples") : TR("This changes the samples"));
    else
        sp_stage(2, rec ? SP_OK : SP_IDLE, (const char *)0, TR("None"), TR("Samples pass untouched"));

    /* Output */
    if (output == 1)
        sp_stage(3, SP_WARN, "pod_ci_bluetooth", "Bluetooth", TR("Re-encoded for the wireless link"));
    else if (output == 2)
        sp_stage(3, ps_usbvol() ? SP_WARN : SP_OK, "pod_ci_usb", TR("USB Audio"),
                 ps_usbvol() ? TR("Variable volume, scaled digitally") : TR("Fixed volume, set on the DAC"));
    else if (output == 0 && peqout_current() == PO_LINEOUT)
        sp_stage(3, lo_trim_vol() ? SP_WARN : SP_OK, "pod_ci_cable", TR("Line Out"),
                 lo_trim_vol() ? TR("Fixed level, lowered in the DAC") : TR("Fixed level from the DAC"));
    else if (output == 0)
        sp_stage(3, SP_OK, "pod_ci_headphones", TR("Headphones"),
                 ps_gain() ? TR("Volume set in the DAC · Gain High") : TR("Volume set in the DAC · Gain Low"));
    else
        sp_stage(3, SP_IDLE, "pod_ci_headphones", TR("Unknown"), "");

    /* The verdict */
    state = !rec || (!known && !changes && output != 1) ? SP_IDLE : changes || output == 1 ? SP_WARN : SP_OK;
    if (state == SP_OK)
        sp_text(sp.verdict, TR("Bit-Perfect")),
            sp_text(sp.reason, output == 2 ? TR("Untouched from file to USB DAC") : TR("Untouched from file to DAC"));
    else if (state == SP_WARN) {
        sp_text(sp.verdict, TR("Not Bit-Perfect"));
        if (changes)
            wk_subst(buf, sizeof buf, TR("Changed by %s"), what), sp_text(sp.reason, buf);
        else
            sp_text(sp.reason, TR("Re-encoded by Bluetooth"));
    } else
        sp_text(sp.verdict, rec ? TR("Checking") : TR("Waiting")),
            sp_text(sp.reason, rec ? TR("Reading the stream") : TR("Play a track to trace it"));
    sp_fill(sp.ring, sp_ring[state]);
    sp_ink(sp.verdict, state == SP_IDLE ? 0xffffffffu : sp_ring[state]);
    image_base_set_image(sp.hero_icon, state == SP_OK     ? "pod_ci_check"
                                       : state == SP_WARN ? "pod_ci_sliders_horizontal"
                                                          : "pod_ci_info");
    if (sp.vseen && sp.vseen != state + 1) /* a new verdict (Checking to Bit-Perfect, ...): it fades in */
        m1_card_in(sp.ring), m1_card_in(sp.hero_icon), m1_card_in(sp.verdict), m1_card_in(sp.reason);
    sp.vseen = state + 1;
    sp_text(sp.status, status == 2 ? TR("Playing") : status == 3 ? TR("Paused") : TR("Stopped"));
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
    want = m1_screen_lit() && !sp.dark_hold ? 50u
           : sp.lamp                        ? (tl_vu_fast() ? tl_vu_fast() : VU_LED_DARK_MS)
                                            : 1000u; /* (as the VU page's dark pace) */
    if (want != sp.period && timer_modify(sp.timer, want) == RET_OK) sp.period = want;
    if (want == 50u) {
        if (++sp.ticks >= 20) {
            sp.ticks = 0;
            sp_refresh();
        } else if (mclGetPlayStatus() == 2)
            sp_advance();
    }
    return RET_REPEAT;
}

static int sp_paint(void *ctx, void *e) {
    void *canvas = e ? *(void **)((char *)e + EVENT_PAINT_CANVAS) : (void *)0;
    if (ctx == sp.win) mb_art_paint_at(&sp.art, canvas, 16, 58);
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
        if (m1_abs(x - sp.x) < 12 && m1_abs(y - sp.y) < 12 && (sp.idle || sp.y < 52)) {
            if (sp.idle)
                window_close(sp.win);
            else
                m1_close_down(sp.win); /* the back area: the page drops away; an idle page goes at once */
        }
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

/* The screen goes dark while the page is in front: the lamp keeps following the music under the lock screen (nothing is drawn). */
void signalpath_on_dark(void) {
    if (sp.win && sp.foreground && sp.lamp && tl_vu_dark()) sp.dark_hold = 1;
}

/* It lights again: a page still covered lets the lamp go until it returns. */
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
        sp.period = 50;
        if (!sp.timer) sp.timer = timer_add(sp_tick, (void *)0, sp.period);
        if (!sp.timer && sp.lamp) vu_lamp_close(), sp.lamp = 0;
        if (sp.timer) sp_refresh();
    }
    return RET_OK;
}

static void *sp_find(const char *fmt, int i) {
    char name[24];
    snprintf(name, sizeof name, fmt, i);
    return widget_lookup(sp.win, name, 1);
}

static void sp_fail(void) {
    void *w = sp.win;
    sp.win = 0;
    mb_art_free(&sp.art);
    window_close(w);
    memset(&sp, 0, sizeof sp);
}

static int sp_open(int idle) {
    static const char *const key[SP_STAGES] = {"SOURCE", "DECODE", "PROCESSING", "OUTPUT"};
    void *np, **one[] = {&sp.view, &sp.rail, &sp.glow,      &sp.dot,     &sp.track,  &sp.artist,
                         &sp.hero, &sp.ring, &sp.hero_icon, &sp.verdict, &sp.reason, &sp.status};
    static const char *const names[] = {"sp_view", "sp_rail", "sp_glow",      "sp_dot",     "sp_track",  "sp_artist",
                                        "sp_hero", "sp_ring", "sp_hero_icon", "sp_verdict", "sp_reason", "sp_status"};
    int i, ok = 1;
    if (sp.win) return 0;
    np = np_window();
    if (!np) return -1;
    memset(&sp, 0, sizeof sp);
    sp.np = np;
    sp.win = window_open("m1plus_signalpath");
    if (!sp.win) return -1;
    sp.idle = idle;
    sp.foreground = 1;
    for (i = 0; i < (int)(sizeof names / sizeof names[0]); ++i)
        ok &= (*one[i] = widget_lookup(sp.win, names[i], 1)) != 0;
    for (i = 0; i < SP_STAGES; ++i) {
        void *k = sp_find("sp_key%d", i);
        ok &= (sp.node[i] = sp_find("sp_node%d", i)) != 0 && (sp.icon[i] = sp_find("sp_icon%d", i)) != 0 &&
              (sp.val[i] = sp_find("sp_val%d", i)) != 0 && (sp.sub[i] = sp_find("sp_sub%d", i)) != 0 && k != 0;
        if (k) sp_text(k, TR(key[i]));
    }
    if (!ok || !widget_on(sp.win, EVT_DESTROY, sp_destroy, sp.win) ||
        !widget_on(sp.win, EVT_WINDOW_TO_BG, sp_background, sp.win) ||
        !widget_on(sp.win, EVT_WINDOW_TO_FG, sp_foreground, sp.win) ||
        !widget_on(sp.view, EVT_AFTER_PAINT, sp_paint, sp.win) ||
        !widget_on(sp.view, EVT_POINTER_DOWN, sp_touch, sp.win) ||
        !widget_on(sp.view, EVT_POINTER_UP, sp_touch, sp.win) ||
        !widget_on(sp.view, EVT_POINTER_ABORT, sp_touch, sp.win)) {
        sp_fail();
        return -1;
    }
    sp_color();
    mb_art_size(&sp.art, 48, 8);
    sp.period = 50;
    sp.timer = timer_add(sp_tick, (void *)0, sp.period);
    if (!sp.timer) {
        sp_fail();
        return -1;
    }
    if (!sp.lamp) sp.lamp = vu_lamp_open();
    sp.key = ~0u; /* the first look always sets the track lines (0 is no track) */
    sp_refresh();
    return 0;
}

int signalpath_open(void) { return sp_open(0); }
int signalpath_open_idle(void) { return sp_open(1); }
