/* A Navidrome song waits for the Wi-Fi (docs/modules/queue.md "A Navidrome stream that fails"). A queue song that streams from the server (its path an http address: not a download) whose
 * stream fails without Wi-Fi, or with a server that does not answer, is not skipped: the player stops at that song and second (the hold), and starts it again there once the
 * connection is back. Three ways in, all on the UI thread:
 *   - the open fails: hciplayer's /tmp/notfile marker for an http song (patch/songops.c so_take hands it here, nd_take);
 *   - the position does not move for ND_STALL_MS while the song plays (nd_tick, from the idle pass, hook 36);
 *   - the player ends the song more than ND_EARLY_S before its end (the running byte 0 while stock still says playing; nd_tick, before stock's mclAutoChange would start the next one).
 * With Wi-Fi up the server is asked first (a ping on the metadata worker, sba_ping; the idle pass waits meanwhile): it answers and the song would not open, so the song is skipped as
 * before, with "Song not found on the server" (the idle pass's mclAutoChange starts the next one); it answers and the stream stalled, so the song starts again at once; a refused login
 * holds without trying again; anything else holds as "Can't connect to the server". Without Wi-Fi it holds at once.
 * The hold: stock's mclOrderStop (what stock's own "File Not Found" path calls, without the dialog), one message, the queue's serial (pod_play_serial), position and second kept. A try
 * starts the song again (mclSetPlayPos, the mclStartPlayer hook) once the Wi-Fi has been up ND_WIFI_MS and the next try is due (ND_TRY0_MS, doubled up to ND_TRY_MAX_MS), the
 * player stopped, the same queue and position, no station and no USB drive mode; the second follows with mclSetSeek once the song plays (from ND_SEEK_MIN_S on). The player is kept awake
 * (reset_poweroptions_timer) for ND_AWAKE_MS; after that, and for a refused login, only a start by the user continues it (at the kept second). Any other start (Next, Previous, a row, a
 * new queue or station) ends the hold. Local files, the kill switch and the bad-boot note are left as they are. */
#include "offsets.inc"
#include "stock.h"
#include "common.h"
#include "home.h"
#include "i18n.h"
#include "covercache.h"
#include "sbapi.h"
#include "radio.h"
#include "scrobup.h"
#include "xfade.h"
#include "entries.h"

#define ND_STALL_MS 10000
#define ND_EARLY_S 10
#define ND_WIFI_MS 2000
#define ND_TRY0_MS 5000
#define ND_TRY_MAX_MS 60000
#define ND_AWAKE_MS 600000
#define ND_AWAKE_EVERY_MS 20000
#define ND_SEEK_MIN_S 5
#define ND_TICK_MS 250
#define ND_PLAYING 2
#define ND_STOPPED 1
#define ND_NOTFILE "/tmp/notfile"

enum { ND_NONE, ND_ASK, ND_HOLD, ND_TRY }; /* state: nothing; the server is being asked; held; a try of ours started */
enum { ND_OPEN = 1, ND_STALL, ND_EARLY }; /* what failed */
enum { ND_WIFI = 1, ND_SERVER, ND_LOGIN }; /* why it holds */

static struct {
    int state, what, why, pos, sec, told;
    unsigned serial, since, next, wait, wifi, awake, at;
    /* the watch of the playing stream (no hold) */
    int w_pos, w_cur, w_tot, w_seen;
    unsigned w_serial, w_ms;
} nd __attribute__((section(".scratch")));

static int nd_http(void *rec) {
    const char *p = rec ? cc_str(rec, REC_PATH) : "";
    return p[0] == 'h' && p[1] == 't' && p[2] == 't' && p[3] == 'p';
}

/* The queue's record at pos, NULL outside it. */
static void *nd_rec(int pos) {
    void *q = *(void **)PLAY_QUEUE;
    return q && pos >= 0 && (unsigned)pos < deque_size(q) ? deque_at(q, (unsigned)pos) : (void *)0;
}

/* The queue song at pos streams from the server. */
static int nd_stream_at(int pos) { return nd_http(nd_rec(pos)); }

static void nd_tell(int why) {
    if (nd.told == why) return;
    nd.told = why;
    pod_toast(TR(why == ND_WIFI    ? "No Wi-Fi. Music continues when it's back."
                 : why == ND_LOGIN ? "Incorrect username or password"
                                   : "Can't connect to the server"));
}

static void nd_end(void) { nd.state = ND_NONE, nd.told = 0, nd.w_seen = 0; }

/* Held at nd.pos / nd.sec for `why`: the player stopped (stock's own stop of a failed song), the message, the first try's time. */
static void nd_hold(int why, unsigned now) {
    if (mclGetPlayStatus() != ND_STOPPED || *(volatile unsigned char *)HCI_RUNNING) mclOrderStop();
    if (why != nd.why) nd.wait = ND_TRY0_MS; /* (the same reason again: the doubled wait stays) */
    nd.state = ND_HOLD, nd.why = why, nd.next = now + nd.wait;
    nd_tell(why);
}

/* A failure of the song at pos, at second sec: hold without Wi-Fi, else ask the server first. */
static void nd_begin(int what, int pos, int sec, unsigned now) {
    if (nd.state == ND_NONE || nd.pos != pos || nd.serial != pod_play_serial()) {
        nd.pos = pos, nd.sec = sec, nd.serial = pod_play_serial(), nd.since = now, nd.awake = 0, nd.told = 0,
        nd.why = 0;
        nd.wait = ND_TRY0_MS;
    } else if (sec > nd.sec)
        nd.sec = sec;
    nd.what = what, nd.w_seen = 0;
    if (what != ND_OPEN && (mclGetPlayStatus() != ND_STOPPED || *(volatile unsigned char *)HCI_RUNNING)) mclOrderStop();
    if (get_wifisignal() <= 0) {
        nd_hold(ND_WIFI, now);
        return;
    }
    if (sba_ping()) {
        nd_hold(ND_SERVER, now);
        return;
    }
    nd.state = ND_ASK;
}

int nd_take(void) {
    int pos = mclGetPlayPos();
    if (home_off() || !nd_stream_at(pos)) return 0;
    if (unlink(ND_NOTFILE) != 0 && access(ND_NOTFILE, F_OK) == 0) return 0;
    nd_begin(ND_OPEN, pos, nd.state != ND_NONE && nd.pos == pos ? nd.sec : 0, (unsigned)time_now_ms());
    return 1;
}

/* The server's answer to the ping. */
static void nd_answer(unsigned now) {
    int code = 0, st = sba_ping_state(&code);
    if (st == SBA_ST_LOAD) return;
    if (st == SBA_ST_OK) {
        if (nd.what == ND_OPEN) { /* the server answers and the song does not open: skipped, as a missing file is */
            nd_end();
            pod_toast(TR("Song not found on the server"));
        } else { /* only the stream stalled or ended: at once again */
            nd.state = ND_HOLD, nd.why = ND_SERVER, nd.next = now, nd.wifi = now - ND_WIFI_MS;
        }
        return;
    }
    nd_hold(code == SBA_AUTH ? ND_LOGIN : code == SBA_NOWIFI ? ND_WIFI : ND_SERVER, now);
}

/* A try: the song again at its place (the hook of mclStartPlayer sees our own start: nd_started). */
static void nd_try(unsigned now) {
    nd.state = ND_TRY, nd.at = now;
    nd.wait = nd.wait * 2 > ND_TRY_MAX_MS ? ND_TRY_MAX_MS : nd.wait * 2;
    mclSetPlayPos(nd.pos);
    rd_start_player();
}

void nd_started(void) {
    if (nd.state == ND_NONE || nd.state == ND_TRY) return;
    if (nd.state == ND_HOLD && mclGetPlayPos() == nd.pos &&
        pod_play_serial() == nd.serial) { /* the user's Play of the held song: at its second */
        nd.state = ND_TRY, nd.at = (unsigned)time_now_ms(), nd.told = 0;
        return;
    }
    nd_end();
}

/* The held song may be started: Wi-Fi up long enough, the player stopped on the same queue and song, no station, no USB drive mode. */
static int nd_free(void) {
    return mclGetPlayStatus() == ND_STOPPED && !*(volatile unsigned char *)HCI_RUNNING && !rd_running() &&
           !navigator_window_is_exist(SCROBUP_USB_PAGE);
}

/* The playing stream, watched while nothing holds: its position stands still (a stall) or the player ended it early. */
static void nd_watch(unsigned now, int look) {
    int ps = mclGetPlayStatus(), run = *(volatile unsigned char *)HCI_RUNNING, pos, cur = -1, tot = -1, xf;
    if (ps != ND_PLAYING) {
        nd.w_ms = now; /* paused or stopped: no stall */
        if (ps == ND_STOPPED) nd.w_seen = 0;
        return;
    }
    pos = mclGetPlayPos();
    if (!run) { /* ended: early, with a known length, on the song watched (a song that never played is the marker's) */
        xf = xfade_on() ? xfade_sec() : 0;
        if (nd.w_seen && pos == nd.w_pos && pod_play_serial() == nd.w_serial && nd.w_tot > 0 &&
            nd.w_cur + ND_EARLY_S + xf < nd.w_tot && access(ND_NOTFILE, F_OK) != 0 && nd_stream_at(pos))
            nd_begin(ND_EARLY, pos, nd.w_cur, now);
        nd.w_seen = 0;
        return;
    }
    if (!look) return;
    if (!nd_stream_at(pos) || !mclGetPlayTime(&cur, &tot) || cur < 0) {
        nd.w_seen = 0;
        return;
    }
    if (!nd.w_seen || pos != nd.w_pos || pod_play_serial() != nd.w_serial || cur != nd.w_cur) {
        nd.w_seen = 1, nd.w_pos = pos, nd.w_serial = pod_play_serial(), nd.w_cur = cur, nd.w_tot = tot, nd.w_ms = now;
        return;
    }
    if (now - nd.w_ms >= ND_STALL_MS) nd_begin(ND_STALL, pos, cur, now);
}

int nd_tick(void) {
    unsigned now = (unsigned)time_now_ms();
    int cur = -1, tot = -1;
    void *rec;
    if (home_off()) return 0;
    if (nd.state ==
        ND_NONE) { /* every idle pass reads the status and the running byte; the position is read every ND_TICK_MS */
        int look = now - nd.at >= ND_TICK_MS;
        if (look) nd.at = now;
        nd_watch(now, look);
        return nd.state != ND_NONE; /* (a hold that began in this pass: stock's pass is not run on the stopped song) */
    }
    if (pod_play_serial() != nd.serial ||
        (mclGetPlayPos() != nd.pos && nd.state != ND_ASK)) { /* another queue, station or song */
        nd_end();
        return 0;
    }
    if (nd.state == ND_ASK) {
        nd_answer(now);
        return nd.state != ND_NONE;
    }
    if (nd.state == ND_TRY) {
        if (mclGetPlayStatus() == ND_PLAYING && *(volatile unsigned char *)HCI_RUNNING && mclGetPlayTime(&cur, &tot) &&
            cur >= 0 && (mclGetHciplayerStatus() || cur > 0)) { /* it plays: the second, and the hold is over */
            if (nd.sec >= ND_SEEK_MIN_S && cur < nd.sec && (rec = nd_rec(nd.pos)) != 0)
                mclSetSeek(nd.sec + I(rec, REC_CUE_START));
            nd_end();
        } else if (now - nd.at >=
                   ND_STALL_MS) /* the try did not get going (or was stopped): as a stall, held or asked again */
            nd_begin(ND_STALL, nd.pos, nd.sec, now);
        return 0;
    }
    /* held */
    nd.wifi = get_wifisignal() > 0 ? (nd.wifi ? nd.wifi : now ? now : 1) : 0;
    if (now - nd.since < ND_AWAKE_MS) {
        if (!nd.awake || now - nd.awake >= ND_AWAKE_EVERY_MS) {
            reset_poweroptions_timer(1, 1, 0);
            nd.awake = now ? now : 1;
        }
        if (nd.why != ND_LOGIN && nd.wifi && now - nd.wifi >= ND_WIFI_MS && (int)(now - nd.next) >= 0 && nd_free())
            nd_try(now);
    }
    return 0;
}

int nd_hold_active(void) { return nd.state != ND_NONE; }

void nd_hold_start(int sec) {
    unsigned now = (unsigned)time_now_ms();
    if (home_off()) return;
    nd.pos = mclGetPlayPos(), nd.sec = sec < 0 ? 0 : sec, nd.serial = pod_play_serial(), nd.since = now, nd.awake = 0,
    nd.told = 0;
    nd.wait = ND_TRY0_MS, nd.what = ND_OPEN, nd.state = ND_NONE, nd.why = 0;
    nd_hold(ND_WIFI, now);
}
