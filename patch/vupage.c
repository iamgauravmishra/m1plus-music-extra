/* M1+ Music VU Meter Mode: a fullscreen Now Playing page of two needle VU meters (portrait).
 *
 * Copyright (c) 2026 Xin. MIT licence (see LICENSE).
 *
 * docs/modules/vu.md has the design. The page is ui/m1plus_vu.bin (tools/pod_ui.py build_vu_page), the Vinyl page's structure (patch/vinyl.c): a fullscreen window holding one view vu_view (the whole
 * window: the touch target, painted by this file in its own EVT_AFTER_PAINT) and the text as ordinary labels over it. Like the Vinyl page it has no hook, no widget per thing drawn, one page-scoped
 * timer set in place with timer_modify, and nothing at boot but vupage_boot (the stale mark).
 *
 *   picture   a 320 x 480 RGBA frame this file owns, composed from tools/vu_art.py's pictures of the face shown (vp_faces): its base (faceplate, both dials without needles, hoods, unlit
 *             PEAK lamps, print, keys at rest), the needles and their shadows and the drag pointers (drawn here at run time: vp_needle is tools/vu_art.py draw_needle), its hood over
 *             each needle's root, vu_lamp for a lit PEAK lamp, its keys, and the two top keys (vp_top_keys is draw_top_keys). A change restores its rectangle from the base, draws it
 *             again and invalidates only that rectangle.
 *   drag      the peak-hold pointer: the needle pushes it up, it holds VU_MARK_HOLD_MS after the last push, then glides down to the needle (vp_step); the peak-hold key hides it.
 *   levels    the page creates the mark (VU_FILE with VU_MAGIC) while it is in front and the screen is lit and removes it when the screen goes dark, another window covers it or it closes: the player's level tap (patch/vu.c) measures only while it is there and keeps
 *             the record in the same file. Each tick reads it whole (a read is kept when seq == seq_end), takes the entries audible since the last tick (their due_us and dur_us against
 *             CLOCK_MONOTONIC) and turns their rms into the needle's target (the law of tools/vu_art.py, linear in the voltage; 0 VU is the page's automatic reference level vp_lv.lt, see vp_level). Nothing audible (rate 0, a record
 *             that stopped being written, a player that is not playing): the target is the parked position (VP_PARK).
 *   needle    a second-order model (VP_OMEGA, VP_ZETA: 99 % of a step in about 300 ms, about 1 % overshoot) stepped by the real elapsed time, in 1 ms steps, capped at VN_DT_MAX.
 *   lamp      PEAK lights when a block's peak is at or above ref + 8 dB (VP_G11) or at digital full scale (VP_PEAK_FS), and stays VU_HOLD_MS after the last such block.
 *   taken     each look also takes every entry once, as it becomes audible (vp_take): the beat the VU Light's hit-driven styles flash on (vp_beat).
 *   DR        the status line's DR is the playing file's tag (dr_tag, patch/drtag.c), read once a track; a stream has none.
 *   touch     the chevron closes, the keys play / pause and skip, the face key shows the next face, the peak-hold key turns the drag pointer on or off, a double tap rotates the
 *             view; a single tap does nothing. The face, the drag pointer and the orientation are kept (vp_view_save).
 */
#include "offsets.inc"
#include "stock.h"
#include "i18n.h"
#include "home.h"
#include "common.h"
#include "covercache.h"
#include "libsrc.h"
#include "entries.h"
#include "scrobble.h"
#include "lyrics.h"
#include "vu.h"
#include "tracklamp.h"

enum { K_NONE, K_CLOSE, K_PREV, K_PLAY, K_NEXT, K_BODY, K_FACE, K_ROTATE, K_HOLD };
#define VP_DOUBLE_MS 500u
#define VP_DOUBLE_PX 72
#define VP_TAP_PX 24
#define VP_LAND_MS 50u /* up to 20 fps, with only changed regions recomposed */
#define VP_LAND_TOP_DX \
    160 /* landscape: the top keys lie this much further right (as far from the right edge as in portrait) */
#define VP_LIFT_LO \
    6 /* landscape keys and chevron (vp_land_lift): a pixel this close to its row's portrait plate takes the landscape's, */
#define VP_LIFT_HI 30 /* one this far is copied */

#define VP_DEG 0.017453292519943295
#define VP_SWEEP (46 * VP_DEG) /* the scale's half sweep (tools/vu_art.py SWEEP) */
#define VP_PARK \
    (-VP_SWEEP) /* the parked needle: the scale's zero, where a passive meter rests (tools/vu_art.py PARK) */
#define VP_REST \
    (-(46 + 2.5) * VP_DEG) /* the needle's stop: an overshoot below the scale ends on it (tools/vu_art.py REST) */
/* The automatic reference ("someone set the record level", docs/modules/vu.md). 0 VU is the reference ref (dBFS rms), one value for both channels; the page follows the long-term level lt (power of the
 * louder channel's rms) so that ref = lt + 3 dB: the long-term average sits 3 dB below 0 VU. Everything is kept in the power domain (no log, no pow): ref power = lt * VP_G3, the rms at +3 VU = sqrt(lt) * VP_G3. */
#define VP_G3 1.9952623149688795 /* 10^(3/10): 3 dB in power (also 3 dB in amplitude: 10^(3/20) squared) */
#define VP_G11 \
    12.589254117941675 /* 10^(11/10): the PEAK lamp's level in lt: ref + 8 dB in power = lt * 10^(0.3 + 0.8) (real tracks: lit some 10 to 30 % of the time, docs/modules/vu.md) */
#define VP_LT0 0.03162277660168379 /* the start value on page open: ref -12 dBFS, lt -15 dBFS */
#define VP_LT_MIN 0.0019952623149688797 /* ref -24 dBFS: lt -27 dBFS */
#define VP_LT_MAX \
    0.12589254117941673 /* ref -6 dBFS: lt -9 dBFS (lt is clamped, so a loud track does not wind it up beyond what ref can show) */
#define VP_FLOOR 1e-5 /* the power below which a block is not programme (-50 dBFS rms): lt stands still */
#define VP_TAU_SLOW 12000 /* ms: lt follows the louder channel's power with this time constant, up and down */
#define VP_TAU_FAST 2000 /* ms: while a loud track pegs the needle, lt rises with this one */
#define VP_PEG_MS \
    1000 /* the needle must read above +3 VU (power > lt * VP_G3 * VP_G3) this long before lt rises fast; the fast rise ends when the level is under 0 VU again */
#define VP_PEAK_FS \
    0.9885530946569389 /* 10^(-0.1/20): the PEAK lamp always lights from this peak, -0.1 dBFS (digital full scale) */
#define VP_OMEGA 14.05 /* the needle's natural frequency (rad/s) and damping: 99 % in 300 ms, 0.9 % overshoot */
#define VP_ZETA 0.826
/* The kick when the page opens: each needle starts parked with this speed (rad/s) and runs through the ballistics, like a meter that is powered up. With the target parked,
 * x = PARK + v0 / wd * exp(-z w t) sin(wd t), wd = w sqrt(1 - z^2) = 7.92: the peak lies at t = atan(wd / (z w)) / wd = 76 ms and is v0 * 0.02960 rad. 12.15 gives 0.3596 rad, 20.6 degrees: the -10 VU mark
 * (angle -25.4 degrees). The rebound below the park (about 0.2 degrees) stays above the stop. */
#define VP_KICK 12.15
#define VP_SEE 0.0008 /* a needle is drawn again when it moved this much (rad: 0.12 px at the tip) */
/* The drag pointer (tools/vu_art.py MARK_*): its half widths at the root and the tip and its opacity; it follows the needle down by VP_MARK_K a ms (1 / VU_MARK_TAU_MS); it is
 * shown while VP_MARK_SHOW above the needle, and while it glides it lands on the needle VP_MARK_SNAP close. */
#define VP_MARK_HW0 0.75
#define VP_MARK_HW1 0.35
#define VP_MARK_ALPHA 0.92
#define VP_MARK_K (1.0 / VU_MARK_TAU_MS)
#define VP_MARK_SHOW (0.006 * VP_SWEEP)
#define VP_MARK_SNAP (0.004 * VP_SWEEP)
/* The top keys (tools/vu_art.py TOP_*): the rings' half width, the face key's disc, the peak-hold key's opacity while the drag pointer is off. */
#define VP_TOP_HW 0.75
#define VP_TOP_DISC 5
#define VP_TOP_OFF 0.35
/* The beat (vp_beat): an entry's power this many standard deviations above its mean, this much above its short average and at least this part of its programme level. */
#define VP_BEAT_K 1.5
#define VP_BEAT_R 1.3
#define VP_BEAT_F 0.5
#define VP_SHADOW_ALPHA (120.0 / 255.0)

/* tools/vu_art.py: the shadow's blur is a gaussian of sigma 1.6 px, so its edge is the normal distribution's: P(u) = 65535 * 0.5 * (1 + erf(u / (1.6 sqrt 2))) at u = i / 16 px, i = 0 .. 128
 * (u < 0: 65535 - P(-u); u >= 8: 65535). test/pod/vu.py compares the table. */
static const unsigned short vp_phi_t[129] = {
    32768, 33789, 34808, 35824, 36836, 37842, 38840, 39828, 40807, 41773, 42726, 43665, 44588, 45495, 46384,
    47253, 48104, 48933, 49742, 50528, 51292, 52034, 52751, 53445, 54115, 54762, 55383, 55981, 56555, 57104,
    57630, 58132, 58611, 59067, 59501, 59913, 60304, 60673, 61023, 61352, 61663, 61955, 62230, 62487, 62728,
    62954, 63164, 63360, 63543, 63713, 63870, 64016, 64151, 64276, 64391, 64497, 64594, 64684, 64766, 64841,
    64909, 64972, 65029, 65081, 65128, 65171, 65209, 65244, 65276, 65305, 65330, 65353, 65374, 65392, 65409,
    65424, 65437, 65449, 65459, 65469, 65477, 65484, 65490, 65496, 65501, 65506, 65509, 65513, 65516, 65518,
    65521, 65523, 65524, 65526, 65527, 65528, 65529, 65530, 65531, 65531, 65532, 65532, 65533, 65533, 65533,
    65534, 65534, 65534, 65534, 65534, 65534, 65535, 65535, 65535, 65535, 65535, 65535, 65535, 65535, 65535,
    65535, 65535, 65535, 65535, 65535, 65535, 65535, 65535, 65535};

typedef struct {
    double x, v, tgt; /* the needle's angle (rad, clockwise from straight up), its speed and its target */
    double ad; /* the angle drawn */
    int drawn, r[4]; /* a needle is on the frame, and the rectangle it was drawn in */
    int lit, lvl,
        lvl_drawn; /* the PEAK lamp: held lit now; its brightness now and as drawn (0 .. 255; 255 while lit, falling to 0 over VU_GLOW_MS after) */
    unsigned until; /* time_now_ms at which a lit lamp goes out and starts to fade */
    double mk, mkd; /* the drag pointer's angle, and as drawn */
    int hold, mk_drawn,
        mr[4]; /* ms it still holds before it glides; it is on the frame, and the rectangle it was drawn in */
} vp_meter;

/* The faces, in the face key's order (tools/vu_art.py FACES, FACE_ART; the first is the default): the pictures, the labels' colours (title, artist, then times and status), the
 * needle's, the drag pointer's and the top keys' colours (0xBBGGRR, as the frame's words) and the landscape text's (0xAABBGGRR). */
static const struct {
    const char *base, *keys, *hood, *ink[3];
    unsigned needle, mark, key, land;
} vp_faces[VU_FACES] = {
    {"vu_base_blue",
     "vu_keys_blue",
     "vu_hood_blue",
     {"#EEEEEE", "#C8C8CC", "#A8A8AE"},
     0x101316,
     0x1c26c2,
     0xccc8c8,
     0xffeeeeee},
    {"vu_base", "vu_keys", "vu_hood", {"#1A1A1C", "#3C3C40", "#4E4E52"}, 0x101316, 0x1c26c2, 0x403c3c, 0xff1c1a1a},
    {"vu_base_olive",
     "vu_keys_olive",
     "vu_hood_olive",
     {"#EEECE4", "#CFCDC2", "#B0AEA2"},
     0xeaf2f4,
     0x405cff,
     0xc2cdcf,
     0xffe4ecee},
    {"vu_base_glass",
     "vu_keys_glass",
     "vu_hood_glass",
     {"#F3E6D0", "#C9B79A", "#A8977C"},
     0xd8f0ff,
     0x2a4eff,
     0x9ab7c9,
     0xffd0e6f3},
};

static struct {
    void *win, *view, *title, *artist, *times, *status;
    void *frame, *base, *keys, *hood, *lamp; /* RGBA8888 bitmaps: the frame and the pictures */
    unsigned timer, ival;
    int fg;
    unsigned key; /* the playing track (a hash), 0 none, ~0 not looked at yet */
    int playing, pos, len;
    int vol, hh, mm;
    long clock_second;
    int playkey; /* the play key shows 0 play, 1 pause; -1 not drawn */
    int pressed; /* the key drawn pressed, K_NONE */
    unsigned t_last;
    int dx0, dy0, dx1, dy1; /* the rectangle changed since the last invalidate (empty: dx1 <= dx0) */
    int touch, down, sx, sy; /* a touch is down; what it began on; where */
    int idle; /* opened by Now Playing's timer (vupage_open_idle): a tap on the page closes it; cleared with the rest at destroy */
    vp_meter m[2];
    long long t_prev; /* CLOCK_MONOTONIC us up to which the record's entries were taken */
    int sig; /* the last fresh record had a signal */
    double rms[2], pk[2]; /* its levels */
    vu_record rec; /* the last read */
    int watch; /* the mark file exists (vp_watch) */
    int dark_hold; /* the page was in front when the screen went dark */
    void *output; /* landscape presentation, allocated only on demand */
    int face, nohold; /* the face shown (vp_faces); the drag pointer is off */
    int land, land_ready, land_text_dirty, land_key_dirty, land_top_dirty, restoring;
    int land_cached, land_retry;
    int land_meter_dirty[2][4]; /* source-frame rectangles, accumulated until painted */
    unsigned tap_at; /* the armed tap's UP (time_now_ms) */
    int tap_x, tap_y, tap_armed, tap_second; /* where it was; a tap waits for its second; this touch is the second */
    char fmt_text[24]; /* the status line's format (tape_format) */
    long fmt_second;
    unsigned dr_key; /* the track whose DR tag was read (vp_track_key), 0 none */
    int dr_text; /* the status line's DR + 1, 0 none */
} vu __attribute__((section(".scratch")));

static void vp_watch(int on);
static int vp_view_value __attribute__((section(".scratch")));
static int vp_view_loaded __attribute__((section(".scratch")));

/* The view: one character, '0' + (the face | landscape << 2 | the drag pointer off << 3), in VU_VIEW_FILE: kept across restarts and in Settings Backup. */
static int vp_view_load(void) {
    if (!vp_view_loaded) {
        int c = set_read(VU_VIEW_FILE, '0') - '0';
        vp_view_value = c >= 0 && c <= 15 && (c & 3) < VU_FACES ? c : 0;
        vp_view_loaded = 1;
    }
    return vp_view_value;
}

static void vp_view_save(void) {
    char text[3];
    if (vu.restoring) return;
    vp_view_value = vu.face | (!!vu.land << 2) | (!!vu.nohold << 3);
    vp_view_loaded = 1;
    text[0] = (char)('0' + vp_view_value), text[1] = '\n', text[2] = 0;
    home_write_atomic(
        VU_VIEW_FILE,
        text); /* (a failed write: the current process still remembers it, the file keeps the last view) */
}

/* ---------------------------------------------------------------------------
 * The record
 */
static long long vp_now_us(void) {
    struct {
        int sec, nsec;
    } ts;
    return clock_gettime(1, &ts) ? 0 : (long long)ts.sec * 1000000 + ts.nsec / 1000;
}

/* A float of the record as a double; 0 for a negative, NaN, infinite or tiny one (below 2^-63, which also keeps the denormals, which trap on the MIPS FPU, out of the FPU). */
static double vp_fl(const float *p) {
    unsigned b;
    __builtin_memcpy(&b, p, 4);
    return (b >> 31) || (b >> 23 & 255) < 64 || (b >> 23 & 255) == 255 ? 0.0 : (double)*p;
}

/* The record whole into vu.rec: 1 when it is consistent, 0 when there is none (no file, only the mark, another magic: the kill switch leaves the mark alone), -1 when a write kept
 * overlapping the reads (the caller keeps what it knew). */
static int vp_read(void) {
    int tries, i;
    for (tries = 0; tries < 3; ++tries) {
        void *f = fopen(VU_FILE, "rb");
        unsigned n;
        if (!f) return 0;
        n = fread(&vu.rec, 1, sizeof vu.rec, f);
        fclose(f);
        if (n != sizeof vu.rec) return 0;
        for (i = 0; i < 8; ++i)
            if (vu.rec.magic[i] != VU_MAGIC[i]) return 0;
        if (vu.rec.seq == vu.rec.seq_end) return 1;
    }
    return -1;
}

/* The levels of what became audible since the last tick (at most the last 100 ms): the entries with due_us <= t whose end (due_us + dur_us) is after the window's start, their sums of
 * squares and frames added and the largest peak. 0 when there is nothing: rate 0 (no levels), no entry, a record that has not been written for VU_STALL_MS (paused, stopped, no new block) or no
 * entry audible in the window. */
static int vp_signal(long long t) {
    const vu_record *r = &vu.rec;
    long long lo = vu.t_prev < t - 100000 ? t - 100000 : vu.t_prev;
    double sq[2] = {0, 0}, fr = 0;
    int i, c;
    vu.pk[0] = vu.pk[1] = 0;
    if (r->rate <= 0 || r->count <= 0 || r->count > VU_RING || r->head < 0 || r->head >= VU_RING) return 0;
    if (t - r->now_us > VU_STALL_MS * 1000LL) return 0;
    for (i = 0; i < r->count; ++i) {
        const vu_entry *e = &r->ring[(r->head - i + VU_RING) % VU_RING];
        if (e->due_us > t) continue; /* not audible yet */
        if (e->due_us + e->dur_us <= lo) break; /* it, and every older one, ended before the window */
        if (e->frames <= 0) continue;
        fr += e->frames;
        for (c = 0; c < 2; ++c) {
            double p = vp_fl(&e->peak[c]);
            sq[c] += vp_fl(&e->sumsq[c]);
            if (p > vu.pk[c]) vu.pk[c] = p;
        }
    }
    if (fr <= 0) return 0;
    for (c = 0; c < 2; ++c) vu.rms[c] = sqrt(sq[c] / fr);
    return 1;
}

/* What the page takes from the record besides the needles' window: every entry once, oldest first, as it becomes audible (vp_take). Cleared by vupage_open and vu_lamp_open. */
static struct {
    long long due; /* the due_us of the newest entry taken */
    double mean, var, avg, lt, prev; /* the beat's statistics of the entries' power (vp_beat) and the last entry's */
    int on_ms; /* ms of signal taken, counted up to VU_BEAT_WARM_MS */
    int beat; /* a beat was taken: the next vp_lamp_show flashes it */
    long long beat_us; /* the due_us of the last beat */
} vp_in __attribute__((section(".scratch")));

/* The beat: an entry whose power p (the louder channel's mean square) rises above the last entry's, stands VP_BEAT_K standard deviations above its mean (both over VU_BEAT_MEAN_MS), VP_BEAT_R
 * above its average over VU_BEAT_AVG_MS and at least VP_BEAT_F of its level over VU_BEAT_LT_MS, VU_BEAT_GAP_MS after the last beat and once VU_BEAT_WARM_MS of signal has been taken. The
 * statistics move by the entry's length over their time (first order, no exp); silence (p at or below VP_FLOOR) leaves them alone. The needle's 300 ms ballistics smooth a hit away: this reads
 * the entries themselves (docs/modules/vu.md "Beat"). */
static void vp_beat(const vu_entry *e) {
    double p = 0, ms = e->dur_us * 0.001;
    int c;
    for (c = 0; c < 2; ++c) {
        double q = vp_fl(&e->sumsq[c]) / e->frames;
        if (q > p) p = q;
    }
    if (p > VP_FLOOR) {
        double d = p - vp_in.mean, a = ms >= VU_BEAT_MEAN_MS ? 1.0 : ms / VU_BEAT_MEAN_MS;
        if (vp_in.on_ms >= VU_BEAT_WARM_MS && p > vp_in.prev && d > 0 && d * d >= VP_BEAT_K * VP_BEAT_K * vp_in.var &&
            p >= VP_BEAT_R * vp_in.avg && p >= VP_BEAT_F * vp_in.lt &&
            e->due_us - vp_in.beat_us >= VU_BEAT_GAP_MS * 1000LL)
            vp_in.beat = 1, vp_in.beat_us = e->due_us;
        if (!vp_in.on_ms) vp_in.mean = vp_in.avg = vp_in.lt = p, d = 0; /* the first entry of signal starts them */
        vp_in.mean += a * d;
        vp_in.var = (1 - a) * (vp_in.var + a * d * d);
        if (vp_in.var < 1e-30) vp_in.var = 0; /* no denormals (they trap on the MIPS FPU) */
        vp_in.avg += (p - vp_in.avg) * (ms >= VU_BEAT_AVG_MS ? 1.0 : ms / VU_BEAT_AVG_MS);
        vp_in.lt += (p - vp_in.lt) * (ms >= VU_BEAT_LT_MS ? 1.0 : ms / VU_BEAT_LT_MS);
        if (vp_in.on_ms < VU_BEAT_WARM_MS) vp_in.on_ms += e->dur_us >= 1000 ? e->dur_us / 1000 : 1;
    }
    vp_in.prev = p;
}

/* After a consistent read at t: the entries that have become audible since the last take, oldest first, each once, into the beat. An entry that ended VU_TAKE_AGE_MS before t is only marked
 * taken: a ring left from an earlier watch, or a look that came late. */
static void vp_take(long long t) {
    const vu_record *r = &vu.rec;
    int i;
    if (r->rate <= 0 || r->count <= 0 || r->count > VU_RING || r->head < 0 || r->head >= VU_RING) return;
    for (i = r->count - 1; i >= 0; --i) {
        const vu_entry *e = &r->ring[(r->head - i + VU_RING) % VU_RING];
        if (e->due_us > t || e->due_us <= vp_in.due) continue;
        vp_in.due = e->due_us;
        if (e->frames <= 0 || e->dur_us <= 0 || e->due_us + e->dur_us < t - VU_TAKE_AGE_MS * 1000LL) continue;
        vp_beat(e);
    }
}

/* The automatic reference's state (reset by vupage_open, kept across tracks): lt, the long-term power of the louder channel (ref = lt + 3 dB); peg, ms the needle has read above +3 VU; fast, the quick rise is on. */
static struct {
    double lt;
    int peg, fast;
} vp_lv __attribute__((section(".scratch")));

/* One look's worth of programme level: p, the louder channel's rms power of this look, over dt ms. Below the floor (silence, a pause) nothing moves. lt follows p slowly (VP_TAU_SLOW), up and
 * down; after the needle has read above +3 VU for VP_PEG_MS it rises with VP_TAU_FAST until the level is under 0 VU again. lt stays inside [VP_LT_MIN, VP_LT_MAX] (ref -24 .. -6 dBFS). */
static void vp_level(double p, unsigned dt) {
    double *lt = &vp_lv.lt;
    if (p <= VP_FLOOR) {
        vp_lv.peg = 0;
        return;
    }
    if (p > *lt * VP_G3 * VP_G3) {
        if (vp_lv.peg < VP_PEG_MS) vp_lv.peg += (int)dt;
        if (vp_lv.peg >= VP_PEG_MS) vp_lv.fast = 1;
    } else {
        vp_lv.peg = 0;
        if (p < *lt * VP_G3) vp_lv.fast = 0;
    }
    *lt += (p - *lt) * ((double)dt / (vp_lv.fast && p > *lt ? VP_TAU_FAST : VP_TAU_SLOW));
    if (*lt < VP_LT_MIN) *lt = VP_LT_MIN;
    if (*lt > VP_LT_MAX) *lt = VP_LT_MAX;
}

/* The needle's angle for an rms (tools/vu_art.py angle, frac): the sweep is linear in the voltage, +3 VU at the end (full, the rms there), 3 % past it at most. */
static double vp_angle(double rms, double full) {
    double f = rms / full;
    return -VP_SWEEP + (f > 1.03 ? 1.03 : f) * 2 * VP_SWEEP;
}

/* The needle model, x'' = w^2 (target - x) - 2 z w x', in 1 ms steps (semi-implicit Euler: its step response is the 300 ms / 1 % of VP_OMEGA and VP_ZETA). A needle that has all but arrived
 * lands on the target, so the tail never decays into denormals. The drag pointer rides the same steps: the needle pushes it up, it holds VU_MARK_HOLD_MS after the last push, then
 * follows the needle down by VP_MARK_K a ms and lands on it once VP_MARK_SNAP close. */
static void vp_step(vp_meter *m, int ms) {
    int i;
    double e;
    for (i = 0; i < ms; ++i) {
        m->v += 0.001 * (VP_OMEGA * VP_OMEGA * (m->tgt - m->x) - 2 * VP_ZETA * VP_OMEGA * m->v);
        m->x += 0.001 * m->v;
        if (m->x < VP_REST) m->x = VP_REST, m->v = 0; /* the stop: an overshoot of a fall ends on it */
        if (m->x >= m->mk)
            m->mk = m->x, m->hold = VU_MARK_HOLD_MS;
        else if (m->hold)
            --m->hold;
        else
            m->mk += (m->x - m->mk) * VP_MARK_K;
    }
    e = m->tgt - m->x;
    if (__builtin_fabs(e) < 2e-5 && __builtin_fabs(m->v) < 1e-4) m->x = m->tgt, m->v = 0;
    if (!m->hold && m->mk - m->x < VP_MARK_SNAP) m->mk = m->x;
}

/* ---------------------------------------------------------------------------
 * Composing: what changed is drawn again into the frame and its rectangle marked to invalidate
 */
static void vp_dirty(int x0, int y0, int x1, int y1) {
    if (vu.dx1 <= vu.dx0)
        vu.dx0 = x0, vu.dy0 = y0, vu.dx1 = x1, vu.dy1 = y1;
    else {
        if (x0 < vu.dx0) vu.dx0 = x0;
        if (y0 < vu.dy0) vu.dy0 = y0;
        if (x1 > vu.dx1) vu.dx1 = x1;
        if (y1 > vu.dy1) vu.dy1 = y1;
    }
}

/* The landscape bitmap is stored rotated in the physical portrait framebuffer. */
static void vp_land_dirty(int x, int y, int w, int h) {
    int left = VN_W - y - h;
    vp_dirty(left, x, left + h, x + w);
}

enum { VP_TEXT_STATUS = 1, VP_TEXT_TITLE = 2, VP_TEXT_ARTIST = 4, VP_TEXT_TIMES = 8, VP_TEXT_ALL = 15 };

static void vp_land_mark_text(int bits) {
    vu.land_text_dirty |= bits;
    if (bits & VP_TEXT_STATUS) vp_land_dirty(34, 0, 280, 24);
    if (bits & VP_TEXT_TITLE) vp_land_dirty(16, 190, 448, 28);
    if (bits & VP_TEXT_ARTIST) vp_land_dirty(16, 218, 448, 22);
    if (bits & VP_TEXT_TIMES) vp_land_dirty(16, 280, 145, 22);
}

static void vp_land_meter_bounds(int meter, const int *dirty, int *r) {
    int sy = meter ? 188 : 26;
    /* Include both bilinear neighbours and round the destination outward. */
    r[0] = (dirty[0] - 12 - 2) * 226 / 296 - 1;
    r[1] = (dirty[1] - sy - 2) * 118 / 154 - 1;
    r[2] = (dirty[2] - 12 + 2) * 226 / 296 + 2;
    r[3] = (dirty[3] - sy + 2) * 118 / 154 + 2;
    if (r[0] < 0) r[0] = 0;
    if (r[1] < 0) r[1] = 0;
    if (r[2] > 226) r[2] = 226;
    if (r[3] > 118) r[3] = 118;
}

static void vp_flush(void) {
    int r[4];
    if (vu.dx1 <= vu.dx0 || !vu.view) return;
    r[0] = vu.dx0, r[1] = vu.dy0, r[2] = vu.dx1 - vu.dx0, r[3] = vu.dy1 - vu.dy0;
    vu.dx0 = vu.dy0 = vu.dx1 = vu.dy1 = 0;
    widget_invalidate_force(vu.view, r);
}

/* The pictures a draw reads and the frame it writes, locked once for a whole look. */
static struct {
    unsigned *f, *base, *hood, *lamp;
} vl __attribute__((section(".scratch")));

/* A colour (0xBBGGRR) over a frame word by cov (0 .. 1), each channel rounded (tools/vu_art.py's arithmetic). */
static unsigned vp_ink(unsigned p, unsigned c, double cov) {
    double r = p & 255, g = p >> 8 & 255, b = p >> 16 & 255;
    r += ((double)(c & 255) - r) * cov, g += ((double)(c >> 8 & 255) - g) * cov,
        b += ((double)(c >> 16 & 255) - b) * cov;
    return 0xff000000u | (unsigned)(r + 0.5) | (unsigned)(g + 0.5) << 8 | (unsigned)(b + 0.5) << 16;
}

static double vp_clamp(double v) { return v < 0 ? 0 : v > 1 ? 1 : v; }

/* The coverage of pixel (x, y) by a top key (tools/vu_art.py top_cov): its ring, then the face key's left half disc or the peak-hold key's two strokes (a needle and a mark,
 * butt ends); the largest. */
static double vp_top_cov(int x, int y, int face) {
    static const short lines[2][4] = {{272, 18, 276, 8}, {268, 8, 271, 8}}; /* tools/vu_art.py TOP_LINES */
    double px = x + 0.5, py = y + 0.5 - VU_TOP_Y, cx = face ? VU_TOP_FACE_X : VU_TOP_MARK_X, r, cov, c;
    int i;
    px -= cx;
    r = sqrt(px * px + py * py);
    cov = vp_clamp(VP_TOP_HW + 0.5 - __builtin_fabs(r - VU_TOP_R));
    if (face) {
        c = vp_clamp(VP_TOP_DISC + 0.5 - r) * vp_clamp(cx - x);
        return c > cov ? c : cov;
    }
    for (i = 0; i < 2; ++i) {
        double x0 = lines[i][0], y0 = lines[i][1], dx = lines[i][2] - x0, dy = lines[i][3] - y0,
               ln = sqrt(dx * dx + dy * dy), ux = dx / ln, uy = dy / ln;
        double qx = x + 0.5 - x0, qy = y + 0.5 - y0, t = qx * ux + qy * uy, d = qy * ux - qx * uy;
        c = vp_clamp(VP_TOP_HW + 0.5 - __builtin_fabs(d)) * vp_clamp(t + 0.5) * vp_clamp(ln - t + 0.5);
        if (c > cov) cov = c;
    }
    return cov;
}

/* The top keys (tools/vu_art.py draw_top_keys): VU_TOP_* restored from the base and both keys drawn in the face's key colour, the peak-hold key faint while the drag pointer is off;
 * marked to invalidate. */
static void vp_top_ink(unsigned *p, unsigned under, int x, int y) { /* pixel (x, y) of the box, over under */
    double a = vp_top_cov(x, y, 0) * (vu.nohold ? VP_TOP_OFF : 1.0), b = vp_top_cov(x, y, 1);
    if (b > a) a = b;
    *p = a > 0 ? vp_ink(under, vp_faces[vu.face].key, a) : under;
}

static void vp_top_keys(void) {
    unsigned *f = (unsigned *)bitmap_lock_buffer_for_write(vu.frame),
             *base = (unsigned *)bitmap_lock_buffer_for_read(vu.base);
    int x, y;
    if (f && base) {
        for (y = VU_TOP_Y0; y < VU_TOP_Y1; ++y)
            for (x = VU_TOP_X0; x < VU_TOP_X1; ++x) vp_top_ink(&f[y * VN_W + x], base[y * VN_W + x], x, y);
        if (vu.land)
            vu.land_top_dirty = 1,
            vp_land_dirty(VU_TOP_X0 + VP_LAND_TOP_DX, VU_TOP_Y0, VU_TOP_X1 - VU_TOP_X0, VU_TOP_Y1 - VU_TOP_Y0);
        else
            vp_dirty(VU_TOP_X0, VU_TOP_Y0, VU_TOP_X1, VU_TOP_Y1);
    }
    if (f) bitmap_unlock_buffer(vu.frame);
    if (base) bitmap_unlock_buffer(vu.base);
}

static int vp_lock(void) {
    vl.f = (unsigned *)bitmap_lock_buffer_for_write(vu.frame);
    vl.base = (unsigned *)bitmap_lock_buffer_for_read(vu.base);
    vl.hood = (unsigned *)bitmap_lock_buffer_for_read(vu.hood);
    vl.lamp = (unsigned *)bitmap_lock_buffer_for_read(vu.lamp);
    return vl.f && vl.base && vl.hood && vl.lamp;
}

static void vp_unlock(void) {
    if (vl.f) bitmap_unlock_buffer(vu.frame);
    if (vl.base) bitmap_unlock_buffer(vu.base);
    if (vl.hood) bitmap_unlock_buffer(vu.hood);
    if (vl.lamp) bitmap_unlock_buffer(vu.lamp);
    memset(&vl, 0, sizeof vl);
}

/* The dirty rectangle of meter m's needle at angle a (tools/vu_art.py needle_rect): the box of its four corners, grown by VU_RECT_PAD, the shadow's offset on the right and bottom, clipped to the window. */
__attribute__((noinline)) void vp_rect(int m, double a, int *r) {
    static const double rr[2] = {VU_R0, VU_R1}, hw[2] = {1.1, 0.5};
    double ux = sin(a), uy = -cos(a), nx = cos(a), ny = sin(a), x0 = 1e9, y0 = 1e9, x1 = -1e9, y1 = -1e9;
    int i, s, wy0 = VU_WIN_Y0 + m * VU_METER_DY, ix1, iy1;
    for (i = 0; i < 2; ++i)
        for (s = -1; s <= 1; s += 2) {
            double x = VU_PIV_X + rr[i] * ux + s * hw[i] * nx,
                   y = VU_PIV_Y + m * VU_METER_DY + rr[i] * uy + s * hw[i] * ny;
            if (x < x0) x0 = x;
            if (y < y0) y0 = y;
            if (x > x1) x1 = x;
            if (y > y1) y1 = y;
        }
    ix1 = (int)x1 + (x1 > (int)x1),
    iy1 = (int)y1 + (y1 > (int)y1); /* (the page's coordinates are positive: a cast is the floor) */
    r[0] = (int)x0 - VU_RECT_PAD, r[1] = (int)y0 - VU_RECT_PAD;
    r[2] = ix1 + VU_RECT_PAD + VU_SH_DX, r[3] = iy1 + VU_RECT_PAD + VU_SH_DY;
    if (r[0] < VU_WIN_X0) r[0] = VU_WIN_X0;
    if (r[1] < wy0) r[1] = wy0;
    if (r[2] > VU_WIN_X1) r[2] = VU_WIN_X1;
    if (r[3] > wy0 + VU_WIN_H) r[3] = wy0 + VU_WIN_H;
}

static int vp_phi(double u) { /* the shadow's edge, 0 .. 65535 */
    double v = u < 0 ? -u : u;
    unsigned k, i, fr;
    int p;
    if (v >= 8.0) return u < 0 ? 0 : 65535;
    k = (unsigned)(v * 4096.0), i = k >> 8, fr = k & 255;
    p = (int)((vp_phi_t[i] * (256 - fr) + vp_phi_t[i + 1] * fr) >> 8);
    return u < 0 ? 65535 - p : p;
}

static double vp_hw(double t, double h0, double h1) {
    return h0 + (h1 - h0) * (t - VU_R0) / (VU_R1 - VU_R0);
} /* a half width at radius t, h0 at the root and h1 at the tip */

/* Meter m's needle and its shadow at angle a over the frame, inside c (x0, y0, x1, y1): tools/vu_art.py draw_needle, pixel for pixel in its arithmetic (coverage of the needle, the shadow
 * from the gaussian's edge table), in the face's needle colour. drag: the drag pointer instead (thinner, no shadow, its colour at VP_MARK_ALPHA). Only the columns of a row that the
 * needle or its shadow can reach are looked at. */
__attribute__((noinline)) void vp_needle(int m, double a, const int *c, int drag) {
    double ux = sin(a), uy = -cos(a), cs = -uy, sn = ux, py = VU_PIV_Y + m * VU_METER_DY;
    double h0 = drag ? VP_MARK_HW0 : 1.1, h1 = drag ? VP_MARK_HW1 : 0.5, alpha = drag ? VP_MARK_ALPHA : 1.0;
    unsigned ink = drag ? vp_faces[vu.face].mark : vp_faces[vu.face].needle;
    double ts = VU_SH_DX * ux + VU_SH_DY * uy, ds = VU_SH_DX * cs + VU_SH_DY * sn;
    int x, y, y0 = c[1], y1 = c[3];
    if (drag) { /* only the rows of its own length (radius VU_R0 .. VU_R1, a pixel more, two of margin) */
        int top = (int)(py + (VU_R1 + 1) * uy) - 2, bottom = (int)(py + (VU_R0 - 1) * uy) + 3;
        if (top > y0) y0 = top;
        if (bottom < y1) y1 = bottom;
    }
    for (y = y0; y < y1; ++y) {
        double dy = y + 0.5 - py, lo = (-2.7 - dy * sn) / cs, hi = (2.7 - dy * sn) / cs, lo2, hi2;
        unsigned *row = vl.f + y * VN_W;
        int xa, xb;
        if (drag) /* only its own columns: |d| < VP_MARK_HW0 + 0.5 */
            lo = (-1.3 - dy * sn) / cs + VU_PIV_X - 0.5, hi = (1.3 - dy * sn) / cs + VU_PIV_X - 0.5;
        else { /* the shadow's columns too */
            lo2 = VU_SH_DX + (-6.5 - (dy - VU_SH_DY) * sn) / cs, hi2 = VU_SH_DX + (6.5 - (dy - VU_SH_DY) * sn) / cs;
            if (lo2 < lo) lo = lo2;
            if (hi2 > hi) hi = hi2;
            lo += VU_PIV_X - 1.5, hi += VU_PIV_X - 0.5 + 2; /* x + 0.5 = VU_PIV_X + dx */
        }
        xa = lo <= c[0] ? c[0] : lo >= c[2] ? c[2] : (int)lo;
        xb = hi >= c[2] ? c[2] : hi < c[0] ? c[0] : (int)hi + 1;
        double dx0 = xa + 0.5 - VU_PIV_X, t = dx0 * ux + dy * uy,
               d = dx0 * cs +
                   dy * sn; /* along and across the needle at x + 0.5, stepped by a column (the tick's budget) */
        for (x = xa; x < xb; ++x, t += ux, d += cs) {
            double t2 = t - ts, d2 = d - ds, al = 0, cov = 0;
            if (!drag && t2 > VU_R0 - 9.1 && t2 < VU_R1 + 9.1) { /* the shadow: the needle's shape moved, blurred */
                double tc = t2 < VU_R0 ? VU_R0 : t2 > VU_R1 ? VU_R1 : t2, hw = vp_hw(tc, h0, h1);
                if ((d2 < 0 ? -d2 : d2) < hw + 8.0) {
                    int lat = vp_phi(hw - d2) + vp_phi(hw + d2) - 65535, en;
                    if (lat > 0) {
                        /* (both ends 8 or more away: vp_phi's 65535 each, so the sum without the lookups) */
                        en = t2 - VU_R0 >= 8.0 && VU_R1 - t2 >= 8.0 ? 65535
                                                                    : vp_phi(t2 - VU_R0) + vp_phi(VU_R1 - t2) - 65535;
                        if (en > 0) al = (double)lat * en * (VP_SHADOW_ALPHA / 65535.0 / 65535.0);
                    }
                }
            }
            if (t > VU_R0 - 1 && t < VU_R1 + 1) { /* the needle: coverage of its edge and both ends */
                double w = vp_hw(t, h0, h1) + 0.5 - (d < 0 ? -d : d), e0 = t - VU_R0 + 0.5, e1 = VU_R1 - t + 0.5;
                if (w > 0 && e0 > 0 && e1 > 0) cov = (w > 1 ? 1 : w) * (e0 > 1 ? 1 : e0) * (e1 > 1 ? 1 : e1) * alpha;
            }
            if (al > 0.002 || cov > 0) {
                unsigned p = row[x];
                double r = p & 255, g = p >> 8 & 255, b = p >> 16 & 255;
                if (al > 0.002) r *= 1 - al, g *= 1 - al, b *= 1 - al;
                if (cov > 0)
                    r += ((double)(ink & 255) - r) * cov, g += ((double)(ink >> 8 & 255) - g) * cov,
                        b += ((double)(ink >> 16 & 255) - b) * cov;
                row[x] = 0xff000000u | (unsigned)(r + 0.5) | (unsigned)(g + 0.5) << 8 | (unsigned)(b + 0.5) << 16;
            }
        }
    }
}

/* A picture (w x h, at (ox, oy)) over the frame inside the rectangle d, by its alpha times scale / 255. */
static void vp_over(const unsigned *img, int ox, int oy, int w, int h, const int *d, int scale) {
    int x0 = d[0] > ox ? d[0] : ox, y0 = d[1] > oy ? d[1] : oy, x1 = d[2] < ox + w ? d[2] : ox + w,
        y1 = d[3] < oy + h ? d[3] : oy + h, x, y;
    for (y = y0; y < y1; ++y)
        for (x = x0; x < x1; ++x) {
            unsigned l = img[(y - oy) * w + x - ox];
            unsigned a = ((l >> 24) * (unsigned)scale + 127) / 255;
            if (a) vl.f[y * VN_W + x] = m1_mix(vl.f[y * VN_W + x], l, a);
        }
}

static void vp_union(int *d, const int *r) {
    if (d[2] <= d[0])
        memcpy(d, r, 16);
    else {
        if (r[0] < d[0]) d[0] = r[0];
        if (r[1] < d[1]) d[1] = r[1];
        if (r[2] > d[2]) d[2] = r[2];
        if (r[3] > d[3]) d[3] = r[3];
    }
}

/* Meter m, if its needle moved visibly (VP_SEE; one that has come to rest is drawn where it stopped), its lamp changed or force (the first look): the rectangle (the needle's old and new, the lamp's, with force the hood's) restored from vu_base,
 * then, as tools/vu_art.py compose, the lit lamp, the needle and the hood over what they touch; invalidated. The layers are locked. */
static int vp_needle_moved(const vp_meter *vm) {
    return !vm->drawn || __builtin_fabs(vm->x - vm->ad) >= VP_SEE || (!vm->v && vm->x != vm->ad);
}

/* The drag pointer is shown (it is on and stands VP_MARK_SHOW above the needle); it is to be drawn again (shown or hidden since, or moved visibly). */
static int vp_mark_shown(const vp_meter *vm) { return !vu.nohold && vm->mk - vm->x > VP_MARK_SHOW; }

static int vp_mark_moved(const vp_meter *vm) {
    int shown = vp_mark_shown(vm);
    return shown != vm->mk_drawn || (shown && __builtin_fabs(vm->mk - vm->mkd) >= VP_SEE);
}

static int vp_meter_changed(const vp_meter *vm) {
    return vp_needle_moved(vm) || vm->lvl != vm->lvl_drawn || vp_mark_moved(vm);
}

static void vp_meter_draw(int m, int force) {
    vp_meter *vm = &vu.m[m];
    int moved = force || vp_needle_moved(vm), lamp = force || vm->lvl != vm->lvl_drawn,
        mark = force || vp_mark_moved(vm);
    int shown = mark ? vp_mark_shown(vm) : vm->mk_drawn, d[4] = {0, 0, 0, 0}, nr[4], lr[4], hr[4], mr[4], c[4], y;
    double a = moved ? vm->x : vm->ad, ma = mark ? vm->mk : vm->mkd;
    if (!moved && !lamp && !mark) return;
    memcpy(mr, vm->mr, 16);
    if (mark && shown) vp_rect(m, ma, mr);
    lr[0] = VU_LAMP_X, lr[1] = VU_LAMP_Y + m * VU_METER_DY, lr[2] = lr[0] + VU_LAMP_W, lr[3] = lr[1] + VU_LAMP_H;
    hr[0] = VU_HOOD_X, hr[1] = VU_HOOD_Y + m * VU_METER_DY, hr[2] = hr[0] + VU_HOOD_W, hr[3] = hr[1] + VU_HOOD_H;
    vp_rect(m, a, nr);
    if (moved) {
        vp_union(d, nr);
        if (vm->drawn) vp_union(d, vm->r);
    }
    if (lamp) vp_union(d, lr);
    if (mark) {
        if (shown) vp_union(d, mr);
        if (vm->mk_drawn) vp_union(d, vm->mr);
    }
    if (force) vp_union(d, hr);
    for (y = d[1]; y < d[3]; ++y)
        memcpy(vl.f + y * VN_W + d[0], vl.base + y * VN_W + d[0], (unsigned)(d[2] - d[0]) * 4);
    if (vm->lvl) vp_over(vl.lamp, lr[0], lr[1], VU_LAMP_W, VU_LAMP_H, d, vm->lvl);
    if (shown) {
        c[0] = mr[0] > d[0] ? mr[0] : d[0], c[1] = mr[1] > d[1] ? mr[1] : d[1];
        c[2] = mr[2] < d[2] ? mr[2] : d[2], c[3] = mr[3] < d[3] ? mr[3] : d[3];
        if (c[2] > c[0] && c[3] > c[1]) vp_needle(m, ma, c, 1);
    }
    c[0] = nr[0] > d[0] ? nr[0] : d[0], c[1] = nr[1] > d[1] ? nr[1] : d[1];
    c[2] = nr[2] < d[2] ? nr[2] : d[2], c[3] = nr[3] < d[3] ? nr[3] : d[3];
    if (c[2] > c[0] && c[3] > c[1]) vp_needle(m, a, c, 0);
    vp_over(vl.hood, hr[0], hr[1], VU_HOOD_W, VU_HOOD_H, d, 255);
    vm->ad = a, vm->drawn = 1, vm->lvl_drawn = vm->lvl;
    vm->mkd = ma, vm->mk_drawn = shown;
    memcpy(vm->r, nr, 16);
    memcpy(vm->mr, mr, 16);
    if (vu.land) {
        int r[4];
        vp_union(vu.land_meter_dirty[m], d);
        vp_land_meter_bounds(m, d, r);
        if (r[2] > r[0] && r[3] > r[1]) vp_land_dirty((m ? 244 : 10) + r[0], 42 + r[1], r[2] - r[0], r[3] - r[1]);
    } else
        vp_dirty(d[0], d[1], d[2], d[3]);
    if (!vu.land) vp_flush(); /* landscape queues one full-view repaint after both meters */
}

/* A key's cell of the band: the play key in its look (the glyph, pressed), previous and next pressed from vu_keys, at rest from the base (the Vinyl page's vn_key). */
static void vp_key(int k) {
    unsigned *f = (unsigned *)bitmap_lock_buffer_for_write(vu.frame),
             *base = (unsigned *)bitmap_lock_buffer_for_read(vu.base),
             *keys = (unsigned *)bitmap_lock_buffer_for_read(vu.keys);
    int x0 = k == K_PREV   ? VN_PREV_X0
             : k == K_PLAY ? VN_PLAY_X0
                           : VN_NEXT_X0,
        x1 = k == K_PREV   ? VN_PLAY_X0
             : k == K_PLAY ? VN_NEXT_X0
                           : VN_NEXT_X1,
        down = vu.pressed == k,
        cell = k == K_PLAY ? (vu.playkey + 2 * down) * (VN_NEXT_X0 - VN_PLAY_X0)
               : down      ? (k == K_PREV ? VN_CELL_PREV : VN_CELL_NEXT)
                           : -1,
        x, y;
    if (f && base && keys) {
        for (y = VN_BAND_Y0; y < VN_BAND_Y1; ++y)
            for (x = x0; x < x1; ++x)
                f[y * VN_W + x] = cell < 0 ? base[y * VN_W + x] : keys[(y - VN_BAND_Y0) * VN_KEYS_W + cell + x - x0];
        if (vu.land) {
            vu.land_key_dirty = 1;
            vp_land_dirty(167, 254, 146, 56);
        } else
            vp_dirty(x0, VN_BAND_Y0, x1, VN_BAND_Y1);
    }
    if (f) bitmap_unlock_buffer(vu.frame);
    if (base) bitmap_unlock_buffer(vu.base);
    if (keys) bitmap_unlock_buffer(vu.keys);
}

static unsigned *vp_land_pixel(unsigned *f, int x, int y) { return f + x * VN_W + VN_W - 1 - y; }

static unsigned vp_interp(unsigned a, unsigned b, unsigned c, unsigned d, unsigned fx, unsigned fy) {
    unsigned out = 0xff000000u, s;
    for (s = 0; s < 24; s += 8) {
        unsigned v = ((a >> s) & 255) * (256 - fx) * (256 - fy) + ((b >> s) & 255) * fx * (256 - fy) +
                     ((c >> s) & 255) * (256 - fx) * fy + ((d >> s) & 255) * fx * fy;
        out |= ((v + 32768) >> 16) << s;
    }
    return out;
}

static void vp_land_copy(unsigned *out, const unsigned *in, int x, int y, int w, int h, int sx, int sy, int sw, int sh,
                         const int *dirty) {
    int i, j;
    unsigned short xs[226];
    unsigned char fs[226];
    int x0 = 0, y0 = 0, x1 = w, y1 = h;
    if (w <= 0 || w > 226) return;
    if (dirty) {
        x0 = dirty[0], y0 = dirty[1], x1 = dirty[2], y1 = dirty[3];
        if (x1 <= x0 || y1 <= y0) return;
    }
    for (i = x0; i < x1; ++i) {
        int qx = ((2 * i + 1) * sw * 128) / w - 128, x0 = qx >> 8, fx = qx & 255;
        if (x0 < 0) x0 = 0, fx = 0;
        if (x0 >= sw - 1) x0 = sw - 1, fx = 0;
        xs[i] = x0, fs[i] = fx;
    }
    for (j = y0; j < y1; ++j) {
        int qy = ((2 * j + 1) * sh * 128) / h - 128, y0 = qy >> 8, fy = qy & 255;
        if (y0 < 0) y0 = 0, fy = 0;
        if (y0 >= sh - 1) y0 = sh - 1, fy = 0;
        for (i = x0; i < x1; ++i) {
            int x0 = xs[i], fx = fs[i];
            *vp_land_pixel(out, x + i, y + j) =
                vp_interp(in[(sy + y0) * VN_W + sx + x0], in[(sy + y0) * VN_W + sx + x0 + !!fx],
                          in[(sy + y0 + !!fy) * VN_W + sx + x0], in[(sy + y0 + !!fy) * VN_W + sx + x0 + !!fx], fx, fy);
        }
    }
}

typedef struct {
    short x, y;
    unsigned short w, h, advance;
    unsigned char format, pitch;
    const unsigned char *data;
} vp_glyph;

static void vp_land_text(unsigned *f, void *font, void *label, int x, int y, int room, unsigned px) {
    char text[256];
    unsigned wide[96] = {0}, i, n;
    short vm[4];
    vp_glyph g;
    int pen = x;
    m1_text_utf8(label, text, sizeof text);
    n = strlen(text);
    tk_utf8_to_utf16_ex(text, n, wide, 95);
    wide[95] = 0;
    font_get_vmetrics(vm, font, px);
    for (i = 0; wide[i]; ++i) {
        int row, col;
        if (font_get_glyph(font, wide[i], px, &g)) continue;
        if (pen + g.advance > x + room) break;
        if (g.data && g.format == GLYPH_FORMAT_ALPHA)
            for (row = 0; row < g.h; ++row)
                for (col = 0; col < g.w; ++col) {
                    int gx = pen + g.x + col, gy = y + g.y + vm[0] + row;
                    unsigned a = g.data[row * g.w + col];
                    if (a && gx >= x && gx < x + room && gy >= y && gy < y + (int)px + 6) {
                        unsigned *p = vp_land_pixel(f, gx, gy);
                        *p = m1_mix(*p, vp_faces[vu.face].land, a);
                    }
                }
        pen += g.advance + 1;
    }
}

/* The landscape's plate at (x, y): the portrait plate's band of rows 350 .. 419, stretched across and mirrored down (a wrap would show a step every 70 rows where
 * the plate's light changes from top to bottom). */
static unsigned vp_land_plate(const unsigned *in, int x, int y) {
    int r = y % 140;
    return in[(350 + (r < 70 ? r : 139 - r)) * VN_W + x * VN_W / 480];
}

static void vp_land_clean(unsigned *out, const unsigned *in, int x, int y, int w, int h) {
    int i, j;
    for (j = y; j < y + h; ++j)
        for (i = x; i < x + w; ++i) *vp_land_pixel(out, i, j) = vp_land_plate(in, i, j);
}

/* The portrait's w x h at (sx, sy) to the landscape's (x, y) without the portrait plate around it: a pixel close to its row's plate (the average of the four pixels
 * at ex, ex + 2, ex + 4, ex + 6 of the same portrait row, plate beside the box) takes the landscape's plate, one far from it (a key, the chevron) is copied, and
 * those between are mixed (their soft shadows), so no box of the other plate shows round them. */
static void vp_land_lift(unsigned *out, const unsigned *in, int x, int y, int w, int h, int sx, int sy, int ex) {
    int i, j, k, c;
    for (j = 0; j < h; ++j) {
        const unsigned *row = in + (sy + j) * VN_W;
        unsigned est[3] = {0, 0, 0};
        for (k = 0; k < 8; k += 2)
            for (c = 0; c < 3; ++c) est[c] += (row[ex + k] >> (8 * c)) & 255;
        for (i = 0; i < w; ++i) {
            unsigned p = row[sx + i], d = 0, a;
            for (c = 0; c < 3; ++c) {
                int e = (int)((p >> (8 * c)) & 255) - (int)((est[c] + 2) >> 2);
                if ((unsigned)(e < 0 ? -e : e) > d) d = (unsigned)(e < 0 ? -e : e);
            }
            a = d <= VP_LIFT_LO ? 0 : d >= VP_LIFT_HI ? 255 : (d - VP_LIFT_LO) * 255 / (VP_LIFT_HI - VP_LIFT_LO);
            *vp_land_pixel(out, x + i, y + j) = m1_mix(vp_land_plate(in, x + i, y + j), p, a);
        }
    }
}

static void vp_land_paint(void *canvas) {
    int rect[4] = {0, 0, VN_W, VN_H};
    unsigned *out = vu.output ? (unsigned *)bitmap_lock_buffer_for_write(vu.output) : (void *)0;
    const unsigned *in = (const unsigned *)bitmap_lock_buffer_for_read(vu.frame);
    void *font;
    if (out && in) {
        if (!vu.land_ready) {
            vp_land_clean(out, in, 0, 0, 480, 320);
            vp_land_lift(out, in, 0, 0, 32, 24, 0, 0, 34);
            vu.land_ready = 1;
            vu.land_text_dirty = VP_TEXT_ALL;
            vu.land_key_dirty = vu.land_top_dirty = 1;
            vu.land_meter_dirty[0][0] = 12, vu.land_meter_dirty[0][1] = 26;
            vu.land_meter_dirty[0][2] = 308, vu.land_meter_dirty[0][3] = 180;
            vu.land_meter_dirty[1][0] = 12, vu.land_meter_dirty[1][1] = 188;
            vu.land_meter_dirty[1][2] = 308, vu.land_meter_dirty[1][3] = 342;
        }
        if (vu.land_meter_dirty[0][2] > vu.land_meter_dirty[0][0]) {
            int r[4];
            vp_land_meter_bounds(0, vu.land_meter_dirty[0], r);
            vp_land_copy(out, in, 10, 42, 226, 118, 12, 26, 296, 154, r);
            memset(vu.land_meter_dirty[0], 0, sizeof vu.land_meter_dirty[0]);
        }
        if (vu.land_meter_dirty[1][2] > vu.land_meter_dirty[1][0]) {
            int r[4];
            vp_land_meter_bounds(1, vu.land_meter_dirty[1], r);
            vp_land_copy(out, in, 244, 42, 226, 118, 12, 188, 296, 154, r);
            memset(vu.land_meter_dirty[1], 0, sizeof vu.land_meter_dirty[1]);
        }
        if (vu.land_key_dirty) {
            vp_land_lift(out, in, 167, 254, 146, 56, 174, 420, 164);
            vu.land_key_dirty = 0;
        }
        if (vu.land_top_dirty) { /* the top keys over the landscape's own plate (no seam): VP_LAND_TOP_DX right of where they are in portrait */
            int x, y;
            vp_land_clean(out, in, VU_TOP_X0 + VP_LAND_TOP_DX, VU_TOP_Y0, VU_TOP_X1 - VU_TOP_X0, VU_TOP_Y1 - VU_TOP_Y0);
            for (y = VU_TOP_Y0; y < VU_TOP_Y1; ++y)
                for (x = VU_TOP_X0; x < VU_TOP_X1; ++x) {
                    unsigned *p = vp_land_pixel(out, x + VP_LAND_TOP_DX, y);
                    vp_top_ink(p, *p, x, y);
                }
            vu.land_top_dirty = 0;
        }
        if (vu.land_text_dirty) {
            widget_prepare_text_style(vu.title, canvas);
            font = *(void **)((char *)canvas + CANVAS_FONT);
            if (font) {
                if (vu.land_text_dirty & VP_TEXT_STATUS) {
                    vp_land_clean(out, in, 34, 0, 280, 24);
                    vp_land_text(out, font, vu.status, 34, 5, 280, 10);
                }
                if (vu.land_text_dirty & VP_TEXT_TITLE) {
                    vp_land_clean(out, in, 16, 190, 448, 28);
                    vp_land_text(out, font, vu.title, 16, 190, 448, 22);
                }
                if (vu.land_text_dirty & VP_TEXT_ARTIST) {
                    vp_land_clean(out, in, 16, 218, 448, 22);
                    vp_land_text(out, font, vu.artist, 16, 218, 448, 14);
                }
                if (vu.land_text_dirty & VP_TEXT_TIMES) {
                    vp_land_clean(out, in, 16, 280, 145, 22);
                    vp_land_text(out, font, vu.times, 16, 280, 145, 12);
                }
                vu.land_text_dirty = 0;
            }
        }
    }
    if (in) bitmap_unlock_buffer(vu.frame);
    if (out) bitmap_unlock_buffer(vu.output);
    vu.land_retry = !out || !in;
    if (!vu.land_retry) vu.land_cached = 1;
    /* A clipped landscape paint must never draw pixels from the portrait buffer. */
    if (vu.land_cached) canvas_draw_image(canvas, vu.output, rect, rect);
}

static int vp_on_paint(void *ctx, void *e) {
    void *canvas = e ? *(void **)((char *)e + EVENT_PAINT_CANVAS) : (void *)0;
    int src[4];
    (void)ctx;
    if (!canvas || !vu.win || !vu.frame) return RET_OK;
    if (vu.land) {
        vp_land_paint(canvas);
        return RET_OK;
    }
    src[0] = 0, src[1] = 0, src[2] = VN_W, src[3] = VN_H;
    canvas_draw_image(canvas, vu.frame, src, src);
    return RET_OK;
}

/* ---------------------------------------------------------------------------
 * What the page shows: the player, the record, the status bar and the clock, looked at on the timer (the text parts are the Vinyl page's)
 */
static int vp_volume(void) { /* the status bar's label_volume text, read only (never set) */
    void *bar = *(void **)SYSTEM_BAR, *lab = bar ? widget_lookup(bar, "label_volume", 1) : (void *)0;
    char buf[16];
    int v = 0, i;
    if (!lab) return 0;
    buf[0] = 0;
    m1_text_utf8(lab, buf, sizeof buf);
    for (i = 0; buf[i] >= '0' && buf[i] <= '9' && i < 4; ++i) v = v * 10 + buf[i] - '0';
    return v;
}

static unsigned vp_track_key(void *t) {
    unsigned h = cc_fnv(cc_fnv(cc_fnv(FNV_SEED, cc_str(t, REC_PATH)), cc_str(t, REC_TITLE)), cc_str(t, REC_NAME));
    return h | !h;
}

static void vp_copy(char *dst, unsigned size, const char *s) {
    unsigned n = 0;
    while (s[n] && n + 1 < size) dst[n] = s[n], ++n;
    while (n && ((unsigned char)s[n] & 0xc0) == 0x80 && s[n]) --n; /* a cut never leaves half a UTF-8 character */
    dst[n] = 0;
}

/* "VOL 42 | FLAC 24/96 | DR 9 | 21:07" (tools/vu_art.py status_text): the format, depth and rate are the cassette's (tape_format); the DR is the file's tag (dr_tag), left out when it has none. */
static void vp_status(char *out, unsigned size) {
    char dr[16], clock[12];
    dr[0] = 0;
    if (vu.dr_text) snprintf(dr, sizeof dr, "DR %d | ", vu.dr_text - 1);
    dt_clock(clock, sizeof clock, vu.hh, vu.mm, 0);
    snprintf(out, size, "VOL %d | %s%s%s%s", vu.vol, vu.fmt_text, vu.fmt_text[0] ? " | " : "", dr, clock);
}

static int vp_moving(void) {
    int i;
    if (vu.playing) return 1;
    for (i = 0; i < 2; ++i) {
        const vp_meter *m = &vu.m[i];
        if (m->lit || m->lvl || __builtin_fabs(m->tgt - m->x) > 1e-4 || __builtin_fabs(m->v) > 1e-3 || m->x != m->ad ||
            (!vu.nohold && m->mk != m->x))
            return 1;
    }
    return 0;
}

/* The lamp follows the same automatic-reference meter scale as the needles,
 * not raw sample peaks.  That keeps loud modern masters from permanently
 * pinning the LED red. */
static double vp_lamp_level(const vp_meter *m) {
    double f = (m->x + VP_SWEEP) / (2.0 * VP_SWEEP);
    return f <= 0.0 ? 0.0 : f >= 1.0 ? 1.0 : f;
}

/* Meter i's PEAK lamp at now: lit by a fresh block's peak (lamp above), held VU_HOLD_MS after the last, then its afterglow, linear in alpha over VU_GLOW_MS. Lit or dark alike, so
 * the Peak Lamp style shows the same lamp. */
static void vp_peak(int i, int fresh, unsigned now) {
    vp_meter *m = &vu.m[i];
    if (fresh && (vu.pk[i] >= VP_PEAK_FS || vu.pk[i] * vu.pk[i] >= vp_lv.lt * VP_G11))
        m->lit = 1, m->until = now + VU_HOLD_MS;
    else if (m->lit && (int)(now - m->until) >= 0)
        m->lit = 0;
    if (m->lit)
        m->lvl = 255;
    else if (m->lvl) {
        int el = (int)(now - m->until);
        m->lvl = el >= VU_GLOW_MS ? 0 : 255 * (VU_GLOW_MS - el) / VU_GLOW_MS;
    }
}

static void vp_lamp_show(void) {
    if (vp_in.beat) vp_in.beat = 0, tl_vu_hit();
    tl_vu_peak(vu.m[0].lvl > vu.m[1].lvl ? vu.m[0].lvl : vu.m[1].lvl);
    tl_vu_levels(vp_lamp_level(&vu.m[0]), vp_lamp_level(&vu.m[1]));
}

/* One look at everything: the text, the record, the needles, the lamps, the keys; draws what changed and invalidates it. */
static void vp_update(int force) {
    void *t = cc_playing();
    int pos = 0, len = 0, vol, playing = mclGetPlayStatus() == 2, status = force, fresh = 0, text_changed = 0, i;
    double full;
    unsigned key = t ? vp_track_key(t) : 0, now = time_now_ms(), dt = now - vu.t_last;
    long secs = time((long *)0);
    int hh = vu.hh, mm = vu.mm;
    if (force || secs != vu.clock_second) {
        const int *tm = secs > 1577836800L ? localtime(&secs) : (const int *)0;
        vu.clock_second = secs;
        hh = tm ? tm[2] : 0;
        mm = tm ? tm[1] : 0;
    }
    char line[96];
    if (force) vu.key = ~0u;
    if (!vu.t_last || dt > VN_DT_MAX)
        dt = vu.t_last ? VN_DT_MAX : 0; /* the first look moves nothing; a stalled loop never jumps */
    vu.t_last = now | !now;
    if (!t || get_playtimeandlength(&pos, &len) != 1 || len <= 0) pos = len = 0;
    if (pos < 0) pos = 0;
    if (pos > len) pos = len;
    if (len > 65535) len = 65535, pos = pos > len ? len : pos;
    if (key != vu.key) {
        const char *s = t ? cc_str(t, REC_TITLE) : "";
        if (t && !*s) s = cc_str(t, REC_NAME);
        vu.key = key;
        vp_copy(line, sizeof line, t ? s : TR("Not Playing"));
        ly_title_face(vu.title, line);
        widget_set_text_utf8(vu.title, line);
        vp_copy(line, sizeof line, t ? cc_str(t, REC_ARTIST) : "");
        widget_set_text_utf8(vu.artist, line);
        text_changed |= VP_TEXT_TITLE | VP_TEXT_ARTIST;
        vu.pos = -1, status = 1;
    }
    if (status ||
        secs !=
            vu.fmt_second) { /* read once a second: the player reports a new track's rate a moment after it starts */
        char fmt[sizeof vu.fmt_text];
        fmt[0] = 0;
        if (t) tape_format(t, fmt, sizeof fmt);
        vu.fmt_second = secs;
        if (strcmp(fmt, vu.fmt_text)) vp_copy(vu.fmt_text, sizeof vu.fmt_text, fmt), status = 1;
    }
    if (pos != vu.pos || len != vu.len) {
        vu.pos = pos, vu.len = len;
        snprintf(line, sizeof line, "%d:%02d  -%d:%02d", pos / 60, pos % 60, (len - pos) / 60, (len - pos) % 60);
        widget_set_text_utf8(vu.times, line);
        text_changed |= VP_TEXT_TIMES;
    }
    if (key != vu.dr_key) { /* another track: its file's DR tag, read once (a stream's address is never opened) */
        const char *path = t ? cc_str(t, REC_PATH) : "";
        int dr = *path == '/' ? dr_tag(path) + 1 : 0;
        vu.dr_key = key;
        if (dr != vu.dr_text) vu.dr_text = dr, status = 1;
    }
    vol = vp_volume();
    if (status || vol != vu.vol || hh != vu.hh || mm != vu.mm) {
        vu.vol = vol, vu.hh = hh, vu.mm = mm;
        vp_status(line, sizeof line);
        widget_set_text_utf8(vu.status, line);
        text_changed |= VP_TEXT_STATUS;
    }
    vu.playing = playing;
    /* the levels: only a player that plays has any; a torn read (the player writing as it was read) keeps the last */
    if (playing) {
        long long us = vp_now_us();
        int r = vp_read();
        if (r == 1) vp_take(us);
        if (r >= 0) vu.sig = r == 1 && vp_signal(us), fresh = vu.sig;
        vu.t_prev = us;
    } else
        vu.sig = 0, vu.t_prev = 0;
    /* the rms at +3 VU: the reference this look is read against (the level learns from the look after it, below) */
    full = sqrt(vp_lv.lt) * VP_G3;
    for (i = 0; i < 2; ++i) {
        vp_meter *m = &vu.m[i];
        m->tgt = vu.sig ? vp_angle(vu.rms[i], full) : VP_PARK;
        vp_peak(i, fresh, now);
        vp_step(m, (int)dt);
    }
    if (fresh) {
        double p0 = vu.rms[0] * vu.rms[0], p1 = vu.rms[1] * vu.rms[1];
        vp_level(p0 > p1 ? p0 : p1, dt);
    }
    vp_lamp_show();
    if (force || vp_meter_changed(&vu.m[0]) || vp_meter_changed(&vu.m[1])) {
        if (vp_lock()) {
            vp_meter_draw(0, force);
            vp_meter_draw(1, force);
        }
        vp_unlock();
    }
    if (force || playing != vu.playkey) {
        vu.playkey = playing;
        for (i = force ? K_PREV : K_PLAY; i <= (force ? K_NEXT : K_PLAY); ++i) vp_key(i);
    }
    if (vu.land && text_changed) vp_land_mark_text(text_changed);
    if (vu.land && (force || !vu.land_ready || vu.land_retry)) vp_dirty(0, 0, VN_W, VN_H);
    vp_flush();
}

/* ---------------------------------------------------------------------------
 * The timer, the window's events
 */
/* The dark tick for VU Light: TL_VU_FAST_MS for a style that flashes on a beat or a peak or a reminder's blink (tl_vu_fast), else VU_LED_DARK_MS. */
static unsigned vp_led_ms(void) {
    unsigned fast = tl_vu_fast();
    return fast ? fast : VU_LED_DARK_MS;
}

static unsigned vp_want_ms(void) {
    return !m1_screen_lit() ? (tl_vu_dark() ? vp_led_ms() : VU_LED_DARK_MS)
           : vp_moving()    ? saver_frame_ms(vu.land ? VP_LAND_MS : VU_TICK_MS)
                            : VN_IDLE_MS;
} /* screen off: a slow check, no visual work (docs/modules/vinyl.md "Timer and idle power") */

/* The VU page remains the sole owner of the lamp while it is open. With the
 * screen off, keep only the already-available level record fresh: no widgets,
 * frames or needles are painted, and no audio data is changed. */
static void vp_led_dark_tick(void) {
    unsigned now = time_now_ms(), dt = now - vu.t_last;
    int fresh = 0, i, playing = mclGetPlayStatus() == 2;
    double full;
    if (!vu.t_last || dt > VN_DT_MAX) dt = vu.t_last ? VN_DT_MAX : 0;
    vu.t_last = now | !now;
    vu.playing = playing;
    if (playing) {
        long long us = vp_now_us();
        int r = vp_read();
        if (r == 1) vp_take(us);
        if (r >= 0) vu.sig = r == 1 && vp_signal(us), fresh = vu.sig;
        vu.t_prev = us;
    } else
        vu.sig = 0, vu.t_prev = 0;
    full = sqrt(vp_lv.lt) * VP_G3;
    for (i = 0; i < 2; ++i) {
        vu.m[i].tgt = vu.sig ? vp_angle(vu.rms[i], full) : VP_PARK;
        vp_peak(i, fresh, now);
        vp_step(&vu.m[i], (int)dt);
    }
    if (fresh) {
        double p0 = vu.rms[0] * vu.rms[0], p1 = vu.rms[1] * vu.rms[1];
        vp_level(p0 > p1 ? p0 : p1, dt);
    }
    vp_lamp_show();
}

static void vp_retime(void) {
    unsigned want = vp_want_ms();
    if (vu.timer && want != vu.ival) {
        timer_modify(vu.timer, want);
        vu.ival = want;
    }
}

static int vp_tick(const void *timer) {
    (void)timer;
    if (!vu.win || (!vu.fg && !vu.dark_hold)) {
        vu.timer = 0;
        return RET_OK;
    }
    scrobble_note(cc_playing()); /* lit or dark (patch/scrobble.c) */
    vp_watch(m1_screen_lit() || tl_vu_dark());
    if (m1_screen_lit() && !vu.dark_hold) {
        vp_update(0);
        idle_keep_awake();
    } else if (tl_vu_dark())
        vp_led_dark_tick();
    vp_retime();
    return RET_REPEAT;
}

static int vp_first(const void *timer) {
    (void)timer;
    vu.timer = 0;
    if (!vu.win || (!vu.fg && !vu.dark_hold)) return RET_OK;
    vp_watch(m1_screen_lit() || tl_vu_dark());
    if (!m1_screen_lit() || vu.dark_hold) { /* no painting while the screen is dark */
        if (tl_vu_dark()) vp_led_dark_tick();
        vu.timer = timer_add(vp_first, (void *)0, tl_vu_dark() ? vp_led_ms() : POD_DARK_MS);
        return RET_OK;
    }
    vp_update(1);
    vu.ival = vp_want_ms();
    vu.timer = timer_add(vp_tick, (void *)0, vu.ival);
    return RET_OK;
}

static void vp_free(void) {
    void **b[6] = {&vu.frame, &vu.base, &vu.keys, &vu.hood, &vu.lamp, &vu.output};
    int i;
    for (i = 0; i < 6; ++i)
        if (*b[i]) bitmap_destroy(*b[i]), *b[i] = (void *)0;
}

static void vp_unarm(void) { m1_timer_stop(&vu.timer); }

static void vp_release(void) { /* the touch is over (or never was): a key held is let go */
    int was = vu.pressed;
    vu.touch = 0, vu.down = K_NONE, vu.pressed = K_NONE;
    if (was && vu.frame) vp_key(was), vp_flush();
}

static int vp_on_background(void *ctx, void *e) {
    (void)e;
    if (!vu.win || ctx != vu.win) return RET_OK;
    vu.tap_armed = vu.tap_second = 0;
    vu.fg = 0;
    if (vu.dark_hold && tl_vu_enabled()) {
        vp_release();
        return RET_OK;
    }
    tl_vu_end();
    vp_unarm();
    vp_watch(0); /* covered (another page, or the lock screen as the screen goes dark: no tick runs then) */
    vp_release();
    return RET_OK;
}

static int vp_on_foreground(void *ctx, void *e) {
    (void)e;
    if (!vu.win || ctx != vu.win) return RET_OK;
    vu.fg = 1;
    tl_vu_begin();
    vp_watch(m1_screen_lit() || tl_vu_dark());
    if (!vu.timer) vu.timer = timer_add(vp_first, (void *)0, VN_FIRST_MS);
    return RET_OK;
}

void vupage_on_dark(void) {
    vu.tap_armed = vu.tap_second = 0;
    if (vu.win && vu.fg && tl_vu_dark())
        vu.dark_hold = 1; /* (Follow Screen on: the lamp goes dark with the screen, nothing is held) */
}

void vupage_on_wake(void) {
    if (!vu.win || !vu.dark_hold) return;
    vu.dark_hold = 0;
    if (!vu.fg) {
        tl_vu_end();
        vp_unarm();
        vp_watch(0);
    }
}

static int vp_on_destroy(void *ctx, void *e) {
    (void)e;
    if (ctx != vu.win) return RET_OK; /* an earlier window's end leaves a newer page alone */
    vp_unarm();
    tl_vu_end();
    vp_free();
    unlink(VU_FILE); /* nobody watches: the player stops measuring at its next block */
    memset(&vu, 0, sizeof vu);
    return RET_OK;
}

/* ---------------------------------------------------------------------------
 * Touch
 */
static void vp_local(void *e, int *x, int *y) {
    int pt[2];
    pt[0] = *(int *)((char *)e + PE_X), pt[1] = *(int *)((char *)e + PE_Y);
    widget_to_local(vu.view, pt);
    *x = pt[0], *y = pt[1];
}

__attribute__((noinline)) int vp_hit(int x, int y) {
    if (vu.land) {
        int px = x;
        x = y, y = VN_W - 1 - px;
        if (x >= 0 && x < VN_CLOSE_X1 && y >= 0 && y < VN_CLOSE_Y1) return K_CLOSE;
        if (y >= 0 && y < VU_TOP_HIT_Y1 && x >= VU_TOP_HIT_X0 + VP_LAND_TOP_DX && x < VU_TOP_HIT_X1 + VP_LAND_TOP_DX)
            return x < VU_TOP_HIT_MID + VP_LAND_TOP_DX ? K_HOLD : K_FACE;
        if (y >= 254 && y < 310 && x >= 167 && x < 313) return x < 213 ? K_PREV : x < 259 ? K_PLAY : K_NEXT;
        return x >= 0 && x < 480 && y >= 0 && y < 320 ? K_BODY : K_NONE;
    }
    if (x >= 0 && x < VN_CLOSE_X1 && y >= 0 && y < VN_CLOSE_Y1) return K_CLOSE;
    if (y >= 0 && y < VU_TOP_HIT_Y1 && x >= VU_TOP_HIT_X0 && x < VU_TOP_HIT_X1)
        return x < VU_TOP_HIT_MID ? K_HOLD : K_FACE;
    if (y >= VN_BAND_Y0 && y < VN_H && x >= VN_PREV_X0 && x < VN_NEXT_X1)
        return x < VN_PLAY_X0 ? K_PREV : x < VN_NEXT_X0 ? K_PLAY : K_NEXT;
    if (x >= 0 && x < VN_W && y >= 0 && y < VN_H) return K_BODY;
    return K_NONE;
}

/* Face f's pictures (vp_faces) in place of the shown ones, the frame restored from its base: 1, or 0 when one could not be read (nothing is changed). */
static int vp_face_load(int f) {
    void *base = m1_asset_rgba(vu.win, vp_faces[f].base, VN_W, VN_H, 0);
    void *keys = m1_asset_rgba(vu.win, vp_faces[f].keys, VN_KEYS_W, VN_BAND_Y1 - VN_BAND_Y0, 0);
    void *hood = m1_asset_rgba(vu.win, vp_faces[f].hood, VU_HOOD_W, VU_HOOD_H, 0);
    unsigned *fr =
        base && keys && hood && vu.frame ? (unsigned *)bitmap_lock_buffer_for_write(vu.frame) : (unsigned *)0;
    const unsigned *b = fr ? (const unsigned *)bitmap_lock_buffer_for_read(base) : (const unsigned *)0;
    if (b) {
        memcpy(fr, b, (unsigned)VN_W * VN_H * 4);
        bitmap_unlock_buffer(base);
    }
    if (fr) bitmap_unlock_buffer(vu.frame);
    if (!b) {
        if (base) bitmap_destroy(base);
        if (keys) bitmap_destroy(keys);
        if (hood) bitmap_destroy(hood);
        return 0;
    }
    if (vu.base) bitmap_destroy(vu.base);
    if (vu.keys) bitmap_destroy(vu.keys);
    if (vu.hood) bitmap_destroy(vu.hood);
    vu.base = base, vu.keys = keys, vu.hood = hood, vu.face = f;
    vu.m[0].mk_drawn = vu.m[1].mk_drawn = 0; /* the frame is the bare base again */
    return 1;
}

/* The labels in the face's colours: the title, the artist, then the times and the status. */
static void vp_labels(void) {
    void *labels[4] = {vu.title, vu.artist, vu.times, vu.status};
    static const char *const props[3] = {"style:normal:text_color", "style:disable:text_color",
                                         "style:focused:text_color"};
    int i, j;
    for (i = 0; i < 4; ++i)
        for (j = 0; j < 3; ++j) widget_set_prop_str(labels[i], props[j], vp_faces[vu.face].ink[i < 2 ? i : 2]);
}

static void vp_toggle(int key) {
    if (key == K_ROTATE) {
        void *labels[4] = {vu.title, vu.artist, vu.times, vu.status};
        int i;
        if (vu.land) {
            vu.land = 0;
            if (vu.output) bitmap_destroy(vu.output);
            vu.output = (void *)0;
        } else {
            vu.output = bitmap_create_ex(VN_W, VN_H, VN_W * 4, BITMAP_RGBA8888);
            if (!vu.output) return;
            vu.land = 1;
        }
        vu.land_ready = vu.land_cached = vu.land_retry = 0;
        for (i = 0; i < 4; ++i) widget_set_visible(labels[i], !vu.land, 0), widget_set_sensitive(labels[i], 0);
    } else if (key == K_FACE) {
        if (!vp_face_load((vu.face + 1) % VU_FACES))
            return; /* a picture that could not be read: the face shown stays */
        vp_labels();
        vp_top_keys();
        vu.land_ready = 0;
        vp_update(1);
    } else {
        vu.nohold = !vu.nohold;
        vp_top_keys();
        vp_update(0);
        vp_retime();
    }
    vp_view_save();
    if (key != K_HOLD) vp_dirty(0, 0, VN_W, VN_H);
    vp_flush();
}

/* DOWN, UP and ABORT of the view; nothing else is bound and nothing is grabbed (a MOVE is never consumed here: the stock pull-down from the top edge reads the drag itself). A tap on the
 * page does nothing but arm the double tap: a second one that goes down within VP_DOUBLE_MS of its UP and VP_DOUBLE_PX of where it was rotates the view. */
static int vp_on_touch(void *ctx, void *e) {
    int type, x, y;
    (void)ctx;
    if (!e || !vu.win) return RET_OK;
    type = *(int *)e;
    if (type == EVT_POINTER_DOWN) {
        unsigned now;
        int tx, ty;
        vp_release();
        vp_local(e, &x, &y);
        vu.touch = 1, vu.sx = x, vu.sy = y, vu.down = vp_hit(x, y);
        now = (unsigned)time_now_ms(), tx = x - vu.tap_x, ty = y - vu.tap_y;
        vu.tap_second = vu.down == K_BODY && vu.tap_armed && now - vu.tap_at <= VP_DOUBLE_MS && tx >= -VP_DOUBLE_PX &&
                        tx <= VP_DOUBLE_PX && ty >= -VP_DOUBLE_PX && ty <= VP_DOUBLE_PX;
        vu.tap_armed = 0;
        if (vu.down >= K_PREV && vu.down <= K_NEXT) vu.pressed = vu.down, vp_key(vu.down), vp_flush();
    } else if (type == EVT_POINTER_UP && vu.touch) {
        int dx, dy, down = vu.down, hit, second = vu.tap_second;
        vu.tap_second = 0;
        vp_local(e, &x, &y);
        dx = x - vu.sx, dy = y - vu.sy, hit = vp_hit(x, y);
        vp_release();
        if (hit != down) return RET_OK;
        if (down == K_CLOSE) {
            m1_back_down();
            return RET_OK;
        }
        if (down == K_FACE || down == K_HOLD) {
            vp_toggle(down);
            return RET_OK;
        }
        if (down == K_BODY && ((dx < 0 ? -dx : dx) >= VP_TAP_PX || (dy < 0 ? -dy : dy) >= VP_TAP_PX)) return RET_OK;
        if (down == K_BODY) {
            if (second)
                vp_toggle(K_ROTATE);
            else
                vu.tap_armed = 1, vu.tap_x = x, vu.tap_y = y, vu.tap_at = (unsigned)time_now_ms();
            return RET_OK;
        }
        if (down == K_PLAY)
            playpause_quick_click();
        else if (down == K_NEXT)
            next_quick_click(
                e, 0); /* the click's own event: stock reads its time and ignores a click within 250 ms of the last */
        else if (down == K_PREV)
            prev_quick_click(e, 0);
        else
            return RET_OK;
        vp_update(0); /* the page looks again at once: the key's glyph follows without waiting a tick */
        vp_retime();
    } else if (type == EVT_POINTER_ABORT) {
        vu.tap_second = 0;
        vp_release();
    }
    return RET_OK;
}

/* ---------------------------------------------------------------------------
 * The mark, open
 */
/* The file the player's tap looks for: just the magic (the player writes the record over it); 1 when it was made. */
static int vp_mark(void) {
    void *f = fopen(VU_FILE, "wb");
    if (!f) return 0;
    fwrite(VU_MAGIC, 1, 8, f);
    fclose(f);
    return 1;
}

/* The mark exists while the page is in front and the screen is lit: nobody sees the needles otherwise, so the player does not measure. Acts only on a change;
 * a mark that could not be made is not remembered, so the next call tries again. */
static void vp_watch(int on) {
    on = on != 0;
    if (on == vu.watch) return;
    if (on) {
        if (!vp_mark()) return;
    } else
        unlink(VU_FILE);
    vu.watch = on;
}

/* A foreground page may borrow the same meter without allocating its artwork.
 * It cannot take the shared state from a VU page, even a background one. */
static int vu_lamp_borrowed __attribute__((section(".scratch")));
int vu_lamp_open(void) {
    int i;
    if (vu.win || vu_lamp_borrowed || !tl_vu_enabled()) return 0;
    memset(&vu, 0, sizeof vu);
    memset(&vp_in, 0, sizeof vp_in);
    vp_lv.lt = VP_LT0;
    vp_lv.peg = vp_lv.fast = 0;
    for (i = 0; i < 2; ++i) vu.m[i].x = vu.m[i].tgt = vu.m[i].mk = VP_PARK;
    vp_mark();
    tl_vu_begin();
    vu_lamp_borrowed = 1;
    return 1;
}
void vu_lamp_tick(void) {
    if (vu_lamp_borrowed) vp_led_dark_tick();
}
void vu_lamp_close(void) {
    if (!vu_lamp_borrowed) return;
    vu_lamp_borrowed = 0;
    tl_vu_end();
    unlink(VU_FILE);
    memset(&vu, 0, sizeof vu);
}

/* Demo starts: a mark left by an earlier run (the page closed by a crash, the player kept measuring) goes; /tmp is empty after a reboot anyway. Called from home_boot. */
void vupage_boot(void) { unlink(VU_FILE); }

/* Open: the page. 0 once it is up (or already open); -1 when it could not open (nothing is left of it). */
int vupage_open(void) {
    int saved;
    /* The VU page takes precedence even if the previous page's background
     * notification has not run yet. Its later release is then harmless. */
    if (vu_lamp_borrowed) vu_lamp_close();
    /* A background page is not on screen. The caller must restack it;
     * a window being destroyed must not be reported as a successful open. */
    if (vu.win) return vu.fg ? 0 : -1;
    memset(&vu, 0, sizeof vu);
    saved = vp_view_load();
    memset(&vp_in, 0, sizeof vp_in); /* the beat starts again at every open too */
    /* the reference starts again at every open, and stays over track changes */
    vp_lv.lt = VP_LT0;
    vp_lv.peg = vp_lv.fast = 0;
    vu.win = window_open("m1plus_vu");
    if (!vu.win) {
        memset(&vu, 0, sizeof vu);
        return -1;
    }
    widget_on(vu.win, EVT_DESTROY, vp_on_destroy, vu.win);
    vu.view = widget_lookup(vu.win, "vu_view", 1);
    vu.title = widget_lookup(vu.win, "vu_title", 1);
    vu.artist = widget_lookup(vu.win, "vu_artist", 1);
    vu.times = widget_lookup(vu.win, "vu_times", 1);
    vu.status = widget_lookup(vu.win, "vu_status", 1);
    if (vu.view && vu.title && vu.artist && vu.times && vu.status) {
        vu.lamp = m1_asset_rgba(vu.win, "vu_lamp", VU_LAMP_W, VU_LAMP_H, 0);
        vu.frame = bitmap_create_ex(VN_W, VN_H, VN_W * 4, BITMAP_RGBA8888);
        /* the saved face, or the default when its pictures could not be read */
        if (vu.lamp && vu.frame && (vp_face_load(saved & 3) || (saved & 3 && vp_face_load(0)))) {
            int i;
            vu.fg = 1;
            vu.key = ~0u;
            vu.playkey = -1;
            for (i = 0; i < 2; ++i) vu.m[i].x = vu.m[i].tgt = vu.m[i].mk = VP_PARK, vu.m[i].v = VP_KICK;
            vu.nohold = saved >> 3 & 1;
            vp_labels();
            vp_top_keys();
            vu.restoring = 1;
            if (saved & 4) vp_toggle(K_ROTATE);
            vu.restoring = 0;
            widget_on(vu.win, EVT_WINDOW_TO_BG, vp_on_background, vu.win);
            widget_on(vu.win, EVT_WINDOW_TO_FG, vp_on_foreground, vu.win);
            widget_on(vu.view, EVT_POINTER_DOWN, vp_on_touch, (void *)0);
            widget_on(vu.view, EVT_POINTER_UP, vp_on_touch, (void *)0);
            widget_on(vu.view, EVT_POINTER_ABORT, vp_on_touch, (void *)0);
            widget_on(vu.view, EVT_AFTER_PAINT, vp_on_paint, (void *)0);
            vp_watch(m1_screen_lit() || tl_vu_dark());
            tl_vu_begin();
            vu.timer = timer_add(vp_first, (void *)0, VN_FIRST_MS);
            return 0;
        }
    }
    vp_free(); /* an asset that is not ours, or no memory: the window goes again */
    vu.win = (void *)0; /* (its destroy handler leaves a newer page alone) */
    navigator_back();
    memset(&vu, 0, sizeof vu);
    return -1;
}

/* The page is open and in front (patch/volume.c: no Volume panel from the status bar tap over it, where its top keys are). */
int vupage_front(void) { return vu.win && vu.fg; }

/* win is the VU page's window in its landscape view (patch/keyripple.c: no key effects on a page turned a quarter). */
int vupage_landscape(void *win) { return win && win == vu.win && vu.land; }

/* Open for Now Playing's idle timer: as vupage_open, and a tap on the page then closes it like the chevron. A page that is already open is left as it is, flag included. */
int vupage_open_idle(void) {
    int was = vu.win != (void *)0, r = vupage_open();
    if (!was && r == 0) vu.idle = 1;
    return r;
}
