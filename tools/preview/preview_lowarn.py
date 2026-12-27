#!/usr/bin/env python3
"""Approximate PIL mock-up of the Line Out warning (patch/loguard.c, docs/modules/lineout.md "Line Out guard"): the red page under the status bar with its title, the dark band, the body,
the white Use Headphones button and the round hold button with its ring, in four states (just opened, the ring a third full, both jacks empty, and German, the longest texts) plus a sheet
of the 13 languages. The geometry and colours are patch/loguard.h's; the texts are the built tree's tables in its font (the title in the lyrics face where it has every glyph, as
ly_title_face). Not pixel-exact AWTK.

  uv run python -I tools/preview/preview_lowarn.py WORKDIR [OUTDIR]       (WORKDIR: the built release tree, work/mod-release; default OUTDIR out/lowarn)
"""
import os, sys
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.dirname(HERE))
from PIL import Image, ImageDraw
import preview, preview_icons as PI, cdefs, build

G = cdefs.defines(os.path.join(build.ROOT, 'patch', 'loguard.h'), strings=True)
BAR = 30   # the status bar above the page's window


def abgr(v):
    """An AWTK colour word (0xAABBGGRR) as RGBA."""
    return (v & 0xff, (v >> 8) & 0xff, (v >> 16) & 0xff, (v >> 24) & 0xff)


def wrap(font, text, px, room):
    words, sep = (text.split(' '), ' ') if ' ' in text else (list(text), '')
    lines, cur = [], ''
    for w in words:
        t = cur + sep + w if cur else w
        if font.width(t, px) <= room or not cur: cur = t
        else: lines.append(cur); cur = w
    return lines + [cur]


def label(s, im, x, y, w, h, px, ink, text, font=None, multi=False):
    font = font or s.font
    lines = wrap(font, text, px, w) if multi else [text]
    lh = round(px * 1.25)
    top = y + (h - lh * len(lines)) / 2 + lh / 2
    for i, t in enumerate(lines):
        s.text(im, x + w / 2, top + i * lh, t, px, ink[:3], anchor='m', font=font)


def disc(im, cx, cy, r, rgba, k=4):
    big = Image.new('RGBA', (2 * r * k, 2 * r * k), (0, 0, 0, 0))
    ImageDraw.Draw(big).ellipse((0, 0, 2 * r * k - 1, 2 * r * k - 1), fill=rgba)
    im.alpha_composite(big.resize((2 * r, 2 * r), Image.LANCZOS), (int(cx - r), int(cy - r)))


def page(s, fill=0, jack=True, pressed=False):
    W, H = G['LG_W'], G['LG_H']
    im = Image.new('RGBA', (W, BAR + H), (0, 0, 0, 255))
    s.text(im, 8, BAR / 2, '12:30', 16, (255, 255, 255))
    v = Image.new('RGBA', (W, H), abgr(G['LG_BG']))
    d = ImageDraw.Draw(v)
    d.rectangle((0, G['LG_BAND_Y'], W - 1, G['LG_BAND_Y'] + G['LG_BAND_H'] - 1), fill=abgr(G['LG_BAND']))
    k, pad, by, bh = 4, G['LG_PAD'], G['LG_BTN_Y'], G['LG_BTN_H']
    big = Image.new('RGBA', ((W - 2 * pad) * k, bh * k), (0, 0, 0, 0))
    ImageDraw.Draw(big).rounded_rectangle((0, 0, (W - 2 * pad) * k - 1, bh * k - 1), radius=bh // 2 * k, fill=(0xdd, 0xdd, 0xdd, 255) if pressed else abgr(G['LG_INK']))
    v.alpha_composite(big.resize((W - 2 * pad, bh), Image.LANCZOS), (pad, by))
    cx, cy, r = G['LG_HOLD_CX'], G['LG_HOLD_CY'], G['LG_HOLD_R']
    disc(v, cx, cy, r, abgr(G['LG_BTN_INK'] if jack else G['LG_BAND']))
    import math
    n, dot = G['LG_RING_N'], G['LG_RING_DOT']
    for i in range(n):
        a = math.radians(5 * i)
        disc(v, cx + G['LG_RING_R'] * math.sin(a), cy - G['LG_RING_R'] * math.cos(a), dot // 2, abgr(G['LG_INK'] if i < fill * n else G['LG_DIM']))
    tr = lambda k_: s.strings.get(k_, k_)   # (the keys are the English texts' pod_i18n keys)
    from pod_i18n import key_for
    t = lambda e: tr(key_for(e))
    title = t('Very loud')
    label(s, v, pad, G['LG_TITLE_Y'], W - 2 * pad, G['LG_TITLE_H'], G['LG_TITLE_PX'], abgr(G['LG_INK']), title, font=s.title_face(title))
    label(s, v, pad, G['LG_BAND_Y'], W - 2 * pad, G['LG_BAND_H'], G['LG_BAND_PX'], abgr(G['LG_INK']), t('Can damage your hearing'))
    label(s, v, pad, G['LG_BODY_Y'], W - 2 * pad, G['LG_BODY_H'], G['LG_BODY_PX'], abgr(G['LG_INK']), t('Never use with earphones. Is an amplifier connected?'), multi=True)
    label(s, v, pad, by, W - 2 * pad, bh, G['LG_BTN_PX'], abgr(G['LG_BTN_INK']), t('Use Headphones'))
    label(s, v, cx - r, cy - r, 2 * r, 2 * r, G['LG_HOLD_PX'], abgr(G['LG_INK']), t('Line Out'), multi=True)
    cap = t('Hold 3 seconds for Line Out') if jack else t('Plug in the amplifier first')
    label(s, v, pad, G['LG_CAP_Y'], W - 2 * pad, G['LG_CAP_H'], G['LG_CAP_PX'], abgr(G['LG_INK'] if jack else G['LG_DIM']), cap, multi=True)
    im.alpha_composite(v, (0, BAR))
    return im


def sheet(shots, cols, gap=12):
    w, h = shots[0].size
    rows = (len(shots) + cols - 1) // cols
    out = Image.new('RGB', (cols * w + (cols - 1) * gap, rows * h + (rows - 1) * gap), (40, 40, 40))
    for i, im in enumerate(shots): out.paste(im.convert('RGB'), ((i % cols) * (w + gap), (i // cols) * (h + gap)))
    return out


def main():
    work = sys.argv[1]
    out = sys.argv[2] if len(sys.argv) > 2 else os.path.join(preview.build.ROOT, 'out', 'lowarn')
    os.makedirs(out, exist_ok=True)
    import pod_i18n
    side = lambda loc: PI.Side(work, True, pod_i18n.table_for(loc))   # (a stub table holds its twin's language)
    en = side('en_US')
    states = sheet([page(en), page(en, fill=1 / 3), page(en, jack=False), page(side('ge_DE'), fill=0.8)], 4)
    p1 = os.path.join(out, 'lowarn-states.png'); states.save(p1); print('wrote', p1, states.size)
    langs = sheet([page(side(loc)) for loc in pod_i18n.LOCALES], 7)
    p2 = os.path.join(out, 'lowarn-languages.png'); langs.save(p2); print('wrote', p2, langs.size)


if __name__ == '__main__':
    main()
