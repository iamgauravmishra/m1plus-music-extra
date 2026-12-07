#!/usr/bin/env python3
"""Approximate PIL mock-up of Signal Path (patch/signalpath.c, docs/modules/signalpath.md) from the page's built asset: every view (colour, radius), image and label of
m1plus_signalpath.bin at its rectangle, with the text and the colours the payload sets for three sample tracks (Bit-Perfect, Not Bit-Perfect, Bluetooth). Labels use the built
font and the project's text layout (StbText). Not pixel-exact AWTK.

  preview_signalpath.py WORKDIR OUT.png
"""
import os, sys
from PIL import Image, ImageDraw
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import awtk_ui
import preview_nowplaying as NP
import palette as PAL

W, H, SCALE = 320, 480, 2
RING = {'idle': '#2C2C2E', 'ok': '#30D158', 'warn': '#FF9F0A'}        # patch/signalpath.c sp_ring: the rings (idle: the disc's own grey) and the verdict text
HERO_ICON = {'idle': 'pod_ci_info', 'ok': 'pod_ci_check', 'warn': 'pod_ci_sliders_horizontal'}
KEYS = ('SOURCE', 'DECODE', 'PROCESSING', 'OUTPUT')

SAMPLES = [
    ('Bit-Perfect', dict(title='Teardrop', artist='Massive Attack', verdict='ok', reason='Untouched from file to DAC', pulse=40, stages=[
        ('ok', 'pod_ci_memory_stick', 'Local file', 'microSD card'),
        ('ok', 'pod_ci_audio_lines', 'FLAC · 24-bit · 96 kHz', 'Lossless'),
        ('ok', 'pod_ci_sliders_horizontal', 'None', 'Samples pass untouched'),
        ('ok', 'pod_ci_headphones', 'Headphones', 'Volume set in the DAC · Gain High')])),
    ('EQ and Crossfeed', dict(title='Midnight City', artist='M83', verdict='warn', reason='Changed by EQ, Crossfeed', pulse=100, stages=[
        ('ok', 'pod_ci_network', 'Navidrome', 'Streamed over Wi-Fi'),
        ('ok', 'pod_ci_audio_lines', 'FLAC · 16-bit · 44.1 kHz', 'Lossless'),
        ('warn', 'pod_ci_sliders_horizontal', 'EQ, Crossfeed', 'These change the samples'),
        ('ok', 'pod_ci_cable', 'Line Out', 'Fixed level from the DAC')])),
    ('Bluetooth', dict(title='So What', artist='Miles Davis', verdict='warn', reason='Re-encoded by Bluetooth', pulse=150, stages=[
        ('ok', 'pod_ci_memory_stick', 'Local file', 'Downloaded from Navidrome'),
        ('ok', 'pod_ci_audio_lines', 'MP3 · 44.1 kHz', 'Lossy · 320 kbps'),
        ('ok', 'pod_ci_sliders_horizontal', 'None', 'Samples pass untouched'),
        ('warn', 'pod_ci_bluetooth', 'Bluetooth', 'Re-encoded for the wireless link')])),
]


def rgba(c):
    c = c.lstrip('#')
    return tuple(int(c[i:i + 2], 16) for i in (0, 2, 4)) + ((int(c[6:8], 16),) if len(c) == 8 else (255,))


class Page:
    accent, bg = 'neutral', 'black'   # the palette the render is under (tools/palette.py: ACCENTS, Black or Tinted)

    def acc_hex(self):
        return '#%02X%02X%02X' % (PAL.ACCENT_RGB[self.accent] if self.accent != 'neutral' else (0xEE, 0xEE, 0xEC))

    def paint(self, c):   # a colour as the palette paints it: Tinted washes the dark neutrals with the accent
        r = rgba(c)
        return PAL.wash(r, self.accent) if self.bg == 'tinted' else r

    def __init__(self, work):
        self.raw = os.path.join(work, 'rootfs/release/assets/default/raw')
        self.tree = awtk_ui.parse(open(os.path.join(self.raw, 'ui', 'm1plus_signalpath.bin'), 'rb').read())
        self.p = NP.Painter(self.raw)

    def icon(self, name):
        im = Image.open(os.path.join(self.raw, 'images', 'xx', name + '.png')).convert('RGBA')
        if name.startswith('pod_ci_') and self.accent != 'neutral':   # a card glyph takes the accent at decode (tools/palette.py ACCENT_GLYPH)
            solid = Image.new('RGBA', im.size, rgba(self.acc_hex())); solid.putalpha(im.getchannel('A')); im = solid
        return im

    def label(self, im, wd, text, colour=None):
        px = int(wd.get('style:normal:font_size') or 18)
        rgb = colour or wd.get('style:normal:text_color') or '#FFFFFF'
        st, f = self.p.stb(px), self.p.font(px)
        pens = st.layout(text)[0]
        width = st.layout(text)[1]
        if width > wd.w:   # an hscroll_label with ellipses: cut to its width
            while text and st.layout(text + '…')[1] > wd.w: text = text[:-1]
            text += '…'; pens = st.layout(text)[0]; width = st.layout(text)[1]
        x0 = wd.x + {'center': (wd.w - width) // 2, 'right': wd.w - width}.get(wd.get('style:normal:text_align_h'), 0)
        a, _ = f.getmetrics()
        base = wd.y + (wd.h - px) // 2 + a
        lay = Image.new('RGBA', im.size, (0, 0, 0, 0)); d = ImageDraw.Draw(lay)
        for ch, pen in pens: d.text(((x0 + pen) * SCALE, base * SCALE), ch, font=self.p.font(px * SCALE), fill=rgba(rgb), anchor='ls')
        im.alpha_composite(lay)

    def render(self, s):
        im = Image.new('RGBA', (W * SCALE, H * SCALE), self.paint('#000000'))
        acc = self.acc_hex()
        fills = {'sp_ring': RING[s['verdict']], 'sp_dot': acc, 'sp_glow': acc + '55'}
        for i, st in enumerate(s['stages']): fills[f'sp_node{i}'] = RING[st[0]]
        texts = {'label_title': ('Signal Path', None), 'sp_track': (s['title'], None), 'sp_artist': (s['artist'], None), 'sp_verdict': ('Bit-Perfect' if s['verdict'] == 'ok' else 'Not Bit-Perfect', RING[s['verdict']]),
                 'sp_reason': (s['reason'], None), 'sp_status': ('Playing', None)}
        icons = {'sp_hero_icon': HERO_ICON[s['verdict']]}
        for i, (state, icon, val, sub) in enumerate(s['stages']):
            texts[f'sp_key{i}'] = (KEYS[i], None); texts[f'sp_val{i}'] = (val, None); texts[f'sp_sub{i}'] = (sub, None); icons[f'sp_icon{i}'] = icon
        for wd in self.tree.walk():
            if wd.name in ('sp_dot', 'sp_glow'):   # the pulse at its sample place on the rail
                wd = awtk_ui.Widget(wd.type, wd.x, wd.y + s['pulse'], wd.w, wd.h, wd.props)
            if wd.type == 'view':
                c = fills.get(wd.name, wd.get('style:normal:bg_color'))
                if not c: continue
                r = int(wd.get('style:normal:round_radius') or 0)
                lay = Image.new('RGBA', im.size, (0, 0, 0, 0))
                ImageDraw.Draw(lay).rounded_rectangle([wd.x * SCALE, wd.y * SCALE, (wd.x + wd.w) * SCALE - 1, (wd.y + wd.h) * SCALE - 1], radius=r * SCALE, fill=self.paint(c))
                im.alpha_composite(lay)
                if wd.name == 'sp_view':   # the cover the payload paints (a stand-in gradient, corners 8 px)
                    cov = Image.new('RGBA', (48 * SCALE, 48 * SCALE)); px = cov.load()
                    for y in range(48 * SCALE):
                        for x in range(48 * SCALE): px[x, y] = (40 + y // 3, 70 + x // 4, 140 - y // 4, 255)
                    m = Image.new('L', cov.size, 0); ImageDraw.Draw(m).rounded_rectangle([0, 0, cov.width - 1, cov.height - 1], radius=8 * SCALE, fill=255)
                    im.paste(cov, (16 * SCALE, 58 * SCALE), m)
            elif wd.type == 'image':
                name = icons.get(wd.name, wd.get('image'))
                ic = self.icon(name).resize((wd.w * SCALE, wd.h * SCALE), Image.LANCZOS)
                im.alpha_composite(ic, (wd.x * SCALE, wd.y * SCALE))
            elif wd.name in texts:
                text, colour = texts[wd.name]
                self.label(im, wd, text, colour)
        return im


def sheet_of(page, shots, out):
    gap, head = 24, 40
    sheet = Image.new('RGBA', (len(shots) * (W * SCALE + gap) + gap, H * SCALE + head + gap), (24, 24, 24, 255))
    d = ImageDraw.Draw(sheet)
    for i, (name, im) in enumerate(shots):
        x = gap + i * (W * SCALE + gap)
        d.text((x, 10), name, font=page.p.font(22), fill=(200, 200, 200))
        sheet.alpha_composite(im, (x, head))
    os.makedirs(os.path.dirname(os.path.abspath(out)), exist_ok=True)
    sheet.convert('RGB').save(out)
    print('wrote', out, sheet.size)


def main():
    """OUT.png: the three samples under Neutral on Black; OUT-accents.png beside it: the first two samples under every accent, Black then Tinted."""
    work, out = sys.argv[1:3]
    page = Page(work)
    sheet_of(page, [(name, page.render(s)) for name, s in SAMPLES], out)
    shots = []
    for ac in PAL.ACCENTS:
        for bg in ('black', 'tinted'):
            if ac == 'neutral' and bg == 'tinted': continue   # Tinted + Neutral is Black
            page.accent, page.bg = ac, bg
            shots.append((f'{ac} {bg}', page.render(SAMPLES[0][1] if bg == 'black' else SAMPLES[1][1])))
    sheet_of(page, shots, os.path.splitext(out)[0] + '-accents.png')


if __name__ == '__main__':
    main()
