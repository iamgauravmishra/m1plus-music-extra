/* A server queue kept over a power-off (docs/modules/ndkeep.md "Over a power-off").
 *
 * Copyright (c) 2026 Xin. MIT licence (see LICENSE).
 *
 * Stock's Resume (Playback Settings; Car Mode does the same) saves one song at power-off, its file name and path, and looks for it in the library at the next start. A server track is never found there, and its
 * path is the stream address with the login's token. So with a server track at the player the payload keeps the queue itself: nr_power_off (payload hook 54, stock's save_memoryplay_info call in into_poweroff)
 * writes the queue's server tracks, the one the player is on and its second to SBA_QUEUE_IDX on the card and deletes stock's record; nr_boot (home_boot, after stock's own resume found nothing) makes them the
 * player's queue again and opens Now Playing on the song, stopped, at its second. Nothing is sent to the server before Play: the Wi-Fi comes up some seconds after the start. Play then starts the song at that
 * second (nr_start, in mclStartPlayer's hook); any other song starts at its beginning. In Car Mode the song starts by itself once it can (nr_car_tick).
 *
 * The addresses are made again from the saved login, so neither the file nor stock's record holds one. Anything that fails leaves stock's behaviour: no queue at the next start.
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

#define memory_play (*(volatile int *)MEMORY_PLAY) /* Resume: 0 Off, 1 Track, 2 Location */
#define car_mode (*(volatile unsigned char *)CAR_MODE)
#define MEMORY_FILE "/mnt/data/memoryfile" /* stock's record (read_memory_from_file: no file, nothing resumes) */
#define ST_STOPPED 1 /* mclGetPlayStatus */
#define CLASS_SHOWN 0xff /* playing_page's class for the queue as it is: the page opens and starts nothing */
#define NR_CAR_MS 2000
#define NR_CAR_TRIES 150 /* Car Mode: 5 minutes for the Wi-Fi to come up */
#define NR_CAR_UP 2 /* checks in a row that see it: the address comes a moment after the signal */

static struct {
    int on; /* the queue nr_boot brought back is loaded and its song has not been started */
    int rec, sec; /* that song (REC_ID) and the second it starts at */
    int tries, up;
} nr __attribute__((section(".scratch")));

static int nr_wanted(void) { return memory_play || car_mode; }

void nr_clock(int sec, int len) {
    int *info = (int *)MCL_PLAYINFO;
    pthread_mutex_lock((void *)MCL_TIME_MUTEX);
    info[2] = len, info[3] = sec;
    pthread_mutex_unlock((void *)MCL_TIME_MUTEX);
}

/* ---------------------------------------------------------------------------
 * Power-off
 */

/* A track of the server signed in to now: its download, or a stream of that address (also Previous Queue's test, patch/prevq.c). */
int nr_ours(void *rec) {
    const char *path = cc_str(rec, REC_PATH), *url = sba_url();
    return sba_rec_track(I(rec, REC_ID))[0] &&
           (!sbn_http_url(path) || (sbn_prefix(path, url) && path[strlen(url)] == '/'));
}

/* The queue as rows of a cache file. Row 0 is the state: `track` the song the player is on (0 the first), `seconds` where it is. The tracks follow in the queue's order, `created` the place each had before a
 * Shuffle. A queue longer than SBA_QUEUE_MAX keeps that many rows from the playing one on, as a play does. 1 written. */
static int nr_save(void) {
    void *q = *(void **)PLAY_QUEUE;
    unsigned n = deque_size(q), at = (unsigned)mclGetPlayPos(), cap = n < SBA_QUEUE_MAX ? n : SBA_QUEUE_MAX, i, k = 0;
    int sec = nr.sec, len, ok = 0;
    sba_track_t *t;
    if (!sba_configured() || !nr_ours(deque_at(q, at)) || !(t = calloc(cap + 1, sizeof *t))) return 0;
    for (i = at > n - cap ? n - cap : n > cap ? at : 0; i < n && k < cap; ++i) {
        void *rec = deque_at(q, i);
        sba_track_t *r = &t[k + 1];
        if (!nr_ours(rec) || !sba_rec_row(I(rec, REC_ID), r)) continue;
        if (i == at) t[0].track = k, ok = 1;
        snprintf(r->title, sizeof r->title, "%s", cc_str(rec, REC_TITLE));
        snprintf(r->artist, sizeof r->artist, "%s", cc_str(rec, REC_ARTIST));
        snprintf(r->album, sizeof r->album, "%s", cc_str(rec, REC_ALBUM));
        r->track = (unsigned)I(rec, REC_TRACK), r->disc = (unsigned)I(rec, REC_DISC),
        r->year = (unsigned)I(rec, REC_YEAR);
        r->created = pod_queue_was(i);
        ++k;
    }
    if (!nr.on && ((mclGetPlayStatus() == ST_STOPPED && !nd_holding()) || !mclGetPlayTime(&sec, &len)))
        sec = 0; /* (a queue that has ended leaves its clock at the end) */
    t[0].seconds = sec > 0 ? (unsigned)sec : 0;
    ok = ok && sba_queue_save(t, k + 1) == SBA_OK;
    free(t);
    return ok;
}

/* Payload hook 54. The newest record wins: a server queue saved deletes stock's record, a song stock saves deletes the queue's. Stock saves nothing for a stopped player; a server queue is saved then too (one that
 * came back and was never started, one that ended). A stream is never left to stock, which would write its address. */
void nr_power_off(void) {
    void *rec = cc_playing();
    if (home_off()) {
        save_memoryplay_info();
        return;
    }
    if (rd_owns_bar()) nr_clock(0, 0); /* a station had the player last: its clock is not the song's */
    if (nr_wanted() && rec && sba_rec_track(I(rec, REC_ID))[0]) {
        int saved = nr_save();
        if (!saved) sba_queue_forget();
        if (saved || sbn_http_url(cc_str(rec, REC_PATH))) {
            unlink(MEMORY_FILE);
            return;
        }
    } else if (!nr_wanted() || (rec && mclGetPlayStatus() != ST_STOPPED))
        sba_queue_forget();
    save_memoryplay_info();
}

/* ---------------------------------------------------------------------------
 * Start
 */

/* Car Mode: Play, once the song can start (a download at once, a stream when the Wi-Fi is up). Given up when something else was started or loaded, Car Mode went off, or the Wi-Fi never came. */
static int nr_car_tick(const void *timer) {
    void *rec = cc_playing();
    (void)timer;
    if (!nr.on || !rec || !car_mode || mclGetPlayStatus() != ST_STOPPED || ++nr.tries > NR_CAR_TRIES) return RET_REMOVE;
    if (sbn_http_url(cc_str(rec, REC_PATH))) {
        nr.up = get_wifisignal() > 0 ? nr.up + 1 : 0;
        if (nr.up < NR_CAR_UP) return RET_REPEAT;
    }
    play_pause_music();
    return RET_REMOVE;
}

/* The order before a Shuffle, from the places saved with the rows: ranks 0 .. n - 1 (rows may be missing by now), so always a permutation. Heap, NULL for no memory. */
static unsigned *nr_order(const sba_track_t *t, unsigned n) {
    unsigned *was = calloc(n, sizeof *was), i, j;
    for (i = 0; was && i < n; ++i)
        for (j = 0; j < n; ++j) was[i] += t[j].created < t[i].created || (t[j].created == t[i].created && j < i);
    return was;
}

/* home_boot, in the guard's path. A file on the card is not trusted to end its strings. */
void nr_boot(void) {
    struct {
        void *dq;
        int idx, cls, mode;
    } page = {(void *)0, 0, CLASS_SHOWN, 0};
    void *q = *(void **)PLAY_QUEUE;
    sba_tracks_t l;
    sba_track_t *t;
    unsigned n, i, at, sec, len;
    char song[SBA_ID];
    if (!nr_wanted() || (q && deque_size(q)) || !sba_configured()) return;
    if (sba_queue_load(&l) < 2) {
        sba_free_tracks(&l);
        return;
    }
    t = l.v + 1, n = (unsigned)l.n - 1;
    for (i = 0; i < n; ++i) {
        t[i].id[SBA_ID - 1] = t[i].cover[SBA_ID - 1] = t[i].album_id[SBA_ID - 1] = t[i].suffix[SBA_SUFFIX - 1] = 0;
        t[i].title[SBA_TEXT - 1] = t[i].artist[SBA_TEXT - 1] = t[i].album[SBA_TEXT - 1] = 0;
    }
    at = l.v[0].track < n ? l.v[0].track : 0;
    memcpy(song, t[at].id, sizeof song);
    q = sbs_queue_make(t, &n, &at);
    if (q) {
        len = t[at].seconds, sec = l.v[0].seconds;
        if ((memory_play != 2 && !car_mode) || (len && sec >= len) || strcmp(song, t[at].id))
            sec = 0; /* Track: from its beginning, as is the next song when this one's file is gone */
        nr.rec = I(deque_at(q, at), REC_ID);
        pod_queue_load_kept(q, (int)at, CLASS_ALL_SONGS, pod_shuffle_on() ? nr_order(t, n) : (unsigned *)0);
        deque_destroy(q);
        *(int *)G_CLASS_TYPE = CLASS_ALL_SONGS;
        get_id3info();
        nr_clock((int)sec, (int)len);
        nr.sec = (int)sec, nr.on = 1, nr.tries = nr.up = 0;
        page.idx = (int)at;
        navigator_to_with_context("playing_page", &page);
        if (car_mode) timer_add(nr_car_tick, (void *)0, NR_CAR_MS);
    }
    sba_free_tracks(&l);
}

/* mclStartPlayer's hook, any thread: the first start after nr_boot. mclStartPlayer takes the word and clears it. */
void nr_start(void) {
    void *rec;
    if (!nr.on) return;
    nr.on = 0;
    rec = cc_playing();
    if (rec && I(rec, REC_ID) == nr.rec && nr.sec > 0) *(volatile int *)RESUME_POS = nr.sec;
}

/* Another queue was loaded: its songs start at their beginning, the same song too. */
void nr_drop(void) { nr.on = 0; }
