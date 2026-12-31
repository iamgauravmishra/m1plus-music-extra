/* Pull for Search (docs/modules/gestures.md "Pull for Search"; after M1+ Music 1.14, MIT, imfing): on the Albums and Artists pages a list pulled down past its top
 * (the scroll_view's yoffset below 0: the soft ends of patch/scroll.c, or stock's own drag) shows a magnifier and "Search" in the strip above it, dim until the pull
 * reaches PULL_SEARCH_PX and white from there. A finger let go while the pull is past it opens the page's Search.
 *
 * No hook: the page calls pull_scroll from its own EVT_SCROLL handler (every change of the offset, the drag's and the spring back's). The scroll_view's pressed byte
 * tells the finger's moves from the spring back after the release: a pull past PULL_SEARCH_PX with the finger down arms; the first offset change with the finger
 * up while armed is the release. The hint is the scroll_view's own EVT_AFTER_PAINT, in its clip, over the strip above the content.
 */
#include "offsets.inc"
#include "stock.h"
#include "common.h"
#include "i18n.h"
#include "grid.h"
#include "pullsearch.h"

static int pull_on_paint(void *ctx, void *e) {
    pull_t *p = (pull_t *)ctx;
    void *canvas = e ? *(void **)((char *)e + EVENT_PAINT_CANVAS) : (void *)0;
    const char *s = TR("Search");
    unsigned gl[32], wide[24], n = 0, a; /* gl: a bitmap_t */
    int tw, gw = 0, gh = 0, x, y, rect[4], src[4], dst[4];
    if (!canvas || !p->sv || !p->st || p->pull < PULL_HINT_H || strlen(s) >= sizeof wide / sizeof *wide) return RET_OK;
    tw = m1_text_wn(p->st, 0, s, (unsigned)strlen(s));
    if (tw <= 0) return RET_OK;
    memset(gl, 0, sizeof gl);
    if (widget_load_image(p->sv, PULL_GLYPH, gl) == RET_OK && (int)gl[0] <= PULL_HINT_H && (int)gl[1] <= PULL_HINT_H)
        gw = (int)gl[0], gh = (int)gl[1];
    x = (SCREEN_W - (gw ? gw + PULL_GAP : 0) - tw) / 2, y = (p->pull - PULL_HINT_H) / 2;
    a = grid_alpha_push(canvas, p->pull >= PULL_SEARCH_PX ? 255 : PULL_DIM_A);
    if (gw) {
        src[0] = src[1] = 0, src[2] = gw, src[3] = gh;
        dst[0] = x, dst[1] = y + (PULL_HINT_H - gh) / 2, dst[2] = gw, dst[3] = gh;
        canvas_draw_image(canvas, gl, src, dst);
        x += gw + PULL_GAP;
    }
    tk_utf8_to_utf16_ex(s, (unsigned)strlen(s), wide, sizeof wide / sizeof *wide - 1);
    while (wide[n]) ++n;
    rect[0] = x, rect[1] = y, rect[2] = tw + 1, rect[3] = PULL_HINT_H;
    widget_prepare_text_style(p->st, canvas);
    canvas_draw_text_in_rect(canvas, wide, n, rect);
    grid_alpha_pop(canvas, a);
    return RET_OK;
}

int pull_bind(pull_t *p, void *sv, void *st) {
    memset(p, 0, sizeof *p);
    if (!sv || !widget_on(sv, EVT_AFTER_PAINT, pull_on_paint, p)) return -1;
    p->sv = sv, p->st = st;
    return 0;
}

int pull_scroll(pull_t *p) {
    int y, was = p->pull;
    if (!p->sv) return 0;
    y = I(p->sv, SC_YOFF);
    p->pull = y < 0 ? -y : 0;
    if (p->pull != was && (p->pull >= PULL_HINT_H || was >= PULL_HINT_H)) widget_invalidate_force(p->sv, (void *)0);
    if (!p->pull) {
        p->armed = 0;
        return 0;
    }
    if (B(p->sv, SC_PRESSED)) {
        p->armed = p->pull >= PULL_SEARCH_PX;
        return 0;
    }
    if (!p->armed) return 0;
    p->armed = 0;
    return 1;
}
