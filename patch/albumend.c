/* M1+ Music Album End card (docs/modules/albumend.md): when an album played to its end stops, Now Playing's More sheet opens on its end page.
 *
 * Copyright (c) 2026 Xin. MIT licence (see LICENSE).
 *
 * ae_watch runs on Now Playing's lit tick (patch/nowplaying.c np_work_lit, with the page in front): it notes the playing row and its seconds left; when the player has stopped on the
 * row it last saw playing with AEND_SLACK seconds or fewer left, the queue's last row, it is an album's end when every row (2 .. AEND_MAX of them) is a local song of one album
 * (cc_album_key, a non-empty album tag). The card is not for: Continue Playing on (the next album plays instead, patch/nextalbum.c), Shuffle or a Repeat mode (stock goes on
 * by itself: Repeat wins), a Sleep Timer that ended the music (st_end_recent, patch/sleeptimer.c), the screen off (the lit tick only), another page in front. Then ae_watch
 * answers 1 once, and Now Playing taps its own More button: the sheet's init (patch/playmore.c) takes the end page with ae_take. The page's rows: the album's name ("%s has
 * ended"), Play Again (the queue from its first row), More by the artist (the artist's page: Look up artist) and Shuffle Songs (the library, as the Shuffle page's row).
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

int ae_take(void) {
    int w = aend.want;
    aend.want = 0;
    return w;
}

void ae_again(void) {
    void *q = *(void **)PLAY_QUEUE;
    if (q && deque_size(q)) start_playqueue(0);
}
