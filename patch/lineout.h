/* Line Out pill (patch/lineout.c, docs/modules/lineout.md): constants the payload and test/pod/lineout.py share.
 * The test parses the #defines in this file, so a change cannot leave the mocks behind.
 *
 * Copyright (c) 2026 Xin. MIT licence (see LICENSE).
 */
#pragma once

#define LO_PILL \
    "pod_lo" /* the hidden amber pill image tools/statusbar.py puts after label_volume in view_bar_left (both bar copies) */
#define LO_W_PARENT 0x44 /* widget->parent (pinned by BATTERY_PINS against widget_set_visible) */
#define EQ_IND \
    "pod_eq" /* the hidden "EQ" label tools/statusbar.py puts after the pill in view_bar_left (both bar copies); shown while the Equalizer is on */
#define LO_GROUP "view_bar_left" /* the bar's left group, where the pill and the EQ mark sit */
#define EQ_DIGITAL \
    "img_digital" /* stock's digital-out glyph, the left group's last child: while it shows there is no room for the EQ mark before the clock */
#define SYNC_IND \
    "pod_sync" /* the hidden sync icon tools/statusbar.py puts in view_bar_right (both bar copies); shown while a cover or duration build runs */
#define SLEEP_IND \
    "pod_sleep" /* the hidden moon icon tools/statusbar.py puts in view_bar_right (both bar copies); shown while a Sleep Timer is running */
#define SAVER_IND \
    "pod_saver" /* the hidden leaf tools/statusbar.py puts last in view_bar_right, beside the battery (both bar copies); shown while Battery Saver is on */
/* The room test for the right group's marks that yield (patch/lineout.c lo_fits): stock's SyncLink (hook 40), the screenshot camera, the sync icon, the moon, then the Battery Saver leaf show only if the group's visible ink, the mark included, spans at most
 * the room left of the centred clock, so they never push the Bluetooth box into it. The group lays out right-aligned with SLEEP_GAP spacing; each visible peer counts its box, the Bluetooth box only its ink
 * (the glyph or codec badge at the box's right edge; an image not listed counts the whole box). */
#define BAR_ROOM_12H \
    77 /* the group's right end (x 277) less the 12 h clock's widest ink end (x 197, "10:59 AM") and 3 px clearance */
#define BAR_ROOM_24H 92 /* the same with the 24 h clock (ink end x 182, "23:59"); stock's time24hflag picks */
#define SLEEP_GAP 3 /* tools/statusbar.py RGAP */
#define SLEEP_BT "img_btclass" /* stock's Bluetooth box, the group's first child */
#define SLEEP_SYNCLINK "img_synclink" /* stock's SyncLink glyph */
#define SLEEP_WIFI "img_wifi" /* stock's Wi-Fi glyph */
#define SLEEP_SHOT "pod_shot" /* the screenshot mark (system bar only) */
#define SLEEP_BT_GLYPH "bar_bt" /* Bluetooth on: ink 10 px (tools/status_art.py) */
#define SLEEP_BT_CON "bar_btcon" /* connected: ink 10 px */
#define SLEEP_INK_GLYPH 10
#define SLEEP_BT_AAC "bar_aac" /* the AAC tag: ink 31 px */
#define SLEEP_INK_AAC 31
#define SLEEP_BT_SBC "bar_sbc" /* the SBC tag: ink 28 px */
#define SLEEP_INK_SBC 28
#define SLEEP_BT_LDAC "bar_ldac" /* the LDAC tag: ink 38 px */
#define SLEEP_INK_LDAC 38
#define SLEEP_BT_APTX "bar_aptx" /* the aptX tag: ink 32 px */
#define SLEEP_INK_APTX 32
#define SLEEP_BT_APTXHD "bar_aptxhd" /* the aptX HD tag: ink 44 px */
#define SLEEP_INK_APTXHD 44

int lo_shot_fits(
    void *
        ind); /* the screenshot camera `ind` has room in its group beside stock's marks (patch/shot.c, as the countdown starts) */

void lo_bar_refresh(
    void *
        win); /* a window's bar copy at its init: the EQ mark follows stock's digital-out glyph at once (patch/lineout.c) */

void lo_saver_refresh(
    void *
        win); /* the Battery Saver leaf of win's bar copy at once, as the saver is switched (patch/saver.c, patch/pulldown.c) */

/* Line Out Level (patch/lineout.c, docs/modules/lineout.md "Line Out Level"): a fixed trim stock's Line Out uses instead of its full level. The DAC volume step stock sends for each choice (mclSetVol,
 * 0..100; the driver's volume_map turns it into the ES9069Q attenuation register, 0.5 dB a step; Line Out forces Gain High, which adds nothing). Full is stock's 100. */
#define LO_LEVEL_FILE \
    "/mnt/data/m1plus/playback-lineout-level" /* "0" Full .. "3" -10 dB; missing or anything else Full */
#define LO_LEVELS 4
#define LO_VOL_FULL 100 /* register 0: 0 dB (stock's mclSetVol(100, 100)) */
#define LO_VOL_3DB 90 /* register 6: -3.0 dB */
#define LO_VOL_6DB 84 /* register 12: -6.0 dB */
#define LO_VOL_10DB 76 /* register 20: -10.0 dB */
#define LO_RAMP_MS \
    300 /* Line Out going on, or its level raised while it plays, rises to its step over this (lowering is at once) */
#define LO_RAMP_TICK_MS 30 /* one DAC volume write per tick where the step moved */

int lo_level(void); /* the chosen level, 0 (Full) .. LO_LEVELS - 1 */
int lo_level_set(
    int level); /* the level, or -1 when it is not one or could not be saved (nothing changes); applied at once while Line Out plays on the jacks */
int lo_trim_vol(
    void); /* the DAC volume step for Line Out now, or 0 when stock's full level stands (Full, the kill switch, not the jacks) */
const char *lo_level_name(void); /* "−6 dB" etc. (U+2212); "" at Full */
int lo_volume_call(
    void); /* payload hook 47 first (patch/btsync.c): ends a running rise; 1 when Line Out's step was sent (or its rise started), 0 for stock's own code */
