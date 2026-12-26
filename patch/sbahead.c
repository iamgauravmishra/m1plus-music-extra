/* Navidrome fetches ahead (docs/modules/subsonic.md "Fetch ahead"): while a server queue plays, the next FA_AHEAD songs that would stream are fetched to the card, one at a time, and their queue
 * rows then play the copy (pod_queue_local), so a Wi-Fi drop between songs does not stop the music.
 *
 * Copyright (c) 2026 Xin. MIT licence (see LICENSE).
 *
 * It starts only once the playing song has played on for FA_SETTLE_MS (its stream is under way, and the player's buffer is full), never in Battery Saver, with the kill switch, without Wi-Fi, a
 * card or a server, or while the radio plays. The copies are FA_DIR/<id>.<suffix>: at most FA_FILES, FA_MAX_KB in all, and the card keeps SBA_RESERVE_KB free. A copy no queue row holds is
 * deleted (before each fetch, and once a minute); a copy a row holds is kept, so Previous and a replay play it too. They are not downloads: not in dl.idx, not scanned into the library.
 *
 * Threads: fa_watch runs on the UI thread (sba_stream_watch, about once a second); the fetch is one detached worker (patch/m1job.h), one file at a time. The worker reads its message and writes
 * fa.res_* last, then res_new; the UI thread reads them after res_new and posts again only after it has. fa.stop is the UI thread's; the transfer hook (fa_xfer) reads it.
 */
#include "offsets.inc"
#include "stock.h"
#include "common.h"
#include "covercache.h"
#include "home.h"
#include "radio.h"
#include "sbapi.h"
#include "sbnet.h"
#include "curlopts.h"
#include "m1job.h"
#include "sbahead.h"

#define FA_NAME 96 /* <id>.<suffix> with ".part" */
#define FA_KEEP (FA_FILES * 2) /* copies a queue may hold at once that are kept */

typedef struct {
    m1_msg_t m;
    char id[SBA_ID], suffix[SBA_SUFFIX];
    unsigned size;
} fa_msg_t;

static struct {
    m1_job_t job;
    sbn_sink_t *volatile sink; /* the worker's transfer, while one runs */
    volatile int stop; /* the UI thread: end the running transfer */
    volatile int res_new; /* the worker: a fetch ended (res_rc, res_id); the UI thread clears it */
    int res_rc;
    char res_id[SBA_ID];
    /* the UI thread's */
    int posted; /* a fetch is out and its result not yet taken */
    int want_rid; /* the row it is for */
    char fetch[FA_NAME]; /* <id>.<suffix> of that fetch: its .part and its file are the worker's */
    char fail_id[FA_AHEAD][SBA_ID]; /* fetches that failed: not tried again while the same song plays */
    unsigned fails;
    int key, sec; /* the playing row (REC_ID) and its second at the last look */
    unsigned at, steady, swept;
} fa __attribute__((section(".scratch")));

static int fa_id_ok(const char *id) {
    unsigned i;
    for (i = 0; id[i]; ++i)
        if (!((id[i] >= 'a' && id[i] <= 'z') || (id[i] >= 'A' && id[i] <= 'Z') || (id[i] >= '0' && id[i] <= '9') ||
              id[i] == '-' || id[i] == '_'))
            return 0;
    return i > 0 && i < 64;
}

static int fa_suffix_ok(const char *s) {
    unsigned i;
    for (i = 0; s[i]; ++i)
        if (!((s[i] >= 'a' && s[i] <= 'z') || (s[i] >= '0' && s[i] <= '9'))) return 0;
    return i > 0 && i < 8;
}

/* FA_DIR/<id>.<suffix> into out: 0 when the id or suffix is not one a file name may carry. */
static int fa_path(char *out, unsigned cap, const char *id, const char *suffix) {
    if (!fa_id_ok(id) || !fa_suffix_ok(suffix)) return 0;
    return snprintf(out, cap, FA_DIR "/%s.%s", id, suffix) < (int)cap;
}

int fa_is_path(const char *p) { return p && sbn_prefix(p, FA_DIR "/"); }

int fa_busy(void) { return fa.posted; }

int fa_xfer(void *sink) { return sink && sink == (void *)fa.sink && (fa.stop || saver_hold()); }

/* ---- the worker ---- */
static int fa_fetch(const fa_msg_t *m) {
    sbn_server_t srv;
    char base[SBA_URL], user[SBA_TEXT], auth[SBA_TEXT], url[SBA_URL + 128], final[FA_NAME + 40], part[FA_NAME + 48],
        identity[SBN_IDENTITY];
    unsigned kb = 0;
    int g = sba_guard(), resumable = -1, rc;
    sbn_sink_t *sink;
    if (g) return g;
    if (fa.stop || saver_hold()) return SBA_CANCELLED;
    if (sba_net_open(base, sizeof base, user, sizeof user, auth, sizeof auth) != SBA_OK) return SBA_NOCONF;
    if (!m1_card_mounted() || !fa_path(final, sizeof final, m->id, m->suffix) ||
        snprintf(part, sizeof part, "%s.part", final) >= (int)sizeof part)
        return SBA_STORAGE;
    mkdir(SBA_DIR, 0755);
    mkdir(FA_DIR, 0755);
    if (!m1_free_kb("/mnt/mmc", &kb) || kb <= SBA_RESERVE_KB + (m->size >> 10)) return SBA_CARDFULL;
    srv.base = base, srv.user = user, srv.auth = auth;
    if (sbn_url(url, sizeof url, srv, "download", m->id, (const char *)0)) return SBA_STORAGE;
    if (!(sink = (sbn_sink_t *)calloc(1, sizeof *sink))) return SBA_MEM;
    sbn_sink_reset(sink);
    sink->keep_abort = 1; /* (a fetch stopped for the Wi-Fi, Gapless or Battery Saver goes on from its byte later) */
    if (snprintf(identity, sizeof identity, "%s\n%s\n%s", base, user, m->id) >= (int)sizeof identity) identity[0] = 0;
    fa.sink = sink;
    rc = sbn_download(url, part, final, FA_DIR, identity[0] ? identity : (const char *)0, sink, &resumable) == 1
             ? SBA_OK
             : SBA_NET; /* (a partial file with the server's ETag is kept: the next try asks for the rest) */
    fa.sink = (sbn_sink_t *)0;
    if (rc != SBA_OK && (fa.stop || sink->curl_result == CURLE_ABORTED_BY_CALLBACK)) rc = SBA_CANCELLED;
    sbn_sink_free(sink);
    free(sink);
    return rc;
}

static void *fa_main(void *arg) {
    (void)arg;
    for (;;) {
        fa_msg_t *m = (fa_msg_t *)m1_job_first(&fa.job);
        if (!m) {
            if (m1_job_end(&fa.job)) return (void *)0;
            continue;
        }
        fa.res_rc = fa_fetch(m);
        memcpy(fa.res_id, m->id, SBA_ID);
        __sync_synchronize();
        fa.res_new = 1;
        m1_job_done(&fa.job);
        free(m);
    }
}

/* ---- the UI thread ---- */
typedef struct {
    char name[FA_KEEP][FA_NAME];
    unsigned n;
} fa_held_t;

static void fa_hold(const char *path, void *ctx) {
    fa_held_t *h = (fa_held_t *)ctx;
    const char *name = path + sizeof FA_DIR; /* (after the slash) */
    unsigned i;
    if (strlen(name) >= FA_NAME) return;
    for (i = 0; i < h->n; ++i)
        if (!strcmp(h->name[i], name)) return;
    if (h->n < FA_KEEP) memcpy(h->name[h->n++], name, strlen(name) + 1);
}

/* The next FA_AHEAD streams' copy names, held too: a copy or a partial one of a song still to come stays (a queue loaded again, Shuffle, an edit) and is used or continued, not fetched again. */
static void fa_hold_next(fa_held_t *h) {
    int rid[FA_AHEAD];
    unsigned n = pod_queue_streams_after(rid, FA_AHEAD), i;
    sba_track_t *t = n ? (sba_track_t *)calloc(1, sizeof *t) : (sba_track_t *)0;
    char path[FA_NAME + 40];
    for (i = 0; t && i < n; ++i)
        if (sba_rec_row(rid[i], t) && fa_path(path, sizeof path, t->id, t->suffix)) fa_hold(path, h);
    free(t);
}

/* A held name, or its partial file and that file's resume record (<name>.part, <name>.part.etag). */
static int fa_held_name(const fa_held_t *h, const char *name) {
    unsigned i, k;
    for (i = 0; i < h->n; ++i) {
        k = strlen(h->name[i]);
        if (sbn_prefix(name, h->name[i]) && (!name[k] || sbn_prefix(name + k, ".part"))) return 1;
    }
    return 0;
}

/* The copies no queue row holds and no song to come is fetched as are deleted (the one being fetched is left to the worker). *files and *kb: what stays. 0 when the folder could not be read (none: 1, nothing). */
static int fa_sweep(unsigned *files, unsigned *kb) {
    fa_held_t *h;
    void *d;
    char *ent, path[FA_NAME + 40];
    *files = 0, *kb = 0;
    if (!(d = opendir(FA_DIR))) return 1;
    if (!(h = (fa_held_t *)calloc(1, sizeof *h))) {
        closedir(d);
        return 0;
    }
    pod_queue_paths(FA_DIR "/", fa_hold, h);
    fa_hold_next(h);
    while ((ent = readdir(d)) != (char *)0) {
        const char *name = ent + 11; /* struct dirent: d_type at 10 (a file, or unknown), d_name at 11 */
        int held;
        int fd;
        long len;
        if ((ent[10] != 8 && ent[10] != 0) || snprintf(path, sizeof path, FA_DIR "/%s", name) >= (int)sizeof path)
            continue;
        held = fa_held_name(h, name);
        if (!held) {
            if (!(fa.posted && sbn_prefix(name, fa.fetch))) unlink(path);
            continue;
        }
        fd = open(path, O_RDONLY, 0);
        len = fd >= 0 ? lseek(fd, 0, 2) : 0;
        if (fd >= 0) close(fd);
        ++*files;
        *kb += len > 0 ? (unsigned)len >> 10 : 0;
    }
    closedir(d);
    free(h);
    return 1;
}

/* A fetch's end: its copy goes into the queue rows that stream that song. */
static void fa_take(void) {
    char path[FA_NAME + 40];
    sba_track_t *t;
    if (!fa.res_new) return;
    __sync_synchronize();
    if (fa.res_rc == SBA_OK) {
        if ((t = (sba_track_t *)calloc(1, sizeof *t)) && sba_rec_row(fa.want_rid, t) && !strcmp(t->id, fa.res_id) &&
            fa_path(path, sizeof path, t->id, t->suffix))
            pod_queue_local(fa.want_rid, path);
        free(t);
    } else if (fa.res_rc != SBA_CANCELLED)
        memcpy(fa.fail_id[fa.fails++ % FA_AHEAD], fa.res_id, SBA_ID);
    fa.res_new = 0, fa.posted = 0, fa.stop = 0, fa.fetch[0] = 0;
}

/* A row with REC_ID rid streams after the next one too (a song twice in the queue): its copy is still of use. */
static int fa_held_later(int rid) {
    int r[FA_AHEAD];
    unsigned n = pod_queue_streams_after(r, FA_AHEAD), i;
    for (i = 0; i < n; ++i)
        if (r[i] == rid) return 1;
    return 0;
}

static int fa_failed(const char *id) {
    unsigned i;
    for (i = 0; i < FA_AHEAD; ++i)
        if (!strcmp(fa.fail_id[i], id)) return 1;
    return 0;
}

static int fa_allowed(void) {
    return !home_off() && !saver_on() && sba_configured() && get_wifisignal() > 0 && m1_card_mounted() &&
           !rd_owns_bar();
}

/* The playing row has played on for FA_SETTLE_MS: its stream is under way. */
static int fa_settled(unsigned now) {
    void *rec = mclGetPlayStatus() == FA_PLAYING ? cc_playing() : (void *)0;
    int sec = 0, len = 0, key = rec ? I(rec, REC_ID) : 0;
    if (rec && !mclGetPlayTime(&sec, &len)) rec = (void *)0;
    if (!rec || !sba_rec_track(key)[0]) {
        fa.steady = 0, fa.key = 0;
        return 0;
    }
    if (key != fa.key)
        fa.steady = 0, fa.fails = 0, memset(fa.fail_id, 0, sizeof fa.fail_id);
    else if (sec > fa.sec)
        fa.steady += now - fa.at;
    else if (sec < fa.sec)
        fa.steady = 0;
    fa.key = key, fa.sec = sec, fa.at = now;
    return fa.steady >= FA_SETTLE_MS;
}

void fa_watch(unsigned now) {
    int rid[FA_AHEAD];
    unsigned n, i, files, kb;
    fa_take();
    if (now - fa.swept >= FA_SWEEP_MS || !fa.swept) { /* (a queue that let go of its copies; a sign-out) */
        fa.swept = now ? now : 1;
        fa_sweep(&files, &kb);
    }
    if (!fa_allowed()) {
        if (fa.posted) fa.stop = 1;
        fa.steady = 0;
        return;
    }
    if (fa.posted && !fa.stop && fa.want_rid && fa.want_rid == pod_queue_preloaded() && !fa_held_later(fa.want_rid))
        fa.stop = 1; /* gapless opened the next song's stream first: its copy would not be used */
    if (!fa_settled(now) || fa.posted) return;
    n = pod_queue_streams_after(rid, FA_AHEAD);
    for (i = 0; i < n; ++i) {
        sba_track_t *t = (sba_track_t *)calloc(1, sizeof *t);
        char path[FA_NAME + 40];
        fa_msg_t *m;
        int fd;
        if (!t) return;
        if (!sba_rec_row(rid[i], t) || sba_is_dsd(t->suffix) || !fa_path(path, sizeof path, t->id, t->suffix) ||
            fa_failed(t->id) || (t->size && (t->size >> 10) > FA_MAX_KB)) {
            free(t);
            continue;
        }
        if ((fd = open(path, O_RDONLY, 0)) >=
            0) { /* fetched already (an earlier queue's, or a song twice in this one) */
            close(fd);
            pod_queue_local(rid[i], path);
            free(t);
            continue;
        }
        fa.swept = now ? now : 1;
        if (!fa_sweep(&files, &kb) || files >= FA_FILES || kb + (t->size >> 10) > FA_MAX_KB ||
            !(m = (fa_msg_t *)calloc(1, sizeof *m))) {
            free(t);
            return;
        }
        memcpy(m->id, t->id, SBA_ID);
        memcpy(m->suffix, t->suffix, SBA_SUFFIX);
        m->size = t->size;
        snprintf(fa.fetch, sizeof fa.fetch, "%s.%s", t->id, t->suffix);
        fa.want_rid = rid[i], fa.stop = 0, fa.res_new = 0, fa.posted = 1;
        free(t);
        if (m1_job_post(&fa.job, &m->m, fa_main) != 0) {
            free(m);
            fa.posted = 0, fa.fetch[0] = 0;
        }
        return;
    }
}
