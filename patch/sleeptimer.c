/* M1+ Music Sleep Timer page (docs/modules/sleeptimer.md): the state behind our page's check rows. A row picked on our page stays checked while its timer counts down (the pick is remembered in .scratch).
 *
 * The state is stock's own, the two words systemset/powermanager_page's view_sleep keeps: the byte sleepflag (the switch) and the word sleep_time, the seconds left. Stock's Power page stays reachable under
 * All System Settings and reads the same two words. Nothing of ours is saved: stock saves nothing either (no config key; the timer is gone at the next boot). The setters store what stock's handlers store, in
 * their order (tools/pod_pins.py SLEEPTIMER_PINS), and nothing else: the switch (0x4aa540) xors the byte and zeroes the word, Back (0x4a9c30) stores (hours * 60 + minutes) * 60; neither calls a save or
 * reset_poweroptions_timer. stock's own handlers need their widgets for the refresh, so they are not called.
 *
 * End of Track and End of Album (rows ST_TRACK, ST_ALBUM) are ours: no stock word, nothing saved. They turn stock's timer off and pause the music when the playing track (or the
 * last track of its album) ends by itself (st_end_watch, from every idle pass). */
#include "offsets.inc"
#include "stock.h"
#include "entries.h"
#include "home.h"
#include "common.h"
#include "covercache.h"
#include "i18n.h"

#define SLEEP_N \
    9 /* the rows: Off, six times, End of Track, End of Album (tools/pod_pages.py SLEEP_VALUES, SLEEP_SECONDS, SLEEP_ENDS) */
#define ST_TIMES 7 /* rows 0 .. 6 are stock's timer */
#define ST_TRACK 7
#define ST_ALBUM 8
#define ST_END_SLACK \
    3 /* a track change with at most this many seconds left on the watched track is its natural end; more is a skip */
#define ST_RECENT_MS \
    10000u /* st_end_recent: the Album End card (patch/albumend.c) is not for music a Sleep Timer ended this long ago */
#define ST_LEFT_FAR 0x7fffffff /* the watched track's seconds left before the first look */
#define ST_ALBUM_MAX 128
#define ST_PLAYING 2 /* mclGetPlayStatus() while playing */
#define ST_STOPPED 1

#define sleep_flag (*(volatile unsigned char *)SLEEP_FLAG)
#define sleep_time (*(volatile int *)SLEEP_TIME)

static const int st_secs[ST_TIMES] = {0, 900, 1800, 2700, 3600, 5400, 7200}; /* what each row leaves in the word */

/* End of Track / End of Album, armed (zero-initialised .scratch: off). mode: 0, ST_TRACK or ST_ALBUM; pos: the queue position being watched; left: its seconds left at the
 * last look; album: the album of the track it was armed on (End of Album: a natural end onto a track of the same album goes on). */
static struct {
    int mode, pos, left;
    unsigned done_ms; /* when End of Track / End of Album last ended the music (or saw the queue end), 0 never */
    char album[ST_ALBUM_MAX];
} st_end __attribute__((section(".scratch")));

static void st_end_take(int pos) {
    void *rec = cc_playing();
    const char *a = rec ? cc_str(rec, REC_ALBUM) : "";
    unsigned i;
    st_end.pos = pos, st_end.left = ST_LEFT_FAR;
    for (i = 0; a && a[i] && i < ST_ALBUM_MAX - 1; ++i) st_end.album[i] = a[i];
    st_end.album[i] = 0;
}

static int st_end_same_album(void) {
    void *rec = cc_playing();
    const char *a = rec ? cc_str(rec, REC_ALBUM) : "";
    unsigned i;
    if (!a || !a[0] || !st_end.album[0]) return 0; /* no album tag: each track is its own */
    for (i = 0; i < ST_ALBUM_MAX - 1 && a[i] && a[i] == st_end.album[i]; ++i) {
    }
    return a[i] == st_end.album[i] || (i == ST_ALBUM_MAX - 1 && !st_end.album[i]);
}

/* The idle pass (patch/radio.c rd_auto_change), on the UI thread: nothing while not armed. The watched track's seconds left are noted at each look; when the queue
 * moves on, a change with ST_END_SLACK seconds or fewer left is the track's own end: End of Track pauses, End of Album pauses when the new track is of another
 * album (else it watches that one). A change with more left is the user's skip: the new track is watched instead (End of Album takes its album). The queue stopping
 * at its end disarms with nothing to pause. */
void st_end_watch(void) {
    int pos, cur = 0, total = 0;
    if (!st_end.mode) return;
    pos = mclGetPlayPos();
    if (pos == st_end.pos) {
        if (mclGetPlayTime(&cur, &total) && total > 0 && cur >= 0) st_end.left = total - cur;
        if (mclGetPlayStatus() == ST_STOPPED && st_end.left <= ST_END_SLACK)
            st_end.mode = 0, st_end.done_ms = time_now_ms() | 1; /* the queue ended: nothing plays on */
        return;
    }
    if (st_end.left > ST_END_SLACK) { /* skipped: watch the track the user went to */
        st_end_take(pos);
        return;
    }
    if (st_end.mode == ST_ALBUM && st_end_same_album()) {
        st_end.pos = pos, st_end.left = ST_LEFT_FAR;
        return;
    }
    st_end.mode = 0, st_end.done_ms = time_now_ms() | 1;
    if (mclGetPlayStatus() == ST_PLAYING) playpause_quick_click();
}

/* End of Track / End of Album is armed (its watch may not have seen the end yet), or ended the music in the last ST_RECENT_MS. */
int st_end_recent(void) { return st_end.mode || (st_end.done_ms && time_now_ms() - st_end.done_ms < ST_RECENT_MS); }

/* A Sleep Timer is set: stock's counting down, or End of Track / End of Album armed (the status bar's moon, the Control Center's tile and card). */
int st_running(void) { return st_end.mode || (sleep_flag != 0 && sleep_time > 0); }

/* The Control Center card's sub line for an armed End of Track / Album; NULL for none (it shows the time left). */
const char *st_end_name(void) {
    return st_end.mode == ST_TRACK   ? TR("End of Track")
           : st_end.mode == ST_ALBUM ? TR("End of Album")
                                     : (const char *)0;
}

/* The row picked on our page and the word as last seen (zero-initialised .scratch): the word counts down, so the picked row stays checked while the word only goes down; 0: none remembered. */
static struct {
    int row;
    int last;
} st_pick __attribute__((section(".scratch")));

/* The row to check: 0 Off while stock's byte is 0. A row picked on our page stays checked while 0 < the word <= the last seen word (the same timer counting down); a word above it or 0 is another timer (set on
 * stock's Power page) or the end, and the pick is forgotten. Without a pick: a time while the word is exactly that time, else -1. A time set on stock's page that is lower than the last seen word cannot be told
 * from the countdown and keeps the old check. */
int st_choice(void) {
    int i, t = sleep_time;
    if (st_end.mode) return st_end.mode;
    if (!sleep_flag) {
        st_pick.row = 0;
        return 0;
    }
    if (st_pick.row) {
        if (t > 0 && t <= st_pick.last) {
            st_pick.last = t;
            return st_pick.row;
        }
        st_pick.row = 0;
    }
    for (i = 1; i < ST_TIMES; i++)
        if (t == st_secs[i]) return i;
    return -1;
}

/* Choose a row as stock's page does. Off is the switch while it is on: the byte xor 1 (0), the word 0. A time from Off is the switch (the byte 1, the word 0), then the selectors' store, the word in seconds;
 * from a running timer it is the selectors' store alone. Nothing is saved and no countdown call is made, as in stock. 0, or -1 for a row there is not. */
int st_set(int v) {
    if (v < 0 || v >= SLEEP_N) return -1;
    st_end.mode = 0;
    if (v >=
        ST_TIMES) { /* End of Track / Album: stock's timer off as its switch turns it off, then ours armed on the track playing now */
        st_pick.row = 0;
        if (sleep_flag) {
            sleep_flag = 0;
            sleep_time = 0;
        }
        st_end_take(mclGetPlayPos());
        st_end.mode = v;
        return 0;
    }
    if (v == 0) {
        st_pick.row = 0;
        if (!sleep_flag) return 0;
        sleep_flag = 0;
        sleep_time = 0;
        return 0;
    }
    if (!sleep_flag) {
        sleep_flag = 1;
        sleep_time = 0;
    }
    sleep_time = st_secs[v];
    st_pick.row = v;
    st_pick.last = st_secs[v];
    return 0;
}

/* Time Left: the seconds left as H:MM, rounded up to the next minute (59 s reads 0:01), language-free. 1 while a timer runs (the byte on and the word above 0), else 0 and an empty text. */
int st_left_text(char *buf, unsigned n) {
    int t = sleep_time, m;
    const char *end = st_end_name();
    buf[0] = 0;
    if (end) {
        snprintf(buf, n, "%s", end);
        return 1;
    }
    if (!sleep_flag || t <= 0) return 0;
    m = (t + 59) / 60;
    snprintf(buf, n, "%d:%02d", m / 60, m % 60);
    return 1;
}

/* The page's own refresh timer, added when the window opens and removed with it (and while it is in the background): the countdown moves a second at a time, the text is read again every ST_MS. */
#define ST_MS 4000
static struct {
    void *win;
    int page;
    unsigned timer;
} st __attribute__((section(".scratch")));

static int st_tick(const void *timer) {
    (void)timer;
    if (!st.win) return RET_OK;
    pod_page_refresh(st.page);
    return RET_REPEAT;
}

static void st_stop(void) { m1_timer_stop(&st.timer); }

/* The generic page's own destroy and foreground handlers (patch/m1plus.c on_page_gone, on_page_fg) call these two; only the background event is bound here. */
void st_gone(void) {
    st_stop();
    st.win = (void *)0;
}

void st_front(void) {
    if (st.win && !st.timer) st.timer = timer_add(st_tick, (void *)0, ST_MS);
}

static int st_on_background(void *ctx, void *e) {
    (void)e;
    if (ctx == st.win) st_stop();
    return RET_OK;
}

void st_opened(void *win, int page) {
    st_stop();
    st.win = win;
    st.page = page;
    if (!widget_on(win, EVT_WINDOW_TO_BG, st_on_background, win)) {
        st.win = (void *)0; /* no timer: the page still follows each choice and each return to the front */
        return;
    }
    st.timer = timer_add(st_tick, (void *)0, ST_MS);
}
