#!/usr/bin/env python3
"""Preview of the list pages' empty-state blocks (patch/libsrc.c ls_es_show, docs/modules/ui-rules.md "Empty and loading states"); a PIL drawing on the pages' own built assets, not pixel-exact AWTK.

  preview_empty.py WORKDIR OUT.png [--lang CODE]

WORKDIR is a built tree (work/check/release/work/mod-release). Each panel is a page's navbar (walked by tools/preview/preview_nowplaying.py's painter), the large title the page keeps (Downloaded, Playlists;
the Podcasts Shows level hides its content) and the block's widgets es_icon, es_title, es_text and es_pill at the places tools/pod_ui.py es_layout gives them (the payload's own rule): the Navidrome Downloaded
list, the Playlists page (the card's, with New Playlist; a server's, read-only) and the Podcasts Shows level (with and without a file to import). The first row is Neutral, the second the Orange accent
(tools/palette.py: the pill's #EBEBEC is the fill role, the pod_ic_es_* glyph is tinted). Strings are the built tables'.
"""
import argparse, os, sys
from PIL import Image, ImageDraw, ImageFont
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import awtk_ui, awtk_strings
import palette
import pod_ui
import pod_wrap
import preview_nowplaying as NP

W, H, BAR = 320, 450, 30
TOP_TITLE = pod_ui.NAVBAR_H + pod_ui.OFFSETS['SG_TITLE_H']
# label, asset, navbar title key, large title (name, key) or None, room top, (glyph, title, line, pill or None)
PANELS = [
    ('Downloaded', 'm1plus_songs', None, ('sg_title', 'Downloaded'), TOP_TITLE,
     ('pod_ic_es_download', 'No downloads yet', 'Songs you download play without Wi-Fi.', 'Browse Albums')),
    ('Playlists', 'm1plus_playlists', None, ('pl_title', 'Playlists'), TOP_TITLE,
     ('pod_ic_es_playlist', 'No playlists yet', 'Create one, or add songs from any list.', 'New Playlist')),
    ('server playlists', 'm1plus_playlists', None, ('pl_title', 'Playlists'), TOP_TITLE,
     ('pod_ic_es_playlist', 'No playlists yet', 'Playlists made on your server show here.', None)),
    ('Podcasts, import', 'm1plus_podcasts', None, None, pod_ui.NAVBAR_H,
     ('pod_ic_es_podcast', 'No podcasts yet', 'Copy a folder for each show into Podcasts on the card, or import subscriptions.txt.', 'Import from Card')),
    ('Podcasts, nothing', 'm1plus_podcasts', None, None, pod_ui.NAVBAR_H,
     ('pod_ic_es_podcast', 'No podcasts yet', 'Copy a folder for each show into Podcasts on the card, or import subscriptions.txt.', None)),
]
# the library's pages and the shared source states (patch/libsrc.c ls_es_state; --set library)
LIBRARY = [
    ('Songs', 'm1plus_songs', None, ('sg_title', 'Songs'), TOP_TITLE,
     ('pod_ic_es_music', 'No Songs', 'Copy music to the card, then update the library.', 'sset_updatemusic')),
    ('Albums', 'm1plus_albums', None, ('al_title', 'Albums'), TOP_TITLE,
     ('pod_ic_es_album', 'No Albums', 'Copy music to the card, then update the library.', 'sset_updatemusic')),
    ('Artists', 'm1plus_artists', None, ('ar_title', 'Artists'), TOP_TITLE,
     ('pod_ic_es_artist', 'No Artists', 'Copy music to the card, then update the library.', 'sset_updatemusic')),
    ('server, no Wi-Fi', 'm1plus_songs', None, ('sg_title', 'Songs'), TOP_TITLE,
     ('pod_ic_es_wifioff', 'No Wi-Fi', 'Turn on Wi-Fi to reach your server.', None)),
    ('server, failed', 'm1plus_albums', None, ('al_title', 'Albums'), TOP_TITLE,
     ('pod_ic_es_server', "Can't Connect", "The server didn't answer. Check that it's running.", None)),
]


def hexrgb(s): return tuple(int(s[k:k + 2], 16) for k in (1, 3, 5))


class Page:
    def __init__(self, work, lang):
        self.raw = os.path.join(work, 'rootfs/release/assets', 'default', 'raw')
        self.strings = dict(awtk_strings.load(os.path.join(self.raw, 'strings', lang + '.bin')))
        self.p = NP.Painter(self.raw)

    def tr(self, s): return self.strings.get(s, s)

    def rows(self, wd, s, w, lines):
        st = self.p.stb(int(wd.get('style:normal:font_size')))
        return pod_wrap.wrap(s, [st.layout(c)[1] for c in s], w, lines, st.layout('…')[1])

    def text(self, win, wd, s, r, lines=1):
        px = int(wd.get('style:normal:font_size')); st = self.p.stb(px); f = self.p.font(px); d = ImageDraw.Draw(win)
        rows = self.rows(wd, s, r[2], lines) if lines > 1 else [s]
        for i, ln in enumerate(rows):
            x0 = r[0] + (r[2] - st.layout(ln)[1]) // 2
            y0 = r[1] + (r[3] - px) // 2 if lines == 1 else r[1] + i * pod_ui.ES['LINE_H'] + (pod_ui.ES['LINE_H'] - px) // 2
            for ch, pen in st.layout(ln)[0]: d.text((x0 + pen, y0 + f.getmetrics()[0]), ch, font=f, fill=wd.get('style:normal:text_color'), anchor='ls')

    def panel(self, spec, ac):
        label, asset, _, big, top, (glyph, title, line, pill) = spec
        tree = awtk_ui.parse(open(os.path.join(self.raw, 'ui', asset + '.bin'), 'rb').read())
        win = Image.new('RGBA', (W, H), (0, 0, 0, 255))
        nav = [c for c in tree.children if c.name == 'navigationbar_view']
        saved = tree.children; tree.children = nav
        self.p.sample = {'label_title': ''}
        self.p.walk(win, tree, 0, 0, (0, 0, W, H), 0, tree)
        tree.children = saved
        if big:
            wd = tree.find(big[0]); wd.set('visible', 'true'); self.p.sample[big[0]] = self.tr(big[1])
            self.p.walk(win, wd, 0, pod_ui.NAVBAR_H, (0, 0, W, H), 0, tree)
        n = max(1, len(self.rows(tree.find('es_text'), self.tr(line), pod_ui.ES['TEXT_W'], 3)))   # the lines the text takes (patch/libsrc.c ls_es_lines)
        iy, ty, xy, py = pod_ui.es_layout(top, glyph=True, text=True, pill=pill is not None, lines=n)
        icon = Image.open(os.path.join(self.raw, 'images', 'xx', glyph + '.png'))
        icon = palette.render_image(glyph, icon, ac=ac)
        e = pod_ui.ES
        win.alpha_composite(icon, ((W - icon.width) // 2, iy + (e['ICON'] - icon.height) // 2))
        wt = tree.find('es_title'); self.text(win, wt, self.tr(title), (wt.x, ty, wt.w, wt.h))
        wx = tree.find('es_text'); self.text(win, wx, self.tr(line), (wx.x, xy, wx.w, wx.h), lines=3)
        if pill:
            wp = tree.find('es_pill')
            fill = palette.map_colour(hexrgb(wp.get('style:normal:bg_color')), ac=ac)
            ImageDraw.Draw(win).rounded_rectangle([wp.x, py, wp.x + wp.w - 1, py + wp.h - 1], radius=int(wp.get('style:normal:round_radius')), fill=tuple(fill[:3]))
            self.text(win, wp, self.tr(pill), (wp.x, py, wp.w, wp.h))
        full = Image.new('RGBA', (W, BAR + H), (0, 0, 0, 255)); full.alpha_composite(win, (0, BAR))
        ImageDraw.Draw(full).text((W // 2, 21), '9:41', font=self.p.font(16), fill='#FFFFFF', anchor='ms')
        return full


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('work'); ap.add_argument('out'); ap.add_argument('--lang', default='en_US'); ap.add_argument('--set', choices=('lists', 'library'), default='lists')
    a = ap.parse_args()
    PANELS[:] = LIBRARY if a.set == 'library' else PANELS
    page = Page(a.work, a.lang)
    pad, top = 10, 18
    accents = ('neutral', 'orange')
    out = Image.new('RGB', (len(PANELS) * (W + pad) + pad, len(accents) * (BAR + H + top + 8) + 18), (40, 40, 40)); d = ImageDraw.Draw(out)
    for j, ac in enumerate(accents):
        for i, spec in enumerate(PANELS):
            x, y = pad + i * (W + pad), j * (BAR + H + top + 8)
            out.paste(page.panel(spec, ac).convert('RGB'), (x, y + top)); d.text((x, y + 3), f'{spec[0]} ({ac})', fill=(220, 220, 220), font=ImageFont.load_default())
    d.text((pad, out.height - 14), 'PIL drawing on the built assets (navbar walked by the shared painter), not AWTK', fill=(160, 160, 160))
    os.makedirs(os.path.dirname(os.path.abspath(a.out)), exist_ok=True)
    out.save(a.out, optimize=True); print('wrote', a.out)


if __name__ == '__main__': main()
