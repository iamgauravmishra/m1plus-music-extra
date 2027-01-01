/* Your Months: a Home section of postcards, one a past month, each the album heard longest that month (docs/modules/months.md).
 *
 * The section (tools/pod_ui.py months: pod_months, by default under the Daily Mix card; Settings > Home Screen > Sections orders it and turns it off) is hidden and
 * insensitive until there is a postcard. Under the heading "Your Months" (pod_ym_head) a stack of tilted postcards, newest first: a light paper with the album's cover,
 * the month ("November 2026") and the album; the month a year back has a small "a year ago" tag on its cover's top left corner. A swipe sideways moves the stack a postcard and the list
 * stays still until the release (a drag up or down is the list's and the stack stays); a tap on a side postcard brings it to the middle, a tap on the middle one plays its album (patch/pins.c pins_album_act, as a pinned album's Play).
 * Dots under the stack say where it is.
 *
 * Data: for each of the last YM_MONTHS calendar months, ls_stats_load(LSS_MONTH) (patch/lsstats.c) and the top of its album ranking, on a worker thread of the section's
 * own (the Listening Stats card's pattern, patch/lspage.c lhc_*: a job shared by two references, the last frees it), started from a YM_MS timer so Home's open never
 * waits. It stops at the first month with nothing before it (LSS_EARLIER). Past months never change, so the postcards are kept in memory across Home windows and read
 * again only in another month (or after a failed read).
 *
 * The postcards are turned once each into a bitmap (the paper and the cover, rotated by a few tenths of a degree with smooth edges in the alpha), one a tick of the
 * section's timer and never while the stack moves, only for the middle one and YM_RING each side (the others are freed); the lines are drawn into the flat paper first
 * with the labels' fonts (ym_flat), so they tilt with it. The cover comes
 * from the cover cache (cc_decode), on the UI thread.
 */
#include "offsets.inc"
#include "stock.h"
#include "common.h"
#include "i18n.h"
#include "entries.h"
#include "home.h"
#include "grid.h"
#include "covercache.h"
#include "lsstats.h"
#include "listens.h"
#include "rowmenu.h"
#include "pins.h"
#include "scroll.h"

struct ym_card {
    int y, m; /* the month */
    char name[LSS_NAME], sub[LSS_NAME]; /* the album and its artist */
    char path[YM_PATH]; /* a track of it, "" none */
};

struct ym_job {
    volatile int done; /* set by the worker, last */
    int refs, rc, n;
    long month,
        today; /* the month it was read in (y * 12 + m - 1) and its day (ls_stats_today, read on the UI thread: localtime's buffer is shared) */
    struct ym_card card[YM_MONTHS];
};

static struct {
    int valid, n;
    long month;
    struct ym_card card[YM_MONTHS];
} ym_cache __attribute__((section(".scratch")));

static struct {
    void *win, *sec, *sv, *st_month, *st_album,
        *st_tag; /* sv: the Home list's scroll_view (no vertical sliding while the stack is swiped) */
    unsigned timer, anim;
    struct ym_job *job;
    int fg, on, shown;
    void *bmp[YM_MONTHS]; /* the turned postcards (the ring) */
    unsigned month_w[YM_MONTHS][YM_TEXT], album_w[YM_MONTHS][YM_TEXT]; /* the lines as wide characters, cut to fit */
    int month_n[YM_MONTHS], album_n[YM_MONTHS], tag_x[YM_MONTHS], laid;
    unsigned tag_w[YM_TEXT];
    int tag_n, tag_tw;
    void *font
        [3]; /* the month's, the album's and the tag's font and size, from the first paint's styles (the lines are drawn into the paper before it is turned) */
    unsigned px[3];
    unsigned char inked[YM_MONTHS]; /* postcard i's bitmap holds its lines (else they are drawn level over it) */
    int pos; /* the stack's place in px: postcard i is in the middle at i * YM_STEP */
    int down, drag, x0, y0, pos0, from, to, lock,
        slide; /* lock: the list's yslidable is off for a swipe (slide: its value before) */
    unsigned t0;
    m1_tap_t tap;
} ym __attribute__((section(".scratch")));

static const signed char ym_tilt[6] = {-25, 20,  -10,
                                       18,  -22, 12}; /* each postcard's turn, tenths of a degree, in turn */

int months_setting(void) { return set_read(MONTHS_FILE, '1') != '0'; }

int months_toggle(void) {
    int next = !months_setting();
    return home_write_atomic(MONTHS_FILE, next ? "1\n" : "0\n") == 0 ? next : -1;
}

/* The calendar date of a day number (days since 1970-01-01). */
static void ym_civil(long z, int *y, int *m, int *d) {
    long era, doe, yoe, doy, mp;
    z += 719468;
    era = (z >= 0 ? z : z - 146096) / 146097;
    doe = z - era * 146097;
    yoe = (doe - doe / 1460 + doe / 36524 - doe / 146096) / 365;
    doy = doe - (365 * yoe + yoe / 4 - yoe / 100);
    mp = (5 * doy + 2) / 153;
    *d = (int)(doy - (153 * mp + 2) / 5 + 1);
    *m = (int)(mp < 10 ? mp + 3 : mp - 9);
    *y = (int)(yoe + era * 400 + (*m <= 2));
}

static long ym_month_of(long day) {
    int y, m, d;
    ym_civil(day, &y, &m, &d);
    return (long)y * 12 + m - 1;
}

static long ym_month_now(void) { return ym_month_of(ls_stats_today()); }

static void ym_release(struct ym_job *j) {
    if (j && __sync_sub_and_fetch(&j->refs, 1) == 0) free(j);
}

static void ym_copy(char *out, unsigned size, const char *s) {
    unsigned i;
    for (i = 0; i + 1 < size && s[i]; ++i) out[i] = s[i];
    out[i] = 0;
}

/* The worker: the past months newest first, each month's longest heard album; it stops at a month with nothing before it. */
static void *ym_work(void *arg) {
    struct ym_job *j = arg;
    struct ls_stats *s = calloc(1, sizeof *s);
    long first;
    int k, days, d;
    j->rc = s ? 0 : -1;
    first =
        s ? ls_stats_period(LSS_MONTH, j->today, &days) : 0; /* (the day the job was started on: no clock read here) */
    for (k = 1; s && k <= YM_MONTHS; ++k) {
        first = ls_stats_step(LSS_MONTH, first, -1);
        if (ls_stats_load(LSS_MONTH, first, s)) {
            j->rc = -1;
            break;
        }
        if (s->n[LSS_ALBUM] > 0) {
            struct ym_card *c = &j->card[j->n++];
            int cue;
            ym_civil(first, &c->y, &c->m, &d);
            ym_copy(c->name, sizeof c->name, s->top[LSS_ALBUM][0].name);
            ym_copy(c->sub, sizeof c->sub, s->top[LSS_ALBUM][0].sub);
            if (ls_stats_path(&s->top[LSS_ALBUM][0], c->path, sizeof c->path, &cue)) c->path[0] = 0;
        }
        if (!(s->flags & LSS_EARLIER)) break; /* nothing before this month */
    }
    free(s);
    __sync_synchronize();
    j->done = 1;
    ym_release(j);
    return (void *)0;
}

static int ym_stale(void) { return !ym_cache.valid || ym_cache.month != ym_month_now(); }

/* ---- the postcards */

static void ym_unturn(int i) {
    if (ym.bmp[i]) bitmap_destroy(ym.bmp[i]);
    ym.bmp[i] = (void *)0;
}

static void ym_free_all(void) {
    int i;
    for (i = 0; i < YM_MONTHS; ++i) ym_unturn(i);
}

/* The byte b of a, b and c mixed (w of 256 for b). */
static unsigned ym_mix(unsigned a, unsigned b, unsigned w) {
    unsigned r = 0, k;
    for (k = 0; k < 32; k += 8) r |= (((a >> k & 255) * (256 - w) + (b >> k & 255) * w) >> 8) << k;
    return r;
}

/* The flat paper's colour at (fx, fy) (16.16 px, pixel centres at whole numbers): bilinear, its edge pixels held past the edge. */
static unsigned ym_sample(const unsigned *paper, int fx, int fy) {
    int x = fx >> 16, y = fy >> 16, k;
    unsigned wx = (unsigned)(fx & 0xffff) >> 8, wy = (unsigned)(fy & 0xffff) >> 8, p[4];
    for (k = 0; k < 4; ++k) {
        int xx = x + (k & 1), yy = y + (k >> 1);
        if (xx < 0) xx = 0;
        if (yy < 0) yy = 0;
        if (xx >= YM_PAPER_W) xx = YM_PAPER_W - 1;
        if (yy >= YM_PAPER_H) yy = YM_PAPER_H - 1;
        p[k] = paper[yy * YM_PAPER_W + xx];
    }
    return ym_mix(ym_mix(p[0], p[1], wx), ym_mix(p[2], p[3], wx), wy);
}

/* A line of text into the flat paper: the font's glyph alpha in rgb, the line's top at the middle of (y, h) less half the size (as the label's middle alignment draws it),
 * clipped to x .. x + room. */
static void ym_ink(unsigned *paper, int f, const unsigned *w, int n, int x, int y, int h, int room, unsigned rgb) {
    void *font = ym.font[f];
    unsigned size = ym.px[f];
    short vm[4];
    int i, top = y + h / 2 - ((int)size + 1) / 2, pen = x;
    struct {
        short x, y;
        unsigned short w, h, advance;
        unsigned char format, pitch;
        const unsigned char *data;
    } g;
    font_get_vmetrics(vm, font, size);
    for (i = 0; i < n; ++i) {
        int r, c;
        if (font_get_glyph(font, w[i], size, &g)) {
            pen += 4;
            continue;
        }
        if (g.data && g.format == GLYPH_FORMAT_ALPHA)
            for (r = 0; r < g.h; ++r)
                for (c = 0; c < g.w; ++c) {
                    unsigned a = g.data[r * g.w + c];
                    int gx = pen + g.x + c, gy = top + g.y + vm[0] + r;
                    if (a && gx >= x && gx < x + room && gx < YM_PAPER_W && gy >= 0 && gy < YM_PAPER_H)
                        paper[gy * YM_PAPER_W + gx] = m1_mix(paper[gy * YM_PAPER_W + gx], rgb, a);
                }
        pen += g.advance + 1;
    }
}

/* The tag's capsule (h high, round ends) into the flat paper, its rounded rows' ends smoothed by a pixel of partial cover (m1_capsule's rule). */
static void ym_pill(unsigned *paper, int x, int y, int w, int h, unsigned rgb) {
    int r = h / 2, i, j;
    for (i = 0; i < h; ++i) {
        int dy = i < r ? 2 * (r - i) - 1 : i >= h - r ? 2 * (i - (h - r)) + 1 : 0, inset = 0, x0, fr;
        if (dy) inset = r * 256 - (int)(m1_isqrt((unsigned)(4 * r * r - dy * dy) << 16) / 2);
        x0 = inset >> 8, fr = inset & 255;
        if (y + i < 0 || y + i >= YM_PAPER_H) continue;
        for (j = x0; j < w - x0; ++j) {
            int px = x + j;
            unsigned a = (fr && (j == x0 || j == w - 1 - x0)) ? (unsigned)(255 - fr) : 255;
            if (px >= 0 && px < YM_PAPER_W)
                paper[(y + i) * YM_PAPER_W + px] = m1_mix(paper[(y + i) * YM_PAPER_W + px], rgb, a);
        }
    }
}

/* Postcard i flat: the paper, its cover from art (or the empty square), and its lines when the fonts are known. 1 when the lines are in it. */
static int ym_flat(int i, unsigned *paper, const unsigned *art) {
    int x, y;
    for (y = 0; y < YM_PAPER_H; ++y)
        for (x = 0; x < YM_PAPER_W; ++x) {
            int ax = x - YM_PAD, ay = y - YM_PAD;
            paper[y * YM_PAPER_W + x] = ax < 0 || ay < 0 || ax >= YM_ART || ay >= YM_ART ? YM_PAPER_RGB
                                        : art ? art[ay * YM_ART + ax] | 0xff000000u
                                              : YM_HOLE_RGB;
        }
    if (!ym.laid || !ym.font[0] || !ym.font[1] || !ym.font[2]) return 0;
    ym_ink(paper, 0, ym.month_w[i], ym.month_n[i], YM_PAD, YM_MONTH_Y, YM_MONTH_H, YM_PAPER_W - 2 * YM_PAD,
           YM_MONTH_RGB);
    ym_ink(paper, 1, ym.album_w[i], ym.album_n[i], YM_PAD, YM_ALBUM_Y, YM_ALBUM_H, YM_PAPER_W - 2 * YM_PAD,
           YM_ALBUM_INK);
    if (ym.tag_x[i] >= 0) {
        ym_pill(paper, ym.tag_x[i], YM_PAD + YM_TAG_INSET, ym.tag_tw + 2 * YM_TAG_PAD, YM_TAG_H, YM_TAG_RGB);
        ym_ink(paper, 2, ym.tag_w, ym.tag_n, ym.tag_x[i] + YM_TAG_PAD, YM_PAD + YM_TAG_INSET, YM_TAG_H, ym.tag_tw + 2,
               YM_PAPER_RGB);
    }
    return 1;
}

/* 0..256: how much of the paper covers the pixel whose centre is at (fx, fy) (16.16, the paper's coordinates): a pixel's width of smooth edge. */
static unsigned ym_cover(int fx, int fy) {
    int d = fx, e;
    e = YM_PAPER_W * 65536 - fx;
    if (e < d) d = e;
    e = fy;
    if (e < d) d = e;
    e = YM_PAPER_H * 65536 - fy;
    if (e < d) d = e;
    d += 32768;
    if (d <= 0) return 0;
    if (d >= 65536) return 256;
    return (unsigned)d >> 8;
}

/* Postcard i turned into its bitmap (ym_flat's paper, its lines in it, rotated), YM_BMP_W x YM_BMP_H RGBA. 0 without memory. */
static int ym_turn(int i, const unsigned *art) {
    int t = ym_tilt[i % 6], s = t * 114, c = 65536 - (int)((long long)s * s / 131072), x, y, inked;
    unsigned *paper = (unsigned *)calloc(1, YM_PAPER_W * YM_PAPER_H * 4);
    void *b = paper ? bitmap_create_ex(YM_BMP_W, YM_BMP_H, YM_BMP_W * 4, BITMAP_RGBA8888) : (void *)0;
    unsigned *px = b ? (unsigned *)bitmap_lock_buffer_for_write(b) : (unsigned *)0;
    if (!px || bitmap_get_line_length(b) != YM_BMP_W * 4) {
        if (px) bitmap_unlock_buffer(b);
        if (b) bitmap_destroy(b);
        free(paper);
        return 0;
    }
    inked = ym_flat(i, paper, art);
    for (y = 0; y < YM_BMP_H; ++y)
        for (x = 0; x < YM_BMP_W; ++x) { /* the pixel's centre turned back into the paper */
            int dx = x * 2 + 1 - YM_BMP_W, dy = y * 2 + 1 - YM_BMP_H; /* (twice the distance from the middle, in px) */
            int fx = (int)(((long long)c * dx + (long long)s * dy) / 2) + YM_PAPER_W * 32768;
            int fy = (int)(((long long)c * dy - (long long)s * dx) / 2) + YM_PAPER_H * 32768;
            unsigned a = ym_cover(fx, fy);
            px[y * YM_BMP_W + x] =
                a ? (ym_sample(paper, fx - 32768, fy - 32768) & 0xffffffu) | (a * 255 / 256) << 24 : 0;
        }
    bitmap_unlock_buffer(b);
    free(paper);
    ym_unturn(i);
    ym.bmp[i] = b;
    ym.inked[i] = (unsigned char)inked;
    return 1;
}

/* Postcard i's cover from the cover cache into a YM_ART square buffer (heap); NULL without one (the empty square is drawn). */
static unsigned *ym_art(int i) {
    const struct ym_card *c = &ym_cache.card[i];
    char url[80];
    const char *file = (const char *)0;
    unsigned key = c->name[0] ? cc_key_of(c->sub, c->name) : 0, *out;
    if (key) file = cc_url(url, key);
    if (!file && c->name[0] && (key = cc_album_rep_key(c->name)) != 0) file = cc_url(url, key);
    out = file ? (unsigned *)calloc(1, YM_ART * YM_ART * 4) : (unsigned *)0;
    if (out && !cc_decode(ym.win, file, 1, YM_ART, 1, out)) {
        free(out);
        out = (unsigned *)0;
    }
    return out;
}

static int ym_cur(void) {
    int i = (ym.pos + YM_STEP / 2) / YM_STEP;
    if (i < 0) i = 0;
    if (i > ym_cache.n - 1) i = ym_cache.n - 1;
    return i;
}

/* One postcard of the ring turned (the nearest missing one), the ones past it freed; 1 when one was turned. */
static int ym_build_one(void) {
    int cur = ym_cur(), d, i;
    if (!ym.laid) return 0; /* (the first paint lays the lines out and gives the fonts) */
    for (i = 0; i < ym_cache.n; ++i)
        if ((i < cur - YM_RING - 1 || i > cur + YM_RING + 1) && ym.bmp[i]) ym_unturn(i);
    for (d = 0; d <= YM_RING; ++d)
        for (i = cur - d; i <= cur + d; i += d ? 2 * d : 1)
            if (i >= 0 && i < ym_cache.n && !ym.bmp[i]) {
                unsigned *art = ym_art(i);
                int ok = ym_turn(i, art);
                free(art);
                if (ok) widget_invalidate_force(ym.sec, (void *)0);
                return ok;
            }
    return 0;
}

/* The lines of every postcard as wide characters, cut with an ellipsis to the paper's room (the tag to the cover's). Once a window, after the first paint's style. */
static void ym_fit(void *style, unsigned *w, int *n, const char *s, int room) {
    memset(w, 0, YM_TEXT * sizeof *w);
    tk_utf8_to_utf16_ex(s, strlen(s), w, YM_TEXT - 2);
    *n = 0;
    while (w[*n]) ++*n;
    if (m1_text_w(style, w) <= room) return;
    while (*n > 0) {
        --*n;
        w[*n] = ELLIPSIS, w[*n + 1] = 0;
        if (m1_text_w(style, w) <= room) {
            ++*n;
            return;
        }
    }
    w[0] = 0;
}

static const char *const ym_month_key[12] = {"January %d",   "February %d", "March %d",    "April %d",
                                             "May %d",       "June %d",     "July %d",     "August %d",
                                             "September %d", "October %d",  "November %d", "December %d"};

static void ym_wake(void);

static void ym_lay(void *canvas) {
    int i, room = YM_PAPER_W - 2 * YM_PAD;
    long now = ym_month_now();
    char buf[64];
    void *st[3];
    st[0] = ym.st_month, st[1] = ym.st_album, st[2] = ym.st_tag;
    for (i = 0; i < 3; ++i) { /* the styles' fonts, for the lines drawn into the paper */
        widget_prepare_text_style(st[i], canvas);
        ym.font[i] = *(void **)((char *)canvas + CANVAS_FONT);
        ym.px[i] = *(unsigned short *)((char *)canvas + CANVAS_FONT_SIZE);
    }
    ym_fit(ym.st_tag, ym.tag_w, &ym.tag_n, TR("a year ago"), YM_ART - 2 * YM_TAG_INSET - 2 * YM_TAG_PAD);
    ym.tag_tw = ym.tag_n ? m1_text_w(ym.st_tag, ym.tag_w) : 0;
    for (i = 0; i < ym_cache.n; ++i) {
        const struct ym_card *c = &ym_cache.card[i];
        int year = now - ((long)c->y * 12 + c->m - 1) == 12 && ym.tag_tw > 0;
        m1_fmt(buf, sizeof buf, TR(ym_month_key[(c->m + 11) % 12]), c->y);
        ym_fit(ym.st_month, ym.month_w[i], &ym.month_n[i], buf, room);
        ym.tag_x[i] = year ? YM_PAD + YM_TAG_INSET : -1;
        ym_fit(ym.st_album, ym.album_w[i], &ym.album_n[i], c->name, room);
    }
    ym.laid = 1;
    ym_wake(); /* the postcards are turned from now (with their lines) */
}

/* ---- paint */

/* A line of text at (x, y) in the paper of the postcard centred at (cx, cy), its place turned by the tilt (the text itself level): a postcard not turned yet, or turned
 * without the fonts. */
static void ym_text(void *canvas, int i, int cx, int cy, const unsigned *w, int n, int x, int y, int wd, int h) {
    int t = ym_tilt[i % 6], s = t * 114, lx = x - YM_PAPER_W / 2, ly = y + h / 2 - YM_PAPER_H / 2, r[4];
    if (n <= 0) return;
    r[0] = cx + lx - (int)((long long)s * ly / 65536);
    r[1] = cy + ly + (int)((long long)s * lx / 65536) - h / 2;
    r[2] = wd, r[3] = h;
    canvas_draw_text_in_rect(canvas, w, (unsigned)n, r);
}

static void ym_paint_card(void *canvas, int i, int cx) {
    int cy = YM_CARD_Y + YM_BMP_H / 2, src[4], dst[4];
    if (ym.bmp[i]) {
        src[0] = 0, src[1] = 0, src[2] = YM_BMP_W, src[3] = YM_BMP_H;
        dst[0] = cx - YM_BMP_W / 2, dst[1] = YM_CARD_Y, dst[2] = YM_BMP_W, dst[3] = YM_BMP_H;
        canvas_draw_image(canvas, ym.bmp[i], src, dst);
    } else { /* not turned yet: the paper level, the cover's place empty */
        int x = cx - YM_PAPER_W / 2, y = cy - YM_PAPER_H / 2;
        canvas_set_fill_color(canvas, YM_PAPER_RGB);
        canvas_fill_rect(canvas, x, y, YM_PAPER_W, YM_PAPER_H);
        ui_fill_color(canvas, YM_HOLE_RGB);
        canvas_fill_rect(canvas, x + YM_PAD, y + YM_PAD, YM_ART, YM_ART);
    }
    if (ym.bmp[i] && ym.inked[i]) return; /* its lines are in the bitmap, turned with it */
    widget_prepare_text_style(ym.st_month, canvas);
    ym_text(canvas, i, cx, cy, ym.month_w[i], ym.month_n[i], YM_PAD, YM_MONTH_Y, YM_PAPER_W - 2 * YM_PAD, YM_MONTH_H);
    widget_prepare_text_style(ym.st_album, canvas);
    ym_text(canvas, i, cx, cy, ym.album_w[i], ym.album_n[i], YM_PAD, YM_ALBUM_Y, YM_PAPER_W - 2 * YM_PAD, YM_ALBUM_H);
    if (ym.tag_x[i] >= 0) {
        int t = ym_tilt[i % 6], s = t * 114, w = ym.tag_tw + 2 * YM_TAG_PAD;
        int lx = ym.tag_x[i] - YM_PAPER_W / 2, ly = YM_PAD + YM_TAG_INSET + YM_TAG_H / 2 - YM_PAPER_H / 2;
        int x = cx + lx - (int)((long long)s * ly / 65536),
            y = cy + ly + (int)((long long)s * lx / 65536) - YM_TAG_H / 2;
        m1_capsule(canvas, YM_SEC_H, x, y, w, YM_TAG_H, YM_TAG_H / 2, YM_TAG_RGB);
        widget_prepare_text_style(ym.st_tag, canvas);
        ym_text(canvas, i, cx, cy, ym.tag_w, ym.tag_n, ym.tag_x[i] + YM_TAG_PAD, YM_PAD + YM_TAG_INSET, ym.tag_tw + 2,
                YM_TAG_H);
    }
}

static int ym_on_paint(void *ctx, void *e) {
    void *canvas = e ? *(void **)((char *)e + EVENT_PAINT_CANVAS) : (void *)0;
    int n = ym_cache.n, i, d, far, k, x;
    (void)ctx;
    if (!canvas || !ym.win || !ym.shown || n <= 0) return RET_OK;
    if (!ym.laid) ym_lay(canvas);
    far = (YM_CX + YM_BMP_W / 2) / YM_STEP + 1;
    for (d = far; d >= 0; --d) /* the farther postcards first: the middle one on top */
        for (k = 0; k < (d ? 2 : 1); ++k) {
            int c0 = ym_cur();
            i = k ? c0 + d : c0 - d;
            if (i < 0 || i >= n) continue;
            x = YM_CX + i * YM_STEP - ym.pos;
            if (x + YM_BMP_W / 2 < 0 || x - YM_BMP_W / 2 > SH_W) continue;
            ym_paint_card(canvas, i, x);
        }
    if (n > 1) { /* the dots */
        int w = n * YM_DOT + (n - 1) * YM_DOT_GAP, x0 = YM_CX - w / 2, cur = ym_cur();
        for (i = 0; i < n; ++i)
            m1_capsule(canvas, YM_SEC_H, x0 + i * (YM_DOT + YM_DOT_GAP), YM_DOT_Y - YM_DOT / 2, YM_DOT, YM_DOT,
                       YM_DOT / 2, i == cur ? YM_DOT_ON : YM_DOT_OFF);
    }
    return RET_OK;
}

/* ---- the section's timer: the settle and the ring */

static unsigned ym_ease(unsigned dt, unsigned len) {
    unsigned left;
    if (dt >= len) return 256;
    left = (len - dt) * 256 / len;
    return 256 - left * left / 256 * left / 256;
}

static int ym_on_tick(const void *timer) {
    void *sec = *(void *const *)((const char *)timer + TIMER_CTX);
    if (sec != ym.sec || !ym.win) return RET_REMOVE;
    if (ym.drag) return RET_REPEAT; /* (the finger moves it) */
    if (ym.from != ym.to) {
        unsigned dt = time_now_ms() - ym.t0, e = ym_ease(dt, YM_SETTLE_MS);
        ym.pos = ym.from + (ym.to - ym.from) * (int)e / 256;
        widget_invalidate_force(ym.sec, (void *)0);
        if (e < 256 && dt < 4 * YM_SETTLE_MS) return RET_REPEAT;
        ym.pos = ym.from = ym.to;
    }
    if (ym.down) return RET_REPEAT; /* a finger on it: nothing turned meanwhile */
    if (ym_build_one()) return RET_REPEAT;
    ym.anim = 0;
    return RET_REMOVE;
}

static void ym_wake(void) {
    if (!ym.anim && ym.sec) ym.anim = widget_add_timer(ym.sec, ym_on_tick, YM_TICK_MS);
}

/* The stack eases from where it is to postcard i. */
static void ym_go(int i) {
    if (i < 0) i = 0;
    if (i > ym_cache.n - 1) i = ym_cache.n - 1;
    ym.from = ym.pos, ym.to = i * YM_STEP, ym.t0 = time_now_ms();
    ym_wake();
    widget_invalidate_force(ym.sec, (void *)0);
}

/* ---- the section as the switch and the cache say */

static void ym_apply(void) {
    int want = ym.on && ym_cache.valid && ym_cache.n > 0;
    if (want != ym.shown) menu_months(ym.win, want);
    ym.shown = want;
    if (want) {
        ym_wake();
        widget_invalidate_force(ym.sec, (void *)0);
    }
}

static int ym_spawn(void) {
    unsigned long tid;
    struct ym_job *j = calloc(1, sizeof *j);
    if (!j) return 0;
    j->refs = 2, j->today = ls_stats_today(), j->month = ym_month_of(j->today);
    if (pthread_create(&tid, (const void *)0, ym_work, j)) {
        free(j);
        return 0;
    }
    pthread_detach(tid);
    ym.job = j;
    return 1;
}

/* The data timer: with no load running one starts when the section is wanted and the postcards stale (Home in front); a running one is taken when done. */
static int ym_data_tick(const void *timer) {
    struct ym_job *j = ym.job;
    (void)timer;
    if (!ym.win) {
        ym.timer = 0;
        return RET_OK;
    }
    if (!j) {
        if (ym.fg && ym.on && ym_stale() && ym_spawn()) return RET_REPEAT;
        ym.timer = 0;
        return RET_OK;
    }
    if (!j->done) return RET_REPEAT;
    __sync_synchronize();
    ym.job = (struct ym_job *)0;
    ym.timer = 0;
    ym_free_all();
    ym.laid = 0, ym.pos = ym.from = ym.to = 0;
    if (!j->rc) {
        ym_cache.valid = 1, ym_cache.month = j->month, ym_cache.n = j->n;
        memcpy(ym_cache.card, j->card, sizeof ym_cache.card);
    } else
        ym_cache.valid = 0,
        ym_cache.n = 0; /* no card, the kill switch, no memory: hidden; the next return to the front tries again */
    ym_release(j);
    if (ym.fg) ym_apply();
    return RET_OK;
}

static void ym_kick(void) {
    if (!ym.timer && ym.win && ym.fg && ym.on && (ym.job || ym_stale()))
        ym.timer = timer_add(ym_data_tick, (void *)0, YM_MS);
}

/* ---- touch: a swipe sideways moves the stack (the list keeps the drags up and down: it aborts ours), a tap brings a side postcard to the middle or plays the middle one */

static int ym_at(void *e, int *pt) {
    grid_ev_local(ym.sec, e, pt);
    return pt[1] >= YM_CARD_Y && pt[1] < YM_CARD_Y + YM_BMP_H;
}

/* The direction lock: once a swipe is sideways the list does not slide (yslidable off, and m1_lift_sv keeps it off through a layout: patch/scroll.c) until the release; on = 0 gives it back. */
static void ym_lock(int on) {
    if (on && !ym.lock && ym.sv) {
        ym.slide = widget_get_prop_int(ym.sv, "yslidable", 1);
        widget_set_prop_int(ym.sv, "yslidable", 0);
        m1_lift_sv = ym.sv;
        ym.lock = 1;
    } else if (!on && ym.lock) {
        ym.lock = 0;
        if (m1_lift_sv == ym.sv) m1_lift_sv = (void *)0;
        widget_set_prop_int(ym.sv, "yslidable", ym.slide);
    }
}

static int ym_on_down(void *ctx, void *e) {
    int pt[2];
    (void)ctx;
    ym.down = ym.drag = 0;
    if (!e || !ym.win || !ym.shown || !ym_at(e, pt)) return RET_OK;
    eb_cancel(); /* (no Left-edge Back from the stack) */
    ym.down = 1, ym.x0 = pt[0], ym.y0 = pt[1], ym.pos0 = ym.pos;
    ym.from = ym.to = ym.pos; /* a settle stops under the finger */
    m1_tap_at(&ym.tap, e);
    return RET_OK;
}

static int ym_on_move(void *ctx, void *e) {
    int pt[2], dx, dy, max = (ym_cache.n - 1) * YM_STEP;
    (void)ctx;
    if (!ym.down || !e) return RET_OK;
    grid_ev_local(ym.sec, e, pt);
    dx = pt[0] - ym.x0, dy = pt[1] - ym.y0;
    if (!ym.drag && (dx > YM_DRAG_PX || dx < -YM_DRAG_PX) && (dx < 0 ? -dx : dx) > (dy < 0 ? -dy : dy)) {
        ym.drag = 1;
        ym_lock(1); /* (this MOVE reaches the section before the list's own handler: the list never starts its drag) */
    }
    if (!ym.drag) return RET_OK;
    ym.pos = ym.pos0 - dx;
    if (ym.pos < 0) ym.pos /= 3; /* past the ends: a third of the finger */
    if (ym.pos > max) ym.pos = max + (ym.pos - max) / 3;
    widget_invalidate_force(ym.sec, (void *)0);
    return RET_OK;
}

static int ym_on_up(void *ctx, void *e) {
    int pt[2], was = ym.down, dragged = ym.drag, cur = ym_cur();
    (void)ctx;
    ym.down = ym.drag = 0;
    ym_lock(0);
    if (!was || !ym.win || !ym.shown) return RET_OK;
    if (dragged) {
        int moved = ym.pos - ym.pos0, at = ym.pos0 / YM_STEP;
        ym_go(moved > YM_SNAP_PX ? at + 1 : moved < -YM_SNAP_PX ? at - 1 : (ym.pos + YM_STEP / 2) / YM_STEP);
        return RET_OK;
    }
    if (!e || !m1_tap_near(&ym.tap, e)) {
        ym_go(cur);
        return RET_OK;
    }
    grid_ev_local(ym.sec, e, pt);
    if (pt[0] < YM_CX - YM_PAPER_W / 2)
        ym_go(cur - 1);
    else if (pt[0] >= YM_CX + YM_PAPER_W / 2)
        ym_go(cur + 1);
    else if (ym.pos == cur * YM_STEP) { /* the middle postcard, at rest: its album plays */
        const struct ym_card *c = &ym_cache.card[cur];
        pins_album_act(c->name, c->name[0] ? cc_key_of(c->sub, c->name) : 0, c->path[0] ? c->path : (const char *)0,
                       RMA_PLAY);
    } else
        ym_go(cur);
    return RET_OK;
}

static int ym_on_abort(void *ctx, void *e) {
    (void)ctx;
    (void)e;
    if (!ym.win) return RET_OK;
    if (ym.down) ym_go(ym_cur());
    ym.down = ym.drag = 0;
    ym_lock(0);
    return RET_OK;
}

/* ---- the window */

static void ym_stop(void) {
    ym_lock(0);
    m1_timer_stop(&ym.timer);
    ym_release(ym.job); /* a load still running is its worker's now */
    ym_free_all();
    memset(&ym, 0, sizeof ym); /* (the postcards' data stays for the next Home) */
}

static int ym_on_destroy(void *ctx, void *e) {
    (void)e;
    if (ctx == ym.win) ym_stop();
    return RET_OK;
}

static int ym_on_background(void *ctx, void *e) {
    (void)e;
    if (!ym.win || ctx != ym.win) return RET_OK;
    ym.fg = 0;
    ym.down = ym.drag = 0;
    ym_lock(0);
    return RET_OK;
}

static int ym_on_foreground(void *ctx, void *e) {
    (void)e;
    if (!ym.win || ctx != ym.win) return RET_OK;
    ym.fg = 1;
    ym.on = months_setting();
    ym_apply();
    ym_kick();
    return RET_OK;
}

/* The Home instance of the menu is up (patch/home.c): the section bound, the postcards kept from an earlier Home shown at once, a load from the timer when they are stale. A
 * widget or a registration missing: nothing is shown. */
void months_start(void *win) {
    if (!win) return;
    if (ym.win) ym_stop();
    ym.sec = widget_lookup(win, "pod_months", 1);
    ym.st_month = widget_lookup(win, "pod_ym_month", 1);
    ym.st_album = widget_lookup(win, "pod_ym_album", 1);
    ym.st_tag = widget_lookup(win, "pod_ym_tag", 1);
    ym.sv = widget_lookup(win, "pod_scrollview", 1); /* (none: no lock) */
    if (!ym.sec || !ym.st_month || !ym.st_album || !ym.st_tag) {
        memset(&ym, 0, sizeof ym);
        return;
    }
    ym.win = win, ym.fg = 1;
    if (!widget_on(win, EVT_DESTROY, ym_on_destroy, win) || !widget_on(win, EVT_WINDOW_TO_BG, ym_on_background, win) ||
        !widget_on(win, EVT_WINDOW_TO_FG, ym_on_foreground, win) ||
        !widget_on(ym.sec, EVT_BEFORE_PAINT, ym_on_paint, (void *)0) ||
        !widget_on(ym.sec, EVT_POINTER_DOWN, ym_on_down, (void *)0) ||
        !widget_on(ym.sec, EVT_POINTER_MOVE, ym_on_move, (void *)0) ||
        !widget_on(ym.sec, EVT_POINTER_UP, ym_on_up, (void *)0) ||
        !widget_on(ym.sec, EVT_POINTER_ABORT, ym_on_abort, (void *)0)) {
        ym_stop();
        return;
    }
    ym.on = months_setting();
    ym_apply();
    ym_kick();
}
