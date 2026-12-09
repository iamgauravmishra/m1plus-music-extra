/* M1+ Music All Presets page: a search field, Download from AutoEq and New Preset, then every preset file in one A-Z list (docs/modules/peq.md "All Presets page").
 *
 * Copyright (c) 2026 Xin. MIT licence (see LICENSE).
 *
 * Opened by the Equalizer page's All Presets row (patch/peq_ui.c, through peqlib_open and patch/m1plus.c open_page, which calls peqlib_opened). A cards page: the field (row 0), the card of
 * Download from AutoEq and New Preset (rows 1, 2), then PQ_ROWS slots, each a letter header (pod_sec<s>) and a 60 px row (row 3 + s): the name without .txt, a grey line ("Source · Kind" for a
 * file with an AutoEq stamp, patch/autoeq.c, "On card" for the rest), a check while it is the preset that plays, a divider and the chevron. The files are in name order with the names that start
 * with no letter A-Z first ("#"); a header shows where a letter starts, and the rows of a letter are one card (narrow pieces: the A-Z rail of patch/azlist.c has the column right of them).
 * A tap on a row's name plays the preset (peq_select: the same as a tap on the Equalizer page); a tap in its chevron zone (the card's last LB_OPEN_W px) opens its Preset page (patch/peqpage.c).
 * The field opens the keyboard (patch/keyboard.c); a query keeps the rows whose name holds it (any case), hides the Download / New Preset card and the rail, and its clear mark empties it.
 * New Preset opens its page (two rows: an empty preset, or a copy of the 10-Band EQ), then the name entry; the new file opens on its Preset page. Back in front the card is read again.
 */
#include "offsets.inc"
#include "stock.h"
#include "common.h"
#include "i18n.h"
#include "azlist.h"
#include "keyboard.h"
#include "peq.h"
#include "autoeq.h"
#include "peqpage.h"
#include "peqlib.h"
#include "tenband.h"
#include "home.h"

#define LB_FIRST 3 /* slot s is row LB_FIRST + s */
#define LB_ROWS (LB_FIRST + PQ_ROWS)
#define LB_PATH (sizeof(PEQ_DIR) + PEQ_NAME + 1)
#define LB_READ 270 /* the stamp's line: the index path is at most 200 bytes (patch/autoeq.c AE_PATH) */
#define LB_Q 96 /* the query's bytes */

static struct {
    void *win, *sv, *gap, *query, *ph, *clear, *none, *sec[PQ_ROWS], *sec_t[PQ_ROWS];
    void *row[LB_ROWS], *label[LB_ROWS], *sub[LB_ROWS], *hair[LB_ROWS], *check[LB_ROWS];
    char piece[LB_ROWS]; /* the card piece a row shows (peq_piece_set's cache) */
    char name[PQ_ROWS][PEQ_NAME]; /* the card's preset files, in the page's order */
    char file[PQ_ROWS][PEQ_NAME]; /* the file of each slot shown */
    int n; /* the slots shown */
    char q[LB_Q]; /* the query, "" for none */
    az_t az;
} lb __attribute__((section(".scratch")));

static int nw_kind __attribute__((
    section(".scratch"))); /* the New Preset page's choice the name entry is for: 0 empty, 1 the 10-Band EQ */
static void *nw_win __attribute__((section(".scratch"))); /* the New Preset page while it is open */

/* A file's AutoEq stamp: its first line is "# AutoEq: Source/Kind/Name" (patch/autoeq.c ae_stamp). Returns 1 with the grey line in sub
 * ("Source · Over-ear": the kind's word when the directory ends with one, else the source alone); 0 for a file of the user's. */
static int lb_stamp(const char *file, char *sub, unsigned size) {
    static const char *const word[3] = {"over-ear", "in-ear", "earbud"};
    static const char *const shown[3] = {"Over-ear", "In-ear", "Earbud"};
    static const unsigned kinds[3] = {8, 6, 6}; /* the words' lengths */
    char path[LB_PATH], buf[LB_READ + 1];
    const char *p;
    unsigned n, a, b, dn, o = 0, k;
    int fd, got, i;
    snprintf(path, sizeof path, "%s/%s", PEQ_DIR, file);
    fd = open(path, O_RDONLY, 0);
    if (fd < 0) return 0;
    got = read(fd, buf, LB_READ);
    close(fd);
    if (got < (int)sizeof(PEQ_STAMP) + 2) return 0;
    buf[got] = 0;
    for (i = 0; i < (int)sizeof(PEQ_STAMP_EDITED) - 1 && buf[i] == PEQ_STAMP_EDITED[i]; i++) {
    }
    if (i == (int)sizeof(PEQ_STAMP_EDITED) - 1)
        p = buf + i;
    else {
        for (i = 0; i < (int)sizeof(PEQ_STAMP) - 1 && buf[i] == PEQ_STAMP[i]; i++) {
        }
        if (i < (int)sizeof(PEQ_STAMP) - 1) return 0;
        p = buf + i;
    }
    for (n = 0; p[n] && p[n] != '\r' && p[n] != '\n'; ++n) {
    }
    for (a = 0; a < n && p[a] != '/'; ++a) {
    }
    for (b = a + 1; b < n && p[b] != '/'; ++b) {
    }
    if (a == 0 || b >= n || b == a + 1) return 0; /* "Source/Kind/Name" */
    dn = b - a - 1;
    for (i = 0; i < 3; i++) {
        unsigned kn = kinds[i], j;
        for (j = 0; j < kn && dn >= kn && p[b - kn + j] == word[i][j]; j++) {
        }
        if (dn >= kn && j == kn) break;
    }
    /* the stamp keeps the source percent-encoded (it is the file's identity); only the grey line shows it decoded, cut back to a whole character */
    o = m1_url_decode(sub, size, p, a);
    for (k = o; k > 0 && ((unsigned char)sub[k - 1] & 0xc0) == 0x80; k--) {
    }
    if (k > 0) {
        unsigned char lead = (unsigned char)sub[k - 1];
        unsigned need = lead >= 0xf0 ? 4 : lead >= 0xe0 ? 3 : lead >= 0xc0 ? 2 : 1;
        if (need > o - (k - 1)) o = k - 1;
    }
    if (i < 3) {
        const char *w = TR(shown[i]);
        for (k = 0; k < 4 && o + 1 < size; k++) sub[o++] = " \xc2\xb7 "[k];
        for (k = 0; w[k] && o + 1 < size; k++) sub[o++] = w[k];
    }
    sub[o] = 0;
    return 1;
}

/* Whether the shown name (without .txt) holds q, ASCII letters in any case. */
static int lb_match(const char *file, const char *q) {
    unsigned n = strlen(file), m = strlen(q), i, j;
    n = n > 4 ? n - 4 : n;
    for (i = 0; i + m <= n; ++i) {
        for (j = 0; j < m; ++j) {
            int a = (unsigned char)file[i + j], b = (unsigned char)q[j];
            if (a >= 'A' && a <= 'Z') a += 32;
            if (b >= 'A' && b <= 'Z') b += 32;
            if (a != b) break;
        }
        if (j == m) return 1;
    }
    return 0;
}

/* The page from the card and the query: the slots in order ("#" first, then A-Z, each by name), a header where the letter changes, the pieces of each letter's card, the checks; the field,
 * the top card, the note, the column's height (the model's: pod.py POD_LIB_*) and the rail's sections. */
static void lb_layout(void) {
    int n, i, k = 0, pass, s, vh, max, top;
    char sub[96], playing[PEQ_NAME];
    unsigned char rank[PQ_ROWS];
    peq_state st;
    char all[PQ_ROWS][PEQ_NAME];
    n = peq_list(all, PQ_ROWS, (int *)0);
    for (pass = 0; pass < 2; ++pass) /* the names that start with no letter first, as the rail's "#" */
        for (i = 0; i < n; ++i)
            if ((az_rank_of((unsigned char)all[i][0]) != 0) == pass) memcpy(lb.name[k++], all[i], PEQ_NAME);
    playing[0] = 0;
    if (peq_state_load(&st) && st.mode == PEQ_FILE) memcpy(playing, st.name, sizeof playing);
    memset(lb.file, 0, sizeof lb.file);
    for (i = 0, k = 0; i < n; ++i)
        if (!lb.q[0] || lb_match(lb.name[i], lb.q)) {
            memcpy(lb.file[k], lb.name[i], PEQ_NAME);
            rank[k++] = (unsigned char)az_rank_of((unsigned char)lb.name[i][0]);
        }
    lb.n = k;
    lb.az.nsec = 0;
    for (s = 0; s < PQ_ROWS; ++s) {
        int row = LB_FIRST + s, on = s < k, head, last, first;
        m1_show(lb.row[row], on);
        head = on && (s == 0 || rank[s] != rank[s - 1]);
        m1_show(lb.sec[s], head);
        if (!on) continue;
        if (head) {
            char t[2];
            t[0] = (char)(rank[s] ? 'A' + rank[s] - 1 : '#'), t[1] = 0;
            widget_set_text_utf8(lb.sec_t[s], t);
            if (lb.az.nsec < SG_MAX_SEC)
                lb.az.sec_start[lb.az.nsec] = (unsigned)s, lb.az.sec_letter[lb.az.nsec++] = (unsigned char)t[0];
        }
        {
            char shown[PEQ_NAME];
            peq_shown(shown, sizeof shown, lb.file[s]);
            widget_set_text_utf8(lb.label[row], shown);
        }
        if (!lb_stamp(lb.file[s], sub, sizeof sub)) snprintf(sub, sizeof sub, "%s", TR("On card"));
        widget_set_text_utf8(lb.sub[row], sub);
        first = head, last = s == k - 1 || rank[s + 1] != rank[s];
        peq_piece_set(lb.row[row], &lb.piece[row], first && last ? 0 : first ? 1 : last ? 3 : 2, 2);
        if (lb.hair[row]) widget_set_visible(lb.hair[row], !last, 0);
        widget_set_visible(lb.check[row], playing[0] && !strcmp(playing, lb.file[s]), 0);
    }
    for (i = 1; i < LB_FIRST; ++i) m1_show(lb.row[i], !lb.q[0]); /* Download from AutoEq, New Preset */
    if (lb.gap) m1_show(lb.gap, !lb.q[0]);
    widget_set_text_utf8(lb.query, lb.q);
    widget_set_visible(lb.ph, !lb.q[0], 0);
    widget_set_visible(lb.clear, lb.q[0] != 0, 0);
    m1_show(lb.none, lb.q[0] && !k);
    top = lb.q[0] ? POD_LIB_QTOP : POD_LIB_TOP;
    vh = top + lb.az.nsec * POD_LIB_HDR + k * POD_LIB_ROW + (lb.q[0] && !k ? POD_LIB_NONE : 0) + POD_LIB_END;
    widget_set_prop_int(lb.sv, "virtual_h", vh);
    max = vh - widget_get_prop_int(lb.sv, "h", 0);
    if (max < 0) max = 0;
    if (widget_get_prop_int(lb.sv, "yoffset", 0) > max) widget_set_prop_int(lb.sv, "yoffset", max);
    lb.az.top = top, lb.az.count = k, lb.az.content = vh;
    lb.az.norail = lb.q[0] || !azrail_setting(); /* a query is one short list: no rail */
    if (lb.az.rail) az_rail_fit(&lb.az, GRID_VIEW_H);
}

/* The keyboard's Search: the query (cut to the field), the list again from the top. Not static: the tests call it as the keyboard would. */
__attribute__((used, retain)) void peqlib_searched(const char *text) {
    unsigned n = strlen(text);
    if (!lb.win) return;
    if (n >= sizeof lb.q) n = sizeof lb.q - 1;
    while (n && ((unsigned char)text[n] & 0xc0) == 0x80) --n; /* (a cut on a character boundary) */
    memcpy(lb.q, text, n);
    lb.q[n] = 0;
    widget_set_prop_int(lb.sv, "yoffset", 0);
    lb_layout();
}

/* The x of a click inside widget w (-1 with no pointer event: a tap on the body). */
static int lb_x(void *w, void *e) {
    int pt[2];
    if (!e) return -1;
    pt[0] = I(e, PE_X), pt[1] = I(e, PE_Y);
    widget_to_local(w, pt);
    return pt[0];
}

/* The field: its clear mark (the right end, while there is a query) empties the query; elsewhere the keyboard opens with it. */
static int lb_on_field(void *ctx, void *e) {
    (void)ctx;
    if (!lb.win) return RET_OK;
    if (lb.q[0] && lb_x(lb.row[0], e) >= LB_CLEAR_X) {
        lb.q[0] = 0;
        lb_layout();
        return RET_OK;
    }
    keyboard_open(TR("All Presets"), TR("Search Presets"), lb.q, peqlib_searched, (kb_cancel_fn)0, 0);
    return RET_OK;
}

static int lb_on_download(void *ctx, void *e) {
    (void)ctx;
    (void)e;
    autoeq_open();
    return RET_OK;
}

static int lb_on_new(void *ctx, void *e) {
    (void)ctx;
    (void)e;
    pod_open_peqnew();
    return RET_OK;
}

/* A file's row: the chevron zone opens its Preset page (patch/peqpage.c: the file is parsed there first); the rest plays it (peq_select) and the checks follow. */
static int lb_on_file(void *ctx, void *e) {
    int s = (int)(long)ctx;
    if (s < 0 || s >= lb.n || !lb.file[s][0]) return RET_OK;
    if (lb_x(lb.row[LB_FIRST + s], e) >= LB_OPEN_X) {
        peqpage_show(lb.file[s]);
        return RET_OK;
    }
    if (peq_select(lb.file[s])) lb_layout();
    return RET_OK;
}

static int lb_on_rail(void *ctx, void *e) {
    (void)ctx;
    if (lb.win) az_rail_event(&lb.az, e);
    return RET_OK;
}

static int lb_on_rail_paint(void *ctx, void *e) {
    (void)ctx;
    if (lb.win) az_rail_paint(&lb.az, e);
    return RET_OK;
}

static int lb_on_fg(void *ctx, void *e) {
    (void)ctx;
    (void)e;
    if (lb.win) lb_layout();
    return RET_OK;
}

static int lb_on_destroy(void *ctx, void *e) {
    (void)e;
    if (ctx != lb.win) return RET_OK;
    az_rail_end(&lb.az);
    az_free(&lb.az);
    memset(&lb, 0, sizeof lb);
    return RET_OK;
}

int peqlib_open(void) { return pod_open_peqlib() == 0; }

/* The All Presets page is up (patch/m1plus.c open_page): find its rows, read the card, bind. A page that is not our asset is left as it is. */
void peqlib_opened(void *win) {
    int i;
    char name[24];
    memset(&lb, 0, sizeof lb);
    for (i = 0; i < LB_ROWS; i++) {
        snprintf(name, sizeof name, "pod_row%d", i);
        lb.row[i] = widget_lookup(win, name, 1);
        if (!lb.row[i]) goto bad;
        if (i >= LB_FIRST) {
            snprintf(name, sizeof name, "pod_label%d", i);
            lb.label[i] = widget_lookup(win, name, 1);
            snprintf(name, sizeof name, "pod_sub%d", i);
            lb.sub[i] = widget_lookup(win, name, 1);
            snprintf(name, sizeof name, "pod_check%d", i);
            lb.check[i] = widget_lookup(win, name, 1);
            snprintf(name, sizeof name, "pod_sec%d", i - LB_FIRST);
            lb.sec[i - LB_FIRST] = widget_lookup(win, name, 1);
            snprintf(name, sizeof name, "pod_sec%d_t", i - LB_FIRST);
            lb.sec_t[i - LB_FIRST] = widget_lookup(win, name, 1);
            if (!lb.label[i] || !lb.sub[i] || !lb.check[i] || !lb.sec[i - LB_FIRST] || !lb.sec_t[i - LB_FIRST])
                goto bad;
            lb.hair[i] = widget_lookup(lb.row[i], "pod_hair", 1); /* the asset's last slot has none */
        }
    }
    lb.sv = widget_lookup(win, "pod_scrollview", 1);
    lb.query = widget_lookup(win, "pod_label0", 1);
    lb.ph = widget_lookup(win, "pod_ph0", 1);
    lb.clear = widget_lookup(win, "pod_clear", 1);
    lb.none = widget_lookup(win, "pod_note0", 1);
    lb.gap = widget_lookup(win, "pod_gap0", 1);
    if (!lb.sv || !lb.query || !lb.ph || !lb.clear || !lb.none) goto bad;
    lb.az.win = win, lb.az.sv = lb.sv, lb.az.row = POD_LIB_ROW, lb.az.hdr_h = POD_LIB_HDR;
    if (az_bind(&lb.az, win)) {
        az_make_disc(&lb.az);
        az_bind_rail(&lb.az, lb_on_rail, lb_on_rail_paint);
    } else
        lb.az.rail = (void *)0; /* (no furniture: no rail) */
    lb.win = win;
    lb_layout();
    widget_on(lb.row[0], EVT_CLICK, lb_on_field, (void *)0);
    widget_on(lb.row[1], EVT_CLICK, lb_on_download, (void *)0);
    widget_on(lb.row[2], EVT_CLICK, lb_on_new, (void *)0);
    for (i = LB_FIRST; i < LB_ROWS; i++) widget_on(lb.row[i], EVT_CLICK, lb_on_file, (void *)(long)(i - LB_FIRST));
    widget_on(win, EVT_WINDOW_TO_FG, lb_on_fg, (void *)0);
    widget_on(win, EVT_DESTROY, lb_on_destroy, win);
    return;
bad: /* an asset that is not ours */
    memset(&lb, 0, sizeof lb);
}

/* ---------------------------------------------------------------------------
 * New Preset: its page (Empty Preset, Copy 10-Band EQ), then the name entry
 */
/* The name entry's Done: the new file (peq_save_new: the name cleaned, "Name already in use", "Preset limit reached"), an empty preset (one flat Peak band at 1 kHz, Q 1, no preamp) or
 * the 10-Band EQ's gains and preamp; then its Preset page in place of the New Preset page. Not static: the tests call it as the keyboard would. */
__attribute__((used, retain)) void peqnew_named(const char *text) {
    peq_preset p, back;
    char file[PEQ_NAME];
    memset(&p, 0, sizeof p);
    if (nw_kind) {
        peq_state s;
        peq_state_load(&s);
        peq_tenband(&p, s.gain, s.preamp);
    } else {
        p.count = 1;
        p.automatic = 2;
        p.bands[0].enabled = 1, p.bands[0].type = 0, p.bands[0].frequency = 1000, p.bands[0].gain = 0, p.bands[0].q = 1;
    }
    if (!peq_save_new(text, &p, file, &back)) return;
    if (nw_win && widget_is_window_opened(nw_win))
        window_close(
            nw_win); /* the New Preset page goes at once, unseen (under the keyboard as it closes): Back from the new preset returns to All Presets */
    nw_win = (void *)0;
    peqpage_show(file);
}

static int nw_on_row(void *ctx, void *e) {
    (void)e;
    nw_kind = (int)(long)ctx;
    keyboard_open(TR("New Preset"), "", TR("My Preset"), peqnew_named, (kb_cancel_fn)0, KB_DONE);
    return RET_OK;
}

static int nw_on_destroy(void *ctx, void *e) {
    (void)e;
    if (ctx == nw_win) nw_win = (void *)0;
    return RET_OK;
}

/* The New Preset page is up: its two rows. */
void peqnew_opened(void *win) {
    void *r0 = widget_lookup(win, "pod_row0", 1), *r1 = widget_lookup(win, "pod_row1", 1);
    if (!r0 || !r1) return;
    nw_win = win;
    widget_on(r0, EVT_CLICK, nw_on_row, (void *)0);
    widget_on(r1, EVT_CLICK, nw_on_row, (void *)1);
    widget_on(win, EVT_DESTROY, nw_on_destroy, win);
}
