/* M1+ Music 10-Band editor: ten vertical sliders, the Curve page and the Preamp page (docs/modules/peq.md "10-Band EQ").
 *
 * Copyright (c) 2026 Xin. MIT licence (see LICENSE).
 *
 * The editor (ui/m1plus_tenband.bin, a cards page: tools/pod_pages.py TENBAND_PAGE) is opened by the Equalizer page's 10-Band EQ link row (patch/peq_ui.c). It shows the graph card of patch/peqpage.c (the ten bands at 48 kHz, no preamp;
 * the code is shared) under a Curve row (opens the Curve page) at the top, the slider card, a Preamp row (opens the Preamp page) and Reset. The state is the record (patch/peq.c peq_state): the editor loads it as the page opens and again each time it is
 * back in front (after the Curve or Preamp page), changes its copy and saves it with peq_commit (patch/peq_ui.c: the same save, stock-switch and gain command as a tap on a preset on the Equalizer page, which makes the player reread the
 * record, a 20 ms ramp). An edit makes the 10-Band EQ the mode that plays (a preset file that played is left; the Equalizer page's check follows).
 *
 * The sliders are one view (pod_sliders, TB_H high, the list's width) painted in its EVT_BEFORE_PAINT: the card bitmap with the ten tracks baked in (made once), a thumb bitmap blitted per column at the band's gain, and, while a column
 * is dragged or picked, a white pill bitmap behind its value; the ten values above and the ten frequencies under the columns are labels (children, painted over). The touch: a DOWN on the card takes the column under the finger (TB_COL_W wide,
 * clamped to the first and last) for the whole gesture and leaves the band where it is; once the finger has moved TB_SLOP px up or down, the band follows the move from where it was, TB_DRAG_PX px a 0.5 dB step (tenband_drag_step: fine,
 * never a jump to the finger), the range +-12 dB clamped. A gesture that never moved is a tap: it picks the band (its column lit as a dragged one; a tap on the picked band lets it go). The gesture is the view's alone: DOWN
 * grabs the touch at the window (widget_grab(win, view), as the A-Z rail of patch/azlist.c does), so the moves and the release reach the view wherever the finger goes and the page's scroll_view, which would otherwise read a vertical
 * drag as a scroll of the page, never sees them; as a second guard the scroll_view's yslidable is turned off for the gesture and back on at its end (the view's UP, ABORT and the window coming to the front). A touch outside the card
 * (the 10 px beside it) does nothing. The rest of the page scrolls as any cards page does.
 *
 * Cost of a drag: a step that changes the value sets the band, moves the thumb and the value label (cheap). The graph (peq_compile + 249 responses + one 300 x 170 bitmap) is made again at most every TB_GRAPH_MS, and the record is
 * saved and the player told at most every TB_SEND_MS (the player reads the record file on each gain command, so the sound follows; a save is the tmp file, fsync and rename), and once more at the gesture's end. Event times are
 * the pointer events' own (milliseconds). Nothing here runs at boot.
 *
 * A picked band: the panel at the bottom of the page (tb_pick: tools/pod_ui.py tenband_pick) shows its value and frequency between big - and + buttons (0.5 dB a press; held, again after TB_REP_FIRST ms, then every TB_REP_MS),
 * and the hardware volume keys move it instead of the volume (patch/volume.c vol_key_open asks tenband_volkey first). The pick goes with a tap on the band again, a touch anywhere but the slider card and the panel, the page leaving
 * the front, or TB_PICK_MS without a touch or a key (then the message "Volume buttons are volume again", when a volume key moved the band). The two timers (the idle one, the hold repeat) run only while a band is picked.
 *
 * The Curve page (a check on the current curve) and the Preamp page (Auto with its current cut in grey, then 0 dB .. -12 dB) save and go back on a tap. Reset on Custom asks first (the stock confirm "Reset 10-Band EQ?").
 */
#include "offsets.inc"
#include "stock.h"
#include "common.h"
#include "i18n.h"
#include "peq.h"
#include "peqpage.h"
#include "keyboard.h"
#include "tenband.h"
#include "home.h"
#include "entries.h"
#include "peqcmp.h"

#define MINUS "\xe2\x88\x92" /* U+2212: the sign of a cut */
#define DOT " \xc2\xb7 "
#define TB_GRAPH_MS 60 /* the graph is made again at most this often while a slider is dragged */
#define TB_MORPH_MS 250 /* a whole new curve (Curve page, Reset, another output) eases into place over this long */
#define TB_SEND_MS 150 /* the record is saved and the player told at most this often while a slider is dragged */
#define TB_GREY_VAL "#8A8A8A"
#define TB_PREAMP_ROWS 14 /* the Preamp page: Auto, then 0 .. -12 dB */
#define STEP_MAX (PEQ_GAIN_MAX * 2)

static struct {
    void *win, *sv, *graph, *gtop, *gbot, *view, *curve_row, *curve_val, *pre_row, *pre_val, *reset_row, *save_row;
    void *vlab[TB_COLS], *flab[TB_COLS], *region;
    signed char vwide[TB_COLS]; /* the value label is at the wide size (tb_value_label) */
    void *card, *thumb, *pill; /* bitmaps: the card with its tracks, one thumb, the value pill (none: no memory) */
    peq_state st;
    peq_graph g;
    int drag, dirty, last_graph, last_send, sent,
        slide; /* drag: the column being dragged, -1 none; slide: yslidable before the gesture */
    int graph_due;
    int need; /* the distortion warning: the cut a tap on the region line sets (peq_safe_cut), -1 none */
    m1_tap_t wtap; /* where a press on the warning began */
    float *
        mor; /* a morph's columns (heap, while it runs): GR_PW from (dB / range, the shape drawn when it began), GR_PW to (dB); NULL none */
    unsigned mt0, mtimer; /* its start (time_now_ms) and its widget timer on the graph view */
    int replaced; /* a drag has switched playback from a preset file to the 10-Band EQ (the message waits for the release) */
    int y0, s0, moved; /* the gesture: the DOWN's card y, the band's step then, whether it has moved past TB_SLOP */
    int pick, rep_dir,
        keyed; /* the picked band, -1 none; the held button's direction (-1, +1), 0 none; a volume key moved the pick */
    unsigned pick_timer, rep_timer; /* the idle timer of a pick; the hold repeat */
    void *pk, *pk_minus, *pk_plus, *pk_val, *pk_freq, *pk_hint; /* the pick panel */
} tb __attribute__((section(".scratch")));

static struct {
    void *win, *check[PEQ_CURVES];
    void *row[PEQ_CURVES];
} tc __attribute__((section(".scratch")));

static struct {
    void *win, *auto_val, *check[TB_PREAMP_ROWS];
    void *row[TB_PREAMP_ROWS];
    peq_state st;
} tp __attribute__((section(".scratch")));

/* ---------------------------------------------------------------------------
 * Numbers and texts
 */
/* A gain as the sliders show it, no unit: "+4.5", "-2.5" (U+2212), "0", "+12". */
static void tb_gain_text(char *out, unsigned size, float g) {
    int g10 = (int)(g * 10 + (g < 0 ? -0.5f : 0.5f)), a = g10 < 0 ? -g10 : g10;
    if (!g10)
        snprintf(out, size, "0");
    else if (a % 10)
        snprintf(out, size, "%s%d.%d", g10 < 0 ? MINUS : "+", a / 10, a % 10);
    else
        snprintf(out, size, "%s%d", g10 < 0 ? MINUS : "+", a / 10);
}

/* A fixed preamp as the pages show it: "0 dB", "-3 dB" (the value form "%d dB" with U+2212 before a cut). */
static void tb_cut_text(char *out, unsigned size, int cut) {
    char num[24];
    m1_fmt(num, sizeof num, TR("%d dB"), cut);
    snprintf(out, size, "%s%s", cut > 0 ? MINUS : "", num);
}

/* The preamp row's grey text: "Auto - 5.0 dB" (the cut the player makes at 48 kHz) or "-3 dB". */
static void tb_preamp_text(char *out, unsigned size, const peq_state *s) {
    if (s->preamp == PEQ_PREAMP_AUTO) {
        peq_preset p;
        peq_tenband(&p, s->gain, PEQ_PREAMP_AUTO);
        pp_preamp(out, size, &p);
    } else
        tb_cut_text(out, size, s->preamp);
}

/* The column under a card-relative x (the first and the last take what is beside them). */
__attribute__((used, retain)) /* the tests call it; the page's own calls may inline it */
int tenband_col(int x) {
    int c = x < TB_X0 ? -1 : (x - TB_X0) / TB_COL_W;
    return c < 0 ? 0 : c > TB_COLS - 1 ? TB_COLS - 1 : c;
}

/* The step a drag leaves the band at: from s0 (its step at the DOWN), dy px down (negative: up) at TB_DRAG_PX px a step, rounded to the nearest, clamped to +- STEP_MAX. */
__attribute__((used, retain)) int tenband_drag_step(int s0, int dy) {
    int d = dy >= 0 ? (dy + TB_DRAG_PX / 2) / TB_DRAG_PX : -((-dy + TB_DRAG_PX / 2) / TB_DRAG_PX), s = s0 - d;
    return s < -STEP_MAX ? -STEP_MAX : s > STEP_MAX ? STEP_MAX : s;
}

/* A gain's half-decibel step (the gains are on the grid: 0.5 dB). */
static int tb_step_of(float g) { return (int)(g * 2 + (g < 0 ? -0.5f : 0.5f)); }

static int tb_center_x(int c) {
    return TB_X0 + c * TB_COL_W + TB_COL_W / 2;
} /* the column's middle pixel (the card's x) */

/* ---------------------------------------------------------------------------
 * Bitmaps: the card with its tracks, a thumb, the value pill (one grey and one alpha a pixel, antialiased)
 */
static double tb_clamp(double v, double lo, double hi) { return v < lo ? lo : v > hi ? hi : v; }

/* Coverage of pixel (x, y) in a w x h rounded rectangle of radius r. */
double tb_cover(int x, int y, int w, int h, double r) {
    double dx = x + 0.5 - w / 2.0, dy = y + 0.5 - h / 2.0;
    dx = (dx < 0 ? -dx : dx) - (w / 2.0 - r), dy = (dy < 0 ? -dy : dy) - (h / 2.0 - r);
    if (dx < 0) dx = 0;
    if (dy < 0) dy = 0;
    return tb_clamp(r + 0.5 - __builtin_sqrt(dx * dx + dy * dy), 0, 1);
}

/* A w x h bitmap whose pixel is made by fn (the grey in the low byte, the alpha in the top one), baked for Light (pal_bake); none with no memory. */
void *tb_make(int w, int h, unsigned (*fn)(int x, int y, int w, int h)) {
    int x, y;
    unsigned *px;
    void *b = bitmap_create_ex(w, h, w * 4, BITMAP_RGBA8888);
    if (!b) return (void *)0;
    px = (unsigned *)bitmap_lock_buffer_for_write(b);
    if (!px || bitmap_get_line_length(b) != (unsigned)(w * 4)) {
        if (px) bitmap_unlock_buffer(b);
        bitmap_destroy(b);
        return (void *)0;
    }
    for (y = 0; y < h; ++y)
        for (x = 0; x < w; ++x) px[y * w + x] = fn(x, y, w, h);
    bitmap_unlock_buffer(b);
    pal_bake(b); /* (Light: flipped as the plates are; drawn with peq_blit_ui) */
    return b;
}

unsigned tb_px(double grey, double alpha) {
    return (unsigned)(alpha * 255 + 0.5) << 24 | (unsigned)(grey + 0.5) * 0x010101u;
}

/* The card: #1C1C1E with TB_R corners in the alpha and, per column, a track (a capsule TB_TRACK_W wide from +12 dB to -12 dB, grey 62). */
static unsigned tb_card_px(int x, int y, int w, int h) {
    double v = TB_CARD_GREY, a = 1;
    int c =
        (x - TB_X0) /
        TB_COL_W; /* (the one column whose track can reach this pixel: they are TB_COL_W apart, a track TB_TRACK_W wide) */
    if (x >= TB_X0 && c < TB_COLS) {
        double dx = x + 0.5 - (tb_center_x(c) + 0.5), r = TB_TRACK_W / 2.0, py = y + 0.5, y0 = TB_Y0,
               y1 = TB_Y0 + TB_SPAN;
        if (dx > -r - 1 && dx < r + 1 && py > y0 - r - 1 && py < y1 + r + 1) {
            double d;
            py = py < y0 ? y0 : py > y1 ? y1 : py; /* the nearest point of the track's axis */
            d = __builtin_sqrt(dx * dx + (y + 0.5 - py) * (y + 0.5 - py));
            v += (62 - v) * tb_clamp(r + 0.5 - d, 0, 1);
        }
    }
    if ((x < TB_R || x >= w - TB_R) && (y < TB_R || y >= h - TB_R)) a = tb_cover(x, y, w, h, TB_R);
    return tb_cpx(v, a);
}

/* The thumb: a white pill (under an accent, the accent: it is the slider's value) with a darker line across its middle. */
static unsigned tb_accent
    __attribute__((section(".scratch"))); /* the thumb's colour while it is baked (tb_acc: 0 under Neutral) */
static unsigned tb_thumb_px(int x, int y, int w, int h) {
    double v = 242;
    if (y == h / 2 && x >= 6 && x < w - 6) v = 196;
    if (tb_accent) return tb_apx(tb_accent, v, 242, tb_cover(x, y, w, h, 5.5)); /* the accent, its line a darker one */
    return tb_px(v, tb_cover(x, y, w, h, 5.5));
}

static unsigned tb_pill_px(int x, int y, int w, int h) { return tb_px(242, tb_cover(x, y, w, h, h / 2.0)); }

/* ---------------------------------------------------------------------------
 * The page
 */
static int tb_thumb_y(float g) {
    return TB_Y0 + TB_SPAN / 2 - (int)(g * TB_PX_DB + (g < 0 ? -0.5f : 0.5f)) - TB_THUMB_H / 2;
}

/* The view's EVT_BEFORE_PAINT: the card, a thumb per column, the pill behind the dragged value. The labels are children: painted after. */
static int tb_on_paint(void *ctx, void *e) {
    void *canvas = e ? *(void **)((char *)e + EVENT_PAINT_CANVAS) : (void *)0;
    int c;
    (void)ctx;
    if (!canvas || !tb.win || !tb.card) return RET_OK;
    peq_blit_ui(canvas, tb.card, TB_W, TB_H, TB_CARD_X, 0);
    if (tb.thumb)
        for (c = 0; c < TB_COLS; ++c)
            peq_blit_ui(canvas, tb.thumb, TB_THUMB_W, TB_THUMB_H, TB_CARD_X + tb_center_x(c) - TB_THUMB_W / 2,
                        tb_thumb_y(tb.st.gain[c]));
    if (tb.pill && tb.drag >= 0)
        peq_blit_ui(canvas, tb.pill, TB_PILL_W, TB_PILL_H, TB_CARD_X + tb_center_x(tb.drag) - TB_PILL_W / 2, TB_VAL_Y);
    if (tb.pill && tb.pick >= 0 && tb.pick != tb.drag)
        peq_blit_ui(canvas, tb.pill, TB_PILL_W, TB_PILL_H, TB_CARD_X + tb_center_x(tb.pick) - TB_PILL_W / 2, TB_VAL_Y);
    return RET_OK;
}

/* A wide value (two digits and a half step, "+10.5") is set at TB_VAL_WIDE_PX, the others at TB_LABEL_PX: the style and the place change only when the size does (tb.vwide). */
static void tb_value_label(int c) {
    static const char *const key[3] = {"normal:font_size", "disable:font_size", "focused:font_size"};
    char text[16];
    float g = tb.st.gain[c];
    int g10 = (int)(g * 10 + (g < 0 ? -0.5f : 0.5f)), a = g10 < 0 ? -g10 : g10, wide = a >= 100 && a % 10, k;
    unsigned v[4];
    tb_gain_text(text, sizeof text, g);
    if (wide != tb.vwide[c]) {
        for (k = 0; k < 3; ++k) {
            memset(v, 0, sizeof v);
            value_set_uint32(v, wide ? TB_VAL_WIDE_PX : TB_LABEL_PX);
            widget_set_style(tb.vlab[c], key[k], v);
        }
        widget_move(tb.vlab[c], widget_get_prop_int(tb.vlab[c], "x", 0), TB_VAL_Y + (wide ? TB_VAL_WIDE_DY : 0));
        tb.vwide[c] = (signed char)wide;
    }
    widget_set_text_utf8(tb.vlab[c], text);
}

/* A morph ends where it is: its timer removed, its columns freed (g.db is left as the caller then sets it). */
static void tb_morph_stop(void) {
    if (tb.mtimer && tb.graph) widget_remove_timer(tb.graph, tb.mtimer);
    tb.mtimer = 0;
    free(tb.mor);
    tb.mor = (float *)0;
}

/* g.db and g.range from the bands, and the scale labels. */
static void tb_curve(void) {
    peq_preset p;
    peq_tenband(&p, tb.st.gain, 0); /* (the graph leaves the preamp out: a fixed 0 needs no peak search) */
    peq_graph_curve(&tb.g, &p);
    peq_graph_scale(&tb.g, tb.gtop, tb.gbot);
}

static void tb_draw(void) {
    peq_graph_draw(&tb.g);
    widget_invalidate_force(tb.graph, (void *)0); /* (the graph view alone) */
}

/* The graph again from the bands, at once (a drag, a step, an open): a morph that runs stops. */
static void tb_graph(void) {
    tb_morph_stop();
    tb_curve();
    tb_draw();
    tb.graph_due = 0;
}

/* A morph frame, a widget timer on the graph view every M1_FADE_MS: each column eased (m1_ease, out cubic) from the shape drawn when it began to the new curve, both
 * as a fraction of their range so a change of scale moves smoothly too; the last frame is the new curve exactly. Drawing only: the record and the player were done at once. */
static int tb_morph_tick(const void *timer) {
    void *w = *(void *const *)((const char *)timer + TIMER_CTX);
    unsigned e;
    int c;
    if (!tb.win || w != tb.graph || !tb.mor) { /* (an editor replaced by a newer one, or a morph stopped) */
        if (w == tb.graph) tb.mtimer = 0;
        return RET_REMOVE;
    }
    e = m1_ease(time_now_ms() - tb.mt0, TB_MORPH_MS);
    for (c = 0; c < GR_PW; ++c) {
        float from = tb.mor[c], to = tb.mor[GR_PW + c];
        tb.g.db[c] = e >= 256 ? to : (from + (to / tb.g.range - from) * (float)e / 256) * tb.g.range;
    }
    tb_draw();
    if (e < 256) return RET_REPEAT;
    tb.mtimer = 0;
    free(tb.mor);
    tb.mor = (float *)0;
    return RET_REMOVE;
}

/* The graph to a whole new curve (the Curve page, Reset, another output): it eases there over TB_MORPH_MS from what is drawn now (a morph that runs goes on from where it
 * is). At once instead with no bitmap yet, the kill switch, no memory, no timer or the same shape. The scale labels change at once. */
static void tb_graph_morph(void) {
    float *m = tb.mor;
    int c, same = 1;
    if (!tb.g.bmp || home_off() || (!m && !(m = calloc(2 * GR_PW, sizeof *m)))) {
        tb_graph();
        return;
    }
    tb.mor = m;
    for (c = 0; c < GR_PW; ++c) m[c] = tb.g.db[c] / tb.g.range;
    tb_curve();
    for (c = 0; c < GR_PW; ++c) {
        m[GR_PW + c] = tb.g.db[c];
        if (m[c] != tb.g.db[c] / tb.g.range) same = 0;
        tb.g.db[c] = m[c] * tb.g.range; /* (what is drawn, until the first frame) */
    }
    if (!same && !tb.mtimer) tb.mtimer = widget_add_timer(tb.graph, tb_morph_tick, M1_FADE_MS);
    if (same || !tb.mtimer) {
        tb_graph(); /* (no timer: the new curve at once) */
        return;
    }
    tb.mt0 = time_now_ms();
    tb.graph_due = 0;
}

/* The Curve and Preamp rows' grey values. */
static void tb_rows(void) {
    char text[48];
    widget_set_tr_text(tb.curve_val, peq_curve_key(tb.st.curve));
    tb_preamp_text(text, sizeof text, &tb.st);
    widget_set_text_utf8(tb.pre_val, text);
    tb.need = -1;
    if (tb.st.preamp != PEQ_PREAMP_AUTO) { /* (Auto never clips: no warning) */
        peq_preset p;
        peq_tenband(&p, tb.st.gain, 0);
        tb.need = peq_safe_cut(&p, -tb.st.preamp);
    }
}

static void tb_region(int c);

/* Everything from the record: the graph (morph: eased into place, else at once), the ten values, the two rows, the sliders. */
static void tb_show(int morph) {
    int c;
    for (c = 0; c < TB_COLS; ++c) tb_value_label(c);
    if (morph)
        tb_graph_morph();
    else
        tb_graph();
    tb_rows();
    if (tb.drag < 0) tb_region(tb.pick); /* (the warning follows the preamp and the gains) */
    widget_invalidate_force(tb.view, (void *)0);
}
static void tb_refresh(void) { tb_show(0); }

/* Reads the record again: what the Curve and Preamp pages (or a failed save) left. */
static void tb_reload(void) { peq_state_load(&tb.st); }

static void tb_slide(int on) {
    if (!on) {
        tb.slide = widget_get_prop_int(tb.sv, "yslidable", 1);
        widget_set_prop_int(tb.sv, "yslidable", 0);
    } else
        widget_set_prop_int(tb.sv, "yslidable", tb.slide);
}

/* Saves the record and has the player play it (peq_commit); a failed save puts the page back to the record as it is. */
static void tb_commit(void) {
    tb.st.mode = PEQ_TENBAND_MODE;
    memset(tb.st.name, 0, sizeof tb.st.name);
    if (!peq_commit(&tb.st)) {
        tb_reload();
        tb_refresh();
    }
}

/* ---------------------------------------------------------------------------
 * The drag
 */
/* Band c to a step: a built-in curve is copied into Custom first (the previous Custom is overwritten), the curve reads Custom. 1 when the band moved. */
static int tb_set(int c, int step) {
    float g = step * 0.5f;
    int i;
    if (tb.st.gain[c] == g) return 0; /* (a touch that leaves the band where it is leaves a built-in curve alone too) */
    if (tb.st.curve != PEQ_CUSTOM) {
        for (i = 0; i < PEQ_TENBAND; ++i) tb.st.custom[i] = tb.st.gain[i];
        tb.st.curve = PEQ_CUSTOM;
        widget_set_tr_text(tb.curve_val, peq_curve_key(PEQ_CUSTOM));
    }
    tb.st.gain[c] = tb.st.custom[c] = g;
    return 1;
}

/* The region line between the graph and the slider card: what the dragged band's frequency is (one key per band, 13 languages), empty when no band is dragged. */
static void tb_region(int c) {
    static const char *const key[6] = {"Sub bass · rumble",
                                       "Mid bass · punch and warmth",
                                       "Lower mids · body and fullness",
                                       "Upper mids · shouty if too much",
                                       "Treble · detail and sparkle",
                                       "Air · openness"};
    static const unsigned char of[TB_COLS] = {0, 1, 1, 2, 2,
                                              3, 3, 3, 4, 5}; /* 31, 63, 125, 250, 500, 1k, 2k, 4k, 8k, 16k Hz */
    char text[160], cut[24];
    if (c >= 0)
        widget_set_tr_text(tb.region, key[of[c]]);
    else if (tb.need >
             0) { /* the distortion warning: boosts the hand-set preamp does not cut enough; a tap sets the cut */
        tb_cut_text(cut, sizeof cut, tb.need);
        snprintf(text, sizeof text, TR("Boosts can distort · Tap for %s"), cut);
        widget_set_text_utf8(tb.region, text);
    } else
        widget_set_text_utf8(tb.region, "");
    widget_set_sensitive(tb.region, c < 0 && tb.need > 0);
}

static int tb_on_warn_down(void *ctx, void *e) {
    (void)ctx;
    m1_tap_at(&tb.wtap, e);
    return RET_OK;
}

/* A tap on the warning (a label: the release near the press): the preamp to the cut it names, saved and played as a Preamp page pick is. */
static int tb_on_warn(void *ctx, void *e) {
    (void)ctx;
    if (!tb.win || tb.drag >= 0 || tb.pick >= 0 || tb.need <= 0 || !m1_tap_near(&tb.wtap, e)) return RET_OK;
    tb.st.preamp = tb.need;
    tb_commit();
    tb_rows();
    tb_region(-1);
    return RET_OK;
}

static unsigned tb_time(void *e) { return (unsigned)I(e, 8); }

static void tb_pick_show(void);
static void tb_pick_bump(void);
static void tb_flush(void);

/* A step of band c (the drag's, a button's or a volume key's) is shown, saved and sent: the value label and the thumb at once, the graph at most every TB_GRAPH_MS and the record at most every TB_SEND_MS of event time
 * (now: a pointer event's milliseconds; 0 with no event: both at once). */
static void tb_changed(int c, unsigned now) {
    if (tb.st.mode == PEQ_FILE && tb.st.name[0])
        tb.replaced = 1; /* this move switches to the 10-Band EQ (tb_commit below) */
    tb.dirty = 1;
    tb_value_label(c);
    if (c == tb.pick) tb_pick_show();
    widget_invalidate_force(tb.view, (void *)0);
    if (!tb.sent || now - (unsigned)tb.last_graph >= TB_GRAPH_MS)
        tb.last_graph = (int)now, tb_graph();
    else
        tb.graph_due = 1;
    if (!tb.sent || now - (unsigned)tb.last_send >= TB_SEND_MS) {
        tb.last_send = (int)now, tb.sent = 1;
        tb.dirty = 0;
        tb_commit();
    }
}

/* A MOVE (or the UP) of the gesture: nothing until the finger has gone TB_SLOP px up or down, then the band from its step at the DOWN. */
static void tb_follow(void *e) {
    int pt[2], c = tb.drag, dy;
    pt[0] = I(e, PE_X), pt[1] = I(e, PE_Y);
    widget_to_local(tb.view, pt);
    dy = pt[1] - tb.y0;
    if (!tb.moved && dy < TB_SLOP && dy > -TB_SLOP) return;
    if (!tb.moved) {
        tb.moved = 1;
        tb_region(c);
        widget_invalidate_force(tb.view, (void *)0); /* the pill */
    }
    if (tb.pick >= 0) tb_pick_bump();
    if (tb_set(c, tenband_drag_step(tb.s0, dy))) tb_changed(c, tb_time(e));
}

/* A column's value and frequency labels: lit (black on the pill, the frequency white) while it is dragged or picked, else grey. */
static void tb_lit(int c) {
    int on = c == tb.drag || c == tb.pick;
    if (c < 0) return;
    peq_label_colors(tb.vlab[c], on ? "#000000" : TB_GREY_VAL);
    peq_label_colors(tb.flab[c], on ? "#FFFFFF" : TB_GREY_VAL);
}

static void tb_pick_set(int c);

/* The gesture's end; tap: whether it never moved (a tap picks the band, or lets the picked one go). */
static void tb_finish(int tap) {
    int c = tb.drag;
    if (c < 0) return;
    tb.drag = -1;
    widget_ungrab(tb.win, tb.view);
    tb_slide(1);
    tb_lit(c);
    if (tb.dirty) tb_commit(); /* the last step, saved */
    tb.dirty = 0;
    if (tb.graph_due) tb_graph();
    tb_rows(); /* the Preamp row's Auto cut follows the gains */
    tb_region(tb.pick);
    if (tap) tb_pick_set(c == tb.pick ? -1 : c);
    widget_invalidate_force(tb.view, (void *)0);
    if (tb.replaced) { /* the stock message box would take the touch if it opened mid-drag, so it waits for the release: once per switch, and only when the save took (a failed one reloaded the file) */
        if (tb.st.mode == PEQ_TENBAND_MODE) pod_toast(TR("Switched to 10-Band EQ"));
        tb.replaced = 0;
    }
}

static void tb_end(void) { tb_finish(0); }

static int tb_on_down(void *ctx, void *e) {
    int pt[2], c;
    (void)ctx;
    if (!e || !tb.win || tb.drag >= 0) return RET_OK;
    pt[0] = I(e, PE_X), pt[1] = I(e, PE_Y);
    widget_to_local(tb.view, pt);
    pt[0] -= TB_CARD_X;
    if (pt[0] < 0 || pt[0] >= TB_W || pt[1] < 0 || pt[1] >= TB_H) return RET_OK; /* beside the card */
    eb_cancel(); /* a press on the sliders is theirs, also at the left edge (docs/modules/gestures.md "Left-edge Back") */
    c = tenband_col(pt[0]);
    if (peq_state_load(&tb.st))
        tb_refresh(); /* a touch edits the record of the output playing now (a notify may not have reached the page yet) */
    tb.drag = c, tb.dirty = tb.sent = 0;
    tb.y0 = pt[1], tb.s0 = tb_step_of(tb.st.gain[c]), tb.moved = 0;
    widget_grab(tb.win, tb.view);
    tb_slide(0);
    tb_lit(c); /* the value on the pill, the frequency white */
    widget_invalidate_force(tb.view, (void *)0);
    return RET_OK;
}

static int tb_on_move(void *ctx, void *e) {
    (void)ctx;
    if (e && tb.win && tb.drag >= 0) tb_follow(e);
    return RET_OK;
}

static int tb_on_up(void *ctx, void *e) {
    (void)ctx;
    if (e && tb.win && tb.drag >= 0) tb_follow(e); /* the release position counts */
    tb_finish(!tb.moved);
    return RET_OK;
}

static int tb_on_abort(void *ctx, void *e) {
    (void)ctx;
    (void)e;
    if (tb.win) tb_end();
    return RET_OK;
}

/* ---------------------------------------------------------------------------
 * The picked band: the panel, the buttons, the volume keys, the idle timer
 */
static const char *const tb_freq_name[TB_COLS] = {"31 Hz", "63 Hz", "125 Hz", "250 Hz", "500 Hz",
                                                  "1 kHz", "2 kHz", "4 kHz",  "8 kHz",  "16 kHz"};

/* The panel's texts: "+2.5 dB", the band's frequency, "Volume buttons: 1 kHz". */
static void tb_pick_show(void) {
    char text[64];
    int g10, a;
    float g;
    if (tb.pick < 0) return;
    g = tb.st.gain[tb.pick];
    g10 = (int)(g * 10 + (g < 0 ? -0.5f : 0.5f)), a = g10 < 0 ? -g10 : g10;
    snprintf(text, sizeof text, "%s%d.%d dB", g10 < 0 ? MINUS : g10 > 0 ? "+" : "", a / 10, a % 10);
    widget_set_text_utf8(tb.pk_val, text);
    widget_set_text_utf8(tb.pk_freq, tb_freq_name[tb.pick]);
    snprintf(text, sizeof text, TR("Volume buttons: %s"), tb_freq_name[tb.pick]);
    widget_set_text_utf8(tb.pk_hint, text);
}

static int tb_pick_idle(const void *unused) {
    (void)unused;
    tb.pick_timer = 0;
    if (tb.win && tb.pick >= 0) {
        int keyed = tb.keyed;
        tb_pick_set(-1);
        if (keyed) pod_toast(TR("Volume buttons are volume again")); /* only when the keys were used for the band */
    }
    return RET_REMOVE;
}

/* A touch or a key on the pick: its TB_PICK_MS start again. */
static void tb_pick_bump(void) {
    m1_timer_stop(&tb.pick_timer);
    if (tb.pick >= 0) tb.pick_timer = timer_add(tb_pick_idle, (void *)0, TB_PICK_MS);
}

/* The slider card's bottom above the panel: the page scrolls up by what the panel covers (as far as the column goes). */
static void tb_pick_scroll(void) {
    int v[2] = {0, 0}, w[2] = {0, 0}, over, y, max;
    widget_to_local(tb.view, v); /* minus the card's screen position */
    widget_to_local(tb.pk, w); /* minus the panel's */
    over = (-v[1] + TB_H + TB_PICK_GAP) - -w[1];
    if (over <= 0) return;
    y = widget_get_prop_int(tb.sv, "yoffset", 0) + over;
    max = widget_get_prop_int(tb.sv, "virtual_h", 0) - widget_get_prop_int(tb.sv, "h", 0);
    widget_set_prop_int(tb.sv, "yoffset", y < max ? y : max > 0 ? max : 0);
}

/* Band c picked (-1: none): the column lit, the panel shown or hidden, the idle timer, the hold repeat stopped (its last step sent). */
static void tb_pick_set(int c) {
    int old = tb.pick;
    m1_timer_stop(&tb.rep_timer);
    tb.rep_dir = 0;
    tb_flush();
    tb.pick = c, tb.keyed = 0;
    if (old >= 0) tb_lit(old);
    if (c >= 0) tb_lit(c);
    m1_show(tb.pk, c >= 0);
    if (c >= 0) {
        tb_pick_show();
        tb_pick_scroll();
    }
    tb_region(c);
    tb_pick_bump();
    if (c < 0) m1_timer_stop(&tb.pick_timer);
    widget_invalidate_force(tb.view, (void *)0);
}

/* What a run of steps left unsaved, saved and sent (the 10-Band EQ message when it switched from a preset file). */
static void tb_flush(void) {
    if (tb.dirty) {
        tb.dirty = 0;
        tb_commit();
        tb_rows(); /* the Preamp row's Auto cut follows the gains */
        if (tb.drag < 0) tb_region(tb.pick);
    }
    if (tb.replaced) {
        if (tb.st.mode == PEQ_TENBAND_MODE) pod_toast(TR("Switched to 10-Band EQ"));
        tb.replaced = 0;
    }
}

/* The picked band one step up (+1) or down (-1): the value, the thumb and the graph at once; send: saved and sent too (a press, a key), else at most every second step of a hold (TB_REP_MS apart) and on the release. */
static void tb_nudge(int dir, int send) {
    int c = tb.pick;
    if (!tb.win || c < 0) return;
    tb_pick_bump();
    if (tb_set(c, tenband_drag_step(tb_step_of(tb.st.gain[c]), -dir * TB_DRAG_PX))) {
        if (tb.st.mode == PEQ_FILE && tb.st.name[0]) tb.replaced = 1;
        tb.dirty = 1;
        tb_value_label(c);
        tb_pick_show();
        tb_graph();
        widget_invalidate_force(tb.view, (void *)0);
    }
    if (send) tb_flush();
}

/* The hold: a step every TB_REP_MS after the first TB_REP_FIRST ms (a new timer each time: the one that fired ends). */
static int tb_rep_tick(const void *unused) {
    (void)unused;
    tb.rep_timer = 0;
    if (!tb.win || tb.pick < 0 || !tb.rep_dir) return RET_REMOVE;
    tb_nudge(tb.rep_dir, ++tb.sent & 1);
    tb.rep_timer = timer_add(tb_rep_tick, (void *)0, TB_REP_MS);
    return RET_REMOVE;
}

/* - and +: a step on the press, then the repeat while held; the release (or the gesture's abort) stops it and sends the last step. */
static int tb_on_btn_down(void *ctx, void *e) {
    (void)e;
    if (!tb.win || tb.pick < 0) return RET_OK;
    m1_timer_stop(&tb.rep_timer);
    tb.rep_dir = (int)(long)ctx, tb.sent = 0;
    tb_nudge(tb.rep_dir, 1);
    tb.rep_timer = timer_add(tb_rep_tick, (void *)0, TB_REP_FIRST);
    return RET_OK;
}

static int tb_on_btn_up(void *ctx, void *e) {
    (void)ctx;
    (void)e;
    m1_timer_stop(&tb.rep_timer);
    tb.rep_dir = 0;
    if (tb.win) tb_flush();
    return RET_OK;
}

/* Every touch on the page, before its widgets: one outside the slider card and the panel lets the pick go; one inside keeps it (its idle starts again). */
static int tb_on_any_down(void *ctx, void *e) {
    int pt[2];
    (void)ctx;
    if (!e || !tb.win || tb.pick < 0) return RET_OK;
    pt[0] = I(e, PE_X), pt[1] = I(e, PE_Y);
    widget_to_local(tb.view, pt);
    if (pt[0] >= TB_CARD_X && pt[0] < TB_CARD_X + TB_W && pt[1] >= 0 && pt[1] < TB_H) {
        tb_pick_bump();
        return RET_OK;
    }
    pt[0] = I(e, PE_X), pt[1] = I(e, PE_Y);
    widget_to_local(tb.pk, pt);
    if (pt[1] >= 0)
        tb_pick_bump();
    else
        tb_pick_set(-1);
    return RET_OK;
}

/* patch/volume.c vol_key_open: a volume key (dir +1 up, -1 down) over the editor in front with a band picked moves the band; 1 when it did (no volume step, no HUD). */
int tenband_volkey(int dir) {
    void *wm = window_manager();
    if (!tb.win || tb.pick < 0 || !wm || window_manager_get_top_window(wm) != tb.win) return 0;
    tb.keyed = 1;
    tb_nudge(dir, 1);
    return 1;
}

/* ---------------------------------------------------------------------------
 * Rows
 */
static int tb_on_curve(void *ctx, void *e) {
    (void)ctx;
    (void)e;
    if (tb.win) pod_open_tencurve();
    return RET_OK;
}

static int tb_on_preamp(void *ctx, void *e) {
    (void)ctx;
    (void)e;
    if (tb.win) pod_open_tenpreamp();
    return RET_OK;
}

/* Reset: Flat and Auto (all ten gains 0). On Custom it erases the user's curve, so it asks first; a built-in curve is reset at once (the Curve page brings it back). */
static int tb_on_reset(void *ctx, void *e) {
    int i;
    (void)ctx;
    (void)e;
    if (!tb.win) return RET_OK;
    if (tb.st.curve == PEQ_CUSTOM) {
        if (!peq_ask(TR("Reset 10-Band EQ?"))) return RET_OK;
        for (i = 0; i < PEQ_TENBAND; ++i) tb.st.custom[i] = 0;
    }
    tb.st.curve = PEQ_FLAT;
    tb.st.preamp = PEQ_PREAMP_AUTO;
    for (i = 0; i < PEQ_TENBAND; ++i) tb.st.gain[i] = 0;
    tb_commit();
    tb_show(1);
    return RET_OK;
}

/* Save as Preset: the name entry, initial text the curve's name; its Done writes the record's curve as a preset file (peq_save_new), which
 * does not play: the record stays as it is. */
__attribute__((used, retain)) void
tenband_named(const char *text) { /* the keyboard's Done (the tests call it as the keyboard would) */
    peq_state s;
    peq_preset p, back;
    char file[PEQ_NAME];
    if (!tb.win) return;
    peq_state_load(&s);
    peq_tenband(&p, s.gain, s.preamp);
    if (peq_save_new(text, &p, file, &back)) pod_toast(TR("Saved as Preset"));
}

static int tb_on_save(void *ctx, void *e) {
    char init[PEQ_NAME];
    (void)ctx;
    (void)e;
    if (!tb.win) return RET_OK;
    snprintf(init, sizeof init, "%s", TR(peq_curve_key(tb.st.curve)));
    keyboard_open(TR("Save As"), "", init, tenband_named, (kb_cancel_fn)0, KB_DONE);
    return RET_OK;
}

/* Back in front (the Curve or Preamp page was open): the record again. */
static int tb_on_fg(void *ctx, void *e) {
    (void)ctx;
    (void)e;
    if (!tb.win) return RET_OK;
    if (tb.drag >= 0) tb_end();
    tb_reload();
    tb_show(1); /* (a new curve from the Curve page eases into place) */
    return RET_OK;
}

/* Out of the front (the Curve or Preamp page, the keyboard, Now Playing): the pick goes. */
static int tb_on_bg(void *ctx, void *e) {
    (void)ctx;
    (void)e;
    if (tb.win && tb.pick >= 0) tb_pick_set(-1);
    if (tb.win) peq_cmp_left(tb.win);
    return RET_OK;
}

/* The output changed under the open editor (peqout_sync with notify): the new output's record is shown and edited, not the old one's copy. */
void tenband_output_changed(void) {
    if (!tb.win) return;
    tb_reload();
    tb_show(1);
}

/* The editor's bitmaps and graph go, the state is cleared. */
static void tb_release(void) {
    if (tb.win) peq_cmp_gone(tb.win);
    if (tb.win && tb.drag >= 0) tb_slide(1);
    m1_timer_stop(&tb.pick_timer);
    m1_timer_stop(&tb.rep_timer);
    if (tb.card) pal_forget(tb.card), bitmap_destroy(tb.card);
    if (tb.thumb) pal_forget(tb.thumb), bitmap_destroy(tb.thumb);
    if (tb.pill) pal_forget(tb.pill), bitmap_destroy(tb.pill);
    peq_graph_free(&tb.g);
    free(tb.mor); /* (its widget timer goes with the graph view, or finds tb.win changed and ends) */
    memset(&tb, 0, sizeof tb);
}

/* ctx is the window: the late destroy of an editor that a newer one replaced finds tb.win changed and leaves the newer one alone. */
static int tb_on_destroy(void *ctx, void *e) {
    (void)e;
    if (ctx == tb.win) tb_release();
    return RET_OK;
}

int tenband_open(void) { return pod_open_tenband() == 0; }

/* The compare (patch/peqcmp.c) holds: the graph is drawn flat; let go, the curve again. */
static void tb_cmp_shown(int on) {
    static const float zero[PEQ_TENBAND];
    peq_preset p;
    if (!tb.win) return;
    if (!on) {
        tb_graph();
        return;
    }
    tb_morph_stop();
    peq_tenband(&p, zero, 0);
    peq_graph_curve(&tb.g, &p);
    peq_graph_scale(&tb.g, tb.gtop, tb.gbot);
    tb_draw();
}

static int tb_on_gpaint(void *ctx, void *e) {
    (void)ctx;
    if (tb.win) peq_graph_paint(&tb.g, e);
    return RET_OK;
}

void tenband_opened(void *win) {
    int c;
    char name[24];
    if (tb.win) { /* an editor exists already (opened from Now Playing's pull-down while it sat under other pages): the new one replaces it */
        void *old = tb.win;
        tb_release();
        if (widget_is_window_opened(old)) window_close(old);
    }
    memset(&tb, 0, sizeof tb);
    tb.graph = widget_lookup(win, "pod_graph", 1);
    tb.gtop = widget_lookup(win, "pod_gr_top", 1);
    tb.gbot = widget_lookup(win, "pod_gr_bot", 1);
    tb.view = widget_lookup(win, "pod_sliders", 1);
    tb.sv = widget_lookup(win, "pod_scrollview", 1);
    tb.curve_row = widget_lookup(win, "pod_row0", 1);
    tb.curve_val = widget_lookup(win, "pod_value0", 1);
    tb.pre_row = widget_lookup(win, "pod_row1", 1);
    tb.pre_val = widget_lookup(win, "pod_value1", 1);
    tb.reset_row = widget_lookup(win, "pod_row2", 1);
    tb.save_row = widget_lookup(win, "pod_row3", 1);
    tb.region = widget_lookup(win, "pod_region", 1);
    tb.pk = widget_lookup(win, "tb_pick", 1);
    tb.pk_minus = widget_lookup(win, "tb_minus", 1);
    tb.pk_plus = widget_lookup(win, "tb_plus", 1);
    tb.pk_val = widget_lookup(win, "tb_pval", 1);
    tb.pk_freq = widget_lookup(win, "tb_pfreq", 1);
    tb.pk_hint = widget_lookup(win, "tb_phint", 1);
    for (c = 0; c < TB_COLS; ++c) {
        snprintf(name, sizeof name, "pod_sl_v%d", c);
        tb.vlab[c] = widget_lookup(win, name, 1);
        snprintf(name, sizeof name, "pod_sl_f%d", c);
        tb.flab[c] = widget_lookup(win, name, 1);
        if (!tb.vlab[c] || !tb.flab[c]) goto bad;
    }
    if (!tb.graph || !tb.gtop || !tb.gbot || !tb.view || !tb.sv || !tb.curve_row || !tb.curve_val || !tb.pre_row ||
        !tb.pre_val || !tb.reset_row || !tb.save_row || !tb.region || !tb.pk || !tb.pk_minus || !tb.pk_plus ||
        !tb.pk_val || !tb.pk_freq || !tb.pk_hint)
        goto bad;
    tb.drag = -1;
    tb.pick = -1;
    tb.slide = 1;
    peq_state_load(&tb.st);
    tb.card = tb_make(TB_W, TB_H, tb_card_px);
    tb_accent = tb_acc();
    tb.thumb = tb_make(TB_THUMB_W, TB_THUMB_H, tb_thumb_px);
    tb.pill = tb_make(TB_PILL_W, TB_PILL_H, tb_pill_px);
    tb.win = win;
    tb_refresh();
    widget_on(tb.graph, EVT_BEFORE_PAINT, tb_on_gpaint, (void *)0);
    widget_on(tb.view, EVT_BEFORE_PAINT, tb_on_paint, (void *)0);
    widget_on(tb.view, EVT_POINTER_DOWN, tb_on_down, (void *)0);
    widget_on(tb.view, EVT_POINTER_MOVE, tb_on_move, (void *)0);
    widget_on(tb.view, EVT_POINTER_UP, tb_on_up, (void *)0);
    widget_on(tb.view, EVT_POINTER_ABORT, tb_on_abort, (void *)0);
    widget_on(tb.curve_row, EVT_CLICK, tb_on_curve, (void *)0);
    widget_on(tb.pre_row, EVT_CLICK, tb_on_preamp, (void *)0);
    widget_on(tb.region, EVT_POINTER_DOWN, tb_on_warn_down, (void *)0);
    widget_on(tb.region, EVT_POINTER_UP, tb_on_warn, (void *)0);
    widget_on(tb.reset_row, EVT_CLICK, tb_on_reset, (void *)0);
    widget_on(tb.save_row, EVT_CLICK, tb_on_save, (void *)0);
    widget_on(tb.pk_minus, EVT_POINTER_DOWN, tb_on_btn_down, (void *)-1L);
    widget_on(tb.pk_plus, EVT_POINTER_DOWN, tb_on_btn_down, (void *)1L);
    widget_on(tb.pk_minus, EVT_POINTER_UP, tb_on_btn_up, (void *)0);
    widget_on(tb.pk_plus, EVT_POINTER_UP, tb_on_btn_up, (void *)0);
    widget_on(tb.pk_minus, EVT_POINTER_ABORT, tb_on_btn_up, (void *)0);
    widget_on(tb.pk_plus, EVT_POINTER_ABORT, tb_on_btn_up, (void *)0);
    widget_on(win, EVT_POINTER_DOWN_BEFORE, tb_on_any_down, (void *)0);
    widget_on(win, EVT_WINDOW_TO_FG, tb_on_fg, (void *)0);
    widget_on(win, EVT_WINDOW_TO_BG, tb_on_bg, (void *)0);
    widget_on(win, EVT_DESTROY, tb_on_destroy, win);
    peq_cmp_bind(win, tb.graph, tb.region, tb_cmp_shown,
                 (const char *)0); /* (hold the graph: the EQ heard flat at its level, patch/peqcmp.c) */
    return;
bad: /* an asset that is not ours */
    memset(&tb, 0, sizeof tb);
}

/* ---------------------------------------------------------------------------
 * The Curve page: a check on the current curve; a tap picks it (its gains loaded: Custom is the user's), saves, and goes back.
 */
static int tc_on_pick(void *ctx, void *e) {
    peq_state s;
    (void)e;
    if (!tc.win) return RET_OK;
    peq_state_load(&s);
    peq_set_curve(&s, (int)(long)ctx);
    s.mode = PEQ_TENBAND_MODE;
    memset(s.name, 0, sizeof s.name);
    if (peq_commit(&s)) navigator_back();
    return RET_OK;
}

static int tc_on_destroy(void *ctx, void *e) {
    (void)e;
    if (ctx == tc.win)
        memset(&tc, 0, sizeof tc); /* (a page a newer one replaced is destroyed late: leave the newer one) */
    return RET_OK;
}

void tencurve_opened(void *win) {
    peq_state s;
    int i;
    char name[24];
    if (tc.win) { /* a page exists already: the new one replaces it */
        void *old = tc.win;
        memset(&tc, 0, sizeof tc);
        if (widget_is_window_opened(old)) window_close(old);
    }
    memset(&tc, 0, sizeof tc);
    for (i = 0; i < PEQ_CURVES; ++i) {
        snprintf(name, sizeof name, "pod_row%d", i);
        tc.row[i] = widget_lookup(win, name, 1);
        snprintf(name, sizeof name, "pod_check%d", i);
        tc.check[i] = widget_lookup(win, name, 1);
        if (!tc.row[i] || !tc.check[i]) {
            memset(&tc, 0, sizeof tc);
            return;
        }
    }
    peq_state_load(&s);
    for (i = 0; i < PEQ_CURVES; ++i) {
        widget_set_visible(tc.check[i], i == s.curve, 0);
        widget_on(tc.row[i], EVT_CLICK, tc_on_pick, (void *)(long)i);
    }
    tc.win = win;
    widget_on(win, EVT_DESTROY, tc_on_destroy, win);
}

/* ---------------------------------------------------------------------------
 * The Preamp page: Auto (its grey value the cut Auto makes at 48 kHz now), then 0 dB .. -12 dB; a tap picks, saves and goes back.
 */
static int tp_on_pick(void *ctx, void *e) {
    int k = (int)(long)ctx;
    peq_state s;
    (void)e;
    if (!tp.win) return RET_OK;
    peq_state_load(&s);
    s.preamp = k ? k - 1 : PEQ_PREAMP_AUTO;
    s.mode = PEQ_TENBAND_MODE;
    memset(s.name, 0, sizeof s.name);
    if (peq_commit(&s)) navigator_back();
    return RET_OK;
}

static int tp_on_destroy(void *ctx, void *e) {
    (void)e;
    if (ctx == tp.win)
        memset(&tp, 0, sizeof tp); /* (a page a newer one replaced is destroyed late: leave the newer one) */
    return RET_OK;
}

void tenpreamp_opened(void *win) {
    int i;
    char name[24], text[32];
    peq_preset p;
    double lin;
    if (tp.win) { /* a page exists already: the new one replaces it */
        void *old = tp.win;
        memset(&tp, 0, sizeof tp);
        if (widget_is_window_opened(old)) window_close(old);
    }
    memset(&tp, 0, sizeof tp);
    tp.auto_val = widget_lookup(win, "pod_value0", 1);
    for (i = 0; i < TB_PREAMP_ROWS; ++i) {
        snprintf(name, sizeof name, "pod_row%d", i);
        tp.row[i] = widget_lookup(win, name, 1);
        snprintf(name, sizeof name, "pod_check%d", i);
        tp.check[i] = widget_lookup(win, name, 1);
        if (!tp.row[i] || !tp.check[i]) {
            memset(&tp, 0, sizeof tp);
            return;
        }
    }
    if (!tp.auto_val) {
        memset(&tp, 0, sizeof tp);
        return;
    }
    peq_state_load(&tp.st);
    peq_tenband(&p, tp.st.gain, PEQ_PREAMP_AUTO);
    lin = peq_preamp_gain(&p, 48000);
    pp_gain(text, sizeof text, pp_db10(lin * lin), 1);
    widget_set_text_utf8(tp.auto_val, text);
    for (i = 0; i < TB_PREAMP_ROWS; ++i) {
        char label[32];
        if (i) {
            tb_cut_text(label, sizeof label, i - 1);
            snprintf(name, sizeof name, "pod_label%d", i);
            widget_set_text_utf8(widget_lookup(win, name, 1), label);
        }
        widget_set_visible(tp.check[i], i == (tp.st.preamp == PEQ_PREAMP_AUTO ? 0 : tp.st.preamp + 1), 0);
        widget_on(tp.row[i], EVT_CLICK, tp_on_pick, (void *)(long)i);
    }
    tp.win = win;
    widget_on(win, EVT_DESTROY, tp_on_destroy, win);
}
