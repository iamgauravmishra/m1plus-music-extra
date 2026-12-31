"""The lyrics page's head (patch/lyrhead.c, docs/modules/lyrics.md "Head"): the box under the head and the current line where it was, the head's texts and visibility, the big cover drawn
from its place into the small one as far as the slide view has gone (and only then), the cover widget skipped for those paints and put back, the fallbacks, and stock's slide view's own
offset sign (a swipe to the next page is a negative offset)."""
from harness import *   # noqa: F401,F403  (test/patch.py initialises the harness before loading a module)
import struct
import mod_nowplaying as mn

lyrics = sibling('lyrics')

PIC_PX = 0xff3c6e96   # the kept picture's colour (r 0x96, g 0x6e, b 0x3c)
HEAD = ('np_lh_art', 'np_lh_title', 'np_lh_artist')
ART, CUT, VH, ANC = O['LH_ART'], O['LH_CUT'], O['LY_VIEW_H'], O['LY_ANCHOR']
REC = dict(title='Sample Title', artist='Sample Artist', album='Sample Album', path='/mnt/mmc/Sample Artist/05 Sample Title.flac', name='05 Sample Title.flac')


class HeadMachine(lyrics.LyMachine):
    """The lyrics machine with the info page's header (np_header runs), the slide view, the head's widgets and a kept cover picture (np_cover_pic stubbed: nowplaying.py tests the real one)."""

    def __init__(self, head=True, rec=True, pic=True):
        super().__init__(lyrics.SONG)
        self.mem_geometry = True
        self.info_page({}, True)
        self.sv, self.art = self.widgets['slide_view'], self.widgets['img_playcover']
        self.setword(self.sv + 8, 320)
        for k, v in enumerate((28, 28, 264, 264)): self.setword(self.art + 4 * k, v)
        self.u.mem_write(self.art + O['WIDGET_OPACITY'], b'\xff')
        if head:
            for n in HEAD: self.widget(n)
        if rec: Machine.play(self, [self.record(**REC)], 0)   # (LyMachine's play is the position)
        self.pic = 0
        if pic:   # a kept picture as Now Playing makes it: RGBA8888, 264 square, one opaque colour (corners not cut: each test cuts what it needs)
            self.pic = self.alloc(0x60); self.u.mem_write(self.pic, bytes(0x60)); self.pic_data = self.malloc(264 * 264 * 4)
            self.setword(self.pic, 264); self.setword(self.pic + 4, 264); self.setword(self.pic + 0x10, 264 * 4); self.setword(self.pic + 0x14, self.pic_data)
            self.u.mem_write(self.pic + O['BITMAP_FORMAT'], struct.pack('<H', O['BITMAP_RGBA8888']))
            self.u.mem_write(self.pic_data, struct.pack('<I', PIC_PX) * (264 * 264))
        self.pic_r = O['NP_ART_R']
        self.handlers[PSYMS['np_cover_pic']] = 'np_cover_pic'
        if 'np_cover_pic_r' in PSYMS: self.handlers[PSYMS['np_cover_pic_r']] = 'np_cover_pic_r'   # (none in a payload that does not call it)

    def _hook(self, u, address, size, _):
        name = self.handlers.get(address, '')
        if name in ('np_cover_pic', 'np_cover_pic_r'):
            u.reg_write(UC_MIPS_REG_V0, self.pic if name == 'np_cover_pic' else self.pic_r); u.reg_write(UC_MIPS_REG_PC, u.reg_read(UC_MIPS_REG_RA)); return
        super()._hook(u, address, size, _)

    def pic_of(self, blit):
        """The picture a blit drew, as rows of 0xAABBGGRR words (its source rectangle out of its bitmap)."""
        b, (sx, sy, sw, sh), _ = blit
        data, ll = self.word(b + 0x14), self.word(b + 0x10)
        return [list(struct.unpack(f'<{sw}I', self.u.mem_read(data + (sy + y) * ll + sx * 4, sw * 4))) for y in range(sh)]

    def paint(self, value, xoff):
        """One paint of the slide view at a page and an offset: what was drawn (bitmap, src, dst) and the cover's opacity during it."""
        self.props[(self.sv, 'value')], self.props[(self.sv, 'xoffset')] = value, xoff & 0xffffffff
        e = self.alloc(0x40); self.u.mem_write(e, bytes(0x40)); cv = self.alloc(0x40); self.u.mem_write(cv, bytes(0x40)); self.setword(e + O['EVENT_PAINT_CANVAS'], cv)
        self.setword(cv + O['CANVAS_OX'], 7); self.setword(cv + O['CANVAS_OY'], 30)   # the slide view's origin on the screen: canvas_draw_image adds it, so the rectangles are the slide view's own
        self.blits = []
        fn, ctx = self.bound[(self.sv, O['EVT_BEFORE_PAINT'])]; self.call(fn, a0=ctx, a1=e, count=400000)
        during = self.u.mem_read(self.art + O['WIDGET_OPACITY'], 1)[0]
        fn, ctx = self.bound[(self.sv, O['EVT_AFTER_PAINT'])]; self.call(fn, a0=ctx, a1=e, count=400000)
        return self.blits, during, self.u.mem_read(self.art + O['WIDGET_OPACITY'], 1)[0]


def geo(m, w): return tuple(m.props.get((w, k)) for k in ('x', 'y', 'w', 'h'))


def start_tests(ctx):
    expect = ctx.expect
    expect(CUT == O['LH_Y'] + ART + O['LH_GAP'] - O['LY_BOX_Y'] and (mn.LH_ART, mn.LH_X, mn.LH_Y) == (ART, O['LH_X'], O['LH_Y']) and (mn.LYR_Y, mn.LYR_H) == (O['LY_BOX_Y'], VH),
           'the asset and the payload agree: the head\'s place and side, the box\'s asset place')
    m = HeadMachine(); m.init(); m.tick()
    expect(geo(m, m.box) == (O['LY_BOX_X'], O['LY_BOX_Y'] + CUT, O['LY_W'], VH - CUT), f'np_lyrics starts under the head, LH_GAP below the small cover, and ends where it did ({geo(m, m.box)})')
    s = m.shown()
    cur = [v for k, v in s.items() if k == 'Line zero']
    expect(cur and cur[0][0] == ANC - CUT and O['LY_BOX_Y'] + CUT + cur[0][0] == O['LY_BOX_Y'] + ANC, f'the current line keeps its place on the screen (window y {O["LY_BOX_Y"] + ANC}) ({cur})')
    expect(all(m.props.get((m.widgets[n], 'visible')) == 1 for n in HEAD) and all(m.props.get((m.widgets[n], 'sensitive')) in (None, 0) for n in HEAD), 'the head is shown, and takes no touch')
    expect([m.texts.get(m.widgets[n]) for n in HEAD[1:]] == ['Sample Title', 'Sample Artist'], f'the title and the artist beside the small cover ({[m.texts.get(m.widgets[n]) for n in HEAD[1:]]})')
    m2 = HeadMachine(); m2.init()
    binds = [(c[1], c[2], c[3]) for c in m2.calls if c[0] == 'widget_on' and c[1] in (m2.sv, m2.widgets['np_lh_art']) and c[2] in (O['EVT_BEFORE_PAINT'], O['EVT_AFTER_PAINT'])]
    expect(binds == [(m2.widgets['np_lh_art'], O['EVT_AFTER_PAINT'], PSYMS['lh_on_cover']), (m2.sv, O['EVT_AFTER_PAINT'], PSYMS['lh_on_after']), (m2.sv, O['EVT_BEFORE_PAINT'], PSYMS['lh_on_before'])],
           f'the small cover paints itself; the slide view gets an after-paint, then a before-paint (no new touch handler) ({binds})')
    expect(not any(c[0] == 'widget_on' and c[2] in (O['EVT_POINTER_DOWN'], O['EVT_POINTER_MOVE'], O['EVT_POINTER_UP'], O['EVT_POINTER_DOWN_BEFORE'], O['EVT_POINTER_MOVE_BEFORE'])
                   and c[3] in (PSYMS['lh_on_before'], PSYMS['lh_on_after'], PSYMS['lh_on_cover']) for c in m2.calls), 'no gesture of its own')
    # no head in the asset: the page as before
    m = HeadMachine(head=False); m.init()
    expect(geo(m, m.box) == (None, None, None, None) and not any(c[0] == 'widget_on' and c[3] in (PSYMS['lh_on_before'], PSYMS['lh_on_after']) for c in m.calls),
           'an asset without the head: np_lyrics untouched, nothing bound')
    # spoken audio: the notes take the lyrics slot, the head hides and the cover does not shrink
    m = HeadMachine(); m.init()
    def header(title, artist, spoken):
        m.u.mem_write(STACK + 16, struct.pack('<i', spoken))   # (the fifth argument: on the stack)
        m.call(PSYMS['lh_header'], a0=0, a1=m.cstr(title), a2=m.cstr(artist), a3=0, count=2000000)
    header('Ep', 'Show', 1)
    expect(all(m.props.get((m.widgets[n], 'visible')) == 0 for n in HEAD), 'spoken audio: the head hides')
    blits, during, after = m.paint(0, -160)
    expect(not blits and during == 255, 'and a swipe moves the page as before (the cover is not taken off)')
    header('Song', 'Band', 0)
    expect(all(m.props.get((m.widgets[n], 'visible')) == 1 for n in HEAD) and m.texts.get(m.widgets['np_lh_title']) == 'Song', 'music again: shown, with its title')


def motion_tests(ctx):
    expect = ctx.expect
    m = HeadMachine(); m.init(); m.tick()
    for v, xo in ((0, 0), (1, 0), (2, 0), (0, 40), (2, 100), (1, -100)):
        blits, during, after = m.paint(v, xo)
        expect(not blits and during == 255 and after == 255, f'page {v}, offset {xo}: not between the cover and the lyrics, nothing drawn, the cover as it is')
    blits, during, after = m.paint(0, -160)
    expect(len(blits) == 1 and during == 0 and after == 255, f'half way from the cover page: the cover is skipped for the paint and put back, the kept picture drawn once ({blits}, {during}, {after})')
    side = 264 + int(((ART - 264) * 128 - 128) / 256)   # (C's division: towards zero)
    expect(blits[0][0] != m.pic and blits[0][1] == (0, 0, side, side) and blits[0][2][2] == blits[0][2][3] == side and blits[0][2][:2] == (28, 28),
           f'made at the side half way to LH_ART and drawn at that size (no scaling in the canvas), its top left corner staying on the head\'s (both at 28, 28) ({blits[0]})')
    sizes = [m.paint(0, -x)[0][0][2][2] for x in (32, 96, 160, 224, 288)]   # (the offsets from the lyrics page below are the same places: within a px of rounding)
    expect(sizes == sorted(sizes, reverse=True) and sizes[0] < 264 and sizes[-1] > ART, f'it follows the finger: smaller the further the page has gone ({sizes})')
    back = [m.paint(1, x)[0][0][2][2] for x in (288, 224, 160, 96, 32)]
    expect(all(abs(a - b) <= 1 for a, b in zip(back, sizes)), f'and back the same way from the lyrics page ({back})')
    m.setword(m.art, 46); m.setword(m.art + 4, 46); m.setword(m.art + 8, 228); m.setword(m.pic, 228); m.setword(m.pic + 4, 228)
    b = m.paint(0, -160)[0]
    expect(b and b[0][1][2] == b[0][2][2] and 228 > b[0][2][2] > ART and b[0][2][0] == 28 + (46 - 28) // 2, f'a paused (smaller) cover starts from its own place and side ({b})')
    m.setword(m.pic, 264)
    b, during, after = m.paint(0, -160)
    expect(not b and after == 255, 'a kept picture of another side: nothing drawn, the cover put back')
    # the small cover: drawn at rest, not while the big one is on its way into it
    m = HeadMachine(); m.init(); m.tick()
    m.setword(m.pic, 264)
    cover = m.widgets['np_lh_art']; fn, c = m.bound[(cover, O['EVT_AFTER_PAINT'])]
    e = m.alloc(0x40); m.u.mem_write(e, bytes(0x40)); cv = m.alloc(0x40); m.u.mem_write(cv, bytes(0x40)); m.setword(e + O['EVENT_PAINT_CANVAS'], cv)
    m.calls = []; m.call(fn, a0=c, a1=e, count=400000)
    rest = [x for x in m.calls if x[0] in ('canvas_draw_image', 'canvas_draw_image_ex')]
    m.props[(m.sv, 'value')], m.props[(m.sv, 'xoffset')] = 0, (-160) & 0xffffffff
    f, cc = m.bound[(m.sv, O['EVT_BEFORE_PAINT'])]; m.call(f, a0=cc, a1=e, count=400000)
    m.calls = []; m.call(fn, a0=c, a1=e, count=400000)
    moving = [x for x in m.calls if x[0] in ('canvas_draw_image', 'canvas_draw_image_ex')]
    f, cc = m.bound[(m.sv, O['EVT_AFTER_PAINT'])]; m.call(f, a0=cc, a1=e, count=400000)
    expect(rest and not moving, f'the small cover is drawn at rest, and not while the big one is on its way ({rest}, {moving})')
    # a paint whose after-paint never came: the next before-paint puts the cover back first
    m = HeadMachine(); m.init(); m.tick()
    e = m.alloc(0x40); m.u.mem_write(e, bytes(0x40)); cv = m.alloc(0x40); m.u.mem_write(cv, bytes(0x40)); m.setword(e + O['EVENT_PAINT_CANVAS'], cv)
    f, cc = m.bound[(m.sv, O['EVT_BEFORE_PAINT'])]
    m.props[(m.sv, 'value')], m.props[(m.sv, 'xoffset')] = 0, (-160) & 0xffffffff; m.call(f, a0=cc, a1=e, count=400000)
    m.props[(m.sv, 'xoffset')] = 0; m.call(f, a0=cc, a1=e, count=400000)
    expect(m.u.mem_read(m.art + O['WIDGET_OPACITY'], 1)[0] == 255, 'an after-paint that never came: the next paint at rest shows the cover again')
    # no kept picture: the page slides as before
    m = HeadMachine(pic=False); m.init(); m.tick()
    b, during, after = m.paint(0, -160)
    expect(not b and during == 255, 'no kept picture (none yet, a turn running): the cover slides with its page, as before')


def sign_tests(ctx):
    """Stock's slide view, run for real: a swipe to the left (to the next page) gives a negative xoffset, the sign lh_progress reads."""
    expect = ctx.expect
    m = lyrics.SlideMachine(lambda n: O['RET_OK'])
    m.setword(m.sv + lyrics.SV_ACTIVE, 0)
    flags, xoff = m.gesture([('d', 250, 200), ('m', 235, 201), ('m', 200, 202), ('m', 150, 203)])
    xs = xoff - (1 << 32) if xoff >= 1 << 31 else xoff
    expect(flags[0] == 1 and xs < 0, f'a swipe to the left from the cover page drags with a negative offset ({flags[0]}, {xs})')


def longlife_tests(ctx):
    """Sixty pages opened and closed, swipes, track changes: every picture made is freed by the page's close, no timer stays, the cover is never left hidden."""
    expect = ctx.expect
    m = HeadMachine(); m.reuse_heap = True; made, freed, kept = [], [], []   # (60: the emulated heap is the harness's limit, not the page's)
    def run(fn, **kw):
        m.call(fn, **kw); made.extend(c[1] for c in m.calls if c[0] == 'bitmap_create_ex' and len(c) > 2); freed.extend(c[1] for c in m.calls if c[0] == 'bitmap_destroy')
    for k in range(60):
        m.calls = []; m.init(); made.extend(c[1] for c in m.calls if c[0] == 'bitmap_create_ex' and len(c) > 2); freed.extend(c[1] for c in m.calls if c[0] == 'bitmap_destroy')
        for x in (-40, -160, -280, 0): m.paint(0, x)
        rec = dict(REC, title=f'Sample Title {k}', path=f'/mnt/mmc/Sample Artist/{k:03d} Sample Title.flac', name=f'{k:03d} Sample Title.flac')
        Machine.play(m, [m.record(**rec)], 0)
        run(PSYMS['lh_header'], a0=0, a1=m.cstr(rec['title']), a2=m.cstr('Sample Artist'), a3=1, count=4000000)
        run(PSYMS['np_on_destroy'], a0=lyrics.WIN, a1=0, count=6000000)
        kept.append(m.u.mem_read(m.art + O['WIDGET_OPACITY'], 1)[0])
    live = [b for b in m.bitmaps if b not in freed]
    expect(not [t for t in m.wtimers.values() if t[1] in (PSYMS['lh_on_before'], PSYMS['lh_on_after'])] and set(kept) == {255},
           f'60 pages with swipes and track changes: no timer of its own, the cover shown after every close ({set(kept)})')
    expect(len(made) >= 60 and len(live) <= 1, f'and no picture piles up ({len(made)} made): {len(live)} alive after 60 pages (the last page\'s state is cleared at close)')


def corner_fill(r):
    """patch/common.c m1_corner_fill: each pixel's coverage outside the arc, 8 x 8 samples."""
    c = 16 * r; t = []
    for y in range(r):
        for x in range(r):
            n = sum((2 * (x * 8 + i) + 1 - c) ** 2 + (2 * (y * 8 + j) + 1 - c) ** 2 > c * c for i in range(8) for j in range(8))
            t.append((n * 255 + 32) // 64)
    return t


def edge(px, a):
    r, g, b = px & 255, px >> 8 & 255, px >> 16 & 255
    r += (255 - r) * a // 255; g += (255 - g) * a // 255; b += (255 - b) * a // 255
    return (px & 0xff000000) | r | g << 8 | b << 16


def corner_tests(ctx):
    """The moving cover's corners and edge at every size: the radius on the screen goes evenly from the big cover's (NP_ART_R) to the small cover's LH_ART_R, the faint inside edge comes in with
    the way (the big cover has none, the small one has it), so the way starts as the big cover and ends as the head's own picture (mb_art: LH_ART_R corners and the edge). On the old code the
    kept picture was scaled by the canvas: its radius shrank with it (2 px at LH_ART) and the edge never came."""
    expect = ctx.expect
    m = HeadMachine(); m.init(); m.tick()
    R0, R1, EA = O['NP_ART_R'], O['LH_ART_R'], O['M1_EDGE_A']
    def mix(a, b, e): return a + int(((b - a) * e + (128 if b > a else -128)) / 256)
    bad, radii = [], []
    for x in range(8, 320, 24):
        p = x * 256 // 320
        blits = m.paint(0, -x)[0]
        if not blits: bad.append((x, 'nothing drawn')); continue
        b = blits[0]; d = mix(264, ART, p); r = min(mix(R0, R1, p), d // 2)
        if b[1] != (0, 0, d, d) or b[2][2:] != (d, d): bad.append((x, 'scaled', b)); continue
        pic = m.pic_of(b); tab = corner_fill(r); radii.append(r)
        for k in range(4):   # every corner pixel: the coverage of the radius for this size
            for yy in range(r):
                for xx in range(r):
                    a = pic[d - 1 - yy if k & 2 else yy][d - 1 - xx if k & 1 else xx] >> 24
                    if a != 255 - tab[yy * r + xx]: bad.append((x, 'corner', k, xx, yy, a, 255 - tab[yy * r + xx])); break
        mid, inner = pic[0][d // 2], pic[d // 2][d // 2]
        if mid != edge(PIC_PX, EA * p // 256) or inner != PIC_PX: bad.append((x, 'edge', hex(mid), hex(edge(PIC_PX, EA * p // 256)), hex(inner)))
    expect(not bad and radii == sorted(radii, reverse=True) and radii[0] == R0 and radii[-1] in (R1, R1 + 1) and all(a - b <= 1 for a, b in zip(radii, radii[1:])),
           f'at every size the corners are cut at the radius between NP_ART_R and LH_ART_R as far as the swipe has gone (a px at a time), the edge at M1_EDGE_A as far, the inside the picture\'s own ({bad[:3]}, radii {radii})')
    # the way's last moving frame against the picture shown at rest (mb_art, the head's own small cover): the same side, the same corner coverage, the same edge
    def look(pic, d):
        """A picture's side, its top left corner's alpha (LH_ART_R square) and how much its edge lifts it (the top row's middle against the inside, per channel)."""
        inner, mid = pic[d // 2][d // 2], pic[0][d // 2]
        lift = [((mid >> s_ & 255) - (inner >> s_ & 255)) * 255 // max(1, 255 - (inner >> s_ & 255)) for s_ in (0, 8, 16)]
        return d, [pic[yy][xx] >> 24 for yy in range(R1) for xx in range(R1)], lift
    last = m.paint(0, -319)[0]
    cover = m.widgets['np_lh_art']; fn, c = m.bound[(cover, O['EVT_AFTER_PAINT'])]
    e = m.alloc(0x40); m.u.mem_write(e, bytes(0x40)); cv = m.alloc(0x40); m.u.mem_write(cv, bytes(0x40)); m.setword(e + O['EVENT_PAINT_CANVAS'], cv)
    m.props[(m.sv, 'value')], m.props[(m.sv, 'xoffset')] = 1, 0
    m.blits = []; m.call(fn, a0=c, a1=e, count=4000000)
    rest = m.blits
    ok = last and rest and last[0][1][2] - ART in (0, 1) and rest[0][1] == (0, 0, ART, ART)
    if ok:
        (_, a0, l0), (_, a1, l1) = look(m.pic_of(last[0]), last[0][1][2]), look(m.pic_of(rest[0]), ART)
        ok = a0 == a1 == [255 - t for t in corner_fill(R1)] and all(abs(x - y) <= 2 for x, y in zip(l0, l1)) and min(l1) >= EA - 2
    expect(ok, f'the last moving frame is the picture at rest: LH_ART px (within a px of rounding), the same LH_ART_R corner coverage, the same edge ({last}, {rest})')


SECTIONS = [start_tests, motion_tests, corner_tests, sign_tests, longlife_tests]
