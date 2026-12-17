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

#define BACKUP_FILE CARD_DIR "/settings-backup"
#define BACKUP_MAGIC "M1SB4"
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

/* Records in file order. Format 2 is format 1's records followed by the LED Light ones, format 3 format 2's followed by three Home and Podcasts ones, format 4 format 3's followed by the VU view;
 * never reorder, only append. */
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
};

#define BACKUP_COUNT (sizeof backup_settings / sizeof backup_settings[0])
#define BACKUP_HEAD (sizeof(BACKUP_MAGIC) - 1)
#define BACKUP_SIZE (BACKUP_HEAD + BACKUP_COUNT + 4)
#define HEAD_AT(i) (BACKUP_HEAD + (i))

/* The formats read, and their record counts. Temporary: M1SB3 (1.19.0), read so the last released backup still restores; the record it predates (the VU
 * view) stays as it is. */
static const struct {
    char magic[sizeof BACKUP_MAGIC];
    unsigned char count;
} backup_formats[] = {{BACKUP_MAGIC, BACKUP_COUNT}, {"M1SB3", 41}};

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
    char buf[7];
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

/* Every record's current value; one that cannot be read is BACKUP_KEEP. The number of such records. */
static unsigned backup_capture(unsigned char *values) {
    unsigned i, skipped = 0;
    for (i = 0; i < BACKUP_COUNT; ++i) {
        int choice = backup_choice(&backup_settings[i]);
        if (choice < 0) choice = (int)BACKUP_KEEP, ++skipped;
        values[i] = (unsigned char)choice;
    }
    return skipped;
}

static unsigned backup_sum(const unsigned char *buf, unsigned size) {
    unsigned h = 2166136261u, i;
    for (i = 0; i < size - 4; ++i) h = (h ^ buf[i]) * 16777619u;
    return h;
}

static int backup_store(const unsigned char *values) {
    unsigned char buf[BACKUP_SIZE];
    unsigned i, sum;
    memcpy(buf, BACKUP_MAGIC, BACKUP_HEAD);
    memcpy(buf + BACKUP_HEAD, values, BACKUP_COUNT);
    sum = backup_sum(buf, BACKUP_SIZE);
    for (i = 0; i < 4; ++i) buf[BACKUP_SIZE - 4 + i] = (unsigned char)(sum >> (i * 8));
    return m1_card_write(CARD_DIR, BACKUP_FILE, buf, sizeof buf, (const void *)0, 0);
}

static int backup_magic(const unsigned char *buf, const char *magic) {
    unsigned i;
    for (i = 0; i < BACKUP_HEAD; ++i)
        if (buf[i] != (unsigned char)magic[i]) return 0;
    return 1;
}

/* 1 for a complete validated backup, 0 when absent, -1 when unreadable or invalid. An earlier format's backup leaves the later records
 * BACKUP_KEEP. */
static int backup_read(unsigned char *values) {
    unsigned char buf[BACKUP_SIZE + 1];
    unsigned i, sum, size, count, f;
    int fd, n;
    if (!m1_card_mounted()) return -1;
    fd = open(BACKUP_FILE, O_RDONLY, 0);
    if (fd < 0) return *__errno_location() == BACKUP_ENOENT ? 0 : -1;
    n = read(fd, buf, sizeof buf);
    if (close(fd) || n < (int)BACKUP_HEAD) return -1;
    for (f = 0; f < sizeof backup_formats / sizeof backup_formats[0] && !backup_magic(buf, backup_formats[f].magic);
         ++f) {
    }
    if (f == sizeof backup_formats / sizeof backup_formats[0]) return -1;
    count = backup_formats[f].count, size = BACKUP_HEAD + count + 4;
    if (n != (int)size) return -1;
    sum = backup_sum(buf, size);
    for (i = 0; i < 4; ++i)
        if (buf[size - 4 + i] != (unsigned char)(sum >> (i * 8))) return -1;
    for (i = 0; i < count; ++i)
        if (buf[HEAD_AT(i)] != BACKUP_KEEP && !backup_accepts(&backup_settings[i], buf[HEAD_AT(i)])) return -1;
    for (i = 0; i < BACKUP_COUNT; ++i) values[i] = i < count ? buf[HEAD_AT(i)] : (unsigned char)BACKUP_KEEP;
    return 1;
}

static int backup_apply(unsigned i, unsigned v) {
    const backup_setting_t *setting = &backup_settings[i];
    char text[5];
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

static void backup_restore(void) {
    unsigned char desired[BACKUP_COUNT], current[BACKUP_COUNT], verified[BACKUP_COUNT];
    int i, result = backup_read(desired), restored = 1;
    if (result <= 0) {
        pod_toast(TR(result == 0 ? "No settings backup on this card" : "Cannot read settings backup"));
        return;
    }
    if (!pod_confirm(TR("Restore saved interface settings? Restart to apply."))) return;
    if (backup_read(verified) != 1) {
        pod_toast(TR("Cannot read settings backup"));
        return;
    }
    for (i = 0; i < (int)BACKUP_COUNT; ++i)
        if (desired[i] != verified[i]) {
            pod_toast(TR("Settings backup changed. Try again."));
            return;
        }
    backup_capture(current); /* an unreadable current value is BACKUP_KEEP: the backup's value replaces it */
    for (i = 0; i < (int)BACKUP_COUNT; ++i)
        if (desired[i] != BACKUP_KEEP && current[i] != desired[i] && !backup_apply((unsigned)i, desired[i])) break;
    if (i == (int)BACKUP_COUNT) {
        pod_toast(TR("Settings restored. Restart to apply."));
        return;
    }
    /* The failed file can already have been replaced if only the directory sync failed. An unreadable value cannot be put back. */
    for (; i >= 0; --i)
        if (desired[i] != BACKUP_KEEP && current[i] != BACKUP_KEEP && current[i] != desired[i] &&
            backup_choice(&backup_settings[i]) != current[i] && !backup_apply((unsigned)i, current[i]))
            restored = 0;
    pod_toast(TR(restored ? "Restore failed. Previous settings kept." : "Restore incomplete. Try again."));
}

void settings_backup_ask(int restore) {
    unsigned char values[BACKUP_COUNT];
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
    if (!pod_confirm(TR("Save interface settings to SD? This replaces an existing backup."))) return;
    skipped = backup_capture(values);
    result = backup_store(values);
    pod_toast(TR(result < 0   ? "Could not save settings backup"
                 : result > 0 ? "Backup saved. Safely eject before removing card."
                 : skipped    ? "Backup saved. Some settings could not be read and were skipped."
                              : "Settings backup saved to SD"));
}
