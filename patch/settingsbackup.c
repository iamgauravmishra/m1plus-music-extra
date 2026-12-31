/* Portable M1+ Music interface preferences. MIT licence (see LICENSE). */
#include "offsets.inc"
#include "stock.h"
#include "common.h"
#include "entries.h"
#include "home.h"
#include "i18n.h"
#include "ipod_theme.h"
#include "palette.h"
#include "tracklamp.h"
#include "battery.h"
#include "nextalbum.h"
#include "stereo.h"
#include "xfade.h"
#include "radio.h"
#include "artsplit.h"
#include "genresplit.h"
#include "pcregion.h"
#include "peq.h"
#include "peqout.h"
#include "pins.h"

#define BACKUP_FILE CARD_DIR "/settings-backup"
#define BACKUP_MAGIC "M1SB8"
#define BACKUP_MISSING 255u /* the file was absent: restore removes it (the default comes back) */
#define BACKUP_KEEP \
    254u /* not saved (unreadable when the backup was made, or a record the backup predates): restore leaves it */
#define BACKUP_ENOENT 2

/* One record. choices: the one character the file holds. texts: the file holds one of these max texts, stored as its index. Neither: a decimal number below max
 * (one or two digits), or with bits set, that many '0' / '1' digits stored as a bit mask (the first digit highest). No path: stock's lamp mode byte. */
typedef struct {
    const char *path;
    const char *choices;
    unsigned char max, bits;
    const char *const *texts;
} backup_setting_t;

/* The Home sections' orders (SECTIONS_FILE, patch/menu.c sc_save writes every letter): the three-letter ones from before Your Months first, then the four-letter ones from before the Continue card
 * (their indices are in older backups), then the five-letter ones. */
static const char *const backup_orders[] = {
    "drl",   "dlr",   "rdl",   "rld",   "ldr",   "lrd",   "dyrl",  "dylr",  "dryl",  "drly",  "dlyr",  "dlry",  "ydrl",
    "ydlr",  "yrdl",  "yrld",  "yldr",  "ylrd",  "rdyl",  "rdly",  "rydl",  "ryld",  "rldy",  "rlyd",  "ldyr",  "ldry",
    "lydr",  "lyrd",  "lrdy",  "lryd",  "cdyrl", "cdylr", "cdryl", "cdrly", "cdlyr", "cdlry", "cydrl", "cydlr", "cyrdl",
    "cyrld", "cyldr", "cylrd", "crdyl", "crdly", "crydl", "cryld", "crldy", "crlyd", "cldyr", "cldry", "clydr", "clyrd",
    "clrdy", "clryd", "dcyrl", "dcylr", "dcryl", "dcrly", "dclyr", "dclry", "dycrl", "dyclr", "dyrcl", "dyrlc", "dylcr",
    "dylrc", "drcyl", "drcly", "drycl", "drylc", "drlcy", "drlyc", "dlcyr", "dlcry", "dlycr", "dlyrc", "dlrcy", "dlryc",
    "ycdrl", "ycdlr", "ycrdl", "ycrld", "ycldr", "yclrd", "ydcrl", "ydclr", "ydrcl", "ydrlc", "ydlcr", "ydlrc", "yrcdl",
    "yrcld", "yrdcl", "yrdlc", "yrlcd", "yrldc", "ylcdr", "ylcrd", "yldcr", "yldrc", "ylrcd", "ylrdc", "rcdyl", "rcdly",
    "rcydl", "rcyld", "rcldy", "rclyd", "rdcyl", "rdcly", "rdycl", "rdylc", "rdlcy", "rdlyc", "rycdl", "rycld", "rydcl",
    "rydlc", "rylcd", "ryldc", "rlcdy", "rlcyd", "rldcy", "rldyc", "rlycd", "rlydc", "lcdyr", "lcdry", "lcydr", "lcyrd",
    "lcrdy", "lcryd", "ldcyr", "ldcry", "ldycr", "ldyrc", "ldrcy", "ldryc", "lycdr", "lycrd", "lydcr", "lydrc", "lyrcd",
    "lyrdc", "lrcdy", "lrcyd", "lrdcy", "lrdyc", "lrycd", "lrydc"};

/* Records in file order. Format 2 is format 1's records followed by the LED Light ones, format 3 format 2's followed by three Home and Podcasts ones, format 4 format 3's followed by the VU view,
 * format 5 format 4's followed by the one-character settings below and then the text records (backup_texts); never reorder, only append. */
static const backup_setting_t backup_settings[] = {
    {BG_FILE, "0123", 0, 0, 0},
    {ACCENT_FILE, (const char *)0, PAL_ACCENTS, 0, 0},
    {IP_THEME_FILE, "01", 0, 0, 0},
    {AZRAIL_FILE, "01", 0, 0, 0},
    {AZHEAD_FILE, "01", 0, 0, 0},
    {PDLABELS_FILE, "01", 0, 0, 0},
    {LK_LAYOUT_FILE, "01", 0, 0, 0},
    {SWAPKEYS_FILE, "01", 0, 0, 0},
    {SEEKKEYS_FILE, "01", 0, 0, 0},
    {VOLTAP_FILE, "01", 0, 0, 0},
    {POCKET_FAV_FILE, "01", 0, 0, 0},
    {ALBUMS_FILE, "01", 0, 0, 0},
    {ALBUMS_COLS_FILE, "234", 0, 0, 0},
    {ALBUMS_SORT_FILE, "0123abcd", 0, 0, 0},
    {ARTISTS_SORT_FILE, "0a", 0, 0, 0},
    {GENRES_SORT_FILE, "0a", 0, 0, 0},
    {COMPOSERS_SORT_FILE, "0a", 0, 0, 0},
    {SONGS_SORT_FILE, "0a", 0, 0, 0},
    {FOLDERS_SORT_FILE, "012abc", 0, 0, 0},
    {PLAYLISTS_FILE, "01", 0, 0, 0},
    {PLAYLISTS_SORT_FILE, "0123abcd", 0, 0, 0},
    {RECENTADD_VIEW_FILE, "01", 0, 0, 0},
    {LANDSCAPE_FILE, "01", 0, 0, 0},
    {CFSTART_FILE, "012", 0, 0, 0},
    {CFBAR_FILE, "01", 0, 0, 0},
    {SHELF_FILE, "01", 0, 0, 0},
    {DAILY_SET_FILE, "01", 0, 0, 0},
    {TAPETHEME_FILE, "0123", 0, 0, 0},
    {VINYLREC_FILE, "01", 0, 0, 0},
    {VINYLTHEME_FILE, "01", 0, 0, 0},
    {LYRSIZE_FILE, "012", 0, 0, 0},
    {NPPOS_FILE, "012", 0, 0, 0},
    {NPSHRINK_FILE, "01", 0, 0, 0},
    /* Format 2: LED Light (docs/modules/display.md). Stock's lamp mode comes after the LED Light files, so its byte is set after them. */
    {TL_FILE, (const char *)0, TL_THEMES + 1, 0, 0},
    {TL_CUSTOM, "0123", 0, 0, 0},
    {TL_OPTIONS, (const char *)0, 8, 3, 0},
    {TL_VU_STYLE_FILE, (const char *)0, TL_VU_STYLES, 0, 0},
    {(const char *)0, "012", 0, 0, 0},
    /* Format 3: the Home sections' order and the Listening Stats card (Settings > Home Screen > Sections), Auto-Delete Played (Podcasts). */
    {SECTIONS_FILE, (const char *)0, sizeof backup_orders / sizeof backup_orders[0], 0, backup_orders},
    {LSHOME_FILE, "01", 0, 0, 0},
    {PCDEL_FILE, "01", 0, 0, 0},
    /* Format 4: the VU page's face, orientation and drag pointer (docs/modules/vu.md). */
    {VU_VIEW_FILE, VU_VIEW_CHOICES, 0, 0, 0},
    /* Format 5: the switches and one-character pickers of Library, Now Playing, Home, Keyboards, Podcasts, Battery, Playback, Scrobbling, Radio and Buttons. */
    {VOLKEYS_FILE, "01", 0, 0, 0},
    {IDLE_FILE, "012345", 0, 0, 0},
    {NPAWAKE_FILE, "01", 0, 0, 0},
    {MONTHS_FILE, "01", 0, 0, 0},
    {CONT_FILE, "01", 0, 0, 0},
    {KBEN_FILE, "01", 0, 0, 0},
    {KBFR_FILE, "01", 0, 0, 0},
    {KBZH_FILE, "01", 0, 0, 0},
    {PCSEARCH_FILE, "01", 0, 0, 0},
    {PCDIR_FILE, "01", 0, 0, 0},
    {BP_FILE, "01", 0, 0, 0},
    {NA_FILE, "01", 0, 0, 0},
    {STEREO_MONO_FILE, "01", 0, 0, 0},
    {STEREO_XFEED_FILE, "0123", 0, 0, 0},
    {XFADE_SET_FILE, "abcdefghijklABCDEFGHIJKL", 0, 0, 0},
    {XFADE_AUTO_FILE, "01", 0, 0, 0},
    {SCROBBLE_FILE, "01", 0, 0, 0},
    {SCROBBLE_AUTO_FILE, "01", 0, 0, 0},
    {SCROBBLE_SRV_FILE, "01", 0, 0, 0},
    {LISTENS_FILE, "01", 0, 0, 0},
    {RD_VIEW_FILE, "01", 0, 0, 0},
    {TAPWAKE_FILE, "01", 0, 0, 0},
    /* Format 7: Original Scrolling (Settings > Developer). */
    {SCROLLORIG_FILE, "01", 0, 0, 0},
    /* Format 8: Swipe Up for Home (Buttons & Power), the podcast shows' order (0..2 newest first or A-Z, a..c turned round). */
    {HOMESWIPE_FILE, "01", 0, 0, 0},
    {PCSORT_FILE, "012abc", 0, 0, 0},
};

#define BACKUP_COUNT (sizeof backup_settings / sizeof backup_settings[0])
#define BACKUP_HEAD (sizeof(BACKUP_MAGIC) - 1)
#define HEAD_AT(i) (BACKUP_HEAD + (i))

/* Format 5's and 6's text records, after the one-character ones: each a two-byte length (little-endian; BACKUP_TEXT_KEEP, BACKUP_TEXT_MISSING) and that many bytes of the file (at most its max). Each
 * file is checked with its own reader's rules when saved (a file that fails is not saved) and again when restored (a text that fails is left out); dir is the folder synced after it is put back. */
typedef struct {
    const char *path;
    int (*ok)(const char *path);
    unsigned max;
    const char *dir;
} backup_text_t;

/* The Home pins' two files (patch/pins.c), each by its own reader's rules. */
static int backup_pins_ok(const char *path) { return pins_file_ok(path, 0); }
static int backup_pins2_ok(const char *path) { return pins_file_ok(path, 1); }

static int backup_peq_ok(const char *path) {
    peq_state st;
    return peq_state_load_from(path, &st);
}

#define BACKUP_TEXT_MAX \
    2560u /* a settings text record's largest (an EQ record is 2256 bytes); a longer file is not saved */
#define BACKUP_TEXT_ROOM \
    PIN_FILE2_MAX /* the largest of any record (the second pins file): each record's room in a set */

/* Format 5's ten, then format 6's two (never reorder, only append). */
static const backup_text_t backup_texts[] = {
    {MENU_FILE, menu_file_ok, BACKUP_TEXT_MAX, SET_DIR},
    {PULLDOWN_FILE, pulldown_file_ok, BACKUP_TEXT_MAX, SET_DIR},
    {PCREGION_FILE, pcregion_file_ok, BACKUP_TEXT_MAX, SET_DIR},
    {AS_FILE, m1_split_file_ok, BACKUP_TEXT_MAX, SET_DIR},
    {GS_FILE, m1_split_file_ok, BACKUP_TEXT_MAX, SET_DIR},
    {PEQ_STATE, backup_peq_ok, BACKUP_TEXT_MAX,
     SET_DIR}, /* the playing EQ record, the three outputs' slots and whose the playing one is (docs/modules/peq.md "Per-output EQ") */
    {PEQ_STATE_DIR "/playback-eq-headphones", backup_peq_ok, BACKUP_TEXT_MAX, SET_DIR},
    {PEQ_STATE_DIR "/playback-eq-lineout", backup_peq_ok, BACKUP_TEXT_MAX, SET_DIR},
    {PEQ_STATE_DIR "/playback-eq-usb", backup_peq_ok, BACKUP_TEXT_MAX, SET_DIR},
    {PO_OUTPUT_FILE, peqout_file_ok, BACKUP_TEXT_MAX, SET_DIR},
    {PINS_FILE, backup_pins_ok, PIN_FILE_MAX, CARD_DIR},
    {PINS2_FILE, backup_pins2_ok, PIN_FILE2_MAX, CARD_DIR},
};
#define BACKUP_TEXTS (sizeof backup_texts / sizeof backup_texts[0])
#define BACKUP_TEXT_KEEP 0xffffu
#define BACKUP_TEXT_MISSING 0xfffeu
#define BACKUP_MAX \
    (BACKUP_HEAD + BACKUP_COUNT + (BACKUP_TEXTS - 2) * (2 + BACKUP_TEXT_MAX) + 2 * 2 + PIN_FILE_MAX + PIN_FILE2_MAX + 4)

/* A backup's contents: the one-character records and the text records. */
typedef struct {
    unsigned char v[BACKUP_COUNT];
    unsigned short len[BACKUP_TEXTS];
    unsigned char text[BACKUP_TEXTS][BACKUP_TEXT_ROOM];
} backup_set_t;

/* The formats read, their one-character record counts and their text record counts. Temporary: M1SB7 (1.29.0 to 1.30.0), M1SB6 (1.28.0), M1SB4 (1.27.0) and M1SB3 (1.19.0), read so the released backups still restore;
 * the records they predate stay as they are. */
static const struct {
    char magic[sizeof BACKUP_MAGIC];
    unsigned char count, texts;
} backup_formats[] = {{BACKUP_MAGIC, BACKUP_COUNT, BACKUP_TEXTS},
                      {"M1SB7", 65, BACKUP_TEXTS},
                      {"M1SB6", 64, BACKUP_TEXTS},
                      {"M1SB4", 42, 0},
                      {"M1SB3", 41, 0}};

static int backup_accepts(const backup_setting_t *setting, unsigned v) {
    const char *p = setting->choices;
    if (v == BACKUP_MISSING) return setting->path != (const char *)0;
    if (!p) return v < setting->max;
    for (; *p; ++p)
        if ((unsigned char)*p == v) return 1;
    return 0;
}

/* A present preference must contain one known choice and at most one newline. -1: unreadable or unknown. */
static int backup_choice(const backup_setting_t *setting) {
    char buf[16];
    int fd, n, k;
    unsigned v = 0;
    if (!setting->path) return '0' + disp_led();
    fd = open(setting->path, O_RDONLY, 0);
    if (fd < 0) return *__errno_location() == BACKUP_ENOENT ? (int)BACKUP_MISSING : -1;
    n = read(fd, buf, sizeof buf);
    if (close(fd) || n <= 0 || n == (int)sizeof buf) return -1;
    if (buf[n - 1] == '\n') --n;
    if (setting->choices) {
        if (n != 1) return -1;
        v = (unsigned char)buf[0];
    } else if (setting->texts) {
        if (setting->texts ==
            backup_orders) { /* the order of the five sections the table knows; the newer ones (patch/menu.c SC_CHARS past them: 'a', 'p', 'x') go back to their default places */
            for (k = v = 0; k < n; ++k)
                if (buf[k] == 'c' || buf[k] == 'd' || buf[k] == 'y' || buf[k] == 'r' || buf[k] == 'l')
                    buf[v++] = buf[k];
            n = (int)v;
        }
        for (v = 0; v < setting->max; ++v) {
            const char *t = setting->texts[v];
            for (k = 0; k < n && t[k] && t[k] == buf[k]; ++k) {
            }
            if (k == n && !t[n]) break;
        }
    } else if (setting->bits) {
        /* Temporary: the LED options record before VU Light had two digits; its missing third digit (VU Light) was on. */
        int legacy = n == (int)setting->bits - 1;
        if (n != (int)setting->bits && !legacy) return -1;
        for (k = 0; k < n; ++k) {
            if (buf[k] != '0' && buf[k] != '1') return -1;
            v = v * 2 + (unsigned)(buf[k] - '0');
        }
        if (legacy) v = v * 2 + 1;
    } else {
        if (n < 1 || n > 2) return -1;
        for (k = 0; k < n; ++k) {
            if ((unsigned)(buf[k] - '0') > 9) return -1;
            v = v * 10 + (unsigned)(buf[k] - '0');
        }
    }
    return v != BACKUP_MISSING && v != BACKUP_KEEP && backup_accepts(setting, v) ? (int)v : -1;
}

/* Text record i's file into b: its length, BACKUP_TEXT_MISSING when there is none, BACKUP_TEXT_KEEP when it cannot be read, is too long or fails its check. */
static unsigned backup_text_read(unsigned i, unsigned char *b) {
    int fd = open(backup_texts[i].path, O_RDONLY, 0), n, got = 0;
    unsigned max = backup_texts[i].max;
    if (fd < 0) return *__errno_location() == BACKUP_ENOENT ? BACKUP_TEXT_MISSING : BACKUP_TEXT_KEEP;
    while (got <= (int)max && (n = read(fd, b + got, max + 1 - (unsigned)got)) > 0) got += n;
    if (close(fd) || n < 0 || got <= 0 || got > (int)max || !backup_texts[i].ok(backup_texts[i].path))
        return BACKUP_TEXT_KEEP;
    return (unsigned)got;
}

/* Every record's current value; one that cannot be read is BACKUP_KEEP (a text one BACKUP_TEXT_KEEP). The number of such records. */
static unsigned backup_capture(backup_set_t *b) {
    unsigned i, skipped = 0;
    unsigned char *tmp = (unsigned char *)calloc(1, BACKUP_TEXT_ROOM + 1);
    for (i = 0; i < BACKUP_COUNT; ++i) {
        int choice = backup_choice(&backup_settings[i]);
        if (choice < 0) choice = (int)BACKUP_KEEP, ++skipped;
        b->v[i] = (unsigned char)choice;
    }
    for (i = 0; i < BACKUP_TEXTS; ++i) {
        unsigned n = tmp ? backup_text_read(i, tmp) : BACKUP_TEXT_KEEP;
        if (n == BACKUP_TEXT_KEEP) ++skipped;
        if (n <= backup_texts[i].max) memcpy(b->text[i], tmp, n);
        b->len[i] = (unsigned short)n;
    }
    free(tmp);
    return skipped;
}

static unsigned backup_sum(const unsigned char *buf, unsigned size) {
    unsigned h = 2166136261u, i;
    for (i = 0; i < size - 4; ++i) h = (h ^ buf[i]) * 16777619u;
    return h;
}

static int backup_store(const backup_set_t *b) {
    unsigned char *buf = (unsigned char *)calloc(1, BACKUP_MAX);
    unsigned i, sum, k = BACKUP_HEAD + BACKUP_COUNT;
    int r;
    if (!buf) return -1;
    memcpy(buf, BACKUP_MAGIC, BACKUP_HEAD);
    memcpy(buf + BACKUP_HEAD, b->v, BACKUP_COUNT);
    for (i = 0; i < BACKUP_TEXTS; ++i) {
        buf[k++] = (unsigned char)b->len[i], buf[k++] = (unsigned char)(b->len[i] >> 8);
        if (b->len[i] <= backup_texts[i].max) memcpy(buf + k, b->text[i], b->len[i]), k += b->len[i];
    }
    sum = backup_sum(buf, k + 4);
    for (i = 0; i < 4; ++i) buf[k + i] = (unsigned char)(sum >> (i * 8));
    r = m1_card_write(CARD_DIR, BACKUP_FILE, buf, k + 4, (const void *)0, 0);
    free(buf);
    return r;
}

static int backup_magic(const unsigned char *buf, const char *magic) {
    unsigned i;
    for (i = 0; i < BACKUP_HEAD; ++i)
        if (buf[i] != (unsigned char)magic[i]) return 0;
    return 1;
}

/* The format's `texts` text records from k on in the size bytes of buf (the sum excluded): 1 when they are all there and end the file. */
static int backup_texts_parse(const unsigned char *buf, unsigned k, unsigned size, backup_set_t *b, unsigned texts) {
    unsigned i, len;
    for (i = 0; i < texts; ++i) {
        if (k + 2 > size) return 0;
        len = buf[k] | (unsigned)buf[k + 1] << 8, k += 2;
        if (len != BACKUP_TEXT_KEEP && len != BACKUP_TEXT_MISSING) {
            if (len > backup_texts[i].max || len > size - k) return 0;
            memcpy(b->text[i], buf + k, len), k += len;
        }
        b->len[i] = (unsigned short)len;
    }
    return k == size;
}

/* 1 for a complete validated backup, 0 when absent, -1 when unreadable or invalid. An earlier format's backup leaves the later records
 * BACKUP_KEEP. */
static int backup_read(backup_set_t *b) {
    unsigned char *buf;
    unsigned i, sum, count, f;
    int fd, n = 0, r, ok = -1;
    if (!m1_card_mounted()) return -1;
    fd = open(BACKUP_FILE, O_RDONLY, 0);
    if (fd < 0) return *__errno_location() == BACKUP_ENOENT ? 0 : -1;
    if (!(buf = (unsigned char *)calloc(1, BACKUP_MAX + 1))) {
        close(fd);
        return -1;
    }
    while (n <= (int)BACKUP_MAX && (r = read(fd, buf + n, BACKUP_MAX + 1 - (unsigned)n)) > 0) n += r;
    if (close(fd) || n < (int)BACKUP_HEAD + 4 || n > (int)BACKUP_MAX) goto out;
    for (f = 0; f < sizeof backup_formats / sizeof backup_formats[0] && !backup_magic(buf, backup_formats[f].magic);
         ++f) {
    }
    if (f == sizeof backup_formats / sizeof backup_formats[0]) goto out;
    count = backup_formats[f].count;
    if (!backup_formats[f].texts ? n != (int)(BACKUP_HEAD + count + 4) : n < (int)(BACKUP_HEAD + count + 4)) goto out;
    sum = backup_sum(buf, (unsigned)n);
    for (i = 0; i < 4; ++i)
        if (buf[n - 4 + i] != (unsigned char)(sum >> (i * 8))) goto out;
    for (i = 0; i < count; ++i)
        if (buf[HEAD_AT(i)] != BACKUP_KEEP && !backup_accepts(&backup_settings[i], buf[HEAD_AT(i)])) goto out;
    for (i = 0; i < BACKUP_COUNT; ++i) b->v[i] = i < count ? buf[HEAD_AT(i)] : (unsigned char)BACKUP_KEEP;
    for (i = 0; i < BACKUP_TEXTS; ++i) b->len[i] = (unsigned short)BACKUP_TEXT_KEEP;
    if (backup_formats[f].texts &&
        !backup_texts_parse(buf, BACKUP_HEAD + count, (unsigned)n - 4, b, backup_formats[f].texts))
        goto out;
    ok = 1;
out:
    free(buf);
    return ok;
}

/* Text record i put back: removed (BACKUP_TEXT_MISSING), or written beside the file, checked there and renamed over it. 1 done, 2 left out (the text fails its check), 0 failed. */
static int backup_text_apply(unsigned i, unsigned len, const unsigned char *data) {
    const backup_text_t *t = &backup_texts[i];
    char tmp[80];
    if (len == BACKUP_TEXT_MISSING) {
        if (unlink(t->path)) return *__errno_location() == BACKUP_ENOENT;
        return m1_sync_dir(t->dir);
    }
    snprintf(tmp, sizeof tmp, "%s.bk", t->path);
    if (!m1_save(tmp, 0644, data, len)) return 0;
    if (!t->ok(tmp)) {
        unlink(tmp);
        return 2;
    }
    if (rename(tmp, t->path)) {
        unlink(tmp);
        return 0;
    }
    return m1_sync_dir(t->dir);
}

static int backup_text_same(const backup_set_t *a, const backup_set_t *b, unsigned i) {
    unsigned k;
    if (a->len[i] != b->len[i]) return 0;
    for (k = 0; a->len[i] <= backup_texts[i].max && k < a->len[i]; ++k)
        if (a->text[i][k] != b->text[i][k]) return 0;
    return 1;
}

static int backup_apply(unsigned i, unsigned v) {
    const backup_setting_t *setting = &backup_settings[i];
    char text[8];
    unsigned k;
    if (!setting->path) return disp_led_set((int)v - '0') == 0;
    if (v == BACKUP_MISSING) {
        if (unlink(setting->path)) return *__errno_location() == BACKUP_ENOENT;
        return m1_sync_dir(SET_DIR);
    }
    if (setting->choices) {
        text[0] = (char)v;
        text[1] = '\n';
        text[2] = 0;
    } else if (setting->texts)
        snprintf(text, sizeof text, "%s\n", setting->texts[v]);
    else if (setting->bits) {
        for (k = 0; k < setting->bits; ++k) text[k] = (char)('0' + ((v >> (setting->bits - 1 - k)) & 1));
        text[k] = '\n';
        text[k + 1] = 0;
    } else
        snprintf(text, sizeof text, "%u\n", v);
    return home_write_atomic(setting->path, text) == 0;
}

/* The three sets (the backup, its second read, the settings now): one heap block, about 220 KB. */
typedef struct {
    backup_set_t desired, verified, current;
} backup_sets_t;

static void backup_restore(void) {
    backup_sets_t *s = (backup_sets_t *)calloc(1, sizeof *s);
    backup_set_t *desired, *current;
    int i, t = 0, result, restored = 1;
    if (!s) {
        pod_toast(TR("Not enough memory"));
        return;
    }
    desired = &s->desired, current = &s->current;
    result = backup_read(desired);
    if (result <= 0) {
        pod_toast(TR(result == 0 ? "No settings backup on this card" : "Can't read the settings backup"));
        goto out;
    }
    if (!pod_confirm(TR("Restore saved interface settings? Restart to apply."))) goto out;
    if (backup_read(&s->verified) != 1) {
        pod_toast(TR("Can't read the settings backup"));
        goto out;
    }
    for (i = 0; i < (int)BACKUP_COUNT; ++i)
        if (desired->v[i] != s->verified.v[i]) break;
    for (t = 0; t < (int)BACKUP_TEXTS && i == (int)BACKUP_COUNT; ++t)
        if (!backup_text_same(desired, &s->verified, (unsigned)t)) i = -1;
    if (i != (int)BACKUP_COUNT) {
        pod_toast(TR("Settings backup changed. Try again."));
        goto out;
    }
    backup_capture(current); /* an unreadable current value is BACKUP_KEEP: the backup's value replaces it */
    for (i = 0; i < (int)BACKUP_COUNT; ++i)
        if (desired->v[i] != BACKUP_KEEP && current->v[i] != desired->v[i] && !backup_apply((unsigned)i, desired->v[i]))
            break;
    if (i == (int)BACKUP_COUNT) {
        for (t = 0; t < (int)BACKUP_TEXTS; ++t)
            if (desired->len[t] != BACKUP_TEXT_KEEP && !backup_text_same(desired, current, (unsigned)t) &&
                !backup_text_apply((unsigned)t, desired->len[t], desired->text[t]))
                break;
        if (t == (int)BACKUP_TEXTS) {
            pod_toast(TR("Settings restored. Restart to apply."));
            goto out;
        }
        /* A text failed: the texts before it go back as they were (an unreadable one cannot), then every one-character record. */
        for (; t >= 0; --t)
            if (desired->len[t] != BACKUP_TEXT_KEEP && current->len[t] != BACKUP_TEXT_KEEP &&
                !backup_text_same(desired, current, (unsigned)t) &&
                !backup_text_apply((unsigned)t, current->len[t], current->text[t]))
                restored = 0;
        i = (int)BACKUP_COUNT - 1;
    }
    /* The failed file can already have been replaced if only the directory sync failed. An unreadable value cannot be put back. */
    for (; i >= 0; --i)
        if (desired->v[i] != BACKUP_KEEP && current->v[i] != BACKUP_KEEP && current->v[i] != desired->v[i] &&
            backup_choice(&backup_settings[i]) != current->v[i] && !backup_apply((unsigned)i, current->v[i]))
            restored = 0;
    pod_toast(TR(restored ? "Restore failed. Previous settings kept." : "Restore incomplete. Try again."));
out:
    free(s);
}

void settings_backup_ask(int restore) {
    backup_set_t *values;
    unsigned skipped;
    int result;
    if (!m1_card_mounted()) {
        pod_toast(TR("Storage unavailable"));
        return;
    }
    if (restore) {
        backup_restore();
        return;
    }
    if (!pod_confirm(TR("Save interface settings to the card? This replaces an existing backup."))) return;
    if (!(values = (backup_set_t *)calloc(1, sizeof *values))) {
        pod_toast(TR("Not enough memory"));
        return;
    }
    skipped = backup_capture(values);
    result = backup_store(values);
    free(values);
    pod_toast(TR(result < 0   ? "Can't save the settings backup"
                 : result > 0 ? "Backup saved. Safely eject before removing card."
                 : skipped    ? "Backup saved. Some settings could not be read and were skipped."
                              : "Settings backup saved to the card"));
}
