#!/usr/bin/env python3
"""Approximate PIL mock-up of Album of the Day on Home (patch/aotd.c, docs/modules/aotd.md): the heading, the card washed from the cover's tone into #1C1C1E at 120 degrees with BHC_R
corners, the cover, the album, the artist and the year; Home under the Daily Mix card with it. The geometry is offsets.inc's AD_*; the labels' sizes and colours are the built asset's
pod_ad_* styles (tools/pod_ui.py aotd()). Not pixel-exact AWTK; sample data.

  uv run python -I tools/preview/preview_aotd.py WORKDIR [OUTDIR]       (WORKDIR: the built release tree, work/mod-release; default OUTDIR out/aotd)
"""
import os, sys
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.dirname(HERE))
from PIL import Image, ImageDraw
import preview, preview_icons as PI, preview_dailymix as PD, pod_ui as U
from pod_roles import INK_RGB, SUB_RGB

O = U.OFFSETS
CARD = (28, 28, 28)
SAMPLES = (('Kind of Blue', 'Miles Davis', 1959, (70, 110, 190)), ('Music Has the Right to Children', 'Boards of Canada', 1998, (150, 120, 70)),
           ('Homogenic', 'Björk', 1997, (190, 90, 120)), ('Untitled Field Recordings', 'Unknown Artist', 0, None))


def rgb(hexs): return tuple(int(hexs.lstrip('#')[i:i + 2], 16) for i in (0, 2, 4))


def tone(c):
    """The cover's tone darkened as ad_bake does: the brightest channel at most AD_TONE_MAX."""
    k = max(c)
    return tuple(v * O['AD_TONE_MAX'] // k for v in c) if k > O['AD_TONE_MAX'] else c


def card_image(s, album, artist, year, cover, pressed=False):
    """The card (AD_W x AD_H) as ad_bake and ad_on_paint make it."""
    k, w, h = 4, O['AD_W'], O['AD_H']
    fill = Image.new('RGBA', (w, h))
    px = fill.load()
    t = tone(cover) if cover else None
    for y in range(h):
        for x in range(w):
            if t is None: c = CARD
            else:
                f = min(1, max(0, ((x + 0.5 - w / 2) * 0.866 + (y + 0.5 - h / 2) * 0.5) / (w * 0.866 + h * 0.5) + 0.5))
                c = tuple(round(a + (b - a) * f) for a, b in zip(t, (0x1c, 0x1c, 0x1e)))
                if pressed: c = tuple(v + O['AD_PRESS'] for v in c)
            px[x, y] = c + (255,)
    mask = Image.new('L', (w * k, h * k), 0); ImageDraw.Draw(mask).rounded_rectangle((0, 0, w * k - 1, h * k - 1), radius=O['BHC_R'] * k, fill=255)
    im = Image.new('RGBA', (w, h), (0, 0, 0, 255)); im.paste(fill, (0, 0), mask.resize((w, h), Image.LANCZOS))
    a = O['AD_ART']
    art = PI.sample_cover(cover, a).convert('RGBA')
    am = Image.new('L', (a * k, a * k), 0); ImageDraw.Draw(am).rounded_rectangle((0, 0, a * k - 1, a * k - 1), radius=O['AD_ART_R'] * k, fill=255)
    im.paste(art, (O['AD_PAD'], O['AD_PAD']), am.resize((a, a), Image.LANCZOS))
    x, tw = O['AD_TEXT_X'], O['AD_TEXT_W']
    lines = [(O['AD_TITLE_Y'], O['AD_TITLE_H'], O['AD_TITLE_PX'], INK_RGB, album), (O['AD_ARTIST_Y'], O['AD_LINE_H'], O['AD_LINE_PX'], '#DDDDDD', artist)]
    if year: lines.append((O['AD_YEAR_Y'], O['AD_LINE_H'], O['AD_LINE_PX'], SUB_RGB, str(year)))
    for y, hh, size, col, t_ in lines:
        s.text(im, x, y + hh / 2, s.clip(t_, size, tw), size, rgb(col) if isinstance(col, str) else col)
    return im


def section_image(s, *sample, **kw):
    """The Home list's section (SH_W x AD_SEC_H): the heading, the card at (AD_X, AD_TOP)."""
    im = Image.new('RGBA', (U.SH_W, O['AD_SEC_H']), (0, 0, 0, 255))
    s.text(im, U.SH_HEAD_X, U.SH_HEAD_TOP + U.SH_HEAD_H / 2, s.strings.get('Album of the Day', 'Album of the Day'), U.SH_HEAD_PX, rgb(U.SH_TITLE_RGB))
    im.alpha_composite(card_image(s, *sample, **kw), (O['AD_X'], O['AD_TOP']))
    return im


def main():
    work = sys.argv[1]
    out = sys.argv[2] if len(sys.argv) > 2 else os.path.join(preview.build.ROOT, 'out', 'aotd')
    os.makedirs(out, exist_ok=True)
    save = lambda name, im: (im.save(os.path.join(out, name)), print('wrote', os.path.join(out, name), im.size))
    s = PD.side(work)
    bar = ('Blue in Green (Remastered, Mono Version)', 'Miles Davis', (70, 110, 190))
    daily = PD.section_image(s, PD.PALETTES[0][1])
    scroll = (len(preview.P.DEFAULT_MENU) + 1) * U.ROW_H - 60
    # (minibar_page has no slot of its own for this section: it is passed as `months`, which minibar_page puts right after Daily Mix, Album of the Day's default place)
    save('home-with-card.png', preview.minibar_page(s, *bar, shelf=(preview.SHELF_ALBUMS,), daily=daily, months=section_image(s, *SAMPLES[0]), scroll=scroll + U.OFFSETS['DM_SEC_H']))
    cards = [card_image(s, *SAMPLES[i]) for i in range(4)] + [card_image(s, *SAMPLES[0], pressed=True)]
    w, h = O['AD_W'], O['AD_H']
    sheet = Image.new('RGB', (w * 2 + 36, (h + 12) * 3 + 12), (0, 0, 0))
    for i, c in enumerate(cards): sheet.paste(c.convert('RGB'), (12 + i % 2 * (w + 12), 12 + i // 2 * (h + 12)))
    save('cards.png', sheet)
    save('cards-2x.png', sheet.resize((sheet.width * 2, sheet.height * 2), Image.NEAREST))


if __name__ == '__main__':
    main()
