/* Small helpers every page of the payload shares (patch/common.h).
 *
 * Copyright (c) 2026 Xin. MIT licence (see LICENSE).
 */
#include "offsets.inc"
#include "stock.h"
#include "common.h"
#include "home.h"
#include "utf8.h"
#include "radio.h"
#include "shot.h"
#include "covercache.h"
#include "palette.h"
#include "entries.h"
#include "grid.h"

/* The library scan's folder walk (tools/pod.py SCAN_SITE, docs/modules/payload.md hook 5): stock skips a directory entry when strcmp(name, ".") is 0 (and then ".." and a list of
 * system folders); the call is replaced by `jal m1_scan_dir`, whose delay slot still loads a1 = ".". A hidden folder (a name starting with '.') counts as a match, so
 * /mnt/mmc/.m1plus/ (our cache, covers and downloads) never joins Songs and Albums; anything else is stock's strcmp. (q2-pod's ringnav_scan_dir.) */
__attribute__((noinline)) int m1_scan_dir(const char *name, const char *dot) {
    return name[0] == '.' ? 0 : strcmp(name, dot);
}

static int m1_lower(int c) { return c >= 'A' && c <= 'Z' ? c + 32 : c; }

/* An artist field's names (docs/modules/artists.md "Separators"). One pass over the field finds each separator the caller's mask allows; the parts are slices of the
 * caller's string (nothing is copied or allocated), trimmed, and a part that is empty or repeats an earlier one (ASCII case folded) is dropped. */
static const char *const m1_artist_exceptions[] = {
    "AC/DC",        "Simon & Garfunkel",      "Earth, Wind & Fire", "Crosby, Stills, Nash & Young",
    "Hall & Oates", "Florence + the Machine", "Tyler, the Creator", 0};

const char *const *m1_artist_split_exceptions(void) { return m1_artist_exceptions; }

/* The symbol separator at s: its length (0: none) and bit. ASCII and the full-width / CJK forms. */
static unsigned m1_split_symbol(const unsigned char *s, unsigned *bit) {
    switch (s[0]) {
    case ';':
        *bit = M1_SPLIT_SEMICOLON;
        return 1;
    case '/':
        *bit = M1_SPLIT_SLASH;
        return 1;
    case '&':
        *bit = M1_SPLIT_AMPERSAND;
        return 1;
    case ',':
        *bit = M1_SPLIT_COMMA;
        return 1;
    case '+':
        *bit = M1_SPLIT_PLUS;
        return 1;
    case 0xc3:
        if (s[1] != 0x97) return 0;
        *bit = M1_SPLIT_X; /* x with the multiplication sign */
        return 2;
    case 0xe3:
        if (s[1] != 0x80 || s[2] != 0x81) return 0;
        *bit = M1_SPLIT_COMMA; /* the ideographic comma */
        return 3;
    case 0xef:
        if (s[1] != 0xbc) return 0;
        switch (s[2]) {
        case 0x9b:
            *bit = M1_SPLIT_SEMICOLON;
            return 3;
        case 0x8f:
            *bit = M1_SPLIT_SLASH;
            return 3;
        case 0x86:
            *bit = M1_SPLIT_AMPERSAND;
            return 3;
        case 0x8c:
            *bit = M1_SPLIT_COMMA;
            return 3;
        case 0x8b:
            *bit = M1_SPLIT_PLUS;
            return 3;
        }
    }
    return 0;
}

/* word, bit, flags: 1 = a full stop may follow, 2 = ASCII case matters, 4 = also splits inside brackets (it opens the list there) */
static const struct {
    const char *w;
    unsigned char len, flags;
    unsigned short bit;
} m1_split_words[] = {{"featuring", 9, 5, M1_SPLIT_FEAT}, {"feat", 4, 5, M1_SPLIT_FEAT}, {"ft", 2, 5, M1_SPLIT_FEAT},
                      {"versus", 6, 5, M1_SPLIT_VS},      {"vs", 2, 5, M1_SPLIT_VS},     {"x", 1, 2, M1_SPLIT_X},
                      {"with", 4, 0, M1_SPLIT_WITH},      {"and", 3, 0, M1_SPLIT_AND}};

/* The word separator at field[i] (the caller checked the byte before it): its length with a full stop it takes, its bit, whether it splits inside brackets; 0 for none. */
static unsigned m1_split_word(const char *f, unsigned i, unsigned *bit, unsigned *inner) {
    unsigned w, k;
    for (w = 0; w < sizeof m1_split_words / sizeof *m1_split_words; ++w) {
        unsigned l = m1_split_words[w].len, fl = m1_split_words[w].flags;
        for (k = 0; k < l; ++k) {
            int c = (unsigned char)f[i + k];
            if (!(fl & 2)) c = m1_lower(c);
            if (c != (unsigned char)m1_split_words[w].w[k]) break;
        }
        if (k < l) continue;
        *bit = m1_split_words[w].bit;
        *inner = (fl & 4) != 0;
        if (f[i + l] == ' ') return l;
        if ((fl & 1) && f[i + l] == '.') return l + 1;
        return 0;
    }
    return 0;
}

static int m1_split_same(const char *a, const char *b, unsigned n) {
    unsigned i;
    for (i = 0; i < n; ++i)
        if (m1_lower((unsigned char)a[i]) != m1_lower((unsigned char)b[i])) return 0;
    return 1;
}

/* Whether byte i of field lies inside an occurrence of one of the exception names. */
static int m1_split_protected(const char *f, unsigned len, unsigned i, const char *const *ex) {
    for (; ex && *ex; ++ex) {
        unsigned el = (unsigned)strlen(*ex), j = i + 1 > el ? i + 1 - el : 0;
        for (; j <= i && j + el <= len; ++j)
            if (m1_split_same(f + j, *ex, el)) return 1;
    }
    return 0;
}

static int m1_split_open(char c) { return c == '(' || c == '['; }
static int m1_split_close(char c) { return c == ')' || c == ']'; }

/* Add f[a, b) as a name: trimmed of spaces and of the brackets the cut left unmatched (a trailing opener, a leading closer, a closer or opener the part does not balance), nothing when
 * it is then empty or repeats a name already in out[0, n). Returns 1 when added. */
static int m1_split_add(const char *f, unsigned a, unsigned b, m1_artist_span *out, unsigned n) {
    unsigned i;
    for (;;) {
        unsigned opens = 0, closes = 0;
        while (a < b && (f[a] == ' ' || f[a] == '\t')) ++a;
        while (b > a && (f[b - 1] == ' ' || f[b - 1] == '\t')) --b;
        if (a >= b) return 0;
        for (i = a; i < b; ++i) opens += m1_split_open(f[i]), closes += m1_split_close(f[i]);
        if (m1_split_open(f[b - 1]) || (closes > opens && m1_split_close(f[b - 1])))
            --b;
        else if (m1_split_close(f[a]) || (opens > closes && m1_split_open(f[a])))
            ++a;
        else
            break;
    }
    for (i = 0; i < n; ++i)
        if (out[i].n == b - a && m1_split_same(out[i].p, f + a, b - a)) return 0;
    out[n].p = f + a;
    out[n].n = b - a;
    return 1;
}

int m1_artist_split(const char *field, m1_artist_span *out, int max, const m1_split_opts *opts) {
    unsigned len, start = 0, i = 0, n = 0, depth = 0, seen = 0;
    unsigned mask = opts ? opts->mask : M1_SPLIT_DEFAULT;
    const char *const *ex = opts ? opts->except : 0;
    if (!field || !out || max <= 0) return 0;
    len = (unsigned)strlen(field);
    for (;;) {
        unsigned sl = 0, bit = 0, inner = 0;
        if (i < len) {
            char c = field[i];
            if (m1_split_open(c)) {
                if (depth < 31) seen &= ~(1u << ++depth);
            } else if (m1_split_close(c)) {
                if (depth) --depth;
            } else {
                /* (an exception only ever suppresses a separator, so it is looked for where one was found: a field with none costs no exception scan) */
                sl = m1_split_symbol((const unsigned char *)field + i, &bit);
                if (sl) {
                    if (!(mask & bit) || (depth && (bit == M1_SPLIT_X || !(seen >> depth & 1))) ||
                        m1_split_protected(field, len, i, ex))
                        sl = 0;
                } else if (i && (field[i - 1] == ' ' || m1_split_open(field[i - 1]))) {
                    sl = m1_split_word(field, i, &bit, &inner);
                    if (sl && (!(mask & bit) || (depth && !inner) || m1_split_protected(field, len, i, ex))) sl = 0;
                    if (sl && depth) seen |= 1u << depth;
                }
            }
        }
        if (i >= len || sl) {
            n += (unsigned)m1_split_add(field, start, i, out, n);
            if (i >= len || n >= (unsigned)max) break;
            start = i += sl;
        } else {
            ++i;
        }
    }
    return (int)n;
}

/* A widget's text as UTF-8 in buf (size bytes, never written past): stock widget_get_text_utf8 ignores its size for a wide text (tk_utf8_from_utf16 at 0x712990 overwrites
 * its out_size argument before reading it, counts the whole encoding and writes all of it), so a long lyric line or tag overran the caller's stack buffer. This reads the wide
 * text (widget_get_text) and encodes it here: a text that does not fit is cut at a character boundary, buf is always NUL terminated (size >= 1). Returns the length the whole
 * text needs (snprintf's), so the text fitted when the result is below size; -1 when the widget has no text (buf is then empty). A code point beyond U+10FFFF or a surrogate is U+FFFD. */
int m1_text_utf8(void *widget, char *buf, unsigned size) {
    const unsigned *t = widget ? widget_get_text(widget) : (const unsigned *)0;
    unsigned n = 0, w = 0, c, len, cut = 0;
    char e[4];
    if (!size) return -1;
    buf[0] = 0;
    if (!t) return -1;
    for (; (c = *t) != 0; ++t) {
        if (c > 0x10ffff || (c >= 0xd800 && c < 0xe000)) c = 0xfffd;
        len = m1_utf8_put(e, c);
        /* (room for the character and the NUL; once one does not fit, the rest only counts) */
        if (!cut && w + len < size) {
            unsigned k;
            for (k = 0; k < len; ++k) buf[w + k] = e[k];
            buf[w += len] = 0;
        } else {
            cut = 1;
        }
        n += len;
    }
    return (int)n;
}

/* The n bytes at in with each %XX (hex digits of either case) decoded to its byte, into out (size bytes, never written past, always NUL terminated; size >= 1). A '%' not followed
 * by two hex digits stays as it is. Stops when the next byte does not fit (a cut can split a UTF-8 character: the caller trims). Returns the length written. */
unsigned m1_url_decode(char *out, unsigned size, const char *in, unsigned n) {
    unsigned o = 0, i;
    if (!size) return 0;
    for (i = 0; i < n && o + 1 < size; ++i) {
        unsigned char c = (unsigned char)in[i];
        if (c == '%' && i + 2 < n) {
            int h = m1_hexval((unsigned char)in[i + 1]), l = m1_hexval((unsigned char)in[i + 2]);
            if (h >= 0 && l >= 0) c = (unsigned char)(h << 4 | l), i += 2;
        }
        out[o++] = (char)c;
    }
    out[o] = 0;
    return o;
}

int m1_screen_lit(void) { return *(volatile unsigned char *)BACKLIGHT_STATUS != 0; }

/* The canvas's alpha times a / 255 (a translucent layer over a page that is itself drawn translucent keeps both); the alpha it had is returned, to put back. */
unsigned m1_alpha_mul(void *canvas, unsigned a) {
    unsigned was = *((unsigned char *)canvas + CANVAS_ALPHA);
    canvas_set_global_alpha(canvas, (unsigned char)(was * a / 255));
    return was;
}

/* Whether the card is mounted: its mount point is another file system than the one it is in (an unmounted /mnt/mmc is a plain directory on the internal flash). */
int m1_card_mounted(void) {
    unsigned a[32], b[32];
    memset(a, 0, sizeof a);
    memset(b, 0, sizeof b);
    if (statfs(SHOT_CARD, a) || statfs(SHOT_PARENT, b)) return 0;
    return !(a[0] == b[0] && a[8] == b[8] &&
             a[9] == b[9]); /* f_type, f_fsid (MIPS o32 statfs words 0, 8, 9): the same, nothing mounted */
}

int m1_write_all(int fd, const void *data, unsigned n) {
    unsigned at = 0;
    while (at < n) {
        int w = write(fd, (const char *)data + at, n - at);
        if (w <= 0) return 0;
        at += (unsigned)w;
    }
    return 1;
}

int m1_commit(int fd, int ok, const char *tmp, const char *path) {
    ok = ok && fsync(fd) == 0;
    ok = close(fd) == 0 && ok;
    if (ok && rename(tmp, path) != 0) ok = 0;
    if (!ok) unlink(tmp);
    return ok;
}

int m1_save_as(const char *path, const char *tmp, unsigned mode, const void *data, unsigned n) {
    int fd = open(tmp, O_WRONLY | O_CREAT | O_TRUNC, mode);
    return fd >= 0 && m1_commit(fd, m1_write_all(fd, data, n), tmp, path);
}

int m1_save(const char *path, unsigned mode, const void *data, unsigned n) {
    char tmp[HOME_TMP_MAX];
    return home_tmp_path(tmp, path) == 0 && m1_save_as(path, tmp, mode, data, n);
}

int m1_sync_dir(const char *dir) {
    int d = open(dir, O_RDONLY, 0), ok;
    if (d < 0) return 0;
    ok = fsync(d) == 0;
    return close(d) == 0 && ok;
}

/* The one writer of the payload's card files: CARD_DIR then dir made (EEXIST is fine; a failure shows in the open), a then b (either may
 * be empty) into path + ".tmp", fsync, rename onto path, fsync of dir. 0 on success; 1 when path was replaced but the directory's fsync failed (the
 * new bytes are there, a power cut may lose the rename); -1, path untouched, on any earlier failure or while the card is not mounted. */
int m1_card_write(const char *dir, const char *path, const void *a, unsigned na, const void *b, unsigned nb) {
    char tmp[HOME_TMP_MAX];
    int fd;
    if (!m1_card_mounted()) return -1; /* never write to the internal flash under the mount point */
    if (home_tmp_path(tmp, path) != 0) return -1;
    mkdir(CARD_DIR, 0755);
    if (strcmp(dir, CARD_DIR)) mkdir(dir, 0755);
    fd = open(tmp, O_WRONLY | O_CREAT | O_TRUNC, 0644);
    if (fd < 0) return -1;
    if (!m1_commit(fd, m1_write_all(fd, a, na) && m1_write_all(fd, b, nb), tmp, path)) return -1;
    return m1_sync_dir(dir) ? 0 : 1;
}

unsigned m1_urlenc(char *out, unsigned cap, unsigned used, const char *s) {
    static const char hex[] = "0123456789ABCDEF";
    unsigned i;
    if (!s) return 0;
    for (i = 0; s[i]; ++i) {
        unsigned c = (unsigned char)s[i];
        if ((c >= 'a' && c <= 'z') || (c >= 'A' && c <= 'Z') || (c >= '0' && c <= '9') || c == '-' || c == '_' ||
            c == '.' || c == '~') {
            if (used + 1 >= cap) return 0;
            out[used++] = (char)c;
        } else {
            if (used + 3 >= cap) return 0;
            out[used++] = '%', out[used++] = hex[c >> 4], out[used++] = hex[c & 15];
        }
    }
    return used;
}

/* KB free for a non-root user on the file system of path (MIPS o32 statfs: f_bsize is word 1, f_bavail word 7); 0 when statfs fails. */
int m1_free_kb(const char *path, unsigned *kb) {
    unsigned fs[32];
    unsigned long long b;
    memset(fs, 0, sizeof fs);
    if (statfs(path, fs)) return 0;
    b = (unsigned long long)fs[7] * fs[1] >> 10;
    *kb = b > 0xffffffffull ? 0xffffffffu : (unsigned)b;
    return 1;
}

/* No window is sliding: a second animation would only take the window manager's one pending slot. */
static int m1_slide_free(void *wm) { return wm && !*(void **)((char *)wm + WM_ANIMATOR); }

/* One of our windows (its asset name starts m1plus_). */
static int m1_own(void *win) {
    static const char pre[] = "m1plus_";
    const char *nm = win ? *(const char **)((char *)win + WIDGET_NAME) : (const char *)0;
    unsigned i;
    if (!nm) return 0;
    for (i = 0; pre[i]; ++i)
        if (nm[i] != pre[i]) return 0;
    return 1;
}

int m1_slide_in(void *win) {
    if (!m1_own(win) || !m1_slide_free(window_manager()) || cg_opening())
        return 0; /* (a card grown into its page: the page is simply there, patch/cardgrow.c) */
    widget_set_prop_str(win, "open_anim_hint", pp_ready() ? M1_PUSH : M1_SLIDE);
    return 1;
}

int m1_sliding(void) { return !m1_slide_free(window_manager()); }

void m1_rise_in(void *win) {
    if (win && m1_slide_free(window_manager())) widget_set_prop_str(win, "open_anim_hint", M1_DROP);
}

/* The hint is set on the window that is closing (navigator_back's top main window, or the one given) and only then: a stock pop loop never meets it (they start from a tap, and the
 * window manager drops input while a window slides). */
static void m1_close_as(void *win, const char *anim) {
    void *wm = window_manager(), *top = win ? win : wm ? window_manager_get_top_main_window(wm) : (void *)0;
    unsigned n;
    int hint;
    ut_closing(top); /* a page closing: its Undo toast's delete happens now (patch/undotoast.c) */
    if (eb_closing(top)) anim = ""; /* it followed a Left-edge Back to the edge: no second slide (patch/edgeback.c) */
    hint = m1_own(top) && m1_slide_free(wm);
    if (hint) widget_set_prop_str(top, "close_anim_hint", anim);
    if (win)
        window_close(win);
    else
        navigator_back();
    if (!hint || !m1_slide_free(wm)) return; /* sliding out: the window goes with its hint */
    for (
        n = widget_count_children(wm);
        n--;) /* no slide started and the window is still there (it did not close): the hint goes, so no later close of it slides */
        if (widget_get_child(wm, n) == top) {
            widget_set_prop_str(top, "close_anim_hint", "");
            break;
        }
}

void m1_back(void) { m1_close_as((void *)0, pp_ready() ? M1_PUSH : M1_SLIDE); }
void m1_back_fade(void) { m1_close_as((void *)0, M1_FADE_WIN); }

int m1_fade_in(void *win) {
    if (!m1_own(win) || !m1_slide_free(window_manager())) return 0;
    widget_set_prop_str(win, "open_anim_hint", M1_FADE_WIN);
    return 1;
}
void m1_back_down(void) { m1_close_as((void *)0, M1_DROP); }
void m1_back_still(void) { m1_close_as((void *)0, ""); }
void m1_close_up(void *win) {
    if (win) m1_close_as(win, M1_PULL);
}

void m1_close_still(void *win) {
    if (win) m1_close_as(win, "");
}

void m1_pull_in(void *win) {
    if (m1_own(win) && m1_slide_free(window_manager())) widget_set_prop_str(win, "open_anim_hint", M1_PULL);
}
void m1_close_down(void *win) {
    if (win) m1_close_as(win, M1_DROP);
}

/* One tick later the hint is gone: a close that started took it into its animation, and a press that closed nothing leaves no hint behind. The timer goes with the window. */
static int m1_drop_tick(const void *timer) {
    widget_set_prop_str(*(void *const *)((const char *)timer + TIMER_CTX), "close_anim_hint", "");
    return RET_REMOVE;
}

void m1_drop_hint(void *win) {
    if (!win || eb_closing(win) || !m1_slide_free(window_manager()) || !widget_add_timer(win, m1_drop_tick, 0))
        return; /* (a page that followed a Left-edge Back to the edge closes with no slide: patch/edgeback.c) */
    widget_set_prop_str(win, "close_anim_hint", M1_DROP);
}

/* The cards' fades, by the clock: a card fading in rises M1_RISE_PX into place while its opacity eases from 0 to 255 over M1_FADE_IN_MS (cubic ease out); one fading out
 * (m1_card_out) is insensitive at once and eases from 255 to 0 over M1_FADE_OUT_MS, then is hidden. One widget timer a card (ticks of M1_FADE_MS); a slot keeps its start, its
 * direction and the y it rests at. A card hidden meanwhile (fading in) or shown again (fading out) ends its fade where it is, at full opacity and its own y. */
static struct {
    void *card;
    unsigned t0, timer;
    int dir, y,
        ylast; /* dir 1 in, -1 out; y the resting y; ylast the y the fade last set (another layout since: the rise stops) */
} m1_fades[M1_FADE_SLOTS] __attribute__((section(".scratch")));

/* A slot whose fade started over M1_FADE_STALE_MS ago is over: its card went with its window (the timer with it) before the fade could end. */
static int m1_fade_slot(void *card, int make) {
    int i, free_i = -1;
    unsigned now = time_now_ms();
    for (i = 0; i < M1_FADE_SLOTS; ++i)
        if (m1_fades[i].card && now - m1_fades[i].t0 > M1_FADE_STALE_MS) memset(&m1_fades[i], 0, sizeof m1_fades[i]);
    for (i = 0; i < M1_FADE_SLOTS; ++i) {
        if (m1_fades[i].card == card) return i;
        if (!m1_fades[i].card && free_i < 0) free_i = i;
    }
    if (!make || free_i < 0) return -1;
    m1_fades[free_i].card = card;
    return free_i;
}

/* 0..256 eased out (1 - (1 - t)^3) for dt of len ms */
static unsigned m1_ease_out(unsigned dt, unsigned len) {
    unsigned left;
    if (dt >= len) return 256;
    left = (len - dt) * 256 / len;
    return 256 - left * left / 256 * left / 256;
}

/* (dt before 0, a start stamped clock | 1 read in that same millisecond: the start) */
unsigned m1_ease(unsigned dt, unsigned len) { return m1_ease_out((int)dt < 0 ? 0 : dt, len); }

static void m1_fade_end(int i) {
    void *card = m1_fades[i].card;
    if (m1_fades[i].dir < 0 && !widget_get_prop_int(card, "sensitive", 1))
        widget_set_visible(card, 0, 0); /* (shown again meanwhile: it stays) */
    widget_set_opacity(card, 255);
    if (m1_fades[i].dir > 0 && m1_fades[i].ylast == widget_get_prop_int(card, "y", 0) &&
        m1_fades[i].ylast != m1_fades[i].y)
        widget_move(card, widget_get_prop_int(card, "x", 0), m1_fades[i].y);
    memset(&m1_fades[i], 0, sizeof m1_fades[i]);
}

static int m1_card_tick(const void *timer) {
    void *card = *(void *const *)((const char *)timer + TIMER_CTX);
    int i = m1_fade_slot(card, 0), y;
    unsigned dt, e;
    if (i < 0) return RET_REMOVE;
    dt = time_now_ms() - m1_fades[i].t0;
    if ((int)dt < 0) dt = 0;
    if (m1_fades[i].dir > 0) {
        if (!widget_get_visible(card) || dt >= M1_FADE_IN_MS) {
            m1_fade_end(i);
            return RET_REMOVE;
        }
        e = m1_ease_out(dt, M1_FADE_IN_MS);
        widget_set_opacity(card, e * 255 / 256);
        if (m1_fades[i].ylast == widget_get_prop_int(card, "y", 0)) { /* (a layout since moved it: no rise) */
            y = m1_fades[i].y + (int)((256 - e) * M1_RISE_PX / 256);
            if (y != m1_fades[i].ylast) widget_move(card, widget_get_prop_int(card, "x", 0), y), m1_fades[i].ylast = y;
        }
        return RET_REPEAT;
    }
    if (widget_get_prop_int(card, "sensitive", 1) ||
        dt >= M1_FADE_OUT_MS) { /* (shown again: m1_show made it sensitive) */
        m1_fade_end(i);
        return RET_REMOVE;
    }
    widget_set_opacity(card, (256 - m1_ease_out(dt, M1_FADE_OUT_MS)) * 255 / 256);
    return RET_REPEAT;
}

/* A faded card's destroy (ctx: the card): its slot is freed at once, so a new card made at the same address finds no dead fade. */
static int m1_card_gone(void *ctx, void *e) {
    int i;
    (void)e;
    for (i = 0; i < M1_FADE_SLOTS; ++i)
        if (m1_fades[i].card == ctx) memset(&m1_fades[i], 0, sizeof m1_fades[i]);
    return RET_OK;
}

static int m1_fade_start(void *card, int dir) {
    int i = m1_fade_slot(card, 1);
    if (i < 0) return 0;
    if (!widget_get_prop_int(card, "m1_fd_l", 0) && widget_on(card, EVT_DESTROY, m1_card_gone, card))
        widget_set_prop_int(card, "m1_fd_l", 1); /* one destroy listener a card, for its life */
    if (!m1_fades[i].timer) {
        m1_fades[i].timer = widget_add_timer(card, m1_card_tick, M1_FADE_MS);
        if (!m1_fades[i].timer) {
            memset(&m1_fades[i], 0, sizeof m1_fades[i]);
            return 0;
        }
        m1_fades[i].y = widget_get_prop_int(card, "y", 0);
    }
    m1_fades[i].dir = dir, m1_fades[i].t0 = time_now_ms();
    m1_fades[i].ylast = widget_get_prop_int(card, "y", 0);
    return 1;
}

static struct {
    void *win;
    unsigned cur, from, to, t0, timer;
} wc __attribute__((section(".scratch")));

static void wc_put(void *win, unsigned color) {
    unsigned v[4]; /* value_t: type at 0, the uint32 at 8 */
    memset(v, 0, sizeof v);
    value_set_uint32(v, color);
    widget_set_style(win, "normal:bg_color", v);
    widget_invalidate_force(win, (void *)0);
}

static int wc_tick(const void *timer) {
    void *win = *(void *const *)((const char *)timer + TIMER_CTX);
    unsigned dt, e;
    if (win != wc.win || !wc.timer) return RET_REMOVE;
    dt = time_now_ms() - wc.t0;
    e = (int)dt < 0 ? 256 : m1_ease(dt, M1_TINT_FADE_MS);
    wc.cur = e >= 256 ? wc.to : m1_mix(wc.from, wc.to, e * 255 / 256);
    wc_put(win, wc.cur);
    if (e < 256) return RET_REPEAT;
    wc.timer = 0;
    return RET_REMOVE;
}

void m1_win_color(void *win, unsigned color, unsigned t_open) {
    if (!win) return;
    if (wc.win != win)
        wc.win = win, wc.cur = 0xff000000u,
        wc.timer = 0; /* (a page starts black; another page's ease ended with it or goes on alone) */
    if (wc.timer && color == wc.to) return;
    if (!t_open || time_now_ms() - t_open < M1_TINT_LATE_MS || color == wc.cur ||
        color == 0xff000000u) { /* (black again: at once) */
        if (wc.timer) widget_remove_timer(win, wc.timer);
        wc.timer = 0, wc.cur = wc.to = color;
        wc_put(win, color);
        return;
    }
    wc.from = wc.cur, wc.to = color, wc.t0 = time_now_ms();
    if (!wc.timer) wc.timer = widget_add_timer(win, wc_tick, M1_FADE_MS);
    if (!wc.timer) wc.cur = color, wc_put(win, color);
}

void m1_card_in(void *card) {
    if (!card) return;
    widget_set_opacity(card, 0);
    if (!m1_fade_start(card, 1)) widget_set_opacity(card, 255); /* no timer: shown at once, as before */
}

void m1_card_out(void *card) {
    if (!card) return;
    if (!widget_get_visible(card)) {
        m1_show(card, 0);
        return;
    }
    widget_set_sensitive(card, 0); /* (taps go through to nothing at once) */
    if (!m1_fade_start(card, -1)) m1_show(card, 0); /* no timer: hidden at once, as before */
}

/* m1_soft's fade: the start (t0 | 1, 0 none), the direction and the opacity it started from are props of the widget. */
static int m1_soft_tick(const void *timer) {
    void *w = *(void *const *)((const char *)timer + TIMER_CTX);
    unsigned t0 = (unsigned)widget_get_prop_int(w, "m1_sf_t", 0), from = (unsigned)widget_get_prop_int(w, "m1_sf_f", 0),
             dt, len, e;
    int dir = widget_get_prop_int(w, "m1_sf_d", 1);
    if (!t0) return RET_REMOVE;
    len = dir > 0 ? M1_SOFT_IN_MS : M1_SOFT_OUT_MS;
    dt = time_now_ms() - t0;
    if ((int)dt < 0) dt = 0;
    if (dt >= len) {
        if (dir < 0) widget_set_visible(w, 0, 0);
        widget_set_opacity(w, 255);
        widget_set_prop_int(w, "m1_sf_t", 0);
        return RET_REMOVE;
    }
    e = m1_ease_out(dt, len);
    widget_set_opacity(w, dir > 0 ? from + (255 - from) * e / 256 : from * (256 - e) / 256);
    return RET_REPEAT;
}

void m1_soft(void *w, int on) {
    int vis, fading, dir;
    unsigned from;
    if (!w) return;
    vis = widget_get_visible(w);
    fading = widget_get_prop_int(w, "m1_sf_t", 0) != 0;
    dir = widget_get_prop_int(w, "m1_sf_d", 1);
    if (on ? vis && (!fading || dir > 0) : !vis || (fading && dir < 0)) return; /* (already there, or on its way) */
    from = vis ? (unsigned)widget_get_prop_int(w, "opacity", 255) & 255 : 0;
    if (!vis) widget_set_opacity(w, 0), widget_set_visible(w, 1, 0);
    widget_set_prop_int(w, "m1_sf_f", (int)from);
    widget_set_prop_int(w, "m1_sf_d", on ? 1 : -1);
    widget_set_prop_int(w, "m1_sf_t", (int)(time_now_ms() | 1));
    if (!fading && !widget_add_timer(w, m1_soft_tick, M1_FADE_MS)) { /* no timer: at once */
        widget_set_prop_int(w, "m1_sf_t", 0);
        widget_set_opacity(w, 255);
        widget_set_visible(w, on, 0);
    }
}

void m1_soft_renew(void *w) { m1_soft_from(w, 0); }

void m1_soft_from(void *w, unsigned from) {
    int fading;
    if (!w || !widget_get_visible(w)) return;
    fading = widget_get_prop_int(w, "m1_sf_t", 0) != 0;
    widget_set_opacity(w, from & 255);
    widget_set_prop_int(w, "m1_sf_f", (int)(from & 255));
    widget_set_prop_int(w, "m1_sf_d", 1);
    widget_set_prop_int(w, "m1_sf_t", (int)(time_now_ms() | 1));
    if (!fading && !widget_add_timer(w, m1_soft_tick, M1_FADE_MS)) { /* no timer: as it is */
        widget_set_prop_int(w, "m1_sf_t", 0);
        widget_set_opacity(w, 255);
    }
}

/* m1_glide_w: a progress fill growing to its new width eases there over M1_GLIDE_MS (one widget timer on the fill, its from / to / height / start in props); one that shrinks (a new
 * job), a hidden one or a dark screen is set at once, and so is everything when no timer is had. */
static int m1_glide_tick(const void *timer) {
    void *w = *(void *const *)((const char *)timer + TIMER_CTX);
    unsigned t0 = (unsigned)widget_get_prop_int(w, "m1_gl_t", 0), dt;
    int from = widget_get_prop_int(w, "m1_gl_f", 0), to = widget_get_prop_int(w, "m1_gl_to", 0),
        h = widget_get_prop_int(w, "m1_gl_h", 0);
    if (!t0) return RET_REMOVE;
    dt = time_now_ms() - t0;
    if ((int)dt < 0) dt = 0;
    if (dt >= M1_GLIDE_MS) {
        widget_set_prop_int(w, "m1_gl_t", 0);
        widget_resize(w, to, h);
        widget_invalidate_force(w, (void *)0);
        return RET_REMOVE;
    }
    widget_resize(w, from + (to - from) * (int)m1_ease_out(dt, M1_GLIDE_MS) / 256, h);
    widget_invalidate_force(w, (void *)0);
    return RET_REPEAT;
}

void m1_glide_w(void *w, int to, int h) {
    int cur, running;
    if (!w) return;
    cur = *(int *)((char *)w + W_W);
    running = widget_get_prop_int(w, "m1_gl_t", 0) != 0;
    if (to <= cur || !widget_get_visible(w) || !m1_screen_lit()) {
        widget_set_prop_int(w, "m1_gl_t", 0); /* (a running glide ends at its next tick) */
        widget_resize(w, to, h);
        return;
    }
    widget_set_prop_int(w, "m1_gl_f", cur);
    widget_set_prop_int(w, "m1_gl_to", to);
    widget_set_prop_int(w, "m1_gl_h", h);
    widget_set_prop_int(w, "m1_gl_t", (int)(time_now_ms() | 1));
    if (!running && !widget_add_timer(w, m1_glide_tick, M1_FADE_MS)) { /* no timer: at once */
        widget_set_prop_int(w, "m1_gl_t", 0);
        widget_resize(w, to, h);
    }
}

/* m1_switch: a settings switch's image (sset_on / sset_off), set at once as before. On a tap that flips it, the switch's own EVT_AFTER_PAINT draws an in-between frame over the
 * new image for M1_SW_MS: the knob slides between its ends and the track and knob colours move from one image's to the other's, both eased out. A frame is made from the two images
 * as they are decoded (tinted by the accent, or not under Neutral): the pill's alpha, the knob's cover at its off end, and each image's track and knob colours, so the look follows
 * whatever the palette made of them. The widget's props hold the state it shows (m1_sw: 1 off, 2 on, 0 not known), the glide's start (m1_sw_t: t0 | 1, 0 none), the position it
 * started from (m1_sw_f, 0 off .. 256 on) and whether the paint handler is on (m1_sw_h); its one widget timer and the handler go with it. No glide (instant, a running one ended)
 * when it is not a tap, the state was not known, the screen is dark, the kill switch is there, the images do not decode as expected, or no timer is had. */
static struct {
    unsigned char a[M1_SW_H][M1_SW_W]; /* the pill's alpha */
    unsigned char k[M1_SW_H][M1_SW_W]; /* the knob's cover at its off end, 0 .. 255 */
    unsigned c[4]; /* r | g << 8 | b << 16: off track, off knob, on track, on knob */
    int cross; /* the knob is lighter than its track in one image and darker in the other (Neutral): a mix would lose it against the track part way */
    void *frame; /* the in-between frame, M1_SW_W x M1_SW_H RGBA8888 (kept for the next glide) */
} m1_sw __attribute__((section(".scratch")));

static unsigned m1_sw_px(const unsigned *p, int x, int y) { return p[y * M1_SW_W + x] & 0xffffff; }
static int m1_sw_sum(unsigned c) { return (int)((c & 255) + (c >> 8 & 255) + (c >> 16 & 255)); }

/* The layers from the two images as decoded now; 0 when they cannot be had or the off knob cannot be told from its track. */
static int m1_sw_layers(void *w) {
    void *b[2];
    const unsigned *p[2] = {(const unsigned *)0, (const unsigned *)0};
    int i, x, y, ok = 0, d;
    b[0] = m1_asset_rgba(w, "sset_off", M1_SW_W, M1_SW_H, 0);
    b[1] = b[0] ? m1_asset_rgba(w, "sset_on", M1_SW_W, M1_SW_H, 0) : (void *)0;
    for (i = 0; i < 2; ++i)
        if (b[i]) p[i] = (const unsigned *)bitmap_lock_buffer_for_read(b[i]);
    if (p[0] && p[1]) {
        int off_knob = M1_SW_PILL_X + M1_SW_INSET + M1_SW_KNOB / 2, on_knob = off_knob + M1_SW_TRAVEL;
        m1_sw.c[0] = m1_sw_px(p[0], on_knob, M1_SW_MID), m1_sw.c[1] = m1_sw_px(p[0], off_knob, M1_SW_MID);
        m1_sw.c[2] = m1_sw_px(p[1], off_knob, M1_SW_MID), m1_sw.c[3] = m1_sw_px(p[1], on_knob, M1_SW_MID);
        d = m1_sw_sum(m1_sw.c[1]) - m1_sw_sum(m1_sw.c[0]);
        m1_sw.cross = (d > 0) != (m1_sw_sum(m1_sw.c[3]) > m1_sw_sum(m1_sw.c[2]));
        if (d > 24 || d < -24) {
            for (y = 0; y < M1_SW_H; ++y)
                for (x = 0; x < M1_SW_W; ++x) {
                    unsigned v = p[0][y * M1_SW_W + x];
                    int k = 0;
                    m1_sw.a[y][x] = (unsigned char)(p[1][y * M1_SW_W + x] >> 24);
                    if (v >> 24 == 255) k = (m1_sw_sum(v & 0xffffff) - m1_sw_sum(m1_sw.c[0])) * 255 / d;
                    m1_sw.k[y][x] = (unsigned char)(k < 0 ? 0 : k > 255 ? 255 : k);
                }
            ok = 1;
        }
    }
    for (i = 0; i < 2; ++i)
        if (b[i]) {
            if (p[i]) bitmap_unlock_buffer(b[i]);
            bitmap_destroy(b[i]);
        }
    if (ok && !m1_sw.frame) m1_sw.frame = bitmap_create_ex(M1_SW_W, M1_SW_H, M1_SW_W * 4, BITMAP_RGBA8888);
    return ok && m1_sw.frame && bitmap_get_line_length(m1_sw.frame) == M1_SW_W * 4;
}

static unsigned m1_sw_mix(unsigned a, unsigned b, int t) { /* t 0 .. 256 from a to b, per channel */
    unsigned out = 0, s;
    for (s = 0; s < 24; s += 8) {
        int ca = (int)(a >> s & 255), cb = (int)(b >> s & 255);
        out |= (unsigned)(ca + (cb - ca) * t / 256) << s;
    }
    return out;
}

/* The glide's position now (0 off .. 256 on), -1 when none runs. */
static int m1_sw_pos(void *w) {
    unsigned t0 = (unsigned)widget_get_prop_int(w, "m1_sw_t", 0), dt;
    int from = widget_get_prop_int(w, "m1_sw_f", 0), to = widget_get_prop_int(w, "m1_sw", 0) == 2 ? 256 : 0;
    if (!t0) return -1;
    dt = time_now_ms() - t0;
    if ((int)dt < 0) dt = 0;
    if (dt >= M1_SW_MS) return -1;
    return from + (to - from) * (int)m1_ease_out(dt, M1_SW_MS) / 256;
}

static int m1_sw_paint(void *ctx, void *e) {
    void *canvas = e ? *(void **)((char *)e + EVENT_PAINT_CANVAS) : (void *)0;
    int pos = m1_sw_pos(ctx), x, y, dx, src[4];
    unsigned track, knob, *px;
    if (!canvas || pos < 0 || !m1_sw.frame) return RET_OK;
    px = (unsigned *)bitmap_lock_buffer_for_write(m1_sw.frame);
    if (!px) return RET_OK;
    track = m1_sw_mix(m1_sw.c[0], m1_sw.c[2], pos), knob = m1_sw_mix(m1_sw.c[1], m1_sw.c[3], pos);
    if (m1_sw
            .cross) { /* the knob in whichever image's colour stands further off the track now: it never fades into it */
        int t = m1_sw_sum(track), a = m1_sw_sum(m1_sw.c[1]) - t, b = m1_sw_sum(m1_sw.c[3]) - t;
        knob = a * a >= b * b ? m1_sw.c[1] : m1_sw.c[3];
    }
    dx = (M1_SW_TRAVEL * pos + 128) / 256;
    for (y = 0; y < M1_SW_H; ++y)
        for (x = 0; x < M1_SW_W; ++x) {
            int k = x - dx >= 0 ? m1_sw.k[y][x - dx] : 0;
            px[y * M1_SW_W + x] = m1_sw_mix(track, knob, k + (k >> 7)) | (unsigned)m1_sw.a[y][x] << 24;
        }
    bitmap_unlock_buffer(m1_sw.frame);
    src[0] = src[1] = 0, src[2] = M1_SW_W, src[3] = M1_SW_H;
    canvas_draw_image(canvas, m1_sw.frame, src,
                      src); /* (over the new image, at the widget's origin as its default draw puts it) */
    return RET_OK;
}

static int m1_sw_tick(const void *timer) {
    void *w = *(void *const *)((const char *)timer + TIMER_CTX);
    widget_invalidate_force(w, (void *)0);
    if (m1_sw_pos(w) >= 0) return RET_REPEAT;
    widget_set_prop_int(w, "m1_sw_t", 0); /* (the last paint is the image alone) */
    return RET_REMOVE;
}

void m1_switch(void *img, int on, int tap) {
    int was, pos, running;
    if (!img) return;
    on = on != 0;
    was = widget_get_prop_int(img, "m1_sw", 0) - 1;
    pos = m1_sw_pos(img), running = widget_get_prop_int(img, "m1_sw_t", 0) != 0;
    image_base_set_image(img, on ? "sset_on" : "sset_off");
    widget_set_prop_int(img, "m1_sw", on + 1);
    if (!tap || was != !on || !widget_get_visible(img) || !m1_screen_lit() || home_off() || !m1_sw_layers(img) ||
        (!widget_get_prop_int(img, "m1_sw_h", 0) && !widget_on(img, EVT_AFTER_PAINT, (void *)m1_sw_paint, img))) {
        if (running && was != on) widget_set_prop_int(img, "m1_sw_t", 0), widget_invalidate_force(img, (void *)0);
        return; /* at once (a refresh that shows the same state leaves a glide running) */
    }
    widget_set_prop_int(img, "m1_sw_h", 1);
    widget_set_prop_int(img, "m1_sw_f", pos >= 0 ? pos : on ? 0 : 256); /* (a reversal starts from where the knob is) */
    widget_set_prop_int(img, "m1_sw_t", (int)(time_now_ms() | 1));
    if (!running && !widget_add_timer(img, m1_sw_tick, M1_FADE_MS)) widget_set_prop_int(img, "m1_sw_t", 0);
    widget_invalidate_force(img, (void *)0);
}

/* m1_glyph_watch: a button whose glyph stock swaps by its style (the play / pause, the play mode). Its paint compares the style name with the one it last painted; another one
 * fades the new glyph in (m1_soft_renew), drawn clear in the very paint that first shows it (the canvas alpha 0 until the button's AFTER_PAINT puts it back). */
static unsigned m1_gw_hash(void *w) {
    const char *s = *(const char *const *)((char *)w + WIDGET_STYLE);
    unsigned h = 2166136261u;
    if (!s) return 1;
    while (*s) h = (h ^ (unsigned char)*s++) * 16777619u;
    return h | 1;
}

static int m1_gw_before(void *ctx, void *e) {
    void *canvas = e ? *(void **)((char *)e + EVENT_PAINT_CANVAS) : (void *)0;
    unsigned h = m1_gw_hash(ctx), was = (unsigned)widget_get_prop_int(ctx, "m1_gw_h", 0);
    widget_set_prop_int(ctx, "m1_gw_a", 256);
    if (h == was) return RET_OK;
    widget_set_prop_int(ctx, "m1_gw_h", (int)h);
    if (!was || !canvas || !m1_screen_lit()) return RET_OK; /* (the first look: as it is) */
    m1_soft_renew(ctx);
    if (widget_get_prop_int(ctx, "m1_sf_t", 0)) widget_set_prop_int(ctx, "m1_gw_a", (int)grid_alpha_push(canvas, 0));
    return RET_OK;
}

static int m1_gw_after(void *ctx, void *e) {
    void *canvas = e ? *(void **)((char *)e + EVENT_PAINT_CANVAS) : (void *)0;
    unsigned saved = (unsigned)widget_get_prop_int(ctx, "m1_gw_a", 256);
    if (canvas && saved != 256) grid_alpha_pop(canvas, saved);
    widget_set_prop_int(ctx, "m1_gw_a", 256);
    return RET_OK;
}

void m1_glyph_watch(void *btn) {
    if (!btn || widget_get_prop_int(btn, "m1_gw_on", 0)) return;
    /* the pop first: a refused one leaves no push behind it (an after listener alone does nothing) */
    if (!widget_on(btn, EVT_AFTER_PAINT, m1_gw_after, btn) || !widget_on(btn, EVT_BEFORE_PAINT, m1_gw_before, btn))
        return;
    widget_set_prop_int(btn, "m1_gw_on", 1);
}

int m1_on_back(void *ctx, void *e) {
    (void)ctx;
    (void)e;
    m1_back();
    return RET_OK;
}

/* Every Now Playing entry of our pages: Radio's page while a station plays, else stock's player (the trampoline: the hook on stock's handler would decide again). */
void m1_open_now_playing(void) {
    if (!rn_open_if_active()) stock_backtoplayer_trampoline((void *)0, (void *)0);
}

int m1_on_player(void *ctx, void *e) {
    (void)ctx;
    (void)e;
    m1_open_now_playing();
    return RET_OK;
}

int m1_is_type(void *w, const char *type) {
    const char *t = w ? widget_get_type(w) : (const char *)0;
    return t && strcmp(t, type) == 0;
}

/* The topmost opened window called name in the window manager is brought to the front the way stock brings the player back (window_manager_switch_to, nothing closed, Back returns to where the user came from).
 * Stock's navigator_to opens a page that has no single_instance property afresh each time, so a page left in the stack (the top-right Now Playing button restacks the player over it) would be stacked twice. */
void *m1_restack_window(const char *name) {
    void *wm = window_manager();
    unsigned n;
    if (!wm) return (void *)0;
    for (n = widget_count_children(wm); n--;) {
        void *w = widget_get_child(wm, n);
        const char *nm = w ? *(const char **)((char *)w + WIDGET_NAME) : (const char *)0;
        if (nm && !strcmp(nm, name)) {
            if (!widget_is_window_opened(w)) return (void *)0; /* (a page that is closing is gone) */
            return window_manager_switch_to(wm, window_manager_get_top_window(wm), w, 0) == RET_OK ? w : (void *)0;
        }
    }
    return (void *)0;
}

/* The opened windows above win in the window manager closed by handle, top first, so win is in front once they go (AWTK destroys a closed window later). Dialogs and the status bar stay: a sheet's
 * owner closes it (Now Playing's More sheet, patch/playmore.c pm_on_goep, after podcasts_go). The Control Center's shortcuts reuse a page left in the stack this way, whatever covers it (Now Playing,
 * the Queue over it, ..). */
void m1_uncover(void *win) {
    void *wm = window_manager();
    unsigned n;
    if (!wm || !win) return;
    for (n = widget_count_children(wm); n--;) {
        void *w = widget_get_child(wm, n);
        if (w == win) return;
        if (w && m1_is_type(w, "window") && widget_is_window_opened(w)) window_close(w);
    }
}

/* A stock page opened the way the stock lists would, without stacking a second window of a page that has no single_instance property: the opened window is restacked, else navigator_to(path).
 * window is NULL for a page that must be opened afresh because its init starts or reads something that a restack does not redo: stock's restack sends EVT_WINDOW_TO_FG (0x12d) to the page and EVT_WINDOW_TO_BG (0x12c) to the window it leaves, and
 * only a new open runs init. Wi-Fi (init 0x4b1aa8 calls wifi_scan on every open, its 0x12d handler 0x4b1494 only rebuilds the list), Bluetooth (its 0x12c handler 0x4a3480 calls btStopSearch, its 0x12d handler 0x4a4488 does not restart discovery, init 0x4a4b7c does) are opened afresh. */
int m1_open_stock(const char *path, const char *window) {
    if (window && m1_restack_window(window)) return RET_OK;
    return navigator_to(path);
}

/* The navbar's small title of a page with a large heading: shown once the heading has scrolled away, i.e. the scroll offset has reached SG_COLLAPSE, or, on a page whose
 * heading is a header's name (a playlist, a podcast show), `head` (the offset the name has gone at). The page ORs in its own conditions (select mode, no scroll events ...). */
int m1_title_gone(int off, int head) { return off >= (head ? head : SG_COLLAPSE); }

char *m1_read_file(const char *path, unsigned cap, unsigned *n) {
    char *buf;
    int fd = open(path, O_RDONLY, 0), got = 0, r;
    if (fd < 0) return (char *)0;
    buf = calloc(cap + 1, 1);
    while (buf && (unsigned)got < cap && (r = read(fd, buf + got, cap - (unsigned)got)) > 0) got += r;
    close(fd);
    if (!buf || got <= 0) {
        free(buf);
        return (char *)0;
    }
    *n = (unsigned)got;
    return buf;
}

unsigned m1_sel_all_can(unsigned char *sel, unsigned count, unsigned nsel, unsigned nmark, int (*can)(void *ctx, int i),
                        void *ctx) {
    unsigned i, n = 0;
    memset(sel, 0, (count + 7) / 8);
    if (nsel >= nmark) return 0;
    for (i = 0; i < count; ++i)
        if (!can || can(ctx, (int)i)) sel[i >> 3] |= (unsigned char)(1 << (i & 7)), ++n;
    return n;
}

void m1_timer_stop(unsigned *t) {
    if (*t) timer_remove(*t);
    *t = 0;
}

unsigned m1_spin_frame(void) { return time_now_ms() / M1_SPIN_MS % M1_SPIN_FRAMES; }

#define RO_MS 30
#define RO_TRIES 40
static struct {
    const m1_reopen_t *r;
    void *d, *below; /* the row to open; the window that was on top when asked */
    unsigned scope, timer;
    int tries;
} ro __attribute__((section(".scratch")));

static void ro_drop(void) {
    m1_timer_stop(&ro.timer);
    if (ro.d) deque_destroy(ro.d);
    memset(&ro, 0, sizeof ro);
}

static int ro_tick(const void *unused) {
    (void)unused;
    ro.timer = 0;
    if (!ro.r) return RET_OK;
    if (window_manager_get_top_window(window_manager()) == ro.below) {
        if (ro.r->up()) {
            if (++ro.tries < RO_TRIES) ro.timer = timer_add(ro_tick, (void *)0, RO_MS);
            if (ro.timer) return RET_OK;
        } else
            ro.r->open(ro.d, ro.scope);
    }
    ro_drop();
    return RET_OK;
}

static int ro_gone(void *ctx, void *e) {
    (void)e;
    if (ro.r && ctx == ro.below) ro_drop();
    return RET_OK;
}

int m1_reopen(const m1_reopen_t *r, void *d, unsigned scope) {
    int ret;
    ro_drop();
    if (!r->up()) {
        ret = r->open(d, scope);
        if (d) deque_destroy(d);
        return ret;
    }
    if (navigator_window_is_exist(r->page)) navigator_close(r->page);
    ro.below = window_manager_get_top_window(window_manager());
    ro.timer = ro.below ? timer_add(ro_tick, (void *)0, RO_MS) : 0;
    if (!ro.timer) {
        if (d) deque_destroy(d);
        return -1;
    }
    ro.r = r, ro.d = d, ro.scope = scope;
    widget_on(ro.below, EVT_DESTROY, ro_gone, ro.below); /* the page that asked is gone: nothing to open over */
    return 1;
}

void m1_show(void *w, int on) {
    if (!w) return;
    widget_set_visible(w, on, 0);
    widget_set_sensitive(w, on);
}

/* Show or hide the small title w when `on` differs from *cur. */
void m1_title_set(void *w, int *cur, int on) {
    if (on == *cur) return;
    *cur = on;
    m1_soft(w, on);
}

static void m1_fmt_sep(char *out, unsigned size, const char *f, int n, int sep) {
    char digits[16];
    unsigned o = 0, d = 0, i;
    for (i = (unsigned)(n < 0 ? 0 : n); d == 0 || i; i /= 10) {
        if (sep && d % 4 == 3) digits[d++] = ',';
        digits[d++] = (char)('0' + i % 10);
    }
    while (*f && o + 1 < size) {
        if (f[0] == '%' && f[1] == 'd') {
            while (d && o + 1 < size) out[o++] = digits[--d];
            f += 2;
        } else
            out[o++] = *f++;
    }
    out[o] = 0;
}

/* A translated "%d songs" with the number put where the translation has its %d. The table's text is never a printf format. */
void m1_fmt(char *out, unsigned size, const char *f, int n) { m1_fmt_sep(out, size, f, n, 0); }

/* m1_fmt for a count: a thousands comma as the Songs row has (6,202 stations). */
void m1_fmt_count(char *out, unsigned size, const char *f, int n) { m1_fmt_sep(out, size, f, n, 1); }

void *m1_bind(void *win, const char *name, int (*fn)(void *, void *), const void *ctx) {
    void *w = widget_lookup(win, name, 1);
    if (w && fn) widget_on(w, EVT_CLICK, fn, (void *)ctx);
    return w;
}

/* The cover tint (Now Playing's, patch/nowplaying.c, and the album page's, patch/albumpage.c). Value: NP_V_MIN + v *
 * (NP_V_MAX - NP_V_MIN) / 255 for the brightest channel v; every channel keeps NP_SAT_NUM / NP_SAT_DEN of its distance
 * from v (a grey stays grey). A black cover is the neutral tone. With NP_V_MAX 192 white text keeps 4.5:1 under the
 * gradients of both pages (test/pod/nowplaying.py, test/pod/albumpage.py). */
__attribute__((noinline)) unsigned m1_tone(unsigned r, unsigned g, unsigned b) {
    unsigned v = r > g ? r : g, c[3], i, vt;
    if (b > v) v = b;
    if (!v) return NP_NEUTRAL;
    c[0] = r, c[1] = g, c[2] = b;
    vt = NP_V_MIN + v * (NP_V_MAX - NP_V_MIN) / 255;
    for (i = 0; i < 3; ++i) c[i] = vt - vt * NP_SAT_NUM * (v - c[i]) / (NP_SAT_DEN * v);
    return 0xff000000u | c[0] | c[1] << 8 | c[2] << 16;
}

/* The status bar (a window of the window manager, vtable type "system_bar") in a page's top-edge colour. One owner at a time:
 * the window that last tinted it. Only the owner can put the stock black back, so a page that is replaced or covered after the
 * next page has taken the bar over (Play, Back) never undoes the new owner's colour. */
#define POD_LUM(r, g, b) (2126u * (r) * (r) + 7152u * (g) * (g) + 722u * (b) * (b))
static void *bar_owner __attribute__((section(".scratch")));

__attribute__((noinline)) unsigned m1_bar_color(unsigned color) {
    unsigned r = color & 255, g = color >> 8 & 255, b = color >> 16 & 255;
    while (POD_LUM(r, g, b) > NP_BAR_LUM_MAX) r = r * 15 >> 4, g = g * 15 >> 4, b = b * 15 >> 4;
    return pal_not_role(0xff000000u | r | g << 8 | b << 16);
}

static void *bar_find(void) {
    void *wm = window_manager(), *w;
    unsigned i, n;
    if (!wm) return (void *)0;
    for (n = widget_count_children(wm), i = 0; i < n; ++i) {
        w = widget_get_child(wm, i);
        if (m1_is_type(w, "system_bar")) return w; /* the navbar is "system_bar_bottom" */
    }
    return (void *)0;
}

void *m1_status_bar(void) { return bar_find(); }

/* A picture under the bar's glyphs instead of its colour (Now Playing's blurred cover, so the page's background goes on behind the bar with no edge): while its window owns the
 * bar, the bar's colour has no alpha (nothing filled) and the bar's own EVT_BEFORE_PAINT draws the bitmap, w x h at the bar's origin, 1:1. */
static struct {
    void *win, *bmp, *bar; /* the window it is for, the picture (0 none), the bar listened to */
} bp __attribute__((section(".scratch")));

static int bar_pic_paint(void *ctx, void *e) {
    void *canvas = e ? *(void **)((char *)e + EVENT_PAINT_CANVAS) : (void *)0;
    (void)ctx;
    if (canvas && bp.bmp && bp.win && bar_owner == bp.win && bp.bar) {
        int r[4];
        r[0] = r[1] = 0, r[2] = *(int *)((char *)bp.bar + W_W), r[3] = *(int *)((char *)bp.bar + W_H);
        canvas_draw_image(canvas, bp.bmp, r, r);
    }
    return RET_OK;
}

static int bar_put(void *bar, unsigned color) {
    unsigned v[4]; /* value_t: type at 0, the uint32 at 8 */
    memset(v, 0, sizeof v);
    value_set_uint32(v, color);
    if (widget_set_style(bar, "normal:bg_color", v) != RET_OK) return 0;
    widget_invalidate_force(bar, (void *)0);
    return 1;
}

/* The bar's colour eases to a new one over M1_BAR_EASE_MS (one widget timer on the bar) instead of changing in one step: the colour it shows, the ease's ends and start. The first
 * colour, another bar, or no timer: at once. */
static struct {
    void *bar;
    unsigned cur, from, to, t0, timer;
} be __attribute__((section(".scratch")));

static int bar_ease_tick(const void *timer) {
    void *bar = *(void *const *)((const char *)timer + TIMER_CTX);
    unsigned dt, e;
    if (bar != be.bar || !be.timer) return RET_REMOVE;
    dt = time_now_ms() - be.t0;
    e = (int)dt < 0 ? 256 : m1_ease(dt, M1_BAR_EASE_MS);
    be.cur = e >= 256 ? be.to : m1_mix(be.from, be.to, e * 255 / 256);
    bar_put(bar, be.cur);
    if (e < 256) return RET_REPEAT;
    be.timer = 0;
    return RET_REMOVE;
}

static int bar_set(unsigned color) {
    void *bar = bar_find();
    if (!bar) return 0;
    if (!(color >> 24)) { /* (no fill: a picture is drawn instead, at once) */
        if (!bar_put(bar, color)) return 0;
        if (be.timer && be.bar == bar) widget_remove_timer(bar, be.timer);
        be.bar = bar, be.cur = be.to = color, be.timer = 0;
        return 1;
    }
    if (be.bar == bar && be.timer && color == be.to) return 1; /* (on its way there) */
    if (be.bar != bar || color == be.cur) {
        if (!bar_put(bar, color)) return 0;
        if (be.timer && be.bar == bar) widget_remove_timer(bar, be.timer);
        be.bar = bar, be.cur = be.to = color, be.timer = 0;
        return 1;
    }
    be.from = be.cur, be.to = color, be.t0 = time_now_ms();
    if (!be.timer) be.timer = widget_add_timer(bar, bar_ease_tick, M1_FADE_MS);
    if (be.timer) return 1;
    if (!bar_put(bar, color)) return 0;
    be.cur = color;
    return 1;
}

__attribute__((noinline)) int m1_bar_tint(void *win, unsigned color) {
    unsigned c;
    if (!win) return 0;
    if (bp.win != win) bp.win = bp.bmp = (void *)0; /* (another page's bar: its colour) */
    c = m1_bar_color(color);
    if (bp.bmp) c &= 0xffffffu;
    if (!bar_set(c)) return 0; /* a failed call keeps what the bar has (and owes) */
    bar_owner = win;
    return 1;
}

__attribute__((noinline)) int m1_bar_picture(void *win, void *bmp, unsigned color) {
    void *bar = bar_find();
    if (!win || !bar) return 0;
    if (bmp && bar != bp.bar) {
        if (!widget_on(bar, EVT_BEFORE_PAINT, bar_pic_paint, (void *)0))
            bmp = (void *)0;
        else
            bp.bar = bar;
    }
    bp.win = bmp ? win : (void *)0, bp.bmp = bmp;
    if (!m1_bar_tint(win, color)) {
        bp.win = bp.bmp = (void *)0;
        return 0;
    }
    widget_invalidate_force(bar, (void *)0);
    return 1;
}

int m1_bar_owned(void) { return bar_owner != (void *)0; }

__attribute__((noinline)) void m1_bar_black(void *win) {
    if (!win || bar_owner != win) return;
    bar_owner = (void *)0, bp.win = bp.bmp = (void *)0;
    bar_set(NP_BAR_STOCK);
}

__attribute__((noinline)) int m1_is_top(void *win) {
    void *wm = window_manager();
    return win && wm && window_manager_get_top_main_window(wm) == win;
}

/* The status bar under a page's dim scrim. A sheet's or dialog's scrim is a widget of the page's window, which starts below the bar (a window of its own), so the bar stayed
 * lit while the page went dark. The bar's own EVT_AFTER_PAINT (over its children, so the clock and the icons too) fills it with the scrim's colour once for every shown scrim of
 * the top main window, so a confirm over a sheet darkens the bar twice as it does the page. Window and scrim pointers are only compared, never read. Each window with a scrim
 * gets one EVT_DESTROY listener, and the window is in `wins` exactly while that listener stands: its destroy takes it and its scrims out, so a later window at the same address
 * is never taken for it. `seen` holds the layer counts the bar's paints drew (bit n: n layers), like patch/palette.c pal_bar_follow: a page change that invalidates nothing of the
 * bar is caught by the bar's next tick (m1_bar_scrim_tick). */
#define BS_SCRIMS 4 /* shown scrims tracked at once (the oldest goes when a fifth shows) */
#define BS_WINS 6 /* windows with a destroy listener (a scrim of a seventh window does not dim the bar) */
static struct {
    void *bar; /* the bar listened to */
    void *win[BS_SCRIMS], *scrim[BS_SCRIMS]; /* the shown scrims and their windows, oldest first; the rest 0 */
    unsigned char alpha[BS_SCRIMS]; /* each scrim's opacity while it fades (m1_scrim), 255 otherwise */
    void *wins[BS_WINS]; /* the windows listened to (their destroy not seen yet) */
    unsigned seen;
} bs __attribute__((section(".scratch")));

/* The layers over the bar now: the shown scrims of the top main window. */
static int bar_scrim_layers(void) {
    void *wm = window_manager(), *top = wm ? window_manager_get_top_main_window(wm) : (void *)0;
    int i, n = 0;
    if (top)
        for (i = 0; i < BS_SCRIMS; ++i) n += bs.win[i] == top;
    return n;
}

static int bar_scrim_paint(void *ctx, void *e) {
    void *canvas = e ? *(void **)((char *)e + EVENT_PAINT_CANVAS) : (void *)0;
    void *wm = window_manager(), *top = wm ? window_manager_get_top_main_window(wm) : (void *)0;
    int n = bar_scrim_layers(), i;
    (void)ctx;
    bs.seen |= 1u << n;
    if (!canvas || !bs.bar || !top) return RET_OK;
    for (i = 0; i < BS_SCRIMS; ++i) {
        int w = *(int *)((char *)bs.bar + W_W), h = *(int *)((char *)bs.bar + W_H), r[4];
        if (bs.win[i] != top) continue;
        /* the scrim's alpha scaled by its fade, through the palette as the scrim's style colour is */
        ui_fill_color(canvas, (M1_SCRIM_COLOR & 0xffffffu) | ((M1_SCRIM_COLOR >> 24) * bs.alpha[i] / 255) << 24);
        if (!vol_hud_rect(bs.bar, r)) {
            canvas_fill_rect(canvas, 0, 0, w, h);
            continue;
        }
        /* the volume strip stays undimmed: the dim goes around its rectangle */
        if (r[1] > 0) canvas_fill_rect(canvas, 0, 0, w, r[1]);
        if (r[1] + r[3] < h)
            canvas_fill_rect(canvas, 0, r[1] + r[3] > 0 ? r[1] + r[3] : 0, w, h - (r[1] + r[3] > 0 ? r[1] + r[3] : 0));
        if (r[0] > 0) canvas_fill_rect(canvas, 0, r[1], r[0], r[3]);
        if (r[0] + r[2] < w) canvas_fill_rect(canvas, r[0] + r[2], r[1], w - r[0] - r[2], r[3]);
    }
    return RET_OK;
}

/* Listen to the bar's paints (once per bar) and repaint it whole. */
static void bar_scrim_repaint(void) {
    void *bar = bar_find();
    if (!bar) return;
    if (bar != bs.bar) {
        if (!widget_on(bar, EVT_AFTER_PAINT, bar_scrim_paint, (void *)0)) return;
        bs.bar = bar;
    }
    bs.seen = 0;
    widget_invalidate_force(bar, (void *)0);
}

/* Remove scrim entry i, the later ones moved up. */
static void bar_scrim_drop(int i) {
    for (; i < BS_SCRIMS - 1; ++i)
        bs.win[i] = bs.win[i + 1], bs.scrim[i] = bs.scrim[i + 1], bs.alpha[i] = bs.alpha[i + 1];
    bs.win[i] = bs.scrim[i] = (void *)0;
    bs.alpha[i] = 0;
}

/* A listened window's destroy (ctx: the window): it and its scrims are forgotten before its address can be reused. */
static int bar_scrim_on_destroy(void *ctx, void *e) {
    int i, hit = 0;
    (void)e;
    for (i = 0; i < BS_WINS; ++i)
        if (bs.wins[i] == ctx) bs.wins[i] = (void *)0;
    for (i = BS_SCRIMS - 1; i >= 0; --i)
        if (bs.win[i] == ctx) bar_scrim_drop(i), hit = 1;
    if (hit) bar_scrim_repaint();
    return RET_OK;
}

/* win listened to (its destroy listener added once); 0 when there is no room or the listener fails. */
static int bar_scrim_listen(void *win) {
    int i, free_ = -1;
    for (i = 0; i < BS_WINS; ++i) {
        if (bs.wins[i] == win) return 1;
        if (!bs.wins[i] && free_ < 0) free_ = i;
    }
    if (free_ < 0 || !widget_on(win, EVT_DESTROY, bar_scrim_on_destroy, win)) return 0;
    bs.wins[free_] = win;
    return 1;
}

__attribute__((noinline)) void m1_bar_scrim(void *win, void *scrim, int on) {
    int i;
    if (!scrim) return;
    for (i = 0; i < BS_SCRIMS && bs.scrim[i] != scrim; ++i) {
    }
    if (on) {
        if (!win || (i < BS_SCRIMS && bs.win[i] == win) || !bar_scrim_listen(win))
            return; /* (already shown: no change) */
        if (i < BS_SCRIMS) bar_scrim_drop(i);
        for (i = 0; i < BS_SCRIMS && bs.scrim[i]; ++i) {
        }
        if (i == BS_SCRIMS) bar_scrim_drop(0), i = BS_SCRIMS - 1;
        bs.win[i] = win, bs.scrim[i] = scrim, bs.alpha[i] = 255;
    } else {
        if (i == BS_SCRIMS) return; /* not shown: the bar's answer is unchanged */
        bar_scrim_drop(i);
    }
    bar_scrim_repaint();
}

/* The bar's part of a fading scrim: its entry's alpha, the bar repainted (nothing when it is not shown there). */
static void bar_scrim_alpha(void *scrim, unsigned a) {
    int i;
    for (i = 0; i < BS_SCRIMS; ++i)
        if (bs.scrim[i] == scrim) {
            if (bs.alpha[i] != a) bs.alpha[i] = (unsigned char)a, bar_scrim_repaint();
            return;
        }
}

/* m1_scrim's fade, as m1_soft's: the start (t0 | 1, 0 none), the direction and the opacity it started from are props of the scrim (m1_sc_*); the timer goes with it. Out: the
 * scrim was made insensitive at once, and is hidden (and the bar's entry dropped) at the end. */
static int m1_scrim_tick(const void *timer) {
    void *w = *(void *const *)((const char *)timer + TIMER_CTX);
    unsigned t0 = (unsigned)widget_get_prop_int(w, "m1_sc_t", 0), from = (unsigned)widget_get_prop_int(w, "m1_sc_f", 0),
             dt, len, e, a;
    int dir = widget_get_prop_int(w, "m1_sc_d", 1);
    if (!t0) return RET_REMOVE;
    len = dir > 0 ? M1_FADE_IN_MS : M1_FADE_OUT_MS;
    dt = time_now_ms() - t0;
    if ((int)dt < 0) dt = 0;
    if (dt >= len) {
        widget_set_prop_int(w, "m1_sc_t", 0);
        widget_set_opacity(w, 255);
        if (dir < 0) {
            widget_set_visible(w, 0, 0);
            m1_bar_scrim((void *)0, w, 0);
        } else
            bar_scrim_alpha(w, 255);
        return RET_REMOVE;
    }
    e = m1_ease_out(dt, len);
    a = dir > 0 ? from + (255 - from) * e / 256 : from * (256 - e) / 256;
    widget_set_opacity(w, a);
    bar_scrim_alpha(w, a);
    return RET_REPEAT;
}

/* Shown: visible and sensitive at once, the dim eased in from where it is (clear when it was hidden). Hidden: insensitive at once (taps reach the page), the dim eased out, then
 * hidden. No timer: at once, as m1_show. */
__attribute__((noinline)) void m1_scrim(void *scrim, int on) {
    int vis, fading, dir;
    unsigned from;
    if (!scrim) return;
    vis = widget_get_visible(scrim);
    fading = widget_get_prop_int(scrim, "m1_sc_t", 0) != 0;
    dir = widget_get_prop_int(scrim, "m1_sc_d", 1);
    if (on ? vis && (!fading || dir > 0)
           : !vis || (fading && dir < 0)) { /* (already there, or on its way: as m1_show, no fade) */
        if (!fading) {
            widget_set_visible(scrim, on, 0);
            m1_bar_scrim(on ? widget_get_window(scrim) : (void *)0, scrim, on);
        }
        widget_set_sensitive(scrim, on);
        return;
    }
    from = vis ? (unsigned)widget_get_prop_int(scrim, "opacity", 255) & 255 : 0;
    widget_set_sensitive(scrim, on);
    widget_set_prop_int(scrim, "m1_sc_f", (int)from);
    widget_set_prop_int(scrim, "m1_sc_d", on ? 1 : -1);
    widget_set_prop_int(scrim, "m1_sc_t", (int)(time_now_ms() | 1));
    if (!fading && !widget_add_timer(scrim, m1_scrim_tick, M1_FADE_MS)) { /* no timer: at once, as m1_show */
        widget_set_prop_int(scrim, "m1_sc_t", 0);
        if (vis) widget_set_opacity(scrim, 255);
        widget_set_visible(scrim, on, 0);
        m1_bar_scrim(on ? widget_get_window(scrim) : (void *)0, scrim, on);
        return;
    }
    if (on) { /* from where it is (clear when it was hidden), the bar's dim with it */
        widget_set_opacity(scrim, from);
        widget_set_visible(scrim, 1, 0);
        m1_bar_scrim(widget_get_window(scrim), scrim, 1);
        bar_scrim_alpha(scrim, from);
    }
}

void m1_bar_scrim_tick(void *bar) {
    if (!bar || bar != bs.bar) return; /* no scrim has been shown on this bar: nothing listens */
    if (bs.seen & ~(1u << bar_scrim_layers())) {
        bs.seen = 0;
        widget_invalidate_force(bar, (void *)0);
    }
}

/* The tone cache: album key (cc_album_key) -> m1_tone word, RAM only, fixed size, least recently used out. Both pages look
 * an album up before they decode a cover; a miss is decoded once and inserted. A key is never 0 (0 marks a free entry). */
static struct {
    unsigned key, tone, used;
} tone_tab[TONE_CACHE_N] __attribute__((section(".scratch")));
static unsigned tone_clock __attribute__((section(".scratch")));

__attribute__((noinline)) int m1_tone_get(unsigned key, unsigned *tone) {
    unsigned i;
    if (!key) return 0;
    for (i = 0; i < TONE_CACHE_N; ++i)
        if (tone_tab[i].key == key) {
            tone_tab[i].used = ++tone_clock;
            *tone = tone_tab[i].tone;
            return 1;
        }
    return 0;
}

__attribute__((noinline)) void m1_tone_put(unsigned key, unsigned tone) {
    unsigned i, at = 0;
    if (!key) return;
    for (i = 0; i < TONE_CACHE_N; ++i) {
        if (tone_tab[i].key == key) {
            at = i;
            break;
        } /* the same album again: replaced in place */
        if (!tone_tab[i].key) {
            at = i;
            break;
        } /* the first free entry */
        if (tone_tab[i].used < tone_tab[at].used) at = i; /* else the least recently used */
    }
    tone_tab[at].key = key, tone_tab[at].tone = tone, tone_tab[at].used = ++tone_clock;
}

__attribute__((noinline)) unsigned m1_alpha(unsigned y, unsigned a_top, unsigned a_bot, unsigned rows) {
    if (y >= rows - 1) return a_bot;
    return a_top + ((a_bot - a_top) * y + (rows - 1) / 2) / (rows - 1);
}

__attribute__((noinline)) unsigned m1_shade(unsigned color, unsigned y, unsigned a_top, unsigned a_bot, unsigned rows) {
    unsigned keep = 255 - m1_alpha(y, a_top, a_bot, rows);
    return pal_not_role((color & 255) * keep / 255 | (color >> 8 & 255) * keep / 255 << 8 |
                        (color >> 16 & 255) * keep / 255 << 16);
}

/* The coverage of the area outside a quarter circle of radius r in the corner square of r pixels (the circle's centre at
 * the square's inner corner), 0..255: each pixel is sampled 8 x 8 times. */
__attribute__((noinline)) void m1_corner_fill(unsigned char *tab, unsigned r) {
    unsigned x, y, i, j, n, c = 2 * 8 * r;
    for (y = 0; y < r; ++y)
        for (x = 0; x < r; ++x) {
            for (n = 0, i = 0; i < 8; ++i)
                for (j = 0; j < 8; ++j) {
                    int dx = (int)(2 * (x * 8 + i) + 1) - (int)c, dy = (int)(2 * (y * 8 + j) + 1) - (int)c;
                    n += (unsigned)(dx * dx + dy * dy) > c * c;
                }
            tab[y * r + x] = (unsigned char)((n * 255 + 32) / 64);
        }
}

static unsigned char m1_ring[M1_EDGE_MAX_R * M1_EDGE_MAX_R]
    __attribute__((section(".scratch"))); /* the 1 px ring inside a corner's arc of radius m1_ring_r, 0..255 */
static unsigned m1_ring_r __attribute__((section(".scratch")));

static void m1_edge_px(unsigned *p, unsigned e) {
    unsigned c = *p, r = c & 255, g = c >> 8 & 255, b = c >> 16 & 255;
    r += (255 - r) * e / 255, g += (255 - g) * e / 255, b += (255 - b) * e / 255;
    *p = (c & 0xff000000u) | r | g << 8 | b << 16;
}

__attribute__((noinline)) void m1_cover_edge(unsigned *px, unsigned side, unsigned r) {
    m1_cover_edge_at(px, side, side, r, M1_EDGE_A);
}

__attribute__((noinline)) void m1_cover_edge_at(unsigned *px, unsigned side, unsigned stride, unsigned r, unsigned a) {
    unsigned i, k, x, y;
    if (!px || side < 4 || !a) return;
    if (r * 2 > side) r = side / 2;
    if (r > M1_EDGE_MAX_R) r = 0; /* (no table for its arc: the straight parts run to the ends) */
    if (r &&
        r !=
            m1_ring_r) { /* the ring's coverage, 8 x 8 samples a pixel (m1_corner_fill's grid): inside the arc and outside the arc 1 px in */
        unsigned c = 16 * r, ci = c - 16, n, s, t;
        for (y = 0; y < r; ++y)
            for (x = 0; x < r; ++x) {
                for (n = 0, s = 0; s < 8; ++s)
                    for (t = 0; t < 8; ++t) {
                        int dx = (int)(2 * (x * 8 + s) + 1) - (int)c, dy = (int)(2 * (y * 8 + t) + 1) - (int)c;
                        unsigned d2 = (unsigned)(dx * dx + dy * dy);
                        n += d2 <= c * c && d2 > ci * ci;
                    }
                m1_ring[y * r + x] = (unsigned char)((n * 255 + 32) / 64);
            }
        m1_ring_r = r;
    }
    for (i = r; i < side - r;
         ++i) { /* the straight parts: the top and bottom rows whole when square, the columns between */
        m1_edge_px(px + i, a);
        m1_edge_px(px + (side - 1) * stride + i, a);
        if (!r && (i == 0 || i == side - 1)) continue;
        m1_edge_px(px + i * stride, a);
        m1_edge_px(px + i * stride + side - 1, a);
    }
    for (k = 0; r && k < 4; ++k)
        for (y = 0; y < r; ++y)
            for (x = 0; x < r; ++x) {
                unsigned cov = m1_ring[y * r + x];
                if (cov)
                    m1_edge_px(px + (k & 2 ? side - 1 - y : y) * stride + (k & 1 ? side - 1 - x : x), a * cov / 255);
            }
}

__attribute__((noinline)) void m1_corners(void *canvas, const unsigned char *tab, unsigned r, unsigned side,
                                          unsigned color, int row0, unsigned a_top, unsigned a_bot, unsigned rows) {
    unsigned k, x, y;
    for (k = 0; k < 4; ++k)
        for (y = 0; y < r; ++y) {
            unsigned ly = k & 2 ? side - 1 - y : y;
            int row = row0 + (int)ly;
            unsigned shade = m1_shade(color, row < 0 ? 0 : (unsigned)row, a_top, a_bot, rows);
            for (x = 0; x < r; ++x) {
                unsigned a = tab[y * r + x];
                if (!a) continue;
                ui_fill_color(canvas, shade | a << 24);
                canvas_fill_rect(canvas, k & 1 ? side - 1 - x : x, ly, 1, 1);
            }
        }
}

int m1_text_w(void *w, const unsigned *t) { return (int)(widget_measure_text(w, t) + 0.999f); }

int m1_text_wn(void *w, int dots, const char *s, unsigned n) {
    char b[M1_FIT_TAIL + 4];
    unsigned wide[M1_FIT_TAIL + 4], m = 0;
    if (dots) b[0] = b[1] = b[2] = '.', m = 3;
    if (n > M1_FIT_TAIL) n = M1_FIT_TAIL;
    memcpy(b + m, s, n);
    m += n;
    b[m] = 0;
    if (!m) return 0;
    tk_utf8_to_utf16_ex(b, m, wide, M1_FIT_TAIL + 3);
    return m1_text_w(w, wide);
}

unsigned m1_utf8_mid(const char *v, unsigned lo, unsigned hi) {
    unsigned m = (lo + hi) / 2;
    while (m < hi && m1_utf8_cont(v, m)) ++m;
    if (m >= hi || m <= lo) {
        m = lo + 1;
        while (m < hi && m1_utf8_cont(v, m)) ++m;
    }
    return m;
}

void m1_fit(void *w, const char *v, int room) {
    char l[M1_FIT_TAIL + 8];
    unsigned len = 0, lo = 0, hi, m;
    while (v[len]) ++len;
    if (len <= M1_FIT_TAIL && m1_text_wn(w, 0, v, len) <= room) { /* whole only when all of it was measured */
        widget_set_text_utf8(w, v);
        return;
    }
    hi = len > M1_FIT_TAIL ? M1_FIT_TAIL : len; /* the longest start that fits before the dots */
    while (hi && m1_utf8_cont(v, hi)) --hi;
    if (len > M1_FIT_TAIL && m1_text_wn(w, 1, v, hi) <= room)
        lo = hi; /* a longer text whose measured start fits: that start and the dots */
    while ((m = m1_utf8_mid(v, lo, hi)) < hi) {
        if (m1_text_wn(w, 1, v, m) <= room)
            lo = m;
        else
            hi = m;
    }
    while (lo && v[lo - 1] == ' ') --lo;
    memcpy(l, v, lo);
    l[lo] = l[lo + 1] = l[lo + 2] = '.';
    l[lo + 3] = 0;
    widget_set_text_utf8(w, l);
}

int m1_wrap2(void *w1, void *w2, const char *v, int room) {
    char l[M1_FIT_TAIL + 8];
    unsigned len = 0, lo, hi, m, n1, k, e;
    const char *rest;
    while (v[len]) ++len;
    widget_set_text_utf8(w2, "");
    if (len <= M1_FIT_TAIL && m1_text_wn(w1, 0, v, len) <= room) { /* one line only when all of it was measured */
        widget_set_text_utf8(w1, v);
        return 0;
    }
    lo = 0, hi = len > M1_FIT_TAIL ? M1_FIT_TAIL : len; /* the longest prefix that fits line 1 */
    while (hi < len && m1_utf8_cont(v, hi)) --hi;
    while ((m = m1_utf8_mid(v, lo, hi)) < hi) {
        if (m1_text_wn(w1, 0, v, m) <= room)
            lo = m;
        else
            hi = m;
    }
    n1 = lo;
    if (!n1) { /* a first character wider than the line: it stays alone */
        n1 = 1;
        while (m1_utf8_cont(v, n1)) ++n1;
    }
    for (k = n1; k > 0 && v[k] != ' '; --k) {
    }
    for (e = k; e > 0 && v[e - 1] == ' '; --e) {
    }
    if (!e) k = e = n1; /* no usable space: the character break */
    for (rest = v + k; *rest == ' '; ++rest) {
    }
    memcpy(l, v, e);
    l[e] = 0;
    widget_set_text_utf8(w1, l);
    m1_fit(w2, rest, room);
    return 1;
}

void m1_tap_at(m1_tap_t *t, void *e) { t->x = *(int *)((char *)e + PE_X), t->y = *(int *)((char *)e + PE_Y); }

int m1_tap_near(const m1_tap_t *t, void *e) {
    return m1_abs(*(int *)((char *)e + PE_X) - t->x) < SC_DRAG_PX &&
           m1_abs(*(int *)((char *)e + PE_Y) - t->y) < SC_DRAG_PX;
}

int m1_pill_pair(int x0, int w0, int glyph, int gap, int tw, int *tx, int *twide) {
    int gx = x0 + (w0 - (glyph + gap + tw)) / 2;
    *tx = gx + glyph + gap, *twide = tw + AB_TEXT_SLACK;
    return gx;
}

void m1_pill_place(m1_pill_t *p, int y) {
    const unsigned *text = widget_get_text(p->ptext);
    int tw = text && *text ? m1_text_w(p->ptext, text) : 0, x;
    if (tw <= 0 || AH_PILL_GLYPH + AH_PILL_GAP + tw > AH_PLAY_W) tw = AB_PLAY_TEXT_W;
    x = m1_pill_pair(AH_PLAY_X, AH_PLAY_W, AH_PILL_GLYPH, AH_PILL_GAP, tw, &p->tx, &p->tw);
    widget_move(p->glyph, x, y + (AH_BTN_H - AH_PILL_GLYPH) / 2);
}

void m1_sheet_rows(void *scrim, void *card, int w, void *const *rows, void *const *hrs, int n) {
    static const char *const glass[] = {"",          "pc_sheet1", "pc_sheet2", "pc_sheet3", "pc_sheet4",
                                        "pc_sheet5", "pc_sheet6", "pc_sheet7", "pc_sheet8"};
    int i, h = n * PM_ROW_H;
    for (i = 0; i < n; ++i) {
        widget_move(rows[i], 0, i * PM_ROW_H);
        m1_show(rows[i], 1);
        widget_set_visible(hrs[i], i > 0, 0);
    }
    widget_move(card, 0, AH_WIN_H - h);
    widget_resize(card, w, h);
    widget_set_prop_str(card, "style:normal:bg_image", glass[n]);
    m1_scrim(scrim, 1);
    m1_show(card, 1);
    m1_card_in(card);
}

void m1_sheet_value(void *label, void *value, const char *text) {
    const unsigned *w;
    int lw = 0, vw = 0, room;
    if (!value) return;
    w = widget_get_text(label);
    if (w && *w) lw = m1_text_w(label, w);
    room = PS_SHEET_VALUE_R - PS_SHEET_TEXT_X - lw - PS_SHEET_GAP;
    widget_set_text_utf8(value, text);
    w = widget_get_text(value);
    if (w && *w) vw = m1_text_w(value, w);
    if (vw > room) vw = room > 0 ? room : 0;
    widget_move(value, PS_SHEET_VALUE_R - vw, 0);
    widget_resize(value, vw, PM_ROW_H);
    widget_resize(label, PS_SHEET_VALUE_R - PS_SHEET_TEXT_X - vw - (vw ? PS_SHEET_GAP : 0), PM_ROW_H);
}

void m1_pill_paint(const m1_pill_t *p, void *canvas, int y) {
    const unsigned *text = widget_get_text(p->ptext);
    unsigned n = 0;
    int rect[4];
    while (text && text[n]) ++n;
    rect[0] = p->tx, rect[1] = y + (AH_BTN_H - AB_TEXT_H) / 2, rect[2] = p->tw, rect[3] = AB_TEXT_H;
    widget_prepare_text_style(p->ptext, canvas);
    if (n) canvas_draw_text_in_rect(canvas, text, n, rect);
}

static const char *const pill_key[5] = {"normal:", "pressed:", "over:", "focused:", "disable:"};

/* A pill pw x ph whose glyph (glyph px) and label (tw px) are centred as a pair gap apart: AWTK puts the glyph in a square as high as the button at margin_left and the
 * text at the square's end plus the spacer, so these five styles are set in every state. */
void m1_pill_styles(void *btn, int pw, int ph, int glyph, int gap, int tw) {
    static const char *const prop[5] = {"margin_left", "icon_at", "margin_right", "spacer", "text_align_h"};
    int margin = (pw - (glyph + gap + tw)) / 2 - (ph - glyph) / 2, i, j;
    unsigned v[4], val[5]; /* value_t: type at 0, the uint32 at 8 */
    char name[32];
    if (margin < 0) margin = 0;
    val[0] = (unsigned)margin, val[1] = 1, val[2] = 0, val[3] = (unsigned)(gap - (ph - glyph) / 2),
    val[4] = 2; /* icon_at left, text_align_h left */
    for (j = 0; j < 5; ++j) {
        memset(v, 0, sizeof v);
        value_set_uint32(v, val[j]);
        for (i = 0; i < 5; ++i) {
            unsigned k = 0, m = 0;
            while (pill_key[i][k]) name[k] = pill_key[i][k], ++k;
            while (prop[j][m]) name[k++] = prop[j][m++];
            name[k] = 0;
            widget_set_style(btn, name, v);
        }
    }
}

/* The pills: the glyph and the label centred as a pair SG_PILL_GAP apart (the flat pills of the Songs, Folders and artist pages, the select bars'). Moved from patch/songs.c. */
void m1_centre_pill(void *btn, int pw) {
    const unsigned *text = widget_get_text(btn);
    int tw = text && *text ? m1_text_w(btn, text) : 0, i;
    unsigned v[4]; /* value_t: type at 0, the uint32 at 8 */
    char name[32];
    if (!text || !*text)
        return; /* (a text that cannot be measured is taken as 0 px wide: the glyph is still put at the left, not above the text as the automatic icon position would) */
    if (tw > pw - (SG_PILL_H - SG_PILL_GLYPH) / 2 - SG_PILL_GLYPH -
                 SG_PILL_GAP) { /* too wide beside the glyph (ru "Перемешать"): the label steps down to
                                                                                      * SG_PILL_PX_SMALL, as an iOS button shrinks its title, and is measured again */
        for (i = 0; i < 5; ++i) {
            unsigned k = 0, m = 0;
            static const char fs[] = "font_size";
            while (pill_key[i][k]) name[k] = pill_key[i][k], ++k;
            while (fs[m]) name[k++] = fs[m++];
            name[k] = 0;
            memset(v, 0, sizeof v);
            value_set_uint32(v, SG_PILL_PX_SMALL);
            widget_set_style(btn, name, v);
        }
        tw = m1_text_w(btn, text);
    }
    m1_pill_styles(btn, pw, SG_PILL_H, SG_PILL_GLYPH, SG_PILL_GAP, tw);
}

/* A select mark: the stock image (26 px) as a bitmap, cut to its circle. cc_decode box 3 gives the image's alpha as a grey (white where the art is, black where the tick is cut
 * out, whatever Light Mode made of the white), so the square around the ring would be black on a cover (the Playlists grid): every pixel's alpha becomes its coverage by the ink's circle
 * (the stock unselect / selected images: ink 2 .. 23, a circle of radius SG_MARK_INK centred in the square; 8 x 8 samples a pixel),
 * so only the ring and what it holds are drawn. Over the Songs page's black it looks as before.
 * The selected mark ("selected": a white disc, the tick cut out, so black once flattened) takes the accent under one, like Select All (mulselected): white goes to the accent, the black tick
 * stays black (dark ink on an accent fill, as the Play pill's); Neutral keeps it white. The unselected ring stays white. */
#define SG_MARK_INK 11
void *m1_make_mark(void *win, const char *name) {
    unsigned *px, x, y, i, j, n, c = 8 * SG_MARK, rr = 2 * 8 * SG_MARK_INK;
    unsigned acc = name[0] == 's' && pal_accent() ? pal_fill() : 0; /* "selected" (not "unselect") under an accent */
    void *b = bitmap_create_ex(SG_MARK, SG_MARK, SG_MARK * 4, BITMAP_RGBA8888);
    int ok;
    if (!b) return b;
    px = (unsigned *)bitmap_lock_buffer_for_write(b);
    if (!px || bitmap_get_line_length(b) != SG_MARK * 4) {
        if (px) bitmap_unlock_buffer(b);
        bitmap_destroy(b);
        return (void *)0;
    }
    ok = cc_decode(win, name, 1, SG_MARK, 3, px);
    for (y = 0; ok && y < SG_MARK; ++y)
        for (x = 0; x < SG_MARK; ++x) {
            for (n = 0, i = 0; i < 8; ++i)
                for (j = 0; j < 8;
                     ++j) { /* (coordinates doubled: the sample centres are odd, the circle's centre is c) */
                    int dx = (int)(2 * (x * 8 + i) + 1) - (int)c, dy = (int)(2 * (y * 8 + j) + 1) - (int)c;
                    n += (unsigned)(dx * dx + dy * dy) <= rr * rr;
                }
            if (acc) { /* the pixel's lightness (its red: white to black) scales the accent, per channel, rounded */
                unsigned v = px[y * SG_MARK + x] & 255, s;
                px[y * SG_MARK + x] = 0;
                for (s = 0; s < 24; s += 8) px[y * SG_MARK + x] |= ((acc >> s & 255) * v + 127) / 255 << s;
            }
            px[y * SG_MARK + x] = (px[y * SG_MARK + x] & 0xffffff) | ((n * 255 + 32) / 64) << 24;
        }
    bitmap_unlock_buffer(b);
    if (!ok) {
        bitmap_destroy(b);
        return (void *)0;
    }
    pal_bake(b); /* Light: the white ring and disc to ink, the black tick to paper (an accent's disc stays) */
    return b;
}

int m1_make_marks(void *win, void *mark[2]) {
    mark[0] = m1_make_mark(win, "unselect");
    mark[1] = m1_make_mark(win, "selected");
    if (mark[0] && mark[1]) return 1;
    if (mark[0]) bitmap_destroy(mark[0]);
    if (mark[1]) bitmap_destroy(mark[1]);
    mark[0] = mark[1] = (void *)0;
    return 0;
}

/* The chevron: a stroke of two segments (the stock right_arrow is 13 x 22 and our image loader only makes squares), antialiased by 4 x 4 samples per pixel, in the
 * alpha of a grey bitmap (the rail's disc is made the same way). Coordinates are eighths of a pixel. */
static int pod_seg2(int px, int py, int ax, int ay, int bx,
                    int by) { /* the squared distance of (px, py) to the segment a-b */
    int dx = bx - ax, dy = by - ay, n = (px - ax) * dx + (py - ay) * dy, d = dx * dx + dy * dy, cx, cy, cr;
    if (n <= 0)
        cx = px - ax, cy = py - ay;
    else if (n >= d)
        cx = px - bx, cy = py - by;
    else {
        cr = (px - ax) * dy - (py - ay) * dx; /* the cross product: distance = |cr| / sqrt(d) */
        return cr * cr / d;
    }
    return cx * cx + cy * cy;
}

void *m1_make_cross(void) {
    unsigned *px;
    int x, y, i, j, n, d, e;
    void *b = bitmap_create_ex(POD_CROSS, POD_CROSS, POD_CROSS * 4, BITMAP_RGBA8888);
    if (!b) return (void *)0;
    px = (unsigned *)bitmap_lock_buffer_for_write(b);
    if (!px || bitmap_get_line_length(b) != POD_CROSS * 4) {
        if (px) bitmap_unlock_buffer(b);
        bitmap_destroy(b);
        return (void *)0;
    }
    e = POD_CROSS * 8 - 16; /* the strokes run from 2 px in from each corner */
    for (y = 0; y < POD_CROSS; ++y)
        for (x = 0; x < POD_CROSS; ++x) {
            for (n = 0, i = 0; i < 4; ++i)
                for (j = 0; j < 4; ++j) {
                    int sx = x * 8 + 2 * j + 1, sy = y * 8 + 2 * i + 1;
                    d = pod_seg2(sx, sy, 16, 16, e, e);
                    if (pod_seg2(sx, sy, e, 16, 16, e) < d) d = pod_seg2(sx, sy, e, 16, 16, e);
                    if (d <= 49) ++n; /* a stroke 1.75 px wide */
                }
            px[y * POD_CROSS + x] = (unsigned)(n * 255 / 16) << 24 | POD_CHEV_RGB;
        }
    bitmap_unlock_buffer(b);
    return b;
}

void *m1_make_chevron(void) {
    unsigned *px;
    int x, y, i, j, n, d;
    void *b = bitmap_create_ex(POD_CHEV_W, POD_CHEV_H, POD_CHEV_W * 4, BITMAP_RGBA8888);
    if (!b) return (void *)0;
    px = (unsigned *)bitmap_lock_buffer_for_write(b);
    if (!px || bitmap_get_line_length(b) != POD_CHEV_W * 4) {
        if (px) bitmap_unlock_buffer(b);
        bitmap_destroy(b);
        return (void *)0;
    }
    for (y = 0; y < POD_CHEV_H; ++y)
        for (x = 0; x < POD_CHEV_W; ++x) {
            for (n = 0, i = 0; i < 4; ++i)
                for (j = 0; j < 4; ++j) {
                    int sx = x * 8 + 2 * j + 1, sy = y * 8 + 2 * i + 1;
                    d = pod_seg2(sx, sy, 14, 14, 68, 64);
                    if (pod_seg2(sx, sy, 68, 64, 14, 114) < d) d = pod_seg2(sx, sy, 68, 64, 14, 114);
                    if (d <= 64) ++n; /* half the stroke's width: 1 px */
                }
            px[y * POD_CHEV_W + x] = (unsigned)(n * 255 / 16) << 24 | POD_CHEV_RGB;
        }
    bitmap_unlock_buffer(b);
    return b;
}

/* One row of a shape: x .. x + w - 1 of row y of the canvas, in colour c, only when the row is inside the view (rows 0 .. view_h - 1). */
static void pod_fill_row(void *canvas, int view_h, int x, int y, int w, unsigned c) {
    if (w <= 0 || y < 0 || y >= view_h) return;
    ui_fill_color(canvas, c);
    canvas_fill_rect(canvas, x, y, w, 1);
}

void m1_capsule(void *canvas, int view_h, int x, int y, int w, int h, int r, unsigned c) {
    int i, top, bottom;
    unsigned a;
    if (r > h / 2) r = h / 2;
    if (r > w / 2) r = w / 2;
    if (r < 0) r = 0;
    /* the corner rows, from the outside in: the circle's chord on the row's middle, its ends smoothed by a pixel of partial cover */
    for (i = 0; i < r; ++i) {
        int dy = 2 * (r - i) - 1, inset, x0, f;
        inset = r * 256 - (int)(m1_isqrt((unsigned)(4 * r * r - dy * dy) << 16) / 2); /* in 1/256 px */
        x0 = inset >> 8, f = inset & 255;
        a = (unsigned)(255 - f);
        top = y + i, bottom = y + h - 1 - i;
        if (f) {
            unsigned edge = (c & 0x00ffffffu) | (((c >> 24) * a / 255) << 24);
            pod_fill_row(canvas, view_h, x + x0, top, 1, edge);
            pod_fill_row(canvas, view_h, x + w - 1 - x0, top, 1, edge);
            pod_fill_row(canvas, view_h, x + x0, bottom, 1, edge);
            pod_fill_row(canvas, view_h, x + w - 1 - x0, bottom, 1, edge);
            ++x0;
        }
        pod_fill_row(canvas, view_h, x + x0, top, w - 2 * x0, c);
        pod_fill_row(canvas, view_h, x + x0, bottom, w - 2 * x0, c);
    }
    top = y + r, bottom = y + h - r;
    if (top < 0) top = 0;
    if (bottom > view_h) bottom = view_h;
    if (bottom > top) {
        ui_fill_color(canvas, c);
        canvas_fill_rect(canvas, x, top, w, bottom - top);
    }
}

void m1_segmented(void *canvas, int view_h, int x, int y, int w, int h, int n, int sel, void *st_on, void *st_off,
                  const unsigned *const *label, const int *len) {
    m1_segmented_at(canvas, view_h, x, y, w, h, n, sel, sel * 256, st_on, st_off, label, len);
}

void m1_segmented_at(void *canvas, int view_h, int x, int y, int w, int h, int n, int sel, int pos, void *st_on,
                     void *st_off, const unsigned *const *label, const int *len) {
    int seg, k, rect[4], last, tw, lo, hi;
    if (n < 1) return;
    seg = (w - 2 * SEG_PAD) / n, last = w - 2 * SEG_PAD - (n - 1) * seg;
    pos = pos<0 ? 0 : pos>(n - 1) * 256 ? (n - 1) * 256 : pos;
    lo = pos / 256, hi = (pos + 255) / 256; /* the segments the thumb is over */
    tw = pos <= (n - 2) * 256
             ? seg
             : seg + (last - seg) * (pos - (n - 2) * 256) / 256; /* (the last segment takes the rest) */
    m1_capsule(canvas, view_h, x, y, w, h, h / 2, SEG_TRACK);
    m1_capsule(canvas, view_h, x + SEG_PAD + pos * seg / 256, y + SEG_PAD, tw, h - 2 * SEG_PAD, (h - 2 * SEG_PAD) / 2,
               SEG_THUMB);
    /* a short hairline between two segments that are both unselected (none next to the thumb) */
    for (k = 1; k < n; ++k)
        if (k - 1 != sel && k != sel && k - 1 != hi && k != lo && y + h / 4 >= 0 && y + h - h / 4 <= view_h) {
            ui_fill_color(canvas, SEG_SEP);
            canvas_fill_rect(canvas, x + SEG_PAD + k * seg, y + h / 4, 1, h / 2);
        }
    /* the labels, each centred in its segment: the selected one on the thumb in the dark ink */
    for (k = 0; k < n; ++k) {
        void *st = k == (pos + 128) / 256 ? st_on : st_off; /* (the label the thumb is mostly over) */
        int tw;
        widget_prepare_text_style(st, canvas);
        tw = m1_text_w(st, label[k]);
        rect[0] = x + SEG_PAD + k * seg + (seg - tw) / 2, rect[1] = y + (h - SEG_LABEL_H) / 2, rect[2] = tw + 2,
        rect[3] = SEG_LABEL_H;
        if (len[k] > 0 && rect[1] >= 0 && rect[1] + SEG_LABEL_H <= view_h)
            canvas_draw_text_in_rect(canvas, label[k], (unsigned)len[k], rect);
    }
}

/* s appended to out (capacity size); 0 when it does not all fit, the part that fit stays. */
int m1_cat(char *out, unsigned size, const char *s) {
    unsigned o = strlen(out), k;
    for (k = 0; s[k]; ++k) {
        if (o + 1 >= size) return 0;
        out[o++] = s[k];
    }
    out[o] = 0;
    return 1;
}

unsigned m1_isqrt(unsigned v) {
    unsigned r = 0, bit = 1u << 30;
    while (bit > v) bit >>= 2;
    while (bit) {
        if (v >= r + bit)
            v -= r + bit, r = (r >> 1) + bit;
        else
            r >>= 1;
        bit >>= 2;
    }
    return r;
}

void *m1_asset_rgba(void *win, const char *name, unsigned w, unsigned h, int pm) {
    static const unsigned char at[4][4] = BITMAP_RGBA_AT;
    unsigned bitmap[32], format, x, y, ok = 0, *out, stride;
    const unsigned char *data;
    void *bmp = (void *)0;
    memset(bitmap, 0, sizeof bitmap);
    if (widget_load_image(win, name, bitmap)) return bmp;
    format = (unsigned)(*(unsigned short *)((char *)bitmap + BITMAP_FORMAT)) - 1u;
    data =
        format < 4 && bitmap[0] == w && bitmap[1] == h ? bitmap_lock_buffer_for_read(bitmap) : (const unsigned char *)0;
    if (data) {
        stride = bitmap_get_line_length(bitmap);
        bmp = bitmap_create_ex(w, h, w * 4, BITMAP_RGBA8888);
        out = bmp ? (unsigned *)bitmap_lock_buffer_for_write(bmp) : (unsigned *)0;
        if (out) {
            for (y = 0; y < h; ++y) {
                const unsigned char *s = data + y * stride;
                for (x = 0; x < w; ++x, s += 4) {
                    unsigned r = s[at[format][0]], g = s[at[format][1]], b = s[at[format][2]], a = s[at[format][3]];
                    if (pm) r = (r * a + 127) / 255, g = (g * a + 127) / 255, b = (b * a + 127) / 255;
                    out[y * w + x] = r | g << 8 | b << 16 | a << 24;
                }
            }
            ok = 1;
            bitmap_unlock_buffer(bmp);
        }
        bitmap_unlock_buffer(bitmap);
    }
    widget_unload_image(win, bitmap);
    if (!ok && bmp) bitmap_destroy(bmp), bmp = (void *)0;
    return bmp;
}

/* 1 while dialog_quit(dialog) would not close this dialog: it isn't opened (stage 3), or a dialog sits above it, whose own modal loop is the one running (dialog_quit
 * quits the innermost loop). A plain window above runs no loop of its own and does not count. One walk of the window manager's windows from the top. */
int m1_dialog_waits(void *dialog) {
    void *wm = window_manager();
    unsigned i = wm ? widget_count_children(wm) : 0;
    while (i--) {
        void *w = widget_get_child(wm, i);
        if (w == dialog) break;
        if (widget_is_dialog(w)) return 1;
    }
    return widget_get_prop_int(dialog, "stage", 0) != WINDOW_STAGE_OPENED;
}

/* The message toast's close (docs/modules/overlays.md "Message toast close", payload hook 51). Stock's one-shot callback calls dialog_quit(toast) once: with a modal dialog
 * opened over the toast (the Control Center, for one) that quits the dialog on top's loop instead, or does nothing when the toast isn't opened, and the toast
 * stays for good. Ours closes the toast only when m1_dialog_waits says it can; otherwise it asks again after the same interval. The timer is the toast's
 * widget timer, so it ends with the toast. */
/* The banner's motion (a compact toast, docs/modules/overlays.md "Compact message"): props m1_bn_t (the start, | 1), m1_bn_o (1 going out) and m1_bn_tm (1 while this
 * timer runs). In: from MSG_BN_HIDE px above the screen to MSG_BN_Y, opacity with it. Out: back up, fading, then dialog_quit once m1_dialog_waits lets it. */
int m1_msginfo_tick(const void *timer);
static int m1_banner_tick(const void *timer) {
    void *d = *(void *const *)((const char *)timer + TIMER_CTX);
    unsigned dt = time_now_ms() - (unsigned)widget_get_prop_int(d, "m1_bn_t", 0), e;
    int hid = -widget_get_prop_int(d, "h", 0) - MSG_BN_HIDE, x = (SCREEN_W - MSG_W) / 2;
    if ((int)dt < 0) dt = 0;
    if (!widget_get_prop_int(d, "m1_bn_o", 0)) {
        e = m1_ease_out(dt, MSG_BN_IN_MS);
        widget_set_opacity(d, e >= 256 ? 255 : e * 255 / 256);
        widget_move(d, x, hid + (MSG_BN_Y - hid) * (int)e / 256);
        if (e < 256) return RET_REPEAT;
        widget_set_prop_int(d, "m1_bn_tm", 0);
        return RET_REMOVE;
    }
    if (dt >= MSG_BN_OUT_MS) {
        widget_set_opacity(d, 0);
        widget_move(d, x, hid);
        if (m1_dialog_waits(
                d)) { /* (a dialog over it, the Control Center: up and gone, the close asked again at MSG_BN_WAIT_MS, not every frame) */
            widget_set_prop_int(d, "m1_bn", 0);
            if (!widget_add_timer(d, m1_msginfo_tick, MSG_BN_WAIT_MS)) return RET_REPEAT;
            widget_set_prop_int(d, "m1_bn_tm", 0);
            return RET_REMOVE;
        }
        widget_set_prop_int(d, "m1_bn_tm", 0);
        dialog_quit(d, 0);
        return RET_REMOVE;
    }
    e = dt * 256 / MSG_BN_OUT_MS, e = e * e / 256; /* ease in */
    widget_set_opacity(d, (256 - e) * 255 / 256);
    widget_move(d, x, MSG_BN_Y + (hid - MSG_BN_Y) * (int)e / 256);
    return RET_REPEAT;
}

static int m1_banner_go(void *d, int out) {
    widget_set_prop_int(d, "m1_bn_o", out);
    widget_set_prop_int(d, "m1_bn_t", (int)(time_now_ms() | 1));
    if (widget_get_prop_int(d, "m1_bn_tm", 0)) return 1;
    if (!widget_add_timer(d, m1_banner_tick, M1_FADE_MS)) return 0;
    widget_set_prop_int(d, "m1_bn_tm", 1);
    return 1;
}

__attribute__((noinline)) int m1_msginfo_tick(const void *timer) {
    void *dialog = *(void *const *)((const char *)timer + TIMER_CTX);
    if (m1_dialog_waits(dialog)) return RET_REPEAT;
    if (widget_get_prop_int(dialog, "m1_bn", 0) && m1_banner_go(dialog, 1))
        return RET_REMOVE; /* the banner goes up first; its tick quits */
    dialog_quit(dialog, 0);
    return RET_REMOVE;
}

/* The compact toast (docs/modules/overlays.md "Compact message"): a toast of stock's one- or two-line kind (its labels where stock's init puts them, nothing else in it) is
 * resized round its lines and centred, on a card of that height. Anything else (the A/B kind, a label elsewhere) keeps stock's 260 x 180 box. */
static int m1_msg_line(void *w, int y) {
    return w && widget_get_prop_int(w, "y", -1) == y && widget_get_prop_int(w, "h", 0) == MSG_LINE_H &&
           widget_get_prop_int(w, "w", 0) == MSG_W;
}

__attribute__((noinline)) int m1_msginfo_compact(void *dialog) {
    static const char *const prop[3] = {"style:normal:bg_image", "style:disable:bg_image", "style:focused:bg_image"};
    unsigned n = widget_count_children(dialog), i;
    void *a = n ? widget_get_child(dialog, 0) : (void *)0, *b = n == 2 ? widget_get_child(dialog, 1) : (void *)0;
    int h;
    if (n == 1 && m1_msg_line(a, MSG_Y1))
        h = MSG_H1;
    else if (n == 2 && m1_msg_line(a, MSG_Y2A) && m1_msg_line(b, MSG_Y2B))
        h = MSG_H2;
    else
        return 0;
    widget_move(a, 0, MSG_PAD);
    if (b) widget_move(b, 0, MSG_PAD + MSG_LINE_H + MSG_GAP);
    for (i = 0; i < 3; ++i) widget_set_prop_str(dialog, prop[i], h == MSG_H1 ? "pod_msg_card1" : "pod_msg_card2");
    widget_set_prop_str(dialog, "self_layout", h == MSG_H1 ? MSG_LAYOUT1 : MSG_LAYOUT2);
    widget_resize(dialog, MSG_W, h);
    widget_move(dialog, (SCREEN_W - MSG_W) / 2, -h - MSG_BN_HIDE); /* above the screen: the banner drops in */
    return 1;
}

unsigned m1_msginfo_timer(void *dialog, int (*stock_cb)(const void *), unsigned ms) {
    (void)stock_cb; /* always 0x478a68, stock's close (MSGINFO_PINS) */
    if (m1_msginfo_compact(
            dialog)) { /* a banner: it drops in from the top (before its first paint: the init runs before the toast's loop) */
        widget_set_opacity(dialog, 0);
        widget_set_prop_int(dialog, "m1_bn", 1);
        if (!m1_banner_go(dialog, 0))
            widget_set_opacity(dialog, 255),
                widget_move(dialog, (SCREEN_W - MSG_W) / 2, MSG_BN_Y); /* no timer: in place at once */
    } else
        m1_card_in(dialog); /* stock's box fades in as a card */
    return widget_add_timer(dialog, m1_msginfo_tick, ms);
}
