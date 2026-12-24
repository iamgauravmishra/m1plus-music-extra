/* M1+ Music Line Out pill: an amber pill instead of the status bar's white "LO" text (docs/modules/lineout.md).
 *
 * Copyright (c) 2026 Xin. MIT licence (see LICENSE).
 *
 * While Line Out is on (the byte 0xa0a1c7), stock's show_sysbar_face (0x546748, the status bar's 1 s timer) and dropdown_showface (0x47624c, the pull-down's own bar copy, its own timer)
 * put the text "LO" in label_volume instead of the volume number, then call widget_set_text_utf8(label_volume, text) (0x546b90 / 0x4760e8), having shown the label
 * (widget_set_visible 1) earlier in the same call. Both call-site words `jalr widget_set_text_utf8` are now `jal lo_set_text` (the delay slot `move a0, s7` and a1 = the text stay stock's).
 * lo_set_text runs stock's function first; then, if the text is exactly "LO" and the kill switch /mnt/mmc/m1plus-off is absent, it hides label_volume (visible and sensitive off) and shows the sibling pill
 * `pod_lo` (an image in the same group, hidden and insensitive in the UI files); otherwise it restores the label and hides the pill. It runs in both timers right where stock sets the text, so
 * nothing lags and nothing flickers (the label is shown and hidden inside one timer call, before any paint). The group's layouter skips an invisible child, so the pill takes the label's place.
 * The same call also hides the screenshot camera pod_shot when the row loses its room (lo_shot), toggles the status bar's sync icon pod_sync (lo_sync) from one volatile flag of patch/covercache.c, the Sleep Timer moon pod_sleep (lo_sleep) and the Battery Saver leaf pod_saver (lo_saver). Cost: one access and a few lookups by name per second per bar
 * (six or seven more while the camera, a build or a Sleep Timer shows, for the room test); no allocation, no state. Not on the boot path. On the real bar it also lets the palette repaint the bar when the window in front
 * is painted otherwise (pal_bar_follow, patch/palette.c: one top-window lookup per second).
 */
#include "offsets.inc"
#include "stock.h"
#include "home.h"
#include "common.h"
#include "lineout.h"
#include "covercache.h"
#include "peqout.h"
#include "palette.h"
#include "entries.h"

/* A visible peer in the bar's right group: its box and the gap before it; 0 when absent or hidden. */
static int lo_peer(void *bar, const char *name) {
    void *w = widget_lookup(bar, name, 1);
    return w && widget_get_visible(w) ? ((int *)w)[W_W / 4] + SLEEP_GAP : 0;
}

/* The ink width of the Bluetooth box's image (glyph or codec badge, right-aligned in the box); an image not listed counts the whole box. */
static int lo_bt_ink(void *bt) {
    const char *n = widget_get_prop_str(bt, "image", "");
    if (!strcmp(n, SLEEP_BT_GLYPH) || !strcmp(n, SLEEP_BT_CON)) return SLEEP_INK_GLYPH;
    if (!strcmp(n, SLEEP_BT_AAC)) return SLEEP_INK_AAC;
    if (!strcmp(n, SLEEP_BT_SBC)) return SLEEP_INK_SBC;
    if (!strcmp(n, SLEEP_BT_LDAC)) return SLEEP_INK_LDAC;
    if (!strcmp(n, SLEEP_BT_APTX)) return SLEEP_INK_APTX;
    if (!strcmp(n, SLEEP_BT_APTXHD)) return SLEEP_INK_APTXHD;
    return ((int *)bt)[W_W / 4];
}

/* Room for a mark of the right group (lineout.h BAR_ROOM_12H / BAR_ROOM_24H, by stock's 24-Hour Time byte): the mark's box, every visible peer above it, the Wi-Fi glyph and the Bluetooth box's ink stay within
 * the room left of the clock. `rank` orders the marks that yield: stock's SyncLink (LO_RANK_LINK) counts Bluetooth and Wi-Fi only, the camera (LO_RANK_SHOT) SyncLink too, the sync icon (LO_RANK_SYNC) the
 * camera too, the moon (LO_RANK_MOON) the sync icon too, the Battery Saver leaf (LO_RANK_LEAF) the moon too; so the leaf yields first and SyncLink last. */
#define LO_RANK_LINK 0
#define LO_RANK_SHOT 1
#define LO_RANK_SYNC 2
#define LO_RANK_MOON 3
#define LO_RANK_LEAF 4
static int lo_fits(void *bar, void *ind, int rank) {
    void *bt = widget_lookup(bar, SLEEP_BT, 1);
    int used = ((int *)ind)[W_W / 4];
    used += lo_peer(bar, SLEEP_WIFI);
    if (rank > LO_RANK_LINK) used += lo_peer(bar, SLEEP_SYNCLINK);
    if (rank > LO_RANK_SHOT) used += lo_peer(bar, SLEEP_SHOT);
    if (rank > LO_RANK_SYNC) used += lo_peer(bar, SYNC_IND);
    if (rank > LO_RANK_MOON) used += lo_peer(bar, SLEEP_IND);
    if (bt && widget_get_visible(bt)) used += SLEEP_GAP + lo_bt_ink(bt);
    return used <= (*(volatile unsigned char *)TIME_24H ? BAR_ROOM_24H : BAR_ROOM_12H);
}

/* Hook 40 (tools/pod_pins.py SYNCLINK_SITES): stock's widget_set_visible(img_synclink, 1) in both bars' face ticks, which run it after setting the Bluetooth image. SyncLink yields when stock's own marks would run
 * into the centred clock (only aptX HD + SyncLink + Wi-Fi under a 12 h clock: 82 px of 77): hidden and insensitive, else shown and sensitive. Hiding, or no group, or the kill switch: stock's call. Wi-Fi's
 * visibility is the previous tick's (stock sets it next), so a change there reaches SyncLink one tick late. */
int lo_link_show(void *w, int on, int recursive) {
    void *group = w ? (void *)((int *)w)[LO_W_PARENT / 4] : (void *)0;
    if (!on || !group || access(KILL_SD, F_OK) == 0) return widget_set_visible(w, on, recursive);
    m1_show(w, lo_fits(group, w, LO_RANK_LINK));
    return RET_OK;
}

/* patch/shot.c, as the countdown shows the camera: room beside stock's marks in its group (view_bar_right holds every peer); no group, room. */
int lo_shot_fits(void *ind) {
    void *group = (void *)((int *)ind)[LO_W_PARENT / 4];
    return !group || lo_fits(group, ind, LO_RANK_SHOT);
}

/* The screenshot camera while it counts: hidden if the row loses its room (a Bluetooth badge appears). Only ever hides; patch/shot.c shows it and hides it before the grab. */
static void lo_shot(void *bar) {
    void *ind = widget_lookup(bar, SLEEP_SHOT, 1);
    if (ind && widget_get_visible(ind) && !lo_fits(bar, ind, LO_RANK_SHOT)) widget_set_visible(ind, 0, 0);
}

/* The sync icon (docs/modules/lineout.md "Sync icon"): pod_sync in the bar's right group, shown while the cover worker has a cover or duration set with work left (cc_build_active: volatile reads, no lock, no file),
 * the kill switch is absent and the row has room for it (lo_fits). `parent` is label_volume's parent (view_bar_left); the bar is its parent. Set only when it changes, so a steady state costs no relayout.
 * A bar without the widget is left alone. Runs before lo_sleep, which counts it. */
static void lo_sync(void *parent, int kill) {
    void *bar = (void *)((int *)parent)[LO_W_PARENT / 4], *ind;
    int on = !kill && cc_build_active();
    if (!bar) return;
    ind = widget_lookup(bar, SYNC_IND, 1);
    if (!ind) return;
    if (on) on = lo_fits(bar, ind, LO_RANK_SYNC);
    if (!widget_get_visible(ind) != !on) m1_show(ind, on);
}

/* The sleep timer icon (docs/modules/lineout.md "Sleep Timer icon"): pod_sleep in the bar's right group, shown while stock's sleep timer is running (sleepflag != 0 and sleep_time > 0, the same test
 * patch/sleeptimer.c uses), the kill switch is absent and the row has room for it (lo_fits). Stock sets the Bluetooth image on the same tick, possibly after this
 * call, so a change there reaches the moon one tick late. Set only when it changes, so a steady state costs no relayout. A bar without the widget is left alone. */
static void lo_sleep(void *bar, int kill) {
    void *ind;
    int on = !kill && st_running();
    if (!bar) return;
    ind = widget_lookup(bar, SLEEP_IND, 1);
    if (!ind) return;
    if (on) on = lo_fits(bar, ind, LO_RANK_MOON);
    if (!widget_get_visible(ind) != !on) m1_show(ind, on);
}

/* The Battery Saver leaf (docs/modules/battery.md "The status bar leaf"): pod_saver, the right group's last child (so it sits BAT_GAP px left of the battery), shown while Battery Saver is on in effect
 * (saver_on: the setting, already read, and then the kill switch and the bad-boot note; off costs no file access), the kill switch is absent and the row has room for it beside every other mark (lo_fits,
 * LO_RANK_LEAF: it yields first). Runs after lo_sleep, which it counts. Set only when it changes. A bar without the widget is left alone. */
static void lo_saver(void *bar, int kill) {
    void *ind;
    int on;
    if (!bar) return;
    ind = widget_lookup(bar, SAVER_IND, 1);
    if (!ind) return;
    on = !kill && saver_on();
    if (on) on = lo_fits(bar, ind, LO_RANK_LEAF);
    if (!widget_get_visible(ind) != !on) m1_show(ind, on);
}

/* patch/saver.c and patch/pulldown.c, as Battery Saver is switched: win's leaf at once, where the next face tick would come up to a second later. saver_on reads the kill switch. */
void lo_saver_refresh(void *win) { lo_saver(win, 0); }

/* The EQ mark (docs/modules/lineout.md "EQ mark"): pod_eq in the bar's left group, shown while the Equalizer switch is on (stock's equalizer_flag, the byte the Equalizer page and the per-output EQ keep) and the kill
 * switch is absent. Hidden while stock's digital-out glyph shows: with both, the group would run into the clock. Stock sets that glyph later in the same tick, so on the timer path the mark follows it one tick late; a window's init covers its first paint (lo_bar_refresh).
 * Set only when it changes. A bar without the widget is left alone. */
static void lo_eq(void *parent, int kill) {
    void *ind = widget_lookup(parent, EQ_IND, 0), *dig;
    int on;
    if (!ind) return;
    on = !kill && *(volatile unsigned char *)EQ_FLAG != 0;
    if (on && (dig = widget_lookup(parent, EQ_DIGITAL, 0)) != 0 && widget_get_visible(dig)) on = 0;
    if (!widget_get_visible(ind) != !on) m1_show(ind, on);
}

/* The pull-down's init (patch/pulldown.c, after stock's init, whose face call has set the digital-out glyph, and only without the kill switch): the EQ mark and the sleep timer icon at once, where its first
 * face tick would come 500 ms later. The pill and the per-output EQ are the timer's. A window without the bar is left alone. */
void lo_bar_refresh(void *win) {
    void *left = widget_lookup(win, LO_GROUP, 1);
    if (left) lo_eq(left, 0);
    lo_sleep(win, 0);
    lo_saver(win, 0);
}

/* The hooks (tools/pod.py LINEOUT_SITES): stock's widget_set_text_utf8(label, text), then the pill swap. */
int lo_set_text(void *label, const char *text) {
    int r = widget_set_text_utf8(label, text);
    void *parent, *pill, *bar;
    int kill;
    if (!label) return r;
    parent = (void *)((int *)label)[LO_W_PARENT / 4];
    if (!parent) return r;
    kill = access(KILL_SD, F_OK) == 0;
    bar = (void *)((int *)parent)[LO_W_PARENT / 4];
    if (bar)
        lo_shot(
            bar); /* our marks by rank: the camera, the sync icon, the moon, then the leaf, each counting the ones before */
    lo_sync(parent, kill);
    lo_sleep(bar, kill);
    lo_saver(bar, kill);
    if (bar && m1_is_type(bar, "system_bar")) {
        pal_bar_follow(
            bar); /* the real bar (not the pull-down's copy) repainted when the window in front is painted otherwise */
        m1_bar_scrim_tick(bar); /* and when it was painted dimmed (or not) under another window than the one in front */
    }
    if (!kill) peqout_sync(1); /* the per-output EQ follows Line Out and a USB DAC within a second (patch/peqout.c) */
    lo_eq(parent, kill); /* after the sync above, which can turn the switch for the new output */
    pill = widget_lookup(parent, LO_PILL, 0);
    if (!pill) return r; /* no pill in this bar: stock's "LO" text stays */
    if (text && text[0] == 'L' && text[1] == 'O' && !text[2] && !kill) {
        m1_show(label, 0);
        m1_show(pill, 1);
    } else {
        m1_show(label, 1);
        m1_show(pill, 0);
    }
    return r;
}

/* ---------------------------------------------------------------------------
 * Line Out Level: stock's Line Out sends the DAC volume step 100 (0 dB) from set_devicevolume; a chosen trim sends LO_VOL_* instead, from the same place (patch/btsync.c btsync_dispatch, payload
 * hook 47, before anything else). The choice is ours (LO_LEVEL_FILE, read once); the kill switch, an unreadable or invalid file, or the output not being the jacks give stock's full level.
 */
static const unsigned char lo_vols[LO_LEVELS] = {LO_VOL_FULL, LO_VOL_3DB, LO_VOL_6DB, LO_VOL_10DB};
static const char *const lo_names[LO_LEVELS] = {"",
                                                "\xe2\x88\x92"
                                                "3 dB",
                                                "\xe2\x88\x92"
                                                "6 dB",
                                                "\xe2\x88\x92"
                                                "10 dB"};

static struct {
    int loaded, level;
} lol __attribute__((section(".scratch")));

int lo_level(void) {
    int c;
    if (!lol.loaded) {
        c = set_read(LO_LEVEL_FILE, '0');
        lol.level = c >= '1' && c < '0' + LO_LEVELS ? c - '0' : 0;
        lol.loaded = 1;
    }
    return lol.level;
}

const char *lo_level_name(void) { return lo_names[lo_level()]; }

int lo_trim_vol(void) {
    int l = lo_level();
    if (!l || !*(volatile unsigned char *)LINEOUT_FLAG || mclGetOutputWay() != 0 || access(KILL_SD, F_OK) == 0)
        return 0;
    return lo_vols[l];
}

/* The DAC step Line Out stands at now (LO_VOL_FULL at Full), or 0 when it does not apply: Line Out off, not the jacks, or the kill switch (stock's own branch then). */
static int lo_target(void) {
    if (!*(volatile unsigned char *)LINEOUT_FLAG || mclGetOutputWay() != 0 || access(KILL_SD, F_OK) == 0) return 0;
    return lo_vols[lo_level()];
}

/* ---------------------------------------------------------------------------
 * The ramp: Line Out going on, or its level raised while it plays, rises to its step over LO_RAMP_MS through the DAC volume (one mclSetVol, a synchronous ioctl to the codec driver, per
 * LO_RAMP_TICK_MS tick where the step moved: at most LO_RAMP_MS / LO_RAMP_TICK_MS + 1). Lowering is at once. The ramp lives on one main-loop timer (the UI thread, where the Line Out byte is
 * written: config_init at boot and the pull-down's Output tile); every tick first checks that Line Out still applies with the same step, and otherwise ends without writing, so a late tick
 * never sets the DAC once Line Out is left or the output moved. Every set_devicevolume (hook 47) ends a running ramp first (lo_volume_call). A tick that finds the clock past the ramp, or a
 * timer refused, goes to the step at once; the last write is always the step itself (Full: 100, stock's).
 */
static struct {
    unsigned timer, t0;
    int from, to, cur; /* the ramp's steps: where it started, its end, the last one sent */
    int arm; /* lo_gain_on saw Line Out go on: the next set_devicevolume (stock's own, right after the byte) ramps from `from` */
} lor __attribute__((section(".scratch")));

static void lo_ramp_stop(void) { m1_timer_stop(&lor.timer); }

static int lo_ramp_tick(const void *unused) {
    int dt, step;
    (void)unused;
    if (!lor.timer) return RET_REMOVE;
    if (lo_target() != lor.to) { /* Line Out left, another output, the kill switch, another level: not one more write */
        lor.timer = 0;
        return RET_REMOVE;
    }
    dt = (int)(time_now_ms() - lor.t0);
    step = dt < 0 || dt >= LO_RAMP_MS ? lor.to : lor.from + (lor.to - lor.from) * dt / LO_RAMP_MS;
    if (step > lor.cur) {
        lor.cur = step;
        mclSetVol(step, step);
    }
    if (step < lor.to) return RET_REPEAT;
    lor.timer = 0;
    return RET_REMOVE;
}

/* A rise from step `from` to `to` (Line Out on the jacks, the DAC at `from` or lower): 1 when the ramp runs, 0 when it cannot (nothing to rise, no timer): the caller sends `to` at once. */
static int lo_ramp_start(int from, int to) {
    lo_ramp_stop();
    if (from >= to || from < 0) return 0;
    lor.from = lor.cur = from, lor.to = to, lor.t0 = (unsigned)time_now_ms();
    lor.timer = timer_add(lo_ramp_tick, (void *)0, LO_RAMP_TICK_MS);
    if (!lor.timer) return 0;
    mclSetVol(from, from);
    return 1;
}

/* Payload hook 47, before anything else (patch/btsync.c btsync_dispatch): 1 when Line Out's step was sent here (the caller then notifies, as stock's Line Out branch does), 0 for stock's own code. */
int lo_volume_call(void) {
    int t, arm = lor.arm;
    if (!arm && !lor.timer && !*(volatile unsigned char *)LINEOUT_FLAG)
        return 0; /* (every other output: three loads) */
    t = lo_target();
    lor.arm = 0;
    lo_ramp_stop(); /* whatever the call: no ramp step after it */
    if (!t) return 0;
    if (arm && lo_ramp_start(lor.from, t)) return 1; /* Line Out just went on: the rise */
    if (t == LO_VOL_FULL) return 0; /* stock's branch sends its 100 */
    mclSetVol(t, t);
    return 1;
}

int lo_level_set(int level) {
    char text[3] = {'0', '\n', 0};
    int was, now, at;
    if (level < 0 || level >= LO_LEVELS) return -1;
    if (level == lo_level()) return level;
    was = lo_target(), at = lor.timer ? lor.cur : was; /* (a rise still running: from where it is) */
    text[0] = (char)('0' + level);
    if (home_write_atomic(LO_LEVEL_FILE, text) != 0) return -1;
    lol.level = level;
    now = lo_target();
    if (!now) return level; /* headphones, Bluetooth, USB, the kill switch: saved, nothing to send */
    if (now > at && at && lo_ramp_start(at, now)) return level; /* raised while Line Out plays: the rise */
    set_devicevolume(
        *(volatile int *)
            G_VOLUME); /* lowered (or no timer): stock's own call, the hook sends the new step at once (Full: stock's 100) */
    return level;
}

/* Payload hook 53: the pull-down Output tile's switch to Line Out calls mclSetGainMode(1, 0) (Gain High) before it sets the byte and calls set_devicevolume. The DAC first goes to where the rise
 * starts (the volume as it was, at most Line Out's step), still at the old gain, so the gain change lands on it and no moment is louder than Line Out's step; the set_devicevolume that follows
 * rises from there (lo_volume_call). Then stock's call, always. Not with the kill switch, and not when the jacks are not the output (stock calls no set_devicevolume then). */
int lo_gain_on(int mode, int store) {
    int t = lo_vols[lo_level()], v = *(volatile int *)G_VOLUME;
    lor.arm = 0;
    if (mclGetOutputWay() == 0 && *(volatile int *)HEADSET_OUTPUT != 2 && access(KILL_SD, F_OK) != 0) {
        lor.from = v < 0 ? 0 : v < t ? v : t;
        lor.arm = 1;
        mclSetVol(lor.from, lor.from);
    }
    return mclSetGainMode(mode, store);
}
