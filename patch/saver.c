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
 * The kill switch or the bad-boot note (home_off) turns it off in effect; the file is kept. The setting is read once (saver_boot, from home_boot) and kept by the toggle. */
#include "offsets.inc"
#include "stock.h"
#include "home.h"
#include "common.h"
#include "entries.h"
#include "battery.h"
#include "sbapi.h"
#include "lineout.h"

static struct {
    int state; /* the setting: 0 not read yet, 1 off, 2 on */
    int applied; /* the stock words were set (sv_apply(1) ran without sv_apply(0) since) */
    int light0, follow0; /* the user's Screen Timeout index and Follow Screen byte before */
    int light_set, follow_set; /* which of the two the saver changed */
} sv __attribute__((section(".scratch")));

int saver_setting(void) {
    if (!sv.state) sv.state = set_read(SAVER_FILE, '0') == '1' ? 2 : 1;
    return sv.state == 2;
}

int saver_on(void) { return saver_setting() && !home_off(); }

/* For a worker thread: the setting as the UI thread last published it (no file read, no stock call). */
int saver_hold(void) { return __atomic_load_n(&sv.state, __ATOMIC_ACQUIRE) == 2; }

unsigned saver_frame_ms(unsigned ms) { return ms < SV_FRAME_MS && saver_on() ? SV_FRAME_MS : ms; }

int saver_light(int level) { return level > SV_LIGHT + 1 && saver_on() ? SV_LIGHT + 1 : level; }

/* The stock words, and the light now (lit only). */
static void sv_apply(int on) {
    volatile int *light = (volatile int *)LIGHT_MODE;
    volatile signed char *follow = (volatile signed char *)LED_FOLLOW;
    if (on && !sv.applied) {
        sv.applied = 1;
        sv.light0 = *light, sv.follow0 = *follow;
        sv.light_set = *light == 0 || *light > SV_TIMEOUT;
        if (sv.light_set) {
            *light = SV_TIMEOUT;
            reset_poweroptions_timer(0, 0, 1);
        }
        sv.follow_set = *follow != 1;
        if (sv.follow_set) *follow = 1;
    } else if (!on && sv.applied) {
        sv.applied = 0;
        if (sv.light_set && *light == SV_TIMEOUT) {
            *light = sv.light0;
            reset_poweroptions_timer(0, 0, 1);
        }
        if (sv.follow_set && *follow == 1) *follow = (signed char)sv.follow0;
        sv.light_set = sv.follow_set = 0;
    }
    if (m1_screen_lit()) toolSetBackLight(saver_light(*(volatile int *)LIGHTNESS + 1));
}

/* home_boot: the setting read, and applied when on. */
void saver_boot(void) {
    if (saver_on()) sv_apply(1);
}

int saver_toggle(void) {
    int v = home_set_digit(SAVER_FILE, !saver_setting(), 1);
    if (v < 0) return v;
    __atomic_store_n(&sv.state, v ? 2 : 1, __ATOMIC_RELEASE);
    sv_apply(v && !home_off());
    if (!v) sba_bg_kick(); /* the fill goes on where it stopped */
    lo_saver_refresh(m1_status_bar()); /* the status bar's leaf at once */
    return v;
}
