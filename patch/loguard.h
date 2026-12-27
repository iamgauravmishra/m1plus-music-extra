/* Line Out guard (patch/loguard.c, docs/modules/lineout.md "Line Out guard"): constants the payload, test/pod/loguard.py and tools/preview/preview_lowarn.py share.
 * The test and the preview parse the #defines in this file, so a change cannot leave them behind.
 *
 * Copyright (c) 2026 Xin. MIT licence (see LICENSE).
 */
#pragma once

#define LG_FILE \
    "/mnt/data/m1plus/playback-lineout-guard" /* "1": the warning is owed (Line Out was turned off by the guard and nobody answered); anything else: none */
#define LG_PIN_BAL "PB08" /* the 4.4 mm jack's detect pin (stock's check_headset_status reads it first) */
#define LG_PIN_PO "PB09" /* the 3.5 mm jack's (stock reads it only while the 4.4 mm jack is empty) */
#define LG_BAL_STATE \
    0xa0a124 /* check_headset_status's remembered 4.4 mm pin (its GOT slot 0xa038e0, pinned: tools/pod_pins.py LOGUARD_PINS) */
#define LG_PO_STATE 0xa0a128 /* ... and the 3.5 mm one, kept only while the 4.4 mm jack is empty (0xa038e8) */
#define LG_SAFE_VOL 20 /* the volume the guard leaves at most (0 .. 100) */
#define LG_PLAYING 2 /* mclGetPlayStatus: playing */
#define LG_RA_BOOT 0x4e6f54 /* config_init's set_devicevolume call returns here (patch/btsync.h BSY_RA_BOOT) */
#define LG_SHOW_DELAY_MS \
    1500 /* the warning owed at boot opens this long after the first idle pass (Home and its menu are up) */
#define LG_CONFIRM_KIND \
    1 /* the pull-down Output tile's question: dialog/confirminfo_dialog kind 1 with stock's msg_lowarn (0x474f2c) */
#define LG_RAISE_MS \
    10000 /* for this long after a trip the warning is brought back in front when another window covers it */

/* The warning page (window m1plus_lowarn_page, 320 x 450 under the status bar), painted in code on one full-window view. */
#define LG_W 320
#define LG_H 450
#define LG_BG 0xff1e26b3u /* #B3261E as a color_t word (0xAABBGGRR) */
#define LG_BAND 0xff0b0e4au /* #4A0E0B: the dark band behind "Can damage your hearing" */
#define LG_INK 0xffffffffu /* white */
#define LG_BTN_INK 0xff181d8cu /* #8C1D18: Use Headphones on the white button; the hold disc */
#define LG_DIM 0x59ffffffu /* white at 35 %: the ring's track, the disabled caption */
#define LG_PAD 20 /* the side margin of the texts and the button */
#define LG_TITLE_Y 18 /* "Very loud" */
#define LG_TITLE_H 48
#define LG_TITLE_PX 34
#define LG_BAND_Y 74 /* the band, the full width */
#define LG_BAND_H 44
#define LG_BAND_PX 20
#define LG_BODY_Y 128 /* "Never use with earphones. Is an amplifier connected?" (wrapped, at most three lines) */
#define LG_BODY_H 78
#define LG_BODY_PX 19
#define LG_BTN_Y 214 /* Use Headphones: a white capsule, x LG_PAD .. LG_W - LG_PAD */
#define LG_BTN_H 56
#define LG_BTN_PX 22
#define LG_HOLD_CX 160 /* the round hold button's centre (window coordinates) */
#define LG_HOLD_CY 336
#define LG_HOLD_R 46 /* the disc's radius */
#define LG_RING_R 54 /* the ring's radius (its dots' centres) */
#define LG_RING_DOT 6 /* each dot's size */
#define LG_RING_N 72 /* dots round the ring (5 degrees each) */
#define LG_HOLD_HIT 62 /* a press counts inside this radius; a finger that slides past it cancels */
#define LG_HOLD_PX 16 /* "Line Out" in the disc */
#define LG_CAP_Y 396 /* "Hold 3 seconds for Line Out" / "Plug in the amplifier first" (two lines at most) */
#define LG_CAP_H 48
#define LG_CAP_PX 17
#define LG_HOLD_MS 3000 /* the hold that turns Line Out on */
#define LG_FRAME_MS 30 /* the ring's frame while a finger holds */
