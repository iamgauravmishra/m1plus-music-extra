/* M1+ Music All Presets page (patch/peqlib.c, docs/modules/peq.md "All Presets page"): the search field, Get from AutoEq and New Preset, then the card's preset files
 * in one A-Z list.
 *
 * Copyright (c) 2026 Xin. MIT licence (see LICENSE).
 */
#pragma once

#include "peq.h"

/* patch/peq_ui.c: the .txt presets of PEQ_DIR, sorted by name, at most max of them into names (the first ones); *total (when not null)
 * counts every one. 0 while the card is out. */
int peq_list(char (*names)[PEQ_NAME], int max, int *total, const char *q);
int peq_name_holds(const char *file, const char *q);

/* patch/peq_ui.c: Delete Preset's delete (after its confirm): the file is unlinked, and when it was the preset that plays the record
 * points at the 10-Band EQ and stock's Equalizer goes off. 0 when the file cannot be removed. */
int peq_delete(const char *file);

/* patch/m1plus.c: opens the Presets page from the Equalizer page's link (1 once it is opening). */
int peqlib_open(void);

/* patch/m1plus.c open_page: the page's window is up. Fills it from the card; a page that is not our asset is left as it is. */
void peqlib_opened(void *win);
/* patch/m1plus.c open_page: the New Preset page (Empty Preset, Copy 10-Band EQ) is up. */
void peqnew_opened(void *win);

/* patch/peq_ui.c: the Equalizer page (the switch, the curve that plays, Presets, Edit 10-Band EQ) and its Presets page (10-Band EQ and the presets used last). */
void peq_opened(void *win);
void peqpick_opened(void *win);
/* The preset the record plays, as the page names it, or the 10-Band EQ's curve key. */
int peq_playing_name(char *buf, unsigned size);
