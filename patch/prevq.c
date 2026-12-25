/* M1+ Music Previous Queue (docs/modules/prevq.md): the queue a new one replaced, back at the same song and second.
 *
 * Copyright (c) 2026 Xin. MIT licence (see LICENSE).
 *
 * pq_capture runs in mclLoadPlayList's hook (patch/shuffle.c sh_load_playlist) under the payload lock, before stock replaces the queue: it copies the queue that plays now into
 * the heap (at most PRQ_MAX songs round the playing one, each with its place before a Shuffle), and pq_flush writes the copy once the lock is let go. One card file, PRQ_FILE:
 *   M1PQ1\n
 *   L\t<row playing>\t<second>\n             (a local queue: then a line a song, in play order)
 *   <CUE start>\t<place before a Shuffle>\t<path>\n
 * or "S\t0\t0\n" for a server queue, whose rows (the power-off queue's rows, patch/ndresume.c: ids and tags, never an address or the login) are SBA_PREVQ_IDX, written first so
 * the text file names a whole pair. Written atomically (m1_card_write); a reader takes at most PRQ_FILE_MAX bytes and a damaged file is no previous queue. Not kept: a stream that
 * is not of the server signed in to (a radio station), the same queue loaded again (as big, the same first and last song), nothing playing.
 *
 * pq_restore (the Now Playing More sheet's Previous Queue row, patch/playmore.c) loads it the way a list play does (pod_open_player: the queue now playing becomes the previous one
 * in turn), in the order it had: pod_queue_keep_next keeps Shuffle from shuffling it again and gives Shuffle off the order before. The song starts at its second (pq_start in
 * mclStartPlayer's hook sets RESUME_POS, as patch/ndresume.c does). A local song must be in the library and on the card; a missing one is left out (the next one plays when the
 * playing one is gone).
 */
#include "offsets.inc"
#include "stock.h"
#include "common.h"
#include "covercache.h"
#include "entries.h"
#include "home.h"
#include "radio.h"
#include "sbnet.h"
#include "sbapi.h"
#include "sbsrc.h"
#include "songops.h"
#include "prevq.h"
#include "i18n.h"

#define PRQ_MAGIC "M1PQ1\n"

static struct {
    /* first (the tests' word): 1 from a pq_capture to its pq_flush (pq_take): any thread may load a queue (the boot resume, DLNA); the copy and the file are one thread's at a time */
    volatile int wr;
    int have; /* a previous queue is on the card: 0 unknown (looked at once), 1 yes, -1 no */
    int due; /* pq_capture made a copy for pq_flush */
    char head[48]; /* its text file's first two lines */
    char *text; /* its song lines (heap; none for a server queue) */
    unsigned len;
    sba_track_t *rows; /* a server queue's rows (heap; row 0 the state), and how many */
    unsigned nrows;
    int arm; /* pq_restore's song: it starts at asec (pq_start) */
    int acue, asec;
    char apath[PRQ_PATH];
} pq __attribute__((section(".scratch")));

static void pq_drop_copy(void) {
    free(pq.text);
    free(pq.rows);
    pq.text = (char *)0, pq.rows = (sba_track_t *)0, pq.len = pq.nrows = 0, pq.due = 0;
}

static int pq_same(void *a, void *b) {
    unsigned n = deque_size(a);
    return n == deque_size(b) && n && !strcmp(cc_str(deque_at(a, 0), REC_PATH), cc_str(deque_at(b, 0), REC_PATH)) &&
           !strcmp(cc_str(deque_at(a, n - 1), REC_PATH), cc_str(deque_at(b, n - 1), REC_PATH));
}

/* A decimal number at *s, *s moved past it. */
static unsigned pq_num(char **s) {
    unsigned v = 0;
    while (**s >= '0' && **s <= '9') v = v * 10 + (unsigned)(*(*s)++ - '0');
    return v;
}

static int pq_append(char **buf, unsigned *len, unsigned *cap, const char *s) {
    unsigned n = strlen(s);
    if (*len + n + 1 > *cap) {
        unsigned c = (*len + n + 1) * 2;
        char *b = c > PRQ_FILE_MAX ? (char *)0 : calloc(c, 1);
        if (!b) return 0;
        if (*buf) memcpy(b, *buf, *len + 1);
        free(*buf);
        *buf = b, *cap = c;
    }
    memcpy(*buf + *len, s, n + 1);
    *len += n;
    return 1;
}

static int pq_take(void) { return !__sync_lock_test_and_set(&pq.wr, 1); }

static void pq_capture_in(void *next, const unsigned *was) {
    void *cur = *(void **)PLAY_QUEUE, *rec;
    unsigned n = cur ? deque_size(cur) : 0, lo, hi, i, k = 0, cap = 0, len = 0, mine = ~0u;
    int at = mclGetPlayPos(), sec = 0, tlen = 0, server;
    char line[PRQ_PATH + 32], *buf = (char *)0;
    sba_track_t *t = (sba_track_t *)0;
    pq_drop_copy();
    if (home_off() || !n || at < 0 || (unsigned)at >= n || rd_owns_bar() || (next && pq_same(cur, next))) return;
    rec = deque_at(cur, (unsigned)at);
    server = sba_configured() && nr_ours(rec);
    if (!server && sbn_http_url(cc_str(rec, REC_PATH)))
        return; /* (a stream that is not ours: its address is never kept) */
    if (mclGetPlayTime(&sec, &tlen) == 0 || sec < 0 || (tlen > 0 && sec >= tlen)) sec = 0;
    lo = (unsigned)at > PRQ_BEFORE ? (unsigned)at - PRQ_BEFORE : 0;
    if (n > PRQ_MAX && lo > n - PRQ_MAX) lo = n - PRQ_MAX; /* (near the end: more of the songs before it) */
    hi = n - lo > PRQ_MAX ? lo + PRQ_MAX : n;
    if (server && !(t = calloc(hi - lo + 1, sizeof *t))) return;
    for (i = lo; i < hi; ++i) {
        void *r = deque_at(cur, i);
        const char *path = cc_str(r, REC_PATH);
        if (server) {
            sba_track_t *s = &t[k + 1];
            if (!nr_ours(r) || !sba_rec_row(I(r, REC_ID), s)) continue;
            if (i == (unsigned)at) t[0].track = k, mine = k;
            snprintf(s->title, sizeof s->title, "%s", cc_str(r, REC_TITLE));
            snprintf(s->artist, sizeof s->artist, "%s", cc_str(r, REC_ARTIST));
            snprintf(s->album, sizeof s->album, "%s", cc_str(r, REC_ALBUM));
            s->track = (unsigned)I(r, REC_TRACK), s->disc = (unsigned)I(r, REC_DISC),
            s->year = (unsigned)I(r, REC_YEAR);
            s->created = was ? was[i] : i;
            ++k;
            continue;
        }
        if (!path[0] || sbn_http_url(path) || strlen(path) >= PRQ_PATH || strchr(path, '\n') || strchr(path, '\t'))
            continue;
        if (i == (unsigned)at) mine = k;
        snprintf(line, sizeof line, "%d\t%u\t%s\n", I(r, REC_CUE_START), was ? was[i] : i, path);
        if (!pq_append(&buf, &len, &cap, line)) break;
        ++k;
    }
    if (mine == ~0u || (!server && i < hi)) { /* (the playing song not kept, or no room for a line) */
        free(buf);
        free(t);
        return;
    }
    if (server) {
        t[0].seconds = (unsigned)sec;
        pq.rows = t, pq.nrows = k + 1;
        snprintf(pq.head, sizeof pq.head, "%sS\t0\t0\n", PRQ_MAGIC);
    } else {
        pq.text = buf, pq.len = len;
        snprintf(pq.head, sizeof pq.head, "%sL\t%u\t%d\n", PRQ_MAGIC, mine, sec);
    }
    pq.due = 1;
}

int pq_capture(void *next, const unsigned *was) {
    if (!pq_take()) return 0; /* (another thread's copy is being written: this load keeps none) */
    pq_capture_in(next, was);
    return 1;
}

void pq_flush(int held) {
    int ok;
    if (!held) return;
    if (!pq.due) {
        __sync_lock_release(&pq.wr);
        return;
    }
    ok = !pq.rows || sba_prevq_save(pq.rows, pq.nrows) == SBA_OK;
    if (ok) ok = m1_card_write(CARD_DIR, PRQ_FILE, pq.head, strlen(pq.head), pq.text, pq.len) >= 0;
    if (ok) pq.have = 1;
    pq_drop_copy();
    __sync_lock_release(&pq.wr);
}

int pq_have(void) {
    if (!pq.have) pq.have = access(PRQ_FILE, F_OK) == 0 ? 1 : -1;
    return pq.have > 0;
}

void pq_start(void) {
    void *rec;
    if (!pq.arm) return;
    pq.arm = 0;
    rec = cc_playing();
    if (rec && pq.asec > 0 && I(rec, REC_CUE_START) == pq.acue && !strcmp(cc_str(rec, REC_PATH), pq.apath))
        *(volatile int *)RESUME_POS = pq.asec;
}

/* The order before a Shuffle, as ranks 0 .. n - 1 of the places kept (rows may be missing by now: always a permutation); NULL when it is the play order itself or no memory. */
static unsigned *pq_ranks(const unsigned *place, unsigned n) {
    unsigned *r, i, j, same = 1;
    for (i = 1; i < n; ++i)
        if (place[i] <= place[i - 1]) same = 0;
    if (same || !(r = calloc(n, sizeof *r))) return (unsigned *)0;
    for (i = 0; i < n; ++i)
        for (j = 0; j < n; ++j) r[i] += place[j] < place[i] || (place[j] == place[i] && j < i);
    return r;
}

static void pq_arm(void *rec, int sec) {
    const char *p = cc_str(rec, REC_PATH);
    pq.arm = strlen(p) < sizeof pq.apath;
    if (!pq.arm) return;
    memcpy(pq.apath, p, strlen(p) + 1);
    pq.acue = I(rec, REC_CUE_START), pq.asec = sec;
}

void pq_resume_at(void *rec, int sec) { pq_arm(rec, sec); }

/* A server queue back: 0 started, else what to say. */
static const char *pq_server(int sec_hint) {
    sba_tracks_t l;
    sba_track_t *t;
    unsigned n, at, i, *place;
    char local[PRQ_PATH];
    void *q;
    const char *why = "No previous queue";
    (void)sec_hint;
    if (!sba_configured() || sba_prevq_load(&l) < 2) {
        sba_free_tracks(&l);
        return why;
    }
    t = l.v + 1, n = (unsigned)l.n - 1;
    for (i = 0; i < n; ++i) {
        t[i].id[SBA_ID - 1] = t[i].cover[SBA_ID - 1] = t[i].album_id[SBA_ID - 1] = t[i].suffix[SBA_SUFFIX - 1] = 0;
        t[i].title[SBA_TEXT - 1] = t[i].artist[SBA_TEXT - 1] = t[i].album[SBA_TEXT - 1] = 0;
    }
    at = l.v[0].track < n ? l.v[0].track : 0;
    if (!sba_dl_path(t[at].id, local, sizeof local) && get_wifisignal() <= 0) {
        sba_free_tracks(&l);
        return "Connect to Wi-Fi first";
    }
    place = calloc(n, sizeof *place);
    for (i = 0; place && i < n; ++i) place[i] = t[i].created;
    q = sbs_queue_make(t, &n, &at);
    why = q ? (const char *)0 : "Can't play";
    if (q) {
        unsigned *r = place ? pq_ranks(place, n)
                            : (unsigned *)0; /* (sbs_queue_make keeps the rows' order: the places follow it) */
        pq_arm(deque_at(q, at), (int)l.v[0].seconds);
        pod_queue_keep_next(r);
        *(int *)G_CLASS_TYPE = CLASS_ALL_SONGS;
        pod_open_player(q, (int)at, CLASS_ALL_SONGS);
        deque_destroy(q);
    }
    free(place);
    sba_free_tracks(&l);
    return why;
}

/* A local queue back from the file's lines (text, NUL ended): the songs found in the library and on the card. 0 started, else what to say. */
static const char *pq_local(char *text, unsigned at0, int sec) {
    const char **paths;
    int *cue;
    unsigned *place, *idx, n = 0, m = 0, i, j, start, want = ~0u;
    char *s, *e;
    void *lib, *small = (void *)0, *queue = (void *)0, *saved;
    const char *why = "No previous queue";
    for (s = text; *s; ++s) n += *s == '\n';
    paths = calloc(n + 1, sizeof *paths), cue = calloc(n + 1, sizeof *cue), place = calloc(n + 1, sizeof *place),
    idx = calloc(n + 1, sizeof *idx);
    if (!paths || !cue || !place || !idx) {
        why = "Not enough memory";
        goto out;
    }
    for (
        s = text, n = 0; *s;
        s = e +
            1) { /* "<cue>\t<place>\t<path>": a line of another shape ends the list (a damaged file keeps what came before) */
        char *t1, *t2;
        e = strchr(s, '\n');
        if (!e) break;
        *e = 0;
        t1 = strchr(s, '\t'), t2 = t1 ? strchr(t1 + 1, '\t') : (char *)0;
        if (!t1 || !t2 || !t2[1]) break;
        cue[n] = atoi(s), place[n] = (t1++, pq_num(&t1)), paths[n] = t2 + 1;
        ++n;
    }
    if (!n) goto out;
    lib = dailymix_lib_rows(paths, n);
    if (!lib) {
        why = "Storage unavailable";
        goto out;
    }
    for (
        i = 0; i < n;
        ++i) { /* each line its record (the path and the CUE start: the tracks of one image share the path), a song on the card */
        unsigned nl = deque_size(lib);
        idx[i] = ~0u;
        for (j = 0; j < nl; ++j) {
            void *r = deque_at(lib, j);
            if (I(r, REC_CUE_START) == cue[i] && !strcmp(cc_str(r, REC_PATH), paths[i])) {
                idx[i] = j;
                break;
            }
        }
        if (idx[i] == ~0u || access(paths[i], F_OK)) continue;
        if (want == ~0u && i >= at0)
            want = m, sec = i == at0 ? sec : 0; /* (the playing song, or the next one on the card from the start) */
        idx[m] = idx[i], place[m] = place[i], paths[m] = paths[i], cue[m] = cue[i];
        ++m;
    }
    if (!m || want == ~0u) {
        dailymix_lib_done();
        goto out;
    }
    small = _create_deque("stSongInfo");
    if (small) queue = _create_deque("stSongInfo");
    if (queue) {
        void *pick;
        deque_init(small);
        deque_init(queue);
        for (i = 0; i < m; ++i) _deque_push_back(small, deque_at(lib, idx[i])); /* the queue's songs in its order */
        pick = deque_at(small, want);
        saved = *(void **)PDEQ_SHOWLIST;
        *(void **)PDEQ_SHOWLIST = small; /* loadSongList copies the shown list (patch/dailymix.c dm_queue_at) */
        *(int *)G_CLASS_TYPE = CLASS_ALL_SONGS;
        loadSongList(queue, cc_str(pick, REC_NAME), I(pick, REC_CUE_START), CLASS_ALL_SONGS);
        *(void **)PDEQ_SHOWLIST = saved;
        n = deque_size(queue);
        for (start = 0; start < n && (strcmp(cc_str(deque_at(queue, start), REC_PATH), paths[want]) ||
                                      I(deque_at(queue, start), REC_CUE_START) != cue[want]);
             ++start) {
        }
        if (start < n) {
            pq_arm(deque_at(queue, start), sec);
            pod_queue_keep_next(pq_ranks(place, m));
            pod_open_player(queue, (int)start, CLASS_ALL_SONGS);
            why = (const char *)0;
        } else
            why = "Can't play";
    } else
        why = "Not enough memory";
    if (queue) deque_destroy(queue);
    if (small) deque_destroy(small);
    dailymix_lib_done();
out:
    free(paths);
    free(cue);
    free(place);
    free(idx);
    return why;
}

void pq_restore(void) {
    unsigned n = 0, at = 0;
    int sec = 0;
    char kind = 0, *text = m1_read_file(PRQ_FILE, PRQ_FILE_MAX, &n), *body;
    const char *why = "No previous queue";
    if (text && n > sizeof PRQ_MAGIC && sbn_prefix(text, PRQ_MAGIC) &&
        (body = strchr(text + sizeof PRQ_MAGIC - 1, '\n')) != (char *)0) {
        char *h = text + sizeof PRQ_MAGIC - 1;
        kind = h[0];
        if (h[1] == '\t') {
            h += 2;
            at = pq_num(&h);
            if (*h == '\t') sec = atoi(h + 1);
        }
        if (sec < 0) sec = 0;
        if (kind == 'L')
            why = pq_local(body + 1, at, sec);
        else if (kind == 'S')
            why = pq_server(sec);
    }
    free(text);
    if (why) {
        if (!strcmp(why, "No previous queue")) pq.have = -1;
        pod_toast(TR(why));
    }
}
