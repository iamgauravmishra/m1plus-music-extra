/* Battery Saver: one switch (Settings > Battery, and the Control Center's tile) that trades looks for battery while it is on (docs/modules/battery.md "Battery Saver").
 *
 * Copyright (c) 2026 Xin. MIT licence (see LICENSE).
 *
 * On, it:
 *  - caps the screen's light at SV_LIGHT (of stock's 0 .. 100) each time the screen wakes (bp_light_on asks saver_light) and once as it is turned on; the brightness setting itself is not changed
 *    (the slider still sets the light while the screen is lit);
 *  - shortens Screen Timeout to 30 s (stock's index SV_TIMEOUT) when it is longer or Never, and turns Follow Screen on (the lamp is off while the screen is): in memory only, never saved, so
 *    stock's config keeps the user's choices; off puts each back when it is still the saver's value (a choice made while on is kept), and a boot loads the user's from the config again;
 *  - makes Keep Screen On (patch/bigcover.c) do nothing;
 *  - holds the Navidrome Background fill (patch/sbapi.c sba_bg_step, a published flag the worker reads) and, unless the player charges, the automatic scrobble upload (patch/scrobble.c);
 *  - slows the Vinyl, Cassette and VU Meter pages' lit frames to SV_FRAME_MS (saver_frame_ms);
 *  - shows a leaf beside the status bar's battery (patch/lineout.c lo_saver; the toggle sets it at once).
 * The kill switch or the bad-boot note (home_off) turns it off in effect; the file is kept. The setting is read once (saver_boot, from home_boot) and kept by the toggle.
 *
 * On battery it also comes on by itself, once the gauge is at the level of Settings > Battery > Auto Turn-On (SV_AUTO unless chosen otherwise), with a message, and goes off as external power comes
 * (saver_auto_tick, on the status bar's tick). None of that is saved: the switch's file stays the user's, and a restart looks again. Turned off by hand at a low battery it stays off until external power
 * was there. */
#include "offsets.inc"
#include "stock.h"
#include "home.h"
#include "common.h"
#include "entries.h"
#include "battery.h"
#include "sbapi.h"
#include "lineout.h"
#include "i18n.h"

static struct {
    int state; /* the switch's file: 0 not read yet, 1 off, 2 on */
    int self; /* it came on by itself (never while the file is on) */
    int applied; /* the stock words were set (sv_apply(1) ran without sv_apply(0) since) */
    int light0, follow0; /* the user's Screen Timeout index and Follow Screen byte before */
    int light_set, follow_set; /* which of the two the saver changed */
    int level; /* Auto Turn-On: 0 not read yet, else the level + 1 (1: never) */
    int ticks; /* status bar ticks since the last look at the gauge */
    int low; /* the last look found it at the level */
    int held; /* turned off by hand at a low battery: not again by itself before external power */
    int tell; /* the message that it came on by itself is still to be shown */
} sv __attribute__((section(".scratch")));

int saver_setting(void) {
    if (!sv.state) sv.state = set_read(SAVER_FILE, '0') == '1' ? 2 : 1;
    return sv.state == 2 || sv.self;
}

int saver_on(void) { return saver_setting() && !home_off(); }

/* For a worker thread: the setting as the UI thread last published it (no file read, no stock call). */
int saver_hold(void) {
    return __atomic_load_n(&sv.state, __ATOMIC_ACQUIRE) == 2 || __atomic_load_n(&sv.self, __ATOMIC_ACQUIRE);
}

unsigned saver_frame_ms(unsigned ms) { return ms < SV_FRAME_MS && saver_on() ? SV_FRAME_MS : ms; }

int saver_light(int level) { return level > SV_LIGHT + 1 && saver_on() ? SV_LIGHT + 1 : level; }

/* The stock words, and the light now (lit only). dark: the screen is off, so the countdown is left to the wake, which starts it again from the word. */
static void sv_apply(int on, int dark) {
    volatile int *light = (volatile int *)LIGHT_MODE;
    volatile signed char *follow = (volatile signed char *)LED_FOLLOW;
    if (on && !sv.applied) {
        sv.applied = 1;
        sv.light0 = *light, sv.follow0 = *follow;
        sv.light_set = *light == 0 || *light > SV_TIMEOUT;
        if (sv.light_set) {
            *light = SV_TIMEOUT;
            if (!dark) reset_poweroptions_timer(0, 0, 1);
        }
        sv.follow_set = *follow != 1;
        if (sv.follow_set) *follow = 1;
    } else if (!on && sv.applied) {
        sv.applied = 0;
        if (sv.light_set && *light == SV_TIMEOUT) {
            *light = sv.light0;
            if (!dark) reset_poweroptions_timer(0, 0, 1);
        }
        if (sv.follow_set && *follow == 1) *follow = (signed char)sv.follow0;
        sv.light_set = sv.follow_set = 0;
    }
    if (m1_screen_lit()) toolSetBackLight(saver_light(*(volatile int *)LIGHTNESS + 1));
}

/* home_boot: the setting read, and applied when on. */
void saver_boot(void) {
    if (saver_on()) sv_apply(1, 0);
}

/* Auto Turn-On's level (Settings > Battery): 10, 20 or 30 %, 0 never. */
int saver_auto(void) {
    if (!sv.level) {
        int c = set_read(SAVER_AUTO_FILE, 0);
        sv.level = 1 + (c >= '0' && c <= '3' ? (c - '0') * 10 : SV_AUTO);
    }
    return sv.level - 1;
}

/* The gauge (pct, or read here when it is -1) is at Auto Turn-On's level or under it. */
static int sv_low(int pct) {
    int level = saver_auto();
    if (!level) return 0;
    if (pct < 0) pct = battery_gauge();
    return pct >= 0 && pct <= level;
}

/* The user's tap. Off while it is on by itself saves nothing (its file is off already). */
int saver_toggle(void) {
    int self = sv.self, v = self ? 0 : home_set_digit(SAVER_FILE, !saver_setting(), 1);
    if (v < 0) return v;
    __atomic_store_n(&sv.self, 0, __ATOMIC_RELEASE);
    __atomic_store_n(&sv.state, v ? 2 : 1, __ATOMIC_RELEASE);
    sv.held = !v && (self || sv_low(-1));
    sv_apply(v && !home_off(), 0);
    if (!v) sba_bg_kick(); /* the fill goes on where it stopped */
    lo_saver_refresh(m1_status_bar()); /* the status bar's leaf at once */
    return v;
}

/* It comes on (on 1) or goes off by itself: in effect at once, nothing saved, and what shows the switch follows (the status bar's leaf, the open pull-down's tile, the Battery page). */
static void sv_self(int on) {
    __atomic_store_n(&sv.self, on, __ATOMIC_RELEASE);
    sv.tell = on;
    sv_apply(on, !m1_screen_lit());
    if (!on) sba_bg_kick();
    lo_saver_refresh(m1_status_bar());
    pd_saver_refresh();
    battpage_refresh();
}

/* The picker's choice: a held one ends, and it goes off when it had come on by itself at a level that no longer asks for it. */
int saver_auto_set(int pct) {
    if (pct < 0 || pct > 30 || pct % 10 || home_set_digit(SAVER_AUTO_FILE, pct / 10, 3) < 0) return -1;
    sv.level = pct + 1;
    sv.held = sv.low = 0;
    if (sv.self && !sv_low(-1)) sv_self(0);
    return pct;
}

/* A page is in front, lit and at rest, with no dialog over it, and it is not the lock screen. */
static int sv_can_tell(void) {
    void *wm = window_manager(), *top = wm ? window_manager_get_top_main_window(wm) : (void *)0;
    const char *nm = top ? *(const char **)((char *)top + WIDGET_NAME) : (const char *)0;
    return nm && m1_screen_lit() && !m1_sliding() && window_manager_get_top_window(wm) == top &&
           strcmp(nm, "screensaver_page");
}

static int sv_on_tell(const void *timer) {
    (void)timer;
    if (sv.self && sv.tell && sv_can_tell()) {
        sv.tell = 0;
        pod_toast(TR("Battery Saver is on"));
    }
    return RET_REMOVE;
}

/* The status bar's tick (patch/battery.c bp_capacity, UI thread, once a second and never with the kill switch). External power: off again when it came on by itself, and Auto Turn-On is free to work on the
 * next discharge. On battery and off, a look every SV_LOOK_TICKS; two low ones in a row turn it on, so one odd reading does not. The message waits for a page that can show it, and comes from a
 * timer of its own: a message box runs its own loop, and the tick must not sit in it. */
void saver_auto_tick(int external, int pct) {
    int low;
    if (external) {
        sv.held = sv.low = 0;
        if (sv.self) sv_self(0);
        return;
    }
    if (sv.self) {
        if (sv.tell && sv_can_tell()) timer_add(sv_on_tell, (void *)0, SV_TELL_MS);
        return;
    }
    if (++sv.ticks < SV_LOOK_TICKS) return;
    sv.ticks = 0;
    if (sv.held || saver_setting()) return;
    low = sv_low(pct);
    if (low && sv.low && !home_off()) sv_self(1);
    sv.low = low;
}
