#!/usr/bin/env python3
"""PIL mock-up of the Output tile's long press (docs/modules/pulldown.md "Output long press"): the pull-down as the tree lays it out (preview.py's controls()), the Output tile marked
where it is held, and the Line Out Level picker it opens (preview_settings.py's draw_page of m1plus_pslolevel, Settings' own page). Approximate, not AWTK; sample state.

Usage: uv run python -I tools/preview/preview_loshortcut.py WORKDIR OUT.png
"""
import argparse, os, sys
from PIL import Image, ImageDraw
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import preview, preview_settings as PS, preview_icons as PI, awtk_ui, preview_layout


def output_tile(work):
    """The Output tile's rectangle on the screen (x0, y0, x1, y1) from the tree's dropdown_dialog.bin: the dialog's own place plus its children's."""
    root = awtk_ui.parse(open(os.path.join(work, preview_layout.RAW, 'ui/dialog/dropdown_dialog.bin'), 'rb').read())
    def walk(n, x, y):
        for c in n.children:
            if c.name == 'img_outputswitch': return x + c.x, y + c.y, c.w, c.h
            r = walk(c, x + c.x, y + c.y)
            if r: return r
    x, y, w, h = walk(root, 0, 0)   # (the dialog drops to the top of the screen)
    return x, y, x + w, y + h


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('work'); ap.add_argument('out')
    a = ap.parse_args()
    s = PI.Side(a.work, True); s.mark = lambda *x: None
    pd = preview.controls(s, a.work).convert('RGB').crop((0, 0, 320, 480))
    d = ImageDraw.Draw(pd)
    x0, y0, x1, y1 = output_tile(a.work)
    cx, cy = (x0 + x1) // 2, y0 + 22   # (the disc as controls() draws it)
    d.ellipse((cx - 30, cy - 30, cx + 30, cy + 30), outline=(255, 176, 32), width=3)
    pick = PS.draw_page(s, 'm1plus_pslolevel').convert('RGB')
    W, H, pad, top = 320, 480, 12, 20
    out = Image.new('RGB', (3 * pad + 2 * W + 40, pad + top + H + 34), (40, 40, 40))
    od = ImageDraw.Draw(out)
    out.paste(pd, (pad, pad + top)); od.text((pad, pad + 4), 'pull-down: hold the Output tile (500 ms)', fill=(230, 230, 230))
    ax = pad + W + 6
    od.line((ax, pad + top + H // 2, ax + 28, pad + top + H // 2), fill=(230, 230, 230), width=3)
    od.polygon([(ax + 34, pad + top + H // 2), (ax + 24, pad + top + H // 2 - 7), (ax + 24, pad + top + H // 2 + 7)], fill=(230, 230, 230))
    out.paste(pick, (2 * pad + W + 40, pad + top)); od.text((2 * pad + W + 40, pad + 4), 'the Line Out Level picker (Settings\' own page)', fill=(230, 230, 230))
    od.text((pad, pad + top + H + 8), f'approximate PIL mock-ups (not AWTK); a tap on the tile stays stock\'s Line Out toggle; tile at {x0},{y0}-{x1},{y1}', fill=(160, 160, 160))
    out.save(a.out, optimize=True); print('wrote', a.out)


if __name__ == '__main__': main()
