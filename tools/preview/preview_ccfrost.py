#!/usr/bin/env python3
"""PIL mock-up of the glass (patch/ccfrost.c, docs/modules/pulldown.md "Backdrop", docs/modules/volume.md "Page"): the Control Center and the Volume page over a page, as stock draws them
(the Control Center over its sharp page dimmed by the highlight alpha 100 and the 92 % panel; the Volume page black) and on glass: the page beneath blurred (upstream's recipe: 4 x 4 block
means, three 7-tap boxes per axis at that size, a bilinear upsample), moved toward black by k before the upsample, as gl_frost does (the Control Center: the whole page, k CCF_DIM);
the Control Center's 55 % panel over it; the Volume page's glass cards and greys over it, and the Volume page half way in. The captions' and the greys' worst contrast is measured on each.
The pages beneath are sample pages with no titles (the Settings page in Light Mode, a bright one; a sample cover, a coloured one). Approximate, not AWTK.

Usage: uv run python -I tools/preview/preview_ccfrost.py WORKDIR OUT.png
"""
import argparse, os, sys
from PIL import Image, ImageChops, ImageDraw, ImageFilter
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import preview, preview_icons as PI, cdefs
import preview_settings as PSET
import mod_pulldown as MP

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
CF = cdefs.defines(os.path.join(ROOT, 'patch', 'ccfrost.h'))
O = cdefs.defines(os.path.join(ROOT, 'patch', 'offsets.inc'))
PANEL_H, HIGHLIGHT, BAR = CF['CCF_TEXT_H'], 100, O['NP_BAR_ROWS']   # the dialog's height; its highlight "default(alpha=100)"; the status bar
WY = BAR   # the Volume window's top


def frost(im, y0, y1, kmax, vmax):
    """ccf_blur's model: 4 x 4 block means, CCF_PASSES boxes of 2 * CCF_R + 1 taps per axis, then ccf_bake toward black (k / 256 of each sample kept, k less over a bright page), bilinear back up."""
    ds = CF['CCF_DS']
    lo = im.convert('RGB').resize((im.width // ds, im.height // ds), Image.BOX)
    for _ in range(CF['CCF_PASSES']): lo = lo.filter(ImageFilter.BoxBlur(CF['CCF_R']))
    d = max(max(lo.getpixel((x, y))) for x in range(lo.width) for y in range(y0 // ds, min(lo.height, (y1 + ds - 1) // ds)))
    k = min(kmax, vmax * 256 // d) if vmax and d else kmax
    if k < 256: lo = lo.point(lambda v: v * k // 256)
    return lo.resize(im.size, Image.BILINEAR), k


def luminance(rgb):
    def ch(v):
        v /= 255
        return v / 12.92 if v <= 0.04045 else ((v + 0.055) / 1.055) ** 2.4
    r, g, b = (ch(v) for v in rgb[:3])
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def contrast(a, b):
    la, lb = sorted((luminance(a), luminance(b)), reverse=True)
    return (la + 0.05) / (lb + 0.05)


def cc_today(s, work, under, f=1.0):
    """1.30.0 (stock) pulled to f: the page dimmed by the highlight alpha 100 (as the emulator paints it), the 92 % panel and its controls at the dialog's place."""
    im = Image.blend(under, Image.new('RGB', under.size, (0, 0, 0)), HIGHLIGHT / 255).convert('RGBA')
    return panel(s, work, im, round(255 * MP.PANEL_ALPHA), f)


def panel(s, work, im, alpha, f):
    """The dialog (PANEL_H high, its bottom at f of it) over im: its panel colour, then its controls."""
    y = round(PANEL_H * f) - PANEL_H
    lay = Image.new('RGBA', (320, PANEL_H), (0, 0, 0, alpha))
    lay.alpha_composite(preview.controls(s, work, bg=(0, 0, 0, 0)).crop((0, 0, 320, PANEL_H)))
    im.alpha_composite(lay.crop((0, -y, 320, PANEL_H)), (0, 0))
    return im.convert('RGB')


def cc_glass(s, work, under, f=1.0):
    """The glass pulled to f (ccf_draw): the whole page blurred and dimmed by 112 / 255 (CCF_DIM, all of it) over the sharp page at the pull's alpha, the 55 % panel (CCF_PANEL)
    and its controls at the dialog's place."""
    g, k = frost(under, 0, 480, CF['CCF_DIM'], 0)
    a = round(255 * f) if f < 1 else 255
    im = Image.blend(under, g, a / 255).convert('RGBA')
    return panel(s, work, im, CF['CCF_PANEL'] >> 24, f), k


def covers_page():
    """A page of covers (sample covers, no titles): a 2 x 3 grid under the status bar."""
    im = Image.new('RGB', (320, 480), (0x12, 0x12, 0x12))
    cols = [(0xD8, 0x6A, 0x3A), (0x3A, 0x7A, 0xD8), (0xE8, 0xD0, 0x40), (0x40, 0xB0, 0x70), (0xC0, 0x40, 0x90), (0xF0, 0xF0, 0xF0)]
    for i, c in enumerate(cols):
        im.paste(PI.sample_cover(c, 146).convert('RGB'), (10 + i % 2 * 154, BAR + 8 + i // 2 * 150))
    return im


def pull_sheet(s, work, pages, out):
    """1.30.0 beside the glass at 25, 50, 75 and 100 % pulled, on each page: one row a page."""
    pad, lab = 12, 20
    fs = (0.25, 0.5, 0.75, 1.0)
    sheet = Image.new('RGB', (8 * (320 + pad) + pad, len(pages) * (480 + lab + pad) + pad), (0x2A, 0x2A, 0x2A)); d = ImageDraw.Draw(sheet)
    for r, (name, under) in enumerate(pages):
        for i, f in enumerate(fs):
            for j, (kind, im) in enumerate((('1.30.0', cc_today(s, work, under, f)), ('new', cc_glass(s, work, under, f)[0]))):
                x, y = pad + (i * 2 + j) * (320 + pad), pad + r * (480 + lab + pad)
                d.text((x, y), f'{kind}, {name}, {round(f * 100)} %', fill=(0xCC,) * 3, font=PI.ANN); sheet.paste(im, (x, y + lab))
    PI.save_compact(sheet, out)
    print('wrote', out, sheet.size)


def page_layer(s, state):
    """The Volume page's content as the drawer shows it (the list from the window's top, no navbar), with its coverage: drawn over black and over white."""
    b = PSET.draw_page(s, 'm1plus_volume', full=True, state=state, base=(0, 0, 0)).convert('RGB')
    w = PSET.draw_page(s, 'm1plus_volume', full=True, state=state, base=(255, 255, 255)).convert('RGB')
    b, w = (x.crop((0, PSET.NAV, 320, PSET.NAV + O['VD_LIST_H'])) for x in (b, w))
    a = ImageChops.invert(ImageChops.subtract(w, b)).convert('L')   # 255 - (white - black): the coverage
    lay = Image.new('RGBA', b.size)
    px, ap, out = b.load(), a.load(), lay.load()
    for y in range(b.height):
        for x in range(b.width):
            al = ap[x, y]
            out[x, y] = tuple(min(255, c * 255 // al) for c in px[x, y]) + (al,) if al else (0, 0, 0, 0)
    return lay


def volume(s, under, state, glass=True, off=0):
    """The screen with the Volume drawer: the status bar black; the window's rows on glass (the sharp page under the glass at the content's alpha) or black; the content off px up; the grabber."""
    im = Image.new('RGBA', (320, 480), (0, 0, 0, 255))
    if glass:
        g, k = frost(under, WY, WY + O['VD_PANEL_H'], O['VG_KMAX'], O['VG_VMAX'])
        a = (O['VD_TRAVEL'] + off) * 255 // O['VD_TRAVEL']
        win = Image.blend(under.convert('RGB'), g, a / 255).crop((0, WY, 320, 480))
        im.paste(win, (0, WY))
    lay = page_layer(s, state)
    if not glass: lay = PSET.draw_page(s, 'm1plus_volume', full=True, state=state).crop((0, PSET.NAV, 320, PSET.NAV + O['VD_LIST_H']))
    if off > -O['VD_LIST_H']: im.alpha_composite(lay.crop((0, -off, 320, O['VD_LIST_H'])), (0, WY))
    gr = s.img('drop_grabber'); gy = WY + O['VD_GRAB_Y'] + off
    if gy >= WY: im.alpha_composite(gr, ((320 - gr.width) // 2, gy))
    return im.convert('RGB')


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('work'); ap.add_argument('out'); ap.add_argument('--pull', help='also the pull sheet: 1.30.0 beside the glass at 25 .. 100 %%, a page of covers and a page of text')
    a = ap.parse_args()
    s = PI.Side(a.work, True); s.mark = lambda *x: None
    bright = PSET.draw_page(s, 'm1plus_settings', lit=True).convert('RGB')   # Light Mode: Settings
    full = Image.new('RGB', (320, 480), (0, 0, 0)); full.paste(bright, (0, 480 - bright.height)); bright = full
    colour = Image.new('RGB', (320, 480), (0, 0, 0)); colour.paste(PI.sample_cover((0xD8, 0x6A, 0x3A), 320).convert('RGB'), (0, BAR))
    ImageDraw.Draw(colour).rectangle((0, BAR + 320, 319, 479), fill=(0xF2, 0xE8, 0xD8))
    if a.pull: pull_sheet(s, a.work, (('covers', covers_page()), ('text', bright)), a.pull)
    tr = lambda k: s.strings.get(k, k) if hasattr(s, 'strings') else k
    st = PSET.VOLUME_STATES(tr)[0]
    panels = []
    for name, under in (('bright page', bright), ('coloured page', colour)):
        today = cc_today(s, a.work, under)
        worst = min(contrast((0xB0,) * 3, today.getpixel((x, y))) for x in range(8) for y in range(40, 331, 2))
        panels.append((f'CC today, {name}: captions {worst:.1f}:1', today))
        glass, k = cc_glass(s, a.work, under)
        worst = min(contrast((0xB0,) * 3, glass.getpixel((x, y))) for x in range(8) for y in range(40, 331, 2))
        panels.append((f'CC glass, {name}: k {k}, captions {worst:.1f}:1', glass))
    for name, under in (('bright page', bright), ('coloured page', colour)):
        im = volume(s, under, st)
        g, _ = frost(under, WY, WY + O['VD_PANEL_H'], O['VG_KMAX'], O['VG_VMAX'])
        card = max(max(g.getpixel((x, y))) for x in range(24, 300, 6) for y in range(WY + 10, WY + O['VD_PANEL_H'], 6))
        bgv = card + (255 - card) * 0x1C // 255   # the glass card (white at 0x1C) over the glass's brightest point
        panels.append((f'Volume glass, {name}: greys {contrast((0xC8,) * 3, (bgv,) * 3):.1f}:1', im))
    panels.append(('Volume glass, half way in', volume(s, colour, st, off=-O['VD_TRAVEL'] // 3)))
    panels.append(('Volume, no glass (as today)', volume(s, bright, st, glass=False)))
    pad, lab, cols = 12, 20, 4
    rows_n = (len(panels) + cols - 1) // cols
    sheet = Image.new('RGB', (cols * (320 + pad) + pad, rows_n * (480 + lab + pad) + pad), (0x2A, 0x2A, 0x2A)); d = ImageDraw.Draw(sheet)
    for i, (title, im) in enumerate(panels):
        x, y = pad + i % cols * (320 + pad), pad + i // cols * (480 + lab + pad)
        d.text((x, y), title, fill=(0xCC,) * 3, font=PI.ANN); sheet.paste(im, (x, y + lab))
    os.makedirs(os.path.dirname(os.path.abspath(a.out)), exist_ok=True)
    PI.save_compact(sheet, a.out)
    print('wrote', a.out, sheet.size)


if __name__ == '__main__': main()
