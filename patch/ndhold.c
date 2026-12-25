/* A Navidrome stream that fails keeps its place and goes on by itself (docs/modules/ndkeep.md "A stream that fails").
 *
 * Copyright (c) 2026 Xin. MIT licence (see LICENSE).
 *
 * Stock takes every end of a song for its end, so without Wi-Fi a queue of streams runs through in seconds, or stops at the "File Not Found" dialog. Here a failure of the server stream at the player is told from
 * its end: it cannot be opened (hciplayer's marker, nd_take from patch/songops.c), it ends well before its length, or its clock stands still. The queue then stays on the song, and the server is asked for it
 * (sba_check_track) before anything is started: when it has the song, that starts again at its second; no Wi-Fi or no answer waits for them, with the player stopped at that second, so that Play goes on there
 * too; a song the server does not have, or that fails again all the same, is left out.
 *
 *   NONE  no trouble                       ASK   the question is out; the player looks as before
 *   HOLD  stopped at the place, waiting    TRY   started again; the first moving second ends the trouble
 *
 * The song is known by its record's id and the queue it was loaded with (pod_play_serial): editing the queue keeps it, playing anything else ends the wait. All of it runs on the UI thread, from the idle pass
 * (nd_tick) and the home timer (nd_take), but nd_started and nd_shown: mclStartPlayer's hook, any thread, which only leave notes.
 */
#include "offsets.inc"
#include "stock.h"
#include "common.h"
#include "covercache.h"
#include "entries.h"
#include "home.h"
#include "i18n.h"
#include "radio.h"
#include "sbnet.h"
#include "sbapi.h"
#include "sbsrc.h"
#include "scrobup.h"
#include "songops.h"

#define ND_TICK_MS 250
#define ND_EARLY_S 10 /* an end with more than this to go is not the song's */
#define ND_SAME_S 1 /* failures no further apart are at the same place */
/* The clock stands still this long: longer than hciplayer takes to give up a dead connection; and without Wi-Fi. */
#define ND_STILL_MS 45000
#define ND_DOWN_MS 5000
#define ND_UP_MS 2000 /* the address comes a moment after the signal */
/* No answer yet: counted as none (a request itself gives up after 30 s, one behind a long request may take longer). */
#define ND_ASK_MS 60000
#define ND_WAIT_MS 5000 /* between two tries, doubled each time */
#define ND_WAIT_MAX_MS 60000
#define ND_TRIES_MS 600000 /* after this it goes on with Play only, and the player may go to standby */
#define ND_STOPPED 1 /* mclGetPlayStatus */
#define ND_PLAYING 2
#define ND_PAUSED 3
#define nd_running (*(volatile unsigned char *)HCI_RUNNING)
#define nd_resume (*(volatile int *)RESUME_POS)

enum { ND_NONE, ND_ASK, ND_HOLD, ND_TRY };
enum { ND_OPEN, ND_EARLY, ND_STILL }; /* what failed */
enum { ND_WIFI = 1, ND_SERVER, ND_LOGIN }; /* what it waits for */

static struct {
    int state;
    /* The song that failed (REC_ID), where, and its length; kept when the trouble is over: a failure at the same place is the same trouble. */
    int rec, sec, len;
    unsigned serial;
    int what, why;
    int answered; /* failures at this place with an answer from the server after them */
    int fresh; /* the question follows a failure, not a wait */
    int manual; /* it goes on with Play only */
    unsigned told; /* 1 << why: said already */
    /* When the trouble began, the question, the next one; how long to wait; since when the Wi-Fi is up (0: it is not). */
    unsigned since, asked, next, wait, wifi;
    int status; /* mclGetPlayStatus at the question */
    unsigned looked;
    struct { /* the song at the player, watched */
        int rec, from, cur, moves; /* from: the second it was started at; moves: its clock has moved since */
        unsigned serial, starts, moved;
    } w;
    struct { /* mclStartPlayer's hook: the song it started, its second, the length to show meanwhile */
        volatile unsigned starts;
        volatile int rec, sec, len;
    } s;
} nd __attribute__((section(".scratch")));

static int nd_is(void *rec) { return rec && sbn_http_url(cc_str(rec, REC_PATH)) && sba_rec_track(I(rec, REC_ID))[0]; }

/* The record at the player when it is a stream of the server, else NULL. */
static void *nd_stream(void) {
    void *rec = so_song();
    return nd_is(rec) ? rec : (void *)0;
}

int nd_ours(void) {
    void *q = *(void **)PLAY_QUEUE, *rec = so_song();
    unsigned next = *(volatile unsigned *)MCL_PRELOAD_NEXT;
    if (rec && q && *(volatile int *)MCL_PRELOAD == 1 && next < deque_size(q))
        rec = deque_at(q, next); /* (Gapless: opened as this one ends) */
    return nd_is(rec);
}

static int nd_held(void) { return nd.rec == nd.w.rec && nd.serial == nd.w.serial; }

static int nd_place(void) { return nd.w.moves ? nd.w.cur : nd.w.from; }

/* Follow the player to `rec`: a start since the last look, or another song (Gapless goes on to the next one without a start), is watched from its first second. 1: it was started. */
static int nd_follow(void *rec, unsigned now) {
    unsigned starts = nd.s.starts, serial = pod_play_serial();
    int id = I(rec, REC_ID), started = starts != nd.w.starts && nd.s.rec == id, cur = 0, total = 0;
    mclGetPlayTime(&cur, &total);
    if (starts != nd.w.starts || id != nd.w.rec || serial != nd.w.serial) {
        nd.w.rec = id, nd.w.serial = serial, nd.w.starts = starts;
        nd.w.from = started ? nd.s.sec : 0, nd.w.moves = 0, nd.w.moved = now;
    } else if (cur != nd.w.cur) {
        nd.w.moved = now;
        if (cur > 0) nd.w.moves = 1;
    }
    nd.w.cur = cur;
    return started;
}

/* The song that waits was started by somebody else (Play): from here on as if it had just failed. Another song or another queue ends the wait. */
static void nd_meet(void *rec, unsigned now) {
    int started = nd_follow(rec, now);
    if (nd.state == ND_NONE) return;
    if (!nd_held())
        nd.state = ND_NONE;
    else if (started) {
        nd.state = ND_TRY;
        nd.answered = 0, nd.told = 0, nd.since = now, nd.wait = ND_WAIT_MS;
    }
}

/* The song's length in seconds: the server's, else hciplayer's (an estimate for some files); 0 not known. */
static int nd_length(void *rec) {
    int cur = 0, total = 0;
    sba_track_t t;
    if (sba_rec_row(I(rec, REC_ID), &t) && t.seconds) return (int)t.seconds;
    return mclGetPlayTime(&cur, &total) ? total : 0;
}

/* The player stopped, on the song's place: Play starts it (nd_started gives the second), and every page shows it. */
static void nd_stop(void) {
    if (nd_running)
        mclOrderStop();
    else
        mclStop();
    nd_resume = -1;
    nr_clock(nd.sec, nd.len);
}

static void nd_wait(int why, unsigned now) {
    int back = !nd.fresh && nd.why == ND_WIFI && why == ND_SERVER; /* its address may be late: no word yet */
    nd_stop();
    nd.state = ND_HOLD, nd.why = why, nd.wifi = 0, nd.answered = 0;
    nd.next = now + nd.wait;
    nd.wait = nd.wait * 2 < ND_WAIT_MAX_MS ? nd.wait * 2 : ND_WAIT_MAX_MS;
    if (why == ND_LOGIN) nd.manual = 1;
    sbs_watch(cc_playing()); /* the keep-awake tick runs (nd_holding) */
    if (back || nd.told & 1u << why) return;
    nd.told |= 1u << why;
    pod_toast(TR(why == ND_WIFI    ? "No Wi-Fi. Music continues when it’s back."
                 : why == ND_LOGIN ? "Incorrect username or password"
                                   : "Can't connect to the server"));
}

static void nd_ask(int fresh, unsigned now) {
    int code = get_wifisignal() > 0 ? sba_check_track(sba_rec_track(nd.rec)) : SBA_NOWIFI;
    nd.fresh = fresh, nd.asked = now, nd.status = mclGetPlayStatus();
    if (code == SBA_OK) {
        nd.state = ND_ASK;
        return;
    }
    if (code == SBA_NOCONF) nd.manual = 1; /* signed out: nothing to wait for */
    if (code == SBA_QFULL || (code == SBA_NOCONF && !fresh)) nd.told |= 1u << ND_SERVER; /* (no word) */
    nd_wait(code == SBA_NOWIFI ? ND_WIFI : ND_SERVER, now);
}

/* The watched song failed. A paused one waits for Play. */
static void nd_fail(int what, int paused, void *rec, unsigned now) {
    int sec = nd_place(), off = sec - nd.sec;
    if (!nd_held() || off > ND_SAME_S || off < -ND_SAME_S) {
        nd.rec = nd.w.rec, nd.serial = nd.w.serial;
        nd.answered = 0, nd.told = 0, nd.why = 0, nd.since = now, nd.wait = ND_WAIT_MS;
    }
    nd.what = what, nd.sec = sec, nd.len = nd_length(rec), nd.manual = paused;
    if (paused || nd_running) nd_stop(); /* (hciplayer is stuck in it) */
    if (paused)
        nd.state = ND_HOLD;
    else
        nd_ask(1, now);
}

/* Started again: from a stop as the Play key does it, else as the next song is. */
static void nd_go(unsigned now) {
    void *rec;
    nd.state = ND_TRY;
    if (mclGetPlayStatus() == ND_STOPPED)
        play_pause_music();
    else
        rd_start_player();
    if ((rec = cc_playing())) nd_follow(rec, now);
}

/* The song is left out and the queue goes on: the server does not have it (gone), or it failed again though the server does. One that played and ends early twice at one place is shorter than its length says: this
 * was its end. */
static void nd_give_up(int gone) {
    const char *why = gone ? TR("Song not found on the server") : TR("Can't play");
    nd.state = ND_NONE, nd.rec = 0;
    if (!gone && nd.what == ND_EARLY && nd.sec > 0) return;
    if (so_leave_out(why)) return;
    nd_stop();
    pod_toast(why);
}

static void nd_answer(unsigned now) {
    int code = 0, st = sba_state(SBA_K_TRACK, sba_rec_track(nd.rec), &code);
    if (st == SBA_ST_LOAD && now - nd.asked < ND_ASK_MS) return;
    if (st == SBA_ST_FAIL && code == SBA_NOTFOUND)
        nd_give_up(1);
    else if (st != SBA_ST_OK) {
        nd_wait(get_wifisignal() <= 0 ? ND_WIFI : st == SBA_ST_FAIL && code == SBA_AUTH ? ND_LOGIN : ND_SERVER, now);
    } else if (!nd.fresh || ++nd.answered < 2)
        nd_go(now);
    else if (nd.what == ND_STILL)
        nd_wait(ND_SERVER, now);
    else
        nd_give_up(0);
}

/* Nothing else has the sound: a card script, Wi-Fi Transfer, the USB page, the Bluetooth receiver, a USB DAC, AirPlay. (A station keeps nd_tick from being called.) */
static int nd_free(void) {
    return !*(volatile unsigned char *)WIFITRANSPORT_FLAG && !navigator_window_is_exist(SCROBUP_USB_PAGE) &&
           !cr_ext_held() && *(volatile int *)BT_RECV_PAGE != 2 && *(volatile int *)POWER_USBSTATE != 2 &&
           airplayGetFlag() != 2;
}

static void nd_waiting(unsigned now) {
    if (nd.manual) return;
    if (now - nd.since >= ND_TRIES_MS) {
        nd.manual = 1;
        return;
    }
    if (get_wifisignal() <= 0) {
        nd.wifi = 0, nd.why = ND_WIFI, nd.wait = ND_WAIT_MS;
        return;
    }
    if (!nd.wifi) nd.wifi = now ? now : 1;
    if (now - nd.wifi >= ND_UP_MS && (nd.why == ND_WIFI || (int)(now - nd.next) >= 0) && nd_free()) nd_ask(0, now);
}

/* The song plays, or is being opened: whether it has failed. */
static void nd_look(void *rec, unsigned now) {
    int status = mclGetPlayStatus(), what = ND_STILL, len;
    unsigned still = now - nd.w.moved;
    if (nd.state == ND_TRY && nd.w.moves) nd.state = ND_NONE;
    if (status == ND_STOPPED) {
        nd.state = ND_NONE;
        return;
    }
    if (nd_running) {
        if (status == ND_PAUSED ||
            (!nd.w.moves && mclGetHciplayerStatus())) { /* (hciplayer plays, whatever its clock does) */
            nd.w.moved = now;
            return;
        }
        if (still < ND_DOWN_MS || (still < ND_STILL_MS && get_wifisignal() > 0)) return;
    } else {
        len = nd_length(rec), what = ND_EARLY;
        if (nd_place() + ND_EARLY_S >= len || *(volatile int *)MCL_PRELOAD == 1) { /* its end */
            nd.state = ND_NONE;
            return;
        }
    }
    if (!home_off()) nd_fail(what, status == ND_PAUSED, rec, now);
}

int nd_tick(void) {
    unsigned now = (unsigned)time_now_ms();
    int status = mclGetPlayStatus(), waits = nd.state == ND_ASK || nd.state == ND_HOLD;
    void *rec;
    if (nd.state == ND_NONE && status == ND_STOPPED) return 0;
    if ((waits || nd_running) && now - nd.looked < ND_TICK_MS) return waits;
    nd.looked = now;
    if (!(rec = nd_stream())) {
        nd.state = ND_NONE;
        return 0;
    }
    nd_meet(rec, now);
    if (nd.state == ND_HOLD)
        nd_waiting(now);
    else if (nd.state != ND_ASK)
        nd_look(rec, now);
    else if (status == nd.status)
        nd_answer(now);
    else if (status == ND_PAUSED) { /* paused as the server was asked */
        nd.manual = 1, nd.state = ND_HOLD;
        nd_stop();
    } else
        nd.state = ND_NONE; /* somebody stopped the player */
    return nd.state == ND_ASK || nd.state == ND_HOLD;
}

int nd_take(const char *mark) {
    unsigned now = (unsigned)time_now_ms();
    int status = mclGetPlayStatus();
    void *rec = nd_stream();
    if (!rec || unlink(mark) != 0) return 0;
    if (status == ND_STOPPED) status = mclGetSavePlayStatus(); /* the "error" stored what it was */
    nd_meet(rec, now);
    so_ready();
    nd_fail(ND_OPEN, status == ND_PAUSED, rec, now);
    return 1;
}

int nd_holding(void) {
    if (nd.state == ND_NONE || nd.serial != pod_play_serial())
        return 0; /* (a station: nd_tick is not called to see it) */
    return nd.state == ND_HOLD && nd.manual ? 1 : 2;
}

/* mclStartPlayer's hook, before stock's: the song that waits starts at its place. */
void nd_started(void) {
    void *rec = cc_playing();
    int cur = 0, total = 0, sec;
    if (nd.state != ND_NONE && rec && I(rec, REC_ID) == nd.rec && pod_play_serial() == nd.serial) nd_resume = nd.sec;
    sec = nd_resume;
    nd.s.len = sec > 0 && mclGetPlayTime(&cur, &total) && cur == sec ? total : 0;
    nd.s.sec = sec > 0 ? sec : 0;
    nd.s.rec = rec ? I(rec, REC_ID) : 0;
    ++nd.s.starts;
}

/* And after it: mclStartPlayer has cleared the clock. A song that starts where the clock already stood keeps showing it while it is opened. */
void nd_shown(void) {
    if (nd.s.len > 0) nr_clock(nd.s.sec, nd.s.len);
}
