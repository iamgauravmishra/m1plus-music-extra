/* M1+ Music Album End card (docs/modules/albumend.md): when an album played to its end stops, Now Playing's More sheet opens on its end page.
 *
 * Copyright (c) 2026 Xin. MIT licence (see LICENSE).
 *
 * ae_watch runs on Now Playing's lit tick (patch/nowplaying.c np_work_lit, with the page in front): it notes the playing row and its seconds left; when the player has stopped on the
 * row it last saw playing with AEND_SLACK seconds or fewer left, the queue's last row, it is an album's end when every row (2 .. AEND_MAX of them) is a local song of one album
 * (cc_album_key, a non-empty album tag). The card is not for: Continue Playing on (the next album plays instead, patch/nextalbum.c), Shuffle or a Repeat mode (stock goes on
 * by itself: Repeat wins), a Sleep Timer that ended the music (st_end_recent, patch/sleeptimer.c), the screen off (the lit tick only), another page in front. Then ae_watch
 * answers 1 once, and Now Playing taps its own More button: the sheet's init (patch/playmore.c) takes the end page with ae_take. The page's rows: the album's name ("%s has
 * ended"), Play Again (the queue from its first row), More by the artist (that artist's other album nearest in year, played from its first song) and Something Similar (about
 * MIX_SONGS songs of the album's genre, then of years within AE_SIM_YEARS, weighted by the skip weights). ae_prep reads both when the sheet opens: bounded queries through
 * stock's song query and row callback (the dm_rows way: *pdeq_showlist, which the page under Now Playing draws from, is not touched), on the UI thread, as every caller of
 * that path is (its result deque is stock's one global).
 */
#include "offsets.inc"
#include "stock.h"
#include "common.h"
#include "covercache.h"
#include "home.h"
#include "podcasts.h"
#include "sbnet.h"
#include "nextalbum.h"
#include "entries.h"
#include "albumend.h"
#include "prevq.h"
#include "skips.h"
#include "songops.h"
#include "home.h"

#define AE_PLAYING 2 /* mclGetPlayStatus */
#define AE_STOPPED 1

static struct {
    int seen; /* a row was seen playing: pos, and its seconds left at that look */
    int pos, left;
    unsigned
        ms; /* time_now_ms of that look: a stop seen later than AEND_LOOK_MS after it is not this page's to show (it was not in front) */
    int want; /* the end page is asked for: the next playmore init takes it */
} aend __attribute__((section(".scratch")));

/* Every row a local song of the one album of row 0. */
static int ae_one_album(void *q, unsigned n) {
    unsigned key = 0, i;
    for (i = 0; i < n; ++i) {
        void *r = deque_at(q, i);
        const char *path = cc_str(r, REC_PATH), *alb = cc_str(r, REC_ALBUM);
        unsigned k;
        if (*path != '/' || pc_is_path(path) || bk_is_path(path) || !alb || !*alb) return 0;
        k = cc_album_key(r);
        if (!k || (i && k != key)) return 0;
        key = k;
    }
    return 1;
}

int ae_watch(void) {
    int pos = mclGetPlayPos(), status = mclGetPlayStatus(), cur = 0, total = 0, seen = aend.seen;
    void *q;
    unsigned n;
    if (status == AE_PLAYING) {
        aend.seen = mclGetPlayTime(&cur, &total) && total > 0 && cur >= 0;
        aend.pos = pos, aend.left = total - cur, aend.ms = time_now_ms();
        return 0;
    }
    aend.seen = 0;
    if (!seen || status != AE_STOPPED || aend.pos != pos || aend.left > AEND_SLACK ||
        time_now_ms() - aend.ms > AEND_LOOK_MS)
        return 0;
    if (access(KILL_SD, F_OK) == 0 || na_setting() != NA_OFF || pod_shuffle_on() || mclGetPlayMode() != 0 ||
        st_end_recent())
        return 0;
    q = *(void **)PLAY_QUEUE;
    n = q ? deque_size(q) : 0;
    if (n < 2 || n > AEND_MAX || pos != (int)n - 1 || !ae_one_album(q, n)) return 0;
    aend.want = 1;
    return 1;
}

/* ---- More by and Something Similar (ae_prep) */
#define AE_NAME 256
static struct {
    char *sim[MIX_SONGS]; /* Something Similar's paths, in play order (heap) */
    unsigned nsim;
    char album
        [AE_NAME]; /* More by: the other album ("" none), its year (0 none), its songs' cc_album_key, its cover's file:// url ("" none) */
    int year;
    unsigned key;
    char url[80];
} aes __attribute__((section(".scratch")));

static void ae_put(char **o, const char *s) {
    while (*s) *(*o)++ = *s++;
}

static void ae_putq(char **o, const char *s) { /* (quotes doubled: inside '...') */
    for (; *s; ++s) {
        if (*s == '\'') *(*o)++ = '\'';
        *(*o)++ = *s;
    }
}

static void ae_putd(char **o, int v) {
    char b[12];
    unsigned n = 0, u = v < 0 ? 0u - (unsigned)v : (unsigned)v;
    if (v < 0) *(*o)++ = '-';
    do b[n++] = (char)('0' + u % 10), u /= 10;
    while (u);
    while (n) *(*o)++ = b[--n];
}

/* Stock's song rows of sql (toolsQueryDbTable with the song row callback, through the Library filter): stock's tools deque, NULL when none; the caller clears it (ae_done). */
static void *ae_query(const char *sql) {
    void *dq = toolsQueryDbTable(STOCK_DB_PATH, sql, STOCK_SONG_ROW, 0) >= 0 ? *(void **)PDEQ_TOOLS_TMP : (void *)0;
    return dq && deque_size(dq) ? dq : (void *)0;
}

static void ae_done(void) {
    void *d = *(void **)PDEQ_TOOLS_TMP;
    if (d) deque_clear(d);
}

static int ae_local(void *r) {
    const char *p = cc_str(r, REC_PATH);
    return *p == '/' && !pc_is_path(p) && !bk_is_path(p) && !I(r, REC_CUE_START) && !I(r, REC_CUE_END);
}

static int ae_year(void *r) {
    int y = I(r, REC_YEAR);
    return y >= 1000 && y <= 2999 ? y : 0;
}

/* The artist's other album nearest in year (any of them when the ended one has no year): one song row of it, then its name, year, key and cover. */
static void ae_moreby(const char *alb, const char *who, int year) {
    char *sql = (char *)calloc(320 + 2 * (strlen(alb) + strlen(who)), 1), *o = sql;
    void *rows;
    unsigned key;
    if (!sql) return;
    ae_put(&o, "select * from songtable where (songer='");
    ae_putq(&o, who);
    ae_put(&o, "' COLLATE NOCASE and ifnull(album,'')<>'' and album<>'");
    ae_putq(&o, alb);
    ae_put(&o, "' COLLATE NOCASE and fileurl like '/%') order by ");
    if (year) {
        ae_put(&o, "abs((ifnull(year,0)+0)-");
        ae_putd(&o, year);
        ae_put(&o, "), ");
    }
    ae_put(&o, "random() limit 1");
    rows = ae_query(sql);
    free(sql);
    if (rows && ae_local(deque_at(rows, 0))) {
        void *r = deque_at(rows, 0);
        const char *a = cc_str(r, REC_ALBUM);
        unsigned i;
        for (i = 0; a[i] && i < AE_NAME - 1; ++i) aes.album[i] = a[i];
        aes.album[i] = 0;
        aes.year = ae_year(r), aes.key = cc_album_key(r);
    }
    ae_done();
    if (aes.album[0] && !aes.key) aes.album[0] = 0;
    if (aes.album[0] && (key = cc_album_rep_key(aes.album)) && !cc_url(aes.url, key)) aes.url[0] = 0;
}

static int ae_has(const char *p) {
    unsigned i;
    for (i = 0; i < aes.nsim; ++i)
        if (!strcmp(aes.sim[i], p)) return 1;
    return 0;
}

/* Songs of rows (random order) into Something Similar: first each with its skip weight's chance, then the rest, until MIX_SONGS. */
static void ae_pick(void *rows) {
    unsigned char used[AE_SIM_POOL];
    unsigned n = rows ? deque_size(rows) : 0, pass, i;
    if (n > AE_SIM_POOL) n = AE_SIM_POOL;
    memset(used, 0, sizeof used);
    for (pass = 0; pass < 2; ++pass)
        for (i = 0; i < n && aes.nsim < MIX_SONGS; ++i) {
            void *r = deque_at(rows, i);
            const char *p = cc_str(r, REC_PATH);
            if (used[i]) continue;
            if (!ae_local(r) || ae_has(p)) {
                used[i] = 1;
                continue;
            }
            if (!pass && pod_rand(100) >= sk_weight(cc_fnv(FNV_SEED, p))) continue;
            if (!(aes.sim[aes.nsim] = strdup(p))) return;
            ++aes.nsim, used[i] = 1;
        }
}

/* Something Similar: songs of the ended album's genre (its first song's style tag), then of years within AE_SIM_YEARS, never of the album itself. */
static void ae_similar(const char *alb, const char *path, int year) {
    unsigned cap = 480 + 2 * strlen(alb) + 2 * strlen(path);
    char *sql = (char *)calloc(cap, 1), *o, *mid;
    if (!sql) return;
    o = sql;
    ae_put(&o, "select * from songtable where (album<>'");
    ae_putq(&o, alb);
    ae_put(&o, "' COLLATE NOCASE and fileurl like '/%' and ");
    mid = o;
    ae_put(&o, "ifnull(style,'')<>'' and style=(select style from songtable where fileurl='");
    ae_putq(&o, path);
    ae_put(&o, "' limit 1)) order by random() limit ");
    ae_putd(&o, AE_SIM_POOL);
    ae_pick(ae_query(sql));
    ae_done();
    if (year && aes.nsim < MIX_SONGS) {
        o = mid;
        ae_put(&o, "abs((ifnull(year,0)+0)-");
        ae_putd(&o, year);
        ae_put(&o, ")<=");
        ae_putd(&o, AE_SIM_YEARS);
        ae_put(
            &o,
            " and not (ifnull(style,'')<>'' and ifnull(style,'')=ifnull((select style from songtable where fileurl='");
        ae_putq(&o, path);
        ae_put(&o, "' limit 1),''))) order by random() limit ");
        ae_putd(&o, AE_SIM_POOL);
        *o = 0;
        ae_pick(ae_query(sql));
        ae_done();
    }
    free(sql);
}

void ae_prep(void) {
    void *t = cc_playing();
    char alb[AE_NAME], who[AE_NAME], path[AE_NAME];
    unsigned i;
    for (i = 0; i < aes.nsim; ++i) free(aes.sim[i]);
    memset(&aes, 0, sizeof aes);
    if (!t || !ae_local(t)) return;
    snprintf(alb, sizeof alb, "%s", cc_str(t, REC_ALBUM));
    snprintf(who, sizeof who, "%s", cc_str(t, REC_ARTIST));
    snprintf(path, sizeof path, "%s", cc_str(t, REC_PATH));
    if (!alb[0]) return;
    if (who[0]) ae_moreby(alb, who, ae_year(t));
    ae_similar(alb, path, ae_year(t));
}

const char *ae_moreby_album(void) { return aes.album[0] ? aes.album : (const char *)0; }
int ae_moreby_year(void) { return aes.year; }
const char *ae_moreby_url(void) { return aes.url; }
unsigned ae_similar_count(void) { return aes.nsim >= AE_SIM_MIN ? aes.nsim : 0; }
int ae_similar_play(void) {
    return aes.nsim ? dailymix_play_paths((const char *const *)aes.sim, aes.nsim, (const char *)0, 0) : -1;
}

/* More by's album from its first song, in the album page's order (stock's getMusicByAlbum: disc, then track), the songs of other artists' albums of that name left out. -1: nothing started. */
int ae_album_play(const char *album, unsigned key, const char *path, int cue, int sec) {
    void *rows, *small = (void *)0, *queue = (void *)0, *saved, *pick;
    unsigned n, i, m = 0, start, *idx;
    int r = -1;
    if (!album || !album[0] || getMusicByAlbum(album) < 0) return -1;
    rows = *(void **)PDEQ_TOOLS_TMP;
    n = rows ? deque_size(rows) : 0;
    idx = n ? (unsigned *)calloc(n, sizeof *idx) : (unsigned *)0;
    for (i = 0; idx && i < n; ++i) {
        void *row = deque_at(rows, i);
        if (cc_album_key(row) == key && access(cc_str(row, REC_PATH), F_OK) == 0) idx[m++] = i;
    }
    if (m) small = _create_deque("stSongInfo");
    if (small) queue = _create_deque("stSongInfo");
    if (queue) {
        deque_init(small);
        deque_init(queue);
        for (i = 0; i < m; ++i) _deque_push_back(small, deque_at(rows, idx[i]));
        for (i = 0; path && i < m &&
                    (strcmp(cc_str(deque_at(small, i), REC_PATH), path) || I(deque_at(small, i), REC_CUE_START) != cue);
             ++i) {
        }
        if (!path || i == m) i = 0, sec = 0; /* (that song gone: the album from its first) */
        pick = deque_at(small, i);
        saved = *(void **)PDEQ_SHOWLIST;
        *(void **)PDEQ_SHOWLIST = small; /* loadSongList copies the shown list (patch/dailymix.c dm_queue_at) */
        *(int *)G_CLASS_TYPE = CLASS_ALL_SONGS;
        loadSongList(queue, cc_str(pick, REC_NAME), I(pick, REC_CUE_START), CLASS_ALL_SONGS);
        *(void **)PDEQ_SHOWLIST = saved;
        n = deque_size(queue);
        for (start = 0; start < n && (strcmp(cc_str(deque_at(queue, start), REC_PATH), cc_str(pick, REC_PATH)) ||
                                      I(deque_at(queue, start), REC_CUE_START) != I(pick, REC_CUE_START));
             ++start) {
        }
        if (start < n) {
            if (sec > 0) pq_resume_at(deque_at(queue, start), sec);
            pod_set_in_order_for_queue();
            pod_open_player(queue, (int)start, CLASS_ALL_SONGS);
            r = 0;
        }
    }
    if (queue) deque_destroy(queue);
    if (small) deque_destroy(small);
    free(idx);
    ae_done();
    return r;
}

int ae_moreby_play(void) { return ae_album_play(aes.album, aes.key, (const char *)0, 0, 0); }

int ae_take(void) {
    int w = aend.want;
    aend.want = 0;
    return w;
}

void ae_again(void) {
    void *q = *(void **)PLAY_QUEUE;
    if (q && deque_size(q)) start_playqueue(0);
}
