#!/usr/bin/env python3
"""Preview of the AirPlay and Bluetooth receiver pages (tools/mod_ipodrows.py edit_airplay / edit_btrecv); a PIL drawing of the built assets walked by the shared painter, not pixel-exact AWTK.

  preview_receivers.py WORKDIR OUT.png

WORKDIR is a built tree (work/check/release/work/mod-release). The texts are samples; the cover is a grey stand-in.
"""
import argparse, os, sys
from PIL import Image, ImageDraw
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import awtk_ui
import preview_nowplaying as NP

W, H, BAR = 320, 450, 30
SAMPLE = {'scrlabel_title': 'Midnight City', 'scrlabel_artist': 'M83'}


def panel(raw, name, pic):
    p = NP.Painter(raw)
    tree = awtk_ui.parse(open(os.path.join(raw, 'ui', name + '.bin'), 'rb').read())
    win = Image.new('RGBA', (W, H), (0, 0, 0, 255))
    p.sample = dict(SAMPLE)
    p.walk(win, tree, 0, 0, (0, 0, W, H), 0, tree)
    w = [c for c in tree.walk() if c.name == pic][0]
    ImageDraw.Draw(win).rectangle([w.x, w.y, w.x + w.w - 1, w.y + w.h - 1], outline=(90, 90, 90), width=1)
    full = Image.new('RGBA', (W, BAR + H), (0, 0, 0, 255)); full.alpha_composite(win, (0, BAR))
    ImageDraw.Draw(full).text((W // 2, 21), '9:41', font=p.font(16), fill='#FFFFFF', anchor='ms')
    return full


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('work'); ap.add_argument('out')
    a = ap.parse_args()
    raw = os.path.join(a.work, 'rootfs/release/assets', 'default', 'raw')
    pads = [panel(raw, 'airplay_page', 'img_playcover'), panel(raw, 'bluetoothrecv_page', 'img_icon')]
    out = Image.new('RGB', (2 * W + 30, BAR + H + 20), (40, 40, 40))
    for i, im in enumerate(pads): out.paste(im.convert('RGB'), (10 + i * (W + 10), 10))
    out.save(a.out, optimize=True); print('wrote', a.out)


if __name__ == '__main__': main()
