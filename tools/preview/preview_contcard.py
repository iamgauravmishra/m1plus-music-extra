#!/usr/bin/env python3
"""Approximate PIL mock-up of the Continue card on Home (patch/contcard.c, docs/modules/contcard.md): the card grey with BHC_R corners, the cover, the kind, the book or show,
the time left with the part or episode, the progress bar and the play disc; Home's top with and without it. The geometry is offsets.inc's CN_*; the labels' sizes and colours
are the built asset's pod_cn_* styles (tools/pod_ui.py cont()). Not pixel-exact AWTK; sample data.

  uv run python -I tools/preview/preview_contcard.py WORKDIR [OUTDIR]       (WORKDIR: the built release tree, work/mod-release; default OUTDIR out/contcard)
"""
import os, sys
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.dirname(HERE))
from PIL import Image, ImageDraw
import preview, preview_icons as PI, preview_dailymix as PD, preview_months as PM, mod_icons as M, pod_ui as U
from pod_roles import INK_RGB, SUB_RGB

O = U.OFFSETS
CARD = (28, 28, 28)            # tb_cpx(28, ..) under the Black background
PRESSED = (0x2c, 0x2c, 0x2e)   # the pressed grey (0x2e2c2c, as B G R)
WHITE = (255, 255, 255)
SAMPLES = (('Continue · Audiobook', 'The Hobbit', 1200, 'Chapter 07 - Queer Lodgings', 1800 * 3, 1800 * 7, (150, 90, 50)),
           ('Continue · Podcast', 'Hardcore History', 2700, 'Ep. 72 - Twilight of the Aesir', 900, 3600, (60, 110, 160)))


def rgb(hexs): return tuple(int(hexs.lstrip('#')[i:i + 2], 16) for i in (0, 2, 4))


def left(sec):
    """pc_left_text: "1h 05m left" / "45m left"."""
    h, m = sec // 3600, sec % 3600 // 60
    return f'{h}h {m:02}m left' if h else f'{max(m, 1)}m left'


def card_image(s, kind, name, left_s, item, pos, ln, cover, pressed=False, acc=None):
    """The card (BHC_W x CN_H) as cn_bake and cn_on_paint make it."""
    k, w, h = 4, O['BHC_W'], O['CN_H']
    big = Image.new('RGBA', (w * k, h * k), (0, 0, 0, 0))
    ImageDraw.Draw(big).rounded_rectangle((0, 0, w * k - 1, h * k - 1), radius=O['BHC_R'] * k, fill=(PRESSED if pressed else CARD) + (255,))
    im = Image.new('RGBA', (w, h), (0, 0, 0, 255)); im.alpha_composite(big.resize((w, h), Image.LANCZOS))
    d = ImageDraw.Draw(im)
    played = max(O['CN_BAR_H'], O['CN_TEXT_W'] * pos // ln)
    d.rectangle((O['CN_TEXT_X'], O['CN_BAR_Y'], O['CN_TEXT_X'] + O['CN_TEXT_W'] - 1, O['CN_BAR_Y'] + O['CN_BAR_H'] - 1), fill=PM._rgb(O['CN_TRACK_RGB']))
    d.rectangle((O['CN_TEXT_X'], O['CN_BAR_Y'], O['CN_TEXT_X'] + played - 1, O['CN_BAR_Y'] + O['CN_BAR_H'] - 1), fill=acc or WHITE)
    a = O['CN_ART']
    art = PI.sample_cover(cover, a).convert('RGBA')
    mask = Image.new('L', (a * k, a * k), 0); ImageDraw.Draw(mask).rounded_rectangle((0, 0, a * k - 1, a * k - 1), radius=O['CN_ART_R'] * k, fill=255)
    im.paste(art, (O['CN_PAD'], O['CN_PAD']), mask.resize((a, a), Image.LANCZOS))
    x, tw = O['CN_TEXT_X'], O['CN_TEXT_W']
    tr = lambda t: s.strings.get(t, t)
    for y, hh, px, col, t in ((O['CN_KIND_Y'], O['CN_KIND_H'], O['CN_KIND_PX'], SUB_RGB, tr(kind)), (O['CN_TITLE_Y'], O['CN_TITLE_H'], O['CN_TITLE_PX'], INK_RGB, name),
                              (O['CN_SUB_Y'], O['CN_SUB_H'], O['CN_SUB_PX'], SUB_RGB, f'{left(left_s)} · {item}')):
        s.text(im, x, y + hh / 2, s.clip(t, px, tw), px, rgb(col) if isinstance(col, str) else col)
    disc = Image.open(os.path.join(M.PNG, 'cn_play_down.png' if pressed else 'cn_play.png')).convert('RGBA')
    im.alpha_composite(disc, (O['CN_DISC_X'], O['CN_DISC_Y']))
    return im


def section_image(s, *sample, **kw):
    """The Home list's section (SH_W x CN_SEC_H): the card at (BHC_X, CN_TOP)."""
    im = Image.new('RGBA', (U.SH_W, O['CN_SEC_H']), (0, 0, 0, 255))
    im.alpha_composite(card_image(s, *sample, **kw), (O['BHC_X'], O['CN_TOP']))
    return im


def main():
    work = sys.argv[1]
    out = sys.argv[2] if len(sys.argv) > 2 else os.path.join(preview.build.ROOT, 'out', 'contcard')
    os.makedirs(out, exist_ok=True)
    save = lambda name, im: (im.save(os.path.join(out, name)), print('wrote', os.path.join(out, name), im.size))
    s = PD.side(work)
    bar = ('Blue in Green (Remastered, Mono Version)', 'Miles Davis', (70, 110, 190))
    daily = PD.section_image(s, PD.PALETTES[0][1])
    shelf = (preview.SHELF_ALBUMS,)
    book = section_image(s, *SAMPLES[0])
    home_with = preview.minibar_page(s, *bar, shelf=shelf, daily=daily, cont=book, scroll=0)
    home_without = preview.minibar_page(s, *bar, shelf=shelf, daily=daily, scroll=0)
    scroll = (len(preview.P.DEFAULT_MENU) + 1) * U.ROW_H - 60   # the rows' foot: the card under the last row
    save('home-with-card.png', preview.minibar_page(s, *bar, shelf=shelf, daily=daily, cont=book, scroll=scroll))
    save('home-without-card.png', preview.minibar_page(s, *bar, shelf=shelf, daily=daily, scroll=scroll))
    cards = [card_image(s, *SAMPLES[0]), card_image(s, *SAMPLES[1]), card_image(s, *SAMPLES[0], pressed=True), card_image(s, *SAMPLES[1], acc=(230, 120, 40))]
    sheet = Image.new('RGB', (O['BHC_W'] * 2 + 36, (O['CN_H'] + 12) * 2 + 12), (0, 0, 0))
    for i, c in enumerate(cards): sheet.paste(c.convert('RGB'), (12 + i % 2 * (O['BHC_W'] + 12), 12 + i // 2 * (O['CN_H'] + 12)))
    save('cards.png', sheet)
    save('cards-2x.png', sheet.resize((sheet.width * 2, sheet.height * 2), Image.NEAREST))
    both = Image.new('RGB', (home_with.width * 2 + 12, home_with.height), (40, 40, 40))
    both.paste(home_with, (0, 0)); both.paste(home_without, (home_with.width + 12, 0))
    save('home-top-with-without.png', both)


if __name__ == '__main__':
    main()
