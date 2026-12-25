#!/usr/bin/env python3
"""Approximate PIL mock-up of Your Mixes on Home (patch/mixrow.c, docs/modules/mixrow.md): the heading "Your Mixes", the row of mix cards (each its two tones corner to corner, the
lower half darkened towards the foot, BHC_R corners; the name and its line, each one line or two cut at a space), at rest, swiped and pressed, in Light Mode; Home with the row under
the Daily Mix's place. The geometry is offsets.inc's MX_*; the labels' sizes are the built asset's pod_mx_* styles (tools/pod_ui.py mixrow()). Not pixel-exact AWTK; sample data.

  uv run python -I tools/preview/preview_mixrow.py WORKDIR [OUTDIR]       (WORKDIR: the built release tree, work/mod-release; default OUTDIR out/mixrow)
"""
import os, sys
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.dirname(HERE))
from PIL import Image, ImageDraw
import preview, preview_dailymix as PD, pod_ui as U

O = U.OFFSETS
# patch/mixrow.c mx_tones (r | g << 8 | b << 16), in the order of the cards
TONES = ((0x7a4fe0, 0x9a3a6b), (0xc49a2a, 0x7a4a1e), (0x2a8ae0, 0x1e3c9a), (0x8ac43a, 0x4a7a1e), (0xd05a8a, 0x7a2a5a))
SAMPLES = (('Forgotten Favorites', 'Not heard lately'), ('Never Played', 'Still unheard'), ('1990s', 'Your decade mix'), ('Electronic', 'Your genre mix'), ('Jazz', 'Your genre mix'))


def rgb_of(c): return (c & 255, c >> 8 & 255, c >> 16 & 255)


def lerp(a, b, t): return tuple((x * (256 - t) + y * t) >> 8 for x, y in zip(a, b))


def lines(s, text, px, w):
    """mx_text: one line, or two cut at the last space that leaves a first line that fits (the rest cut)."""
    if PD.width(s, text, px) <= w: return [text]
    for k in range(len(text) - 1, 0, -1):
        if text[k] == ' ' and PD.width(s, text[:k], px) <= w: return [text[:k], s.clip(text[k + 1:], px, w)]
    return [s.clip(text, px, w)]


def card_image(s, i, title, line, pressed=False, light=False):
    w, h = O['MX_W'], O['MX_H']
    a, b = rgb_of(TONES[i][0]), rgb_of(TONES[i][1])
    im = Image.new('RGBA', (w, h))
    px = im.load()
    for y in range(h):
        foot = (y - h // 2) * 112 // (h // 2) if y > h // 2 else 0
        for x in range(w):
            c = lerp(a, b, (x + y) * 256 // (w + h))
            c = lerp(c, (255, 255, 255), 168) if light else lerp(c, (0, 0, 0), foot)
            if pressed: c = lerp(c, (0, 0, 0), O['MX_PRESS'])
            px[x, y] = c + (255,)
    k = 4
    m = Image.new('L', (w * k, h * k), 0); ImageDraw.Draw(m).rounded_rectangle((0, 0, w * k - 1, h * k - 1), radius=O['BHC_R'] * k, fill=255)
    im.putalpha(m.resize((w, h), Image.LANCZOS))
    ink = (0x22, 0x22, 0x22) if light else (255, 255, 255)
    x, tw = O['MX_TEXT_X'], O['MX_TEXT_W']
    t = lines(s, title, O['MX_TITLE_PX'], tw)
    for j, l in enumerate(t):
        y = O['MX_TITLE_Y'] - (len(t) - 1 - j) * O['MX_TITLE_H']
        s.text(im, x, y + O['MX_TITLE_H'] / 2, l, O['MX_TITLE_PX'], ink)
    for j, l in enumerate(lines(s, line, O['MX_SUB_PX'], tw)):
        s.text(im, x, O['MX_SUB_Y'] + j * O['MX_SUB_H'] + O['MX_SUB_H'] / 2, l, O['MX_SUB_PX'], ink)
    return im


def section_image(s, samples=SAMPLES, pos=0, pressed=-1, light=False):
    bg = (0xf2, 0xf2, 0xf7, 255) if light else (0, 0, 0, 255)
    im = Image.new('RGBA', (U.SH_W, O['MX_SEC_H']), bg)
    s.text(im, U.SH_HEAD_X, U.SH_HEAD_TOP + U.SH_HEAD_H / 2, s.strings.get('Your Mixes', 'Your Mixes'), U.SH_HEAD_PX, (0x22, 0x22, 0x22) if light else (255, 255, 255))
    row = Image.new('RGBA', (U.SH_W, O['MX_H']), (0, 0, 0, 0))
    for i, (title, line) in enumerate(samples):
        x = O['MX_X'] + i * O['MX_STEP'] - pos
        if x + O['MX_W'] <= 0 or x >= U.SH_W: continue
        c = card_image(s, i, s.strings.get(title, title), s.strings.get(line, line), pressed=i == pressed, light=light)
        row.alpha_composite(c.crop((max(0, -x), 0, min(O['MX_W'], U.SH_W - x), O['MX_H'])), (max(0, x), 0))
    im.alpha_composite(row, (0, O['MX_TOP']))
    return im


def main():
    work = sys.argv[1]
    out = sys.argv[2] if len(sys.argv) > 2 else os.path.join(preview.build.ROOT, 'out', 'mixrow')
    os.makedirs(out, exist_ok=True)
    save = lambda name, im: (im.save(os.path.join(out, name)), print('wrote', os.path.join(out, name), im.size))
    s = PD.side(work)
    bar = ('Blue in Green (Remastered, Mono Version)', 'Miles Davis', (70, 110, 190))
    scroll = (len(preview.P.DEFAULT_MENU) + 1) * U.ROW_H - 60
    # (minibar_page has no slot of its own for this section: it is passed as `daily`, the first section it stacks under the rows)
    save('home-with-row.png', preview.minibar_page(s, *bar, shelf=(preview.SHELF_ALBUMS,), daily=section_image(s), scroll=scroll))
    max_pos = O['MX_X'] + (len(SAMPLES) - 1) * O['MX_STEP'] + O['MX_W'] + O['MX_X'] - U.SH_W
    frames = [section_image(s), section_image(s, pos=O['MX_STEP']), section_image(s, pos=max_pos), section_image(s, pressed=0), section_image(s, light=True)]
    sheet = Image.new('RGB', (U.SH_W + 24, (O['MX_SEC_H'] + 12) * len(frames) + 12), (0, 0, 0))
    for i, f in enumerate(frames): sheet.paste(f.convert('RGB'), (12, 12 + i * (O['MX_SEC_H'] + 12)))
    save('rows.png', sheet)
    save('rows-2x.png', sheet.resize((sheet.width * 2, sheet.height * 2), Image.NEAREST))


if __name__ == '__main__':
    main()
