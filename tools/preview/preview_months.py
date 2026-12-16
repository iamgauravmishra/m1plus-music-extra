#!/usr/bin/env python3
"""Approximate PIL mock-up of the Your Months section of Home (patch/months.c, docs/modules/months.md): the heading, the stack of tilted postcards
(each the paper, the cover and the month and album lines drawn flat and then turned together, as ym_flat and ym_turn make them; the far ones first) and the dots.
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


def _paper(s, cover, month, album, tag):
    """The flat paper YM_PAPER_W x YM_PAPER_H as ym_flat makes it: the cover (an RGB image, YM_ART square) YM_PAD in, the month and the album under it, the tag on the
    cover's top left corner (None: none)."""
    p = Image.new('RGBA', (O['YM_PAPER_W'], O['YM_PAPER_H']), PAPER + (255,))
    p.paste(cover.convert('RGB').resize((O['YM_ART'], O['YM_ART']), Image.LANCZOS), (O['YM_PAD'], O['YM_PAD']))
    room = O['YM_PAPER_W'] - 2 * O['YM_PAD']
    s.text(p, O['YM_PAD'], O['YM_MONTH_Y'] + O['YM_MONTH_H'] / 2, s.clip(month, O['YM_MONTH_PX'], room), O['YM_MONTH_PX'], MONTH_INK)
    s.text(p, O['YM_PAD'], O['YM_ALBUM_Y'] + O['YM_ALBUM_H'] / 2, s.clip(album, O['YM_ALBUM_PX'], room), O['YM_ALBUM_PX'], ALBUM_INK)
    if tag:
        t0 = O['YM_PAD'] + O['YM_TAG_INSET']
        tag_w = s.font.width(tag, O['YM_TAG_PX'])
        cap = Image.new('RGBA', ((tag_w + 2 * O['YM_TAG_PAD']) * SS, O['YM_TAG_H'] * SS), (0, 0, 0, 0))
        ImageDraw.Draw(cap).rounded_rectangle((0, 0, cap.width - 1, cap.height - 1), radius=O['YM_TAG_H'] * SS // 2, fill=TAG_FILL + (255,))
        p.alpha_composite(cap.resize((cap.width // SS, cap.height // SS), Image.LANCZOS), (t0, t0))
        s.text(p, t0 + O['YM_TAG_PAD'], t0 + O['YM_TAG_H'] / 2, tag, O['YM_TAG_PX'], TAG_INK)
    return p


def _turned(i, paper):
    """Postcard i's flat paper turned by its tilt with its lines, YM_BMP_W x YM_BMP_H RGBA, the paper centred."""
    big = Image.new('RGBA', (O['YM_BMP_W'] * SS, O['YM_BMP_H'] * SS), (0, 0, 0, 0))
    p = paper.resize((paper.width * SS, paper.height * SS), Image.BICUBIC)
    big.alpha_composite(p, ((big.width - p.width) // 2, (big.height - p.height) // 2))
    big = big.rotate(-TILT[i % 6] / 10, resample=Image.BICUBIC, center=(big.width / 2, big.height / 2))
    return big.resize((O['YM_BMP_W'], O['YM_BMP_H']), Image.LANCZOS)


def section_image(s, cards, at=0, year_ago=None):
    """The section (SH_W x YM_SEC_H): cards [(month 1..12, year, album, cover image)] newest first, postcard `at` in the middle;
    year_ago: the index of the month twelve back (its tag), None for none."""
    im = Image.new('RGBA', (U.SH_W, O['YM_SEC_H']), (0, 0, 0, 255))
    s.text(im, U.SH_HEAD_X + 2, U.SH_HEAD_TOP + U.SH_HEAD_H / 2, s.clip(s.strings.get('Your Months', 'Your Months'), U.SH_HEAD_PX, U.SH_HEAD_W - 4), U.SH_HEAD_PX)
    pos = at * O['YM_STEP']
    far = (O['YM_CX'] + O['YM_BMP_W'] // 2) // O['YM_STEP'] + 1
    order = [at + k * d for d in range(far, -1, -1) for k in ((-1, 1) if d else (1,))]
    for i in order:
        if not 0 <= i < len(cards): continue
        m, y, album, cover = cards[i]
        cx = O['YM_CX'] + i * O['YM_STEP'] - pos
        if cx + O['YM_BMP_W'] // 2 < 0 or cx - O['YM_BMP_W'] // 2 > U.SH_W: continue
        tag = s.strings.get('a year ago', 'a year ago') if i == year_ago else None
        im.alpha_composite(_turned(i, _paper(s, cover, f'{MONTHS[m - 1]} {y}', album, tag)), (cx - O['YM_BMP_W'] // 2, O['YM_CARD_Y']))
    n = len(cards)
    if n > 1:   # the dots
        d = ImageDraw.Draw(im)
        w = n * O['YM_DOT'] + (n - 1) * O['YM_DOT_GAP']; x0 = O['YM_CX'] - w // 2
        for i in range(n):
            x = x0 + i * (O['YM_DOT'] + O['YM_DOT_GAP'])
            d.ellipse((x, O['YM_DOT_Y'] - O['YM_DOT'] // 2, x + O['YM_DOT'] - 1, O['YM_DOT_Y'] + O['YM_DOT'] // 2 - 1),
                      fill=_rgb(O['YM_DOT_ON'] if i == at else O['YM_DOT_OFF']))
    return im
