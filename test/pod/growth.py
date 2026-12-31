"""Long life: each page or effect repeated in one machine, its state counted at repeat 20 and at repeat 200: the blocks of memory it holds, its widget timers, its main-loop timers
(armed less removed), the files and descriptors it has open and the pictures it keeps. Nothing may grow between the two counts. One section per effect (each its own process). Widget timers are run until they end, as the main loop would run them; main-loop timers are only counted (armed per repeat), since the harness never
runs them."""
from harness import *   # noqa: F401,F403  (test/patch.py initialises the harness before loading a module)
import struct

N0, N1 = 20, 200
LOW = False   # low_tests: every effect again with no memory to be had (calloc, bitmaps and snapshots refused), fewer repeats


class Count:
    """What a machine's payload holds, from every call it made since the count started (m.call wrapped)."""

    def __init__(self, m):
        self.m, self.live, self.closes, self.adds, self.removes, self.idles, self.armed = m, {}, 0, 0, 0, 0, {}
        inner = m.call

        def call(*a, **k):
            try:
                return inner(*a, **k)
            finally:
                self.eat(m.calls)
        m.call = call

    def eat(self, calls):
        for c in calls:
            n = c[0]
            if n == 'calloc' and c[2]: self.live[c[2]] = c[1]
            elif n == 'free': self.live.pop(c[1], None)
            elif n == 'fclose': self.closes += 1
            elif n == 'timer_add': self.adds += 1; self.armed[c[1]] = self.armed.get(c[1], 0) + 1
            elif n == 'timer_remove': self.removes += 1
            elif n == 'idle_queue': self.idles += 1

    def now(self):
        m = self.m
        return {'blocks': len(self.live), 'bytes': sum(self.live.values()), 'widget timers': len(m.wtimers), 'timers': self.adds - self.removes, 'idles': self.idles,
                'files': getattr(m, 'fopen_ok', 0) - self.closes, 'fds': len(getattr(m, 'fds', {})), 'dirs': len(getattr(m, 'open_dirs', {})), 'pictures': len(m.bitmaps)}


def drain(m, rounds=400):
    """Every widget timer run, the clock stepping a frame each round, until it answers RET_REMOVE (as the main loop would; a self-ending timer is not a leak)."""
    for _ in range(rounds):
        if not m.wtimers: return
        m.clock += 16
        for i, (w, cb, _ms) in list(m.wtimers.items()):
            if i not in m.wtimers: continue
            e = m.alloc(0x60); m.u.mem_write(e, bytes(0x60)); m.setword(e + O['TIMER_CTX'], w)
            if m.call(cb, a0=e, count=400000000) == O['RET_REMOVE']: m.wtimers.pop(i, None)


def grows(ctx, name, make, cycle):
    """make() -> machine; cycle(m, k) one repeat. Counts at N0 and N1 must be equal (idle calls are one-shot: they may only not be queued by an effect)."""
    Machine.SCRATCH_SIZE = 0x4000000
    try:
        m = make(); m.reuse_heap = True; c = Count(m)
        n0, n1 = (5, 30) if LOW else (N0, N1)
        if LOW: m.calloc_fail, m.bitmap_ok, m.snapshot_fail = True, False, True
        a = None
        for k in range(1, n1 + 1):
            cycle(m, k); drain(m)
            if k == n0: a = c.now()
        b = c.now()
    finally:
        Machine.SCRATCH_SIZE = 0x100000
    grew = {k: (a[k], b[k]) for k in a if b[k] > a[k] and k != 'timers'}   # (main-loop timers: the harness never runs them, so one that ends itself is not seen ending; each page's destroy removes its own, tested in its module)
    names = {v: k for k, v in PSYMS.items()}
    print(f'  {name}{" (no memory)" if LOW else ""}: at {n0} {a}; at {n1} {b}')
    print(f'    timers armed: {{{", ".join(f"{names.get(f, hex(f))}: {n}" for f, n in sorted(c.armed.items(), key=lambda x: -x[1]))}}}; widget timers left: {sorted(names.get(v[1], hex(v[1])) for v in m.wtimers.values())}')
    ctx.expect(not grew and b['idles'] == 0, f'{name}{" (no memory)" if LOW else ""}: nothing grows from repeat {n0} to {n1} ({grew or "equal"}; {b})')


def album_tests(ctx):
    """An album opened from the grid, its page painted and scrolled, then Back (the page destroyed)."""
    AB = sibling('albumpage')
    def cycle(m, k):
        AB.open_album(m); AB.paint(m); AB.scroll_to(m, 200); AB.paint(m)
        m.call(PSYMS['ab_on_destroy'], count=4000000)
    grows(ctx, 'album page', AB.album_machine, cycle)


def coverflow_tests(ctx):
    """Cover Flow opened (Home's pin opens the same page), the shelf dragged and settled, then closed."""
    def make(): return cover_machine(albums=12)
    def cycle(m, k):
        m.call(PSYMS['coverflow_open'], count=5000000)
        m.touch('down', 200, t=1000); m.touch('move', 120, t=1016); m.touch('move', 40, t=1032); m.touch('up', 40, t=1048); m.settle()
        m.call(PSYMS['on_destroy'], count=2000000)
    grows(ctx, 'Cover Flow', make, cycle)


def cc_tests(ctx):
    """Control Center opened over a page (the backdrop blurred), page 2 swiped to and back, a tap on the grabber, then closed."""
    PT = sibling('pdtiles')
    W, H = 320, 480
    def make():
        m = PT.FrostPD(pages=True)
        hl = m.alloc(0x80); m.u.mem_write(hl, bytes(0x80)); m.setword(m.wm + PT.CF['WM_HIGHLIGHTER'], hl)
        img = hl + PT.CF['HL_IMG']; m.hl_img = img
        data = m.alloc(W * H * 2); m.setword(img, W); m.setword(img + 4, H); m.setword(img + 8, W * 2); m.setword(img + PT.CF['BITMAP_DATA'], data)
        m.u.mem_write(img + O['BITMAP_FORMAT'], struct.pack('<H', O['BITMAP_BGR565']))
        return m
    def ev(m, kind, x, y):
        fn, c = m.bound[(m.dlg, O[kind])]
        e = m.alloc(0x30); m.u.mem_write(e, bytes(0x30)); m.setword(e, O[kind]); m.setword(e + 0x18, x); m.setword(e + 0x1c, y)
        m.clock += 16; m.call(fn, a0=c, a1=e, count=2000000)
    def cycle(m, k):
        m.open()
        fn = m.bound.get((m.dlg, O['EVT_BEFORE_PAINT']))
        if fn: m.call(fn[0], a0=fn[1], a1=0, count=200000000)
        for path in ([(250, 100), (200, 100), (100, 100)], [(100, 100), (200, 100), (300, 100)], [(160, 330)]):
            ev(m, 'EVT_POINTER_DOWN_BEFORE', *path[0])
            for p in path[1:]: ev(m, 'EVT_POINTER_MOVE_BEFORE', *p)
            ev(m, 'EVT_POINTER_UP_BEFORE', *path[-1])
            m.run_wtimers(600, PSYMS.get('pd_slide_tick', 0))
        PT.destroyed(m)   # (every destroy handler: the pull-down's and the glass's)
    grows(ctx, 'Control Center', make, cycle)


def volume_tests(ctx):
    """The Volume drawer on glass opened by the status bar tap, slid in, dragged up and closed; then opened and closed by the tap below its rows; each window destroyed."""
    V = sibling('volume')
    DOWN, MOVE, UP = O['EVT_POINTER_DOWN_BEFORE'], O['EVT_POINTER_MOVE_BEFORE'], O['EVT_POINTER_UP_BEFORE']
    def make():
        m = V.GVM(); m.with_sysbar(); return m
    def frames(m):
        for _ in range(40):
            if V.NAME not in m.names_(): break
            m.clock += 16
            if m.call(PSYMS['vd_frame'], a0=0, count=4000000) == O['RET_REMOVE']: break
    def gone(m, w):
        m.dying.append(w); m.settle()
    def cycle(m, k):
        m.tap(); w = m.win; frames(m)
        V.pointer(m, DOWN, 160, 330)
        for y in (300, 250, 200): m.clock += 30; V.pointer(m, MOVE, 160, y)
        V.pointer(m, UP, 160, 200); frames(m); gone(m, w)
        m.tap(); w = m.win; frames(m)
        V.pointer(m, DOWN, 160, 30 + O['VD_PANEL_H'] + 4); V.pointer(m, UP, 160, 30 + O['VD_PANEL_H'] + 4); frames(m)
        if V.NAME in m.names_(): m.stack.remove(next(e for e in m.stack if e[1] == w)); m.sync()
        gone(m, w)
    grows(ctx, 'Volume drawer', make, cycle)


def keys_tests(ctx):
    """The key effects: the side keys' Symbol tab and the wheel's notches, pressed and turned, each effect run to its end."""
    KR = sibling('keyripple')
    def cycle(m, k):
        KR.key(m, (KR.PREV, KR.PLAY, KR.NEXT)[k % 3]); KR.wheel(m, k & 1); KR.wheel(m, 1)
    grows(ctx, 'key effects', KR.setup, cycle)


def sheet_tests(ctx):
    """The song sheet opened by a row's "..." and closed by its scrim, then by the window going behind another."""
    RM = sibling('rowmenu')
    def make(): return RM.songs(plain=True)
    def cycle(m, k):
        RM.SG.tap(m, 288, RM.SG.TOP + 30); RM.SG.click(m, 'rm_scrim')
        RM.SG.tap(m, 288, RM.SG.TOP + 30); m.call(PSYMS['sg_on_bg'], a0=0, a1=0, count=900000000); m.call(PSYMS['sg_on_fg'], a0=0, a1=0, count=900000000)
    grows(ctx, 'song sheet', make, cycle)


def theme_tests(ctx):
    """Black, Tinted, Light and Light Auto and every accent, chosen in turn (each saved and applied at once)."""
    PL = sibling('palette')
    def make(): return PL.LM(hook=True)
    def cycle(m, k):
        m.call(PSYMS['pal_bg_set'], a0=k % 4, count=2000000)
        m.call(PSYMS['pal_accent_set'], a0=k % 10, count=2000000)
    grows(ctx, 'theme and accent', make, cycle)


def turn_tests(ctx):
    """Next and Previous on Now Playing: the old cover kept, the slide run to its end, the picture freed; every tenth repeat the page is closed and opened again."""
    NP = sibling('nowplaying')
    S, P2 = O['NP_ART'], '/tmp/coverpic.jpg'
    half = bytes([255, 0, 0, 255]) * 8 + bytes([0, 0, 255, 255]) * 8
    def make():
        m = NP.NowMachine(); m.motion = True; m.page(); m.widget('btn_prev'); m.src(2); m.jpeg(P2, pix=half, size=(4, 4)); m.screen(1)
        m.recs = [m.record(title=f'Sample {i}', album='AB'[i % 2], rid=i + 1) for i in range(3)]
        m.play(m.recs, 0); m.init(); m.clock = 5000
        lcd = m.alloc(0x200); m.u.mem_write(lcd, bytes(0x200))
        for off, v in ((O['LCD_BEGIN'], 0x6a0000), (O['LCD_W'], 320), (O['LCD_H'], 480)): m.setword(lcd + off, v)
        art = m.widgets['img_playcover']; m.setword(art + 8, S); m.setword(art + 0xc, S)
        cv = m.alloc(0x80); m.u.mem_write(cv, bytes(0x80)); m.u.mem_write(cv + O['CANVAS_ALPHA'], b'\xff')
        for off, v in ((O['CANVAS_OX'], O['NP_ART_X']), (O['CANVAS_OY'], 30 + O['NP_ART_Y']), (O['CANVAS_LCD'], lcd), (O['CANVAS_CLIP'], 0), (O['CANVAS_CLIP'] + 4, 0), (O['CANVAS_CLIP'] + 8, 319), (O['CANVAS_CLIP'] + 12, 479)): m.setword(cv + off, v)
        m.ev = m.alloc(0x40); m.u.mem_write(m.ev, bytes(0x40)); m.setword(m.ev + O['EVENT_PAINT_CANVAS'], cv); m.cv = cv
        return m
    def frame(m):
        m.setword(m.cv + O['CANVAS_OX'], O['NP_ART_X']); m.blits.clear()
        m.call(PSYMS['np_on_art_before'], a0=0, a1=m.ev, count=2000000); m.call(PSYMS['np_on_art_paint'], a0=0, a1=m.ev, count=20000000)
    def cycle(m, k):
        frame(m); m.call(PSYMS['np_keep_once'], a0=0, count=40000000)
        m.play(m.recs, k % 3)
        for _ in range(16): frame(m); m.clock += 25
        m.run_wtimers(64, PSYMS['np_fade_tick']); m.tick()
        if k % 10 == 0:
            m.call(PSYMS['np_on_destroy'], a0=NP.WIN, a1=0, count=6000000); m.init()
    grows(ctx, 'Next / Previous', make, cycle)


def minibar_tests(ctx):
    """The mini player on Home: a new track and its cover, the card tapped (Now Playing opens), Home closed and started again."""
    MB = sibling('minibar')
    def make():
        m = MB.BM(); m.setup(); return m
    def cycle(m, k):
        m.cover(artist=f'Artist {k % 7}', album=f'Album {k % 7}'); m.track(title=f'Sample {k}', artist=f'Artist {k % 7}', album=f'Album {k % 7}', path=f'/mnt/mmc/a/{k % 7}.flac')
        m.tick(); m.click('pod_mb_card')
        m.call(PSYMS['mb_on_destroy'], a0=MB.WIN, a1=0); m.start(); m.first()
    grows(ctx, 'mini player', make, cycle)


def search_tests(ctx):
    """Search opened over a library of 600 songs, two queries typed, then closed (the lists' rows, copies and covers)."""
    SE = sibling('search')
    songs = [(f'Sample {i}', f'Artist {i % 40}', f'Album {i % 90}') for i in range(600)]
    def make(): return SE.page_machine(songs, [f'Artist {i}' for i in range(40)], [(f'Album {i}', f'Artist {i % 40}') for i in range(90)])
    def cycle(m, k):
        m.call(PSYMS['search_open'], count=40000000); SE.settle(m)
        SE.typed(m, 'sam'); SE.typed(m, f'{k % 10}')
        m.call(PSYMS['se_on_destroy'], count=2000000)
    grows(ctx, 'Search (600 songs)', make, cycle)


def low_tests(ctx):
    """Every effect above with no memory to be had: each falls back (no crash, no picture, nothing held) and repeating it holds nothing more."""
    global LOW
    LOW = True
    try:
        for f in (album_tests, coverflow_tests, cc_tests, volume_tests, keys_tests, sheet_tests, theme_tests, turn_tests, minibar_tests, search_tests): f(ctx)
    finally:
        LOW = False


def big_tests(ctx):
    """Search over a very large library (20000 songs, 900 artists, 2500 albums): opened, typed, closed, repeated."""
    SE = sibling('search')
    songs = [(f'Sample {i}', f'Artist {i % 900}', f'Album {i % 2500}') for i in range(20000)]
    def make(): return SE.page_machine(songs, [f'Artist {i}' for i in range(900)], [(f'Album {i}', f'Artist {i % 900}') for i in range(2500)])
    def cycle(m, k):
        m.call(PSYMS['search_open'], count=400000000); SE.settle(m)
        SE.typed(m, 'sam'); SE.typed(m, f'{k % 10}')
        m.call(PSYMS['se_on_destroy'], count=20000000)
    global N0, N1
    N0, N1 = 2, 6
    try:
        grows(ctx, 'Search (20000 songs)', make, cycle)
    finally:
        N0, N1 = 20, 200


SECTIONS = [album_tests, coverflow_tests, cc_tests, volume_tests, keys_tests, sheet_tests, theme_tests, turn_tests, minibar_tests, search_tests, low_tests, big_tests]
