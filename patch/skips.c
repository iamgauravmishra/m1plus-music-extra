/* M1+ Music Learns from Skips (docs/modules/skips.md): a song skipped early comes up less in Daily Mix and Shuffle.
 *
 * Copyright (c) 2026 Xin. MIT licence (see LICENSE).
 *
 * The listening poll (patch/scrobble.c sc_leave) tells sk_note how a local song's play ended: left with Next in its first SK_EARLY_S seconds (the song after it in the
 * queue plays next: Previous, a jump back or a new queue is no skip), or heard to its end. A file that never played (no length: a failed file) is neither. A skip halves the
 * song's weight (SK_FLOOR % at least), an end gives SK_BACK % back; at 100 % the song is forgotten. The table is at most SK_MAX songs (a full table drops its highest
 * weight), sorted by path hash (cc_fnv of the card path: the tracks of one CUE image share theirs), kept in RAM after one read and on the card in SK_FILE:
 *   "SK1\n", the count (u32), count pairs (hash, percent: u32 each), an FNV-1a checksum of the pairs (u32)
 * written atomically (m1_card_write) after a change. A file of another size or checksum is ignored (no song has a weight then) and replaced at the next change.
 * Readers: sk_weight (Daily Mix's weights, patch/dailymix.c dm_weigh; Shuffle's order, patch/shuffle.c shuffle_load). Settings > Home Screen > Forget Skips: skips_clear.
 */
#include "offsets.inc"
#include "stock.h"
#include "common.h"
#include "covercache.h"
#include "home.h"
#include "skips.h"
#include "i18n.h"

#define SK_MAGIC 0x0a314b53u /* "SK1\n" */

static struct {
    int loaded; /* the card was read once */
    unsigned n;
    unsigned h[SK_MAX], w[SK_MAX];
} sk __attribute__((section(".scratch")));

static unsigned sk_mix(unsigned s, unsigned x) {
    unsigned b;
    for (b = 0; b < 4; ++b) s = (s ^ (x >> (8 * b) & 255u)) * 16777619u;
    return s;
}

static unsigned sk_sum(void) { /* the pairs' bytes as the file has them */
    unsigned s = FNV_SEED, i;
    for (i = 0; i < sk.n; ++i) s = sk_mix(sk_mix(s, sk.h[i]), sk.w[i]);
    return s;
}

static void sk_load(void) {
    unsigned n = 0, *b, c, i;
    if (sk.loaded) return;
    if (!m1_card_mounted()) return; /* looked at again once the card is there */
    sk.loaded = 1, sk.n = 0;
    b = (unsigned *)m1_read_file(SK_FILE, 12 + 8 * SK_MAX, &n);
    if (!b) return;
    c = n >= 12 ? b[1] : 0;
    if (n >= 12 && b[0] == SK_MAGIC && c <= SK_MAX && n == 12 + 8 * c) {
        for (i = 0; i < c; ++i) {
            unsigned h = b[2 + 2 * i], w = b[3 + 2 * i];
            if (w < SK_FLOOR || w >= 100 || (i && h <= sk.h[i - 1]))
                break; /* not sorted, or a weight out of range: damaged */
            sk.h[i] = h, sk.w[i] = w;
        }
        sk.n = i;
        if (i != c || b[2 + 2 * c] != sk_sum()) sk.n = 0;
    }
    free(b);
}

static int sk_save(void) {
    unsigned head[2], tail = sk_sum(), i, *body = calloc(2 * sk.n + 1, 4);
    int r;
    if (!body) return -1;
    for (i = 0; i < sk.n; ++i) body[2 * i] = sk.h[i], body[2 * i + 1] = sk.w[i];
    body[2 * sk.n] = tail;
    head[0] = SK_MAGIC, head[1] = sk.n;
    r = m1_card_write(CARD_DIR, SK_FILE, head, 8, body, 8 * sk.n + 4);
    free(body);
    return r < 0 ? -1 : 0;
}

/* The slot of hash h, or where it would go (*at). */
static int sk_find(unsigned h, unsigned *at) {
    unsigned lo = 0, hi = sk.n;
    while (lo < hi) {
        unsigned mid = (lo + hi) / 2;
        if (sk.h[mid] < h)
            lo = mid + 1;
        else
            hi = mid;
    }
    *at = lo;
    return lo < sk.n && sk.h[lo] == h;
}

unsigned sk_weight(unsigned h) {
    unsigned at;
    sk_load();
    return sk.n && sk_find(h, &at) ? sk.w[at] : 100u;
}

int sk_any(void) {
    sk_load();
    return sk.n != 0;
}

static void sk_drop(unsigned at) {
    for (; at + 1 < sk.n; ++at) sk.h[at] = sk.h[at + 1], sk.w[at] = sk.w[at + 1];
    --sk.n;
}

void sk_note(unsigned h, int skip) {
    unsigned at, w, i;
    int have;
    sk_load();
    if (!sk.loaded || !h) return;
    have = sk_find(h, &at);
    if (!skip) {
        if (!have) return; /* a song at 100 % heard to its end: nothing to change, nothing written */
        w = sk.w[at] + SK_BACK;
        if (w >= 100)
            sk_drop(at);
        else
            sk.w[at] = w;
    } else if (have) {
        w = sk.w[at] / 2;
        if (w < SK_FLOOR) w = SK_FLOOR;
        if (w == sk.w[at]) return;
        sk.w[at] = w;
    } else {
        if (sk.n == SK_MAX) { /* full: the song most nearly forgotten makes room */
            unsigned top = 0;
            for (i = 1; i < sk.n; ++i)
                if (sk.w[i] > sk.w[top]) top = i;
            sk_drop(top);
            sk_find(h, &at);
        }
        for (i = sk.n; i > at; --i) sk.h[i] = sk.h[i - 1], sk.w[i] = sk.w[i - 1];
        sk.h[at] = h, sk.w[at] = 50, ++sk.n;
    }
    sk_save();
}

void skips_clear(void) {
    sk_load();
    if (!m1_card_mounted() || (unlink(SK_FILE) != 0 && (sk.n = 0, sk_save()) != 0)) {
        pod_toast(TR("Can't forget skips"));
        return;
    }
    sk.loaded = 1, sk.n = 0;
    pod_toast(TR("Skips forgotten"));
}
