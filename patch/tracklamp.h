/* Sample Rate, the lamp's fourth mode (patch/tracklamp.c, docs/modules/display.md "Sample Rate"): constants the payload and test/pod/tracklamp.py share.
 * The test parses the #defines in this file, so a change cannot leave the mocks behind. */
#pragma once

#define TL_FILE "/mnt/data/m1plus/led-dynamic" /* "0" or missing: off; "1" .. "15": on, the theme below + 1 */
#define TL_TMP "/mnt/data/m1plus/led-dynamic.tmp"
#define TL_OPTIONS \
    "/mnt/data/m1plus/led-dynamic-options" /* volume brightness, reminders, VU lamp: "101\\n" by default */
#define TL_OPTIONS_TMP "/mnt/data/m1plus/led-dynamic-options.tmp"
#define TL_CUSTOM "/mnt/data/m1plus/led-custom" /* "1": steady Red; "2": Follow Accent; "3": Follow Cover */
#define TL_CUSTOM_TMP "/mnt/data/m1plus/led-custom.tmp"
#define TL_LAMP "/sys/class/led_ktd2026/led_config_rgb" /* the lamp: the decimal number red << 16 | green << 8 | blue */
#define TL_UAC "/sys/class/uac2/uac2_samprate" /* USB DAC mode: the rate the host chose */

/* The themes, by saved number (tools/pod_pages.py RGB_THEMES). The first four show the rate's colour. TL_TUBE and TL_POLYRHYTHM are retired: the page no
 * longer offers them and a saved one reads as its twin (TL_CANDLE, TL_SAWTOOTH); the numbers stay so the others keep theirs. */
#define TL_REFERENCE 0
#define TL_BREATHE 1
#define TL_HEARTBEAT 2
#define TL_LIGHTHOUSE 3
#define TL_CANDLE 4
#define TL_OCEAN 5
#define TL_FOREST 6
#define TL_NEBULA 7
#define TL_FOCUS 8
#define TL_EMBER 9
#define TL_TUBE 10
#define TL_SAWTOOTH 11
#define TL_POLYRHYTHM 12
#define TL_GLITCH 13
#define TL_PENDULUM 14
#define TL_THEMES 15

/* LED Light page order. Green and Blue map to stock Atmospheric Lamp modes. */
#define TL_LED_OFF 0
#define TL_LED_RED 1
#define TL_LED_GREEN 2
#define TL_LED_BLUE 3
#define TL_LED_ACCENT 4
#define TL_LED_COVER 5
#define TL_LED_DYNAMIC 6

#define TL_LEVEL 17 /* a channel's brightest level (0x11, the level stock uses for its red) */
#define TL_POLL_MS 250 /* the player is asked this far apart; the timer's pace while nothing moves */
#define TL_IDLE_MS 1000 /* no active private lamp: wake promptly on playback or screen activity */
#define TL_FAST_MS 50 /* the timer's pace while a theme or the pause fade moves and the screen is dark ... */
#define TL_LIT_MS 20 /* ... and while the screen is lit (50 frames a second) */
#define TL_EYE 150 /* eye-shaped fades (tl_eye): percent of extra speed at the very bottom of a fade ... */
#define TL_EYE_KNEE 50 /* ... easing back to none at this brightness, above which a theme is drawn as it was */
#define TL_FADE_MS 500 /* a pause: down to a fifth in this time ... */
#define TL_PAUSE_MS 2500 /* ... and the lamp is let go this long after the pause */
#define TL_GONE 4 /* polls without a track before a playing lamp is let go (the gap between two tracks) */
#define TL_PREVIEW_MS 1000 /* a theme chosen with nothing playing shows on the lamp this long (as 44.1 kHz) */
#define TL_COVER_FADE_MS 800 /* Follow Cover: a new cover's colour takes over in this time, eased */
#define TL_COVER_SAT \
    120 /* ... with this percent of the cover's saturation (an average colour is muddier than the cover looks) */
#define TL_WHITE_BLUE \
    55 /* ... and blue at this percent when the colour is white (Follow Accent's Neutral: blue is the lamp's strongest) */
#define TL_VU_STYLE_FILE "/mnt/data/m1plus/led-vu-style"
#define VU_VIEW_FILE \
    "/mnt/data/m1plus/vu-view" /* the VU page's view (patch/vupage.c vp_view_save): '0' + face, + 4 landscape, + 8 drag pointer off */
#define VU_VIEW_CHOICES "0123456789:;<=>?" /* every value of it (four faces) */
#define TL_VU_STYLES \
    20 /* by saved number (tools/pod_pages.py VU_LIGHT_STYLES); 5, 11 and 13 are retired and read as 6, 16 and 3 */
#define TL_VU_FAST_MS 50u /* VU Light's dark tick for a style that flashes or a reminder's blink (tl_vu_fast) */
#define TL_VU_PEAK_LAMP 19 /* Peak Lamp: the VU page's PEAK lamp (tl_vu_peak) */
#define TL_VU_CHARGE_FALLBACK_MS 800 /* quiet VU time before stock-style charging red appears */

int tl_play_status(void); /* the hook */
int tl_led(void); /* LED Light: Off, Red, Green, Blue, Follow Accent, Follow Cover, Dynamic */
int tl_led_set(int mode); /* 0, or -1 when it could not be saved */
int tl_theme(void);
int tl_theme_set(int theme); /* 0, or -1 */
int tl_volume_brightness(void); /* the optional volume-to-intensity mapping */
int tl_volume_brightness_set(int enabled);
int tl_reminders(void); /* high-volume and low-battery alerts */
int tl_reminders_set(int enabled);
int tl_vu_style(void);
int tl_vu_style_set(int style);
int tl_vu_enabled(void);
int tl_vu_enabled_set(int enabled);
/* The VU page alone may temporarily own the lamp; it never changes the selected LED mode. */
void tl_vu_begin(void);
void tl_vu_levels(double left, double right);
void tl_vu_hit(void); /* a beat in the stream: the hit-driven styles flash */
void tl_vu_peak(
    int level); /* the PEAK lamp's brightness, 0 .. 255 (the brighter meter's), before tl_vu_levels: Peak Lamp shows it */
void tl_vu_end(void);
int tl_vu_dark(void); /* VU Light keeps the lamp with the screen dark (on, Follow Screen off) */
unsigned tl_vu_fast(void); /* the dark pace a flashing style or a reminder needs, TL_VU_FAST_MS, else 0 */
