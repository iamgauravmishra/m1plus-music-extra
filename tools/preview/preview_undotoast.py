#!/usr/bin/env python3
"""Approximate PIL mock-up of the Undo toast (patch/undotoast.c, docs/modules/ui-rules.md "Confirm dialog"): the UT_W x UT_H card UT_BOTTOM above the page window's bottom, the message
"Deleted “name”" (the name cut to fit), Undo in the accent and the shrinking bar, over a list page (Unsupported Files) at the start, half way and in two accents and a long name.
The geometry is offsets.inc's UT_*; the text uses the built font. Not pixel-exact AWTK.

  uv run python -I tools/preview/preview_undotoast.py WORKDIR [OUTDIR]       (WORKDIR: the built release tree, work/mod-release; default OUTDIR out/undotoast)
"""
import os, sys
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.dirname(HERE))
from PIL import Image, ImageDraw
import preview, preview_dailymix as PD, pod_ui as U

O = U.OFFSETS
WIN_Y, WIN_H = 30, 450   # a list page's window under the status bar
CARD = (0x2c, 0x2c, 0x2e)
INK = (0xee, 0xee, 0xee)
NEUTRAL = (0xee, 0xee, 0xec)
ROWS = [('m1plus-albums', '/mnt/data'), ('m1plus-kbzh', '/mnt/data'), ('recently-played', '/mnt/data/m1plus')]


def page(s):
    im = Image.new('RGBA', (320, 480), (0, 0, 0, 255))
    d = ImageDraw.Draw(im)
    s.text(im, 160, WIN_Y + 25, 'Unsupported Files', 20, (255, 255, 255), anchor='m')
    for i, (t, sub) in enumerate(ROWS):
        y = WIN_Y + 50 + 64 * i
        s.text(im, 16, y + 22, t, 21, (255, 255, 255))
        s.text(im, 16, y + 44, sub, 18, (0xaa, 0xaa, 0xaa))
        d.line((16, y + 63, 320, y + 63), fill=(0x26, 0x26, 0x26))
    return im


def fit(s, name, room):
    """ut_fit: "Deleted “name”", the name cut with ... until the whole fits."""
    n = len(name)
    while True:
        t = f'Deleted “{name[:n]}{"..." if n < len(name) else ""}”'
        if not n or PD.width(s, t, O['UT_TEXT_PX']) <= room: return t
        n -= 1
        while n and name[n - 1] == ' ': n -= 1


def toast(s, name, left, acc):
    """The page with the toast, `left` of UT_MS still to run."""
    im = page(s)
    k, w, h = 4, O['UT_W'], O['UT_H']
    x0, y0 = (320 - w) // 2, WIN_Y + WIN_H - h - O['UT_BOTTOM']
    big = Image.new('RGBA', (w * k, h * k), (0, 0, 0, 0))
    ImageDraw.Draw(big).rounded_rectangle((0, 0, w * k - 1, h * k - 1), radius=O['UT_R'] * k, fill=CARD + (255,))
    im.alpha_composite(big.resize((w, h), Image.LANCZOS), (x0, y0))
    bw = (w - 2 * O['UT_PAD']) * left // O['UT_MS']
    if bw > 0:
        ImageDraw.Draw(im).rectangle((x0 + O['UT_PAD'], y0 + O['UT_BAR_Y'], x0 + O['UT_PAD'] + bw - 1, y0 + O['UT_BAR_Y'] + O['UT_BAR_H'] - 1), fill=acc)
    px, mid = O['UT_TEXT_PX'], y0 + (h - O['UT_BAR_H']) / 2
    tw = PD.width(s, 'Undo', px)
    s.text(im, x0 + w - O['UT_PAD'] - tw, mid, 'Undo', px, acc)
    s.text(im, x0 + O['UT_PAD'], mid, fit(s, name, w - O['UT_PAD'] - O['UT_GAP'] - tw - O['UT_PAD']), px, INK)
    return im


def main():
    work = sys.argv[1]
    out = sys.argv[2] if len(sys.argv) > 2 else os.path.join(preview.build.ROOT, 'out', 'undotoast')
    os.makedirs(out, exist_ok=True)
    s = PD.side(work)
    shots = [toast(s, 'm1plus-albums.tmp', O['UT_MS'], NEUTRAL), toast(s, 'm1plus-albums.tmp', O['UT_MS'] // 2, NEUTRAL),
             toast(s, '90s FLAC', O['UT_MS'] * 3 // 4, (230, 120, 40)), toast(s, 'Late night quiet jazz and ambient piano', O['UT_MS'] // 4, (60, 140, 230))]
    sheet = Image.new('RGB', (320 * len(shots) + 12 * (len(shots) - 1), 480), (40, 40, 40))
    for i, im in enumerate(shots): sheet.paste(im.convert('RGB'), (i * 332, 0))
    path = os.path.join(out, 'undo-toast.png')
    sheet.save(path)
    print('wrote', path, sheet.size)


if __name__ == '__main__':
    main()
