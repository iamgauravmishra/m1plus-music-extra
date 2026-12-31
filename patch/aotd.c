/* Album of the Day on Home (docs/modules/aotd.md): one album of the library a day, as a card: its cover, the album and the artist on a wash of the cover's tone. A tap opens the album.
 *
 * Copyright (c) 2026 Xin. MIT licence (see LICENSE).
 *
 * A section of the menu's Home instance (tools/pod_ui.py aotd(): pod_aotd, hidden and insensitive in the asset; Settings > Home Screen > Sections orders it and its switch AOTD_FILE hides it).
 * The pick is kept on the card in AD_FILE (written atomically, read once a boot, at most AD_FILE_MAX bytes; a damaged file reads as none) with the keys of the last AD_HIST picks, so an album
 * does not come back for a long while. A new local day picks again on the timer AD_PICK_MS after Home opened (one copy of the stock album list, never before the first frame or in the boot
 * guard's window); without a clock (before 2020) the last pick stays. Any failure (no card, no albums, the kill switch, no memory) keeps what was shown, or no card. No audio path of its own.
 */
#include "offsets.inc"
#include "stock.h"
#include "common.h"
#include "i18n.h"
#include "entries.h"
#include "home.h"
#include "grid.h"
#include "covercache.h"
#include "peqpage.h"
#include "albums.h"

#define AD_MAGIC "M1PLUS-AOTD 1\n"

static struct {
    void *win, *sec, *card, *st_title, *st_artist, *bmp;
    unsigned timer, t0; /* t0: when Home opened (time_now_ms) */
    int fg, on, shown, down, art, gok;
    int grow; /* the album's row the cover grows into (ad_grow_open) */
    m1_tap_t tap;
    grid_t g;
} ad __attribute__((section(".scratch")));

/* The pick, across Home windows: read once a boot (read), have when there is one. day: the local day it was made for (ad_today), key its cc_album_key, ckey the key its cover is under,
 * tone the cover's tone (0x..BBGGRR | 1 << 24 when there is one); hist the keys of the last picks, the newest first (this one too). */
static struct {
    int read, have;
    unsigned day, key, ckey, tone, nh;
    char album[AD_NAME], artist[AD_NAME], path[AD_PATH];
    unsigned hist[AD_HIST];
} adc __attribute__((section(".scratch")));

int aotd_setting(void) { return set_read(AOTD_FILE, '1') != '0'; }

int aotd_toggle(void) {
    int next = !aotd_setting();
    return home_write_atomic(AOTD_FILE, next ? "1\n" : "0\n") == 0 ? next : -1;
}

/* The local calendar day as a count of days since 1970-01-01 (0: the clock is not set, any time before 2020); patch/dailymix.c dm_today. */
__attribute__((noinline)) unsigned ad_today(void) {
    long t = time((long *)0);
    const int *tm;
    unsigned y, m, d, era, yoe, doy, doe;
    if (t < 1577836800L) return 0;
    tm = localtime(&t);
    if (!tm) return 0;
    y = (unsigned)(tm[5] + 1900), m = (unsigned)(tm[4] + 1), d = (unsigned)tm[3];
    y -= m <= 2;
    era = y / 400, yoe = y - era * 400;
    doy = (153 * (m > 2 ? m - 3 : m + 9) + 2) / 5 + d - 1;
    doe = yoe * 365 + yoe / 4 - yoe / 100 + doy;
    return era * 146097 + doe - 719468;
}

/* The day's start row in the album list: the day mixed (multiplies and shifts), so neighbouring days land far apart. */
__attribute__((noinline)) unsigned ad_mix(unsigned day) {
    unsigned h = day * 0x9e3779b1u;
    h ^= h >> 15, h *= 0x85ebca6bu, h ^= h >> 13, h *= 0xc2b2ae35u, h ^= h >> 16;
    return h;
}

/* ---- the file: AD_MAGIC, "day key ckey tone" (hex), "album<TAB>artist<TAB>path", then a key a line (the last picks, the newest first) */

static int ad_hex(const char **p, unsigned *out, char end) {
    const char *s = *p;
    unsigned v = 0, n = 0;
    for (;; ++s, ++n) {
        int c = *s, d = c >= '0' && c <= '9' ? c - '0' : c >= 'a' && c <= 'f' ? c - 'a' + 10 : -1;
        if (d < 0) break;
        if (n == 8) return 0;
        v = v << 4 | (unsigned)d;
    }
    if (!n || *s != end) return 0;
    *out = v, *p = s + 1;
    return 1;
}

static int ad_field(const char **p, char *out, unsigned size, char end) {
    const char *s = *p;
    unsigned n = 0;
    while (*s && *s != end && *s != '\n' && *s != '\t') {
        if (n + 1 >= size) return 0;
        out[n++] = *s++;
    }
    if (*s != end) return 0;
    out[n] = 0, *p = s + 1;
    return 1;
}

static int ad_prefix(const char **p, const char *s) {
    const char *q = *p;
    while (*s)
        if (*q++ != *s++) return 0;
    *p = q;
    return 1;
}

/* The file into adc; a missing, long or damaged one is no pick (and no history). */
__attribute__((noinline)) void ad_load(void) {
    unsigned n = 0;
    char *buf = m1_read_file(AD_FILE, AD_FILE_MAX + 1, &n);
    const char *p = buf;
    memset(&adc, 0, sizeof adc);
    adc.read = 1;
    if (!buf) return;
    if (n <= AD_FILE_MAX && ad_prefix(&p, AD_MAGIC) && ad_hex(&p, &adc.day, ' ') && ad_hex(&p, &adc.key, ' ') &&
        ad_hex(&p, &adc.ckey, ' ') && ad_hex(&p, &adc.tone, '\n') && ad_field(&p, adc.album, sizeof adc.album, '\t') &&
        ad_field(&p, adc.artist, sizeof adc.artist, '\t') && ad_field(&p, adc.path, sizeof adc.path, '\n') &&
        adc.album[0] && adc.key) {
        while (*p && adc.nh < AD_HIST && ad_hex(&p, &adc.hist[adc.nh], '\n')) adc.nh++;
        if (!*p) {
            adc.have = 1;
            free(buf);
            return;
        }
    }
    free(buf);
    memset(&adc, 0, sizeof adc);
    adc.read = 1;
}

/* adc onto the card (atomic); 0 when it was written. */
static int ad_save(void) {
    char *buf = (char *)calloc(1, AD_FILE_MAX + 16);
    unsigned n, i;
    int rc;
    if (!buf) return -1;
    n = (unsigned)snprintf(buf, AD_FILE_MAX, AD_MAGIC "%x %x %x %x\n%s\t%s\t%s\n", adc.day, adc.key, adc.ckey, adc.tone,
                           adc.album, adc.artist, adc.path);
    for (i = 0; i < adc.nh && n + 10 < AD_FILE_MAX; ++i)
        n += (unsigned)snprintf(buf + n, AD_FILE_MAX - n, "%x\n", adc.hist[i]);
    rc = n < AD_FILE_MAX && m1_card_mounted() ? m1_card_write(CARD_DIR, AD_FILE, buf, n, (void *)0, 0) : -1;
    free(buf);
    return rc < 0 ? -1 : 0;
}

static int ad_seen(unsigned key, unsigned use) {
    unsigned i;
    for (i = 0; i < use; ++i)
        if (adc.hist[i] == key) return 1;
    return 0;
}

static void ad_copy(char *out, unsigned size, const char *s) {
    unsigned n = 0;
    while (s && s[n] && n + 1 < size) {
        out[n] = s[n] == '\t' || s[n] == '\n' ? ' ' : s[n];
        ++n;
    }
    out[n] = 0;
}

/* The day's album: from the day's start row (ad_mix) the first album of the list (not the Unknown row, with a name) that is not among the last picks (at most half the albums count, so a
 * small library still turns), else the first album from there. Its cover key and tone, the history moved on, the file written. 1 when there is a pick. */
__attribute__((noinline)) int ad_pick(unsigned day) {
    void *albums = cc_albums();
    unsigned n = albums ? deque_size(albums) : 0, use, start, i, k, best = ~0u, key = 0, j, tone;
    char url[80];
    void *r;
    if (!n) {
        if (albums) deque_destroy(albums);
        return 0;
    }
    use = adc.nh < n / 2 ? adc.nh : n / 2;
    start = ad_mix(day) % n;
    for (i = 0; i < n; ++i) {
        k = (start + i) % n, r = deque_at(albums, k);
        if (I(r, REC_ID) == -1 || !*cc_str(r, REC_ALBUM)) continue;
        if (best == ~0u) best = k, key = cc_album_key(r);
        if (!ad_seen(cc_album_key(r), use)) {
            best = k, key = cc_album_key(r);
            break;
        }
    }
    if (best == ~0u) {
        deque_destroy(albums);
        return 0;
    }
    r = deque_at(albums, best);
    ad_copy(adc.album, sizeof adc.album, cc_str(r, REC_ALBUM));
    ad_copy(adc.artist, sizeof adc.artist, cc_str(r, REC_ARTIST));
    ad_copy(adc.path, sizeof adc.path, cc_str(r, REC_PATH));
    adc.key = key, adc.day = day;
    url[0] = 0;
    adc.ckey = cc_cover_key(albums, key, adc.album, url);
    deque_destroy(albums);
    adc.tone = 0;
    if (m1_tone_get(adc.ckey, &tone))
        adc.tone = (tone & 0xffffff) | 1u << 24;
    else if (url[0] && ad.win && cc_decode(ad.win, url, 1, 1, 1, &tone)) {
        tone = m1_tone(tone & 255, tone >> 8 & 255, tone >> 16 & 255);
        m1_tone_put(adc.ckey, tone);
        adc.tone = (tone & 0xffffff) | 1u << 24;
    }
    for (i = j = 0; i < adc.nh; ++i)
        if (adc.hist[i] != key) adc.hist[j++] = adc.hist[i];
    adc.nh = j < AD_HIST ? j : AD_HIST - 1;
    for (i = adc.nh; i > 0; --i) adc.hist[i] = adc.hist[i - 1];
    adc.hist[0] = key, adc.nh++;
    adc.have = 1;
    ad_save(); /* (not written: the pick stands for this boot) */
    return 1;
}

/* ---- the card */

/* The card bitmap (AD_W x AD_H): the cover's tone (darkened to AD_TONE_MAX) washed into the card grey at 120 degrees, the settings card's grey without a tone; pressed a little lighter;
 * BHC_R corners in the alpha. */
static void ad_bake(void) {
    unsigned *px, t = adc.tone, k, tr, tg, tb;
    int x, y;
    if (!ad.bmp) ad.bmp = bitmap_create_ex(AD_W, AD_H, AD_W * 4, BITMAP_RGBA8888);
    if (!ad.bmp) return;
    px = (unsigned *)bitmap_lock_buffer_for_write(ad.bmp);
    if (!px || bitmap_get_line_length(ad.bmp) != (unsigned)(AD_W * 4)) {
        if (px) bitmap_unlock_buffer(ad.bmp);
        bitmap_destroy(ad.bmp);
        ad.bmp = (void *)0;
        return;
    }
    tr = t & 255, tg = t >> 8 & 255, tb = t >> 16 & 255;
    k = tr > tg ? tr : tg, k = k > tb ? k : tb;
    if (k > AD_TONE_MAX) tr = tr * AD_TONE_MAX / k, tg = tg * AD_TONE_MAX / k, tb = tb * AD_TONE_MAX / k;
    for (y = 0; y < AD_H; ++y)
        for (x = 0; x < AD_W; ++x) {
            double a = 1, f;
            unsigned r, g, b;
            if ((x < BHC_R || x >= AD_W - BHC_R) && (y < BHC_R || y >= AD_H - BHC_R)) {
                double dx = x + 0.5 - (x < BHC_R ? BHC_R : AD_W - BHC_R),
                       dy = y + 0.5 - (y < BHC_R ? BHC_R : AD_H - BHC_R),
                       d = BHC_R - __builtin_sqrt(dx * dx + dy * dy) + 0.5;
                a = d < 0 ? 0 : d > 1 ? 1 : d;
            }
            if (!(t >> 24)) {
                px[y * AD_W + x] = ad.down ? (unsigned)(a * 255 + 0.5) << 24 | 0x2e2c2cu : tb_cpx(28, a);
                continue;
            }
            /* along the 120 degree line: 0 at the top left corner's side, 1 at the bottom right's */
            f = ((x + 0.5 - AD_W / 2.0) * 0.866 + (y + 0.5 - AD_H / 2.0) * 0.5) / (AD_W * 0.866 + AD_H * 0.5) + 0.5;
            f = f < 0 ? 0 : f > 1 ? 1 : f;
            r = (unsigned)(tr + (0x1c - (double)tr) * f + 0.5), g = (unsigned)(tg + (0x1c - (double)tg) * f + 0.5),
            b = (unsigned)(tb + (0x1e - (double)tb) * f + 0.5);
            if (ad.down) r += AD_PRESS, g += AD_PRESS, b += AD_PRESS;
            px[y * AD_W + x] = (unsigned)(a * 255 + 0.5) << 24 | b << 16 | g << 8 | r;
        }
    bitmap_unlock_buffer(ad.bmp);
}

/* The UTF-8 text in the style of the label st at (x, y), w x h of the card, cut with an ellipsis to w. */
static void ad_text(void *canvas, void *st, const char *utf8, int x, int y, int w, int h) {
    unsigned t[AD_NAME + 8];
    unsigned n = 0;
    int rect[4];
    while (utf8[n] && n < 4u * (sizeof t / sizeof *t)) ++n;
    t[0] = 0;
    tk_utf8_to_utf16_ex(utf8, n, t, sizeof t / sizeof *t);
    widget_prepare_text_style(st, canvas);
    n = ip_fit(canvas, t, w);
    rect[0] = x, rect[1] = y, rect[2] = w, rect[3] = h;
    if (n) canvas_draw_text_in_rect(canvas, t, n, rect);
}

static int ad_on_paint(void *ctx, void *e) {
    void *canvas = e ? *(void **)((char *)e + EVENT_PAINT_CANVAS) : (void *)0;
    int src[4], dst[4];
    (void)ctx;
    if (!canvas || !ad.win || !ad.shown) return RET_OK;
    if (ad.bmp) {
        src[0] = src[1] = 0, src[2] = AD_W, src[3] = AD_H;
        dst[0] = dst[1] = 0, dst[2] = AD_W, dst[3] = AD_H;
        canvas_draw_image(canvas, ad.bmp, src, dst);
    }
    if (ad.gok && ad.art)
        grid_blit(canvas, &ad.g, &ad.g.tiles[0], AD_PAD, AD_PAD, 0);
    else { /* the cover's place until it is made */
        canvas_set_fill_color(canvas, CN_TRACK_RGB);
        canvas_fill_rect(canvas, AD_PAD, AD_PAD, AD_ART, AD_ART);
    }
    ad_text(canvas, ad.st_title, adc.album, AD_TEXT_X, AD_TITLE_Y, AD_TEXT_W, AD_TITLE_H);
    ad_text(canvas, ad.st_artist, adc.artist, AD_TEXT_X, AD_ARTIST_Y, AD_TEXT_W, AD_LINE_H);
    return RET_OK;
}

/* The section as the switch and the pick say: shown (the card baked) with a pick, else hidden and insensitive (menu_aotd). */
static void ad_apply(void) {
    int want = ad.on && adc.have && !home_off();
    if (want) {
        ad_bake();
        widget_invalidate_force(ad.card, (void *)0);
    }
    if (want != ad.shown) menu_aotd(ad.win, want);
    ad.shown = want;
}

/* The cover from the cover cache (cc_url of the pick's cover key); none, or one that does not decode: the grid's placeholder. */
static void ad_cover(void) {
    char url[80];
    grid_tile_t *t = &ad.g.tiles[0];
    const char *u = adc.ckey ? cc_url(url, adc.ckey) : (const char *)0;
    grid_free_art(t);
    grid_art_url(&ad.g, t, u);
    if (t->art != 1 && !ad.g.placeholder) grid_placeholder(&ad.g);
    ad.art = 1;
}

static int ad_due(void) {
    unsigned day = ad_today();
    return day && (!adc.have || adc.day != day);
}

static void ad_kick(unsigned ms);

/* One tick: the file read once a boot, the day's pick when the day moved on (only on the later tick, AD_PICK_MS after Home opened), the cover when it is not made. */
static int ad_tick(const void *timer) {
    (void)timer;
    ad.timer = 0;
    if (!ad.win || !ad.fg || !ad.on || home_off()) return RET_REMOVE;
    if (!adc.read) ad_load();
    if (ad_due()) {
        if (time_now_ms() - ad.t0 < AD_PICK_MS) {
            ad_apply();
            ad_kick(AD_PICK_MS - (time_now_ms() - ad.t0));
            return RET_REMOVE;
        }
        if (ad_pick(ad_today())) ad.art = 0;
    }
    if (adc.have && !ad.art && ad.gok) ad_cover();
    ad_apply();
    return RET_REMOVE;
}

static void ad_kick(unsigned ms) {
    if (!ad.timer && ad.win && ad.fg && ad.on && (!adc.read || ad_due() || (adc.have && !ad.art)))
        ad.timer = timer_add(ad_tick, (void *)0, ms);
}

/* Touch on the card: the pressed wash from the press to the release or an abort; a press and a release near it open the album (our album page, the Albums row of that name). */
static void ad_press(int on) {
    if (ad.down == on) return;
    ad.down = on;
    if (!ad.shown) return;
    ad_bake();
    widget_invalidate_force(ad.card, (void *)0);
}

static int ad_on_down(void *ctx, void *e) {
    (void)ctx;
    if (!ad.win) return RET_OK;
    ad_press(e && ad.shown);
    if (ad.down) m1_tap_at(&ad.tap, e);
    return RET_OK;
}

static int ad_grow_open(void) {
    return album_page_up() ? -1 : cc_open_album((void *)0, 0, ad.grow);
} /* (an album page already up: none on top of it) */

/* The tap: the cover grows into the album page's colour and the page opens over Home (patch/cardgrow.c); a cover scrolled mostly out of the window opens the page at once (the slide). */
static int ad_on_up(void *ctx, void *e) {
    int was = ad.down, row, r[4];
    (void)ctx;
    if (!ad.win) return RET_OK;
    ad_press(0);
    if (was && e && ad.shown && m1_tap_near(&ad.tap, e) && !cg_busy()) {
        row = cc_find_album(adc.album);
        r[0] = r[1] = AD_PAD, r[2] = r[3] = AD_ART;
        ad.grow = row;
        if (row < 0) {
            pod_toast(TR("Not found"));
        } else if (cg_grow(ad.card, r, albums_grow_rgb(ad.win, adc.ckey),
                           ad_grow_open)) { /* its cover flies into the album page's header */
            char url[80];
            if (adc.ckey && cc_url(url, adc.ckey)) cg_fly_url(ad.win, url, AD_ART_R);
            cg_fly_page(albums_page_tone(ad.win, adc.ckey));
        } else if (cc_open_album((void *)0, 0, row) < 0)
            pod_toast(TR("Not found"));
    }
    return RET_OK;
}

static int ad_on_abort(void *ctx, void *e) {
    (void)ctx;
    (void)e;
    if (ad.win) ad_press(0);
    return RET_OK;
}

static void ad_stop(void) {
    m1_timer_stop(&ad.timer);
    if (ad.bmp) bitmap_destroy(ad.bmp);
    if (ad.gok) grid_free(&ad.g);
    memset(&ad, 0, sizeof ad); /* (the pick stays for the next Home) */
}

static int ad_on_destroy(void *ctx, void *e) {
    (void)e;
    if (ctx == ad.win) ad_stop();
    return RET_OK;
}

static int ad_on_background(void *ctx, void *e) {
    (void)e;
    if (!ad.win || ctx != ad.win) return RET_OK;
    ad.fg = 0;
    ad_press(0);
    return RET_OK;
}

static int ad_on_foreground(void *ctx, void *e) {
    (void)e;
    if (!ad.win || ctx != ad.win) return RET_OK;
    ad.fg = 1;
    ad.on = aotd_setting();
    ad_apply();
    ad_kick(AD_MS);
    return RET_OK;
}

/* The Home instance of the menu is up (patch/home.c): the section bound, a pick read this boot shown at once, the file, the pick and the cover on the timer. Any widget or registration
 * missing: no card. */
void aotd_start(void *win) {
    if (!win) return;
    if (ad.win) ad_stop();
    ad.sec = widget_lookup(win, "pod_aotd", 1);
    ad.card = widget_lookup(win, "pod_ad_card", 1);
    ad.st_title = widget_lookup(win, "pod_ad_title", 1);
    ad.st_artist = widget_lookup(win, "pod_ad_artist", 1);
    if (!ad.sec || !ad.card || !ad.st_title || !ad.st_artist) {
        memset(&ad, 0, sizeof ad);
        return;
    }
    ad.win = win;
    ad.fg = 1;
    ad.t0 = time_now_ms();
    if (!widget_on(win, EVT_DESTROY, ad_on_destroy, win) || !widget_on(win, EVT_WINDOW_TO_BG, ad_on_background, win) ||
        !widget_on(win, EVT_WINDOW_TO_FG, ad_on_foreground, win) ||
        !widget_on(ad.card, EVT_AFTER_PAINT, ad_on_paint, (void *)0) ||
        !widget_on(ad.card, EVT_POINTER_DOWN, ad_on_down, (void *)0) ||
        !widget_on(ad.card, EVT_POINTER_UP, ad_on_up, (void *)0) ||
        !widget_on(ad.card, EVT_POINTER_ABORT, ad_on_abort, (void *)0)) {
        ad_stop();
        return;
    }
    ad.gok = grid_init(&ad.g, win, 1, AD_ART, AD_ART_R);
    if (ad.gok)
        grid_shape(&ad.g, AD_ART, AD_ART_R, 1);
    else
        grid_free(&ad.g);
    ad.on = aotd_setting();
    ad_apply();
    ad_kick(AD_MS);
}
