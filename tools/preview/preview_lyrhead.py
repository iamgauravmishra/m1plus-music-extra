#!/usr/bin/env python3
"""Preview of the swipe from Now Playing's cover page to its lyrics page (patch/lyrhead.c, docs/modules/lyrics.md "Head"): the pages slide as the slide view moves them, the big
cover leaves its widget and is drawn from its place into the head's small cover at LH_X, LH_Y (LH_ART px) as far as the page has gone, the lyrics page has the head (the small cover,
the title and the artist beside it) and its lines under it in the shortened box (LH_CUT less, the current line where it was).

  preview_lyrhead.py RAW_DIR OUT.png [--long]

Approximate PIL mock-up from the built asset (preview_nowplaying.Painter for the page, preview_lyrics.render for the lines); invented sample text. --long uses a long title and artist.
A last panel shows a track without lyrics.
"""
import argparse, os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from PIL import Image, ImageDraw
import awtk_ui
import preview_nowplaying as PN
import preview_lyrics as PL
from awtk_text import Ttf
from stb_raster import StbFont
from pod_ui import OFFSETS as O

W, BAR = PN.W, PN.BAR
LINES = ['First line of the song', 'Second line of the song', 'Third line, a little longer than the others', 'Fourth line of the song', 'Fifth line of the song', 'Sixth line']


def abs_pos(root, target):
    """The window position of a widget (the sum of its ancestors' x, y)."""
    def go(w, x, y):
        if w is target: return x + w.x, y + w.y
        for c in w.children:
            r = go(c, x + (w.x if w is not root else 0), y + (w.y if w is not root else 0))
            if r: return r
        return None
    return go(root, 0, 0)


def rounded(img, r):
    m = Image.new('L', img.size, 0); ImageDraw.Draw(m).rounded_rectangle((0, 0, img.width - 1, img.height - 1), radius=r, fill=255)
    out = img.copy(); out.putalpha(m); return out


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('raw'); ap.add_argument('out'); ap.add_argument('--long', action='store_true')
    a = ap.parse_args()
    title, artist = ('A Very Long Sample Title That Will Not Fit Beside The Cover', 'Sample Artist With A Long Name') if a.long else ('Sample Title', 'Sample Artist')
    fonts = {'default': (StbFont(os.path.join(a.raw, 'fonts', 'default.ttf')), Ttf(os.path.join(a.raw, 'fonts', 'default.ttf'))),
             'bold': (StbFont(os.path.join(a.raw, 'fonts', 'lyrics.ttf')), Ttf(os.path.join(a.raw, 'fonts', 'lyrics.ttf')))}

    def tree(page, lyrics=True):
        root = awtk_ui.parse(open(os.path.join(a.raw, 'ui', 'playing_page.bin'), 'rb').read())
        if page == 1:
            for n in ('np_lh_art', 'np_lh_title', 'np_lh_artist'): root.find(n).set('visible', 'true')
            if lyrics: root.find('label_lyricmsg').set('visible', 'false')
        return root

    def painter():
        p = PN.Painter(a.raw); p.playing = True
        p.sample = dict(p.sample, scrlabel_title=title, scrlabel_artist=artist, np_lh_title=title, np_lh_artist=artist)
        return p

    cut, vh, anc = O['LH_CUT'], O['LY_VIEW_H'] - O['LH_CUT'], O['LY_ANCHOR'] - O['LH_CUT']
    bx, by = O['LY_BOX_X'], O['LY_BOX_Y'] + cut
    hx, hy, ha = O['LH_X'], O['LH_Y'], O['LH_ART']

    def page_layer(page, lyrics=True, hide_cover=False, small=True):
        """One slide page alone, on a clear layer of the window's size (the slide view's subtree walked at its place)."""
        root = tree(page, lyrics); p = painter()
        if hide_cover: root.find('img_playcover').set('visible', 'false'); root.find('img_np_shadow').set('visible', 'false')
        sv = root.find('slide_view'); x, y = abs_pos(root, sv)
        lay = Image.new('RGBA', (W, PN.H), (0, 0, 0, 0))
        page_w = sv.children[page]
        p.walk(lay, page_w, x, y, (x, y, x + sv.w, y + sv.h), page, root)
        if page == 1:
            if small: lay.alpha_composite(rounded(p.cover(ha, ha), O['LH_ART_R']), (x + hx, y + hy))   # (lh_on_cover: not while the big one is on its way)
            if lyrics:
                bg = Image.new('RGBA', (W, PN.H), (0, 0, 0, 0))
                lines = PL.render(bg, LINES, 1, PL.NEW, fonts, vh=vh, anc=anc)
                lay.alpha_composite(lines, (x + bx, y + by))
        return lay, (x, y, sv.w, sv.h)

    def base(page):
        """The window without the slide view's pages (the background, the controls, the dots at `page`)."""
        root = tree(page); sv = root.find('slide_view'); sv.children = [awtk_ui.Widget('view', 0, 0, 1, 1, [('visible', 'false')])] * 3
        return painter().render(root, page).convert('RGBA')

    p0, rect = page_layer(0, hide_cover=True)
    p1, _ = page_layer(1)
    p1m, _ = page_layer(1, small=False)
    p1n, _ = page_layer(1, lyrics=False)
    root0 = tree(0); art = root0.find('img_playcover'); ax, ay = abs_pos(root0, art)
    sx, sy = abs_pos(root0, root0.find('slide_view'))
    big = rounded(painter().cover(art.w, art.w), PN.ART_R)
    mix = lambda f, t, e: f + int(((t - f) * e + (128 if t > f else -128)) / 256)
    shots = []
    for pct in (0, 25, 50, 75, 100):
        e = pct * 256 // 100; dx = -pct * rect[2] // 100
        im = base(0 if pct < 50 else 1)
        clip = Image.new('RGBA', (W, PN.H), (0, 0, 0, 0))
        clip.alpha_composite(p0 if pct < 100 else Image.new('RGBA', (W, PN.H)), (dx, 0)) if pct < 100 else None
        clip.alpha_composite(p1 if pct == 100 else p1m, (dx + rect[2], 0)) if pct > 0 else None
        box = (rect[0], rect[1], rect[0] + rect[2], rect[1] + rect[3])
        win = Image.new('RGBA', (W, PN.H), (0, 0, 0, 0)); win.paste(clip.crop(box), box[:2])
        if 0 < pct < 100:   # lh_on_after: the kept picture from the cover's place to the head's
            s = mix(art.w, ha, e); x = mix(ax - sx, hx, e) + sx; y = mix(ay - sy, hy, e) + sy
            win.alpha_composite(big.resize((s, s), Image.BILINEAR), (x, y))
        elif pct == 0:
            win.alpha_composite(big, (ax, ay))
        im.alpha_composite(win, (0, BAR))
        shots.append((f'{pct}% of the swipe' if 0 < pct < 100 else 'cover page' if not pct else 'lyrics page', im))
    im = base(1); win = Image.new('RGBA', (W, PN.H), (0, 0, 0, 0)); box = (rect[0], rect[1], rect[0] + rect[2], rect[1] + rect[3])
    win.paste(p1n.crop(box), box[:2]); im.alpha_composite(win, (0, BAR)); shots.append(('no lyrics', im))
    pad, top = 10, 18
    out = Image.new('RGB', (len(shots) * (W + pad) + pad, BAR + PN.H + top + 18), (40, 40, 40)); d = ImageDraw.Draw(out)
    for i, (label, s) in enumerate(shots):
        x = pad + i * (W + pad); out.paste(s.convert('RGB'), (x, top)); d.text((x, 3), label, fill=(220, 220, 220))
    d.text((pad, BAR + PN.H + top + 3), 'approximate PIL mock-up, not AWTK; invented sample text', fill=(160, 160, 160))
    out.save(a.out); print('wrote', a.out)


if __name__ == '__main__': main()
