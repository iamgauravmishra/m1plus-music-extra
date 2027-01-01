/* The frosted glass (patch/ccfrost.c, docs/modules/pulldown.md "Backdrop"): constants the payload and the tests share, and the glass the Volume page puts over the page beneath.
 *
 * Copyright (c) 2026 Xin. MIT licence (see LICENSE).
 */
#pragma once

#define WM_HIGHLIGHTER \
    0x2bc /* window_manager_t: the dialog highlighter (window_manager_default_snap_prev_window @0x694f10: lw s6, 0x2bc(wm)) */
#define HL_IMG \
    0x10 /* dialog_highlighter_t: its bitmap_t (dialog_highlighter_set_bg @0x6a7cb4 copies one in at +0x10) */
#define BITMAP_DATA 0x14 /* bitmap_t: the pixels' buffer (the picture's identity: a new one at every open) */
#define CCF_BGRA8888 \
    3 /* the 32-bit formats blurred: RGBA8888 (1) and BGRA8888 (3), alpha the last byte; ABGR / ARGB (alpha first) are left sharp */
#define CCF_DS 4 /* the downsample: 4 x 4 blocks */
#define CCF_R 3 /* each pass: a box of 2 * CCF_R + 1 taps per axis (upstream's) */
#define CCF_TAPS (2 * CCF_R + 1)
#define CCF_PASSES 3 /* three passes: close to a Gaussian (upstream's) */
#define CCF_TRIES \
    2 /* the pictures one opening may ask for: the first and one more (a take that fails is not retried on every paint) */

/* The glass's strength: the blurred page keeps CCF_DIM / 256 of its distance from the tint (black, or Light Mode's paper): dimmed by upstream's 112 / 255, all of it.
 * The panel (CCF_PANEL) over it keeps the captions (#B0B0B0) at 4.5:1 or more over a white page. */
#define CCF_DIM 144
#define EVT_MOVE_DONE 0x116 /* widget_move's event after the move (@0x6712a0: addiu v0, zero, 0x116) */
#define CCF_PANEL \
    0x8c000000u /* the panel's colour over the glass (color_t: black at 55 %; the asset's 92 % stays where there is no glass) */
#define CCF_TEXT_H 340 /* the rows measured: the panel's (the dialog's height) */

void cc_frost_bind(void *dlg);

/* The shared glass (the Volume page, patch/volume.c): gl_copy makes a bitmap of ours with b's pixels (0: no memory, a format the blur does not take); gl_frost blurs b in place and moves it toward the
 * tint t (one channel value: the tint is neutral) as above, over the rows y0 .. y1 - 1, and answers k (0: not done, b unchanged); gl_draw draws rows sy .. sy + h - 1 of the pictures at canvas y dy, the sharp one
 * whole (none at a 255) and the glass over it at alpha a (0 .. 255). */
void *gl_copy(void *b);
int gl_frost(void *b, int y0, int y1, unsigned t, int kmax, int vmax);
void gl_draw(void *canvas, void *sharp, void *glass, unsigned a, int sy, int dy, int w, int h);
/* A float's bits (soft-float argument) as 0 .. 255 of 1.0. */
unsigned gl_f255(unsigned bits);
