/* M1+ Music DR tag: the dynamic range a track's tags carry, for the VU page's status line (docs/modules/vu.md "DR").
 *
 * Copyright (c) 2026 Xin. MIT licence (see LICENSE).
 *
 * dr_tag(path) reads the DR that foobar2000's DR Meter writes into a file: the field DYNAMIC RANGE, else ALBUM DYNAMIC RANGE (the name in any case, its spaces and underscores left out, so
 * DYNAMICRANGE and DYNAMIC_RANGE too; DR and ALBUM DR as well), as a whole number 0 .. 99 ("9", "DR9", "DR 9"; "9.6" rounds to 10). Where it looks:
 *   FLAC   the VORBIS_COMMENT block
 *   Ogg    the comment packet of Vorbis, Opus or Ogg FLAC, across its pages
 *   ID3v2  2.2, 2.3 and 2.4, TXXX in all four text encodings: at the start of the file (MP3, and before FLAC), in WAV (an id3 or ID3 chunk), AIFF and DFF (an ID3 chunk) and DSF (its metadata
 *          pointer)
 *   MP4    moov / udta / meta / ilst: the freeform ---- items (M4A, ALAC)
 *   APEv2  at the end of the file, before an ID3v1 tag (WavPack, Monkey's Audio, Musepack, MP3)
 * -1: neither field, a file that cannot be read, one of 2 GB or more (lseek is 32-bit), another format. Only the tags are read, never the audio, through one DT_BUF window that lseek moves; a field
 * is passed by its length (a picture is never read: an Ogg packet's pages are passed by their lacing).
 */
#include "offsets.inc"
#include "stock.h"
#include "entries.h"

#define DT_BUF 2048
#define DT_FIELD 48 /* the bytes of a field looked at: "ALBUM DYNAMIC RANGE=" and its number fit */
#define DT_APE_ITEM 300 /* an APEv2 item's header, a key of up to 255 bytes and its value's start */

typedef struct {
    int fd;
    unsigned size; /* the file's */
    unsigned at, n; /* the window holds the file's bytes [at, at + n) */
    int dr[2]; /* the track's DR and the album's found so far, -1 none */
    unsigned char b[DT_BUF];
} dt_t;

/* The bytes of a field list: contiguous (FLAC), or an Ogg packet's run on its page, going on on the next page when the run ends with lacing 255. */
typedef struct {
    unsigned at, left; /* the next byte, the bytes of the run from it */
    unsigned next; /* Ogg: the page after this one */
    int more; /* Ogg: the packet goes on there */
} dt_run;

static unsigned dt_be(const unsigned char *p, int n) {
    unsigned v = 0;
    while (n-- > 0) v = v << 8 | *p++;
    return v;
}

static unsigned dt_le(const unsigned char *p, int n) {
    unsigned v = 0;
    p += n;
    while (n-- > 0) v = v << 8 | *--p;
    return v;
}

static unsigned dt_syncsafe(const unsigned char *p) {
    return (unsigned)(p[0] & 0x7f) << 21 | (unsigned)(p[1] & 0x7f) << 14 | (unsigned)(p[2] & 0x7f) << 7 | (p[3] & 0x7f);
}

static int dt_is(const unsigned char *p, const char *s) {
    while (*s)
        if (*p++ != (unsigned char)*s++) return 0;
    return 1;
}

/* n (at most DT_BUF) bytes of the file at off, in the window (moved there when they are not in it); 0 past the end or on a read error. Valid until the next call. */
static const unsigned char *dt_get(dt_t *f, unsigned off, unsigned n) {
    int r;
    if (n > DT_BUF || off > f->size || n > f->size - off) return 0;
    if (off < f->at || off - f->at + n > f->n) {
        f->n = 0;
        if (lseek(f->fd, (long)off, 0) != (long)off) return 0;
        r = read(f->fd, f->b, DT_BUF);
        if (r < (int)n) return 0;
        f->at = off, f->n = (unsigned)r;
    }
    return f->b + (off - f->at);
}

/* ---- the field */
/* A field's name: 1 the track's DR, 2 the album's, 0 another. */
static int dt_key(const unsigned char *k, unsigned n) {
    char s[20];
    unsigned i, j = 0;
    for (i = 0; i < n; ++i) {
        unsigned c = k[i];
        if (c == ' ' || c == '_') continue;
        if (j + 1 >= sizeof s) return 0;
        s[j++] = (char)(c >= 'a' && c <= 'z' ? c - 32 : c);
    }
    s[j] = 0;
    return !strcmp(s, "DYNAMICRANGE") || !strcmp(s, "DR")             ? 1
           : !strcmp(s, "ALBUMDYNAMICRANGE") || !strcmp(s, "ALBUMDR") ? 2
                                                                      : 0;
}

/* A field's value: blanks, an optional "DR", blanks, the number, rounded at its first decimal; -1 for anything else or 100 and more. */
static int dt_value(const unsigned char *v, unsigned n) {
    unsigned i = 0;
    int d = -1;
    while (i < n && v[i] == ' ') ++i;
    if (i + 1 < n && (v[i] | 32) == 'd' && (v[i + 1] | 32) == 'r') i += 2;
    while (i < n && v[i] == ' ') ++i;
    while (i < n && v[i] >= '0' && v[i] <= '9' && d < 100) d = (d < 0 ? 0 : d * 10) + v[i++] - '0';
    if (d >= 0 && i + 1 < n && (v[i] == '.' || v[i] == ',') && v[i + 1] >= '5' && v[i + 1] <= '9') ++d;
    return d >= 0 && d < 100 ? d : -1;
}

/* The first field of each kind with a number counts. */
static void dt_pair(dt_t *f, const unsigned char *k, unsigned kn, const unsigned char *v, unsigned vn) {
    int w = dt_key(k, kn), d;
    if (!w || f->dr[w - 1] >= 0) return;
    d = dt_value(v, vn);
    if (d >= 0) f->dr[w - 1] = d;
}

/* ---- Vorbis comments (FLAC, Ogg) */
/* The Ogg page at off: the run of the packet that starts its body (a packet begun on an earlier page when cont, which the page must say) is its lacing up to the first value under 255. 0: none. */
static int dt_page(dt_t *f, dt_run *r, unsigned off, int cont) {
    const unsigned char *h = dt_get(f, off, 27);
    unsigned n, i, run = 0, all = 0, more = 1;
    if (!h || !dt_is(h, "OggS") || (cont && !(h[5] & 1))) return 0;
    n = h[26];
    if (!(h = dt_get(f, off + 27, n))) return 0;
    for (i = 0; i < n; ++i) {
        all += h[i];
        if (more) run += h[i], more = h[i] == 255;
    }
    r->at = off + 27 + n, r->left = run, r->next = off + 27 + n + all, r->more = (int)more;
    return 1;
}

/* n bytes of the run into out (out 0: passed over); 0 when the run ends first. */
static int dt_take(dt_t *f, dt_run *r, unsigned char *out, unsigned n) {
    while (n) {
        unsigned k;
        if (!r->left) {
            if (!r->more || !dt_page(f, r, r->next, 1)) return 0;
            continue;
        }
        k = n < r->left ? n : r->left;
        if (out) {
            const unsigned char *p = dt_get(f, r->at, k);
            if (!p) return 0;
            memcpy(out, p, k);
            out += k;
        }
        r->at += k, r->left -= k, n -= k;
    }
    return 1;
}

/* The vendor, the count, then each field: its length and "NAME=value" (the first DT_FIELD bytes looked at). */
static void dt_vorbis(dt_t *f, dt_run *r) {
    unsigned char b[DT_FIELD];
    unsigned n, len, k, i;
    if (!dt_take(f, r, b, 4) || !dt_take(f, r, 0, dt_le(b, 4)) || !dt_take(f, r, b, 4)) return;
    for (n = dt_le(b, 4); n && f->dr[0] < 0; --n) {
        if (!dt_take(f, r, b, 4)) return;
        len = dt_le(b, 4), k = len < sizeof b ? len : sizeof b;
        if (!dt_take(f, r, b, k)) return;
        for (i = 0; i < k && b[i] != '='; ++i) {
        }
        if (i < k) dt_pair(f, b, i, b + i + 1, k - i - 1);
        if (!dt_take(f, r, 0, len - k)) return;
    }
}

/* FLAC: the metadata blocks after "fLaC" at off, up to the VORBIS_COMMENT block (type 4) or the last. */
static void dt_flac(dt_t *f, unsigned off) {
    for (off += 4;;) {
        const unsigned char *h = dt_get(f, off, 4);
        dt_run r;
        if (!h) return;
        if ((h[0] & 0x7f) == 4) {
            r.at = off + 4, r.left = dt_be(h + 1, 3), r.next = 0, r.more = 0;
            dt_vorbis(f, &r);
            return;
        }
        if (h[0] & 0x80) return;
        off += 4 + dt_be(h + 1, 3);
    }
}

/* Ogg at off: the first page holds the identification header alone, the second starts the comment packet ("\3vorbis", "OpusTags", or Ogg FLAC's VORBIS_COMMENT block header). */
static void dt_ogg(dt_t *f, unsigned off) {
    unsigned char b[8];
    const unsigned char *id;
    dt_run r;
    int kind;
    if (!dt_page(f, &r, off, 0) || !(id = dt_get(f, r.at, 8))) return;
    kind = dt_is(id, "\1vorbis") ? 7 : dt_is(id, "OpusHead") ? 8 : dt_is(id, "\177FLAC") ? 4 : 0;
    if (!kind || !dt_page(f, &r, r.next, 0) || !dt_take(f, &r, b, (unsigned)kind)) return;
    if (kind == 7 ? dt_is(b, "\3vorbis") : kind == 8 ? dt_is(b, "OpusTags") : (b[0] & 0x7f) == 4) dt_vorbis(f, &r);
}

/* ---- ID3v2 */
/* A TXXX frame's first bytes: the encoding, the description, the value; in UTF-16 each string may start with its byte order mark. unsync: a 0 after each 0xff is left out first (2.4). */
static void dt_txxx(dt_t *f, unsigned off, unsigned n, int unsync) {
    unsigned char raw[2 * DT_FIELD], t[DT_FIELD];
    const unsigned char *p;
    unsigned i, j = 0, k = 0, enc, be, m = n < sizeof raw ? n : sizeof raw;
    if (m < 2 || !(p = dt_get(f, off, m))) return;
    for (i = 0; i < m; ++i)
        if (!(unsync && i && p[i - 1] == 0xff && !p[i])) raw[j++] = p[i];
    enc = raw[0], be = enc == 2;
    if (enc > 3) return;
    for (i = 1; i < j && k < sizeof t;) {
        unsigned c;
        if (enc == 1 || enc == 2) {
            if (i + 1 >= j) break;
            c = be ? (unsigned)raw[i] << 8 | raw[i + 1] : (unsigned)raw[i + 1] << 8 | raw[i];
            i += 2;
            if (c == 0xfeff || c == 0xfffe) { /* a byte order mark: as read, or the other order */
                be ^= c == 0xfffe;
                continue;
            }
        } else
            c = raw[i++];
        t[k++] = (unsigned char)(c < 0x80 ? c : '?');
    }
    for (i = 0; i < k && t[i]; ++i) {
    }
    if (i < k) dt_pair(f, t, i, t + i + 1, k - i - 1);
}

/* The ID3v2 tag at off: its TXXX frames (2.2: TXX). The offset after the tag, off when there is none. A tag unsynchronised as a whole (2.2, 2.3) or compressed (2.2) is passed over, as is a
 * compressed or encrypted frame. */
static unsigned dt_id3(dt_t *f, unsigned off) {
    const unsigned char *h = dt_get(f, off, 10);
    unsigned ver, flags, o, end, hl;
    if (!h || !dt_is(h, "ID3") || h[3] < 2 || h[3] > 4) return off;
    ver = h[3], flags = h[5], end = off + 10 + dt_syncsafe(h + 6), hl = ver == 2 ? 6 : 10, o = off + 10;
    if ((flags & 0x80 && ver < 4) || (flags & 0x40 && ver == 2)) return end + (flags & 0x10 ? 10 : 0);
    if (flags & 0x40) { /* the extended header: 2.3 its size after these 4 bytes, 2.4 its whole size, synchsafe */
        if (!(h = dt_get(f, o, 4))) return end;
        o += ver == 3 ? 4 + dt_be(h, 4) : dt_syncsafe(h);
    }
    while (f->dr[0] < 0 && o < end && end - o >= hl) {
        unsigned size, fl, skip = 0;
        if (!(h = dt_get(f, o, hl)) || !h[0]) break; /* (0: the padding) */
        size = ver == 2 ? dt_be(h + 3, 3) : ver == 3 ? dt_be(h + 4, 4) : dt_syncsafe(h + 4);
        if (size > end - o - hl) break;
        fl = ver == 2 ? 0 : h[9];
        if (ver == 2 ? dt_is(h, "TXX") : dt_is(h, "TXXX")) {
            if (ver == 3) /* compressed 0x80, encrypted 0x40, a group byte 0x20 */
                skip = fl & 0xc0 ? size : fl & 0x20 ? 1 : 0;
            else if (ver == 4) /* a group byte 0x40, compressed 0x08, encrypted 0x04, a data length 0x01 */
                skip = fl & 0x0c ? size : (fl & 0x40 ? 1 : 0) + (fl & 0x01 ? 4 : 0);
            if (skip < size) dt_txxx(f, o + hl + skip, size - skip, ver == 4 && (fl & 0x02 || flags & 0x80));
        }
        o += hl + size;
    }
    return end + (flags & 0x10 ? 10 : 0);
}

/* ---- containers */
/* RIFF (kind 0: little-endian sizes), FORM (1: big-endian) and FRM8 (2: 64-bit big-endian) chunks from off, each padded to an even size: the ID3v2 tag in the chunk id3 / ID3. */
static void dt_chunks(dt_t *f, unsigned off, int kind) {
    for (;;) {
        unsigned hl = kind == 2 ? 12 : 8, size;
        const unsigned char *h = dt_get(f, off, hl);
        if (!h) return;
        if ((h[0] | 32) == 'i' && (h[1] | 32) == 'd' && h[2] == '3' && h[3] == ' ') {
            dt_id3(f, off + hl);
            return;
        }
        size = kind == 0 ? dt_le(h + 4, 4) : kind == 1 ? dt_be(h + 4, 4) : dt_be(h + 4, 4) ? ~0u : dt_be(h + 8, 4);
        if (size > f->size - off - hl) return;
        off += hl + size + (size & 1);
    }
}

/* The MP4 box at *off before end: its type, its contents [*at, *to); *off moves past it. 0: none (a box of 4 GB or more is not followed). */
static int dt_box(dt_t *f, unsigned *off, unsigned end, unsigned char *type, unsigned *at, unsigned *to) {
    const unsigned char *h = *off < end && end - *off >= 8 ? dt_get(f, *off, 8) : 0;
    unsigned size, hl = 8;
    if (!h) return 0;
    memcpy(type, h + 4, 4);
    size = dt_be(h, 4);
    if (size == 1) {
        if (end - *off < 16 || !(h = dt_get(f, *off, 16)) || dt_be(h + 8, 4)) return 0;
        size = dt_be(h + 12, 4), hl = 16;
    } else if (!size)
        size = end - *off; /* to the end */
    if (size < hl || size > end - *off) return 0;
    *at = *off + hl, *to = *off + size, *off += size;
    return 1;
}

/* The first box of type t in [*at, *to), its contents then in [*at, *to). */
static int dt_find(dt_t *f, unsigned *at, unsigned *to, const char *t) {
    unsigned char type[4];
    unsigned off = *at, end = *to;
    while (dt_box(f, &off, end, type, at, to))
        if (dt_is(type, t)) return 1;
    return 0;
}

/* MP4: moov / udta / meta / ilst, each freeform item (----) by its name and data (after its type and locale). */
static void dt_mp4(dt_t *f) {
    unsigned char type[4], key[DT_FIELD];
    unsigned a = 0, b = f->size, o, e;
    const unsigned char *h;
    if (!dt_find(f, &a, &b, "moov") || !dt_find(f, &a, &b, "udta") || !dt_find(f, &a, &b, "meta") ||
        !(h = dt_get(f, a, 8)))
        return;
    if (!dt_is(h + 4, "hdlr")) a += 4; /* a full box: its version and flags first (QuickTime's meta has none) */
    if (!dt_find(f, &a, &b, "ilst")) return;
    for (o = a, e = b; f->dr[0] < 0 && dt_box(f, &o, e, type, &a, &b);) {
        unsigned na = a, nb = b, da = a, db = b, kn, vn;
        if (!dt_is(type, "----") || !dt_find(f, &na, &nb, "name") || !dt_find(f, &da, &db, "data") || nb - na < 4 ||
            nb - na - 4 > sizeof key || db - da < 8)
            continue;
        kn = nb - na - 4, vn = db - da - 8;
        if (!(h = dt_get(f, na + 4, kn))) continue;
        memcpy(key, h, kn);
        if (vn > DT_FIELD) vn = DT_FIELD;
        if ((h = dt_get(f, da + 8, vn)) != 0) dt_pair(f, key, kn, h, vn);
    }
}

/* APEv2 at the end of the file, before an ID3v1 tag: its text items (the tag's size counts its items and footer, not a header). */
static void dt_ape(dt_t *f) {
    const unsigned char *p;
    unsigned end = f->size, n, o, size;
    if (end >= 128 && (p = dt_get(f, end - 128, 3)) && dt_is(p, "TAG")) end -= 128;
    if (end < 32 || !(p = dt_get(f, end - 32, 32)) || !dt_is(p, "APETAGEX")) return;
    size = dt_le(p + 12, 4), n = dt_le(p + 16, 4);
    if (size < 32 || size > end) return;
    o = end - size, end -= 32;
    while (n-- && f->dr[0] < 0 && o < end) {
        unsigned left = end - o, w = left < DT_APE_ITEM ? left : DT_APE_ITEM, kl, vn;
        if (w < 9 || !(p = dt_get(f, o, w))) return;
        vn = dt_le(p, 4);
        for (kl = 8; kl < w && p[kl]; ++kl) {
        }
        if (kl >= w || vn > left - kl - 1) return;
        if (!(p[4] & 6))
            dt_pair(f, p + 8, kl - 8, p + kl + 1, vn < w - kl - 1 ? vn : w - kl - 1); /* flags bits 1-2: 0 text */
        o += kl + 1 + vn;
    }
}

int dr_tag(const char *path) {
    dt_t f;
    const unsigned char *h, *p;
    unsigned off;
    long size;
    f.at = f.n = 0, f.dr[0] = f.dr[1] = -1;
    f.fd = open(path, 0, 0);
    if (f.fd < 0) return -1;
    size = lseek(f.fd, 0, 2);
    if (size > 0) {
        f.size = (unsigned)size;
        off = dt_id3(&f, 0);
        if ((h = dt_get(&f, off, 12)) != 0) {
            if (dt_is(h, "fLaC"))
                dt_flac(&f, off);
            else if (dt_is(h, "OggS"))
                dt_ogg(&f, off);
            else if (dt_is(h, "RIFF") && dt_is(h + 8, "WAVE"))
                dt_chunks(&f, off + 12, 0);
            else if (dt_is(h, "FORM") && (dt_is(h + 8, "AIFF") || dt_is(h + 8, "AIFC")))
                dt_chunks(&f, off + 12, 1);
            else if (dt_is(h, "FRM8"))
                dt_chunks(&f, off + 16, 2);
            else if (dt_is(h, "DSD ")) { /* DSF: the metadata chunk's offset at 20, 64 bits */
                if ((p = dt_get(&f, off + 20, 8)) != 0 && !dt_le(p + 4, 4) && dt_le(p, 4)) dt_id3(&f, dt_le(p, 4));
            } else if (dt_is(h + 4, "ftyp"))
                dt_mp4(&f);
        }
        if (f.dr[0] < 0) dt_ape(&f);
    }
    close(f.fd);
    return f.dr[0] >= 0 ? f.dr[0] : f.dr[1];
}
