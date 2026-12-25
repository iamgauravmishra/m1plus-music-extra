/* M1+ Music EQ compare (docs/modules/peq.md "Compare"): hold an EQ page's graph to hear the music flat at the level the EQ plays at, and let go to hear the EQ again.
 *
 * Copyright (c) 2026 Xin. MIT licence (see LICENSE).
 *
 * No player change: the compare is a record like any other. The start copies the record that plays to PEQ_CMP_FILE, then saves over PEQ_STATE a preset of the same bands at
 * 0 dB (each band the identity), the same balance and, as a fixed preamp, the cut the EQ makes at 48 kHz (its file's Preamp, its 10-Band fixed cut, or Auto's own), and has
 * the player reread it (set_equalizer_value: the 20 ms crossfade of any reload). The end saves the copy back, removes it and has the player reread. The copy is the guard:
 * the release, an abort, the window leaving the front or going (the page calls peq_cmp_left / peq_cmp_gone from its own handlers), a dark screen (the hold timer looks every PEQ_CMP_MS), and at the next start a copy left by a power
 * loss (peq_cmp_recover from Home's start) all put it back; an output switch while comparing files the copy, not the flat record, under the old output (peq_cmp_take,
 * patch/peqout.c). peq_safe_cut is the distortion warning's sum (Auto's cut against a hand-set preamp). Nothing happens with stock's Equalizer off, the kill switch, a record that cannot be read or a copy that cannot be written.
 */
#include "offsets.inc"
#include "stock.h"
#include "common.h"
#include "i18n.h"
#include "peq.h"
#include "peqpage.h"
#include "peqcmp.h"

#define PEQ_CMP_FILE PEQ_STATE_DIR "/playback-eq-compare"

#define PC_SLOTS 2 /* the pages that can be open together: the 10-Band editor and a Preset page */

static struct {
    struct {
        void *win, *graph, *label;
        void (*shown)(int on);
        const char *file; /* the preset page's file: it compares only while that preset plays; NULL any */
    } at[PC_SLOTS];
    int cur; /* the slot the hold is on, -1 none */
    unsigned timer; /* the hold, then the dark-screen watch (a widget timer on that slot's graph) */
    int on; /* the flat record plays (the copy is PEQ_CMP_FILE) */
    volatile int taken; /* an output switch took the copy (peq_cmp_take): the end puts nothing back */
} pc __attribute__((section(".scratch")));

static void pc_notify(void) {
    if (*(volatile unsigned char *)EQ_FLAG) set_equalizer_value(*(volatile int *)EQ_MODE);
}

/* The preset s plays as (its own, or the 10-Band EQ's ten bands) at 0 dB, its balance kept, with the cut it makes at 48 kHz as a fixed preamp. */
static void pc_flat(const peq_state *s, peq_preset *out) {
    peq_preset p;
    double g;
    int i;
    if (s->mode == PEQ_FILE)
        p = s->preset;
    else
        peq_tenband(&p, s->gain, s->preamp);
    *out = p;
    p.balance = 0; /* (the cut alone: the balance stays in the flat preset as it is) */
    g = peq_preamp_gain(&p, 48000);
    out->preamp = g > 0 ? 2 * pp_db10(g) : 0;
    if (out->preamp > 0) out->preamp = 0;
    if (out->preamp < -60) out->preamp = -60;
    out->automatic = 0;
    for (i = 0; i < out->count && i < PEQ_BANDS; ++i) out->bands[i].gain = 0;
}

/* The flat record plays in place of the EQ's; 1 when it does. file: only while that preset plays. */
static int pc_start(const char *file) {
    peq_state s, flat;
    if (pc.on || !*(volatile unsigned char *)EQ_FLAG || access(PEQ_KILL, F_OK) == 0 || !peq_state_load(&s)) return 0;
    if (file && (s.mode != PEQ_FILE || strcmp(s.name, file))) return 0; /* (another preset plays) */
    flat = s;
    flat.mode = PEQ_FILE;
    pc_flat(&s, &flat.preset);
    pc.taken = 0;
    if (peq_state_save_to(PEQ_CMP_FILE, &s) != 0) return 0;
    if (peq_state_save(&flat) != 0) {
        unlink(PEQ_CMP_FILE);
        return 0;
    }
    pc.on = 1;
    pc_notify();
    return 1;
}

/* The EQ's own record back from the copy (none, or one an output switch took: nothing). */
static void pc_restore(void) {
    peq_state s;
    if (peq_state_load_from(PEQ_CMP_FILE, &s) && peq_state_save(&s) != 0)
        return; /* (the copy stays: the next start puts it back) */
    unlink(PEQ_CMP_FILE);
    pc_notify();
}

static void pc_end(void) {
    int k = pc.cur;
    if (k < 0 || k >= PC_SLOTS) return;
    if (pc.timer && pc.at[k].graph) widget_remove_timer(pc.at[k].graph, pc.timer);
    pc.timer = 0, pc.cur = -1;
    if (!pc.on) return;
    pc.on = 0;
    if (!pc.taken) pc_restore();
    pc.taken = 0;
    if (pc.at[k].label) widget_set_text_utf8(pc.at[k].label, "");
    if (pc.at[k].shown) pc.at[k].shown(0);
}

/* The hold: PEQ_CMP_MS after the press the flat record plays; from then every PEQ_CMP_MS a dark screen ends it. */
static int pcmp_tick(const void *timer) {
    int k = pc.cur;
    (void)timer;
    if (k < 0 || k >= PC_SLOTS || !pc.at[k].win || !pc.timer) return RET_REMOVE;
    if (!pc.on) {
        if (!m1_screen_lit() || !pc_start(pc.at[k].file)) {
            pc.timer = 0, pc.cur = -1;
            return RET_REMOVE;
        }
        if (pc.at[k].label) widget_set_tr_text(pc.at[k].label, "Flat at the same level");
        if (pc.at[k].shown) pc.at[k].shown(1);
        return RET_REPEAT;
    }
    if (m1_screen_lit()) return RET_REPEAT;
    pc.timer = 0; /* (removed by the return) */
    pc_end();
    return RET_REMOVE;
}

static int pc_slot(void *w, int graph) {
    int k;
    for (k = 0; w && k < PC_SLOTS; ++k)
        if ((graph ? pc.at[k].graph : pc.at[k].win) == w) return k;
    return -1;
}

static int pc_on_down(void *ctx, void *e) {
    int k = pc_slot(ctx, 1);
    (void)e;
    if (k < 0 || pc.on || pc.timer) return RET_OK;
    pc.timer = widget_add_timer(ctx, pcmp_tick, PEQ_CMP_MS);
    if (pc.timer) pc.cur = k;
    return RET_OK;
}

static int pc_on_up(void *ctx, void *e) {
    (void)e;
    if (pc.cur >= 0 && pc_slot(ctx, 1) == pc.cur) pc_end();
    return RET_OK;
}

void peq_cmp_left(void *win) {
    if (pc.cur >= 0 && pc_slot(win, 0) == pc.cur) pc_end();
}

void peq_cmp_gone(void *win) {
    int k = pc_slot(win, 0);
    if (k < 0) return;
    if (k == pc.cur) pc_end();
    memset(&pc.at[k], 0, sizeof pc.at[k]);
}

void peq_cmp_bind(void *win, void *graph, void *label, void (*shown)(int on), const char *file) {
    int k;
    if (!win || !graph) return;
    if (!pc.at[0].win && !pc.at[1].win) pc.cur = -1; /* (the first page: nothing held) */
    for (k = 0; k < PC_SLOTS && pc.at[k].win && pc.at[k].win != win; ++k) {
    }
    if (k == PC_SLOTS) return; /* (no slot: this page has no compare) */
    if (k == pc.cur) pc_end();
    pc.at[k].win = win, pc.at[k].graph = graph, pc.at[k].label = label, pc.at[k].shown = shown, pc.at[k].file = file;
    if (!widget_on(graph, EVT_POINTER_DOWN, pc_on_down, graph) || !widget_on(graph, EVT_POINTER_UP, pc_on_up, graph) ||
        !widget_on(graph, EVT_POINTER_ABORT, pc_on_up, graph))
        memset(&pc.at[k], 0, sizeof pc.at[k]); /* (a handler bound finds no page of ours: it does nothing) */
}

int peq_cmp_on(void) { return pc.on; }

int peq_safe_cut(const peq_preset *p, double set) {
    peq_preset a = *p;
    double need, g;
    int cut;
    a.automatic = 1, a.balance = 0;
    g = peq_preamp_gain(&a, 48000);
    need = g > 0 && g < 1 ? -2 * pp_db10(g) : 0; /* (Auto's cut, dB: 0 with nothing to cut) */
    if (need - -set <= PEQ_WARN_DB) return -1; /* (the preamp cuts enough, within the margin) */
    cut = (int)need;
    if (cut < need) ++cut; /* (whole dB, up: at least Auto's cut) */
    if (cut > PEQ_CMP_CUT_MAX) cut = PEQ_CMP_CUT_MAX;
    return cut > -set + 1e-9 ? cut : -1; /* (nothing safer that the Preamp page offers) */
}

int peq_cmp_take(peq_state *out) {
    if (!peq_state_load_from(PEQ_CMP_FILE, out)) return 0;
    unlink(PEQ_CMP_FILE);
    pc.taken = 1;
    return 1;
}

void peq_cmp_recover(void) {
    peq_state s;
    if (access(PEQ_CMP_FILE, F_OK) != 0) return;
    if (!peq_state_load_from(PEQ_CMP_FILE, &s)) { /* a damaged copy: ignored */
        unlink(PEQ_CMP_FILE);
        return;
    }
    pc_restore();
}
