#!/usr/bin/env python3
"""Approximate PIL mock-up of Continue albums and playlists on Home (patch/contplaces.c, docs/modules/contplaces.md): the heading "Continue", the row of cards (the baked card with BHC_R
corners and the white play disc, the cover, the album or playlist, the song and its second, the #FF6B6B progress bar), at rest and swiped to the second card; Home with it under the
Continue card's place. The geometry is offsets.inc's CP_*; the labels' sizes and colours are the built asset's pod_cp_* styles (tools/pod_ui.py contp()). Not pixel-exact AWTK; sample data.

  uv run python -I tools/preview/preview_contplaces.py WORKDIR [OUTDIR]       (WORKDIR: the built release tree, work/mod-release; default OUTDIR out/contplaces)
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
# (album or playlist, song, row, rows, second, length, cover tone)
SAMPLES = (('Kind of Blue', 'Blue in Green', 2, 5, 133, 337, (70, 110, 190)), ('Road Trip', 'Hyperballad', 7, 24, 65, 321, (190, 90, 120)),
           ('Music Has the Right to Children', 'Roygbiv', 4, 17, 48, 151, (150, 120, 70)), ('Homogenic', 'Jóga', 1, 10, 201, 305, None))


def rgb(hexs): return tuple(int(hexs.lstrip('#')[i:i + 2], 16) for i in (0, 2, 4))


def word(c): return (c & 255, c >> 8 & 255, c >> 16 & 255)   # a color_t word (0xAABBGGRR) as RGB


def card_w(n): return O['CP_W'] if n == 1 else O['CP_W_N']   # cpl_w: one place as wide as the other Home cards


def card_image(s, name, song, at, n, sec, length, cover, pressed=False, w=None):
    """A card (w x CP_H) as cpl_bake and cpl_on_paint make it."""
    k, w, h = 4, w or O['CP_W'], O['CP_H']
    g = 28 + (O['CP_PRESS'] if pressed else 0)
    big = Image.new('RGBA', (w * k, h * k), (0, 0, 0, 0)); d = ImageDraw.Draw(big)
    d.rounded_rectangle((0, 0, w * k - 1, h * k - 1), radius=O['BHC_R'] * k, fill=(g, g, g, 255))
    cx, cy, r = (w - O['CP_DISC_DX']) * k, O['CP_DISC_CY'] * k, O['CP_DISC_R'] * k
    disc = 0xd8 if pressed else 0xf2
    d.ellipse((cx - r, cy - r, cx + r, cy + r), fill=(disc, disc, disc, 255))
    gx = cx + k
    d.polygon([(gx - 5 * k, cy - 7 * k), (gx - 5 * k, cy + 7 * k), (gx + 7 * k, cy)], fill=(0x1c, 0x1c, 0x1c, 255))
    im = Image.new('RGBA', (w, h), (0, 0, 0, 255)); im.alpha_composite(big.resize((w, h), Image.LANCZOS))
    a = O['CP_ART']
    art = PI.sample_cover(cover, a).convert('RGBA')
    am = Image.new('L', (a * k, a * k), 0); ImageDraw.Draw(am).rounded_rectangle((0, 0, a * k - 1, a * k - 1), radius=O['CP_ART_R'] * k, fill=255)
    im.paste(art, (O['CP_PAD'], O['CP_PAD']), am.resize((a, a), Image.LANCZOS))
    x, tw = O['CP_TEXT_X'], w - O['CP_TEXT_X'] - O['CP_TEXT_END']
    s.text(im, x, O['CP_TITLE_Y'] + O['CP_TITLE_H'] / 2, s.clip(name, O['CP_TITLE_PX'], tw), O['CP_TITLE_PX'], rgb(INK_RGB))
    s.text(im, x, O['CP_SUB_Y'] + O['CP_SUB_H'] / 2, s.clip(f'{song} \u00b7 {sec // 60}:{sec % 60:02d}', O['CP_SUB_PX'], tw), O['CP_SUB_PX'], rgb(SUB_RGB))
    bw = w - O['CP_TEXT_X'] - O['CP_PAD']
    fill = min(bw, max(O['CP_BAR_H'], round((at + sec / length) * bw / n)))
    dd = ImageDraw.Draw(im)
    dd.rectangle((x, O['CP_BAR_Y'], x + bw - 1, O['CP_BAR_Y'] + O['CP_BAR_H'] - 1), fill=word(O['CN_TRACK_RGB']))
    dd.rectangle((x, O['CP_BAR_Y'], x + fill - 1, O['CP_BAR_Y'] + O['CP_BAR_H'] - 1), fill=word(O['CP_BAR_RGB']))
    return im


def section_image(s, samples=SAMPLES, pos=0, pressed=-1):
    """The Home list's section (SH_W x CP_SEC_H): the heading, the row of cards moved pos px."""
    im = Image.new('RGBA', (U.SH_W, O['CP_SEC_H']), (0, 0, 0, 255))
    s.text(im, U.SH_HEAD_X, U.SH_HEAD_TOP + U.SH_HEAD_H / 2, s.strings.get('Continue', 'Continue'), U.SH_HEAD_PX, rgb(U.SH_TITLE_RGB))
    row = Image.new('RGBA', (U.SH_W, O['CP_H']), (0, 0, 0, 0))
    w = card_w(len(samples))
    for i, smp in enumerate(samples):
        x = O['CP_X'] + i * (w + O['CP_GAP']) - pos
        if x + w <= 0 or x >= U.SH_W: continue
        c = card_image(s, *smp, pressed=i == pressed, w=w)
        row.alpha_composite(c.crop((max(0, -x), 0, min(w, U.SH_W - x), O['CP_H'])), (max(0, x), 0))
    im.alpha_composite(row, (0, O['CP_TOP']))
    return im


def main():
    work = sys.argv[1]
    out = sys.argv[2] if len(sys.argv) > 2 else os.path.join(preview.build.ROOT, 'out', 'contplaces')
    os.makedirs(out, exist_ok=True)
    save = lambda name, im: (im.save(os.path.join(out, name)), print('wrote', os.path.join(out, name), im.size))
    s = PD.side(work)
    bar = ('Blue in Green (Remastered, Mono Version)', 'Miles Davis', (70, 110, 190))
    scroll = (len(preview.P.DEFAULT_MENU) + 1) * U.ROW_H - 60
    # (minibar_page has no slot of its own for this section: it is passed as `daily`, the first section it stacks under the rows)
    save('home-with-row.png', preview.minibar_page(s, *bar, shelf=(preview.SHELF_ALBUMS,), daily=section_image(s), scroll=scroll))
    three, step = SAMPLES[:3], O['CP_W_N'] + O['CP_GAP']
    max_pos = (len(three) - 1) * step + O['CP_W_N'] - O['CP_W']   # cpl_max_pos: the last card's right edge on CP_X + CP_W
    frames = [section_image(s, samples=SAMPLES[:1]), section_image(s, samples=three), section_image(s, samples=three, pos=step), section_image(s, samples=three, pos=max_pos),
              section_image(s, samples=three, pressed=0)]
    sheet = Image.new('RGB', (U.SH_W + 24, (O['CP_SEC_H'] + 12) * len(frames) + 12), (0, 0, 0))
    for i, f in enumerate(frames): sheet.paste(f.convert('RGB'), (12, 12 + i * (O['CP_SEC_H'] + 12)))
    save('rows.png', sheet)
    save('rows-2x.png', sheet.resize((sheet.width * 2, sheet.height * 2), Image.NEAREST))


if __name__ == '__main__':
    main()
