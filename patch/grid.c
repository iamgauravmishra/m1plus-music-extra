/* The album grid shared by the Albums page and the Recently Played shelf (patch/grid.h has the design).
 *
 * Copyright (c) 2026 Xin. MIT licence (see LICENSE).
 * Moved from patch/albums.c (the Albums grid's tiles, loader, paint and hit test) with one addition: the corner radius.
 */
#include "offsets.inc"
#include "stock.h"
#include "covercache.h"
#include "common.h"
#include "grid.h"
#include "azlist.h"
#include "pcwrap.h"
#include "palette.h"
#include "i18n.h"
#include "home.h"
#include "entries.h"

void grid_shape(grid_t *g, int side, int round, int blend) {
    if (round > GRID_MAX_ROUND) round = GRID_MAX_ROUND;
    if (round < 0) round = 0;
    g->side = side, g->round = round, g->blend = blend;
    if (round) m1_corner_fill(g->corner, (unsigned)round);
}

/* The cell geometry of `cols` a row (2: GRID_*; 3, 4: the wall); the covers' shape is grid_shape's. */
static void grid_geo(grid_t *g, int cols) {
    if (cols == 3 || cols == 4) {
        int gap = GRID_WALL_GAP(cols), side = GRID_WALL_SIDE(cols);
        g->cols = cols, g->colp = side + gap, g->rgap = gap, g->cell_h = side, g->pitch = side + gap, g->text = 0;
        g->margin = (GRID_LIST_W - cols * side - (cols - 1) * gap) / 2;
    } else {
        g->cols = GRID_COLS, g->colp = GRID_COL_PITCH, g->margin = GRID_MARGIN, g->rgap = GRID_ROW_GAP;
        g->cell_h = GRID_CELL_H, g->pitch = GRID_PITCH, g->text = 1;
    }
}

void grid_wall(grid_t *g, int cols) {
    grid_geo(g, cols);
    grid_shape(g, g->text ? GRID_COVER : GRID_WALL_SIDE(cols), g->text ? GRID_R : GRID_WALL_R, 0);
}

int grid_init(grid_t *g, void *win, int n, int side, int round) {
    memset(g, 0, sizeof *g);
    g->win = win, g->n = n;
    grid_geo(g, 2);
    grid_shape(g, side, round, 0);
    g->tiles = calloc((unsigned)n, sizeof(grid_tile_t));
    return g->tiles != (grid_tile_t *)0;
}

void grid_free_art(grid_tile_t *t) {
    if (t->bmp) bitmap_destroy(t->bmp);
    t->bmp = (void *)0;
    t->nm = 0;
}

void grid_drop(grid_t *g) {
    int i;
    for (i = 0; g->tiles && i < g->n; ++i) grid_free_art(&g->tiles[i]);
    if (g->tiles) memset(g->tiles, 0, (unsigned)g->n * sizeof(grid_tile_t));
    if (g->placeholder) bitmap_destroy(g->placeholder);
    g->placeholder = (void *)0;
}

void grid_free(grid_t *g) {
    int i;
    if (g->fade) timer_remove(g->fade);
    g->fade = 0;
    grid_drop(g);
    for (i = 0; i < M1_SPIN_FRAMES; ++i)
        if (g->spin[i]) bitmap_destroy(g->spin[i]);
    memset(g->spin, 0, sizeof g->spin);
    if (g->chev) bitmap_destroy(g->chev);
    g->chev = (void *)0;
    free(g->tiles);
    g->tiles = (grid_tile_t *)0;
}

/* A side x side RGBA bitmap, its pixels locked in *px for the caller to fill (then bitmap_unlock_buffer), flagged opaque (a plain blit: the
 * rounded corners are blended into black in the pixels, grid_round) unless the corners are cut in the alpha (g->blend); NULL if it cannot be made. */
static void *grid_bitmap(grid_t *g, unsigned **px) {
    void *b = bitmap_create_ex(g->side, g->side, g->side * 4, BITMAP_RGBA8888);
    unsigned *d = b ? (unsigned *)bitmap_lock_buffer_for_write(b) : (unsigned *)0;
    if (b && (!d || bitmap_get_line_length(b) != (unsigned)g->side * 4)) {
        if (d) bitmap_unlock_buffer(b);
        bitmap_destroy(b);
        return (void *)0;
    }
    if (b && !(g->blend && g->round)) *(unsigned short *)((char *)b + BITMAP_FLAGS) |= 1; /* OPAQUE: every pixel is */
    *px = d;
    return b;
}

/* The four corners blended into black, the colour both grids lie on (the Albums view, the menu's list): each channel keeps 255 less the
 * coverage outside the arc, alpha stays 255. Done once per tile, so a frame blits opaque tiles and blends nothing. Pixels the arc leaves
 * whole are skipped; v * a / 255 is (t + 1 + (t >> 8)) >> 8 with t = v * a, exact for every t up to 255 * 255 (no division).
 * In Light Mode black is paper: grid_corners_to then adds the paper's share outside the arc (grid_under). */
#define GRID_DIV255(t) (((t) + 1 + ((t) >> 8)) >> 8)

unsigned grid_under(void) { return pal_light() ? pal_map(0xff000000u) & 0xffffffu : 0; }

void grid_corners_to(unsigned *px, int w, int h, const unsigned char *tab, int r, unsigned from, unsigned to) {
    int k, x, y, c;
    if (from == to || r <= 0 || w < 2 * r || h < 2 * r) return;
    for (k = 0; k < 4; ++k)
        for (y = 0; y < r; ++y)
            for (x = 0; x < r; ++x) {
                unsigned *p = px + (k & 2 ? h - 1 - y : y) * w + (k & 1 ? w - 1 - x : x), o = tab[y * r + x], v = *p;
                if (!o) continue;
                for (
                    c = 0; c < 24;
                    c +=
                    8) /* q - from's share + to's share: exact both ways (the same rounding), so any number of changes leaves no drift */
                    v = (v & ~(255u << c)) |
                        ((v >> c & 255) - GRID_DIV255((from >> c & 255) * o) + GRID_DIV255((to >> c & 255) * o)) << c;
                *p = v;
            }
}

void grid_corners_sync(void *bmp, int w, int h, const unsigned char *tab, int r) {
    unsigned *px;
    if (!bmp || r <= 0 || tab[0] != 255)
        return; /* (pixel 0, 0 must lie wholly outside the arc, r >= 4: it then holds the colour the corners were blended into) */
    px = (unsigned *)bitmap_lock_buffer_for_write(bmp);
    if (!px) return;
    if (bitmap_get_line_length(bmp) == (unsigned)w * 4)
        grid_corners_to(px, w, h, tab, r, px[0] & 0xffffffu, grid_under());
    bitmap_unlock_buffer(bmp);
}

/* The opaque tiles' corners (and the placeholder's) moved to what black is now, once per change of it: paint only changes pixels in place. */
static void grid_sync(grid_t *g) {
    unsigned u = grid_under();
    int i;
    if (g->blend || !g->round || g->seen == u) return;
    g->seen = u;
    for (i = 0; g->tiles && i < g->n; ++i)
        if (g->tiles[i].art == 1) grid_corners_sync(g->tiles[i].bmp, g->side, g->side, g->corner, g->round);
    grid_corners_sync(g->placeholder, g->side, g->side, g->corner, g->round);
}
static void grid_round(grid_t *g, unsigned *px) {
    unsigned k, x, y, r = (unsigned)g->round, s = (unsigned)g->side;
    m1_cover_edge(px, s, r); /* every cover's faint inside edge, once, before the corners are cut */
    for (k = 0; r && k < 4; ++k)
        for (y = 0; y < r; ++y)
            for (x = 0; x < r; ++x) {
                unsigned *p = px + (k & 2 ? s - 1 - y : y) * s + (k & 1 ? s - 1 - x : x),
                         a = 255u - g->corner[y * r + x];
                if (a == 255) continue;
                if (g->blend)
                    *p = (*p & 0xffffff) | a << 24; /* cut in the alpha: whatever lies behind shows */
                else
                    *p = 0xff000000u | GRID_DIV255((*p & 255) * a) | GRID_DIV255((*p >> 8 & 255) * a) << 8 |
                         GRID_DIV255((*p >> 16 & 255) * a) << 16;
            }
    if (!g->blend) grid_corners_to(px, (int)s, (int)s, g->corner, (int)r, 0, grid_under());
}

void grid_placeholder(grid_t *g) {
    unsigned *px;
    int i;
    g->placeholder = grid_bitmap(g, &px);
    if (!g->placeholder) return;
    for (i = 0; i < g->side * g->side; ++i) px[i] = GRID_GREY;
    cc_decode(g->win, GRID_PLACEHOLDER, 0, (unsigned)g->side, 1, px);
    grid_round(g, px);
    bitmap_unlock_buffer(g->placeholder);
}

static int grid_width(void *canvas, const unsigned *s, unsigned n) {
    float w = canvas_measure_text(canvas, s, n);
    return (int)(w + 0.999f);
}

/* The wide string s (NUL-terminated), cut with an ellipsis to maxw px: the longest prefix whose width with the ellipsis fits (the widths
 * grow with the prefix, so a binary search). The canvas has the text's style. Its length. */
static int grid_fit(void *canvas, unsigned *s, int maxw) {
    unsigned len = 0, lo, hi;
    while (s[len]) len++;
    if (len && grid_width(canvas, s, len) > maxw) {
        lo = 0, hi = len - 1; /* the prefix kept; the last char never fits with the ellipsis after it */
        while (lo < hi) {
            unsigned mid = (lo + hi + 1) / 2, keep = s[mid];
            s[mid] = ELLIPSIS;
            if (grid_width(canvas, s, mid + 1) <= maxw)
                lo = mid;
            else
                hi = mid - 1;
            s[mid] = keep;
        }
        while (lo && M1_CUT_TAIL(s[lo - 1])) --lo;
        s[lo] = ELLIPSIS;
        s[lo + 1] = 0;
        len = lo + 1;
    }
    return (int)len;
}

static void grid_wide(unsigned *dst, const char *s) {
    unsigned n = 0;
    while (s[n] && n < 255) n++;
    tk_utf8_to_utf16_ex(s, n, dst, GRID_TEXT);
}

grid_tile_t *grid_find(grid_t *g, int a) {
    int i;
    for (i = 0; i < g->n; ++i)
        if (g->tiles[i].album == a + 1) return &g->tiles[i];
    return (grid_tile_t *)0;
}

void grid_dir(int off, int *seen, int *dir) {
    if (off != *seen) *dir = off > *seen ? 1 : -1;
    *seen = off;
}

int grid_moving(void *sv) {
    void *wa;
    if (!sv) return 0;
    if (m1_sliding())
        return 1; /* a window slides, fades or drops: a decode now would cost it frames (the loaders look again next tick) */
    if (*(unsigned char *)((char *)sv + SC_PRESSED) && *(unsigned char *)((char *)sv + SC_DRAGGED)) return 1;
    if (m1_glide_fast(sv)) return 1; /* (a glide: until it is slow enough for a decode, patch/scroll.c) */
    wa = *(void **)((char *)sv + SC_WA);
    return wa && *(int *)((char *)wa + SC_AN_STATE) == SC_AN_RUNNING && *(void **)((char *)wa + SC_AN_WIDGET) == sv;
}

grid_tile_t *grid_tile(grid_t *g, int a, int lo, int hi, int *fresh) {
    grid_tile_t *t = g->tiles, *victim = (grid_tile_t *)0, *any = g->tiles;
    int i;
    *fresh = 0;
    for (i = 0; i < g->n; ++i, ++t) {
        if (t->album == a + 1) {
            t->stamp = ++g->clock;
            return t;
        }
        if (!t->album) {
            if (!victim || victim->album) victim = t;
        } else {
            if (t->stamp < any->stamp || !any->album) any = t;
            if ((t->album - 1 < lo || t->album - 1 > hi) && (!victim || (victim->album && t->stamp < victim->stamp)))
                victim = t;
        }
    }
    t = victim ? victim : any;
    grid_free_art(t);
    memset(t, 0, sizeof *t);
    t->album = a + 1;
    t->stamp = ++g->clock;
    *fresh = 1;
    return t;
}

void grid_set(grid_tile_t *t, const char *album, const char *artist, unsigned ckey) {
    t->ckey = ckey;
    grid_wide(t->title, album);
    grid_wide(t->artist, artist);
}

static const char *grid_url(grid_t *g, char *out, unsigned key) { return g->url ? g->url(out, key) : cc_url(out, key); }

void grid_art(grid_t *g, grid_tile_t *t) {
    char url[80];
    grid_art_url(g, t, grid_url(g, url, t->ckey));
}

void grid_art_url(grid_t *g, grid_tile_t *t, const char *file) {
    unsigned *px;
    void *b;
    t->art = 2;
    if (!file || !(b = grid_bitmap(g, &px))) return;
    if (cc_decode(g->win, file, 1, (unsigned)g->side, g->person ? 2 : 1, px)) {
        grid_round(g, px);
        t->bmp = b, t->art = 1;
        grid_arrived(g, t);
    }
    bitmap_unlock_buffer(b);
    if (!t->bmp) bitmap_destroy(b);
}

void grid_art_res(grid_t *g, grid_tile_t *t, const char *name) {
    unsigned *px;
    void *b;
    t->art = 2;
    if (!(b = grid_bitmap(g, &px))) return;
    if (cc_decode(g->win, name, 0, (unsigned)g->side, 1, px)) {
        grid_round(g, px);
        t->bmp = b, t->art = 1;
        grid_arrived(g, t);
    }
    bitmap_unlock_buffer(b);
    if (!t->bmp) bitmap_destroy(b);
}

void grid_mosaic(grid_t *g, grid_tile_t *t, unsigned *tmp) {
    static const unsigned char QUAD[5][4] = {{0, 0, 0, 0},
                                             {0, 0, 0, 0},
                                             {0, 1, 1, 0},
                                             {0, 1, 2, 0},
                                             {0, 1, 2, 3}}; /* the source in each quadrant (row-major) */
    int half = g->side / 2, side = g->side, q, r, i = t->qi;
    char url[80];
    const char *file;
    unsigned *px;
    if (t->nq < 2) { /* no cover: the placeholder; one: the cover itself */
        t->ckey = t->nq ? t->qkey[0] : 0;
        grid_art(g, t);
        return;
    }
    if (t->nq > 4) t->nq = 4;
    if (!t->bmp) {
        int k;
        t->bmp = grid_bitmap(g, &px);
        if (!t->bmp) {
            t->art = 2;
            return;
        }
        for (k = 0; k < side * side; ++k) px[k] = GRID_GREY;
        t->qok = 0;
    } else
        px = (unsigned *)bitmap_lock_buffer_for_write(t->bmp);
    file = grid_url(g, url, t->qkey[i]);
    if (!file || !cc_decode(g->win, file, 1, (unsigned)half, 1, tmp))
        for (r = 0; r < half * half; ++r) tmp[r] = GRID_GREY;
    else
        ++t->qok;
    for (q = 0; q < 4; ++q) {
        if (QUAD[t->nq][q] != i) continue;
        for (r = 0; r < half; ++r)
            memcpy(px + ((q >> 1) * half + r) * side + (q & 1) * half, tmp + r * half, (unsigned)half * 4);
    }
    t->qi = ++i;
    if (i >= t->nq) {
        grid_round(g, px);
        t->art = 1;
        grid_arrived(g, t);
    }
    bitmap_unlock_buffer(t->bmp);
    if (t->art == 1 && !t->qok) { /* no source decoded: the placeholder, not a grey square */
        grid_free_art(t);
        t->art = 2;
    }
}

void grid_plc(grid_t *g, grid_tile_t *t, const plc_t *c) {
    unsigned *px;
    void *b = grid_bitmap(g, &px);
    if (!b) {
        t->art = 2;
        return;
    }
    plc_art(px, g->side, c->style, c->tones, c->nt, c->seed);
    t->nm = (c->flags & PLC_FLAG_NAME) != 0;
    grid_round(g, px);
    bitmap_unlock_buffer(b);
    t->bmp = b, t->art = 1;
    grid_arrived(g, t);
}

/* The wide string s (n chars, at most 63; changed by the wrap's ellipsis) in white on a cover at (x, y), top left, up to two lines wrapped to the cover's width. */
static void grid_name_at(void *canvas, grid_t *g, unsigned *s, int n, int x, int y, int view_h) {
    unsigned tmp[2], e[2];
    unsigned short adv[64];
    pw_line_t ln[2];
    int i, k, nl, inset = g->side * 8 / 100, pitch = g->side >= 120 ? 22 : 18, room = g->side - 2 * inset;
    pal_raw(1); /* white on the cover in every mode (Light would make it ink) */
    widget_prepare_text_style(g->st_title, canvas);
    pal_raw(0);
    tmp[1] = 0;
    for (i = 0; i < n; ++i) tmp[0] = s[i], adv[i] = (unsigned short)m1_text_w(g->st_title, tmp);
    e[0] = ELLIPSIS, e[1] = 0;
    nl = pw_wrap(s, n, adv, room, 2, m1_text_w(g->st_title, e), ln);
    for (k = 0; k < nl; ++k) {
        const unsigned *l = s + ln[k].start;
        int len = ln[k].len, w = 0, ly = y + inset + k * pitch, rect[4];
        while (len > 0 && l[len - 1] == ' ') --len;
        for (i = 0; i < len; ++i) tmp[0] = l[i], w += m1_text_w(g->st_title, tmp);
        rect[0] = x + inset, rect[1] = ly, rect[2] = w, rect[3] = pitch;
        if (len > 0 && (view_h <= 0 || (ly >= 0 && ly + pitch <= view_h)))
            canvas_draw_text_in_rect(canvas, l, (unsigned)len, rect);
    }
}

void grid_plc_name(void *canvas, grid_t *g, const grid_tile_t *t, const char *name, int x, int y, int view_h) {
    unsigned s[64];
    int n;
    if (!t->nm || t->art != 1 || g->side < GRID_NAME_MIN || !g->st_title || !name || !*name) return;
    tk_utf8_to_utf16_ex(name, strlen(name), s, 64);
    for (n = 0; s[n] && n < 63; ++n) {
    }
    grid_name_at(canvas, g, s, n, x, y, view_h);
}

int grid_initials(const char *name, unsigned *u) {
    unsigned s[32];
    int i, n = 0;
    if (!name) return u[0] = 0, 0;
    tk_utf8_to_utf16_ex(name, strlen(name), s, 32);
    s[31] = 0;
    for (i = 0; s[i] && n < 2; ++i) /* the first letter of the first two words */
        if (s[i] != ' ' && (!i || s[i - 1] == ' ')) u[n++] = s[i] >= 'a' && s[i] <= 'z' ? s[i] - 32 : s[i];
    u[n] = 0;
    return n;
}

void grid_initials_at(void *canvas, void *style, const char *name, int x, int y, int side, int view_h) {
    unsigned u[3];
    int n, w, r[4];
    if (!style || y < 0 || y + side > view_h || !(n = grid_initials(name, u))) return;
    pal_raw(1); /* white on the dark tile in every mode (the tile is art: Light leaves it) */
    widget_prepare_text_style(style, canvas);
    pal_raw(0);
    w = m1_text_w(style, u);
    r[0] = x + (side - w) / 2, r[1] = y, r[2] = w, r[3] = side;
    canvas_draw_text_in_rect(canvas, u, (unsigned)n, r);
}

void grid_wall_name(void *canvas, grid_t *g, const grid_tile_t *t, int x, int y) {
    unsigned s[GRID_TEXT];
    int n;
    if (g->text || t->art != 2 || t->load || g->side < GRID_NAME_MIN || !g->st_title) return;
    memcpy(s, t->title, sizeof s); /* (the wrap may cut the copy with an ellipsis: the tile's text stays whole) */
    for (n = 0; n < GRID_TEXT - 1 && s[n]; ++n) {
    }
    if (n) grid_name_at(canvas, g, s, n, x, y, 0);
}

int grid_cell_x(int i) { return GRID_MARGIN + i % GRID_COLS * GRID_COL_PITCH; }
int grid_cell_y(int i, int origin_y) { return origin_y + i / GRID_COLS * GRID_PITCH; }

int grid_x(const grid_t *g, int i) { return g->margin + i % g->cols * g->colp; }
int grid_y(const grid_t *g, int i, int origin_y) { return origin_y + i / g->cols * g->pitch; }

int grid_hit(const grid_t *g, int x, int y, int origin_y, int count) {
    int cy = y - origin_y, cx = x - g->margin, row, col, a;
    if (cy < 0 || cx < 0) return -1;
    row = cy / g->pitch, col = cx / g->colp;
    if (cy % g->pitch >= g->cell_h || cx % g->colp >= g->side || col >= g->cols) return -1;
    a = row * g->cols + col;
    return a < count ? a : -1;
}

int grid_cell_at(int x, int y, int origin_y, int count) {
    int cy = y - origin_y, cx = x - GRID_MARGIN, row, col, a;
    if (cy < 0 || cx < 0) return -1;
    row = cy / GRID_PITCH, col = cx / GRID_COL_PITCH;
    if (cy % GRID_PITCH >= GRID_CELL_H || cx % GRID_COL_PITCH >= GRID_COVER || col >= GRID_COLS) return -1;
    a = row * GRID_COLS + col;
    return a < count ? a : -1;
}

/* One frame of the cover spinner: the Wi-Fi page's grey arc (wf_spin<i>, or the 28 px wf_spinL<i>), its coverage read by cc_decode box 3 (the alpha, whatever Light Mode made
 * of the grey): the bitmap keeps the grey (0xAA) and takes the coverage as its alpha, as the Album page's playing wave does. Not baked: it turns over a cover. */
static void *grid_spin_frame(grid_t *g, const char *prefix, int px, int i) {
    char name[16];
    unsigned *d, k;
    int ok;
    void *b = bitmap_create_ex(px, px, px * 4, BITMAP_RGBA8888);
    if (!b) return b;
    d = (unsigned *)bitmap_lock_buffer_for_write(b);
    if (!d || bitmap_get_line_length(b) != (unsigned)px * 4) {
        if (d) bitmap_unlock_buffer(b);
        bitmap_destroy(b);
        return (void *)0;
    }
    snprintf(name, sizeof name, "%s%d", prefix, i);
    ok = cc_decode(g->win, name, 1, (unsigned)px, 3, d);
    for (k = 0; ok && k < (unsigned)(px * px); ++k) d[k] = (d[k] & 0xff) << 24 | 0xaaaaaau;
    bitmap_unlock_buffer(b);
    if (!ok) {
        bitmap_destroy(b);
        return (void *)0;
    }
    return b;
}

void grid_spin_open(grid_t *g, const char *prefix, int px) {
    int i;
    if (g->spin[0] || g->spin_px) return; /* made (or tried: a failed set is not retried) */
    g->spin_px = px;
    for (i = 0; i < M1_SPIN_FRAMES; ++i)
        if (!(g->spin[i] = grid_spin_frame(g, prefix, px, i))) {
            for (i = 0; i < M1_SPIN_FRAMES; ++i)
                if (g->spin[i]) bitmap_destroy(g->spin[i]);
            memset(g->spin, 0, sizeof g->spin);
            return;
        }
}

int grid_spin_turn(grid_t *g) {
    int i, n = 0;
    ++g->spin_n;
    for (i = 0; g->spin[0] && g->tiles && i < g->n; ++i)
        if (g->tiles[i].album && g->tiles[i].load && g->tiles[i].art != 1) ++n;
    return n;
}

int grid_spin_draw(void *canvas, grid_t *g, int x, int y, int view_h) {
    if (!g->spin[0]) return 0;
    grid_blit_from(canvas, g->spin[m1_spin_frame()], 0, 0, g->spin_px, g->spin_px, x, y, view_h);
    return 1;
}

/* The empty level's status line (the Discover and search levels of Podcasts, the Audiobooks levels): grey, wrapped to the margins, its lines centred as a block in the room under the header and each line across the page. */
/* Wraps the translation of key into at most `max` lines of width w in style (pw_wrap: the last line cut with an ellipsis); t and adv hold GRID_ES_CHARS. The line count, 0 for none. */
#define GRID_ES_CHARS 160
static int grid_es_wrap(void *style, const char *key, int w, int max, unsigned *t, unsigned short *adv, pw_line_t *ln) {
    const char *u = TR(key);
    unsigned tmp[2], e[2];
    unsigned cap = 0;
    int n, i;
    while (u[cap] && cap < 4 * (GRID_ES_CHARS - 1)) ++cap;
    tk_utf8_to_utf16_ex(u, cap, t, GRID_ES_CHARS);
    t[GRID_ES_CHARS - 1] = 0;
    for (n = 0; t[n]; ++n) {
    }
    tmp[1] = 0;
    for (i = 0; i < n; ++i) tmp[0] = t[i], adv[i] = (unsigned short)m1_text_w(style, tmp);
    e[0] = ELLIPSIS, e[1] = 0;
    return n ? pw_wrap(t, n, adv, w, max, m1_text_w(style, e), ln) : 0;
}

/* The lines of a wrap, each centred across the page, from y (view coordinates), `pitch` apart; a line wholly outside 0 .. clip_h is not drawn. */
static void grid_es_lines(void *canvas, void *style, const unsigned *t, const pw_line_t *ln, int nl, int y, int pitch,
                          int clip_h) {
    unsigned tmp[2];
    int k, i, len, w;
    widget_prepare_text_style(style, canvas);
    tmp[1] = 0;
    for (k = 0; k < nl; ++k, y += pitch) {
        const unsigned *s = t + ln[k].start;
        int rect[4];
        for (len = ln[k].len; len > 0 && s[len - 1] == ' '; --len) {
        }
        for (i = w = 0; i < len; ++i) tmp[0] = s[i], w += m1_text_w(style, tmp);
        rect[0] = (320 - w) / 2, rect[1] = y, rect[2] = w + 2, rect[3] = pitch;
        if (len > 0 && y >= 0 && y + pitch <= clip_h) canvas_draw_text_in_rect(canvas, s, (unsigned)len, rect);
    }
}

int grid_es_paint(void *canvas, const grid_es_t *es, const char *title, const char *text, const char *pill, int top,
                  int bottom, int off, int clip_h) {
    unsigned t[GRID_ES_CHARS];
    unsigned short adv[GRID_ES_CHARS];
    pw_line_t ln[3];
    int nt, nx = 0, y, h, py = -1, row;
    if (!title || !es->ts) return -1;
    if (text && es->xs) nx = grid_es_wrap(es->xs, text, ES_TEXT_W, 3, t, adv, ln);
    if (!es->ps) pill = (const char *)0;
    h = (es->glyph ? ES_ICON + ES_ICON_GAP : 0) + ES_TITLE_H + (nx ? ES_TITLE_GAP + nx * ES_LINE_H : 0) +
        (pill ? ES_PILL_GAP + ES_PILL_H : 0);
    y = top + (bottom - top - h) / 2;
    if (es->glyph) {
        grid_blit_from(canvas, es->glyph, 0, 0, ES_ICON, ES_ICON, (320 - ES_ICON) / 2, y - off, clip_h);
        y += ES_ICON + ES_ICON_GAP;
    }
    if (nx) /* (the text first: t holds one wrap at a time) */
        grid_es_lines(canvas, es->xs, t, ln, nx, y + ES_TITLE_H + ES_TITLE_GAP - off, ES_LINE_H, clip_h);
    nt = grid_es_wrap(es->ts, title, ES_TITLE_W, 1, t, adv, ln);
    grid_es_lines(canvas, es->ts, t, ln, nt, y - off, ES_TITLE_H, clip_h);
    y += ES_TITLE_H + (nx ? ES_TITLE_GAP + nx * ES_LINE_H : 0);
    if (pill) {
        int x = (320 - ES_PILL_W) / 2, r = ES_PILL_H / 2;
        unsigned a = es->pill_argb >> 24, rgb = es->pill_argb & 0xffffffu;
        py = y + ES_PILL_GAP;
        for (row = 0; row < ES_PILL_H; ++row) { /* a stadium (patch/bkpage.c bk_capsule), cut at the view's edges */
            int d = 2 * row + 1 - ES_PILL_H, e16, xi, cov16, vy = py - off + row;
            if (vy < 0 || vy >= clip_h) continue;
            e16 = r * 16 - (int)m1_isqrt((unsigned)(4 * r * r - d * d) * 64u);
            xi = (e16 + 15) / 16;
            cov16 = xi * 16 - e16;
            az_fill(canvas, x + xi, vy, vy + 1, ES_PILL_W - 2 * xi, es->pill_argb);
            if (cov16 > 0) {
                unsigned edge = (a * (unsigned)cov16 / 16) << 24 | rgb;
                az_fill(canvas, x + xi - 1, vy, vy + 1, 1, edge);
                az_fill(canvas, x + ES_PILL_W - xi, vy, vy + 1, 1, edge);
            }
        }
        nt = grid_es_wrap(es->ps, pill, ES_PILL_W - 24, 1, t, adv, ln);
        grid_es_lines(canvas, es->ps, t, ln, nt, py + (ES_PILL_H - ES_TITLE_H) / 2 - off, ES_TITLE_H, clip_h);
    }
    return py;
}

void grid_hint_paint(void *canvas, grid_t *g, void *style, const char *key, int busy, int top, int bottom, int off) {
    unsigned t[160], e[2], tmp[2];
    unsigned short adv[160];
    pw_line_t ln[4];
    int n, k, i, nl, len, w, x, y, sx = busy && g->spin[0] ? PS_SPIN_PX + PS_SPIN_GAP : 0;
    unsigned cap = 0;
    if (!key) return;
    while (key[cap] && cap < 640) ++cap;
    tk_utf8_to_utf16_ex(key, cap, t, 160);
    for (n = 0; t[n] && n < 159; ++n) {
    }
    tmp[1] = 0;
    for (i = 0; i < n; ++i) tmp[0] = t[i], adv[i] = (unsigned short)m1_text_w(style, tmp);
    e[0] = ELLIPSIS, e[1] = 0;
    nl = pw_wrap(t, n, adv, 320 - 2 * PP_LINE_X - sx, 4, m1_text_w(style, e), ln);
    widget_prepare_text_style(style, canvas);
    y = top + (bottom - top - nl * PS_TITLE_PITCH) / 2 - off;
    for (k = 0; k < nl; ++k, y += PS_TITLE_PITCH) {
        const unsigned *s = t + ln[k].start;
        int rect[4];
        for (len = ln[k].len; len > 0 && s[len - 1] == ' '; --len) {
        } /* (the space a line was broken after has no part in its width) */
        for (i = w = 0; i < len; ++i)
            tmp[0] = s[i], w += m1_text_w(style, tmp); /* (measured again: the last character may be the ellipsis) */
        x = (320 - sx - w) / 2 + sx;
        if (!k && sx) grid_spin_draw(canvas, g, x - sx, y + (PS_TITLE_PITCH - PS_SPIN_PX) / 2, GRID_VIEW_H);
        rect[0] = x, rect[1] = y, rect[2] = 320 - PP_LINE_X - x, rect[3] = PS_TITLE_PITCH;
        if (len > 0 && y >= 0 && y + PS_TITLE_PITCH <= GRID_VIEW_H)
            canvas_draw_text_in_rect(canvas, s, (unsigned)len, rect);
    }
}

void grid_blit_from(void *canvas, void *bmp, int sx, int sy, int w, int h, int x, int y, int view_h) {
    int top = y < 0 ? -y : 0, bottom = view_h > 0 && y + h > view_h ? view_h - y : h;
    int src[4], dst[4];
    if (!bmp || bottom <= top) return;
    src[0] = sx, src[1] = sy + top, src[2] = w, src[3] = bottom - top;
    dst[0] = x, dst[1] = y + top, dst[2] = w, dst[3] = bottom - top;
    pal_sync(
        bmp); /* (a baked bitmap of ours after a change of background: covers are never baked, and nothing is looked up before the first change) */
    canvas_draw_image(canvas, bmp, src, dst);
}

void grid_mark_draw(void *canvas, void *bmp, int x, int top, int view_h) {
    int src[4], dst[4];
    if (top < 0 || top + SG_MARK > view_h) return;
    src[0] = src[1] = 0, src[2] = src[3] = SG_MARK;
    dst[0] = x, dst[1] = top, dst[2] = dst[3] = SG_MARK;
    pal_sync(bmp);
    canvas_draw_image(canvas, bmp, src, dst);
}

/* The playing marker: the image ah_wave's coverage (cc_decode box 3: its alpha) as a bitmap's alpha, its colour the accent's fill, or Neutral's AB_WAVE_COLOR (#EEEEEC), baked (Neutral's
 * flips to ink in Light); made when the page opens. NULL when it did not decode. */
void *grid_wave_make(void *win) {
    unsigned *px, i, col;
    void *b = bitmap_create_ex(AB_WAVE, AB_WAVE, AB_WAVE * 4, BITMAP_RGBA8888);
    int ok;
    if (!b) return b;
    px = (unsigned *)bitmap_lock_buffer_for_write(b);
    if (!px || bitmap_get_line_length(b) != AB_WAVE * 4) {
        if (px) bitmap_unlock_buffer(b);
        bitmap_destroy(b);
        return (void *)0;
    }
    ok = cc_decode(win, "ah_wave", 1, AB_WAVE, 3, px);
    col = pal_fill() & 0xffffffu;
    for (i = 0; ok && i < AB_WAVE * AB_WAVE; ++i) px[i] = (px[i] & 0xff) << 24 | col;
    bitmap_unlock_buffer(b);
    if (!ok) {
        bitmap_destroy(b);
        return (void *)0;
    }
    pal_bake(b);
    return b;
}

/* The playing bars. gb.win: the window whose paint drew them last and that holds the one timer (gb.timer its id, 0: none; gb.slow: the paused poll); gb.seen: a paint drew them since
 * the last tick; gb.r: their square in that window's coordinates (the union of a frame's). */
static struct {
    void *win;
    unsigned timer;
    int slow, seen;
    int r[4];
} gb __attribute__((section(".scratch")));

static int gb_playing(void) { return mclGetPlayStatus() == MB_PLAYING; }
/* The wave itself: the kill switch, Battery Saver, or the player neither playing nor paused (stopped). */
static int gb_still(void) {
    return home_off() || saver_on() || (mclGetPlayStatus() != MB_PLAYING && mclGetPlayStatus() != MB_PAUSED);
}
static void gb_dirty(void) {
    if (gb.win && gb.r[2] > 0) widget_invalidate_force(gb.win, gb.r);
}

static int gb_gone(void *ctx, void *e) {
    (void)e;
    if (gb.win == ctx) memset(&gb, 0, sizeof gb); /* (its timer went with it) */
    return RET_OK;
}

static int gb_tick(const void *timer) {
    void *w = *(void *const *)((const char *)timer + TIMER_CTX);
    int playing = gb_playing(), seen = gb.seen, lit = m1_screen_lit();
    if (w != gb.win) return RET_REMOVE;
    gb.seen = 0;
    if (!lit || gb_still() ||
        (!gb.slow &&
         !seen)) { /* dark; Battery Saver or stopped (the wave once more); or no frame painted them: off screen, covered */
        if (lit && (seen || gb.slow)) gb_dirty();
        gb.timer = 0;
        return RET_REMOVE;
    }
    if (playing == !gb.slow) {
        if (playing) gb_dirty(); /* the next frame */
        return RET_REPEAT;
    }
    gb_dirty(); /* paused: the bars at rest, then the slow poll; playing again: moving, at the frame pace */
    gb.slow = !playing;
    gb.timer = widget_add_timer(w, gb_tick, playing ? GB_MS : GB_IDLE_MS);
    return RET_REMOVE;
}

int grid_bars_start(void *win) {
    int playing;
    if (!win || gb_still()) return 0;
    if (!m1_screen_lit()) return 0; /* (the wake repaint draws them, lit, and starts the timer) */
    if (gb.win != win) {
        if (gb.win && gb.timer) widget_remove_timer(gb.win, gb.timer);
        memset(&gb, 0, sizeof gb);
        if (!widget_get_prop_int(win, "m1_gb", 0)) {
            if (!widget_on(win, EVT_DESTROY, gb_gone, win)) return 0;
            widget_set_prop_int(win, "m1_gb", 1);
        }
        gb.win = win;
    }
    if (!gb.timer) {
        playing = gb_playing();
        gb.timer = widget_add_timer(win, gb_tick, playing ? GB_MS : GB_IDLE_MS);
        gb.slow = !playing, gb.seen = 0;
    }
    return gb.timer != 0;
}

/* A bar's height in 0 .. 256 of its range at beat n: a triangle t beats long, in steps. */
static int gb_level(unsigned n, unsigned t) {
    int s = (int)(n % t), at = 2 * s - (int)t;
    return (at < 0 ? -at : at) * 256 / (int)t;
}

/* The bars in their square; live: moving while the player plays and the square joins the timer's repaint, else at rest and nothing kept. */
static void gb_bars(void *canvas, int x, int y, int side, int live) {
    static const unsigned char beats[3] = {GB_T0, GB_T1, GB_T2}, start[3] = {GB_S0, GB_S1, GB_S2};
    static const unsigned char rest[3] = {GB_REST0, GB_REST1, GB_REST2};
    int bw = side >= 14 ? side / 7 : 2, gap = bw, x0 = x + (side - 3 * bw - 2 * gap) / 2, i;
    int moving = live && gb_playing();
    unsigned beat = time_now_ms() / GB_MS;
    if (!canvas || bw < 1) return;
    if (live && m1_screen_lit() && gb.win) {
        int r[4];
        r[0] = *(const int *)((const char *)canvas + CANVAS_OX) + x - widget_get_prop_int(gb.win, "x", 0);
        r[1] = *(const int *)((const char *)canvas + CANVAS_OY) + y - widget_get_prop_int(gb.win, "y", 0);
        r[2] = r[3] = side;
        if (gb.seen && gb.r[2] > 0) { /* (two in one frame: both) */
            int x1 = gb.r[0] + gb.r[2], y1 = gb.r[1] + gb.r[3];
            if (r[0] + side > x1) x1 = r[0] + side;
            if (r[1] + side > y1) y1 = r[1] + side;
            if (gb.r[0] < r[0]) r[0] = gb.r[0];
            if (gb.r[1] < r[1]) r[1] = gb.r[1];
            r[2] = x1 - r[0], r[3] = y1 - r[1];
        }
        memcpy(gb.r, r, sizeof r);
        gb.seen = 1;
    }
    canvas_set_fill_color(canvas, ui_ink(pal_fill()) | 0xffu << 24);
    for (i = 0; i < 3; ++i) {
        int pct = moving ? GB_LOW + (100 - GB_LOW) * gb_level(beat + start[i], beats[i]) / 256 : rest[i];
        int h = (side * pct + 50) / 100;
        if (h < 1) h = 1;
        canvas_fill_rect(canvas, x0 + i * (bw + gap), y + side - h, bw, h);
    }
}

void grid_bars_paint(void *canvas, int x, int y, int side) { gb_bars(canvas, x, y, side, 1); }

void grid_bars_cover(void *canvas, void *win, int x, int y, int side, int view_h) {
    int bs = side * 2 / 5, r = GB_COVER_R;
    unsigned a;
    if (!canvas || y < 0 || y + side > view_h || side <= 2 * r) return;
    if (bs > GB_COVER_MAX) bs = GB_COVER_MAX;
    a = grid_alpha_push(canvas, GB_SCRIM_A);
    canvas_set_fill_color(canvas, 0xff000000u);
    canvas_fill_rect(canvas, x + r, y, side - 2 * r, side); /* (the corners left out: the cover's are round) */
    canvas_fill_rect(canvas, x, y + r, r, side - 2 * r);
    canvas_fill_rect(canvas, x + side - r, y + r, r, side - 2 * r);
    grid_alpha_pop(canvas, a);
    gb_bars(canvas, x + (side - bs) / 2, y + (side - bs) / 2, bs, grid_bars_start(win));
}

void grid_bars_mark(void *canvas, void *win, int x, int y, int side) {
    gb_bars(canvas, x, y, side, grid_bars_start(win));
}

int grid_bars_draw(void *canvas, void *win, int x, int y, int side) {
    if (!canvas || !grid_bars_start(win)) return 0;
    grid_bars_paint(canvas, x, y, side);
    return 1;
}

void grid_wave_draw(void *canvas, void *win, void *wave, int x, int top, int view_h) {
    int src[4], dst[4];
    if (!wave || top < 0 || top + AB_WAVE > view_h) return;
    if (grid_bars_draw(canvas, win, x, top, AB_WAVE)) return;
    src[0] = src[1] = 0, src[2] = src[3] = AB_WAVE;
    dst[0] = x, dst[1] = top, dst[2] = dst[3] = AB_WAVE;
    pal_sync(wave);
    canvas_draw_image(canvas, wave, src, dst);
}

/* A cover painted while it fades: its square (canvas x, y; the canvas' offset makes it screen coordinates) joins the rectangle the next fade tick repaints. */
static void grid_dirty(grid_t *g, const void *canvas, int x, int y) {
    int x0 = *(const int *)((const char *)canvas + CANVAS_OX) + x,
        y0 = *(const int *)((const char *)canvas + CANVAS_OY) + y;
    int x1 = x0 + g->side, y1 = y0 + g->side;
    if (g->dirty[2] > g->dirty[0]) {
        if (g->dirty[0] < x0) x0 = g->dirty[0];
        if (g->dirty[1] < y0) y0 = g->dirty[1];
        if (g->dirty[2] > x1) x1 = g->dirty[2];
        if (g->dirty[3] > y1) y1 = g->dirty[3];
    }
    g->dirty[0] = x0, g->dirty[1] = y0, g->dirty[2] = x1, g->dirty[3] = y1;
}

/* The repaint while a cover fades, until no tile fades any more: only the fading covers painted since the last tick (a cover's arrival is painted by its page's loader, which
 * redraws the view), the whole window while the rows' reveal runs. A grid its page cleared (win 0) stops it. */
static int grid_fade_tick(const void *timer) {
    grid_t *g = *(grid_t *const *)((const char *)timer + TIMER_CTX);
    unsigned now = time_now_ms();
    int i, on = 0, rv = g->win && g->reveal && now - g->reveal < GRID_FADE_MS + GRID_FADE_TICK;
    for (i = 0; g->win && g->tiles && i < g->n; ++i)
        if (g->tiles[i].born && now - g->tiles[i].born < GRID_FADE_MS + GRID_FADE_TICK) on = 1;
    if (rv)
        widget_invalidate_force(g->win, (void *)0);
    else if (g->win && g->dirty[2] > g->dirty[0]) {
        int r[4]; /* (the window's own coordinates) */
        r[0] = g->dirty[0] - widget_get_prop_int(g->win, "x", 0),
        r[1] = g->dirty[1] - widget_get_prop_int(g->win, "y", 0);
        r[2] = g->dirty[2] - g->dirty[0], r[3] = g->dirty[3] - g->dirty[1];
        widget_invalidate_force(g->win, r);
    }
    g->dirty[0] = g->dirty[2] = 0;
    if (on || rv) return RET_REPEAT;
    g->fade = 0;
    return RET_REMOVE;
}

void grid_arrived(grid_t *g, grid_tile_t *t) {
    t->born = time_now_ms() | 1;
    if (!g->fade) g->fade = timer_add(grid_fade_tick, g, GRID_FADE_TICK);
    if (!g->fade) t->born = 0; /* no timer, no repaint: opaque at once */
}

unsigned grid_alpha_since(unsigned t0) {
    unsigned dt, left;
    if (!t0) return 255;
    dt = time_now_ms() - t0;
    if ((int)dt < 0) dt = 0; /* (t0 is the start time | 1: up to a ms ahead) */
    if (dt >= GRID_FADE_MS) return 255;
    left = GRID_FADE_MS - dt;
    return 255 - left * left * 255 / (GRID_FADE_MS * GRID_FADE_MS);
}

__attribute__((noinline)) unsigned grid_cover_alpha(const grid_tile_t *t) { return grid_alpha_since(t->born); }

void grid_reveal(grid_t *g) {
    g->reveal = time_now_ms() | 1;
    if (!g->fade) g->fade = timer_add(grid_fade_tick, g, GRID_FADE_TICK);
    if (!g->fade) g->reveal = 0;
}

/* grid_level_*: one level slide on the whole screen. The picture is stock's (window_manager_snap_prev_window of the window itself: every window up to it, the whole screen), the
 * slide moves the window's own paint by dx (the canvas' origin, from its EVT_BEFORE_PAINT to its EVT_AFTER_PAINT, where the picture fills the strip it leaves). */
static struct {
    void *win;
    unsigned bmp[BITMAP_T_SIZE / 4];
    int have, run, back, dx, uy;
    unsigned t0, tm;
} gl __attribute__((section(".scratch")));

int grid_level_sliding(void) { return gl.run; }

static void grid_level_drop(void) {
    void *w = gl.win;
    if (gl.tm && w) widget_remove_timer(w, gl.tm);
    gl.tm = 0;
    if (gl.have) bitmap_destroy(gl.bmp);
    memset(gl.bmp, 0, sizeof gl.bmp);
    gl.have = gl.run = gl.dx = 0, gl.win = (void *)0;
    if (w) widget_invalidate_force(w, (void *)0);
}

static int grid_level_tick(const void *timer) {
    unsigned el = time_now_ms() - gl.t0;
    (void)timer;
    if (!gl.tm) return RET_REMOVE;
    if (!gl.run) { /* (a picture waiting for its level) */
        if ((int)el < GRID_LEVEL_SNAP_MS) return RET_REPEAT;
        gl.tm = 0, grid_level_drop();
        return RET_REMOVE;
    }
    if ((int)el >= GRID_LEVEL_MS || !m1_screen_lit()) {
        gl.tm = 0, grid_level_drop();
        return RET_REMOVE;
    }
    gl.dx = (SCREEN_W - SCREEN_W * (int)m1_ease(el, GRID_LEVEL_MS) / 256) * (gl.back ? -1 : 1);
    widget_invalidate_force(gl.win, (void *)0);
    return RET_REPEAT;
}

static int grid_level_before(void *ctx, void *e) {
    void *canvas = e ? *(void **)((char *)e + EVENT_PAINT_CANVAS) : (void *)0;
    if (ctx == gl.win && gl.run && canvas) *(int *)((char *)canvas + CANVAS_OX) += gl.dx;
    return RET_OK;
}

static int grid_level_after(void *ctx, void *e) {
    void *canvas = e ? *(void **)((char *)e + EVENT_PAINT_CANVAS) : (void *)0;
    int src[4], dst[4], x;
    if (ctx != gl.win || !gl.run || !canvas) return RET_OK;
    *(int *)((char *)canvas + CANVAS_OX) -= gl.dx;
    x = gl.dx + (gl.back ? SCREEN_W : -SCREEN_W); /* the picture's left edge */
    src[0] = x < 0 ? -x : 0, dst[0] = x < 0 ? 0 : x;
    src[2] = dst[2] = SCREEN_W - (x < 0 ? -x : x);
    src[1] = gl.uy, dst[1] = 0, src[3] = dst[3] = SCREEN_H - gl.uy;
    if (src[2] > 0) canvas_draw_image(canvas, gl.bmp, src, dst);
    return RET_OK;
}

static int grid_level_touch(void *ctx, void *e) {
    (void)e;
    return ctx == gl.win && gl.run ? RET_STOP : RET_OK; /* (a page slide drops input too) */
}

static int grid_level_gone(void *ctx, void *e) {
    (void)e;
    if (ctx == gl.win) gl.tm = 0, gl.win = (void *)0, grid_level_drop(); /* (its timer went with it) */
    return RET_OK;
}

int grid_level_snap(void *win) {
    void *wm = window_manager();
    int uy;
    if (gl.have && !gl.run && gl.win == win && (int)(time_now_ms() - gl.t0) < GRID_LEVEL_SNAP_MS)
        return 1; /* (taken already, before the change began) */
    if (gl.win) grid_level_drop(); /* (a slide still running ends here: the picture is of the level as it is) */
    if (!win || !wm || !m1_screen_lit() || m1_sliding() || eb_closing(win) ||
        window_manager_get_top_main_window(wm) != win || widget_get_child(wm, widget_count_children(wm) - 1) != win ||
        *(void **)((char *)wm + WM_HIGHLIGHTER))
        return 0;
    uy = widget_get_prop_int(win, "y", 0);
    if (uy < 0 || uy >= SCREEN_H || widget_get_prop_int(win, "x", 0) != 0) return 0;
    if (!widget_get_prop_int(win, "m1_gl", 0)) {
        if (!widget_on(win, EVT_BEFORE_PAINT, grid_level_before, win) ||
            !widget_on(win, EVT_AFTER_PAINT, grid_level_after, win) ||
            !widget_on(win, EVT_POINTER_DOWN_BEFORE, grid_level_touch, win) ||
            !widget_on(win, EVT_POINTER_MOVE_BEFORE, grid_level_touch, win) ||
            !widget_on(win, EVT_POINTER_UP_BEFORE, grid_level_touch, win) ||
            !widget_on(win, EVT_DESTROY, grid_level_gone, win))
            return 0;
        widget_set_prop_int(win, "m1_gl", 1);
    }
    memset(gl.bmp, 0, sizeof gl.bmp);
    window_manager_snap_prev_window(wm, win, gl.bmp);
    if (gl.bmp[0] != SCREEN_W || gl.bmp[1] != SCREEN_H) {
        if (gl.bmp[0] || gl.bmp[1]) bitmap_destroy(gl.bmp);
        memset(gl.bmp, 0, sizeof gl.bmp);
        return 0;
    }
    gl.win = win, gl.have = 1, gl.uy = uy, gl.t0 = time_now_ms();
    gl.tm = widget_add_timer(win, grid_level_tick, GRID_FADE_TICK);
    if (!gl.tm) grid_level_drop();
    return gl.have;
}

void grid_level_go(void *win, grid_t *g, int back) {
    if (!gl.have || gl.run || gl.win != win || (int)(time_now_ms() - gl.t0) >= GRID_LEVEL_SNAP_MS || !m1_screen_lit()) {
        if (gl.have && !gl.run) grid_level_drop();
        if (g) grid_reveal(g);
        return;
    }
    gl.run = 1, gl.back = back, gl.t0 = time_now_ms();
    gl.dx = back ? -SCREEN_W : SCREEN_W;
    if (g) g->reveal = 0; /* (no fade under the slide) */
    widget_invalidate_force(win, (void *)0);
}

unsigned grid_reveal_begin(void *canvas, const grid_t *g) {
    return grid_alpha_push(canvas, grid_alpha_since(g->reveal));
}

unsigned grid_alpha_push(void *canvas, unsigned a) {
    unsigned was;
    if (a >= 255) return 256;
    was = *((unsigned char *)canvas + CANVAS_ALPHA);
    canvas_set_global_alpha(canvas, (unsigned char)(was * a / 255));
    return was;
}

unsigned grid_tone_px(const unsigned *px, unsigned ll, int d) {
    unsigned x, y, r = 0, g = 0, b = 0, k = 0;
    for (y = 2; y < (unsigned)d; y += 4)
        for (x = 2; x < (unsigned)d; x += 4) {
            unsigned c = px[y * ll + x];
            if ((c >> 24) < 128) continue; /* (cut corners, a circle's outside) */
            r += c & 255, g += c >> 8 & 255, b += c >> 16 & 255, ++k;
        }
    return k ? m1_tone(r / k, g / k, b / k) : 0;
}

void grid_wash(void *canvas, unsigned color, unsigned a, int top, int mid, int end, int view_h) {
    int y;
    if (!a || mid <= top || end <= mid) return;
    for (y = top; y < end; y += GRID_WASH_STEP) {
        int c = y + GRID_WASH_STEP / 2, f = c < mid ? (c - top) * 256 / (mid - top) : (end - c) * 256 / (end - mid);
        unsigned as;
        if (y + GRID_WASH_STEP <= 0 || y >= view_h || f <= 0) continue;
        as = grid_alpha_push(canvas, a * (unsigned)f / 256);
        ui_fill_color(canvas, color);
        canvas_fill_rect(canvas, 0, y, SCREEN_W, GRID_WASH_STEP);
        grid_alpha_pop(canvas, as);
    }
}

/* grid_close_*: the close-up of a removed row (grid.h). The page's struct is found from the timer's view by the prop m1_gc (its address). */
void grid_close_take(grid_tile_t *keep, grid_tile_t *t) {
    *keep = *t;
    memset(t, 0, sizeof *t); /* (its cover is the ghost's now) */
}

static unsigned grid_close_dt(const grid_close_t *c) {
    unsigned dt = time_now_ms() - c->t0;
    return (int)dt < 0 ? 0 : dt;
}

void grid_close_stop(grid_close_t *c) {
    if (c->timer && c->view) widget_remove_timer(c->view, c->timer);
    c->timer = 0, c->fade = 0;
    grid_free_art(&c->ghost);
}

static int grid_close_tick(const void *timer) {
    void *view = *(void *const *)((const char *)timer + TIMER_CTX);
    grid_close_t *c = (grid_close_t *)(unsigned)widget_get_prop_int(view, "m1_gc", 0);
    if (!c || c->view != view || !c->timer) return RET_REMOVE;
    if (grid_close_dt(c) >= c->fade + GRID_CLOSE_MS) {
        c->timer = 0; /* (removed by the return) */
        grid_close_stop(c);
        grid_sv_redraw(c->sv);
        return RET_REMOVE;
    }
    grid_sv_redraw(c->sv);
    return RET_REPEAT;
}

void grid_close_start(grid_close_t *c, void *view, void *sv, int at, int pitch, grid_tile_t *keep, int gy) {
    grid_close_stop(c);
    if (keep) c->ghost = *keep, memset(keep, 0, sizeof *keep);
    if (!view || !sv || at < 0 || !m1_screen_lit()) {
        grid_free_art(&c->ghost);
        return;
    }
    c->view = view, c->sv = sv, c->at = at, c->pitch = pitch, c->gy = gy, c->t0 = time_now_ms();
    c->fade = keep ? GRID_CLOSE_FADE_MS : 0;
    widget_set_prop_int(view, "m1_gc", (int)(unsigned)c);
    c->timer = widget_add_timer(view, grid_close_tick, M1_FADE_MS);
    if (!c->timer) grid_close_stop(c); /* (no timer: the rows are in their places at once) */
}

int grid_close_dy(const grid_close_t *c, int r) {
    unsigned dt;
    if (!c->timer || r < c->at) return 0;
    dt = grid_close_dt(c);
    if (dt < c->fade) return c->pitch;
    return c->pitch * (int)(256 - m1_ease(dt - c->fade, GRID_CLOSE_MS)) / 256;
}

unsigned grid_close_alpha(const grid_close_t *c) {
    unsigned dt;
    if (!c->timer || !c->fade) return 0;
    dt = grid_close_dt(c);
    return dt >= c->fade ? 0 : 255 - m1_ease(dt, c->fade) * 255 / 256;
}

void grid_reveal_end(void *canvas, unsigned saved) {
    if (saved < 256) canvas_set_global_alpha(canvas, (unsigned char)saved);
}

/* The pressed row that was let go fades out (grid_set_press): one row at a time on the whole screen, keyed by the window it is on and the press value it had. Its repaints come from a
 * widget timer on that window, so they end with the window; the key is only compared, never followed. */
static struct {
    void *win;
    int row;
    unsigned t0;
} gp __attribute__((section(".scratch")));

static int grid_press_tick(const void *timer) {
    void *win = *(void *const *)((const char *)timer + TIMER_CTX);
    widget_invalidate_force(win, (void *)0);
    if (gp.win == win && gp.t0 && time_now_ms() - gp.t0 < GRID_PRESS_MS + GRID_FADE_TICK) return RET_REPEAT;
    if (gp.win == win) gp.win = (void *)0, gp.t0 = 0;
    return RET_REMOVE;
}

void grid_press_fade(void *sv, int row) {
    void *win = sv ? widget_get_window(sv) : (void *)0;
    unsigned a, left = GRID_PRESS_MS;
    if (!win || !row) return;
    a = grid_press_a(win, row, row); /* the fill as it is now (a quick tap: still fading in) */
    while (left && left * left * 255 / (GRID_PRESS_MS * GRID_PRESS_MS) > a)
        --left; /* the fade out starts where that fill is, not from full: no flash */
    if (gp.win != win || !gp.t0) /* (a timer already runs for this window: it carries the new row) */
        if (!widget_add_timer(win, grid_press_tick, GRID_FADE_TICK)) return;
    gp.win = win, gp.row = row, gp.t0 = (time_now_ms() - (GRID_PRESS_MS - left)) | 1;
}

/* The row pressed last fades in: the same keying, its own short timer. */
static struct {
    void *win;
    int row;
    unsigned t0;
} gi __attribute__((section(".scratch")));

static int grid_press_in_tick(const void *timer) {
    void *win = *(void *const *)((const char *)timer + TIMER_CTX);
    widget_invalidate_force(win, (void *)0);
    if (gi.win == win && gi.t0 && time_now_ms() - gi.t0 < GRID_PRESS_IN_MS + GRID_FADE_TICK) return RET_REPEAT;
    if (gi.win == win) gi.win = (void *)0, gi.t0 = 0;
    return RET_REMOVE;
}

void grid_press_in(void *sv, int row) {
    void *win = sv ? widget_get_window(sv) : (void *)0;
    if (!win || !row) return;
    if (gi.win != win || !gi.t0) /* (a timer already runs for this window: it carries the new row) */
        if (!widget_add_timer(win, grid_press_in_tick, GRID_FADE_TICK)) return;
    gi.win = win, gi.row = row, gi.t0 = time_now_ms() | 1;
}

unsigned grid_press_a(void *win, int press, int row) {
    unsigned dt, left;
    if (press == row) {
        if (!gi.t0 || gi.win != win || gi.row != row) return 255;
        dt = time_now_ms() - gi.t0;
        if ((int)dt < 0) dt = 0;
        if (dt >= GRID_PRESS_IN_MS) return 255;
        left = GRID_PRESS_IN_MS - dt; /* ease out: quick at first */
        left = 255 - left * left * 255 / (GRID_PRESS_IN_MS * GRID_PRESS_IN_MS) +
               1; /* (1 at the start: a fill of 0 is none) */
        return left > 255 ? 255 : left;
    }
    if (!gp.t0 || gp.win != win || gp.row != row) return 0;
    dt = time_now_ms() - gp.t0;
    if ((int)dt < 0) dt = 0; /* (t0 is the start time | 1) */
    if (dt >= GRID_PRESS_MS) return 0;
    left = GRID_PRESS_MS - dt;
    return left * left * 255 / (GRID_PRESS_MS * GRID_PRESS_MS);
}

/* A cover still loading in its album's remembered tone (the tone cache, as the album page shows it) instead of the grey placeholder: the square's rows with the corners' insets left
 * out (the radius g->round), cut at the view's edges. 0 when the key has no tone: the placeholder as before. */
static int grid_tone_wait(void *canvas, const grid_t *g, const grid_tile_t *t, int x, int y, int view_h) {
    unsigned tone;
    int r = g->round, k, top, bot, lo = y, hi = y + g->side;
    if (!t->ckey || !m1_tone_get(t->ckey, &tone)) return 0;
    if (r > g->side / 2) r = g->side / 2;
    if (lo < 0) lo = 0;
    if (view_h > 0 && hi > view_h) hi = view_h;
    if (hi <= lo) return 1;
    canvas_set_fill_color(canvas, 0xff000000u | (pal_tone(tone) & 0xffffff));
    top = y + r > lo ? y + r : lo, bot = y + g->side - r < hi ? y + g->side - r : hi;
    if (bot > top) canvas_fill_rect(canvas, x, top, g->side, bot - top);
    for (k = 0; k < r; ++k) { /* the corner rows: a row's inset is r - sqrt(r^2 - (r - k - 1/2)^2) */
        int d = 2 * (r - k) - 1, in = r - (int)m1_isqrt((unsigned)(4 * r * r - d * d)) / 2, ya = y + k,
            yb = y + g->side - 1 - k;
        if (in < 0) in = 0;
        if (ya >= lo && ya < hi) canvas_fill_rect(canvas, x + in, ya, g->side - 2 * in, 1);
        if (yb >= lo && yb < hi && yb != ya) canvas_fill_rect(canvas, x + in, yb, g->side - 2 * in, 1);
    }
    return 1;
}

void grid_blit(void *canvas, grid_t *g, grid_tile_t *t, int x, int y, int view_h) {
    void *bmp;
    int src[4], dst[4];
    grid_sync(g);
    bmp = t->art == 1 ? t->bmp : g->placeholder;
    unsigned a = t->art == 1 && bmp ? grid_cover_alpha(t) : 255, was = 255;
    int toned = t->art == 0 && grid_tone_wait(canvas, g, t, x, y, view_h);
    if (toned) bmp = (void *)0; /* (loading: its tone, no grey) */
    if (a <
        255) { /* fading in: the placeholder (or the album's tone), then the cover over it at the canvas' alpha times a */
        if (!grid_tone_wait(canvas, g, t, x, y, view_h) && g->placeholder)
            grid_blit_from(canvas, g->placeholder, 0, 0, g->side, g->side, x, y, view_h);
        was = *((unsigned char *)canvas + CANVAS_ALPHA);
        canvas_set_global_alpha(canvas, (unsigned char)(was * a / 255));
        grid_dirty(g, canvas, x, y);
    }
    grid_blit_from(canvas, bmp, 0, 0, g->side, g->side, x, y, view_h);
    if (a < 255) canvas_set_global_alpha(canvas, (unsigned char)was);
    if ((bmp || toned) && t->load && t->art != 1 &&
        g->spin
            [0]) { /* a source's cover on its way: the spinner on the disc, cut at the view's edges as the cover is */
        int px = g->spin_px, sy = y + (g->side - px) / 2;
        int st = sy < 0 ? -sy : 0, sb = view_h > 0 && sy + px > view_h ? view_h - sy : px;
        if (sb <= st) return;
        src[0] = 0, src[1] = st, src[2] = px, src[3] = sb - st;
        dst[0] = x + (g->side - px) / 2, dst[1] = sy + st, dst[2] = px, dst[3] = sb - st;
        canvas_draw_image(canvas, g->spin[m1_spin_frame()], src, dst);
    }
}

void grid_text(void *canvas, grid_tile_t *t, int pass, int x, int y, int w, int h, int view_h) {
    unsigned *s = pass ? t->artist : t->title;
    int *len = pass ? &t->aw : &t->tw, fit = pass ? GRID_FIT_ARTIST : GRID_FIT_TITLE;
    int rect[4];
    rect[0] = x, rect[1] = y, rect[2] = w, rect[3] = h;
    if (!(t->fit & fit)) *len = grid_fit(canvas, s, w), t->fit |= fit;
    if (*len && (view_h <= 0 || (y >= 0 && y + h <= view_h))) canvas_draw_text_in_rect(canvas, s, (unsigned)*len, rect);
}

void grid_paint_base(void *canvas, grid_t *g, int first, int last, int base, int origin_y, int view_h,
                     grid_tile_t *(*tile_of)(void *, int), void *ctx) {
    int a, pass;
    for (a = first; a < last; ++a)
        grid_blit(canvas, g, tile_of(ctx, a), grid_x(g, a - base), grid_y(g, a - base, origin_y), view_h);
    if (!g->text) { /* the wall: no lines under the covers, the title on a cover that has none */
        for (a = first; a < last; ++a)
            grid_wall_name(canvas, g, tile_of(ctx, a), grid_x(g, a - base), grid_y(g, a - base, origin_y));
        return;
    }
    for (
        pass = 0; pass < 2;
        ++pass) { /* albums, then artists: one text style at a time, cut at the view's edges by the scroll_view's clip */
        widget_prepare_text_style(pass ? g->st_sub : g->st_title, canvas);
        for (a = first; a < last; ++a)
            grid_text(canvas, tile_of(ctx, a), pass, grid_x(g, a - base),
                      grid_y(g, a - base, origin_y) + GRID_COVER + GRID_TITLE_GAP + (pass ? GRID_TITLE_H : 0),
                      GRID_COVER, pass ? GRID_SUB_H : GRID_TITLE_H, 0);
    }
}

void grid_paint(void *canvas, grid_t *g, int first, int last, int origin_y, int view_h,
                grid_tile_t *(*tile_of)(void *, int), void *ctx) {
    grid_paint_base(canvas, g, first, last, 0, origin_y, view_h, tile_of, ctx);
}

/* Fills x0..x1 of the rows [y0, y1) of the window with colour c (cut to the window by hand). */
static void grid_fill(void *canvas, int x0, int x1, int y0, int y1, unsigned c, int view_h) {
    if (y0 < 0) y0 = 0;
    if (y1 > view_h) y1 = view_h;
    if (y1 <= y0 || x1 <= x0) return;
    ui_fill_color(canvas, c);
    canvas_fill_rect(canvas, x0, y0, x1 - x0, y1 - y0);
}

/* The y of list row r in the content: after the section headers above it when the page has them (g->az), else r * LIST_ROW_H. */
static int grid_row_y(const grid_t *g, int r) { return g->az ? az_row_y((const az_t *)g->az, r) : r * LIST_ROW_H; }

void grid_list_paint(void *canvas, grid_t *g, void *st_title, void *st_sub, int r0, int r1, int off, int view_h,
                     int press, int shift, int chev, grid_tile_t *(*tile_of)(void *, int), void *ctx) {
    int r, pass,
        inset =
            g->az
                ? az_inset((const az_t *)g->az)
                : 0; /* the A-Z rail's footprint (patch/azlist.c): hairline end, chevron and text end move left by it */
    if (chev && !g->chev) g->chev = m1_make_chevron();
    for (r = r0; r <= r1; ++r) {
        grid_tile_t *t = tile_of(ctx, r);
        int y = grid_row_y(g, r) - off;
        GRID_PRESS_FILL(canvas, g->win, press, t->album,
                        grid_fill(canvas, 0, GRID_LIST_W, y, y + LIST_ROW_H - 1, LIST_PRESS, view_h));
        grid_blit(canvas, g, t, LIST_ART_X + shift, y + LIST_ART_Y, view_h);
        grid_fill(canvas, LIST_TEXT_X + shift, LIST_HAIR_END - inset, y + LIST_ROW_H - 1, y + LIST_ROW_H, LIST_HAIR,
                  view_h);
        if (chev && !t->nochev && g->chev) { /* centred on the row above its hairline, cut to the window by hand */
            grid_blit_from(canvas, g->chev, 0, 0, POD_CHEV_W, POD_CHEV_H, LIST_CHEV_X - inset,
                           y + (LIST_ROW_H - 1 - POD_CHEV_H) / 2, view_h);
        }
    }
    for (
        pass = 0; pass < 2;
        ++pass) { /* titles, then subtitles: one text style at a time, cut at the view's edges by the scroll_view's clip */
        widget_prepare_text_style(pass ? st_sub : st_title, canvas);
        for (r = r0; r <= r1; ++r)
            grid_text(canvas, tile_of(ctx, r), pass, LIST_TEXT_X + shift + (pass ? tile_of(ctx, r)->subx : 0),
                      grid_row_y(g, r) - off +
                          (pass                   ? LIST_SUB_Y
                           : tile_of(ctx, r)->mid ? (LIST_ROW_H - LIST_TITLE_H) / 2
                                                  : LIST_TITLE_Y),
                      (chev && !tile_of(ctx, r)->nochev ? LIST_TEXT_W_CHEV
                       : tile_of(ctx, r)->markw         ? tile_of(ctx, r)->markw
                                                        : LIST_TEXT_W) -
                          shift - inset - (pass ? tile_of(ctx, r)->subx : 0),
                      pass ? LIST_SUB_H : LIST_TITLE_H, 0);
    }
}

int grid_mosaic_keys(void *songs, void *albums, unsigned *key, int *miss) {
    unsigned tried[16];
    char url[80];
    int n = songs ? (int)deque_size(songs) : 0, k, i, ntried = 0, nk = 0, nofile = 0;
    for (k = 0; k < n && k < PL_SCAN && nk < 4; ++k) {
        void *r = deque_at(songs, (unsigned)k);
        unsigned own = cc_album_key(r), c;
        for (i = 0; i < ntried && tried[i] != own; ++i) {
        }
        if (i < ntried) continue; /* a later song of an album looked at: its cover is in, or there is none */
        if (ntried < 16) tried[ntried++] = own;
        c = cc_cover_key(albums, own, cc_str(r, REC_ALBUM),
                         url); /* its own file, else the library album of that name's */
        if (!*url) {
            if (own) nofile = 1; /* a key without a file: the file may be written later */
            continue;
        }
        for (i = 0; i < nk && key[i] != c; ++i) {
        }
        if (i == nk) key[nk++] = c;
    }
    if (miss) *miss = nofile;
    return nk;
}
