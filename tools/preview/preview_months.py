#!/usr/bin/env python3
"""Approximate PIL mock-up of the Your Months section of Home (patch/months.c, docs/modules/months.md): the heading, the stack of tilted postcards
(each the paper, the cover and the level month and album lines at their turned anchors, as ym_paint_card draws them; the far ones first) and the dots.
The geometry is offsets.inc's YM_*; the labels' sizes and colours are the built asset's pod_ym_* styles (tools/pod_ui.py months()). Not pixel-exact AWTK.
A library: tools/preview/manual_shots_home.py draws the manual's shot with it."""
import os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from PIL import Image, ImageDraw
import pod_ui as U

O = U.OFFSETS
SS = 4   # the supersampling of the paper's turn (smooth edges, as ym_turn's)
TILT = (-25, 20, -10, 18, -22, 12)   # ym_tilt: tenths of a degree, positive clockwise
MONTHS = ('January', 'February', 'March', 'April', 'May', 'June', 'July', 'August', 'September', 'October', 'November', 'December')
PAPER, MONTH_INK, ALBUM_INK, TAG_FILL, TAG_INK = (0xF4, 0xF1, 0xEA), (0x22, 0x22, 0x22), (0x55, 0x55, 0x55), (0x2A, 0x2A, 0x2A), (0xF4, 0xF1, 0xEA)


def _rgb(word):
    """A color_t word (A<<24 | B<<16 | G<<8 | R) as (R, G, B)."""
    return (word & 255, word >> 8 & 255, word >> 16 & 255)


def _paper(cover):
    """The paper YM_PAPER_W x YM_PAPER_H with the cover (an RGB image, YM_ART square) YM_PAD in, at SS times the size."""
    p = Image.new('RGBA', (O['YM_PAPER_W'] * SS, O['YM_PAPER_H'] * SS), PAPER + (255,))
    p.paste(cover.convert('RGB').resize((O['YM_ART'] * SS, O['YM_ART'] * SS), Image.LANCZOS), (O['YM_PAD'] * SS, O['YM_PAD'] * SS))
    return p


def _turned(i, cover):
    """Postcard i turned by its tilt, YM_BMP_W x YM_BMP_H RGBA, the paper centred."""
    big = Image.new('RGBA', (O['YM_BMP_W'] * SS, O['YM_BMP_H'] * SS), (0, 0, 0, 0))
    p = _paper(cover)
    big.alpha_composite(p, ((big.width - p.width) // 2, (big.height - p.height) // 2))
    big = big.rotate(-TILT[i % 6] / 10, resample=Image.BICUBIC, center=(big.width / 2, big.height / 2))
    return big.resize((O['YM_BMP_W'], O['YM_BMP_H']), Image.LANCZOS)


def _anchor(i, cx, cy, x, y, h):
    """ym_text's box top-left: (x, y) of the paper (a line h high) turned about the paper's middle at (cx, cy)."""
    s = TILT[i % 6] * 114 / 65536
    lx, ly = x - O['YM_PAPER_W'] / 2, y + h / 2 - O['YM_PAPER_H'] / 2
    return cx + lx - s * ly, cy + ly + s * lx - h / 2


def section_image(s, cards, at=0, year_ago=None):
    """The section (SH_W x YM_SEC_H): cards [(month 1..12, year, album, cover image)] newest first, postcard `at` in the middle;
    year_ago: the index of the month twelve back (its tag), None for none."""
    im = Image.new('RGBA', (U.SH_W, O['YM_SEC_H']), (0, 0, 0, 255))
    s.text(im, U.SH_HEAD_X + 2, U.SH_HEAD_TOP + U.SH_HEAD_H / 2, s.clip(s.strings.get('Your Months', 'Your Months'), U.SH_HEAD_PX, U.SH_HEAD_W - 4), U.SH_HEAD_PX)
    room, pos, cy = O['YM_PAPER_W'] - 2 * O['YM_PAD'], at * O['YM_STEP'], O['YM_CARD_Y'] + O['YM_BMP_H'] // 2
    far = (O['YM_CX'] + O['YM_BMP_W'] // 2) // O['YM_STEP'] + 1
    order = [at + k * d for d in range(far, -1, -1) for k in ((-1, 1) if d else (1,))]
    for i in order:
        if not 0 <= i < len(cards): continue
        m, y, album, cover = cards[i]
        cx = O['YM_CX'] + i * O['YM_STEP'] - pos
        if cx + O['YM_BMP_W'] // 2 < 0 or cx - O['YM_BMP_W'] // 2 > U.SH_W: continue
        im.alpha_composite(_turned(i, cover), (cx - O['YM_BMP_W'] // 2, O['YM_CARD_Y']))
        tag = s.strings.get('a year ago', 'a year ago') if i == year_ago else None
        tag_w = s.font.width(tag, O['YM_TAG_PX']) if tag else 0
        month = s.clip(f'{MONTHS[m - 1]} {y}', O['YM_MONTH_PX'], room)
        for text, ty, th, px, ink in ((month, O['YM_MONTH_Y'], O['YM_MONTH_H'], O['YM_MONTH_PX'], MONTH_INK),
                                      (s.clip(album, O['YM_ALBUM_PX'], room), O['YM_ALBUM_Y'], O['YM_ALBUM_H'], O['YM_ALBUM_PX'], ALBUM_INK)):
            x, ty0 = _anchor(i, cx, cy, O['YM_PAD'], ty, th)
            s.text(im, x, ty0 + th / 2, text, px, ink)
        if tag:
            x, ty0 = _anchor(i, cx, cy, O['YM_PAD'] + O['YM_TAG_INSET'], O['YM_PAD'] + O['YM_TAG_INSET'], O['YM_TAG_H'])
            cap = Image.new('RGBA', ((tag_w + 2 * O['YM_TAG_PAD']) * SS, O['YM_TAG_H'] * SS), (0, 0, 0, 0))
            ImageDraw.Draw(cap).rounded_rectangle((0, 0, cap.width - 1, cap.height - 1), radius=O['YM_TAG_H'] * SS // 2, fill=TAG_FILL + (255,))
            im.alpha_composite(cap.resize((cap.width // SS, cap.height // SS), Image.LANCZOS), (int(x), int(ty0)))
            s.text(im, x + O['YM_TAG_PAD'], ty0 + O['YM_TAG_H'] / 2, tag, O['YM_TAG_PX'], TAG_INK)
    n = len(cards)
    if n > 1:   # the dots
        d = ImageDraw.Draw(im)
        w = n * O['YM_DOT'] + (n - 1) * O['YM_DOT_GAP']; x0 = O['YM_CX'] - w // 2
        for i in range(n):
            x = x0 + i * (O['YM_DOT'] + O['YM_DOT_GAP'])
            d.ellipse((x, O['YM_DOT_Y'] - O['YM_DOT'] // 2, x + O['YM_DOT'] - 1, O['YM_DOT_Y'] + O['YM_DOT'] // 2 - 1),
                      fill=_rgb(O['YM_DOT_ON'] if i == at else O['YM_DOT_OFF']))
    return im
