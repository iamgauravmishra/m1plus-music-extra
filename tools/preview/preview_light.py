#!/usr/bin/env python3
"""Light Mode survey (docs/modules/accent.md "Light background"): every manual shot and every cards page of a built tree drawn as the
Light background gives it, with made-up names and covers, at 2x, for the look check before a build goes out.

  uv run python -I tools/preview/preview_light.py (--build latest|DIR | --tree WORKDIR) [--out DIR] [--dark] [NAME ...]

How: the look previews' painters (the shared layout and text model, the built font) run unchanged while these go through the built payload's own code, run under Unicorn
(test/pod/harness.py, the tree's patch.elf; Real below):
  - every asset image opened from the tree (images/xx/*.png), in its 32-bit format: the image hook (m1plus_image_add: patch/palette.c light_image and the accent's tints)
    with Light and the accent set as the player has them;
  - every colour the painters draw with (PIL fills and outlines, Image.new, a solid paste, text): the payload's ui_ink (pal_map: the style hooks' one mapping);
  - the Control Center's and the Volume page's glass: the payload's gl_frost over the page beneath (320 x 450, RGBA8888), toward the tint Light gives it;
  - the stand-in covers (preview_icons.sample_cover) are drawn raw: art is never changed;
  - the windows Light leaves as they are (palette.EXEMPT) are drawn raw.
What the model cannot show: a payload drawing that bypasses ui_ink (test/pod/palette.py "bypass" lists them and each one's decision) and stock
pixels drawn from code rather than a style. Names of real albums, artists, songs, shows, books and stations in the manual's sample library are
replaced at draw time by made-up ones; no cover or art is downloaded.

Default OUT: out/preview/light (gitignored): one PNG per shot (2x) and index.json (section, title, file, exempt).
"""
import argparse, contextlib, ctypes, glob, importlib, json, os, re, sys, traceback
from pathlib import Path
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.dirname(HERE))
import build, workflow, palette
from awtk_ui import RAW
from PIL import Image, ImageDraw, ImageColor

OUT = Path(build.ROOT) / 'out/preview/light'
STATE = {'on': False, 'raw': 0, 'bg': 'light', 'accent': 0}


class Real:
    """The built payload's palette and glass code under Unicorn (the test harness's machine over the tree): Light (or Black) and an accent as the saved files say."""

    def __init__(self, work, light=True, accent=0):
        import importlib.util
        if os.path.exists('/usr/bin/llvm-readelf'): os.environ.setdefault('LLVM_BIN', '/usr/bin'); os.environ.setdefault('LLD_BIN', '/usr/bin')
        test = os.path.join(build.ROOT, 'test')
        for p in (test, os.path.join(test, 'pod')):
            if p not in sys.path: sys.path.append(p)
        def load(name, path):
            spec = importlib.util.spec_from_file_location(name, path); mod = importlib.util.module_from_spec(spec); sys.modules[name] = mod; spec.loader.exec_module(mod); return mod
        self.H = load('harness', os.path.join(test, 'pod', 'harness.py'))
        os.environ.setdefault('M1_SOURCE_KEY', workflow.read(os.path.join(work, 'build.json')).get('build_sources', ''))   # (the tree's own key: a preview edit changes no payload; init still checks the demo's and the elf's hashes)
        self.H.init(work)
        self.T = load('palette_test', os.path.join(test, 'pod', 'palette.py'))
        self.m = self.T.LM(b'2\n' if light else b'0\n', acc=f'{accent}\n'.encode() if accent else None)
        self.images, self.inks, self.differ = {}, {}, []

    def image(self, name, im):
        """The image as the player's image hook leaves it (RGBA, straight alpha)."""
        if name not in self.images:
            im = im.convert('RGBA'); heap = self.m.heap
            out = self.m.image(name, im.width, im.height, list(im.getdata()))
            self.m.heap = heap
            r = Image.new('RGBA', im.size); r.putdata(out)
            self.images[name] = r
            if STATE['bg'] == 'light' and not STATE['accent'] and list(palette.flip_image(name, im).getdata()) != out: self.differ.append(name)
        return self.images[name].copy()

    def ink(self, c):
        """A colour (r, g, b[, a]) through the payload's ui_ink."""
        c = tuple(c) + (255,) * (4 - len(c))
        if c not in self.inks:
            w = self.m.call(self.H.PSYMS['ui_ink'], a0=c[0] | c[1] << 8 | c[2] << 16 | c[3] << 24, count=200000)
            self.inks[c] = (w & 255, w >> 8 & 255, w >> 16 & 255, w >> 24)
        return self.inks[c]

    def text(self, c):
        """A text colour through the payload's pal_text (the style hook's text_color: the text greys' cap in Light)."""
        c = tuple(c) + (255,) * (4 - len(c))
        key = ('t',) + c
        if key not in self.inks:
            w = self.m.call(self.H.PSYMS['pal_text'], a0=c[0] | c[1] << 8 | c[2] << 16 | c[3] << 24, count=200000)
            self.inks[key] = (w & 255, w >> 8 & 255, w >> 16 & 255, w >> 24)
        return self.inks[key]

    def frost(self, im, y0, y1, kmax, vmax):
        """patch/ccfrost.c gl_frost over an RGB picture (its own size: the page beneath, 320 x 450), toward the tint ui_ink gives black (Black: black; Light: the paper)."""
        import struct
        m, H = self.m, self.H
        w, h = im.size
        heap = m.heap
        data = m.malloc(w * h * 4); b = m.malloc(0x48); m.u.mem_write(b, bytes(0x48))
        m.setword(b, w); m.setword(b + 4, h); m.setword(b + 0x14, data)
        m.u.mem_write(b + H.O['BITMAP_FORMAT'], struct.pack('<H', H.O['BITMAP_RGBA8888']))
        m.u.mem_write(data, im.convert('RGBA').tobytes())
        t = self.ink((0, 0, 0, 255))[0]
        m.setword(H.STACK + 16, kmax); m.setword(H.STACK + 20, vmax)
        k = m.call(H.PSYMS['gl_frost'], a0=b, a1=y0, a2=y1, a3=t, count=400000000)
        out = Image.frombytes('RGBA', (w, h), bytes(m.u.mem_read(data, w * h * 4))).convert('RGB')
        m.heap = heap
        return out, k


REAL = []

# ---------------------------------------------------------------------------- made-up names
_WORDS_A = ('Amber', 'Harbor', 'Paper', 'Velvet', 'Cedar', 'Silver', 'Quiet', 'Copper', 'Willow', 'Northern', 'Glass', 'Hollow', 'Lantern', 'Salt', 'Ivory',
            'Juniper', 'Marble', 'Orchard', 'Pine', 'Rowan', 'Saffron', 'Tidal', 'Umber', 'Winter', 'Basalt', 'Clover', 'Drift', 'Ember', 'Fable', 'Granite')
_WORDS_B = ('Lights', 'Rooms', 'Fields', 'Tides', 'Letters', 'Signals', 'Gardens', 'Roads', 'Mornings', 'Rivers', 'Echoes', 'Windows', 'Shores', 'Years',
            'Colours', 'Bridges', 'Stations', 'Lanterns', 'Voices', 'Hours', 'Islands', 'Maps', 'Seasons', 'Towers', 'Waves', 'Birds', 'Clouds', 'Doors')
_FIRST = ('Ada', 'Mira', 'Theo', 'Lena', 'Otto', 'Iris', 'Noel', 'Vera', 'Jonah', 'Cleo', 'Felix', 'Nora', 'Ruben', 'Elsa', 'Hugo', 'Maya')
_LAST = ('Vale', 'Stone', 'Marsh', 'Frost', 'Reed', 'Lark', 'Hale', 'Moss', 'Crane', 'Wren', 'Ashby', 'Fen', 'Pike', 'Rowe', 'Sable', 'Thorne')


def _literal_names(ui):
    """Strings of the look previews' module-level sample data (lists, tuples and dicts of tuples: albums, artists, shows, books, stations) that are
    not interface text (ui: the tree's strings and widget texts): the names the samples borrow."""
    import ast
    found = set()
    def walk(v, depth):
        if isinstance(v, ast.Constant) and isinstance(v.value, str):
            t = v.value
            if depth >= 2 and 3 <= len(t) <= 60 and t[:1].isupper() and t not in ui and not t.startswith(('#', '%')) and '{' not in t: found.add(t)
        for c in ast.iter_child_nodes(v):
            if isinstance(c, (ast.Tuple, ast.List, ast.Dict, ast.Set, ast.Constant)): walk(c, depth + 1)
    for path in glob.glob(os.path.join(HERE, '*.py')):
        try: tree = ast.parse(open(path).read())
        except SyntaxError: continue
        for node in tree.body:
            if isinstance(node, ast.Assign) and isinstance(node.value, (ast.List, ast.Tuple, ast.Dict)): walk(node.value, 0)
    return found


def _ui_text(work):
    import awtk_strings, awtk_ui
    ui = set()
    for p in glob.glob(os.path.join(work, RAW, 'strings', '*.bin')):
        for k, v in awtk_strings.load(p): ui.add(k); ui.add(v)
    for p in glob.glob(os.path.join(work, RAW, 'ui', '*.bin')):
        try: root = awtk_ui.parse(open(p, 'rb').read())
        except Exception: continue
        for w in root.walk():
            for k in ('text', 'tr_text'):
                if w.get(k): ui.add(w.get(k))
    return ui


def _names(work):
    """{real name: made-up name} for the names the samples borrow (longest first when applied)."""
    import manual_sample as M
    ui = _ui_text(work)
    music = set()
    for a in M.ALBUMS + M.PINK_FLOYD_MORE + M.COLDPLAY_MORE:
        music.update((a[0], a[1])); music.update(t[0] for t in a[5])
    blob = '\n'.join(ui)
    in_ui = lambda r: re.search(r'(?<![\w])' + re.escape(r) + r'(?![\w])', blob) is not None   # (a word of the interface, e.g. Home, or a time zone's city: not a borrowed name)
    real = {r for r in _literal_names(ui) if not in_ui(r)} | music
    real = {r for r in real if r not in ui and not re.fullmatch(r'[A-Z]{2,5}|[A-Z][a-z]+ \d+|\d.*', r)}
    out = {}
    for i, r in enumerate(sorted(real)):
        words = len(r.split())
        if words == 2 and r.split()[0] in _PEOPLE_FIRST: made = f'{_FIRST[i % len(_FIRST)]} {_LAST[(i * 5 + 1) % len(_LAST)]}'
        else: made = f'{_WORDS_A[i % len(_WORDS_A)]} {_WORDS_B[(i * 7 + 3) % len(_WORDS_B)]}'
        out[r] = made
    return dict(sorted(out.items(), key=lambda kv: -len(kv[0])))


_PEOPLE_FIRST = {'Miles', 'Billie', 'John', 'Jane', 'Lewis', 'Herman', 'Dan', 'Sir', 'Norah', 'Amy', 'Bob', 'Nina', 'Frank', 'Ella', 'Taylor', 'Adele', 'Billy', 'David', 'Kendrick',
                 'Marvin', 'Stevie', 'Aretha', 'Joni', 'Leonard', 'Carole', 'Paul', 'Michael', 'Prince', 'Bruce', 'Elton', 'Mark', 'Jules', 'Charles', 'Mary', 'Arthur', 'Oscar', 'Edgar'}


NAMES, UI = {}, set()   # UI: the interface's own texts (a language's name in its script is one)


def fake(s):
    """A drawn string with every borrowed name in it replaced (whole words only, so "Blue" in "Bluetooth" stays)."""
    if not isinstance(s, str) or not NAMES or not s.strip() or s.startswith('GMT'): return s   # (a time zone's city is no borrowed name)
    if STATE.get('job') and s not in UI and re.search('[\u3040-\u30ff\u3400-\u9fff\uac00-\ud7af]', s):   # the survey is English: CJK text is a sample from another preview (a real title): refused
        raise ValueError(f'a sample text leaked into {STATE["job"]}: {s!r}')
    return _RX[0].sub(lambda m: NAMES[m.group(0)], s) if _RX else s


_RX = []

# ---------------------------------------------------------------------------- the model, put under the painters


def lit(): return STATE['on'] and not STATE['raw']


def record(im, mask, t, px, fill):
    """A line of text about to be drawn on im (mask: its coverage at im's size): its colour over the pixels under its strokes, for the look check (tools/preview/light_check.py).
    Only on opaque pixels (a layer composited later is measured where it lands only if it is drawn there)."""
    if 'texts' not in STATE or STATE['raw']: return
    if isinstance(fill, str): fill = ImageColor.getrgb(fill)
    fill = tuple(fill) + (255,) * (4 - len(fill))
    bb = mask.getbbox()
    if not bb or fill[3] == 0: return
    src, m = im.convert('RGBA').crop(bb), mask.crop(bb)
    under = [p for p, v in zip(src.getdata(), m.getdata()) if v >= 160]
    if not under or sorted(p[3] for p in under)[len(under) // 2] < 250: return
    bg = tuple(sorted(p[i] for p in under)[len(under) // 2] for i in range(3))
    a = fill[3] / 255
    fg = tuple(round(fill[i] * a + bg[i] * (1 - a)) for i in range(3))
    import light_check
    mk = m.load()
    ink_pts = [(bb[0] + x, bb[1] + y) for y in range(m.height) for x in range(m.width) if mk[x, y] >= 200]
    gap_pts = [(bb[0] + x, bb[1] + y) for y in range(m.height) for x in range(m.width) if mk[x, y] == 0]
    STATE['texts'].append({'t': t, 'px': int(px), 'fg': fg, 'bg': bg, 'cr': round(light_check.contrast(fg, bg), 2), 'at': [bb[0], bb[1]], 'size': list(im.size),
                           'ink': ink_pts[::max(1, len(ink_pts) // 120)], 'gap': gap_pts[::max(1, len(gap_pts) // 120)]})   # drawing for Light now (raw(): as the player leaves it)


def mapc(c, text=False):
    if not STATE['on'] or STATE['raw'] or STATE.get('plain') or c is None or isinstance(c, (int, float)): return c
    if STATE.get('keep') is not None and tuple(c)[:3] == STATE['keep']: return c   # (a colour already as the player shows it: the status bar over a cover-tinted page)
    if isinstance(c, str):
        try: c = ImageColor.getrgb(c)
        except ValueError: return c
    if isinstance(c, (tuple, list)) and len(c) in (3, 4) and all(isinstance(v, int) for v in c):
        r = (REAL[0].text if text else REAL[0].ink)(tuple(c))
        return r if len(c) == 4 else r[:3]
    return c


@contextlib.contextmanager
def raw():
    STATE['raw'] += 1
    try: yield
    finally: STATE['raw'] -= 1


DRAWING = [0]
BAKED = ('preview_batthist', 'preview_peq', 'preview_tenband', 'preview_settings')   # modules whose putdata draws a bitmap the payload bakes (patch/palette.c pal_bake)


def install(work):
    """Wrap PIL and the shared painters once; STATE decides per call whether Light applies."""
    _new = Image.new
    def new(mode, size, color=0, *a, **k):
        if mode == 'RGB' and color == 0: color = (0, 0, 0)   # (PIL's default black, as a colour the flip sees)
        return _new(mode, size, mapc(color) if mode in ('RGB', 'RGBA') else color, *a, **k)
    Image.new = new
    _paste = Image.Image.paste
    def paste(self, im, box=None, mask=None):
        if isinstance(im, (tuple, str)) and self.mode in ('RGB', 'RGBA'): im = mapc(im)
        return _paste(self, im, box, mask)
    Image.Image.paste = paste
    _putdata = Image.Image.putdata
    def putdata(self, data, *a, **k):   # the payload's baked bitmaps (pal_bake: charts, EQ cards) flip as the plates do; other putdata (covers, tints) stays
        import sys
        caller = sys._getframe(1).f_globals.get('__name__', '')
        if STATE['on'] and not STATE['raw'] and self.mode == 'RGBA' and caller in BAKED:
            data = [palette.flip_px(p) if p[3] else p for p in data]   # (pal_bake: test/pod/palette.py runs the C against flip_px)
        return _putdata(self, data, *a, **k)
    Image.Image.putdata = putdata
    _open = Image.open
    def open_(fp, *a, **k):
        im = _open(fp, *a, **k)
        p = str(fp) if isinstance(fp, (str, os.PathLike)) else ''
        if STATE['on'] and not STATE['raw'] and p.endswith('.png') and os.sep + 'images' + os.sep + 'xx' + os.sep in p:
            return REAL[0].image(Path(p).stem, im)
        return im
    Image.open = open_
    for meth, pos in (('rectangle', (1, 2)), ('rounded_rectangle', (2, 3)), ('ellipse', (1, 2)), ('line', (1,)), ('polygon', (1, 2)), ('pieslice', (3, 4)), ('chord', (3, 4)),
                      ('arc', (3,)), ('point', (1,)), ('regular_polygon', (3, 4))):
        orig = getattr(ImageDraw.ImageDraw, meth)
        def wrap(self, *a, _orig=orig, _pos=pos, **k):
            if DRAWING[0]: return _orig(self, *a, **k)   # (PIL's rounded_rectangle calls rectangle and pieslice itself: map once)
            DRAWING[0] += 1
            try: return _wrapped(self, a, k, _orig, _pos)
            finally: DRAWING[0] -= 1

        def _wrapped(self, a, k, _orig, _pos):
            if self.mode in ('RGB', 'RGBA'):
                a = list(a)
                for i in _pos:
                    if i < len(a): a[i] = mapc(a[i])
                for key in ('fill', 'outline'):
                    if key in k: k[key] = mapc(k[key])
            return _orig(self, *a, **k)
        setattr(ImageDraw.ImageDraw, meth, wrap)
    _text = ImageDraw.ImageDraw.text
    def text(self, xy, t, fill=None, *a, **k):
        t, fill = fake(t), (mapc(fill, True) if self.mode in ('RGB', 'RGBA') else fill)
        im = getattr(self, '_image', None)
        if im is not None and isinstance(t, str) and t.strip() and fill is not None and self.mode in ('RGB', 'RGBA'):
            try:
                box = self.textbbox(xy, t, font=k.get('font') or (a[0] if a else None), anchor=k.get('anchor'))
                m = Image.new('L', im.size); ImageDraw.Draw(m).text(xy, t, fill=255, font=k.get('font') or (a[0] if a else None), anchor=k.get('anchor'))
                record(im, m, t, box[3] - box[1], fill)
            except Exception: pass
        return _text(self, xy, t, fill, *a, **k)
    ImageDraw.ImageDraw.text = text
    import stb_raster
    _draw = stb_raster.StbFont.draw
    def sdraw(self, im, x, top, t, px, rgba):
        t, rgba = fake(t), mapc(rgba, True)
        if isinstance(t, str) and t.strip():
            try:
                m, ox, oy, _ = self.mask(t, px)
                full = Image.new('L', im.size); full.paste(m, (int(x) - ox, int(top) - oy))
                record(im, full, t, px, rgba)
            except Exception: pass
        return _draw(self, im, x, top, t, px, rgba)
    stb_raster.StbFont.draw = sdraw
    _width = stb_raster.StbFont.width
    stb_raster.StbFont.width = lambda self, t, px: _width(self, fake(t), px)
    import preview_icons as PI
    _clip = PI.Side.clip
    PI.Side.clip = lambda self, t, px, room, font=None: _clip(self, fake(t), px, room, font)
    _cover = PI.sample_cover
    def cover(rgb, size):
        with raw(): return _cover(rgb, size)
    PI.sample_cover = cover
    import mod_nowplaying as NPM   # a cover's tone: the neutral tone in Light (patch/palette.c pal_tone)
    _tone = NPM.tone
    NPM.tone = lambda r, g, b: NPM.NP_NEUTRAL if STATE['on'] and not STATE['raw'] else _tone(r, g, b)
    for mod in ('preview_radionp', 'preview_nowplaying'):
        importlib.import_module(mod).tone = NPM.tone
    import preview_nowplaying as PNP   # a tint a shot sets by hand is a cover's tone too: neutral in Light
    PNP.Painter.tint = property(lambda self: NPM.NP_NEUTRAL if STATE['on'] and not STATE['raw'] and self.__dict__.get('_tint') is not None else self.__dict__.get('_tint'),
                                lambda self, v: self.__dict__.__setitem__('_tint', v))
    import preview_selmode as PSM, preview_rowmenu as PRM   # the album page's tone (multi-select over an album)
    _bar = PSM.album_bar
    def album_bar(*a, **k):
        if STATE['on'] and not STATE['raw']: PSM.TONE = PRM.TONE = NPM.NP_NEUTRAL
        return _bar(*a, **k)
    PSM.album_bar = album_bar
    import pod_dailymix as PD   # Daily Mix in Light: no tint (patch/dailymix.c: the window black, flipped to paper)
    _colours, _art, _tint_of = PD.page_colours, PD.page_art, PD.tint_of
    lit = lambda: STATE['on'] and not STATE['raw']
    PD.page_colours = lambda tint: ((0xaa,) * 3, (0xdd,) * 3) if lit() else _colours(tint)
    def page_art(tones, seed):
        if not lit(): return _art(tones, seed)
        PD.tint_of = lambda rgb: (palette.PAPER,) * 3   # the art fades into the paper
        try: rows, _ = _art(tones, seed)
        finally: PD.tint_of = _tint_of
        return rows, (0, 0, 0)   # the window's black, which the style hook flips to paper
    PD.page_art = page_art
    import mod_icons as MI, preview_songs as PSO   # the select bar's pieces and Select All's glass: the tree's images (sg_bar_*, sg_selall_glass*) through the image hook (LIGHT_GLASS: light glass, dark glyph)
    _selbar = MI.selbar_images
    def selbar_images(*a, **k):
        if not lit(): return _selbar(*a, **k)
        with raw(): f = _selbar(*a, **k)
        return {n: REAL[0].image(n, _tree_image(n) or im) for n, im in f.items()}
    MI.selbar_images = selbar_images
    def _tree_image(n):
        p = os.path.join(work, RAW, 'images', 'xx', n + '.png')
        return Image.open(p).convert('RGBA') if os.path.exists(p) else None
    import preview_dailymix as PDM   # the Daily Mix card: its disc is the tree's dm_disc (the hook leaves it: a dark disc, a white glyph); in Light the art is veiled with paper (DM_LIGHT_VEIL)
    _disc, _card = PDM.disc, PDM.card_image
    def disc(pressed=False):
        if not lit(): return _disc(pressed)
        n = 'dm_disc' + ('_down' if pressed else '')
        return REAL[0].image(n, _tree_image(n))
    PDM.disc = disc
    def card_image(s, tones, *a, **k):
        if not lit(): return _card(s, tones, *a, **k)
        to_image = PDM.D.to_image
        def veiled(rows):
            im = to_image(rows).convert('RGBA')
            with raw(): im.alpha_composite(Image.new('RGBA', im.size, (palette.PAPER,) * 3 + (REAL[0].H.O['DM_LIGHT_VEIL'],)))
            return im
        PDM.D.to_image = veiled
        try: return _card(s, tones, *a, **k)
        finally: PDM.D.to_image = to_image
    PDM.card_image = card_image
    _tick = PSO.tick
    def tick(im, x, y, size, rgb):
        if not lit(): return _tick(im, x, y, size, rgb)
        t = palette.flip_image('sg_tick', _open(os.path.join(MI.PNG, 'sg_tick.png')).convert('RGBA')); im.alpha_composite(t, (x, y))
    PSO.tick = tick
    import preview_cfmenu as PCF   # the letter bubble's own rounded fills (a style's colours on the device: flipped)
    _aa = PCF.aa_round
    PCF.aa_round = lambda im, box, r, rgba, *a, **k: _aa(im, box, r, mapc(rgba), *a, **k)
    import preview_layout as PLY   # the menu pages' painter draws no cover backdrop (only Now Playing has one)
    PLY.MenuPainter.blur = False
    import preview_nowplaying as PNP2   # Now Playing in Light: no cover backdrop (patch/nowplaying.c np_bg_build returns in Light: the page is neutral)
    _npcov = PNP2.Painter.cover
    def np_cover(self, w, h):   # the stand-in cover is art: drawn as it is
        with raw(): return _npcov(self, w, h)
    PNP2.Painter.cover = np_cover
    PNP2.Painter.blur = property(lambda self: not lit() and self.__dict__.get('_blur', True), lambda self, v: self.__dict__.__setitem__('_blur', v))
    import preview_songs as PSG   # the rows' "..." (patch/rowmenu.c rowmenu_make_bmp): the glyph's alpha as its coverage, the grey as Light shows it, baked
    _dots = PSG.dots
    def dots(s):
        if not lit(): return _dots(s)
        g = s.img('rm_dots').convert('RGBA')
        with raw(): out = Image.new('RGBA', g.size, REAL[0].ink(PSG.DOTS_RGB + (255,)))
        out.putalpha(g.getchannel('A'))
        return out
    PSG.dots = dots
    def _home_page(c):   # Home, the page under a pull-down (as manual_shots_home._dimmed_home, undimmed: the glass dims it)
        import preview as P
        return c.bar(P.minibar_page(c.s, MSH.TITLE, MSH.ARTIST, MSH.RGB, scroll=0, shelf=(MSH.SHELF,))).convert('RGB')
    import preview_plcover as PPL, preview_radio as PRA   # a name or initials on a cover: the style's own white in every mode (patch/grid.c pal_raw round grid_name_at, grid_initials_at); still measured
    def plain(f):
        def g(*a, **k):
            STATE['plain'] = STATE.get('plain', 0) + 1
            try: return f(*a, **k)
            finally: STATE['plain'] -= 1
        return g
    PPL.put_name, PRA.name_tile = plain(PPL.put_name), plain(PRA.name_tile)
    import preview_empty as PEM   # a label on an accent fill (the empty pages' pill, bg ROLE_FILL): under an accent Light keeps its dark ink (patch/palette.c light_on_fill)
    _etext = PEM.Page.text
    def etext(self, win, wd, *a, **k):
        fill = (wd.get('style:normal:bg_color') or '').lstrip('#').upper()
        if STATE['accent'] and fill[:6] == '%06X' % palette.ROLE_FILL: return plain(_etext)(self, win, wd, *a, **k)
        return _etext(self, win, wd, *a, **k)
    PEM.Page.text = etext
    import preview_settings as PSE   # Appearance and Background as they read with Light chosen
    _dp = PSE.draw_page
    LIT_STATE = {'m1plus_appearance': {'values': {'pod_value0': 'Light', 'pod_value1': 'Neutral'}, 'switches': {'pod_switch3': True}}, 'm1plus_background': {'shown': {'pod_check2'}}}
    def dp(s_, key, *a, **k):
        if lit() and key in LIT_STATE and 'state' not in k: k['state'] = LIT_STATE[key]
        return _dp(s_, key, *a, **k)
    PSE.draw_page = dp
    import preview_months as PMO   # Your Months' postcards: bitmaps of ours (patch/months.c ym_flat: the #F4F1EA paper and its ink lines) that no hook sees: the same in every mode
    def rawf(f):
        def g(*a, **k):
            with raw(): return f(*a, **k)
        return g
    PMO._paper, PMO._turned = rawf(PMO._paper), rawf(PMO._turned)
    import mod_icons
    _pimgs = mod_icons.podcast_images   # the Podcasts pictures (the atlas with the pills' ends, the sheets' glass): images of the tree, so the image hook has them as it has every other
    def pimgs(*a, **k):
        on = lit() and REAL
        with raw(): got = _pimgs(*a, **k)   # (made as the build makes them: the hook does the rest)
        return {n: REAL[0].image(n, im) if on else im for n, im in got.items()}
    mod_icons.podcast_images = pimgs
    import preview_podcasts_revamp as PPR   # its pills (rrect) build their layer from a clear colour, which the model keeps: the colour goes through ui_ink first, as az_fill does
    _rrect = PPR.rrect
    PPR.rrect = lambda im, x, y, w, h, r, rgba, ring=0: _rrect(im, x, y, w, h, r, mapc(tuple(rgba)), ring)
    import manual_shots_home as MSH, preview_ccfrost as PCC   # the Control Center's glass and the Volume page as the player draws them (patch/ccfrost.c, patch/volume.c)
    _cc = MSH._control_center
    def control_center(c, page, kind=0, sample=None):
        if not lit(): return _cc(c, page, kind, sample)
        import preview as P
        under = _home_page(c)
        g, k = REAL[0].frost(under.crop((0, 30, 320, 480)), 0, 450, PCC.CF['CCF_DIM'], 0)
        im = under.copy(); im.paste(g, (0, 30))
        cc = P.controls(c.s, c.work, page=page, kind=kind, sample=sample, bg=(0, 0, 0, 0)).crop((0, 0, 320, PCC.PANEL_H))
        pan = PCC.CF['CCF_PANEL']
        col = REAL[0].ink((pan >> 16 & 255, pan >> 8 & 255, pan & 255, 255))[:3]
        lay = Image.new('RGBA', (320, PCC.PANEL_H), (0, 0, 0, 0))
        with raw(): lay.paste(col + (pan >> 24,), (0, 0, 320, PCC.PANEL_H))
        lay.alpha_composite(cc)
        im = im.convert('RGBA'); im.alpha_composite(lay, (0, 0))
        return c.bar(im.convert('RGB'))
    MSH._control_center = control_center
    def volume_page(c):
        import preview_settings as S
        tr = lambda k: c.s.strings.get(k, k)
        under = _home_page(c).convert('RGB')
        O2 = PCC.O
        g, k = REAL[0].frost(under.crop((0, 30, 320, 480)), 0, O2['VD_PANEL_H'], O2['VG_KMAX'], O2['VG_VMAX'])
        im = under.copy(); im.paste(g.crop((0, 0, 320, O2['VD_PANEL_H'])), (0, 30))
        kept = STATE.pop('texts', None)   # (the layer is drawn over black and over white for its coverage: its text is measured on the glass instead, below)
        lay = PCC.page_layer(c.s, S.VOLUME_STATES(tr)[0])
        if kept is not None:
            STATE['texts'] = kept
            glass = tuple(sorted(g.crop((0, 0, 320, O2['VD_PANEL_H'])).getdata())[320 * O2['VD_PANEL_H'] // 2])
            STATE['keep'] = glass[:3]   # (a colour as the player shows it: not mapped again)
            try: PCC.PSET.draw_page(c.s, 'm1plus_volume', full=True, state=S.VOLUME_STATES(tr)[0], base=glass[:3])   # drawn only to measure its text over the glass's middle colour
            finally: STATE['keep'] = None
        im = im.convert('RGBA'); im.alpha_composite(lay, (0, 30))
        gr = c.s.img('drop_grabber'); im.alpha_composite(gr, ((320 - gr.width) // 2, 30 + O2['VD_GRAB_Y']))
        return c.bar(im.convert('RGB'))
    import preview_theme as PTH   # the status bar over a cover-tinted page takes the page's colour on its first row (patch/nowplaying.c np_bar_color, m1_bar_tint); the hooks flip it with the page
    _sb = PTH.status_bar
    def status_bar(im, t, **kw):
        if not (lit() and STATE.get('follow')): return _sb(im, t, **kw)
        c = im.getpixel((2, PTH.BAR))[:3]
        old = t.bar.get('style:normal:bg_color'); t.bar.set('style:normal:bg_color', '#%02X%02X%02X' % c); STATE['keep'] = c
        try: return _sb(im, t, **kw)
        finally: t.bar.set('style:normal:bg_color', old); STATE['keep'] = None
    PTH.status_bar = status_bar
    _corners = PNP2.Painter.corners
    def corners(self, layer, r):   # patch/nowplaying.c m1_corners: each corner pixel the page's colour under the gradient, through ui_fill_color (flipped in Light)
        if not lit(): return _corners(self, layer, r)
        import mod_nowplaying as MN
        R = min(MN.ART_R, (MN.ART_R * r[2] + MN.ART // 2) // MN.ART); cov = MN.corner_alpha(R); px = layer.load()
        for k in range(4):
            for y in range(R):
                ly = r[3] - 1 - y if k & 2 else y; keep = 255 - MN.tint_alpha(r[1] + ly)
                c = REAL[0].ink(tuple(v * keep // 255 for v in NPM.NP_NEUTRAL) + (255,))[:3]
                for x in range(R):
                    a = cov[y * R + x]
                    if not a: continue
                    X, Y = r[0] + (r[2] - 1 - x if k & 1 else x), r[1] + ly
                    base = px[X, Y]
                    px[X, Y] = tuple((base[i] * (255 - a) + c[i] * a) // 255 for i in range(3)) + (255,)
    PNP2.Painter.corners = corners
    MSH.SHOTS['volume-page'] = volume_page   # the drawer on glass in both modes (patch/volume.c vd_*: the glass to VD_PANEL_H, the page beneath sharp under it, the grabber over that)
    import preview_cover as PCV   # Cover Flow's shelf over Light's paper (patch/coverflow.c shelf: cfg bg)
    HC = PCV.hostcf
    _render = HC.render
    def render(lib, frac, texs, cfg=None, *a, **k):
        if lit() and cfg is None:
            cfg = HC.CFG(); ctypes.memmove(ctypes.addressof(cfg), lib.portrait, ctypes.sizeof(HC.CFG)); cfg.bg = palette.PAPER * 0x010101
        return _render(lib, frac, texs, cfg, *a, **k)
    HC.render = render
    import manual_sample as M   # no downloads: the painters keep their drawn stand-ins
    M._download = lambda *a, **k: False
    M.art_image = lambda *a, **k: None
    M.cover_file = lambda *a, **k: None
    if hasattr(M, 'artist_photo'): M.artist_photo = lambda *a, **k: None
    for a in list(M.ALBUMS) + list(M.PINK_FLOYD_MORE) + list(M.COLDPLAY_MORE) + [M.DSOTM]:   # a track title that is also a word of the interface (Time) is renamed in the data, not in every drawn string
        for k, t in enumerate(a[5]):
            if t[0] in ('Time', 'Money', 'Home'): a[5][k] = ('Timeless Echoes',) + tuple(t[1:])
    NAMES.update(_names(work)); UI.update(_ui_text(work))
    _RX.append(re.compile('|'.join(r'(?<![\\w])' + re.escape(k) + r'(?![\\w])' for k in NAMES)))
    scrub()


def _faking(f):
    def g(*a, **k): return f(*(fake(x) if isinstance(x, str) else x for x in a), **k)
    return g


def scrub():
    """Every text painter of the look previews (a function or method named text, draw_text, face_text, clip or label) gets the made-up names,
    before it measures or cuts the text with an ellipsis."""
    import inspect
    for path in sorted(glob.glob(os.path.join(HERE, '*.py'))) + [os.path.join(os.path.dirname(HERE), n) for n in ('awtk_text.py', 'stb_raster.py')]:
        name = Path(path).stem
        if name == 'preview_light' or name.startswith('readme'): continue
        try: mod = importlib.import_module(name)
        except Exception: continue
        for k, v in list(vars(mod).items()):
            if k in ('text', 'draw_text', 'face_text', 'label', 'text_line', 'draw_label') and inspect.isfunction(v) and v.__module__ == name: setattr(mod, k, _faking(v))
            elif inspect.isclass(v) and v.__module__ == name:
                for m in ('text', 'draw_text', 'layout', 'label', 'draw', 'width', 'clip'):
                    f = v.__dict__.get(m)
                    if inspect.isfunction(f) and not getattr(f, '_faked', False):
                        g = _faking(f); g._faked = True; setattr(v, m, g)


# ---------------------------------------------------------------------------- what is drawn

# Shots whose window Light leaves as it is (palette.EXEMPT, and the pages dark by nature that draw only their own pictures): drawn raw, marked.
BAR_FOLLOWS = {'audiobooks-book', 'song-sheet', 'now-playing', 'lyrics', 'np-details', 'radio-np', 'podcasts-show', 'daily-mix', 'album-page', 'album-menu', 'multiselect', 'lyrics-mode', 'np-white-cover', 'np-black-cover',
               'np-yellow-cover', 'np-no-cover'}   # cover-tinted pages: the bar takes the page's first row
EXEMPT_SHOTS = {'lock-large', 'lock-mini', 'cassette', 'pod', 'pod-music', 'pod-albums', 'pod-cf', 'pod-now', 'pod-coverflow', 'vinyl', 'vu-meter', 'lineout-warning'}
SECTIONS = [   # (section, shot name prefixes or names)
    ('Home', ('home-', 'pins-', 'minibar', 'daily-mix', 'your-months', 'stats-', 'library-build', 'extras')),
    ('Control Center and volume', ('control-center', 'cc-', 'volume-page')),
    ('Now Playing', ('now-playing', 'np-', 'lyrics', 'cover-lookup', 'queue', 'signal-path', 'radio-np', 'song-')),
    ('Dialogs, banners and the keyboard', ('confirm-', 'message-', 'banner', 'undo-', 'keyboard-', 'wifi-password')),
    ('Empty pages', ('empty-',)),
    ('Library', ('coverflow', 'cf-', 'albums-', 'album-', 'artist', 'genres', 'songs', 'recent-', 'folders-', 'search', 'split-', 'multiselect')),
    ('Playlists', ('playlist',)),
    ('Radio, Podcasts, Audiobooks, Navidrome', ('radio', 'podcasts-', 'audiobooks-', 'subsonic-', 'scrobble-')),
    ('Equalizer', ('eq-',)),
    ('Settings', ('settings', 'sections-', 'mainmenu-', 'appearance', 'accent-', 'led-', 'battery-', 'wifi-', 'bluetooth-', 'software-update', 'update-', 'lineout-output', 'cards/')),
    ('Dark by nature (left as they are)', tuple(EXEMPT_SHOTS)),
]


def section(name):
    if name in EXEMPT_SHOTS: return SECTIONS[-1][0]
    for sec, keys in SECTIONS[:-1]:
        if any(name == k or name.startswith(k) for k in keys): return sec
    return 'Other'


def manual_shots():
    shots = {}
    for path in sorted(glob.glob(os.path.join(HERE, 'manual_shots_*.py'))):
        mod = importlib.import_module(Path(path).stem)
        shots.update(mod.SHOTS)
    return shots


def card_pages(work):
    """Every cards page of the tree (ui/m1plus_*.bin with a pod_scrollview), as preview_settings.draw_page draws it with its sample state."""
    import awtk_ui
    out = []
    for p in sorted(glob.glob(os.path.join(work, RAW, 'ui', 'm1plus_*.bin'))):
        key = Path(p).stem
        try: root = awtk_ui.parse(open(p, 'rb').read())
        except Exception: continue
        if any(w.name == 'pod_scrollview' for w in root.walk()) and any(w.name == 'label_title' for w in root.walk()): out.append(key)
    return out


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument('--build'); g.add_argument('--tree')
    ap.add_argument('--out', default=str(OUT)); ap.add_argument('--dark', action='store_true', help='draw Black instead (the same names), for a side by side')
    ap.add_argument('--scale', type=int, default=2); ap.add_argument('--accent', default='neutral', choices=palette.ACCENTS, help='the accent set as the player has it')
    ap.add_argument('--verify', action='store_true', help='also say which images the model (tools/palette.py) draws differently from the payload')
    ap.add_argument('--check', action='store_true', help='then the automatic look check over the pictures (tools/preview/light_check.py): exit 1 on a finding not waived')
    ap.add_argument('names', nargs='*')
    a = ap.parse_args()
    work = str(workflow.build_dir(a.build) / 'tree') if a.build else a.tree
    workflow.validate_tree(work, current=False)
    out = Path(a.out); out.mkdir(parents=True, exist_ok=True)
    acc = palette.ACCENTS.index(a.accent)
    STATE['bg'], STATE['accent'] = ('black' if a.dark else 'light'), acc
    REAL.append(Real(work, light=not a.dark, accent=acc))
    install(work)
    import preview_manual as PM, preview_settings as PS
    ctx = PM.Ctx(work)
    jobs = [(n, (lambda f: lambda: PM.finish(f(ctx), getattr(f, 'tall', False)))(f)) for n, f in sorted(manual_shots().items())]
    import light_extra as LX
    jobs += [(n, (lambda f: lambda: PM.finish(f(ctx), False))(f)) for n, f in LX.SHOTS.items()]
    jobs += [('cards/' + k, (lambda k: lambda: ctx.bar(PS.draw_page(ctx.s, k)))(k)) for k in card_pages(work)]
    index, failed = [], []
    for name, fn in jobs:
        if a.names and not any(name == x or name.startswith(x) for x in a.names): continue
        STATE['on'] = (not a.dark or acc) and name not in EXEMPT_SHOTS
        STATE['follow'] = name in BAR_FOLLOWS
        STATE['job'] = name; STATE['texts'] = []
        import preview_nowplaying as NPS   # (another preview, imported on the way, may have put a real title in Now Playing's sample: made-up ones every time)
        NPS.SAMPLE.update({'scrlabel_title': 'Harbor Lights', 'scrlabel_artist': 'Ada Vale', 'label_album': 'Album: Paper Rooms'})
        try: im = fn().convert('RGB')
        except Exception:
            traceback.print_exc(); failed.append(name); continue
        finally: STATE['on'] = False
        if a.scale > 1: im = im.resize((im.width * a.scale, im.height * a.scale), Image.NEAREST)
        f = name.replace('/', '-') + '.png'
        im.save(out / f, optimize=True)
        index.append({'name': name, 'section': section(name), 'file': f, 'exempt': name in EXEMPT_SHOTS, 'scale': a.scale, 'texts': STATE.pop('texts', [])})
    (out / 'index.json').write_text(json.dumps(index, indent=1))
    print(f'wrote {len(index)} pictures to {out}' + (f'; failed: {", ".join(failed)}' if failed else ''))
    if a.check:
        import light_check
        res, bad = light_check.check_dir(out), 0
        for n, fs in sorted(res.items()):
            for k, what, at, why in fs:
                if why: continue
                print(f'FAIL {n}: {k} at {at}: {what}'); bad += 1
        print(f'look check: {bad} finding(s) in {len(index)} pictures')
        if bad: sys.exit(1)
    if a.verify: print(f'{len(REAL[0].images)} images through the payload; the model differs on {len(REAL[0].differ)}: {REAL[0].differ[:20]}')


if __name__ == '__main__':
    main()
