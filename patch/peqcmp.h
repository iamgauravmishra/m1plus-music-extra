/* M1+ Music EQ compare (patch/peqcmp.c, docs/modules/peq.md "Compare"). Copyright (c) 2026 Xin. MIT licence (see LICENSE). */
#ifndef PEQCMP_H
#define PEQCMP_H
#include "peq.h"

/* A page's graph view holds to compare: held PEQ_CMP_MS, the EQ that plays is heard flat at its own level until the release; label (NULL: none) reads "Flat at the same level"
 * meanwhile, shown(1) / shown(0) (NULL: none) lets the page draw its graph flat and back. file: a Preset page's file (it compares only while that preset plays); NULL: any. */
void peq_cmp_bind(void *win, void *graph, void *label, void (*shown)(int on), const char *file);
/* The page's window left the front (the hold ends: the EQ back) / is going (and its slot is free). */
void peq_cmp_left(void *win);
void peq_cmp_gone(void *win);
/* 1 while the flat record plays. */
int peq_cmp_on(void);
/* patch/peqout.c, an output switch while comparing: the EQ's own record (the copy) into out, the compare ended without putting it back; 0 when none is held. */
int peq_cmp_take(peq_state *out);
/* The distortion warning (the 10-Band editor's region line, a Preset page's note): the cut in whole dB, up to PEQ_CMP_CUT_MAX, that keeps p's boosts from clipping at
 * 48 kHz (Auto's own sum, peq_preamp_gain), when the hand-set preamp set (dB, a cut is negative) cuts more than PEQ_WARN_DB less than that; -1 when it is enough. */
int peq_safe_cut(const peq_preset *p, double set);
/* Home's start: a copy a power loss left is put back as the record (a damaged one is removed). */
void peq_cmp_recover(void);
#endif
