#!/usr/bin/env python3
"""The Light Mode survey's automatic look check (tools/preview/preview_light.py --check): over every picture the survey draws, four faults the eye catches on a light page.

  - text:   a line of text under 4.5 : 1 against what lies under its strokes (3 : 1 from 24 px up), measured as it is drawn (the survey records every line: its colour
            as the hooks give it and the pixels under it just before);
  - box:    a solid square-cornered box, 6 to 48 px, of one colour with something drawn inside it, on a different colour: a glyph's background that should not show (the grey
            squares behind the rows' "..." were one);
  - dark:   a dark neutral area of 300 px or more with nothing readable in it (no pixel 3 : 1 against it): a part of the page left dark (a black corner, an empty strip);
  - bar:    the status bar's last row and the page's first row more than BAR_STEP apart in luminance: a hard edge where the bar should follow the page.

Each finding names the shot, the kind, where and the numbers. WAIVED lists what is meant to be so, each with its reason; anything else fails (test/tools.py light_look_tests).
The pictures are at the survey's scale; the check works on 1x (the survey draws 1x and scales by whole pixels).
"""
import json, os, sys
from pathlib import Path
from PIL import Image

BAR, BAR_STEP = 30, 0.06   # the status bar's rows; the largest step in relative luminance (0..1) from its last row to the page's first
BOX_MIN, BOX_MAX, DARK_V, DARK_AREA = 7, 48, 0x40, 300   # (under 7 px: the cells of an icon)


def lin(v):
    v /= 255
    return v / 12.92 if v <= 0.03928 else ((v + 0.055) / 1.055) ** 2.4


def lum(c): return 0.2126 * lin(c[0]) + 0.7152 * lin(c[1]) + 0.0722 * lin(c[2])


def contrast(a, b):
    la, lb = sorted((lum(a), lum(b)), reverse=True)
    return (la + 0.05) / (lb + 0.05)


# What is meant to be so: (shot prefix, kind, a word of the finding or None for any) -> the reason.
WAIVED = {
    ('lyrics', 'text', None): 'the lines already sung and the ones to come are dimmed on purpose (the current line is the one to read; Apple Music does the same)',
    ('lyrics-mode', 'text', None): 'as lyrics: the lines not being sung are dimmed on purpose',
    ('album-menu', 'text', None): 'the page under the open menu is dimmed: it is not meant to be read',
    ('song-sheet', 'text', None): 'the page under the open sheet is dimmed: it is not meant to be read',
    ('confirm-dialog', 'text', None): 'the page under the dialog is dimmed (stand-in bars, no text of its own)',
    ('np-black-cover', 'dark', None): 'the cover itself is black: art is never changed',
    ('np-no-cover', 'dark', None): 'no picture: the player shows its no-cover tile (p_default), dark like a cover',
    ('pins-no-cover', 'dark', None): 'the show and the folder with no picture: the no-cover tiles, dark like covers',
    ('eq-10band', 'box', None): 'the band handles: dark pills on the light tracks (the white handles flipped), rounded at the ends, not boxes',
    ('playlist-cover', 'text', ' 14 px (255, 255, 255) on '): 'the name on a bright cover: white on the art in every mode, as in Black (the cover is art, never changed)',
    ('settings-pressed', 'text', ' 18 px (86, 86, 86) on '): 'a value on the row held down under an accent (the tint lasts while the finger is on it; the row is the one being pressed, not read)',
    ('empty-', 'text', ' 18 px (20, 20, 20) on '): 'the dark label on an accent pill: the same colours as in Black (4.35 : 1 on Red and Teal); the accent colours are shared by every background and not changed here',
    ('wifi-password-wrong', 'text', 'Join'): 'Join is disabled until a password is typed (a disabled control need not reach 4.5 : 1)',
}


def waived(name, kind, what):
    for (pre, k, word), why in WAIVED.items():
        if k == kind and (name == pre or name.startswith(pre + '-') or name.startswith(pre)) and (word is None or word in what): return why
    return None


def bar_edge(im):
    px = im.load()
    row = lambda y: sorted(px[x, y][:3] for x in range(0, im.width, 2))[im.width // 4]   # the row's median colour
    a, b = row(BAR - 1), row(BAR)
    d = abs(lum(a) - lum(b))
    return [('bar', f'status bar {a} over page {b}: step {d:.3f}', (0, BAR - 1))] if d > BAR_STEP else []


def _components(im, test, lo, hi):
    """Connected runs of pixels that pass test(rgb), 4-neighbour, as (pixels, bbox) with the bbox side within lo..hi (hi None: any)."""
    w, h = im.size
    px = im.load()
    seen = bytearray(w * h)
    out = []
    for y0 in range(h):
        for x0 in range(w):
            i = y0 * w + x0
            if seen[i] or not test(px[x0, y0]): continue
            stack, pts = [(x0, y0)], []
            seen[i] = 1
            while stack:
                x, y = stack.pop(); pts.append((x, y))
                for nx, ny in ((x + 1, y), (x - 1, y), (x, y + 1), (x, y - 1)):
                    if 0 <= nx < w and 0 <= ny < h and not seen[ny * w + nx] and test(px[nx, ny]):
                        seen[ny * w + nx] = 1; stack.append((nx, ny))
            xs, ys = [p[0] for p in pts], [p[1] for p in pts]
            bw, bh = max(xs) - min(xs) + 1, max(ys) - min(ys) + 1
            if bw >= lo and bh >= lo and (hi is None or (bw <= hi and bh <= hi)): out.append((pts, (min(xs), min(ys), bw, bh)))
    return out


def solid_boxes(im):
    w, h = im.size
    px = im.load()
    out, tried = [], set()
    for y in range(BAR, h - BOX_MIN):
        for x in range(0, w - BOX_MIN):
            c = px[x, y][:3]
            if (x, y) in tried: continue
            # a box's top left corner: this pixel, its right and lower neighbours the same, the pixel up-left different
            if x == 0 or y == BAR or px[x - 1, y][:3] == c or px[x, y - 1][:3] == c: continue
            right = x
            while right + 1 < w and px[right + 1, y][:3] == c: right += 1
            bottom = y
            while bottom + 1 < h and px[x, bottom + 1][:3] == c: bottom += 1
            bw, bh = right - x + 1, bottom - y + 1
            if not (BOX_MIN <= bw <= BOX_MAX and BOX_MIN <= bh <= BOX_MAX): continue
            if any(px[xx, bottom][:3] != c for xx in range(x, right + 1)) or any(px[right, yy][:3] != c for yy in range(y, bottom + 1)): continue   # four straight sides
            inside = sum(px[xx, yy][:3] != c for yy in range(y + 1, bottom) for xx in range(x + 1, right))
            if not inside: continue   # a plain swatch (a flat colour square is drawn on purpose: the accent dots' plates are round)
            around = [px[xx, y - 1][:3] for xx in range(x, right + 1)] + [px[x - 1, yy][:3] for yy in range(y, bottom + 1)]
            if all(a == c for a in around): continue
            ring = sorted(around)[len(around) // 2]
            if contrast(ring, c) < 1.05: continue
            far = [px[xx, y - 3][:3] for xx in range(x, right + 1) if y - 3 >= 0] + [px[x - 3, yy][:3] for yy in range(y, bottom + 1) if x - 3 >= 0]
            if far and contrast(sorted(far)[len(far) // 2], ring) > 1.05: continue   # (a hole in a glyph: a thin stroke round it, then the surface again: no box of its own)
            for yy in range(y, bottom + 1):
                for xx in range(x, right + 1): tried.add((xx, yy))
            out.append(('box', f'solid {bw} x {bh} box {c} on {ring}', (x, y)))
    return out


def dark_areas(im):
    """Dark neutral areas of DARK_AREA px or more with nothing readable in them."""
    w, h = im.size
    px = im.load()
    dark = lambda p: max(p[:3]) < DARK_V and max(p[:3]) - min(p[:3]) <= 3   # (the interface's own darks are neutral; art has a hue)
    out = []
    for pts, (x, y, bw, bh) in _components(im.crop((0, BAR, w, h)).convert('RGB'), dark, 1, None):
        if len(pts) < DARK_AREA or bw < 3 or bh < 3: continue   # (a line, a thin bar: a stroke, not an area)
        base = sorted(px[p[0], p[1] + BAR][:3] for p in pts[::7])[len(pts[::7]) // 2]
        box = im.crop((x, y + BAR, x + bw, y + BAR + bh)).convert('RGB')
        if any(contrast(base, q) >= 3 for q in box.getdata()): continue   # something readable in it (a white glyph on a dark pill)
        out.append(('dark', f'dark area {bw} x {bh} ({len(pts)} px) of {base} with nothing readable in it', (x, y + BAR)))
    return out


def final_contrast(im, r):
    """The line's contrast as the finished picture shows it: the median of its stroke pixels against the median of the gaps between them, where the line was drawn straight
    onto the screen (a 320 x 480 picture, or a 450 px page the status bar goes over); None when it was drawn elsewhere (a layer) or something now covers it."""
    dy = {(320, 480): 0, (320, 450): BAR}.get(tuple(r.get('size') or ()))
    if dy is None or not r.get('ink') or not r.get('gap'): return None
    px = im.load()
    get = lambda pts: [px[x, y + dy][:3] for x, y in pts if 0 <= x < im.width and 0 <= y + dy < im.height]
    ink, gap = get(r['ink']), get(r['gap'])
    if len(ink) < 3 or len(gap) < 3: return None
    med = lambda v: tuple(sorted(p[i] for p in v)[len(v) // 2] for i in range(3))
    s, g = med(ink), med(gap)
    if contrast(s, tuple(r['fg'])) > 1.25 or (contrast(s, g) < 1.15 and r['cr'] >= 3): return None   # (or covered since by a surface of the text's own colour)   # (the strokes are no longer the line's colour: drawn over, or moved with its layer: the record stands)
    return tuple(r['fg']), g, contrast(tuple(r['fg']), g)   # (the colour the line is drawn in, as contrast is specified: thin strokes blend with the surface at their edges)


def texts(records, im=None):
    out = []
    for r in records:
        f = final_contrast(im, r) if im is not None else None
        if f: r = dict(r, fg=f[0], bg=f[1], cr=f[2])
        need = 3 if r['px'] >= 24 else 4.5
        if r['cr'] is not None and r['cr'] < need:
            out.append(('text', f'"{r["t"][:40]}" {r["px"]} px {tuple(r["fg"])} on {tuple(r["bg"])}: {r["cr"]:.2f} : 1 (needs {need})', tuple(r['at'])))
    return out


def check(name, im, records, scale=1):
    """The findings of one picture (1x RGB(A)); records: the text the survey drew for it."""
    if scale > 1: im = im.resize((im.width // scale, im.height // scale), Image.NEAREST)
    im = im.convert('RGBA')
    found = bar_edge(im) + solid_boxes(im) + dark_areas(im) + texts(records, im)
    return [(k, what, at, waived(name, k, what)) for k, what, at in found]


def check_dir(out):
    """Every picture of a survey output (index.json); {shot: [(kind, what, at, waiver)]} for the ones with findings, exempt shots left out."""
    out = Path(out)
    index = json.loads((out / 'index.json').read_text())
    res = {}
    for e in index:
        if e.get('exempt'): continue
        im = Image.open(out / e['file'])
        f = check(e['name'], im, e.get('texts', []), e.get('scale', 2))
        if f: res[e['name']] = f
    return res


def main():
    out = sys.argv[1] if len(sys.argv) > 1 else os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))), 'out/preview/light')
    res = check_dir(out)
    bad = 0
    for name, fs in sorted(res.items()):
        for k, what, at, why in fs:
            if why: print(f'  waived {name}: {k} {what} ({why})')
            else: print(f'FAIL {name}: {k} at {at}: {what}'); bad += 1
    print(f'{bad} finding(s)')
    sys.exit(1 if bad else 0)


if __name__ == '__main__': main()
