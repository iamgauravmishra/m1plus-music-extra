/* M1+ Music Radio: Now Playing for a station (docs/modules/radio.md).
 *
 * Copyright (c) 2026 Xin. MIT licence (see LICENSE).
 *
 * Our own window, ui/m1plus_radionp.bin (tools/pod_ui.py build_radionp_page), laid out like Apple Music's radio page on Now Playing's numbers (tools/mod_nowplaying.py): the grabber (Back), a
 * square art card (the station's logo on a white card, else a grey card with the radio glyph) over a window tinted from the logo, the station's name with the stream's "Artist – Song" (or
 * its country, codec and bitrate; the state's words replace that line), the round "..." that opens the bottom sheet (Add to / Remove from My Stations, Station Info), a LIVE divider in place of the progress
 * bar and one large play / stop button. Everything it shows is read from the engine
 * (patch/radio.c) on a 500 ms page timer that does nothing while the page is covered or the screen is dark; the page owns no playback.
 */
#include "offsets.inc"
#include "stock.h"
#include "home.h"
#include "common.h"
#include "i18n.h"
#include "covercache.h"
#include "podcasts.h"
#include "pcfeed.h"
#include "pcjson.h"
#include "pcopml.h"
#include "pcnet.h"
#include "radio.h"
#include "pagedrag.h"

#define RN_ASSET "m1plus_radionp"

static struct {
    void *win, *title, *artist, *station, *info, *elapsed, *fav, *play, *live, *art, *art_ic, *more, *sh_scrim,
        *sh_card, *sh_row, *sh_ic, *sh_tx, *sh_hr, *sh_info, *sh_info_hr,
        *logo; /* logo: the station's picture, a bitmap RN_LOGO px square */
    int sheet;
    int logo_bad;
    char favicon[RD_FAV_MAX + 1];
    unsigned timer;
    int running, init;
    int barok, fg, bar; /* both window events are registered; the page is in front; the status bar is ours (tinted) */
    unsigned wcolor; /* the window's colour from the logo (0x..BBGGRR | 1 << 24), 0 with no logo: the bar stays black */
    char c_title[200], c_artist[200];
    int sw,
        sab; /* the close drag (rn_on_swipe): 0 none, 1 a press that may become one, 2 claimed; 1 while its ABORT is dispatched */
    dg_t dg; /* the page's offset, the picture of the page beneath, the way after the release (patch/pagedrag.c) */
    unsigned
        t_open; /* when the page opened or its station changed: a logo later than M1_TINT_LATE_MS eases its colour in (m1_win_color) */
} rn __attribute__((section(".scratch")));

#define RN_CARD_LOGO 0xffffffffu /* the white card a logo lies on (pv_shrink's PNG ground is white) */
#define RN_CARD_GLYPH 0xff2e2c2cu /* #2C2C2E, the card of the radio glyph */

/* A style colour of a widget (widget_set_style "normal:bg_color"). */
static void rn_color(void *w, unsigned color) {
    unsigned v[4]; /* value_t: type at 0, the uint32 at 8 */
    memset(v, 0, sizeof v);
    value_set_uint32(v, color);
    widget_set_style(w, "normal:bg_color", v);
    widget_invalidate_force(w, (void *)0);
}

/* The status bar in the page's colour on its first row (Now Playing's rule: the colour under the np_tint gradient, darkened for the bar's white glyphs; m1_bar_tint / m1_bar_black:
 * the bar has one owner, the window that tinted it last), while the page is in front and has a logo; black on every way out and with no logo (docs/modules/radio.md "Now Playing"). */
static void rn_bar_apply(void) {
    if (rn.barok && rn.fg && rn.wcolor && !rn.dg.under &&
        m1_bar_tint(rn.win, m1_shade(rn.wcolor & 0xffffff, 0, NP_ALPHA_TOP, NP_ALPHA_BOTTOM, NP_WIN_H)))
        rn.bar = 1; /* a failed call keeps what the bar has (and owes) */
}

__attribute__((noinline)) static void rn_bar_black(void) {
    if (!rn.bar) return;
    rn.bar = 0;
    m1_bar_black(rn.win);
}

/* The window's colour: tone (0 none: Now Playing's neutral grey, the bar black). */
static void rn_win_tone(unsigned tone) {
    unsigned color = pal_tone(tone ? tone : NP_NEUTRAL);
    m1_win_color(rn.win, color,
                 m1_screen_lit() ? rn.t_open : 0); /* (a late logo's colour eases in; in the dark at once) */
    rn.wcolor = tone ? (color & 0xffffff) | 1u << 24 : 0;
    if (rn.wcolor)
        rn_bar_apply();
    else
        rn_bar_black();
}

/* The window's tone from a decoded logo: the average of its pixels that are neither white ground nor black (transparency); none of them, or none at all: Now Playing's neutral grey. The same
 * tone rule as Now Playing and the album page (m1_tone, patch/common.c). */
static unsigned rn_tone(const unsigned *px, unsigned n) {
    unsigned long r = 0, g = 0, b = 0;
    unsigned i, k = 0;
    for (i = 0; i < n; ++i) {
        unsigned c = px[i], cr = c & 255, cg = c >> 8 & 255, cb = c >> 16 & 255,
                 hi = cr > cg ? (cr > cb ? cr : cb) : (cg > cb ? cg : cb),
                 lo = cr < cg ? (cr < cb ? cr : cb) : (cg < cb ? cg : cb);
        if ((c >> 24) < 128 || lo > 232 || hi < 24) continue;
        r += cr, g += cg, b += cb, ++k;
    }
    if (k < n / 50 || !k) return NP_NEUTRAL;
    return m1_tone((unsigned)(r / k), (unsigned)(g / k), (unsigned)(b / k));
}

#define RN_LOGO 192 /* the logo's size: the largest the cache keeps (PV_SIZE) */

/* The station's logo in the art box: made by the engine's logo worker (radio.c), decoded here once; the glyph stays until then and when there is none. */
static void rn_logo(void) {
    const rd_list_t *l = rd_list();
    char fav[RD_FAV_MAX + 1], path[48], url[64];
    int st;
    fav[0] = 0;
    if (l->n && rd_at() < l->n) rd_favicon(rd_info(l, rd_at()), fav, sizeof fav);
    if (strcmp(fav, rn.favicon)) { /* another station: its logo, or the glyph */
        snprintf(rn.favicon, sizeof rn.favicon, "%s", fav);
        if (rn.logo) bitmap_destroy(rn.logo);
        rn.logo = (void *)0, rn.logo_bad = 0;
        rn.t_open = time_now_ms() | 1; /* (another station: its neutral grey at once, its logo soon after too) */
        rn_win_tone(0);
        rn_color(rn.art, RN_CARD_GLYPH);
        widget_set_visible(rn.art_ic, 1, 0);
        widget_invalidate_force(rn.art, (void *)0);
    }
    if (!fav[0] || rn.logo || rn.logo_bad) return;
    st = rd_logo_file(rd_logo_hash(fav), path, sizeof path);
    if (st == 1 && pc_cover_ok(path)) {
        unsigned *px;
        void *b = bitmap_create_ex(RN_LOGO, RN_LOGO, RN_LOGO * 4, BITMAP_RGBA8888);
        snprintf(url, sizeof url, "file://%s", path);
        px = b ? (unsigned *)bitmap_lock_buffer_for_write(b) : (unsigned *)0;
        if (px && bitmap_get_line_length(b) == RN_LOGO * 4 && cc_decode(rn.win, url, 1, RN_LOGO, 1, px)) {
            bitmap_unlock_buffer(b);
            rn.logo = b;
            rn_win_tone(rn_tone((const unsigned *)bitmap_lock_buffer_for_read(b), RN_LOGO * RN_LOGO));
            bitmap_unlock_buffer(b);
            rn_color(rn.art, RN_CARD_LOGO);
            widget_set_visible(rn.art_ic, 0, 0);
            widget_invalidate_force(rn.art, (void *)0);
            return;
        }
        if (px) bitmap_unlock_buffer(b);
        if (b) bitmap_destroy(b);
        rn.logo_bad = 1;
    } else if (st == 0) {
        if (!rd_logo_running()) rd_logo_start(fav);
    } else
        rn.logo_bad = 1;
}

static int rn_on_art_paint(void *ctx, void *e) {
    void *canvas = e ? *(void **)((char *)e + EVENT_PAINT_CANVAS) : (void *)0;
    int src[4], dst[4];
    (void)ctx;
    if (!canvas || !rn.logo) return RET_OK;
    src[0] = src[1] = 0, src[2] = src[3] = RN_LOGO;
    dst[0] = dst[1] = (264 - RN_LOGO) / 2, dst[2] = dst[3] = RN_LOGO;
    canvas_draw_image(canvas, rn.logo, src, dst);
    return RET_OK;
}

/* A label's text, written only when it changed, so a scrolling one keeps its place; a new text on the page shown fades in (m1_soft_renew), the first one is there at once. */
static void rn_set(void *w, char *cache, unsigned size, const char *s) {
    if (!w || (rn.init && !strcmp(cache, s))) return;
    snprintf(cache, size, "%s", s);
    widget_set_text_utf8(w, s);
    if (rn.init && m1_screen_lit()) m1_soft_renew(w);
}

static void rn_sheet_close(void);

static void rn_button(void *btn, const char *normal, const char *pressed) {
    static const char *const state[] = {"normal", "over", "focused", "disable"};
    char prop[40];
    int i;
    for (i = 0; i < 4; ++i) {
        snprintf(prop, sizeof prop, "style:%s:bg_image", state[i]);
        widget_set_prop_str(btn, prop, normal);
    }
    widget_set_prop_str(btn, "style:pressed:bg_image", pressed);
}

/* The line under the top line: live ICY metadata (the artist when split, the raw title under the station's name) while it plays, else
 * "Country · CODEC 128k"; the state's words always take precedence. */
static void rn_line(char *out, unsigned n, const rd_list_t *l, int at) {
    int st = rd_state();
    out[0] = 0;
    if (st == RD_ERROR)
        snprintf(out, n, rd_error()[0] ? "%s: %s" : "%s", TR("Can't play"), rd_error());
    else if (st == RD_CONNECTING)
        snprintf(out, n, "%s", TR("Connecting…"));
    else if (st == RD_PAUSED)
        snprintf(out, n, "%s", TR("Paused"));
    else if (st != RD_PLAYING)
        snprintf(out, n, "%s", TR("Stopped"));
    else if (rd_meta_sub()[0])
        snprintf(out, n, "%s", rd_meta_sub());
    else if (l->n && at < l->n)
        rd_caption(rd_info(l, at), out, n);
}

static void rn_refresh(void) {
    const rd_list_t *l = rd_list();
    int at = rd_at(), running = rd_running() && rd_state() != RD_PAUSED; /* Paused shows play, as the mini bar does */
    const char *station = l->n && at < l->n ? rd_name(l, at) : "";
    char line[200];
    rn_line(line, sizeof line, l, at);
    rn_set(rn.title, rn.c_title, sizeof rn.c_title, rd_meta_head(station[0] ? station : TR("Radio")));
    rn_set(rn.artist, rn.c_artist, sizeof rn.c_artist, line);
    if (!rn.init ||
        running !=
            rn.running) { /* on the page shown: the other glyph fades in, LIVE fades in or out (the lock screen's play / pause) */
        int soft = rn.init && m1_screen_lit();
        rn.running = running;
        rn_button(rn.play, running ? "rn_stop" : "rn_play", running ? "rn_stop_down" : "rn_play_down");
        if (soft) {
            m1_soft_renew(rn.play);
            m1_soft(rn.live, running);
        } else
            widget_set_visible(rn.live, running, 0);
    }
    rn.init = 1;
    rn_logo();
}

static int rn_tick(const void *unused) {
    (void)unused;
    if (!rn.win) {
        rn.timer = 0;
        return RET_OK;
    }
    if (rn.dg.cshut && time_now_ms() - rn.dg.cshut >= NP_CLOSE_WAIT_MS && !m1_sliding())
        dg_back(&rn.dg, 1); /* a close that left the page in front: it goes back up */
    if (m1_is_top(rn.win)) { /* the bar is ours only while the page is the top normal window (what the events missed) */
        if (!rn.bar) rn_bar_apply();
        if (m1_screen_lit()) rn_refresh();
    } else
        rn_bar_black();
    return RET_REPEAT;
}

int rn_open_if_active(void) { return rd_running() && rn_open() == 0; }

/* Hook 17: stock's on_backtoplayer_onclick, every stock page's Now Playing button; anything but an open Radio page runs stock. */
int rn_backtoplayer(void *ctx, void *e) {
    if (rn_open_if_active()) return RET_OK;
    return stock_backtoplayer_trampoline(ctx, e);
}

static int rn_on_back(void *ctx, void *e) {
    (void)ctx;
    (void)e;
    if (rn.sheet) {
        rn_sheet_close();
        return RET_OK;
    }
    rn_bar_black(); /* the page drops away: the bar is the stock black under it */
    m1_back_down();
    return RET_OK;
}

/* The close drag (Now Playing's, sharing its code: patch/pagedrag.c, docs/modules/radio.md "Radio Now Playing"). A press from screen y NP_PD_Y down (above it stock's pull-down takes a drag
 * down) that goes NPI_TAP_PX down, more down than sideways, is claimed: the press under the finger is cancelled (no click), every move stops here and the page follows the finger, the
 * page beneath showing above it. The release, NP_CLOSE_PX or more down, or NP_FLICK_PX or more at NP_FLICK_V px/s or faster over about the last NP_FLICK_MS, drops the page on out of
 * view and closes it; else it eases back up. Sideways or up first leaves the press to the page. */
static int rn_drag_frame(const void *timer) {
    (void)timer;
    return dg_frame(&rn.dg);
}

static int rn_on_win_paint(void *ctx, void *e) {
    if (ctx == rn.win) dg_paint(&rn.dg, e);
    return RET_OK;
}

/* The close at the drag's end: out of view already, with no second slide; still in its place (no picture of the page beneath), the drop of the grabber's tap. */
static void rn_drag_shut(void) {
    rn_bar_black();
    if (rn.dg.coff)
        m1_back_still();
    else
        m1_back_down();
}

static void rn_under_rgb(unsigned rgb) {
    if (rn.bar) m1_bar_tint(rn.win, rgb);
}

static int rn_on_swipe(void *ctx, void *e) {
    int type, x, y, dx, dy;
    unsigned t;
    (void)ctx;
    if (!e || !rn.win) return RET_OK;
    type = *(int *)e, x = *(int *)((char *)e + PE_X), y = *(int *)((char *)e + PE_Y),
    t = *(unsigned *)((char *)e + EV_TIME);
    if (type == EVT_POINTER_DOWN_BEFORE) {
        rn.sw = !rn.sheet && y >= NP_PD_Y && m1_is_top(rn.win) && dg_down(&rn.dg, x, y, t);
        return RET_OK;
    }
    if (!rn.sw || rn.sab) return RET_OK;
    dx = m1_abs(x - rn.dg.cdx), dy = y - rn.dg.cdy;
    if (type == EVT_POINTER_MOVE_BEFORE) {
        dg_sample(&rn.dg, y, t);
        if (rn.sw == 1 && (dy <= -NPI_TAP_PX || dx >= NPI_TAP_PX) && dx >= dy) {
            rn.sw = 0; /* sideways or up first: the page's */
            return RET_OK;
        }
        if (rn.sw == 1 && dy >= NPI_TAP_PX && dy > dx) {
            unsigned ev[12];
            rn.sw = 2;
            memcpy(ev, e, sizeof ev); /* the press under the finger goes, so its release is no click */
            ev[0] = EVT_POINTER_ABORT;
            rn.sab = 1;
            widget_dispatch_event_to_target_recursive(rn.win, ev);
            rn.sab = 0;
        }
        if (rn.sw != 2) return RET_OK;
        *(volatile int *)PRESSDOWN_Y = NP_PD_OFF; /* (out of the pull-down's reach) */
        dg_put(&rn.dg, dy);
        return RET_STOP;
    }
    if (type == EVT_POINTER_UP_BEFORE && rn.sw == 2) {
        rn.sw = 0;
        dg_end(&rn.dg, y, t);
        return RET_STOP;
    }
    if (type == EVT_POINTER_ABORT && rn.sw == 2) dg_back(&rn.dg, 1);
    if (type == EVT_POINTER_UP_BEFORE || type == EVT_POINTER_ABORT) rn.sw = 0;
    return RET_OK;
}

static int rn_on_fg(void *ctx, void *e) {
    (void)e;
    if (ctx != rn.win) return RET_OK;
    rn.fg = 1;
    rn_bar_apply();
    return RET_OK;
}

static int rn_on_bg(void *ctx, void *e) {
    (void)e;
    if (ctx != rn.win) return RET_OK;
    rn.fg = 0;
    rn.sw = 0; /* a close drag ends: the page is back in its place at once (not once it is closing) */
    if (!rn.dg.cshut) dg_back(&rn.dg, 0);
    rn_bar_black();
    return RET_OK;
}

static int rn_on_play(void *ctx, void *e) {
    (void)ctx;
    (void)e;
    if (rd_state() == RD_PAUSED)
        rd_resume(); /* (no Wi-Fi: the Error "No Wi-Fi") */
    else if (rd_running())
        rd_stop();
    else if (rd_list()->n)
        rd_play(rd_list(), rd_at());
    rn_refresh();
    return RET_OK;
}

/* Previous / next station along the list the one playing was started from, round its ends. */
static void rn_step(int d) {
    const rd_list_t *l = rd_list();
    int n = l->n;
    if (!n) return;
    rd_play(l, ((rd_at() + d) % n + n) % n);
    rn_refresh();
}

static int rn_on_prev(void *ctx, void *e) {
    (void)ctx;
    (void)e;
    rn_step(-1);
    return RET_OK;
}

static int rn_on_next(void *ctx, void *e) {
    (void)ctx;
    (void)e;
    rn_step(1);
    return RET_OK;
}

/* ---------------------------------------------------------------------------
 * The sheet of the round "...": Add to / Remove from My Stations, Station Info
 */
static void rn_sheet_close(void) {
    rn.sheet = 0;
    m1_scrim(rn.sh_scrim, 0);
    m1_card_out(rn.sh_card); /* the card fades out with its dim */
    m1_show(rn.sh_row, 0);
    m1_show(rn.sh_info, 0);
}

static int rn_on_more(void *ctx, void *e) {
    const rd_list_t *l = rd_list();
    int has;
    (void)ctx;
    (void)e;
    if (!l->n || rn.sheet) return RET_OK;
    has = rd_fav_has(rd_url(l, rd_at()));
    rn.sheet = 1;
    widget_set_tr_text(rn.sh_tx, has ? "Remove from My Stations" : "Add to My Stations");
    image_base_set_image(rn.sh_ic, has ? "pod_ic_rd_remove" : "pod_ic_rd_add");
    m1_sheet_rows(rn.sh_scrim, rn.sh_card, 320, (void *const[]){rn.sh_row, rn.sh_info},
                  (void *const[]){rn.sh_hr, rn.sh_info_hr}, 2);
    return RET_OK;
}

static int rn_on_sheet_scrim(void *ctx, void *e) {
    (void)ctx;
    (void)e;
    rn_sheet_close();
    return RET_OK;
}

static int rn_on_sheet_row(void *ctx, void *e) {
    int r;
    (void)ctx;
    (void)e;
    rn_sheet_close();
    if (!rd_list()->n) return RET_OK;
    r = rd_fav_toggle(rd_list(), rd_at());
    pod_toast(TR(r < 0 ? "Can't save My Stations" : r ? "Added to My Stations" : "Removed from My Stations"));
    return RET_OK;
}

/* Station Info: the sheet closes, the page of the station's address, logo and state opens over this one (Back returns here). */
static int rn_on_sheet_info(void *ctx, void *e) {
    (void)ctx;
    (void)e;
    rn_sheet_close();
    sinfo_open();
    return RET_OK;
}

/* ctx is the window the handler was bound to: a closed page is destroyed later, after rn_open may have opened its successor,
 * whose state this must not clear. */
static int rn_on_destroy(void *ctx, void *e) {
    (void)e;
    if (ctx != rn.win) return RET_OK;
    m1_timer_stop(&rn.timer);
    rn_bar_black();
    dg_stop(&rn.dg);
    if (rn.logo) bitmap_destroy(rn.logo);
    memset(&rn, 0, sizeof rn);
    return RET_OK;
}

/* Radio's Now Playing: the station the engine has. 0 once it is up (or was), -1 when it could not open. */
int rn_open(void) {
    void *back;
    if (rn.win && m1_is_top(rn.win) && widget_is_window_opened(rn.win)) return 0;
    if (rn.win) { /* closing (destroyed later) or under another window: let it go, its late EVT_DESTROY finds rn.win changed */
        rn_bar_black();
        if (widget_is_window_opened(rn.win)) window_close(rn.win);
        m1_timer_stop(&rn.timer);
        dg_stop(&rn.dg);
        if (rn.logo) bitmap_destroy(rn.logo);
    }
    memset(&rn, 0, sizeof rn);
    rn.win = window_open(RN_ASSET);
    if (!rn.win) return -1;
    m1_rise_in(rn.win); /* rises like stock's Now Playing; Back drops it down again */
    widget_on(rn.win, EVT_DESTROY, rn_on_destroy, rn.win);
    rn.barok =
        widget_on(rn.win, EVT_WINDOW_TO_FG, rn_on_fg, rn.win) && widget_on(rn.win, EVT_WINDOW_TO_BG, rn_on_bg, rn.win);
    rn.fg = 1;
    back = m1_bind(rn.win, "btn_return", rn_on_back, (void *)0);
    rn.play = m1_bind(rn.win, "btn_play", rn_on_play, (void *)0);
    rn.fav = widget_lookup(rn.win, "btn_fav", 1); /* (hidden: Add to / Remove from My Stations lives in the sheet) */
    rn.more = m1_bind(rn.win, "rn_more", rn_on_more, (void *)0);
    rn.sh_scrim = m1_bind(rn.win, "rd_sh_scrim", rn_on_sheet_scrim, (void *)0);
    rn.sh_card = widget_lookup(rn.win, "rd_sh_card", 1);
    rn.sh_row = m1_bind(rn.win, "rd_sh_add", rn_on_sheet_row, (void *)0);
    rn.sh_ic = widget_lookup(rn.win, "rd_sh_add_ic", 1);
    rn.sh_tx = widget_lookup(rn.win, "rd_sh_add_tx", 1);
    rn.sh_hr = widget_lookup(rn.win, "rd_sh_add_hr", 1);
    rn.sh_info = m1_bind(rn.win, "rd_sh_info", rn_on_sheet_info, (void *)0);
    rn.sh_info_hr = widget_lookup(rn.win, "rd_sh_info_hr", 1);
    if (!m1_bind(rn.win, "btn_prev", rn_on_prev, (void *)0) || !m1_bind(rn.win, "btn_next", rn_on_next, (void *)0))
        back = (void *)0;
    rn.title = widget_lookup(rn.win, "rn_title", 1);
    rn.artist = widget_lookup(rn.win, "rn_artist", 1);
    rn.station = widget_lookup(rn.win, "rn_station", 1);
    rn.info = widget_lookup(rn.win, "rn_info", 1);
    rn.elapsed = widget_lookup(rn.win, "rn_elapsed", 1);
    rn.live = widget_lookup(rn.win, "rn_live", 1);
    rn.art = widget_lookup(rn.win, "rn_art", 1);
    rn.art_ic = widget_lookup(rn.win, "rn_art_ic", 1);
    if (!back || !rn.play || !rn.fav || !rn.title || !rn.artist || !rn.station || !rn.info || !rn.elapsed || !rn.live ||
        !rn.art || !rn.art_ic || !rn.more || !rn.sh_scrim || !rn.sh_card || !rn.sh_row || !rn.sh_ic || !rn.sh_tx ||
        !rn.sh_hr || !rn.sh_info || !rn.sh_info_hr) {
        navigator_back(); /* an asset that is not ours */
        return -1;
    }
    widget_on(rn.art, EVT_AFTER_PAINT, rn_on_art_paint, (void *)0);
    rn.dg.win = rn.win, rn.dg.move = widget_lookup(rn.win, "view_local", 1), rn.dg.frame = rn_drag_frame,
    rn.dg.shut = rn_drag_shut, rn.dg.home = rn_bar_apply, rn.dg.under_rgb = rn_under_rgb;
    rn.dg.uok = widget_on(rn.win, EVT_AFTER_PAINT, rn_on_win_paint, rn.win) != 0;
    widget_on(rn.win, EVT_POINTER_DOWN_BEFORE, rn_on_swipe, (void *)0);
    widget_on(rn.win, EVT_POINTER_MOVE_BEFORE, rn_on_swipe, (void *)0);
    widget_on(rn.win, EVT_POINTER_UP_BEFORE, rn_on_swipe, (void *)0);
    widget_on(rn.win, EVT_POINTER_ABORT, rn_on_swipe, (void *)0);
    rn_refresh();
    rn.timer = timer_add(rn_tick, (void *)0, 500);
    return 0;
}
