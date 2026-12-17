/* Saved views and contributors use local scan records and the normal queue. */
#include "offsets.inc"
#include "stock.h"
#include "common.h"
#include "covercache.h"
#include "entries.h"
#include "fnv.h"
#include "genresplit.h"
#include "home.h"
#include "i18n.h"
#include "keyboard.h"
#include "libsrc.h"
#include "libraryviews.h"
#include "podcasts.h"
#include "songops.h"

#define LV_SLOTS 7
#define LV_ROWS (LV_SLOTS + 1)
#define LV_FIELD 63
#define LV_MAGIC "M1V1\n"
#define LV_FILE CARD_DIR "/saved-views"
#define LV_MAX (LV_SLOTS * (2 * LV_FIELD + 12) + sizeof LV_MAGIC)
#define LV_PREFIX "/mnt/mmc/"
#define LV_PREFIX_N (sizeof LV_PREFIX - 1)
#define CR_TRACK CARD_DIR "/credits/tracks/"
#define CR_PERSON CARD_DIR "/credits/people/"
#define CR_TRACK_MAGIC "M1C1\n"
#define CR_PERSON_MAGIC "M1P1\n"
#define CR_PATH_MAX 384
#define CR_BYTES_MAX (256u * 1024)
#define CR_PATHS_MAX 4096
#define LV_RECENT_MAX 100

enum { VIEW_FILTER = 1, VIEW_CREDIT = 2 };
enum { LV_OPEN, LV_NAME, LV_GENRE, LV_DECADE, LV_FORMAT, LV_HISTORY, LV_SAVE, LV_DELETE };
enum { F_ANY, F_FLAC, F_WAV, F_DSD, F_M4A, F_AIFF, F_MP3, F_OTHER, F_COUNT };
enum { H_ANY, H_RECENT, H_NOT_RECENT, H_COUNT };

typedef struct {
    char name[LV_FIELD + 1], genre[LV_FIELD + 1];
    unsigned decade, format, history;
} lv_filter_t;

static struct {
    void *win, *sv, *title, *row[LV_ROWS], *label[LV_ROWS], *value[LV_ROWS], *gap[LV_ROWS - 1];
    lv_filter_t item[LV_SLOTS], draft;
    int editing, slot, entry_field;
} lv __attribute__((section(".scratch")));

/* Read only fixed SD files, with a size and terminator check before interpreting any text. */
static char *lv_read(const char *path, unsigned cap) {
    long size = cc_file_size(path);
    unsigned n = 0;
    char *data;
    if (size <= 0 || (unsigned long)size > cap) return (char *)0;
    data = m1_read_file(path, (unsigned)size + 1, &n);
    if (!data || n != (unsigned)size || data[n - 1] != '\n' || strlen(data) != n) {
        free(data);
        return (char *)0;
    }
    return data;
}

static char *lv_split(char **next, char delimiter) {
    char *p = *next, *end;
    if (!p || !(end = strchr(p, delimiter))) return (char *)0;
    *end = 0;
    *next = end + 1;
    return p;
}

static int lv_prefix(const char *text, const char *prefix) {
    while (*prefix)
        if (*text++ != *prefix++) return 0;
    return 1;
}

/* UTF-8 validation prevents malformed card strings from reaching the text renderer. */
static int lv_text_ok(const char *p, unsigned max) {
    const unsigned char *s = (const unsigned char *)p;
    unsigned i = 0;
    if (!p) return 0;
    while (s[i]) {
        unsigned c = s[i++], n, code;
        if (i > max || c < 32 || c == 127) return 0;
        if (c < 128) continue;
        if (c < 0xc2 || c > 0xf4) return 0;
        n = c < 0xe0 ? 1 : c < 0xf0 ? 2 : 3;
        code = c & (0x7fu >> (n + 1));
        for (unsigned k = 0; k < n; ++k) {
            unsigned b = s[i++];
            if (i > max || (b & 0xc0) != 0x80) return 0;
            code = code << 6 | (b & 63);
        }
        if ((n == 2 && code < 0x800) || (n == 3 && code < 0x10000) || (code >= 0xd800 && code <= 0xdfff) ||
            code > 0x10ffff)
            return 0;
    }
    return 1;
}

static int lv_decade(unsigned n) { return !n || (n >= 1900 && n <= 2090 && n % 10 == 0); }

static int lv_number(const char *s, unsigned *out) {
    unsigned n = 0;
    if (!s || !*s) return 0;
    do {
        if (*s < '0' || *s > '9' || n > 999) return 0;
        n = n * 10 + (unsigned)(*s - '0');
    } while (*++s);
    *out = n;
    return 1;
}

static int lv_parse(char *data, lv_filter_t out[LV_SLOTS]) {
    char *next = data, *line;
    unsigned n = 0;
    memset(out, 0, LV_SLOTS * sizeof *out);
    if (!lv_prefix(data, LV_MAGIC)) return 0;
    next += sizeof LV_MAGIC - 1;
    while (*next) {
        char *name, *genre, *decade, *format;
        lv_filter_t *f;
        if (n >= LV_SLOTS || !(line = lv_split(&next, '\n'))) return 0;
        f = out + n++;
        name = lv_split(&line, '\t');
        genre = lv_split(&line, '\t');
        decade = lv_split(&line, '\t');
        format = lv_split(&line, '\t');
        if (!lv_text_ok(name, LV_FIELD) || !*name || !lv_text_ok(genre, LV_FIELD) || !lv_number(decade, &f->decade) ||
            !lv_decade(f->decade) || !lv_number(format, &f->format) || f->format >= F_COUNT ||
            !lv_number(line, &f->history) || f->history >= H_COUNT)
            return 0;
        snprintf(f->name, sizeof f->name, "%s", name);
        snprintf(f->genre, sizeof f->genre, "%s", genre);
    }
    return 1;
}

static int lv_load(lv_filter_t out[LV_SLOTS]) {
    char *data;
    int ok;
    memset(out, 0, LV_SLOTS * sizeof *out);
    if (!m1_card_mounted()) return 0;
    if (access(LV_FILE, F_OK) != 0) return 1; /* no saved views yet */
    data = lv_read(LV_FILE, LV_MAX);
    if (!data) return 0;
    ok = lv_parse(data, out);
    free(data);
    return ok;
}

static int lv_store(const lv_filter_t items[LV_SLOTS]) {
    char data[LV_MAX + 1];
    unsigned i, n = sizeof LV_MAGIC - 1;
    memcpy(data, LV_MAGIC, n);
    for (i = 0; i < LV_SLOTS && items[i].name[0]; ++i) {
        const lv_filter_t *f = items + i;
        int len = snprintf(data + n, sizeof data - n, "%s\t%s\t%u\t%u\t%u\n", f->name, f->genre, f->decade, f->format,
                           f->history);
        if (len < 0 || (unsigned)len >= sizeof data - n) return 0;
        n += (unsigned)len;
    }
    return m1_card_write(CARD_DIR, LV_FILE, data, n, (const void *)0, 0) >= 0;
}

/* A track identity under this card's mount, never used to open a sidecar path directly. */
static const char *lv_relative(const char *path) {
    const char *rel;
    if (!path || !lv_prefix(path, LV_PREFIX)) return (const char *)0;
    rel = path + LV_PREFIX_N;
    if (!*rel || *rel == '/') return (const char *)0;
    return rel;
}

static const char *const cr_roles[] = {"Lyricist", "Producer", "Performer", "Engineer", "Arranger", "Conductor"};
#define CR_ROLES (sizeof cr_roles / sizeof *cr_roles)

const char *credits_role(unsigned role) { return role < CR_ROLES ? TR(cr_roles[role]) : ""; }

static unsigned cr_key(unsigned role, const char *name) { return m1_fnv((FNV_SEED ^ role) * FNV_PRIME, name); }

unsigned credits_read(const char *path, credit_link_t out[CREDIT_LINK_MAX]) {
    const char *rel = lv_relative(path);
    char key[sizeof CR_TRACK + 8], *data, *next, *p;
    unsigned n = 0;
    if (!rel || !lv_text_ok(rel, CR_PATH_MAX) || !so_card()) return 0;
    snprintf(key, sizeof key, CR_TRACK "%08x", m1_fnv(FNV_SEED, rel));
    data = lv_read(key, CR_PATH_MAX + CREDIT_LINK_MAX * (CREDIT_NAME_MAX + 3) + sizeof CR_TRACK_MAGIC);
    if (!data) return 0;
    next = data + sizeof CR_TRACK_MAGIC - 1;
    if (!lv_prefix(data, CR_TRACK_MAGIC) || !(p = lv_split(&next, '\n')) || strcmp(p, rel)) goto done;
    while (*next && n < CREDIT_LINK_MAX) {
        unsigned role;
        char *line = lv_split(&next, '\n'), *field = lv_split(&line, '\t');
        if (!lv_number(field, &role) || role >= CR_ROLES || !lv_text_ok(line, CREDIT_NAME_MAX) || !*line) continue;
        out[n].role = role;
        snprintf(out[n++].name, sizeof out[0].name, "%s", line);
    }
done:
    free(data);
    return n;
}

typedef struct {
    const char **path;
    char *data;
    unsigned n;
} cr_paths_t;

static void cr_free(cr_paths_t *p) {
    free(p->path);
    free(p->data);
}

/* Paths are byte-sorted by the desktop builder. The full relpath and person are checked, including on hash matches. */
static int cr_load(unsigned role, const char *name, cr_paths_t *p) {
    char key[sizeof CR_PERSON + 8], *next, *header, *field, *prev = (char *)0;
    unsigned actual;
    snprintf(key, sizeof key, CR_PERSON "%08x", cr_key(role, name));
    p->data = lv_read(key, CR_BYTES_MAX);
    if (!p->data || !lv_prefix(p->data, CR_PERSON_MAGIC)) return 0;
    next = p->data + sizeof CR_PERSON_MAGIC - 1;
    header = lv_split(&next, '\n');
    field = lv_split(&header, '\t');
    if (!lv_number(field, &actual) || actual != role || strcmp(header, name)) return 0;
    unsigned count = 0;
    for (const char *ch = next; *ch; ++ch)
        if (*ch == '\n' && ++count > CR_PATHS_MAX) return 0;
    if (!count) return 0;
    p->path = calloc(count, sizeof *p->path);
    if (!p->path) return 0;
    while (*next) {
        char *line = lv_split(&next, '\n');
        if (p->n == count || !lv_text_ok(line, CR_PATH_MAX) || !*line || (prev && strcmp(prev, line) >= 0)) return 0;
        p->path[p->n++] = prev = line;
    }
    return p->n != 0;
}

static int cr_has(const cr_paths_t *p, const char *rel) {
    unsigned lo = 0, hi = p->n;
    while (lo < hi) {
        unsigned mid = lo + (hi - lo) / 2;
        int cmp = strcmp(rel, p->path[mid]);
        if (!cmp) return 1;
        if (cmp < 0)
            hi = mid;
        else
            lo = mid + 1;
    }
    return 0;
}

static unsigned lv_format(const char *rel) {
    const char *ext = strrchr(rel, '.');
    if (!ext) return F_OTHER;
    if (!strcasecmp(ext, ".flac")) return F_FLAC;
    if (!strcasecmp(ext, ".wav")) return F_WAV;
    if (!strcasecmp(ext, ".dsf") || !strcasecmp(ext, ".dff") || !strcasecmp(ext, ".dsd")) return F_DSD;
    if (!strcasecmp(ext, ".m4a") || !strcasecmp(ext, ".alac")) return F_M4A;
    if (!strcasecmp(ext, ".aif") || !strcasecmp(ext, ".aiff") || !strcasecmp(ext, ".aifc")) return F_AIFF;
    if (!strcasecmp(ext, ".mp3")) return F_MP3;
    return F_OTHER;
}

/* Copy the stock recent identities before the library query reuses its deque. */
static unsigned lv_recent(unsigned key[LV_RECENT_MAX][2]) {
    void *list;
    unsigned i, n;
    if (loadLocalClassList(CLASS_RECENT) <= 0 || !(list = *(void **)PDEQ_SHOWLIST)) return 0;
    n = deque_size(list);
    if (n > LV_RECENT_MAX) n = LV_RECENT_MAX;
    for (i = 0; i < n; ++i) so_song_key(deque_at(list, i), key[i]);
    return n;
}

static int lv_seen(void *rec, unsigned key[LV_RECENT_MAX][2], unsigned n) {
    unsigned h[2], i;
    so_song_key(rec, h);
    for (i = 0; i < n; ++i)
        if (key[i][0] == h[0] && key[i][1] == h[1]) return 1;
    return 0;
}

static void *lv_query(const char *genre) {
    int count;
    if (!*genre) {
        count = loadLocalClassList(CLASS_ALL_SONGS);
    } else if (gs_setting()) {
        count = gs_fill(genre, 0);
    } else {
        /* The pinned stock query wrapper substitutes a quoted exact match. Never give the raw user text to stock's LIKE formatter. */
        const char *previous = pc_genre_exact;
        songs_genre_record("m1plus-saved-view", 0);
        pc_genre_exact = genre;
        count = loadLocalClassList(CLASS_GENRE_SONGS);
        pc_genre_exact = previous;
    }
    return count > 0 ? *(void **)PDEQ_SHOWLIST : (void *)0;
}

static void *lv_results(const lib_src_t *src, int which, void *scope) {
    char saved_ci[CLASSINFO_SIZE], saved_title[NAV_TITLE_SIZE];
    void *list, *out = (void *)0;
    unsigned history = 0, decade = 0, format = 0, nr = 0, i, n, key[LV_RECENT_MAX][2];
    const char *genre = "";
    cr_paths_t paths = {0};
    int kind;
    (void)src;
    if (which != LS_LOCAL_FILTER || !scope || !so_card()) return (void *)0;
    kind = I(scope, REC_TYPE);
    if (kind == VIEW_FILTER) {
        genre = cc_str(scope, REC_ALBUM);
        decade = (unsigned)I(scope, REC_YEAR);
        format = (unsigned)I(scope, REC_DISC);
        history = (unsigned)I(scope, REC_ID);
    } else if (kind != VIEW_CREDIT || !cr_load((unsigned)I(scope, REC_ID), cc_str(scope, REC_TITLE), &paths)) {
        cr_free(&paths);
        return (void *)0;
    }
    memcpy(saved_ci, (void *)CLASSINFO, sizeof saved_ci);
    memcpy(saved_title, (void *)NAV_TITLE, sizeof saved_title);
    if (history) nr = lv_recent(key);
    list = lv_query(genre);
    memcpy((void *)CLASSINFO, saved_ci, sizeof saved_ci);
    memcpy((void *)NAV_TITLE, saved_title, sizeof saved_title);
    if (!list) goto done;
    out = _create_deque("stSongInfo");
    if (!out) goto done;
    deque_init(out);
    n = deque_size(list);
    for (i = 0; i < n; ++i) {
        void *r = deque_at(list, i);
        const char *rel = lv_relative(cc_str(r, REC_PATH));
        unsigned year = (unsigned)I(r, REC_YEAR), before;
        if (!rel || (decade && (year < decade || year >= decade + 10)) || (format && lv_format(rel) != format) ||
            (paths.n && !cr_has(&paths, rel)) || (history && lv_seen(r, key, nr) != (history == H_RECENT)))
            continue;
        before = deque_size(out);
        _deque_push_back(out, r);
        if (deque_size(out) == before) {
            deque_destroy(out);
            out = (void *)0;
            break;
        }
    }
done:
    cr_free(&paths);
    return out;
}

static int lv_play(const lib_src_t *s, void *list, int at, int how, so_open_fn open, int cls) {
    (void)s;
    (void)cls;
    return so_play_own(list, at, how, open);
}

static int lv_cover(const lib_src_t *s, void *rec, unsigned key, char *path, unsigned cap) {
    return lib_stock.cover(s, rec, key, path, cap);
}

static unsigned lv_seconds(const lib_src_t *s, void *rec) { return lib_stock.seconds(s, rec); }

static void lv_row(const lib_src_t *s, void *rec, ls_row_t *out) { lib_stock.row(s, rec, out); }

static const lib_src_t lv_src = {.name = "local-filter",
                                 .list = lv_results,
                                 .play = lv_play,
                                 .cover = lv_cover,
                                 .seconds = lv_seconds,
                                 .row = lv_row};

int credits_open(const credit_link_t *credit) {
    unsigned row[REC_SIZE / sizeof(unsigned)] = {0};
    if (!credit || credit->role >= CR_ROLES || !lv_text_ok(credit->name, CREDIT_NAME_MAX) || !credit->name[0])
        return -1;
    I(row, REC_TYPE) = VIEW_CREDIT;
    I(row, REC_ID) = (int)credit->role;
    *(const char **)((char *)row + REC_TITLE) = credit->name;
    return songs_open_src_in(&lv_src, LS_LOCAL_FILTER, row, credit->name);
}

static int lv_open_results(const lv_filter_t *f) {
    unsigned row[REC_SIZE / sizeof(unsigned)] = {0};
    I(row, REC_TYPE) = VIEW_FILTER;
    I(row, REC_ID) = (int)f->history;
    I(row, REC_DISC) = (int)f->format;
    I(row, REC_YEAR) = (int)f->decade;
    *(const char **)((char *)row + REC_ALBUM) = f->genre;
    return songs_open_src_in(&lv_src, LS_LOCAL_FILTER, row, f->name[0] ? f->name : TR("Saved Views"));
}

static const char *const lv_formats[F_COUNT] = {"Any", "FLAC", "WAV", "DSD", "M4A", "AIFF", "MP3", "Other"};
static const char *const lv_histories[H_COUNT] = {"Any", "Recently Played", "Outside Recent List"};
static const char *const lv_labels[LV_ROWS] = {"View Songs", "Name",         "Genre",     "Decade",
                                               "Format",     "Play History", "Save View", "Delete View"};

static void lv_paint(void) {
    char decade[16];
    const char *value[LV_ROWS] = {""};
    unsigned i;
    if (lv.draft.decade) snprintf(decade, sizeof decade, "%us", lv.draft.decade);
    value[LV_NAME] = lv.draft.name;
    value[LV_GENRE] = lv.draft.genre[0] ? lv.draft.genre : TR("Any");
    value[LV_DECADE] = lv.draft.decade ? decade : TR("Any");
    value[LV_FORMAT] = TR(lv_formats[lv.draft.format]);
    value[LV_HISTORY] = TR(lv_histories[lv.draft.history]);
    widget_set_text_utf8(lv.title, TR(lv.editing ? "Edit Saved View" : "Saved Views"));
    for (i = 0; i < LV_ROWS; ++i) {
        int show = lv.editing ? (i != LV_DELETE || lv.slot >= 0) : (i == 0 || lv.item[i - 1].name[0]);
        const char *label = lv.editing ? TR(lv_labels[i]) : (i ? lv.item[i - 1].name : TR("New Saved View"));
        m1_show(lv.row[i], show);
        if (i && lv.gap[i - 1]) m1_show(lv.gap[i - 1], show);
        widget_set_text_utf8(lv.label[i], label);
        widget_set_text_utf8(lv.value[i], lv.editing && value[i] ? value[i] : "");
    }
    widget_set_need_relayout_children(lv.sv);
    widget_invalidate_force(lv.win, (void *)0);
}

static const char *lv_hint(int i) {
    if (i == LV_GENRE) return TR("Enter a genre, or * for any");
    if (i == LV_DECADE) return TR("Enter a decade (e.g. 1990), or * for any");
    return TR("Name this view");
}

static void lv_entered(const char *s) {
    int field = lv.entry_field;
    if (!lv.win || !lv.editing || !lv_text_ok(s, LV_FIELD)) return;
    if (field == LV_NAME)
        snprintf(lv.draft.name, sizeof lv.draft.name, "%s", s);
    else if (field == LV_GENRE)
        snprintf(lv.draft.genre, sizeof lv.draft.genre, "%s", !strcmp(s, "*") ? "" : s);
    else if (field == LV_DECADE) {
        unsigned n;
        if (!strcmp(s, "*"))
            n = 0;
        else if (!lv_number(s, &n) || !lv_decade(n)) {
            pod_toast(TR("Enter a decade such as 1990"));
            return;
        }
        lv.draft.decade = n;
    }
    lv_paint();
}

static void lv_input(int i) {
    char decade[8];
    const char *initial = i == LV_NAME ? lv.draft.name : i == LV_GENRE ? lv.draft.genre : "";
    if (i == LV_DECADE && lv.draft.decade) {
        snprintf(decade, sizeof decade, "%u", lv.draft.decade);
        initial = decade;
    }
    lv.entry_field = i;
    keyboard_open(TR(lv_labels[i]), lv_hint(i), initial, lv_entered, (kb_cancel_fn)0, KB_DONE);
}

static int lv_eq(const lv_filter_t *a, const lv_filter_t *b) {
    return !strcmp(a->name, b->name) && !strcmp(a->genre, b->genre) && a->decade == b->decade &&
           a->format == b->format && a->history == b->history;
}

static int lv_same(const lv_filter_t *a, const lv_filter_t *b) {
    for (unsigned i = 0; i < LV_SLOTS; ++i, ++a, ++b)
        if (!lv_eq(a, b)) return 0;
    return 1;
}

/* Delete View's Undo toast (patch/undotoast.c): the key is the view itself (its whole record: names are unique) and the slot it had. The commit reads the file again, takes out the record
 * equal to it wherever it is now (none: nothing to do) and writes the file; it touches no page state (it may run from the window's destroy). Undo puts the view back in its slot. */
typedef struct {
    lv_filter_t view;
    int slot;
} lv_del_t;

static int lv_del_commit(const void *key) {
    const lv_del_t *d = (const lv_del_t *)key;
    lv_filter_t items[LV_SLOTS];
    int i, j;
    if (!lv_load(items)) return 0;
    for (j = 0; j < LV_SLOTS && !(items[j].name[0] && lv_eq(&items[j], &d->view)); ++j) {
    }
    if (j == LV_SLOTS) return 1;
    for (i = j; i < LV_SLOTS - 1; ++i) items[i] = items[i + 1];
    memset(items + LV_SLOTS - 1, 0, sizeof *items);
    return lv_store(items);
}

static void lv_del_undo(const void *key) {
    const lv_del_t *d = (const lv_del_t *)key;
    int i, k = d->slot;
    if (!lv.win || lv.item[LV_SLOTS - 1].name[0]) return;
    for (i = 0; i < k && lv.item[i].name[0]; ++i) {
    }
    k = i; /* (no gap: at most after the last view) */
    for (i = LV_SLOTS - 1; i > k; --i) lv.item[i] = lv.item[i - 1];
    lv.item[k] = d->view;
    lv_paint();
}

static void lv_commit(int remove) {
    lv_filter_t items[LV_SLOTS];
    int i, k = lv.slot;
    if (!lv_load(items) || !lv_same(items, lv.item)) {
        pod_toast(TR("Saved views changed. Reopen the page."));
        return;
    }
    if (remove) {
        lv_del_t d;
        memset(&d, 0, sizeof d);
        if (k >= 0 && k < LV_SLOTS) d.view = lv.item[k], d.slot = k;
        if (d.view.name[0] && ut_offer(lv.win, d.view.name, lv_del_commit, lv_del_undo, &d, sizeof d)) {
            for (i = k; i < LV_SLOTS - 1; ++i)
                lv.item[i] = lv.item[i + 1]; /* (the file keeps it until the toast ends) */
            memset(lv.item + LV_SLOTS - 1, 0, sizeof *lv.item);
            lv.editing = 0;
            widget_set_prop_int(lv.sv, "yoffset", 0);
            lv_paint();
            return;
        }
        if (!pod_confirm(TR("Delete this saved view?"))) return;
        if (!lv_load(items) || !lv_same(items, lv.item)) {
            pod_toast(TR("Saved views changed. Reopen the page."));
            return;
        }
        for (i = k; i < LV_SLOTS - 1; ++i) items[i] = items[i + 1];
        memset(items + LV_SLOTS - 1, 0, sizeof *items);
    } else {
        if (!lv.draft.name[0]) {
            pod_toast(TR("Name this view"));
            return;
        }
        for (i = 0; i < LV_SLOTS && items[i].name[0]; ++i) {
            if (i == k || strcasecmp(items[i].name, lv.draft.name)) continue;
            pod_toast(TR("A view already has this name"));
            return;
        }
        if (k < 0) k = i;
        if (k == LV_SLOTS) {
            pod_toast(TR("Delete a saved view to make room"));
            return;
        }
        items[k] = lv.draft;
    }
    if (!lv_store(items)) {
        pod_toast(TR("Could not save views to SD card"));
        return;
    }
    memcpy(lv.item, items, sizeof items);
    lv.editing = 0;
    widget_set_prop_int(lv.sv, "yoffset", 0);
    lv_paint();
}

static int lv_on_row(void *ctx, void *e) {
    int i = (int)(long)ctx;
    (void)e;
    if (!lv.win || !m1_is_top(lv.win)) return RET_OK;
    ut_flush(); /* a deleted view waiting for its toast goes now: every edit reads and writes the file */
    if (!lv.editing) {
        lv.slot = i - 1;
        if (i && !lv.item[i - 1].name[0]) return RET_OK;
        if (i)
            lv.draft = lv.item[i - 1];
        else
            memset(&lv.draft, 0, sizeof lv.draft);
        lv.editing = 1;
        widget_set_prop_int(lv.sv, "yoffset", 0);
        lv_paint();
        return RET_OK;
    }
    switch (i) {
    case LV_OPEN:
        if (lv_open_results(&lv.draft) < 0) pod_toast(TR("Could not open song list"));
        break;
    case LV_NAME:
    case LV_GENRE:
    case LV_DECADE:
        lv_input(i);
        break;
    case LV_FORMAT:
        lv.draft.format = (lv.draft.format + 1) % F_COUNT;
        lv_paint();
        break;
    case LV_HISTORY:
        lv.draft.history = (lv.draft.history + 1) % H_COUNT;
        lv_paint();
        break;
    case LV_SAVE:
        lv_commit(0);
        break;
    case LV_DELETE:
        if (lv.slot >= 0) lv_commit(1);
        break;
    }
    return RET_OK;
}

static int lv_on_back(void *ctx, void *e) {
    if (!lv.editing) return m1_on_back(ctx, e);
    lv.editing = 0;
    widget_set_prop_int(lv.sv, "yoffset", 0);
    lv_paint();
    return RET_OK;
}

static int lv_on_destroy(void *ctx, void *e) {
    (void)e;
    if (lv.win == ctx) memset(&lv, 0, sizeof lv);
    return RET_OK;
}

int libraryviews_open(void) {
    unsigned i;
    if (lv.win) return 0;
    if (!lv_load(lv.item)) {
        pod_toast(TR("Could not read saved views from SD card"));
        return -1;
    }
    lv.win = window_open("m1plus_savedviews");
    m1_slide_in(lv.win); /* slides in from the right (patch/common.c) */
    if (!lv.win) return -1;
    if (!widget_on(lv.win, EVT_DESTROY, lv_on_destroy, lv.win)) {
        window_close(lv.win);
        memset(&lv, 0, sizeof lv);
        return -1;
    }
    lv.title = widget_lookup(lv.win, "label_title", 1);
    lv.sv = widget_lookup(lv.win, "pod_scrollview", 1);
    if (!lv.title || !lv.sv) goto bad;
    m1_bind(lv.win, "btn_return", lv_on_back, (void *)0);
    m1_bind(lv.win, "btn_backtoplayer", m1_on_player, (void *)0);
    for (i = 0; i < LV_ROWS; ++i) {
        char name[24];
        snprintf(name, sizeof name, "pod_row%u", i);
        lv.row[i] = m1_bind(lv.win, name, lv_on_row, (void *)(long)i);
        snprintf(name, sizeof name, "pod_label%u", i);
        lv.label[i] = widget_lookup(lv.win, name, 1);
        snprintf(name, sizeof name, "pod_value%u", i);
        lv.value[i] = widget_lookup(lv.win, name, 1);
        if (i) {
            snprintf(name, sizeof name, "pod_gap%u", i - 1);
            lv.gap[i - 1] = widget_lookup(lv.win, name, 1);
        }
        if (!lv.row[i] || !lv.label[i] || !lv.value[i]) goto bad;
    }
    lv_paint();
    return 0;
bad:
    window_close(lv.win);
    return -1;
}
