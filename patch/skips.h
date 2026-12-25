/* M1+ Music Learns from Skips (patch/skips.c, docs/modules/skips.md). Copyright (c) 2026 Xin. MIT licence (see LICENSE). */
#ifndef SKIPS_H
#define SKIPS_H
/* The song of path hash h (cc_fnv(FNV_SEED, path)): its weight in percent, SK_FLOOR .. 100 (100: never skipped, or forgotten). */
unsigned sk_weight(unsigned h);
/* Some song has a weight under 100. */
int sk_any(void);
/* A local song's play ended: skip 1 = Next early on, 0 = heard to its end. */
void sk_note(unsigned h, int skip);
/* Settings > Home Screen > Forget Skips: every weight back to 100, with a toast. */
void skips_clear(void);
#endif
