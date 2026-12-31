#!/usr/bin/env python3
"""PIL mock-up of Cover Flow's album open (docs/modules/coverflow.md "Album open"): portrait, the centre cover flying
into the album page's header while the page's colour fades in (cg_fly), and back on Back; landscape, the cover growing
into its album page and shrinking into it again. The page under it is preview_cover.py's (the
tree's own page, the real depth renderer); the grow over it follows patch/cardgrow.c's cg_frame and cg_paint with the
CG_* constants the payload is built with: black at the dimming around the rectangle, the page's colour at the fill
inside it, the corners rounded. Approximate, not AWTK; sample data, and a sample page colour.

Usage: uv run python -I tools/preview/preview_cfgrow.py WORKDIR OUT.png
"""
import argparse, os, sys
from PIL import Image, ImageDraw
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import preview_cover, pod_ui
sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))), 'test'))
import coverflow as hostcf  # noqa: E402

C = hostcf.C
WW, WH = 320, pod_ui.CLIENT_H           # the window, under the 30 px status bar
SB = 480 - WH
RGB = (38, 40, 92)                      # sample page colour: the blue centre cover's tone as the header tint shades it


def ease(dt, n):
    if dt <= 0: return 0
    if dt >= n: return 256
    left = (n - dt) * 256 // n
    return 256 - left * left // 256 * left // 256


def lin(dt, n, a, b):
    t0, t1 = n * a // 100, n * b // 100
    return 0 if dt <= t0 else 256 if dt >= t1 else (dt - t0) * 256 // (t1 - t0)


def mix(a, b, e): return a + (b - a) * e // 256


def frame(card, dt, back, fly=False):
    """cg_frame: the rectangle, its radius, the dimming and the fill at dt ms."""
    full = (0, 0, WW, WH)
    if fly:
        e = ease(dt, C['CG_BACK_MS'] if back else C['CG_OPEN_MS'])
        if back: e = 256 - e
        return list(full), 0, e * C['CG_DIM'] // 256, e * 255 // 256
    if not back:
        press, dx, dy = C['CG_OPEN_MS'] * C['CG_PRESS_PCT'] // 100, card[2] * C['CG_PRESS_INSET'] // 200, card[3] * C['CG_PRESS_INSET'] // 200
        k = (card[0] + dx, card[1] + dy, card[2] - 2 * dx, card[3] - 2 * dy)
        if dt < press:
            e = ease(dt, press); r = [mix(card[i], k[i], e) for i in range(4)]; rad = C['CG_RADIUS']
        else:
            e = ease(dt - press, C['CG_OPEN_MS'] - press); r = [mix(k[i], full[i], e) for i in range(4)]; rad = C['CG_RADIUS'] - e * C['CG_RADIUS'] // 256
        dim = ease(dt, C['CG_OPEN_MS']) * C['CG_DIM'] // 256
        fill = lin(dt, C['CG_OPEN_MS'], C['CG_MELT_FROM'], C['CG_MELT_TO']) * 255 // 256
    else:
        e = ease(dt, C['CG_BACK_MS']); r = [mix(full[i], card[i], e) for i in range(4)]; rad = e * C['CG_RADIUS'] // 256
        dim = (256 - e) * C['CG_DIM'] // 256
        fill = 255 - lin(dt, C['CG_BACK_MS'], C['CG_UNMELT_FROM'], 100) * 255 // 256
    return r, min(rad, r[2] // 2, r[3] // 2), dim, fill


def cover_at(card, dt, back):
    """cg_cover: the flying cover's square (x, y, side) and corner radius at dt ms (from the card to the header, AH_ART at AH_ART_X, AH_ART_Y)."""
    e = ease(dt, C['CG_BACK_MS'] if back else C['CG_OPEN_MS'])
    if back: e = 256 - e
    return mix(card[0], C['AH_ART_X'], e), mix(card[1], C['AH_ART_Y'], e), mix(card[2], C['AH_ART'], e), mix(0, C['AH_CORNER'], e)


def paint(im, card, dt, back, fly=False):
    """cg_paint over the window part of the 320 x 480 screen im (RGBA)."""
    r, rad, dim, fill = frame(card, dt, back, fly)
    over = Image.new('RGBA', (WW, WH), (0, 0, 0, 0))
    d = ImageDraw.Draw(over)
    d.rectangle((0, 0, WW, WH), fill=(0, 0, 0, dim))
    d.rectangle((r[0], r[1], r[0] + r[2] - 1, r[1] + r[3] - 1), fill=(0, 0, 0, 0))
    if rad:   # the corners stay dimmed outside their arcs
        for cx, cy in ((r[0], r[1]), (r[0] + r[2] - 2 * rad, r[1]), (r[0], r[1] + r[3] - 2 * rad), (r[0] + r[2] - 2 * rad, r[1] + r[3] - 2 * rad)):
            d.rectangle((cx, cy, cx + 2 * rad - 1, cy + 2 * rad - 1), fill=(0, 0, 0, dim))
            d.ellipse((cx, cy, cx + 2 * rad - 1, cy + 2 * rad - 1), fill=(0, 0, 0, 0))
    out = im.copy()
    win = out.crop((0, SB, WW, 480))
    win.alpha_composite(over)
    if fill:
        tint = Image.new('RGBA', (WW, WH), RGB + (0,))
        m = Image.new('L', (WW, WH), 0)
        ImageDraw.Draw(m).rounded_rectangle((r[0], r[1], r[0] + r[2] - 1, r[1] + r[3] - 1), radius=rad, fill=fill)
        tint.putalpha(m)
        win.alpha_composite(tint)
    if fly:   # the cover, nearest-neighbour from the screen's picture of it, its corners left out
        pic = im.crop((card[0], SB + card[1], card[0] + card[2], SB + card[1] + card[3]))
        x, y, o, rr = cover_at(card, dt, back)
        c = pic.resize((o, o), Image.NEAREST)
        m = Image.new('L', (o, o), 0); ImageDraw.Draw(m).rounded_rectangle((0, 0, o - 1, o - 1), radius=min(rr, o // 2), fill=255)
        win.paste(c, (x, y), m)
    out.paste(win, (0, SB))
    return out


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('work'); ap.add_argument('out')
    a = ap.parse_args()
    shelf = [((200, 60, 60), 0), ((60, 160, 200), 0), ((230, 190, 70), 0), ((90, 90, 220), 1),
             ((120, 200, 120), 0), ((200, 120, 200), 0), ((210, 140, 60), 0)]
    port = preview_cover.page(a.work, 'Kind of Blue', 'Miles Davis', 'Cover Flow', shelf).convert('RGBA')
    pcard = (C['CF_CX'] - C['ART_SIZE'] // 2, pod_ui.cover_layout()[0] + C['CF_TOP'], C['ART_SIZE'], C['ART_SIZE'])
    land = preview_cover.landscape(a.work, frac=0).transpose(Image.ROTATE_270).convert('RGBA')   # the physical screen
    lcard = (C['CFL_H'] - C['CFL_TOP'] - C['ART_SIZE'], C['CFL_Y'] + C['CFL_CX'] - C['ART_SIZE'] // 2, C['ART_SIZE'], C['ART_SIZE'])
    o, b = C['CG_OPEN_MS'], C['CG_BACK_MS']
    times = [('tap', 0, 0), ('press', o * C['CG_PRESS_PCT'] // 100, 0), ('growing', o * 35 // 100, 0), ('nearly full', o * 70 // 100, 0),
             ('Back: shrinking', b * 40 // 100, 1), ('Back: into the cover', b * 85 // 100, 1)]
    ftimes = [('tap', 0, 0), ('flying', o * 20 // 100, 0), ('flying', o * 45 // 100, 0), ('landing', o - 1, 0),
              ('Back: flying home', b * 40 // 100, 1), ('Back: into the tile', b * 85 // 100, 1)]
    rows = [('portrait', port, pcard, False), ('landscape (as held)', land, lcard, True)]
    W, H, pad, top = 320, 480, 12, 20
    LW, LH = 480, 320
    out = Image.new('RGB', (pad + len(times) * (max(W, LW) + pad), pad + (H + top + pad) + (LH + top + pad) + 20), (40, 40, 40))
    d = ImageDraw.Draw(out)
    y = pad
    for name, base, card, turned in rows:
        for i, (cap, dt, back) in enumerate(ftimes if not turned else times):
            im = paint(base, card, dt, back, fly=not turned)
            if turned: im = im.transpose(Image.ROTATE_90)
            x = pad + i * (max(W, LW) + pad)
            out.paste(im.convert('RGB'), (x, y + top))
            d.text((x, y + 4), f'{name}: {cap} ({dt} ms)', fill=(230, 230, 230))
        y += top + (LH if turned else H) + pad
    d.text((pad, y), 'approximate PIL mock-ups (not AWTK) of patch/cardgrow.c over Cover Flow; sample page colour; then the album page opens over it with no slide',
           fill=(160, 160, 160))
    out.quantize(colors=192).save(a.out, optimize=True); print('wrote', a.out)


if __name__ == '__main__': main()
