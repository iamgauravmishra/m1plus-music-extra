/* The parallax push of our pages' slides (docs/modules/boot.md "M1+ page slides"; the look after upstream M1+ Music 1.14, MIT, imfing): as a page of ours slides in from the
 * right, the page beneath drifts left a third as far (PP_PAR_DIV), and back in on its Back.
 *
 * No hook. pp_boot (from home_boot) registers the window animator "m1_push" with stock's factory (window_animator_factory_register, the public way AWTK adds an animator);
 * M1_PUSH names it, and only our pages' hints do (patch/common.c m1_slide_in, m1_back: M1_SLIDE when it is not registered, the kill switch included). Its creator makes stock's
 * slide_left (window_animator_slide_left_create: the same timing, the same page coming in, the same end) and gives it a copy of slide_left's vtable whose draw_prev is
 * pp_draw_prev: stock's overlap draw of the page beneath (window_animator_overlap_default_draw_prev: its picture prev_img onto the lcd), moved left by percent x w / 3. A slide's
 * percent rises 0 .. 1 on the open and falls 1 .. 0 on the close (window_animator_update), and the coming page is (1 - percent) x w from the left, so the page beneath is in its
 * place whenever the page is out of view. The settings windows keep stock's slide_left (their hint is in their assets, tools/mod_boot.py ANIM). Pinned: PAGEPUSH_PINS. */
#include "offsets.inc"
#include "stock.h"
#include "home.h"
#include "entries.h"

typedef struct {
    float x, y, w, h;
} pp_rectf; /* AWTK's rectf_t */

static struct {
    unsigned vt[WA_VT_WORDS]; /* slide_left's vtable with our draw_prev (filled at the first push) */
    int on;
} pp __attribute__((section(".scratch")));

int pp_ready(void) { return pp.on; }

/* The page beneath, percent x w / 3 to the left: the part of its picture that is on screen then (the strip on the right is under the coming page). */
static int pp_draw_prev(void *wa) {
    void *win = *(void **)((char *)wa + WA_PREV_WIN), *canvas = *(void **)((char *)wa + WA_CANVAS), *lcd;
    float r = *(float *)((char *)wa + WA_RATIO), p = *(float *)((char *)wa + WA_PERCENT);
    int x, y, w, h, dx;
    pp_rectf s, d;
    if (!win || !canvas || !(lcd = *(void **)((char *)canvas + CANVAS_LCD))) return RET_OK;
    x = *(int *)((char *)win + W_X), y = *(int *)((char *)win + W_Y), w = *(int *)((char *)win + W_W),
    h = *(int *)((char *)win + W_H);
    if (w <= 0 || h <= 0) return RET_OK;
    p = p < 0.0f ? 0.0f : p > 1.0f ? 1.0f : p;
    dx = (int)(p * (float)w / PP_PAR_DIV + 0.5f);
    if (dx >= w) dx = w - 1;
    s.x = (float)(x + dx) * r, s.y = (float)y * r, s.w = (float)(w - dx) * r, s.h = (float)h * r;
    d.x = (float)x, d.y = (float)y, d.w = (float)(w - dx), d.h = (float)h;
    lcd_draw_image(lcd, (char *)wa + WA_PREV_IMG, &s, &d);
    return RET_OK;
}

/* The factory's creator for "m1_push": stock's slide_left, with our vtable. A slide_left whose vtable is not the one pinned stays stock's. */
static void *pp_create(int open, void *args) {
    void *wa = window_animator_slide_left_create(open, args);
    const unsigned *vt = wa ? *(const unsigned **)((char *)wa + WA_VT) : (const unsigned *)0;
    unsigned i;
    if (!vt || (unsigned)vt != WA_SLIDE_LEFT_VT) return wa;
    if (!pp.vt[0]) {
        for (i = 0; i < WA_VT_WORDS; ++i) pp.vt[i] = vt[i];
        pp.vt[WA_VT_DRAW_PREV] = (unsigned)pp_draw_prev;
    }
    *(const unsigned **)((char *)wa + WA_VT) = pp.vt;
    return wa;
}

/* home_boot: the animator registered once. Nothing with the kill switch. */
void pp_boot(void) {
    void *f;
    if (pp.on || access(KILL_SD, F_OK) == 0) return;
    f = window_animator_factory();
    pp.on = f && window_animator_factory_register(f, PP_NAME, (void *)pp_create) == RET_OK;
}
