/* Portable M1+ Music interface preferences. MIT licence (see LICENSE). */
#include "offsets.inc"
#include "stock.h"
#include "common.h"
#include "entries.h"
#include "home.h"
#include "i18n.h"
#include "ipod_theme.h"
#include "palette.h"

#define BACKUP_FILE CARD_DIR "/settings-backup"
#define BACKUP_MAGIC "M1SB1"
#define BACKUP_MISSING 255u
#define BACKUP_ENOENT 2

typedef struct {
    const char *path;
    const char *choices;
} backup_setting_t;

/* File format version 1 uses these records in order. NULL marks the numeric accent. */
static const backup_setting_t backup_settings[] = {
    {BG_FILE, "0123"},
    {ACCENT_FILE, (const char *)0},
    {IP_THEME_FILE, "01"},
    {AZRAIL_FILE, "01"},
    {AZHEAD_FILE, "01"},
    {PDLABELS_FILE, "01"},
    {LK_LAYOUT_FILE, "01"},
    {SWAPKEYS_FILE, "01"},
    {SEEKKEYS_FILE, "01"},
    {VOLTAP_FILE, "01"},
    {POCKET_FAV_FILE, "01"},
    {ALBUMS_FILE, "01"},
    {ALBUMS_COLS_FILE, "234"},
    {ALBUMS_SORT_FILE, "0123abcd"},
    {ARTISTS_SORT_FILE, "0a"},
    {GENRES_SORT_FILE, "0a"},
    {COMPOSERS_SORT_FILE, "0a"},
    {SONGS_SORT_FILE, "0a"},
    {FOLDERS_SORT_FILE, "012abc"},
    {PLAYLISTS_FILE, "01"},
    {PLAYLISTS_SORT_FILE, "0123abcd"},
    {RECENTADD_VIEW_FILE, "01"},
    {LANDSCAPE_FILE, "01"},
    {CFSTART_FILE, "012"},
    {CFBAR_FILE, "01"},
    {SHELF_FILE, "01"},
    {DAILY_SET_FILE, "01"},
    {TAPETHEME_FILE, "0123"},
    {VINYLREC_FILE, "01"},
    {VINYLTHEME_FILE, "01"},
    {LYRSIZE_FILE, "012"},
    {NPPOS_FILE, "012"},
    {NPSHRINK_FILE, "01"},
};

#define BACKUP_COUNT (sizeof backup_settings / sizeof backup_settings[0])
#define BACKUP_HEAD (sizeof(BACKUP_MAGIC) - 1)
#define BACKUP_SIZE (BACKUP_HEAD + BACKUP_COUNT + 4)

static int backup_accepts(const backup_setting_t *setting, unsigned v) {
    const char *p = setting->choices;
    if (v == BACKUP_MISSING) return 1;
    if (!p) return v < PAL_ACCENTS;
    for (; *p; ++p)
        if ((unsigned char)*p == v) return 1;
    return 0;
}

/* A present preference must contain one known choice and at most one newline. */
static int backup_choice(const backup_setting_t *setting) {
    char buf[5];
    int fd = open(setting->path, O_RDONLY, 0), n, k;
    unsigned v = 0;
    if (fd < 0) return *__errno_location() == BACKUP_ENOENT ? (int)BACKUP_MISSING : -1;
    n = read(fd, buf, sizeof buf);
    if (close(fd) || n <= 0 || n == (int)sizeof buf) return -1;
    if (buf[n - 1] == '\n') --n;
    if (setting->choices) {
        if (n != 1) return -1;
        v = (unsigned char)buf[0];
    } else {
        if (n < 1 || n > 2) return -1;
        for (k = 0; k < n; ++k) {
            if ((unsigned)(buf[k] - '0') > 9) return -1;
            v = v * 10 + (unsigned)(buf[k] - '0');
        }
    }
    return v != BACKUP_MISSING && backup_accepts(setting, v) ? (int)v : -1;
}

static int backup_capture(unsigned char *values) {
    unsigned i;
    for (i = 0; i < BACKUP_COUNT; ++i) {
        int choice = backup_choice(&backup_settings[i]);
        if (choice < 0) return 0;
        values[i] = (unsigned char)choice;
    }
    return 1;
}

static unsigned backup_sum(const unsigned char *buf) {
    unsigned h = 2166136261u, i;
    for (i = 0; i < BACKUP_SIZE - 4; ++i) h = (h ^ buf[i]) * 16777619u;
    return h;
}

static int backup_store(const unsigned char *values) {
    unsigned char buf[BACKUP_SIZE];
    unsigned i, sum;
    memcpy(buf, BACKUP_MAGIC, BACKUP_HEAD);
    memcpy(buf + BACKUP_HEAD, values, BACKUP_COUNT);
    sum = backup_sum(buf);
    for (i = 0; i < 4; ++i) buf[BACKUP_SIZE - 4 + i] = (unsigned char)(sum >> (i * 8));
    return m1_card_write(CARD_DIR, BACKUP_FILE, buf, sizeof buf, (const void *)0, 0);
}

/* 1 for a complete validated backup, 0 when absent, -1 when unreadable or invalid. */
static int backup_read(unsigned char *values) {
    unsigned char buf[BACKUP_SIZE + 1];
    unsigned i, sum;
    int fd, n;
    if (!m1_card_mounted()) return -1;
    fd = open(BACKUP_FILE, O_RDONLY, 0);
    if (fd < 0) return *__errno_location() == BACKUP_ENOENT ? 0 : -1;
    n = read(fd, buf, sizeof buf);
    if (close(fd) || n != (int)BACKUP_SIZE) return -1;
    for (i = 0; i < BACKUP_HEAD; ++i)
        if (buf[i] != BACKUP_MAGIC[i]) return -1;
    sum = backup_sum(buf);
    for (i = 0; i < 4; ++i)
        if (buf[BACKUP_SIZE - 4 + i] != (unsigned char)(sum >> (i * 8))) return -1;
    for (i = 0; i < BACKUP_COUNT; ++i)
        if (!backup_accepts(&backup_settings[i], buf[BACKUP_HEAD + i])) return -1;
    memcpy(values, buf + BACKUP_HEAD, BACKUP_COUNT);
    return 1;
}

static int backup_apply(unsigned i, unsigned v) {
    const backup_setting_t *setting = &backup_settings[i];
    char text[5];
    if (v == BACKUP_MISSING) {
        if (unlink(setting->path)) return *__errno_location() == BACKUP_ENOENT;
        return m1_sync_dir(SET_DIR);
    }
    if (setting->choices) {
        text[0] = (char)v;
        text[1] = '\n';
        text[2] = 0;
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
    if (!backup_capture(current)) {
        pod_toast(TR("Cannot read current settings"));
        return;
    }
    for (i = 0; i < (int)BACKUP_COUNT; ++i)
        if (current[i] != desired[i] && !backup_apply((unsigned)i, desired[i])) break;
    if (i == (int)BACKUP_COUNT) {
        pod_toast(TR("Settings restored. Restart to apply."));
        return;
    }
    /* The failed file can already have been replaced if only the directory sync failed. */
    for (; i >= 0; --i)
        if (current[i] != desired[i] && backup_choice(&backup_settings[i]) != current[i] &&
            !backup_apply((unsigned)i, current[i]))
            restored = 0;
    pod_toast(TR(restored ? "Restore failed. Previous settings kept." : "Restore incomplete. Try again."));
}

void settings_backup_ask(int restore) {
    unsigned char values[BACKUP_COUNT];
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
    if (!backup_capture(values)) {
        pod_toast(TR("Cannot read current settings"));
        return;
    }
    result = backup_store(values);
    pod_toast(TR(result < 0   ? "Could not save settings backup"
                 : result > 0 ? "Backup saved. Safely eject before removing card."
                              : "Settings backup saved to SD"));
}
