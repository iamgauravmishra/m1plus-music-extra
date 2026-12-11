/* Sample Rate: the stock lamp shows the playing track's sample rate (Settings > System > Display > LED Light > Sample Rate; docs/modules/display.md
 * "Sample Rate"; contributed in PR #5).
 *
 * Opt in: with the setting off the hook is one cached compare. With it on the hook only keeps one timer of ours alive; the timer asks the player
 * TL_POLL_MS apart (the status, the track's format, the kill switch, Follow Screen, the radio, USB DAC mode) and draws the theme's frame on every
 * tick: TL_LIT_MS apart while a theme moves and the screen is lit, TL_FAST_MS while it moves in the dark, TL_POLL_MS apart otherwise. The lamp file is
 * written only when a level changes (18 levels a channel); a theme's brightness is eye-shaped first (tl_eye: quick through the dim levels).
 * No audio samples or playback controls are read or changed.
 */
#include "offsets.inc"
#include "stock.h"
#include "common.h"
#include "home.h"
#include "covercache.h"
#include "battery.h"
#include "palette.h"
#include "radio.h"
#include "tracklamp.h"

/* Stock's lamp mode and Follow Screen (patch/display.c): Off, Green and Blue stay stock's. */
int disp_led(void);
int disp_led_set(int mode);
int disp_follow(void);

enum { TL_NONE, TL_PLAY, TL_PAUSE }; /* tl.mode: the lamp is stock's; the theme plays; the fade after a pause */

static struct {
    int setting; /* 0 unread, else the saved character - '0' + 1 (1 off, 2 .. TL_THEMES + 1 a theme) */
    int active; /* the lamp shows a colour of ours */
    int mode, gone, cue, vu_active, vu_level, vu_charge_fallback, custom_loaded, custom, options_loaded,
        volume_brightness, reminders, vu_enabled, volume_seen, volume_high, battery_seen, battery_level, output_pending;
    unsigned timer, period, poll_at, pause_at, last, elapsed, vu_quiet_at, focus_key;
    unsigned alert_at, battery_at, battery_next;
    unsigned
        preview_at; /* a theme just chosen with nothing playing (tl_preview): shown until TL_PREVIEW_MS after this, 0 none */
    unsigned mix; /* the rate's colour in the theme's palette, 0xRRGGBB, each channel 0 .. 100 */
    unsigned random, flame, warm, candle_mode, candle_next; /* Candle's calm, gust, ember and recovery state */
    int vu_style_cache, vu_peak; /* the saved VU style + 1 (0 unread); the PEAK lamp's brightness (tl_vu_peak) */
    unsigned vu_attack_at, vu_peak_at,
        vu_last; /* the last beat (tl_vu_hit) for the hit-driven styles; the last level's time */
    unsigned vu_motion, vu_motion_at, vu_hold, vu_hold_at, vu_slow;
    unsigned candle_t, candle_aim,
        candle_pick; /* Candle: its clock at the last frame, the brightness it moves to, when the next is picked */
    int vu_yield; /* VU Light gave the lamp up while the screen is dark with Follow Screen on (tl_vu_yield) */
    unsigned vu_poll_at; /* VU Light's last look at the kill switch and the reminders (TL_POLL_MS apart) */
    unsigned cover_aim, cover_from, cover_at,
        cover_tried; /* Follow Cover: the colour it moves to, where the move started, its start (0 none), the album whose cached cover was decoded last */
    int cover_set; /* cover_aim holds a colour */
} tl __attribute__((section(".scratch")));

/* A palette is ten colours (red, green, blue; the three add up to about 100), one per rate band. */
static const unsigned tl_limits[9] = {44100, 48000, 88200, 96000, 176400, 192000, 352800, 384000, 1411199};
static const unsigned char tl_palette[10][3] = {
    /* one palette for every Sample Rate theme, so a colour always means the same rate */
    {65, 10, 25}, {50, 10, 40}, {30, 10, 60}, {10, 20, 70}, {10, 35, 55},
    {10, 50, 40}, {10, 65, 25}, {15, 75, 10}, {10, 80, 10}, {0, 100, 0}};

/* ---- the setting ---- */

/* Temporary (saved before 1.19.0): a retired theme or VU style reads as its twin, the one the page still offers. */
static int tl_theme_twin(int theme) {
    return theme == TL_TUBE ? TL_CANDLE : theme == TL_POLYRHYTHM ? TL_SAWTOOTH : theme;
}
static int tl_vu_twin(int style) { return style == 5 ? 6 : style == 11 ? 16 : style == 13 ? 3 : style; }

static int tl_setting(void) {
    if (!tl.setting) {
        char text[4] = {0};
        int fd, n, value = 0, i;
        fd = open(TL_FILE, O_RDONLY, 0);
        n = fd < 0 ? -1 : read(fd, text, sizeof text - 1);
        if (fd >= 0) close(fd);
        for (i = 0; i < n && text[i] >= '0' && text[i] <= '9'; ++i) value = value * 10 + text[i] - '0';
        tl.setting = (i && value >= 1 && value <= TL_THEMES ? tl_theme_twin(value - 1) + 1 : 0) + 1;
    }
    return tl.setting - 1;
}

static int tl_save(int value) {
    char text[5];
    if (value == tl_setting()) return 0;
    snprintf(text, sizeof text, "%d\n", value);
    if (home_write_atomic(TL_FILE, text) != 0) return -1;
    tl.setting = value + 1;
    return 0;
}

static int tl_custom(void) {
    if (!tl.custom_loaded) {
        int c = set_read(TL_CUSTOM, '0') - '0';
        tl.custom = c >= 1 && c <= 3 ? c : 0;
        tl.custom_loaded = 1;
    }
    return tl.custom;
}

static int tl_custom_save(int value) {
    if (value < 0 || value > 3) return -1;
    if (value == tl_custom()) return 0;
    if (home_set_digit(TL_CUSTOM, value, 3) < 0) return -1;
    tl.custom = value;
    return 0;
}

/* These options are intentionally separate from the theme selection so the
 * upstream Dynamic setting remains forwards-compatible. Existing users get the
 * requested default: volume brightness on, reminders off. */
static void tl_options(void) {
    char text[5] = {0};
    int fd, n;
    if (tl.options_loaded) return;
    tl.options_loaded = 1;
    tl.volume_brightness = 1;
    tl.reminders = 0;
    tl.vu_enabled = 1;
    fd = open(TL_OPTIONS, O_RDONLY, 0);
    if (fd < 0) return;
    n = read(fd, text, sizeof text);
    close(fd);
    /* Temporarily accept the last released two-option record when adding VU Light. */
    if (n == 3 && (text[0] == '0' || text[0] == '1') && (text[1] == '0' || text[1] == '1') && text[2] == '\n')
        tl.volume_brightness = text[0] - '0', tl.reminders = text[1] - '0';
    else if (n == 4 && (text[0] == '0' || text[0] == '1') && (text[1] == '0' || text[1] == '1') &&
             (text[2] == '0' || text[2] == '1') && text[3] == '\n')
        tl.volume_brightness = text[0] - '0', tl.reminders = text[1] - '0', tl.vu_enabled = text[2] - '0';
}

static int tl_options_save(int volume_brightness, int reminders, int vu_enabled) {
    char text[5] = {(char)('0' + !!volume_brightness), (char)('0' + !!reminders), (char)('0' + !!vu_enabled), '\n', 0};
    if (home_write_atomic(TL_OPTIONS, text) != 0) return -1;
    tl.options_loaded = 1;
    tl.volume_brightness = !!volume_brightness;
    tl.reminders = !!reminders;
    tl.vu_enabled = !!vu_enabled;
    return 0;
}

int tl_volume_brightness(void) {
    tl_options();
    return tl.volume_brightness;
}
int tl_volume_brightness_set(int enabled) {
    tl_options();
    return tl_options_save(enabled, tl.reminders, tl.vu_enabled);
}
int tl_reminders(void) {
    tl_options();
    return tl.reminders;
}
int tl_reminders_set(int enabled) {
    tl_options();
    if (!enabled) tl.alert_at = tl.battery_at = 0;
    return tl_options_save(tl.volume_brightness, enabled, tl.vu_enabled);
}
int tl_vu_style(void) {
    if (!tl.vu_style_cache) {
        char text[5] = {0};
        int fd = open(TL_VU_STYLE_FILE, O_RDONLY, 0), n, i, value = 0;
        n = fd < 0 ? -1 : read(fd, text, sizeof text - 1);
        if (fd >= 0) close(fd);
        for (i = 0; i < n && text[i] >= '0' && text[i] <= '9'; ++i) value = value * 10 + text[i] - '0';
        tl.vu_style_cache =
            (i && (i == n || (i + 1 == n && text[i] == '\n')) && value < TL_VU_STYLES ? tl_vu_twin(value) : 0) + 1;
    }
    return tl.vu_style_cache - 1;
}
int tl_vu_style_set(int style) {
    char text[5];
    if (style < 0 || style >= TL_VU_STYLES || tl_vu_twin(style) != style) return -1;
    snprintf(text, sizeof text, "%d\n", style);
    if (home_write_atomic(TL_VU_STYLE_FILE, text) != 0) return -1;
    tl.vu_style_cache = style + 1;
    return style;
}
int tl_vu_enabled(void) {
    tl_options();
    return tl.vu_enabled;
}
int tl_vu_enabled_set(int enabled) {
    tl_options();
    return tl_options_save(tl.volume_brightness, tl.reminders, enabled);
}

/* ---- the lamp ---- */

static unsigned tl_rgb(unsigned red, unsigned green, unsigned blue) { return (red << 16) | (green << 8) | blue; }

/* Levels 0 .. TL_LEVEL, written the way stock's config_atmosphere_light (0x4e7478) writes them, and stock's own state follows: light_state is
 * [red, blue, green, pending], and its 100 ms timer (0x4d0248) writes the state again only while pending is 1.
 * 0 when the lamp shows the levels, -1 when the write failed. */
static int tl_output(unsigned red, unsigned green, unsigned blue) {
    volatile unsigned char *rgb = (volatile unsigned char *)ATMOSPHERE_RGB_STATE;
    char text[16];
    int length, fd, written;
    if (!tl.output_pending && rgb[0] == red && rgb[1] == blue && rgb[2] == green) return 0;
    length = snprintf(text, sizeof text, "%u\n", tl_rgb(red, green, blue));
    fd = open(TL_LAMP, O_WRONLY, 0);
    if (fd < 0) return tl.output_pending = 1, -1;
    written = write(fd, text, (unsigned)length);
    close(fd);
    if (written != length) return tl.output_pending = 1, -1;
    rgb[0] = (unsigned char)red;
    rgb[1] = (unsigned char)blue;
    rgb[2] = (unsigned char)green;
    rgb[3] = 0;
    tl.output_pending = 0;
    return 0;
}

/* The lamp goes back to what stock shows with its mode Off (reset_atmosphereled_rgb 0x4e7028): red while external power charges the battery,
 * dark otherwise. (Stock's function is not called: it also saves three config values every time.) A write that failed leaves tl.active set, so
 * the release is tried again: by every poll while the setting is on, by the timer after it was turned off. */
static void tl_release(void) {
    tl.mode = TL_NONE;
    if (!tl.active) return;
    if (tl_output(*(volatile int *)POWER_EXT == 1 && *(volatile int *)PMUCHARGE_STATUS != 2 ? TL_LEVEL : 0, 0, 0) == 0)
        tl.active = 0;
}

static unsigned tl_volume_scale(void) {
    int volume;
    tl_options();
    if (!tl.volume_brightness) return 100;
    volume = *(volatile int *)G_VOLUME;
    if (volume <= 0) return 0;
    /* The lamp reaches its full usable intensity at 75, irrespective of a
     * lower or higher user Max Volume limit.  tl_show() maps this smooth
     * percentage onto the hardware's 17 discrete levels. */
    if (volume >= 75) return 100;
    return (unsigned)volume * 100u / 75u;
}

/* Eye-shaped fades: a brightness (0 .. 100) bent below TL_EYE_KNEE so a fade passes the dim levels quickly. The lamp has 18 levels a channel and the
 * eye sees each dim step as a jump (3 to 4 is a third brighter) but barely notices one near full. 0 stays dark; from the knee up (the bright
 * flicker of Candle and the like) nothing changes, and the bend joins it without a kink: s + TL_EYE % of s (knee - s)^2 / knee^2. */
static unsigned tl_eye(unsigned scale) {
    unsigned gap;
    if (scale >= TL_EYE_KNEE) return scale;
    gap = TL_EYE_KNEE - scale;
    return scale + (TL_EYE * scale * gap * gap + 50u * TL_EYE_KNEE * TL_EYE_KNEE) / (100u * TL_EYE_KNEE * TL_EYE_KNEE);
}

/* A colour (each channel 0 .. 100) at a brightness (0 .. 100, the theme's, eye-shaped), rounded to the lamp's levels. */
static void tl_show(unsigned colour, unsigned scale) {
    unsigned red, green, blue;
    scale = tl_eye(scale) * tl_volume_scale() / 100u;
    red = (TL_LEVEL * ((colour >> 16) & 255u) * scale + 5000u) / 10000u;
    green = (TL_LEVEL * ((colour >> 8) & 255u) * scale + 5000u) / 10000u;
    blue = (TL_LEVEL * (colour & 255u) * scale + 5000u) / 10000u;
    tl.active = 1;
    tl_output(red > TL_LEVEL ? TL_LEVEL : red, green > TL_LEVEL ? TL_LEVEL : green, blue > TL_LEVEL ? TL_LEVEL : blue);
}

/* ---- the playing format ---- */

static int tl_eq(const char *a, const char *b) {
    unsigned i;
    if (!a || !b) return 0;
    for (i = 0; i < 12; ++i) {
        unsigned x = (unsigned char)a[i], y = (unsigned char)b[i];
        if (x >= 'A' && x <= 'Z') x += 'a' - 'A';
        if (y >= 'A' && y <= 'Z') y += 'a' - 'A';
        if (x != y) return 0;
        if (!x) return 1;
    }
    return 0;
}

/* The queue name carries the original server suffix for Navidrome rows and the scanned filename for local rows. Stop at URL query delimiters
 * just in case a stock-created record carries a URL there. */
static const char *tl_ext(const char *name) {
    const char *dot = (const char *)0;
    unsigned i;
    if (!name) return (const char *)0;
    for (i = 0; i < 256 && name[i]; ++i) {
        if (name[i] == '?' || name[i] == '#') break;
        if (name[i] == '.') dot = name + i + 1;
    }
    return dot;
}

static int tl_is_dsd(const char *ext, const char *codec) {
    if (tl_eq(ext, "dsf") || tl_eq(ext, "dff") || tl_eq(ext, "iso") || tl_eq(codec, "dsf") || tl_eq(codec, "dff") ||
        tl_eq(codec, "iso"))
        return 1;
    return (codec[0] | 0x20) == 'd' && (codec[1] | 0x20) == 's' &&
           (codec[2] | 0x20) == 'd'; /* "DSD", and labels such as "DSD128" */
}

/* The playing track's rate from the player's information (mclGetInfo: a mutex and a copy), 0 when there is none. A DSD rate becomes its DoP
 * carrier's (DSD64 shows as 176.4 kHz). */
static unsigned tl_track_rate(void) {
    int in[PLAYINFO_SIZE / 4];
    void *record = cc_playing();
    const char *ext, *codec = (const char *)in + PLAYINFO_FMT;
    unsigned rate;
    if (!record) return 0;
    memset(in, 0, sizeof in); /* (a failed or partial copy must not leave stack bytes) */
    mclGetInfo(in);
    ((char *)in)[PLAYINFO_BITS - 1] = 0;
    rate = in[PLAYINFO_RATE / 4] > 0 ? (unsigned)in[PLAYINFO_RATE / 4] : 0;
    ext = tl_ext(cc_str(record, REC_NAME));
    if (!ext) ext = tl_ext(cc_str(record, REC_PATH));
    return in[PLAYINFO_BITS / 4] == 1 || tl_is_dsd(ext, codec) ? rate / 16u : rate;
}

/* USB DAC mode has no queue record: the rate the host chose, from the gadget driver. */
static unsigned tl_dac_rate(void) {
    char text[32];
    unsigned rate = 0;
    int fd = open(TL_UAC, 0, 0), n;
    if (fd < 0) return 0;
    n = read(fd, text, sizeof text - 1);
    close(fd);
    if (n <= 0) return 0;
    text[n] = 0;
    rate = (unsigned)atoi(text);
    return rate >= 2822400u ? rate / 16u : rate; /* (a native DSD rate; no PCM rate is that high) */
}

static unsigned tl_colour(unsigned rate) {
    const unsigned char *c;
    unsigned band = 0;
    while (band < 9 && rate > tl_limits[band]) ++band;
    c = tl_palette[band];
    return tl_rgb(c[0], c[1], c[2]);
}

/* Each accent as the lamp shows it, each channel 0 .. 100, by the saved index (tools/palette.py ACCENTS; a retired one is read as its twin, so its row is never
 * used): set by eye on the device, not computed from the screen colour. On this lamp equal red and green make yellow (the volume reminder's), and blue is the
 * strongest channel, so Neutral's white has blue turned down. */
static const unsigned char tl_accent_led[PAL_ACCENTS][3] = {
    {100, 100, 55}, /* Neutral: white */
    {100, 0, 0}, /* Red */
    {100, 18, 0}, /* Orange */
    {4, 100, 15}, /* Green */
    {7, 77, 100}, /* Teal */
    {59, 12, 100}, /* Purple */
    {100, 69, 25}, /* Champagne */
    {7, 35, 100}, /* Blue */
    {100, 13, 29}, /* Pink */
    {100, 100, 0}, /* Yellow: the volume reminder's */
    {7, 77, 100}, /* (Cyan: Teal) */
    {12, 100, 53}, /* Mint */
    {100, 0, 0}, /* (Coral: Red) */
    {59, 12, 100}, /* (Violet: Purple) */
};

/* The saved accent as the lamp's colour (tl_accent_led), each channel 0 .. 100. */
static unsigned tl_accent(void) {
    int i = pal_accent_saved();
    const unsigned char *c = tl_accent_led[i >= 0 && i < PAL_ACCENTS ? i : 0];
    return tl_rgb(c[0], c[1], c[2]);
}

/* ---- the themes ---- */

static unsigned tl_smooth(unsigned position, unsigned duration) { /* 0 .. 1000, eased */
    unsigned t = position * 1000u / duration;
    return t * t * (3000u - 2u * t) / 1000000u;
}

/* A soft bump 0 .. 1000 .. 0 over duration: eased up for the first `rise`, eased down after (rise < duration). */
static unsigned tl_bell(unsigned position, unsigned rise, unsigned duration) {
    if (position >= duration) return 0;
    return position < rise ? tl_smooth(position, rise) : 1000u - tl_smooth(position - rise, duration - rise);
}

/* A triangle 0 .. 1000 .. 0 over period, eased at both ends (a slow, even swell). */
static unsigned tl_swell(unsigned t, unsigned period) {
    unsigned half = period / 2u, phase = t % period;
    return tl_smooth(phase < half ? phase : period - phase, half);
}

/* Mix packed 0..100 channel colours without ever touching audio data. */
static unsigned tl_blend(unsigned a, unsigned b, unsigned position, unsigned duration) {
    unsigned ar = a >> 16, ag = (a >> 8) & 255u, ab = a & 255u;
    unsigned br = b >> 16, bg = (b >> 8) & 255u, bb = b & 255u;
    return tl_rgb((ar * (duration - position) + br * position) / duration,
                  (ag * (duration - position) + bg * position) / duration,
                  (ab * (duration - position) + bb * position) / duration);
}

/* ---- Follow Cover ---- */

/* 0 .. 100 into the lamp's light, about x^2.3 (eleven points, straight between): the curve the accent colours were set to by eye (tl_accent_led). */
static unsigned tl_lin(unsigned x) {
    static const unsigned char curve[11] = {0, 1, 2, 6, 12, 20, 31, 44, 60, 78, 100};
    unsigned i = x / 10u;
    return i >= 10u ? 100u : curve[i] + (curve[i + 1] - curve[i]) * (x % 10u) / 10u;
}

/* A cover's tone (m1_tone: its average colour darkened to NP_V_MIN .. NP_V_MAX, keeping NP_SAT_NUM / NP_SAT_DEN of the saturation) as the lamp's colour, each
 * channel 0 .. 100: back to full brightness with TL_COVER_SAT % of the cover's saturation, into the lamp's light (tl_lin), and blue turned down as the colour nears
 * white (TL_WHITE_BLUE). A grey cover is white. */
static unsigned tl_cover_led(unsigned tone) {
    unsigned c[3], f[3], v, i, d, low;
    c[0] = tone & 255u, c[1] = tone >> 8 & 255u, c[2] = tone >> 16 & 255u;
    v = c[0] > c[1] ? c[0] : c[1];
    if (c[2] > v) v = c[2];
    for (i = 0; i < 3; ++i) {
        d = v ? (v - c[i]) * NP_SAT_DEN * TL_COVER_SAT / (v * NP_SAT_NUM)
              : 0; /* how far the channel is below the brightest, percent */
        f[i] = tl_lin(d >= 100u ? 0 : 100u - d);
    }
    low = f[0] < f[1] ? f[0] : f[1];
    f[2] = f[2] * (TL_WHITE_BLUE + (100u - TL_WHITE_BLUE) * (100u - low) / 100u) / 100u;
    return tl_rgb(f[0], f[1], f[2]);
}

/* Follow Cover: the playing track's cover as the lamp's colour (tl_cover_led of its album's tone: Now Playing's from the tone cache, else the album's cached
 * cover reduced to one pixel, tried once per album); the accent's colour while there is none (no track, no album tag, no cached cover yet). */
static unsigned tl_cover(void) {
    void *rec = cc_playing(), *wm, *win;
    unsigned key, tone, px;
    char url[80];
    if (!rec || !*cc_str(rec, REC_ALBUM)) return tl_accent();
    key = cc_album_key(rec);
    if (m1_tone_get(key, &tone)) return tl_cover_led(tone);
    wm = window_manager();
    win = wm ? window_manager_get_top_main_window(wm) : (void *)0;
    if (key == tl.cover_tried || !win) return tl_accent();
    tl.cover_tried = key;
    if (!cc_url(url, key) || !cc_decode(win, url, 1, 1, 1, &px)) return tl_accent();
    tone = m1_tone(px & 255u, px >> 8 & 255u, px >> 16 & 255u);
    m1_tone_put(key, tone);
    return tl_cover_led(tone);
}

/* Follow Cover's colour now: a new cover's takes over in TL_COVER_FADE_MS, eased. The first colour, and one while the lamp is not ours, shows at once. */
static unsigned tl_cover_mix(unsigned now) {
    unsigned t;
    if (!tl.cover_at) return tl.cover_aim;
    t = now - tl.cover_at;
    if (t >= TL_COVER_FADE_MS) return tl.cover_at = 0, tl.cover_aim;
    return tl_blend(tl.cover_from, tl.cover_aim, tl_smooth(t, TL_COVER_FADE_MS), 1000u);
}

static void tl_cover_aim(unsigned aim, unsigned now) {
    if (tl.cover_set && aim == tl.cover_aim) return;
    tl.cover_from = tl.cover_set && tl.active ? tl_cover_mix(now) : aim;
    tl.cover_aim = aim, tl.cover_set = 1;
    tl.cover_at = tl.cover_from == aim ? 0 : now ? now : 1;
}

static unsigned tl_custom_colour(unsigned now) {
    if (tl_custom() != 3) return tl_custom() == 1 ? tl_rgb(100, 0, 0) : tl_accent();
    tl_cover_aim(tl_cover(), now);
    return tl_cover_mix(now);
}

/* The frame at tl.elapsed (the theme's own clock: it stands still while paused). Sets the brightness, returns the colour. */
static unsigned tl_frame(unsigned *scale) {
    unsigned t = tl.elapsed, phase;
    *scale = 100;
    switch (tl_setting() - 1) {
    case TL_BREATHE: /* 4 s: ease into and out of each end of the fade */
        phase = t % 4000u;
        if (phase > 2000u) phase = 4000u - phase;
        *scale = 15u + (tl_smooth(phase, 2000u) * 85u + 500u) / 1000u;
        break;
    case TL_HEARTBEAT: /* 1.6 s: a beat, a softer one, a rest */
        phase = t % 1600u;
        if (phase < 140u)
            *scale = tl_smooth(phase, 140) / 10u;
        else if (phase < 320u)
            *scale = (1000u - tl_smooth(phase - 140u, 180)) / 10u;
        else if (phase < 460u)
            *scale = tl_smooth(phase - 320u, 140) * 65u / 1000u;
        else if (phase < 700u)
            *scale = (1000u - tl_smooth(phase - 460u, 240)) * 65u / 1000u;
        else
            *scale = 0;
        break;
    case TL_LIGHTHOUSE: /* 6 s: a slow rise, a flash, a long fall, a second of dark */
        phase = t % 6000u;
        if (phase < 2000u)
            *scale = tl_smooth(phase, 2000) * 65u / 1000u;
        else if (phase < 2200u)
            *scale = 65u + tl_smooth(phase - 2000u, 200) * 35u / 1000u;
        else if (phase < 5000u)
            *scale = (1000u - tl_smooth(phase - 2200u, 2800)) / 10u;
        else
            *scale = 0;
        break;
    case TL_CANDLE: { /* a flame: calm air, a gust, a low ember, then a gentle recovery; timed in ms, so the frame rate does not change it */
        unsigned lo, span, rate, dt, aim, flame;
        if (!tl.flame || t < tl.candle_t)
            tl.flame = 76u * 16u, tl.candle_t = t, tl.candle_pick = t, tl.candle_aim = 76u * 16u;
        dt = t - tl.candle_t;
        if (dt > 200u) dt = 200u;
        tl.candle_t = t;
        if (t >= tl.candle_next) {
            unsigned pick;
            tl.random = tl.random * 1664525u + 1013904223u;
            pick = (tl.random >> 16) % 100u;
            if (tl.candle_mode == 2) { /* a nearly extinguished ember catches again */
                tl.candle_mode = 3;
                tl.candle_next = t + 1200u + ((tl.random >> 8) % 1000u);
            } else if (tl.candle_mode == 3) { /* recovery has had time to settle */
                tl.candle_mode = 0;
                tl.candle_next = t + 300u + ((tl.random >> 8) % 600u);
            } else if (tl.candle_mode == 1) { /* a brief gust passes */
                tl.candle_mode = 0;
                tl.candle_next = t + 250u + ((tl.random >> 8) % 500u);
            } else if (pick < 4u) { /* a rare deep dip, still visibly an ember */
                tl.candle_mode = 2;
                tl.candle_next = t + 800u + ((tl.random >> 8) % 1600u);
            } else if (pick < 17u) { /* a stronger, irregular gust */
                tl.candle_mode = 1;
                tl.candle_next = t + 120u + ((tl.random >> 8) % 250u);
            } else {
                tl.candle_next = t + 250u + ((tl.random >> 8) % 650u);
            }
        }
        /* the flicker: a new aim within the mode's range every 40 .. 110 ms (a real flame flickers about 8 to 12 times a second), approached at
         * the mode's speed in brightness points a second (a gust is quick, an ember slow) */
        lo = tl.candle_mode == 2 ? 9u : tl.candle_mode == 1 ? 88u : tl.candle_mode == 3 ? 68u : 62u;
        span = tl.candle_mode == 2 ? 9u : tl.candle_mode == 1 ? 13u : tl.candle_mode == 3 ? 15u : 26u;
        rate = tl.candle_mode == 2 ? 14u : tl.candle_mode == 1 ? 45u : 24u;
        if (t >= tl.candle_pick) {
            tl.random = tl.random * 1664525u + 1013904223u;
            tl.candle_aim = (lo + (tl.random >> 20) % span) * 16u;
            tl.candle_pick = t + 40u + ((tl.random >> 8) % 71u);
        }
        aim = tl.candle_aim, flame = tl.flame;
        {
            unsigned step = (rate * 16u * dt + 500u) / 1000u;
            if (flame < aim)
                flame = aim - flame <= step ? aim : flame + step;
            else if (flame > aim)
                flame = flame - aim <= step ? aim : flame - step;
        }
        tl.flame = flame;
        *scale = (flame + 8u) / 16u;
        /* a flame is redder as it dims and yellower as it flares (8 .. 46 parts green to 100 red) */
        tl.warm = 8u + (*scale > 9u ? (*scale - 9u) * 38u / 91u : 0u);
        return tl_rgb(100, tl.warm, 0);
    }
    case TL_OCEAN: { /* 12 s around six colours */
        static const unsigned char wheel[6][3] = {{100, 0, 0}, {70, 30, 0}, {50, 50, 0},
                                                  {0, 100, 0}, {0, 0, 100}, {50, 0, 50}};
        unsigned at = t % 12000u, f = at % 2000u;
        const unsigned char *a = wheel[at / 2000u], *b = wheel[(at / 2000u + 1u) % 6u];
        return tl_rgb((a[0] * (2000u - f) + b[0] * f) / 2000u, (a[1] * (2000u - f) + b[1] * f) / 2000u,
                      (a[2] * (2000u - f) + b[2] * f) / 2000u);
    }
    case TL_FOREST: {
        unsigned phase = t % 22000u;
        unsigned leaf = t % 34000u, sun = t % 122000u;
        unsigned base;
        if (leaf > 17000u) leaf = 34000u - leaf;
        if (sun > 61000u) sun = 122000u - sun;
        base = tl_blend(tl_rgb(8, 75, 17), tl_rgb(35, 55, 10), tl_smooth(leaf, 17000), 1000);
        unsigned slot = t / 4000u, seed = slot * 1664525u + 1013904223u, fleck = 0;
        if (phase > 11000u) phase = 22000u - phase;
        /* a sun fleck through the leaves: in about half of the 4 s slots, a soft warm brightening of 1.2 .. 2 s somewhere in it */
        if ((seed >> 24) % 100u < 50u) {
            unsigned start = (seed >> 8) % 2000u, len = 1200u + (seed >> 16) % 800u, at = t % 4000u;
            if (at >= start) fleck = tl_bell(at - start, len / 3u, len);
        }
        *scale = 70u + tl_smooth(phase, 11000u) * 22u / 1000u + fleck * 8u / 1000u;
        base = tl_blend(base, tl_rgb(65, 30, 5), tl_smooth(sun, 61000) / 3u, 1000);
        return tl_blend(base, tl_rgb(80, 60, 15), fleck * 35u / 100u, 1000);
    }
    case TL_NEBULA: {
        static const unsigned nebula[5] = {0x320a32, 0x140550, 0x230a41, 0x460f1e, 0x28143c};
        unsigned part = (t / 60000u) % 5u;
        return tl_blend(nebula[part], nebula[(part + 1u) % 5u], tl_smooth(t % 60000u, 60000), 1000);
    }
    case TL_FOCUS: {
        int pos, len;
        /* Track time is a stock read-only player query. Each new track naturally
         * starts near zero; paused playback holds its visual position. */
        if (get_playtimeandlength(&pos, &len) == 1 && pos >= 0 && len > 0 && pos <= len)
            return tl_blend(tl_rgb(30, 35, 35), tl_rgb(65, 30, 5), (unsigned)pos * 1000u / (unsigned)len, 1000);
        t = t > 1500000u ? 1500000u : t; /* servers without a duration */
        return tl_blend(tl_rgb(30, 35, 35), tl_rgb(65, 30, 5), tl_smooth(t, 1500000), 1000);
    }
    case TL_EMBER: {
        /* five 22.5 s fades around the loop (the violet fades back to white-hot, no snap), and an ember's slow uneven glow (two swells) */
        static const unsigned ember[5] = {0x643c10, 0x641e05, 0x500c00, 0x400005, 0x1e0528};
        unsigned part = (t % 112500u) / 22500u;
        *scale = 80u + (tl_swell(t, 7000u) * 12u + tl_swell(t, 11300u) * 8u) / 1000u;
        return tl_blend(ember[part], ember[(part + 1u) % 5u], tl_smooth(t % 22500u, 22500), 1000);
    }
    case TL_SAWTOOTH:
        phase = t % 2200u;
        if (phase >= 2000u) {
            *scale = 0;
            return 0;
        }
        *scale = 10u + phase * 90u / 2000u;
        return tl_blend(tl_rgb(24, 0, 60), tl_rgb(100, 0, 65), phase, 2000u);
    case TL_GLITCH: { /* deterministic pseudo-random clusters, 50 ms flashes */
        unsigned cycle = t / 5000u, slot = t % 5000u;
        unsigned seed = cycle * 1664525u + 1013904223u;
        unsigned start = 2000u + (seed % 40u) * 50u;
        unsigned count = 3u + ((seed >> 12) % 3u);
        if (slot >= start && slot < start + count * 100u && ((slot - start) / 50u) % 2u == 0)
            return tl_rgb(100, 100, 100);
        return tl_rgb(65, 0, 100);
    }
    case TL_PENDULUM: {
        /* Repeated four-bounce sequence, each bounce progressively shorter. */
        static const unsigned ends[] = {0, 4000, 7000, 9200, 10800};
        unsigned i, local, duration, rise;
        phase = t % 10800u;
        for (i = 0; i < 3 && phase >= ends[i + 1]; ++i) {
        }
        local = phase - ends[i];
        duration = ends[i + 1] - ends[i];
        static const unsigned height[] = {1000, 800, 640,
                                          510}; /* each swing a little lower, as a real one loses energy */
        rise = (local < duration / 2u ? tl_smooth(local, duration / 2u)
                                      : 1000u - tl_smooth(local - duration / 2u, duration / 2u)) *
               height[i] / 1000u;
        *scale = 15u + rise * 85u / 1000u;
        return tl_blend(tl_rgb(100, 0, 0), tl_rgb(100, 100, 100), rise, 1000u);
    }
    default: /* Reference: the rate's colour, steady */
        break;
    }
    return tl.mix;
}

/* ---- the timer ---- */

static void tl_reminder_check(unsigned now) {
    static const unsigned thresholds[3] = {20, 10, 5};
    int charging, capacity;
    unsigned i;
    if (!tl_reminders()) {
        tl.alert_at = tl.battery_at = 0;
        return;
    }
    if (tl.volume_seen && *(volatile int *)G_VOLUME > 75 && !tl.volume_high) tl.alert_at = now;
    tl.volume_seen = 1;
    tl.volume_high = *(volatile int *)G_VOLUME > 75;
    if ((int)(now - tl.battery_next) < 0) return;
    tl.battery_next = now + 60000u;
    capacity = battery_gauge(); /* shared parser and validity checks from Battery Percentage */
    if (capacity < 0) return;
    charging = *(volatile int *)POWER_EXT == 1 && *(volatile int *)PMUCHARGE_STATUS != 2;
    for (i = 0; i < 3; ++i) {
        if ((unsigned)capacity >= thresholds[i] + 3u) tl.battery_level &= ~(1 << i);
        if ((unsigned)capacity <= thresholds[i] && !(tl.battery_level & (1 << i))) {
            tl.battery_level |= 1 << i;
            if (tl.battery_seen && !charging) tl.battery_at = now;
        }
    }
    tl.battery_seen = 1;
}

/* What the lamp should do now. A track that plays (or a USB host that sends) gives its colour; a pause after that fades; anything else lets the
 * lamp go, after TL_GONE polls so the gap between two tracks does not blink. */
static void tl_poll(unsigned now) {
    unsigned rate = 0;
    int status = 0;
    if (access(KILL_SD, F_OK) == 0 || (disp_follow() && !m1_screen_lit()) || rd_running()) {
        tl.alert_at = tl.battery_at = 0;
        tl_release();
        return;
    }
    tl_reminder_check(now);
    if (tl_custom()) {
        /* Red, Follow Accent and Follow Cover are steady ownership modes, like stock's
         * Atmospheric Lamp colours: they stay on while the player is idle or
         * paused. Follow Screen still deliberately blanks them with the
         * screen, before reaching this point. */
        rate = 1;
        tl.mix = tl_custom_colour(now);
    } else if (*(volatile int *)POWER_USBSTATE == 2 && *(volatile unsigned char *)POWER_FLAG == 1)
        rate = tl_dac_rate();
    else if ((status = mclGetPlayStatus()) == 2) {
        if (tl_setting() == TL_FOCUS + 1) {
            void *record = cc_playing();
            unsigned key = record ? cc_fnv(cc_fnv(FNV_SEED, cc_str(record, REC_PATH)), cc_str(record, REC_NAME)) : 0;
            if (key != tl.focus_key) tl.focus_key = key, tl.elapsed = 0;
        }
        rate = tl_track_rate();
    } else if (status != 3)
        tl.focus_key = 0;
    if (rate || tl_custom())
        tl.preview_at = 0; /* a track plays: the preview gives way */
    else if (tl.preview_at) {
        if (now - tl.preview_at >= TL_PREVIEW_MS) {
            tl.preview_at = 0;
            tl_release();
            return;
        }
        rate = 44100; /* the theme as a 44.1 kHz track shows it */
    }
    if (rate) {
        if (!tl_custom()) tl.mix = tl_colour(rate);
        tl.mode = TL_PLAY;
        tl.gone = 0;
    } else if (status == 3 && tl.mode != TL_NONE) {
        if (tl.mode == TL_PLAY) tl.pause_at = now;
        tl.mode = TL_PAUSE;
    } else if (tl.mode != TL_PLAY || ++tl.gone >= TL_GONE)
        tl_release();
}

/* A Lighting Reminder's blink while it lasts (the high volume's yellow, then the low battery's orange): 1 when it drew the lamp. Themes and VU Light
 * both show it. */
static int tl_alert_draw(unsigned now) {
    if (tl.alert_at && now - tl.alert_at < 900u) {
        tl_output(((now - tl.alert_at) / 150u) & 1u ? 0 : TL_LEVEL, ((now - tl.alert_at) / 150u) & 1u ? 0 : TL_LEVEL,
                  0);
        return 1;
    }
    tl.alert_at = 0;
    if (tl.battery_at && now - tl.battery_at < 800u) {
        unsigned level = ((now - tl.battery_at) / 200u) & 1u ? 0 : TL_LEVEL;
        tl_output(level, level * 6u / TL_LEVEL, 0);
        return 1;
    }
    tl.battery_at = 0;
    return 0;
}

static void tl_draw(unsigned now) {
    unsigned colour, scale, paused;
    if ((tl.alert_at || tl.battery_at) && disp_follow() && !m1_screen_lit()) {
        tl.alert_at = tl.battery_at = 0;
        tl_release();
        return;
    }
    if (tl_alert_draw(now)) return;
    if (tl.mode == TL_NONE) return;
    if (tl.mode == TL_PLAY) tl.elapsed += now - tl.last;
    if (tl.cover_at && tl_custom() == 3) tl.mix = tl_cover_mix(now); /* Follow Cover's move to a new cover */
    colour = tl_frame(&scale);
    if (tl.mode == TL_PAUSE) { /* down to a fifth in TL_FADE_MS, then the lamp is let go TL_PAUSE_MS after the pause */
        paused = now - tl.pause_at;
        if (paused >= TL_PAUSE_MS) {
            tl_release();
            return;
        }
        scale = paused < TL_FADE_MS ? scale * (100u - paused * 80u / TL_FADE_MS) / 100u : scale / 5u;
    }
    tl_show(colour, scale);
}

static unsigned tl_period(unsigned now) {
    int theme = tl_setting() - 1;
    unsigned fast = m1_screen_lit() ? TL_LIT_MS : TL_FAST_MS; /* a moving frame: 50 a second while lit, 20 while dark */
    if (tl.mode == TL_NONE && !tl.active && !tl_custom()) return TL_IDLE_MS;
    if (tl.alert_at || tl.battery_at) return TL_FAST_MS;
    if (tl_custom()) /* a steady colour: idle pace with the screen dark and nothing playing (the hook speeds it up on either); Follow Cover's move: fast */
        return tl.cover_at && tl_custom() == 3 ? fast : tl.cue ? TL_POLL_MS : TL_IDLE_MS;
    if (tl.mode == TL_PLAY)
        return theme == TL_REFERENCE || theme == TL_FOREST || theme == TL_NEBULA || theme == TL_FOCUS ||
                       theme == TL_EMBER
                   ? TL_POLL_MS
                   : fast;
    return tl.mode == TL_PAUSE && now - tl.pause_at < TL_FADE_MS ? fast : TL_POLL_MS;
}

static int tl_tick(const void *timer) {
    unsigned now = (unsigned)time_now_ms(), want;
    (void)timer;
    if (!tl_setting() &&
        !tl_custom()) { /* turned off: tl_led_set gave the lamp back, or this timer does (it lives until the lamp is back) */
        tl_release();
        if (tl.active && tl.period == TL_POLL_MS) return RET_REPEAT;
        tl.period = TL_POLL_MS; /* (a release still owed is tried at the slow pace, whatever the theme's was) */
        tl.timer = tl.active ? timer_add(tl_tick, (void *)0, TL_POLL_MS) : 0;
        return RET_OK;
    }
    if (now - tl.poll_at >= TL_POLL_MS) {
        tl.poll_at = now;
        tl_poll(now);
    }
    tl_draw(now);
    tl.last = now;
    want = tl_period(now);
    if (want == tl.period) return RET_REPEAT;
    tl.period = want; /* another pace: this timer ends and one at the new pace starts (none: the hook starts one) */
    tl.timer = timer_add(tl_tick, (void *)0, want);
    return RET_OK;
}

/* The hook (tools/pod.py FORMAT_LAMP_SITE): stock's mclGetPlayStatus in on_wm_idle_status, an idle handler the main loop runs on every pass.
 * Stock's answer is returned unchanged. */
static void tl_vu_yield(void);

int tl_play_status(void) {
    int status = mclGetPlayStatus(), cue;
    if (tl.vu_active) { /* the VU page owns the lamp until it closes; with Follow Screen on it is dark while the screen is */
        if (!tl.vu_yield && disp_follow() && !m1_screen_lit()) tl_vu_yield();
        return status;
    }
    cue = (status == 2) | m1_screen_lit() << 1;
    if (tl.timer && tl.period == TL_IDLE_MS && (cue & ~tl.cue)) m1_timer_stop(&tl.timer);
    tl.cue = cue;
    if (!tl.timer &&
        (tl_setting() || tl_custom() || tl.active)) { /* (tl.active with the setting off: a release is still owed) */
        tl.last = (unsigned)time_now_ms();
        tl.poll_at = tl.last - TL_POLL_MS; /* the first tick asks the player */
        tl.period = TL_POLL_MS;
        tl.timer = timer_add(tl_tick, (void *)0, TL_POLL_MS);
    }
    return status;
}

/* ---- Settings ---- */

/* LED Light: Green and Blue are stock Atmospheric Lamp modes. Red, Follow
 * Accent, Follow Cover and Dynamic take exclusive control after first switching stock off. */
int tl_led(void) {
    if (tl_setting()) return TL_LED_DYNAMIC;
    if (tl_custom() == 1) return TL_LED_RED;
    if (tl_custom() == 2) return TL_LED_ACCENT;
    if (tl_custom() == 3) return TL_LED_COVER;
    return disp_led() == 1 ? TL_LED_GREEN : disp_led() == 2 ? TL_LED_BLUE : TL_LED_OFF;
}

/* A choice just made: ask the player and draw now, as the timer's next tick would. */
static void tl_now(void) {
    unsigned now = (unsigned)time_now_ms();
    tl.poll_at = now;
    tl_poll(now);
    tl_draw(now);
    tl.last = now;
}

/* A theme just chosen: shown at once; with nothing playing, for TL_PREVIEW_MS (as a 44.1 kHz track), then the lamp is stock's again. The timer
 * starts at the theme's pace (an idle-paced one is replaced), so a moving theme moves during the preview. */
static void tl_preview(void) {
    unsigned now = (unsigned)time_now_ms();
    tl.preview_at = now ? now : 1;
    tl.elapsed = 0;
    if (tl.vu_active) return; /* the VU page owns the lamp */
    tl_now();
    if (tl.timer) m1_timer_stop(&tl.timer);
    tl.period = tl_period(now);
    tl.timer = timer_add(tl_tick, (void *)0, tl.period);
}

int tl_led_set(int mode) {
    if (mode == TL_LED_DYNAMIC) {
        if (tl_custom_save(0) != 0 || (!tl_setting() && tl_save(1 + TL_REFERENCE) != 0) || disp_led_set(0) != 0)
            return -1;
        tl_preview(); /* a playing track's colour at once; with nothing playing, a 1 s preview of the theme */
        return 0;
    }
    if (mode == TL_LED_RED || mode == TL_LED_ACCENT || mode == TL_LED_COVER) {
        if (tl_save(0) != 0 ||
            tl_custom_save(mode == TL_LED_RED      ? 1
                           : mode == TL_LED_ACCENT ? 2
                                                   : 3) != 0 ||
            disp_led_set(0) != 0)
            return -1;
        tl_now(); /* the colour at once: stock's reset has just darkened the lamp, and the timer would show it only on its next poll (a blink) */
        return 0;
    }
    if (mode < TL_LED_OFF || mode > TL_LED_BLUE || tl_save(0) != 0 || tl_custom_save(0) != 0) return -1;
    tl_release(); /* (the timer ends on its next tick) */
    if (mode)
        tl.active = 0; /* Green, Blue: stock lights the lamp itself now, a release still owed must not darken it */
    return disp_led_set(mode == TL_LED_GREEN ? 1 : mode == TL_LED_BLUE ? 2 : 0);
}

/* The Sample Rate page's rows: the theme, 0 .. TL_THEMES - 1. */
int tl_theme(void) { return tl_setting() ? tl_setting() - 1 : 0; }

int tl_theme_set(int theme) {
    if (theme < 0 || theme >= TL_THEMES || tl_theme_twin(theme) != theme || tl_custom_save(0) != 0 ||
        tl_save(theme + 1) != 0)
        return -1;
    tl.focus_key = 0;
    tl_preview();
    return 0;
}

/* The VU Meter owns the lamp only while that page is visible. The meter already
 * receives a read-only PCM-level record from upstream's optional tap; these
 * routines merely map its peak numbers to the lamp and never see PCM samples. */
/* VU Light keeps the lamp with the screen dark: on, and Follow Screen off (with Follow Screen on the lamp is dark with the screen, as for every
 * other choice). The VU page and Signal Path keep their dark level tick only then. */
int tl_vu_dark(void) { return tl_vu_enabled() && !disp_follow(); }

/* The pace VU Light needs with the screen dark: TL_VU_FAST_MS for the styles that flash on a beat or a peak (a quarter second would miss them)
 * and while a Lighting Reminder blinks, else 0 (the caller's slow pace). */
unsigned tl_vu_fast(void) {
    int s = tl_vu_style();
    return s == 3 || s == 4 || s == 7 || s == 8 || s == 17 || s == TL_VU_PEAK_LAMP || tl.alert_at || tl.battery_at
               ? TL_VU_FAST_MS
               : 0;
}

/* Follow Screen with the screen dark: the lamp goes dark (stock's red while charging), once; the next level after the wake draws again. */
static void tl_vu_yield(void) {
    tl.vu_yield = 1;
    tl.alert_at = tl.battery_at = 0;
    tl_output(*(volatile int *)POWER_EXT == 1 && *(volatile int *)PMUCHARGE_STATUS != 2 ? TL_LEVEL : 0, 0, 0);
}

void tl_vu_begin(void) {
    if (!tl_vu_enabled() || access(KILL_SD, F_OK) == 0) return; /* (the kill switch: the lamp stays stock's) */
    tl.vu_active = 1;
    tl.vu_yield = 0;
    tl.vu_poll_at = (unsigned)time_now_ms();
    m1_timer_stop(&tl.timer);
    tl.vu_level = -1;
    tl.vu_attack_at = tl.vu_peak_at = 0;
    tl.vu_motion = tl.vu_motion_at = tl.vu_hold = tl.vu_hold_at = tl.vu_slow = 0;
    tl.vu_peak = 0;
    tl.vu_last = (unsigned)time_now_ms();
    tl.vu_charge_fallback = -1;
    tl.vu_quiet_at = (unsigned)time_now_ms();
}

/* A beat in the stream (patch/vupage.c vp_beat: the entries' power, not the needle, whose 300 ms ballistics smooth a hit away): Percussive, Peak Flash, Spotlight, Firefly and
 * Heartbeat Accent flash from it; the next tl_vu_levels draws the flash. */
void tl_vu_hit(void) {
    unsigned now;
    if (!tl.vu_active) return;
    now = (unsigned)time_now_ms();
    tl.vu_attack_at = tl.vu_peak_at = now | !now;
}

/* The page's PEAK lamp (patch/vupage.c vp_peak: 255 while held lit, then its fade over VU_GLOW_MS), the brighter meter's; the next tl_vu_levels shows it in Peak Lamp. */
void tl_vu_peak(int level) {
    if (tl.vu_active) tl.vu_peak = level < 0 ? 0 : level > 255 ? 255 : level;
}

void tl_vu_levels(double left, double right) {
    double peak = left > right ? left : right;
    unsigned level, now;
    int style;
    if (!tl.vu_active) return;
    now = (unsigned)time_now_ms();
    if (now - tl.vu_poll_at >=
        TL_POLL_MS) { /* as the themes' poll: the kill switch gives the lamp back, the reminders are watched */
        tl.vu_poll_at = now;
        if (access(KILL_SD, F_OK) == 0) {
            tl_vu_end();
            return;
        }
        tl_reminder_check(now);
    }
    if (disp_follow() && !m1_screen_lit()) {
        if (!tl.vu_yield) tl_vu_yield();
        return;
    }
    if (tl.vu_yield) tl.vu_yield = 0, tl.vu_level = -1, tl.vu_charge_fallback = -1; /* lit again: draw at once */
    if (tl_alert_draw(now)) {
        tl.vu_level = -1; /* (the style draws again after the blink) */
        return;
    }
    if (peak <= 0.0)
        level = 0;
    else {
        level = (unsigned)(peak * 16.0 + 0.5);
        if (level > 16) level = 16;
    }
    style = tl_vu_style();
    if (!level) {
        int charging;
        if (!tl.vu_quiet_at) tl.vu_quiet_at = now;
        charging = now - tl.vu_quiet_at >= TL_VU_CHARGE_FALLBACK_MS && *(volatile int *)POWER_EXT == 1 &&
                   *(volatile int *)PMUCHARGE_STATUS != 2;
        if (charging || style < 3) {
            if (tl.vu_level != 0 || tl.vu_charge_fallback != charging || tl.output_pending)
                tl_output(charging ? TL_LEVEL : 0, 0, 0);
            tl.vu_level = 0;
            tl.vu_last = now;
            tl.vu_charge_fallback = charging;
            return;
        }
    } else
        tl.vu_quiet_at = 0;
    tl.vu_charge_fallback = 0;
    if (style != 0) {
        unsigned dt = now - tl.vu_last;
        if (dt > 1000u) dt = 1000u;
        tl.vu_last = now;
        tl.vu_level = (int)level;
        if (style == 1) { /* ocean: blue, cyan, icy white */
            unsigned green = level * TL_LEVEL / 16u;
            unsigned red = level > 12u ? (level - 12u) * TL_LEVEL / 4u : 0;
            tl_output(red, green, 3u + level * 14u / 16u);
        } else if (style == 2) { /* selected accent at meter brightness */
            unsigned c = tl_accent();
            tl_output(((c >> 16) * level + 50u) / 100u, (((c >> 8) & 255u) * level + 50u) / 100u,
                      ((c & 255u) * level + 50u) / 100u);
        } else if (style == 3) { /* a white flash that dies away smoothly in 200 ms (a curve, not steps) over blue */
            unsigned age = tl.vu_attack_at ? now - tl.vu_attack_at : 200u;
            unsigned glow = age < 200u ? (17u * (200u - age) * (200u - age) + 20000u) / 40000u : 0u;
            tl_output(glow, glow, glow > 2u ? glow : 2u);
        } else if (style == 4) { /* complementary flash held for 100 ms, then melting back to purple in 100 ms */
            unsigned age = tl.vu_peak_at ? now - tl.vu_peak_at : 200u, f = age < 100u ? 1000u
                                                                           : age < 200u
                                                                               ? 1000u - tl_smooth(age - 100u, 100u)
                                                                               : 0u;
            tl_output(5u + 12u * f / 1000u, 17u * f / 1000u, 8u - 8u * f / 1000u);
        } else {
            unsigned target = level * 1000u, age, brightness, red, green, blue;
            unsigned alpha = dt > 300u ? 300u : dt;
            /* Integer smoothing and held peaks, evaluated only while the VU owns the lamp. */
            if (style == 6 || style == 10 || style == 12 || style == 14 || style == 15) {
                if (target >= tl.vu_motion)
                    tl.vu_motion = target;
                else {
                    unsigned fall = dt * (style == 14 ? 10u : style == 12 ? 18u : 12u);
                    tl.vu_motion = fall >= tl.vu_motion - target ? target : tl.vu_motion - fall;
                }
            } else if (style == 16) { /* four seconds (dt is at most one) */
                tl.vu_motion = (tl.vu_motion * (4000u - dt) + target * dt) / 4000u;
            } else
                tl.vu_motion = target;
            if (target >= tl.vu_hold || !tl.vu_hold_at)
                tl.vu_hold = target, tl.vu_hold_at = now | !now;
            else if (now - tl.vu_hold_at >= 600u) {
                unsigned fall = alpha * 12u;
                tl.vu_hold = fall >= tl.vu_hold - target ? target : tl.vu_hold - fall;
            }
            brightness = (tl.vu_motion + 500u) / 1000u;
            if (brightness > 16u) brightness = 16u;
            red = green = blue = 0;
            age = tl.vu_attack_at ? now - tl.vu_attack_at : 9999u;
            switch (style) {
            case 6: /* Afterglow: warm peak trails */
                red = brightness;
                green = brightness * 6u / 16u;
                blue = brightness / 10u;
                break;
            case 7: /* Spotlight: dim amber, white on a strong transient */
                brightness = age < 300u ? 16u - age * 14u / 300u : 2u;
                red = brightness;
                green = brightness * 14u / 16u;
                blue = brightness * 10u / 16u;
                break;
            case 8: { /* Firefly: green with a yellow glimmer that glows up in 80 ms and fades over half a second, as a firefly's */
                unsigned glow = tl_bell(age, 80u, 560u);
                red = 11u * glow / 1000u;
                green = 2u + brightness / 2u + (14u - brightness / 2u) * glow / 1000u;
                break;
            }
            case 9: /* Analog Redline: warm white, red for a held high reading */
                if (tl.vu_hold >= 13000u)
                    red = 16u;
                else
                    red = brightness, green = brightness * 13u / 16u, blue = brightness * 9u / 16u;
                break;
            case 10: /* Glacier Trail: cyan peak, blue fade */
                blue = brightness;
                green = brightness * (4u + level / 2u) / 16u;
                red = level > 12u ? (level - 12u) * 3u : 0u;
                break;
            case 12: /* Snap & Melt */
                red = brightness;
                green = brightness / 3u;
                blue = brightness / 2u;
                break;
            case 14: /* Peak Hold */
                brightness = (tl.vu_hold + 500u) / 1000u;
                red = brightness;
                green = brightness * 3u / 4u;
                break;
            case 15: /* Shimmer: gentle changes during sustained loud passages */
                if (level >= 8u && brightness > 2u)
                    brightness -= (tl_swell(now, 600u) * 2u + 500u) / 1000u; /* a soft wobble, not a blink */
                red = brightness * 2u / 3u;
                green = brightness / 3u;
                blue = brightness;
                break;
            case 16: /* Slow Swell: four-second response */
                blue = brightness;
                green = brightness / 2u;
                break;
            case 17: /* Heartbeat Accent: two differently sized beats */
            { /* a strong beat and a softer one, each a quick rise and a slower fall (no hard steps) */
                unsigned one = tl_bell(age, 30u, 200u) * 15u / 1000u,
                         two = age >= 230u ? tl_bell(age - 230u, 30u, 170u) * 8u / 1000u : 0u;
                brightness = 1u + (one > two ? one : two);
            }
                {
                    unsigned c = tl_accent();
                    red = ((c >> 16) * brightness + 50u) / 100u, green = (((c >> 8) & 255u) * brightness + 50u) / 100u,
                    blue = ((c & 255u) * brightness + 50u) / 100u;
                }
                break;
            case 18: /* Gate */
                red = level >= 6u ? 12u : 1u;
                green = level >= 6u ? 6u : 0u;
                blue = level >= 6u ? 3u : 0u;
                break;
            case TL_VU_PEAK_LAMP: { /* Peak Lamp: full red with the page's PEAK lamp (its hold and fade), a dim white glow on the needle between peaks */
                unsigned glow = level / 4u, lit = (unsigned)tl.vu_peak;
                red = glow + (16u - glow) * lit / 255u;
                green = blue = glow * (255u - lit) / 255u;
                break;
            }
            }
            tl_output(red, green, blue);
        }
        return;
    }
    if ((int)level == tl.vu_level && !tl.output_pending) return;
    tl.vu_level = (int)level;
    /* Four traditional meter zones: green, lime, amber, then red. */
    if (level <= 4) {
        /* Quiet: deep green through a clear mid-green. */
        tl_output(0, 1 + level * 3, 0);
    } else if (level <= 8) {
        /* Normal: bright green gains a small lime highlight. */
        tl_output((level - 5) * 2, TL_LEVEL, 0);
    } else if (level <= 12) {
        /* Upper normal / warning: yellow-green through warm amber. */
        unsigned step = level - 9;
        tl_output(8 + step * 3, TL_LEVEL - step, 0);
    } else {
        /* Peaks: orange-red rapidly resolves to pure red. */
        unsigned step = level - 13;
        tl_output(TL_LEVEL, step == 3 ? 0 : 10 - step * 4, 0);
    }
}

void tl_vu_end(void) {
    if (!tl.vu_active) return;
    tl.vu_active = 0;
    tl.vu_level = -1;
    if (tl_setting() || tl_custom()) {
        tl.last = (unsigned)time_now_ms();
        tl.poll_at = tl.last - TL_POLL_MS;
        tl.period = TL_POLL_MS;
        if (!tl.timer) tl.timer = timer_add(tl_tick, (void *)0, TL_POLL_MS);
    } else {
        tl.active = 0;
        reset_atmosphereled_rgb(); /* restore the selected stock Off/Green/Blue state */
    }
}
