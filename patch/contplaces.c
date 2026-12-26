/* Continue albums and playlists on Home (docs/modules/contplaces.md): the last CP_MAX albums and playlists left part-way, the newest first, as a row of cards under the heading
 * "Continue": each the cover, the album or playlist, the song and its second, a thin progress bar and a play disc. A tap on a card plays it again from that song and second.
 *
 * Copyright (c) 2026 Xin. MIT licence (see LICENSE).
 *
 * Keeping. cpl_capture runs in mclLoadPlayList's hook (patch/shuffle.c sh_load_playlist) under the payload lock, beside Previous Queue's pq_capture (patch/prevq.c), before stock
 * replaces the queue: it copies only the playing song's fields into memory, and cpl_flush writes the card file once the lock is let go. The queue left is a PLAYLIST when the last
 * play the payload saw was one (cpl_playlist_played, from patch/plmeta.c plm_played: the Playlists rows, a pinned playlist, the Songs page of one) and no queue has loaded since
 * (pod_play_serial unchanged); else an ALBUM when it is 2 .. CP_ALBUM_MAX local songs (not podcasts or books) whose cover keys (cc_album_key) are all one, with an album tag. Not kept: in
 * the first song before CP_EARLY_S, an album at its last song stopped or with fewer than CP_END_S to go (it ended), anything else (a stream, the radio, a mix, a server queue). A place
 * left goes first; the same album or playlist further down goes; the queue about to load drops its own album (an album played again is not left). A playlist played drops its own.
 *
 * One card file, CPL_FILE (written atomically with m1_card_write, at most CP_FILE_MAX bytes read; any line of another shape and the whole file is none):
 *   M1CP1\n
 *   <a|p>\t<playlist id>\t<cover key 8 hex>\t<row>\t<rows>\t<second>\t<length>\t<CUE start>\t<album or playlist>\t<song>\t<path>\n     (the newest first)
 *
 * The section (tools/pod_ui.py contp(): pod_contp, hidden and insensitive in the asset; Settings > Home Screen > Sections orders it and its switch CONTP_FILE hides it) reads the file once a
 * boot on a timer CP_OPEN_MS after Home opens and keeps it in memory (cpl_flush and cpl_forget keep the copy current); a cover a tick of the same timer. A swipe sideways moves the row (the
 * list's sliding is held, patch/scroll.c m1_lift_sv) and it eases to a card; a tap plays the card's place: an album through patch/albumend.c ae_album_play (its songs on the card, disc
 * then track), a playlist through its Songs list (so_play, the play mode as it is), the song found by its path and CUE start (gone: the first, from its start), at its second (prevq.c
 * pq_resume_at). Then the place goes. Not found: "Not found", the card stays. No audio path of its own.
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
#include "podcasts.h"
#include "radio.h"
#include "sbnet.h"
#include "songops.h"
#include "albumend.h"
#include "prevq.h"
#include "plmeta.h"
#include "scroll.h"

#define CP_MAGIC "M1CP1\n"

typedef struct {
    char kind; /* 'a' an album, 'p' a playlist */
    int plid; /* the playlist's stock id (0 for an album) */
    unsigned key, at, n; /* the playing song's cover key, its row, the queue's rows */
    int sec, len, cue; /* its second, its length (0 unknown), its CUE start */
    char name[CP_NAME], title[CP_NAME], path[CP_PATH];
} cpl_ent_t;

/* The places, across Home windows (read once a boot), and the one cpl_capture made for cpl_flush. */
static struct {
    /* first (the tests' word): 1 while one thread changes the places or writes the file (cpl_take); any thread may load a queue (the boot resume, DLNA), and two
     * writers would share the file's temporary name */
    volatile int wr;
    int read, n;
    unsigned rev; /* moves with every change */
    cpl_ent_t e[CP_MAX];
    int due; /* pend is to go first */
    unsigned drop; /* the cover key of the album about to load (0 none): its place goes */
    cpl_ent_t pend;
    int pl_id, pl_have; /* the last playlist played (pl_have), the play serial it was at */
    unsigned pl_serial;
    char pl_name[CP_NAME];
} cps __attribute__((section(".scratch")));

/* The writer's flag, never waited for: 1 taken; 0 another thread holds it (its change and write go ahead, this one's is skipped). */
static int cpl_take(void) { return !__sync_lock_test_and_set(&cps.wr, 1); }
static void cpl_give(void) { __sync_lock_release(&cps.wr); }

static struct {
    void *win, *sec, *row, *sv, *st_title, *st_sub, *bmp[2];
    unsigned timer, rev, t0;
    int bw; /* the width bmp was baked at */
    int fg, on, shown, gok, press, down, drag, lock, slide, x0, y0, pos, pos0, from, to;
    unsigned tkey[CP_MAX]; /* the key each tile's cover was made for (0: none made) */
    m1_tap_t tap;
    grid_t g;
} cp __attribute__((section(".scratch")));

int contplaces_setting(void) { return set_read(CONTP_FILE, '1') != '0'; }

int contplaces_toggle(void) {
    int next = !contplaces_setting();
    return home_write_atomic(CONTP_FILE, next ? "1\n" : "0\n") == 0 ? next : -1;
}

/* ---- the file */

/* s into out (size bytes), cut on a UTF-8 boundary; 0 when it holds a tab or a newline (it could not be read back). */
static int cpl_copy(char *out, unsigned size, const char *s) {
    unsigned n = 0;
    while (s[n] && n + 1 < size) {
        if (s[n] == '\t' || s[n] == '\n') return 0;
        ++n;
    }
    if (s[n] && strchr(s + n, '\t')) return 0;
    if (s[n] && strchr(s + n, '\n')) return 0;
    while (s[n] && n && ((unsigned char)s[n] & 0xc0) == 0x80) --n; /* (cut: not inside a character) */
    memcpy(out, s, n);
    out[n] = 0;
    return 1;
}

static int cpl_num(const char **p, int *out, char end) {
    const char *s = *p;
    int v = 0, n = 0, neg = *s == '-';
    if (neg) ++s;
    for (; *s >= '0' && *s <= '9'; ++s, ++n) {
        if (n == 9) return 0;
        v = v * 10 + (*s - '0');
    }
    if (!n || *s != end) return 0;
    *out = neg ? -v : v, *p = s + 1;
    return 1;
}

static int cpl_hex(const char **p, unsigned *out, char end) {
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

static int cpl_field(const char **p, char *out, unsigned size, char end) {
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

/* One line into e; 0 when it has another shape. */
static int cpl_line(const char **p, cpl_ent_t *e) {
    const char *s = *p;
    int at, n;
    memset(e, 0, sizeof *e);
    if ((s[0] != 'a' && s[0] != 'p') || s[1] != '\t') return 0;
    e->kind = s[0], s += 2;
    if (!cpl_num(&s, &e->plid, '\t') || !cpl_hex(&s, &e->key, '\t') || !cpl_num(&s, &at, '\t') ||
        !cpl_num(&s, &n, '\t') || !cpl_num(&s, &e->sec, '\t') || !cpl_num(&s, &e->len, '\t') ||
        !cpl_num(&s, &e->cue, '\t') || !cpl_field(&s, e->name, sizeof e->name, '\t') ||
        !cpl_field(&s, e->title, sizeof e->title, '\t') || !cpl_field(&s, e->path, sizeof e->path, '\n'))
        return 0;
    if (at < 0 || n <= 0 || at >= n || e->sec < 0 || e->len < 0 || !e->key || !e->name[0] || e->path[0] != '/')
        return 0;
    e->at = (unsigned)at, e->n = (unsigned)n;
    *p = s;
    return 1;
}

/* The file into cps (a fresh read: a card swap never carries places over); a missing, long or damaged one is none. */
__attribute__((noinline)) void cpl_load(void) {
    unsigned n = 0;
    char *buf = m1_read_file(CPL_FILE, CP_FILE_MAX + 1, &n);
    const char *p = buf;
    cps.read = 1, cps.n = 0, ++cps.rev;
    if (!buf) return;
    if (n <= CP_FILE_MAX && sbn_prefix(p, CP_MAGIC)) {
        p += sizeof CP_MAGIC - 1;
        while (*p && cps.n < CP_MAX && cpl_line(&p, &cps.e[cps.n])) cps.n++;
        if (*p) cps.n = 0; /* (a damaged line, or more than CP_MAX: none) */
    }
    free(buf);
}

/* cps onto the card (atomic); 0 when it was written. */
static int cpl_save(void) {
    char *buf = (char *)calloc(CP_FILE_MAX, 1), *o = buf;
    int i, r;
    if (!buf) return -1;
    o += snprintf(o, 16, "%s", CP_MAGIC);
    for (i = 0; i < cps.n; ++i) {
        const cpl_ent_t *e = &cps.e[i];
        o += snprintf(o, (unsigned)(buf + CP_FILE_MAX - o), "%s\t%d\t%x\t%u\t%u\t%d\t%d\t%d\t%s\t%s\t%s\n",
                      e->kind == 'a' ? "a" : "p", e->plid, e->key, e->at, e->n, e->sec, e->len, e->cue, e->name,
                      e->title, e->path);
        if (o >= buf + CP_FILE_MAX) {
            free(buf);
            return -1;
        }
    }
    r = m1_card_write(CARD_DIR, CPL_FILE, buf, (unsigned)(o - buf), (const void *)0, 0) >= 0 ? 0 : -1;
    free(buf);
    return r;
}

static int cpl_same(const cpl_ent_t *a, char kind, unsigned key, int plid, const char *name) {
    return a->kind == kind && (kind == 'a' ? a->key == key : a->plid == plid && !strcmp(a->name, name));
}

/* The places of that album (kind 'a', key) or playlist ('p', plid, name) out of cps; 1 when one went. */
static int cpl_drop(char kind, unsigned key, int plid, const char *name) {
    int i, j, gone = 0;
    for (i = j = 0; i < cps.n; ++i)
        if (cpl_same(&cps.e[i], kind, key, plid, name))
            gone = 1;
        else
            cps.e[j++] = cps.e[i];
    cps.n = j;
    return gone;
}

/* ---- keeping */

static int cpl_local(void *r) {
    const char *p = cc_str(r, REC_PATH);
    return *p == '/' && !sbn_http_url(p) && !pc_is_path(p) && !bk_is_path(p);
}

/* The queue q as one album: the cover key its rows share (0: not one album). */
static unsigned cpl_album_of(void *q) {
    unsigned n = q ? deque_size(q) : 0, i, key;
    void *r;
    if (n < 2 || n > CP_ALBUM_MAX) return 0;
    r = deque_at(q, 0);
    if (!cpl_local(r) || !cc_str(r, REC_ALBUM)[0]) return 0;
    key = cc_album_key(r);
    for (i = 1; i < n; ++i) {
        r = deque_at(q, i);
        if (!cpl_local(r) || cc_album_key(r) != key) return 0;
    }
    return key;
}

static void cpl_capture_in(void *next) {
    void *cur = *(void **)PLAY_QUEUE, *rec;
    unsigned n = cur ? deque_size(cur) : 0, key;
    int at = mclGetPlayPos(), sec = 0, tlen = 0, pl;
    cpl_ent_t *e = &cps.pend;
    cps.due = 0;
    cps.drop = next && next != cur ? cpl_album_of(next) : 0;
    if (home_off() || !n || at < 0 || (unsigned)at >= n || rd_owns_bar()) return;
    rec = deque_at(cur, (unsigned)at);
    if (!cpl_local(rec)) return;
    if (mclGetPlayTime(&sec, &tlen) == 0 || sec < 0) sec = 0, tlen = 0;
    if (tlen < 0) tlen = 0;
    if (tlen && sec > tlen) sec = tlen;
    if (at == 0 && sec < CP_EARLY_S) return; /* (left in its first seconds) */
    pl = cps.pl_have && cps.pl_serial == pod_play_serial();
    key = cc_album_key(rec);
    if (!pl) {
        if (!next || cpl_album_of(cur) != key) return;
        if ((unsigned)at == n - 1 && (!sec || (tlen && tlen - sec < CP_END_S))) return; /* (the album ended) */
    }
    memset(e, 0, sizeof *e);
    e->kind = pl ? 'p' : 'a', e->plid = pl ? cps.pl_id : 0, e->key = key;
    e->at = (unsigned)at, e->n = n, e->sec = sec, e->len = tlen, e->cue = I(rec, REC_CUE_START);
    if (!cpl_copy(e->name, sizeof e->name, pl ? cps.pl_name : cc_str(rec, REC_ALBUM)) ||
        !cpl_copy(e->title, sizeof e->title,
                  cc_str(rec, REC_TITLE)[0] ? cc_str(rec, REC_TITLE) : cc_str(rec, REC_NAME)) ||
        strlen(cc_str(rec, REC_PATH)) >= sizeof e->path || !cpl_copy(e->path, sizeof e->path, cc_str(rec, REC_PATH)) ||
        !e->name[0])
        return;
    cps.due = 1;
}

int cpl_capture(void *next) {
    if (!cpl_take()) return 0; /* (another thread's load is being kept: this one keeps nothing) */
    cpl_capture_in(next);
    return 1;
}

static void cpl_flush_in(void) {
    int changed;
    if (!cps.due && !cps.drop) return;
    cpl_load();
    changed = cps.drop && cpl_drop('a', cps.drop, 0, "");
    if (cps.due) {
        cpl_ent_t *e = &cps.pend;
        int i;
        cpl_drop(e->kind, e->key, e->plid, e->name);
        if (cps.n == CP_MAX) cps.n--;
        for (i = cps.n; i > 0; --i) cps.e[i] = cps.e[i - 1];
        cps.e[0] = *e, cps.n++;
        changed = 1;
    }
    cps.due = 0, cps.drop = 0;
    if (changed) {
        ++cps.rev;
        cpl_save(); /* (not written: the copy in memory stands for this boot) */
    }
}

void cpl_flush(int held) {
    if (!held) return;
    cpl_flush_in();
    cpl_give();
}

void cpl_playlist_played(int id, const char *name) {
    if (!name || !cpl_copy(cps.pl_name, sizeof cps.pl_name, name) || !cps.pl_name[0]) {
        cps.pl_have = 0;
        return;
    }
    cps.pl_id = id, cps.pl_have = 1, cps.pl_serial = pod_play_serial();
    if (home_off() || !cpl_take()) return;
    cpl_load();
    if (cpl_drop('p', 0, id, cps.pl_name)) {
        ++cps.rev;
        cpl_save();
    }
    cpl_give();
}

/* ---- playing a place */

/* The playlist's songs (its stock list, the id and the name as the Playlists list has them) from the place's song at its second; -1 nothing started. */
static int cpl_play_playlist(const cpl_ent_t *e) {
    void *list;
    unsigned n, i;
    int found = 0;
    if (loadLocalClassList(CLASS_PLAYLISTS) <= 0) return -1;
    list = *(void **)PDEQ_PLAYLIST;
    n = list ? deque_size(list) : 0;
    for (i = 0; i < n && !found; ++i) {
        void *r = deque_at(list, i);
        found = I(r, REC_DISC) == e->plid && !strcmp(cc_str(r, REC_TITLE), e->name);
    }
    if (!found) return -1;
    *(int *)(CLASSINFO + CLASSINFO_ARG) = e->plid;
    if (loadLocalClassList(CLASS_PLAYLIST_SONGS) <= 0) return -1;
    list = *(void **)PDEQ_SHOWLIST;
    n = list ? deque_size(list) : 0;
    if (!n) return -1;
    for (i = 0; i < n &&
                (strcmp(cc_str(deque_at(list, i), REC_PATH), e->path) || I(deque_at(list, i), REC_CUE_START) != e->cue);
         ++i) {
    }
    if (i == n)
        i = 0; /* (that song gone: the playlist from its first) */
    else if (e->sec > 0)
        pq_resume_at(deque_at(list, i), e->sec);
    *(int *)G_CLASS_TYPE = CLASS_PLAYLIST_SONGS;
    if (so_play(CLASS_PLAYLIST_SONGS, list, (int)i, SO_KEEP, pod_open_player) != 0) return -1;
    plm_played(e->plid, e->name); /* its Last Played (patch/plmeta.c); its place goes */
    return 0;
}

/* Card i played again: its place goes. */
__attribute__((noinline)) int cpl_resume(int i) {
    cpl_ent_t e;
    int r;
    if (!cps.read) {
        if (!cpl_take()) return -1;
        cpl_load();
        cpl_give();
    }
    if (i < 0 || i >= cps.n) return -1;
    e = cps.e[i];
    r = e.kind == 'a' ? ae_album_play(e.name, e.key, e.path, e.cue, e.sec) : cpl_play_playlist(&e);
    if (r < 0) {
        pod_toast(TR("Not found"));
        return -1;
    }
    if (!cpl_take()) return 0; /* (another thread writes the places: this one stays) */
    if (cpl_drop(e.kind, e.key, e.plid, e.name)) {
        ++cps.rev;
        cpl_save();
    }
    cpl_give();
    return 0;
}

/* ---- the row */

/* A card's width: one place is as wide as the other Home cards; two or more are narrower, so the next one shows. */
static int cpl_w(void) { return cps.n > 1 ? CP_W_N : CP_W; }
static int cpl_step(void) { return cpl_w() + CP_GAP; }

/* The card bitmaps (w x CP_H): the settings card's grey (pressed: CP_PRESS lighter) with BHC_R corners, the white play disc and its dark glyph, in the alpha. */
static void *cpl_bake(int down, int w) {
    void *b = bitmap_create_ex(w, CP_H, w * 4, BITMAP_RGBA8888);
    unsigned *px;
    int x, y;
    if (!b) return b;
    px = (unsigned *)bitmap_lock_buffer_for_write(b);
    if (!px || bitmap_get_line_length(b) != (unsigned)(w * 4)) {
        if (px) bitmap_unlock_buffer(b);
        bitmap_destroy(b);
        return (void *)0;
    }
    for (y = 0; y < CP_H; ++y)
        for (x = 0; x < w; ++x) {
            double a = 1, dx = x + 0.5 - (w - CP_DISC_DX), dy = y + 0.5 - CP_DISC_CY, d, cov;
            unsigned g = down ? 28 + CP_PRESS : 28, c;
            int sx, sy, in = 0;
            if ((x < BHC_R || x >= w - BHC_R) && (y < BHC_R || y >= CP_H - BHC_R)) {
                double cx = x + 0.5 - (x < BHC_R ? BHC_R : w - BHC_R),
                       cy = y + 0.5 - (y < BHC_R ? BHC_R : CP_H - BHC_R);
                d = BHC_R - __builtin_sqrt(cx * cx + cy * cy) + 0.5;
                a = d < 0 ? 0 : d > 1 ? 1 : d;
            }
            c = g;
            d = CP_DISC_R - __builtin_sqrt(dx * dx + dy * dy) + 0.5; /* the disc's coverage */
            cov = d < 0 ? 0 : d > 1 ? 1 : d;
            if (cov > 0) c = (unsigned)(g + ((down ? 0xd8 : 0xf2) - (double)g) * cov + 0.5);
            for (sy = 0; sy < 4; ++sy) /* the glyph: a triangle 12 x 14, one px right of the centre, 4 x 4 samples */
                for (sx = 0; sx < 4; ++sx) {
                    double px_ = dx + (sx - 1.5) / 4 - 1, py = dy + (sy - 1.5) / 4;
                    in += px_ >= -5 && px_ <= 7 && (py < 0 ? -py : py) <= (7 - px_) * 7 / 12;
                }
            if (in) c = (unsigned)(c + (0x1c - (double)c) * in / 16 + 0.5);
            px[y * w + x] = (unsigned)(a * 255 + 0.5) << 24 | c << 16 | c << 8 | c;
        }
    bitmap_unlock_buffer(b);
    return b;
}

static void cpl_text(void *canvas, void *st, const char *utf8, int x, int y, int w, int h) {
    unsigned t[CP_NAME + 24];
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

static int cpl_max_pos(void) {
    int m = (cps.n - 1) * cpl_step() + cpl_w() - CP_W; /* the last card's right edge on CP_X + CP_W */
    return m > 0 ? m : 0;
}

static int cpl_on_paint(void *ctx, void *e) {
    void *canvas = e ? *(void **)((char *)e + EVENT_PAINT_CANVAS) : (void *)0;
    int i, src[4], dst[4], cw = cpl_w(), tw = cw - CP_TEXT_X - CP_TEXT_END, bw = cw - CP_TEXT_X - CP_PAD;
    char sub[CP_NAME + 24];
    (void)ctx;
    if (!canvas || !cp.win || !cp.shown) return RET_OK;
    for (i = 0; i < cps.n; ++i) {
        const cpl_ent_t *c = &cps.e[i];
        int x = CP_X + i * (cw + CP_GAP) - cp.pos, w;
        void *b = cp.bw != cw ? (void *)0 : cp.bmp[cp.press == i && cp.bmp[1] ? 1 : 0];
        if (x + cw <= 0 || x >= SH_W) continue;
        if (b) {
            src[0] = src[1] = 0, src[2] = cw, src[3] = CP_H;
            dst[0] = x, dst[1] = 0, dst[2] = cw, dst[3] = CP_H;
            canvas_draw_image(canvas, b, src, dst);
        }
        if (cp.gok && cp.g.tiles[i].art == 1)
            grid_blit(canvas, &cp.g, &cp.g.tiles[i], x + CP_PAD, CP_PAD, 0);
        else {
            canvas_set_fill_color(canvas, CN_TRACK_RGB);
            canvas_fill_rect(canvas, x + CP_PAD, CP_PAD, CP_ART, CP_ART);
        }
        cpl_text(canvas, cp.st_title, c->name, x + CP_TEXT_X, CP_TITLE_Y, tw, CP_TITLE_H);
        snprintf(sub, sizeof sub, "%s \xc2\xb7 %d:%02d", c->title, c->sec / 60, c->sec % 60);
        cpl_text(canvas, cp.st_sub, sub, x + CP_TEXT_X, CP_SUB_Y, tw, CP_SUB_H);
        w = (int)(((double)c->at + (c->len > 0 ? (double)c->sec / c->len : 0)) * bw / c->n + 0.5);
        if (w < CP_BAR_H) w = CP_BAR_H;
        if (w > bw) w = bw;
        canvas_set_fill_color(canvas, CN_TRACK_RGB);
        canvas_fill_rect(canvas, x + CP_TEXT_X, CP_BAR_Y, bw, CP_BAR_H);
        canvas_set_fill_color(canvas, CP_BAR_RGB);
        canvas_fill_rect(canvas, x + CP_TEXT_X, CP_BAR_Y, w, CP_BAR_H);
    }
    return RET_OK;
}

/* The section as the switch and the places say: shown with a place, else hidden and insensitive (menu_contp); the row back at its start when the places changed. */
static void cpl_apply(void) {
    int want = cp.on && cps.read && cps.n > 0 && !home_off();
    if (cp.rev != cps.rev) {
        cp.rev = cps.rev;
        cp.pos = cp.from = cp.to = 0;
    }
    if (cp.bw != cpl_w()) { /* one place and two or more draw different widths: bake again */
        if (cp.bmp[0]) bitmap_destroy(cp.bmp[0]);
        if (cp.bmp[1]) bitmap_destroy(cp.bmp[1]);
        cp.bmp[0] = cp.bmp[1] = (void *)0, cp.bw = cpl_w();
    }
    if (want && !cp.bmp[0]) cp.bmp[0] = cpl_bake(0, cp.bw);
    if (want != cp.shown) menu_contp(cp.win, want);
    cp.shown = want;
    if (want) widget_invalidate_force(cp.row, (void *)0);
}

static void cpl_kick(unsigned ms);

/* The next cover to make: a card whose tile was made for another key; -1 none. */
static int cpl_stale(void) {
    int i;
    if (!cp.gok) return -1;
    for (i = 0; i < cps.n; ++i)
        if (cp.tkey[i] != cps.e[i].key) return i;
    return -1;
}

static unsigned cpl_ease(unsigned dt, unsigned len) {
    unsigned left;
    if (dt >= len) return 256;
    left = (len - dt) * 256 / len;
    return 256 - left * left / 256 * left / 256;
}

/* One tick: the file once a boot, the settle's frame, one cover. */
__attribute__((noinline)) int cpl_tick(const void *timer) {
    int i, more = 0;
    (void)timer;
    cp.timer = 0;
    if (!cp.win || !cp.fg) return RET_REMOVE;
    if (!cps.read) {
        if (!cpl_take()) { /* another thread writes them: they are read on a later tick */
            cpl_kick(CP_OPEN_MS);
            return RET_REMOVE;
        }
        cpl_load();
        cpl_give();
    }
    cpl_apply();
    if (!cp.shown) return RET_REMOVE;
    if (cp.from != cp.to && !cp.drag) {
        unsigned dt = time_now_ms() - cp.t0, e = cpl_ease(dt, CP_SETTLE_MS);
        cp.pos = cp.from + (cp.to - cp.from) * (int)e / 256;
        if (e >= 256 || dt >= 4 * CP_SETTLE_MS) cp.pos = cp.from = cp.to;
        widget_invalidate_force(cp.row, (void *)0);
        more = cp.from != cp.to;
    }
    if (!cp.down && !more && (i = cpl_stale()) >= 0) {
        char url[80];
        grid_tile_t *t = &cp.g.tiles[i];
        grid_free_art(t);
        grid_art_url(&cp.g, t, cc_url(url, cps.e[i].key));
        cp.tkey[i] = cps.e[i].key;
        widget_invalidate_force(cp.row, (void *)0);
        more = cpl_stale() >= 0;
    }
    if (more || cp.down) cpl_kick(CP_TICK_MS);
    return RET_REMOVE;
}

static void cpl_kick(unsigned ms) {
    if (!cp.timer && cp.win && cp.fg && cp.on) cp.timer = timer_add(cpl_tick, (void *)0, ms);
}

static void cpl_go(int i) {
    int max = cpl_max_pos(), to;
    if (i < 0) i = 0;
    if (i > cps.n - 1) i = cps.n - 1;
    to = i * cpl_step();
    cp.from = cp.pos, cp.to = to > max ? max : to, cp.t0 = time_now_ms();
    cpl_kick(CP_TICK_MS);
}

/* ---- touch */

static int cpl_card_at(int x) {
    int st = cpl_step(), off = x + cp.pos - CP_X, i = off / st;
    if (off < 0 || i >= cps.n || off - i * st >= cpl_w()) return -1;
    return i;
}

static void cpl_lock(int on) {
    if (on && !cp.lock && cp.sv) {
        cp.slide = widget_get_prop_int(cp.sv, "yslidable", 1);
        widget_set_prop_int(cp.sv, "yslidable", 0);
        m1_lift_sv = cp.sv;
        cp.lock = 1;
    } else if (!on && cp.lock) {
        cp.lock = 0;
        if (m1_lift_sv == cp.sv) m1_lift_sv = (void *)0;
        widget_set_prop_int(cp.sv, "yslidable", cp.slide);
    }
}

static void cpl_pressed(int i) {
    if (cp.press == i) return;
    cp.press = i;
    if (i >= 0 && !cp.bmp[1] && cp.bw == cpl_w()) cp.bmp[1] = cpl_bake(1, cp.bw);
    widget_invalidate_force(cp.row, (void *)0);
}

static int cpl_on_down(void *ctx, void *e) {
    int pt[2];
    (void)ctx;
    cp.down = cp.drag = 0;
    if (!e || !cp.win || !cp.shown) return RET_OK;
    grid_ev_local(cp.row, e, pt);
    eb_cancel(); /* (no Left-edge Back from the row) */
    cp.down = 1, cp.x0 = pt[0], cp.y0 = pt[1], cp.pos0 = cp.pos;
    cp.from = cp.to = cp.pos; /* a settle stops under the finger */
    m1_tap_at(&cp.tap, e);
    cpl_pressed(cpl_card_at(pt[0]));
    return RET_OK;
}

static int cpl_on_move(void *ctx, void *e) {
    int pt[2], dx, dy, max = cpl_max_pos();
    (void)ctx;
    if (!cp.down || !e) return RET_OK;
    grid_ev_local(cp.row, e, pt);
    dx = pt[0] - cp.x0, dy = pt[1] - cp.y0;
    if (!cp.drag && max > 0 && (dx > CP_DRAG_PX || dx < -CP_DRAG_PX) && (dx < 0 ? -dx : dx) > (dy < 0 ? -dy : dy)) {
        cp.drag = 1;
        cpl_lock(1);
        cpl_pressed(-1);
    }
    if (!cp.drag) return RET_OK;
    cp.pos = cp.pos0 - dx;
    if (cp.pos < 0) cp.pos /= 3; /* past the ends: a third of the finger */
    if (cp.pos > max) cp.pos = max + (cp.pos - max) / 3;
    widget_invalidate_force(cp.row, (void *)0);
    return RET_OK;
}

static int cpl_nearest(void) { return (cp.pos + cpl_step() / 2) / cpl_step(); }

static int cpl_on_up(void *ctx, void *e) {
    int was = cp.down, dragged = cp.drag, i = cp.press;
    (void)ctx;
    cp.down = cp.drag = 0;
    cpl_lock(0);
    cpl_pressed(-1);
    if (!was || !cp.win || !cp.shown) return RET_OK;
    if (dragged) {
        int moved = cp.pos - cp.pos0, at = (cp.pos0 + cpl_step() / 2) / cpl_step();
        cpl_go(moved > CP_SNAP_PX ? at + 1 : moved < -CP_SNAP_PX ? at - 1 : cpl_nearest());
        return RET_OK;
    }
    if (i >= 0 && e && m1_tap_near(&cp.tap, e)) cpl_resume(i);
    return RET_OK;
}

static int cpl_on_abort(void *ctx, void *e) {
    (void)ctx;
    (void)e;
    if (!cp.win) return RET_OK;
    if (cp.drag) cpl_go(cpl_nearest());
    cp.down = cp.drag = 0;
    cpl_lock(0);
    cpl_pressed(-1);
    return RET_OK;
}

/* ---- the window */

static void cpl_stop(void) {
    cpl_lock(0);
    m1_timer_stop(&cp.timer);
    if (cp.bmp[0]) bitmap_destroy(cp.bmp[0]);
    if (cp.bmp[1]) bitmap_destroy(cp.bmp[1]);
    if (cp.gok) grid_free(&cp.g);
    memset(&cp, 0, sizeof cp); /* (the places stay for the next Home) */
    cp.press = -1;
}

static int cpl_on_destroy(void *ctx, void *e) {
    (void)e;
    if (ctx == cp.win) cpl_stop();
    return RET_OK;
}

static int cpl_on_background(void *ctx, void *e) {
    (void)e;
    if (!cp.win || ctx != cp.win) return RET_OK;
    cp.fg = 0;
    cp.down = cp.drag = 0;
    cpl_lock(0);
    cpl_pressed(-1);
    return RET_OK;
}

static int cpl_on_foreground(void *ctx, void *e) {
    (void)e;
    if (!cp.win || ctx != cp.win) return RET_OK;
    cp.fg = 1;
    cp.on = contplaces_setting();
    cpl_apply();
    cpl_kick(CP_OPEN_MS);
    return RET_OK;
}

/* The Home instance of the menu is up (patch/home.c): the section bound, places read this boot shown at once, the file and the covers on the timer. Any widget or registration
 * missing: no row. */
void contplaces_start(void *win) {
    if (!win) return;
    if (cp.win) cpl_stop();
    cp.press = -1;
    cp.sec = widget_lookup(win, "pod_contp", 1);
    cp.row = widget_lookup(win, "pod_cp_row", 1);
    cp.st_title = widget_lookup(win, "pod_cp_title", 1);
    cp.st_sub = widget_lookup(win, "pod_cp_sub", 1);
    cp.sv = widget_lookup(win, "pod_scrollview", 1); /* (none: no lock) */
    if (!cp.sec || !cp.row || !cp.st_title || !cp.st_sub) {
        memset(&cp, 0, sizeof cp);
        cp.press = -1;
        return;
    }
    cp.win = win, cp.fg = 1, cp.rev = cps.rev;
    if (!widget_on(win, EVT_DESTROY, cpl_on_destroy, win) ||
        !widget_on(win, EVT_WINDOW_TO_BG, cpl_on_background, win) ||
        !widget_on(win, EVT_WINDOW_TO_FG, cpl_on_foreground, win) ||
        !widget_on(cp.row, EVT_AFTER_PAINT, cpl_on_paint, (void *)0) ||
        !widget_on(cp.row, EVT_POINTER_DOWN, cpl_on_down, (void *)0) ||
        !widget_on(cp.row, EVT_POINTER_MOVE, cpl_on_move, (void *)0) ||
        !widget_on(cp.row, EVT_POINTER_UP, cpl_on_up, (void *)0) ||
        !widget_on(cp.row, EVT_POINTER_ABORT, cpl_on_abort, (void *)0)) {
        cpl_stop();
        return;
    }
    cp.gok = grid_init(&cp.g, win, CP_MAX, CP_ART, CP_ART_R);
    if (cp.gok)
        grid_shape(&cp.g, CP_ART, CP_ART_R, 1);
    else
        grid_free(&cp.g);
    cp.on = contplaces_setting();
    cpl_apply();
    cpl_kick(CP_OPEN_MS);
}
