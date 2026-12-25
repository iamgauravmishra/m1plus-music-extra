/* Your Mixes on Home (docs/modules/mixrow.md): a row of mix cards under the heading "Your Mixes", made from the library on the player, no network: Forgotten Favorites (songs
 * played MX_FORGOT_PLAYS times or more that are not among the last MX_RECENT played), Never Played (songs in neither list), the top decade's songs and the top MX_GENRES genres' songs.
 * A tap on a card grows the Daily Mix page (patch/dailymix.c dailymix_open_mix) for that mix: its gradient as the art, its name and line, Play, Shuffle and the songs.
 *
 * Copyright (c) 2026 Xin. MIT licence (see LICENSE).
 *
 * The mixes. MX_FIRST_MS after Home opens, one read-only query a tick (MX_STEP_MS apart) through toolsQueryDbTable with our own row callback (the column values only; no stock list is
 * touched): songtable through the Library filter (patch/pcmodel.c pq_filter: no podcasts, no books), stock's oftenplay (Most Played; its `track` is the plays less one) and recentplay
 * (Recently Played). Each mix is up to MIX_SONGS songs at random, one row a file (a CUE image once); a podcast or a book path is dropped; fewer than MX_MIN songs: no card. Made once a
 * Home window (and again when it comes back on another day), kept in memory only: no card file.
 *
 * The section (tools/pod_ui.py mixrow(): pod_mixes, hidden and insensitive in the asset; Settings > Home Screen > Sections orders it and its switch MIXES_FILE hides it) shows once a mix
 * is made. A swipe sideways moves the row (the list's sliding is held, patch/scroll.c m1_lift_sv) and it eases to a card. No stock hook, no audio path of its own.
 */
#include "offsets.inc"
#include "stock.h"
#include "common.h"
#include "i18n.h"
#include "entries.h"
#include "home.h"
#include "grid.h"
#include "podcasts.h"
#include "scroll.h"
#include "palette.h"
#include "covercache.h"

typedef struct {
    char title[MX_NAME], line[MX_NAME];
    unsigned tone[3]; /* r | g << 8 | b << 16: the card's gradient (top left, bottom right) and the page's third tone */
    unsigned n;
    char *path[MIX_SONGS]; /* (heap) */
    void *bmp[2]; /* the card, normal and pressed (made on the first paint) */
} mx_mix_t;

/* The mixes' colours, in the order of the cards: Forgotten Favorites, Never Played, the decade, the genres. */
static const unsigned mx_tones[MX_MAX][3] = {{0x7a4fe0u, 0x9a3a6bu, 0x5a2a8au},
                                             {0xc49a2au, 0x7a4a1eu, 0xb06a3au},
                                             {0x2a8ae0u, 0x1e3c9au, 0x3a6ad0u},
                                             {0x8ac43au, 0x4a7a1eu, 0x9ab06au},
                                             {0xd05a8au, 0x7a2a5au, 0xb04a7au}};

static struct {
    void *win, *sec, *row, *sv, *st_title, *st_sub;
    unsigned timer, t0, day;
    int fg, on, shown, ph, made, press, down, drag, lock, slide, x0, y0, pos, pos0, from, to;
    int n; /* the cards */
    mx_mix_t m[MX_MAX]; /* the cards (while the mixes are made: the samples, one a slot MX_S_*) */
    char name[MX_GENRES][MX_NAME]; /* the top genres */
    int nname, decade;
    int making, last, got; /* the pass's last row id, the rows of its chunk */
    unsigned prev, rnd; /* the last row's path (its hash: a CUE image's tracks share it), the random state */
    unsigned seen[MX_MAX]; /* the songs offered to each sample */
    unsigned dec[20]; /* the songs of each decade, 1900 to 2090 */
    struct mx_genre *gen; /* (heap, the counting pass) */
    unsigned ngen;
    m1_tap_t tap;
} mx __attribute__((section(".scratch")));

int mixrow_setting(void) { return set_read(MIXES_FILE, '1') != '0'; }

int mixrow_toggle(void) {
    int next = !mixrow_setting();
    return home_write_atomic(MIXES_FILE, next ? "1\n" : "0\n") == 0 ? next : -1;
}

/* ---- the queries */

static void mx_put(char **o, const char *end, const char *s) {
    while (*s && *o < end) *(*o)++ = *s++;
}

static void mx_putd(char **o, const char *end, int v) {
    char b[12];
    unsigned n = 0, u = v < 0 ? 0u : (unsigned)v;
    do b[n++] = (char)('0' + u % 10), u /= 10;
    while (u);
    while (n && *o < end) *(*o)++ = b[--n];
}

/* A genre being counted (the counting pass): its tag as the first row had it, and its songs. */
/* The passes of the making (mx.ph) and the samples' slots in mx.m while it runs */
#define MX_P_FORGOT 0 /* oftenplay: Forgotten Favorites */
#define MX_P_COUNT 1 /* songtable: the songs of each decade and genre */
#define MX_P_SAMPLE 2 /* songtable: Never Played, the top decade, the top genres */
#define MX_S_FORGOT 0
#define MX_S_NEVER 1
#define MX_S_DECADE 2
#define MX_S_GENRE 3 /* and MX_S_GENRE + 1 */
#if MX_S_GENRE + MX_GENRES != MX_MAX
#error a slot a card
#endif

typedef struct mx_genre {
    char name[MX_NAME];
    unsigned n;
} mx_genre_t;

static unsigned mx_rand(void) { /* xorshift32 (seeded once a making) */
    unsigned x = mx.rnd ? mx.rnd : 0x9e3779b9u;
    x ^= x << 13, x ^= x >> 17, x ^= x << 5;
    return mx.rnd = x;
}

static int mx_same(const char *a, const char *b) { /* ASCII case folded, as COLLATE NOCASE */
    for (; *a && *b; ++a, ++b) {
        char x = *a >= 'A' && *a <= 'Z' ? *a + 32 : *a, y = *b >= 'A' && *b <= 'Z' ? *b + 32 : *b;
        if (x != y) return 0;
    }
    return *a == *b;
}

static void mx_free(mx_mix_t *m) {
    unsigned i;
    for (i = 0; i < m->n; ++i) free(m->path[i]);
    if (m->bmp[0]) bitmap_destroy(m->bmp[0]);
    if (m->bmp[1]) bitmap_destroy(m->bmp[1]);
    memset(m, 0, sizeof *m);
}

static void mx_free_all(void) {
    int i;
    for (i = 0; i < MX_MAX; ++i) mx_free(&mx.m[i]);
    free(mx.gen);
    mx.gen = (mx_genre_t *)0, mx.ngen = 0;
    mx.n = 0;
}

/* The song at p into slot s's sample: the k-th song that fits the mix replaces a kept one at random with chance MIX_SONGS / k (a reservoir), so every song is as likely. */
static void mx_offer(int s, const char *p) {
    mx_mix_t *m = &mx.m[s];
    unsigned j;
    ++mx.seen[s];
    if (m->n < MIX_SONGS) {
        if ((m->path[m->n] = strdup(p))) ++m->n;
        return;
    }
    if ((j = mx_rand() % mx.seen[s]) >= MIX_SONGS) return;
    free(m->path[j]);
    if (!(m->path[j] = strdup(p))) m->path[j] = m->path[--m->n];
}

/* A row's path, the id read and the row counted: 0 when it is not a song of a mix (none, a podcast or a book, the file of the row before: a CUE image once). */
static const char *mx_row(int argc, char **argv) {
    const char *p = argc > 1 && argv ? argv[1] : (const char *)0;
    unsigned h;
    if (argc > 0 && argv && argv[0]) mx.last = atoi(argv[0]);
    ++mx.got;
    if (!p || *p != '/' || pc_spoken_path(p)) return (const char *)0;
    h = cc_fnv(FNV_SEED, p);
    if (h == mx.prev) return (const char *)0;
    mx.prev = h;
    return p;
}

/* The Forgotten Favorites pass: id, fileurl. */
static int mx_forgot_row(void *arg, int argc, char **argv, char **names) {
    const char *p = mx_row(argc, argv);
    (void)arg, (void)names;
    if (p) mx_offer(MX_S_FORGOT, p);
    return 0;
}

/* The counting pass: id, decade, style. */
static int mx_count_row(void *arg, int argc, char **argv, char **names) {
    const char *st = argc > 2 && argv ? argv[2] : (const char *)0;
    int d = argc > 1 && argv && argv[1] ? atoi(argv[1]) : 0;
    unsigned i, n;
    (void)arg, (void)names;
    if (argc > 0 && argv && argv[0]) mx.last = atoi(argv[0]);
    ++mx.got;
    if (d >= 1900 && d <= 2090) ++mx.dec[(d - 1900) / 10];
    if (!st || !*st || (n = strlen(st)) >= MX_NAME || !mx.gen) return 0;
    for (i = 0; i < mx.ngen; ++i)
        if (mx_same(mx.gen[i].name, st)) {
            ++mx.gen[i].n;
            return 0;
        }
    if (mx.ngen < MX_GTAB) memcpy(mx.gen[mx.ngen].name, st, n + 1), mx.gen[mx.ngen++].n = 1;
    return 0;
}

/* The sampling pass: id, fileurl, decade, style, in neither play list. */
static int mx_sample_row(void *arg, int argc, char **argv, char **names) {
    const char *p = mx_row(argc, argv), *st = argc > 3 && argv[3] ? argv[3] : "";
    int k;
    (void)arg, (void)names;
    if (!p) return 0;
    if (argc > 4 && argv[4] && atoi(argv[4])) mx_offer(MX_S_NEVER, p);
    if (mx.decade && argc > 2 && argv[2] && atoi(argv[2]) == mx.decade) mx_offer(MX_S_DECADE, p);
    for (k = 0; k < mx.nname; ++k)
        if (mx_same(mx.name[k], st)) mx_offer(MX_S_GENRE + k, p);
    return 0;
}

/* The counts' top decade and top MX_GENRES genres (the first counted wins a tie); the table is let go. */
static void mx_tops(void) {
    unsigned i, best = 0, k;
    mx.decade = 0, mx.nname = 0;
    for (i = 0; i < 20; ++i)
        if (mx.dec[i] > best) best = mx.dec[i], mx.decade = 1900 + 10 * (int)i;
    for (k = 0; k < MX_GENRES && mx.gen; ++k) {
        int at = -1;
        for (i = 0, best = 0; i < mx.ngen; ++i)
            if (mx.gen[i].n > best) best = mx.gen[i].n, at = (int)i;
        if (at < 0) break;
        memcpy(mx.name[mx.nname++], mx.gen[at].name, MX_NAME);
        mx.gen[at].n = 0;
    }
    free(mx.gen);
    mx.gen = (mx_genre_t *)0, mx.ngen = 0;
}

/* The samples into the cards, in slot order: a mix of fewer than MX_MIN songs is dropped, the others shuffled, named and coloured by their place. */
static void mx_cards(void) {
    int s;
    mx.n = 0;
    for (s = 0; s < MX_MAX; ++s) {
        mx_mix_t *m = &mx.m[s];
        unsigned i;
        if (m->n < MX_MIN) {
            mx_free(m);
            continue;
        }
        for (i = m->n - 1; i > 0; --i) {
            unsigned j = mx_rand() % (i + 1);
            char *t = m->path[i];
            m->path[i] = m->path[j], m->path[j] = t;
        }
        if (s == MX_S_FORGOT)
            snprintf(m->title, sizeof m->title, "%s", TR("Forgotten Favorites")),
                snprintf(m->line, sizeof m->line, "%s", TR("Not heard lately"));
        else if (s == MX_S_NEVER)
            snprintf(m->title, sizeof m->title, "%s", TR("Never Played")),
                snprintf(m->line, sizeof m->line, "%s", TR("Still unheard"));
        else if (s == MX_S_DECADE)
            snprintf(m->title, sizeof m->title, "%us", (unsigned)mx.decade),
                snprintf(m->line, sizeof m->line, "%s", TR("Your decade mix"));
        else
            snprintf(m->title, sizeof m->title, "%s", mx.name[s - MX_S_GENRE]),
                snprintf(m->line, sizeof m->line, "%s", TR("Your genre mix"));
        m->tone[0] = mx_tones[mx.n][0], m->tone[1] = mx_tones[mx.n][1], m->tone[2] = mx_tones[mx.n][2];
        if (s != mx.n) {
            mx.m[mx.n] = *m;
            memset(m, 0, sizeof *m);
        }
        ++mx.n;
    }
}

/* One step of the making: the next MX_CHUNK rows (by id) of the pass mx.ph through toolsQueryDbTable; a chunk of fewer rows, or a failed query, ends the pass. 0 once the cards are made. */
static int mx_step(void) {
    char sql[MX_SQL], *o = sql, *end = sql + sizeof sql - 1;
    int (*row)(void *, int, char **, char **);
    if (mx.ph == MX_P_FORGOT) {
        mx_put(&o, end, "select id,fileurl from oftenplay where id>");
        mx_putd(&o, end, mx.last);
        mx_put(&o, end, " and (ifnull(track,0)+0)>=");
        mx_putd(&o, end, MX_FORGOT_PLAYS - 1);
        mx_put(&o, end,
               " and ifnull(fileurl,'') like '/%' and fileurl not in (select fileurl from recentplay where fileurl is "
               "not null order by id desc limit ");
        mx_putd(&o, end, MX_RECENT);
        mx_put(&o, end, ")");
        row = mx_forgot_row;
    } else if (mx.ph == MX_P_COUNT) {
        if (!mx.gen && !(mx.gen = (mx_genre_t *)calloc(MX_GTAB, sizeof *mx.gen)))
            return mx.ph = MX_P_SAMPLE, 1; /* (no memory: no decade or genre cards) */
        mx_put(&o, end, "select id,(ifnull(year,0)+0)/10*10,style from songtable where id>");
        mx_putd(&o, end, mx.last);
        mx_put(&o, end, " and fileurl like '/%'");
        row = mx_count_row;
    } else if (mx.ph == MX_P_SAMPLE) {
        mx_put(&o, end,
               "select id,fileurl,(ifnull(year,0)+0)/10*10,style,fileurl not in (select fileurl from oftenplay where "
               "fileurl is not null) and fileurl not in (select fileurl from recentplay where fileurl is not null) "
               "from songtable where id>");
        mx_putd(&o, end, mx.last);
        mx_put(&o, end, " and fileurl like '/%'");
        row = mx_sample_row;
    } else {
        mx_cards();
        return 0;
    }
    mx_put(&o, end, " order by id limit ");
    mx_putd(&o, end, MX_CHUNK);
    *o = 0;
    mx.got = 0;
    if (o >= end || toolsQueryDbTable(STOCK_DB_PATH, sql, (void *)row, 0) < 0 || mx.got < MX_CHUNK) {
        if (mx.ph == MX_P_COUNT) mx_tops();
        ++mx.ph, mx.last = 0, mx.prev = 0;
    }
    return 1;
}

/* ---- the row */

static unsigned mx_lerp(unsigned a, unsigned b, unsigned t) { /* t of 256 */
    unsigned i, out = 0;
    for (i = 0; i < 3; ++i) {
        unsigned x = a >> (8 * i) & 255, y = b >> (8 * i) & 255;
        out |= ((x * (256 - t) + y * t) >> 8) << (8 * i);
    }
    return out;
}

/* The card bitmap (MX_W x MX_H): the mix's two tones corner to corner with a darker foot behind the text (Light Mode: paled, the text is dark there), BHC_R corners in the alpha;
 * pressed: MX_PRESS of 256 towards black. */
static void *mx_bake(const mx_mix_t *m, int down) {
    void *b = bitmap_create_ex(MX_W, MX_H, MX_W * 4, BITMAP_RGBA8888);
    unsigned *px, light = pal_light();
    int x, y;
    if (!b) return b;
    px = (unsigned *)bitmap_lock_buffer_for_write(b);
    if (!px || bitmap_get_line_length(b) != (unsigned)(MX_W * 4)) {
        if (px) bitmap_unlock_buffer(b);
        bitmap_destroy(b);
        return (void *)0;
    }
    for (y = 0; y < MX_H; ++y)
        for (x = 0; x < MX_W; ++x) {
            double a = 1;
            unsigned c = mx_lerp(m->tone[0], m->tone[1], (unsigned)((x + y) * 256 / (MX_W + MX_H))), r, g, bl;
            int foot = y > MX_H / 2 ? (y - MX_H / 2) * 112 / (MX_H / 2) : 0;
            if (light)
                c = mx_lerp(c, 0xffffffu, 168);
            else
                c = mx_lerp(c, 0, (unsigned)foot);
            if (down) c = mx_lerp(c, 0, MX_PRESS);
            if ((x < BHC_R || x >= MX_W - BHC_R) && (y < BHC_R || y >= MX_H - BHC_R)) {
                double cx = x + 0.5 - (x < BHC_R ? BHC_R : MX_W - BHC_R),
                       cy = y + 0.5 - (y < BHC_R ? BHC_R : MX_H - BHC_R),
                       d = BHC_R - __builtin_sqrt(cx * cx + cy * cy) + 0.5;
                a = d < 0 ? 0 : d > 1 ? 1 : d;
            }
            r = c & 255, g = c >> 8 & 255, bl = c >> 16 & 255;
            px[y * MX_W + x] = (unsigned)(a * 255 + 0.5) << 24 | bl << 16 | g << 8 | r;
        }
    bitmap_unlock_buffer(b);
    return b;
}

static void mx_draw(void *canvas, unsigned *t, int x, int y, int w, int h) {
    unsigned n = ip_fit(canvas, t, w);
    int rect[4];
    rect[0] = x, rect[1] = y, rect[2] = w, rect[3] = h;
    if (n) canvas_draw_text_in_rect(canvas, t, n, rect);
}

/* A text at y, cut with an ellipsis to w; one that does not fit breaks at its last space that leaves a first line that fits, and the rest (cut) is a second line: up = 1 (the name)
 * the first line h higher, so the name ends where a name of one line is; up = 0 (its line) the second h lower. */
static void mx_text(void *canvas, void *st, const char *utf8, int x, int y, int w, int h, int up) {
    unsigned t[MX_NAME + 8], n = 0, k;
    t[0] = 0;
    tk_utf8_to_utf16_ex(utf8, strlen(utf8), t, sizeof t / sizeof *t);
    while (t[n]) ++n;
    widget_prepare_text_style(st, canvas);
    if (n && canvas_measure_text(canvas, t, n) > (float)w)
        for (k = n - 1; k > 0; --k)
            if (t[k] == ' ' && canvas_measure_text(canvas, t, k) <= (float)w) {
                t[k] = 0;
                mx_draw(canvas, t, x, up ? y - h : y, w, h);
                mx_draw(canvas, t + k + 1, x, up ? y : y + h, w, h);
                return;
            }
    mx_draw(canvas, t, x, y, w, h);
}

static int mx_max_pos(void) {
    int m = MX_X + (mx.n - 1) * MX_STEP + MX_W + MX_X - SH_W;
    return m > 0 ? m : 0;
}

static int mx_on_paint(void *ctx, void *e) {
    void *canvas = e ? *(void **)((char *)e + EVENT_PAINT_CANVAS) : (void *)0;
    int i, src[4], dst[4];
    (void)ctx;
    if (!canvas || !mx.win || !mx.shown) return RET_OK;
    for (i = 0; i < mx.n; ++i) {
        mx_mix_t *m = &mx.m[i];
        int x = MX_X + i * MX_STEP - mx.pos, d = mx.press == i;
        if (x + MX_W <= 0 || x >= SH_W) continue;
        if (!m->bmp[d]) m->bmp[d] = mx_bake(m, d);
        if (m->bmp[d]) {
            src[0] = src[1] = 0, src[2] = MX_W, src[3] = MX_H;
            dst[0] = x, dst[1] = 0, dst[2] = MX_W, dst[3] = MX_H;
            canvas_draw_image(canvas, m->bmp[d], src, dst);
        }
        mx_text(canvas, mx.st_title, m->title, x + MX_TEXT_X, MX_TITLE_Y, MX_TEXT_W, MX_TITLE_H, 1);
        mx_text(canvas, mx.st_sub, m->line, x + MX_TEXT_X, MX_SUB_Y, MX_TEXT_W, MX_SUB_H, 0);
    }
    return RET_OK;
}

/* The section as the switch and the mixes say: shown with a mix, else hidden and insensitive (menu_mixes). */
static void mx_apply(void) {
    int want = mx.on && mx.n > 0 && !home_off();
    if (want != mx.shown) menu_mixes(mx.win, want);
    mx.shown = want;
    if (want) widget_invalidate_force(mx.row, (void *)0);
}

static void mx_kick(unsigned ms);

static unsigned mx_ease(unsigned dt, unsigned len) {
    unsigned left;
    if (dt >= len) return 256;
    left = (len - dt) * 256 / len;
    return 256 - left * left / 256 * left / 256;
}

/* One tick: a query of the mixes (none while a finger is down), the settle's frame. */
__attribute__((noinline)) int mx_tick(const void *timer) {
    int more = 0;
    (void)timer;
    mx.timer = 0;
    if (!mx.win || !mx.fg || !mx.on || home_off()) return RET_REMOVE;
    if (mx.from != mx.to && !mx.drag) {
        unsigned dt = time_now_ms() - mx.t0, e = mx_ease(dt, MX_SETTLE_MS);
        mx.pos = mx.from + (mx.to - mx.from) * (int)e / 256;
        if (e >= 256 || dt >= 4 * MX_SETTLE_MS) mx.pos = mx.from = mx.to;
        widget_invalidate_force(mx.row, (void *)0);
        if (mx.from != mx.to) {
            mx_kick(MX_TICK_MS);
            return RET_REMOVE;
        }
    }
    if (!mx.made && !mx.down && !grid_moving(mx.sv)) { /* (a step waits while the list moves) */
        if (!mx.making) { /* a making starts: the cards go */
            mx.making = 1, mx.ph = 0, mx.last = 0, mx.prev = 0;
            mx_free_all(), mx.pos = mx.from = mx.to = 0;
            memset(mx.seen, 0, sizeof mx.seen), memset(mx.dec, 0, sizeof mx.dec);
            mx.rnd = (unsigned)time_now_ms() ^ (unsigned)time((long *)0) * 2654435761u;
        }
        more = mx_step();
        if (!more) mx.made = 1, mx.making = 0;
        mx_apply();
        if (more) mx_kick(MX_STEP_MS);
        return RET_REMOVE;
    }
    if (!mx.made || mx.down) mx_kick(MX_STEP_MS);
    return RET_REMOVE;
}

static void mx_kick(unsigned ms) {
    if (!mx.timer && mx.win && mx.fg && mx.on) mx.timer = timer_add(mx_tick, (void *)0, ms);
}

static void mx_go(int i) {
    int max = mx_max_pos(), to;
    if (i < 0) i = 0;
    if (i > mx.n - 1) i = mx.n - 1;
    to = i * MX_STEP;
    mx.from = mx.pos, mx.to = to > max ? max : to, mx.t0 = time_now_ms();
    mx_kick(MX_TICK_MS);
}

/* A tap: the mix's page, grown from its card. */
static void mx_open(int i) {
    const mx_mix_t *m = &mx.m[i];
    int rect[4];
    rect[0] = MX_X + i * MX_STEP - mx.pos, rect[1] = 0, rect[2] = MX_W, rect[3] = MX_H;
    dailymix_open_mix(mx.row, rect, m->title, m->line, m->tone, 3, cc_fnv(FNV_SEED, m->title),
                      (const char *const *)m->path, m->n);
}

/* ---- touch */

static int mx_card_at(int x) {
    int off = x + mx.pos - MX_X, i = off / MX_STEP;
    if (off < 0 || i >= mx.n || off - i * MX_STEP >= MX_W) return -1;
    return i;
}

static void mx_lock(int on) {
    if (on && !mx.lock && mx.sv) {
        mx.slide = widget_get_prop_int(mx.sv, "yslidable", 1);
        widget_set_prop_int(mx.sv, "yslidable", 0);
        m1_lift_sv = mx.sv;
        mx.lock = 1;
    } else if (!on && mx.lock) {
        mx.lock = 0;
        if (m1_lift_sv == mx.sv) m1_lift_sv = (void *)0;
        widget_set_prop_int(mx.sv, "yslidable", mx.slide);
    }
}

static void mx_pressed(int i) {
    if (mx.press == i) return;
    mx.press = i;
    widget_invalidate_force(mx.row, (void *)0);
}

static int mx_on_down(void *ctx, void *e) {
    int pt[2];
    (void)ctx;
    mx.down = mx.drag = 0;
    if (!e || !mx.win || !mx.shown) return RET_OK;
    grid_ev_local(mx.row, e, pt);
    eb_cancel(); /* (no Left-edge Back from the row) */
    mx.down = 1, mx.x0 = pt[0], mx.y0 = pt[1], mx.pos0 = mx.pos;
    mx.from = mx.to = mx.pos; /* a settle stops under the finger */
    m1_tap_at(&mx.tap, e);
    mx_pressed(mx_card_at(pt[0]));
    return RET_OK;
}

static int mx_on_move(void *ctx, void *e) {
    int pt[2], dx, dy, max = mx_max_pos();
    (void)ctx;
    if (!mx.down || !e) return RET_OK;
    grid_ev_local(mx.row, e, pt);
    dx = pt[0] - mx.x0, dy = pt[1] - mx.y0;
    if (!mx.drag && max > 0 && (dx > MX_DRAG_PX || dx < -MX_DRAG_PX) && (dx < 0 ? -dx : dx) > (dy < 0 ? -dy : dy)) {
        mx.drag = 1;
        mx_lock(1);
        mx_pressed(-1);
    }
    if (!mx.drag) return RET_OK;
    mx.pos = mx.pos0 - dx;
    if (mx.pos < 0) mx.pos /= 3; /* past the ends: a third of the finger */
    if (mx.pos > max) mx.pos = max + (mx.pos - max) / 3;
    widget_invalidate_force(mx.row, (void *)0);
    return RET_OK;
}

static int mx_nearest(void) { return (mx.pos + MX_STEP / 2) / MX_STEP; }

static int mx_on_up(void *ctx, void *e) {
    int was = mx.down, dragged = mx.drag, i = mx.press;
    (void)ctx;
    mx.down = mx.drag = 0;
    mx_lock(0);
    mx_pressed(-1);
    if (!was || !mx.win || !mx.shown) return RET_OK;
    if (dragged) {
        int moved = mx.pos - mx.pos0, at = (mx.pos0 + MX_STEP / 2) / MX_STEP;
        mx_go(moved > MX_SNAP_PX ? at + 1 : moved < -MX_SNAP_PX ? at - 1 : mx_nearest());
        return RET_OK;
    }
    if (i >= 0 && e && m1_tap_near(&mx.tap, e)) mx_open(i);
    return RET_OK;
}

static int mx_on_abort(void *ctx, void *e) {
    (void)ctx;
    (void)e;
    if (!mx.win) return RET_OK;
    if (mx.drag) mx_go(mx_nearest());
    mx.down = mx.drag = 0;
    mx_lock(0);
    mx_pressed(-1);
    return RET_OK;
}

/* ---- the window */

static void mx_stop(void) {
    mx_lock(0);
    m1_timer_stop(&mx.timer);
    mx_free_all();
    memset(&mx, 0, sizeof mx);
    mx.press = -1;
}

static int mx_on_destroy(void *ctx, void *e) {
    (void)e;
    if (ctx == mx.win) mx_stop();
    return RET_OK;
}

static int mx_on_background(void *ctx, void *e) {
    (void)e;
    if (!mx.win || ctx != mx.win) return RET_OK;
    mx.fg = 0;
    if (mx.drag)
        mx_go(
            mx_nearest()); /* a swipe or a settle cut off: the row is at its card when Home is back (no tick runs in the back) */
    if (mx.from != mx.to) mx.pos = mx.from = mx.to;
    mx.down = mx.drag = 0;
    mx_lock(0);
    mx_pressed(-1);
    return RET_OK;
}

/* Back in front: on another day (a clock that is not set stays on its day) the mixes are made again; a switch turned on makes them if they were never made. */
static int mx_on_foreground(void *ctx, void *e) {
    unsigned day = (unsigned)time((long *)0) / 86400u;
    (void)e;
    if (!mx.win || ctx != mx.win) return RET_OK;
    mx.fg = 1;
    mx.on = mixrow_setting();
    if (mx.made && day != mx.day) mx.made = 0, mx.ph = 0, mx.day = day;
    mx_apply();
    if (!mx.made) mx_kick(MX_STEP_MS);
    return RET_OK;
}

/* The Home instance of the menu is up (patch/home.c): the section bound, the mixes made on the timer. Any widget or registration missing: no row. */
void mixrow_start(void *win) {
    if (!win) return;
    if (mx.win) mx_stop();
    mx.press = -1;
    mx.sec = widget_lookup(win, "pod_mixes", 1);
    mx.row = widget_lookup(win, "pod_mx_row", 1);
    mx.st_title = widget_lookup(win, "pod_mx_title", 1);
    mx.st_sub = widget_lookup(win, "pod_mx_sub", 1);
    mx.sv = widget_lookup(win, "pod_scrollview", 1); /* (none: no lock) */
    if (!mx.sec || !mx.row || !mx.st_title || !mx.st_sub) {
        memset(&mx, 0, sizeof mx);
        mx.press = -1;
        return;
    }
    mx.win = win, mx.fg = 1, mx.day = (unsigned)time((long *)0) / 86400u;
    if (!widget_on(win, EVT_DESTROY, mx_on_destroy, win) || !widget_on(win, EVT_WINDOW_TO_BG, mx_on_background, win) ||
        !widget_on(win, EVT_WINDOW_TO_FG, mx_on_foreground, win) ||
        !widget_on(mx.row, EVT_AFTER_PAINT, mx_on_paint, (void *)0) ||
        !widget_on(mx.row, EVT_POINTER_DOWN, mx_on_down, (void *)0) ||
        !widget_on(mx.row, EVT_POINTER_MOVE, mx_on_move, (void *)0) ||
        !widget_on(mx.row, EVT_POINTER_UP, mx_on_up, (void *)0) ||
        !widget_on(mx.row, EVT_POINTER_ABORT, mx_on_abort, (void *)0)) {
        mx_stop();
        return;
    }
    mx.on = mixrow_setting();
    mx_apply();
    mx_kick(MX_FIRST_MS);
}
