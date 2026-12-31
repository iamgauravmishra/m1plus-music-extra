"""Key effects (patch/keyripple.c, docs/modules/keyripple.md): the Symbol tab of the side keys and the wheel's notches. The view each paints in (where, how big, over what, insensitive), the
shapes and symbols drawn, one tab changed in place, the notches rolling a notch a step, their end (no timer left, the view hidden), what keeps them away (a dark screen, the kill switch, a window in
front of the page), Swap Prev / Next, Screen Rotation, and the side keys' handler (a tab at a key's first down, none at its repeats)."""
from harness import *   # noqa: F401,F403  (test/patch.py initialises the harness before loading a module)

KILL = '/mnt/mmc/m1plus-off'
PREV, PLAY, NEXT, VUP, VDOWN = (O[k] for k in ('KEY_PREV', 'KEY_PLAY_PAUSE', 'KEY_NEXT', 'KEY_VOL_UP', 'KEY_VOL_DOWN'))
H, SW = O['SCREEN_H'], O['SCREEN_W']
TW, TH, TMS, TIN, THOLD = O['KR_TAB_W'], O['KR_TAB_H'], O['KR_TAB_MS'], O['KR_TAB_IN_MS'], O['KR_TAB_HOLD_MS']
YS = {PREV: O['KR_Y_PREV'], PLAY: O['KR_Y_PLAY'], NEXT: O['KR_Y_NEXT']}
WY, NW, NH, GAP = O['KR_Y_WHEEL'], O['KR_NOTCH_W'], O['KR_NOTCH_H'], O['KR_NOTCH_GAP']
NLIFE = O['KR_NOTCH_HOLD_MS'] + O['KR_NOTCH_OUT_MS']
WHITE = 0xffffff


def setup(lit=True, kill=False, front=True, rot=0, playing=False):
    """A page in front (the top main window, the top window unless front is False), the screen lit or dark, the real effects (the page tests stub them)."""
    m = Machine()
    for sym in ('kr_key', 'kr_wheel'): dict.pop(m.handlers, PSYMS[sym], None)
    if kill: m.fs[KILL] = b''
    m.win = m.alloc(0x80)
    m.top_main = m.win
    m.top_window = m.win if front else m.alloc(0x80)
    m.screen(lit)
    m.play_status = O['MB_PLAYING'] if playing else O['MB_PAUSED']
    m.u.mem_write(pod.DATA['ROTATEMODE'][0], struct.pack('<i', rot))
    return m


def views(m): return [c[1] for c in m.calls if c[0] == 'view_create' and c[1]]
def key(m, k, swapped=0): m.call(PSYMS['kr_key'], a0=k, a1=swapped, count=4000000); return views(m)
def wheel(m, up): m.call(PSYMS['kr_wheel'], a0=up, count=4000000); return views(m)
def rect(m, v): return tuple(m.props.get((v, k)) for k in ('x', 'y', 'w', 'h'))
def anims(m): return [t for t in m.wtimers.values() if t[1] == PSYMS['kr_anim']]
def s32(v): return v - (1 << 32) if v >= 1 << 31 else v


def paint(m, v, ms=0):
    """The view's paint ms later: its fills (colour, x, y, w, h)."""
    m.clock += ms
    m.fills = []
    e = m.alloc(0x40); m.u.mem_write(e, bytes(0x40)); m.setword(e + O['EVENT_PAINT_CANVAS'], 0x22220000)
    m.call(m.bound[(v, O['EVT_BEFORE_PAINT'])][0], a0=v, a1=e, count=40000000)
    return [(c, s32(x), s32(y), w, h) for c, x, y, w, h in m.fills]


def inside(f, w, h): return all(0 <= x and x + fw <= w and 0 <= y < h and fh == 1 for _, x, y, fw, fh in f)
def white(f): return [x for x in f if x[0] & WHITE == WHITE and x[0] >> 24]
def rows(f):
    out = {}
    for _, x, y, w, _ in f: out.setdefault(y, []).append((x, x + w))
    return {y: sorted(v) for y, v in out.items()}


def arrow(f, cy):
    """The symbol's way from its white fills on the middle rows: 'right' (spans share their left end), 'left' (their right end), 'pause' (two spans a row), None."""
    r = rows(white(f))
    mid = [r[y] for y in range(cy - 6, cy + 6) if y in r]
    if not mid: return None
    if all(len(s) >= 2 and s[-1][0] - s[0][1] >= 2 for s in mid if len(s) > 1) and max(len(s) for s in mid) >= 2 and all(len(s) <= 4 for s in mid):
        gaps = [s for s in mid if len(s) >= 2 and any(b[0] - a[1] >= 3 for a, b in zip(s, s[1:]))]
        if len(gaps) == len(mid) and len({s[0][0] for s in mid}) == 1 and len({s[-1][1] for s in mid}) == 1: return 'pause'
    lefts, rights = {s[0][0] for s in mid}, {s[-1][1] for s in mid}
    return 'right' if len(lefts) <= 2 and len(rights) > 2 else 'left' if len(rights) <= 2 and len(lefts) > 2 else None


def view_tests(ctx):
    expect = ctx.expect
    m = setup()
    vs = key(m, PREV)
    v = vs[0] if vs else 0
    expect(len(vs) == 1 and m.parent.get(v) == m.win and m.props.get((v, 'sensitive')) == 0 and m.props.get((v, 'visible')) == 1,
           f'a press on a lit screen: one view on the page, insensitive (touches pass to the page), shown ({vs})')
    expect(rect(m, v) == (0, YS[PREV] - TH // 2, TW, TH), f'only the tab\'s spot: KR_TAB_W x KR_TAB_H at the left edge, level with the previous key ({rect(m, v)})')
    expect(anims(m) == [(v, PSYMS['kr_anim'], O['M1_FADE_MS'])], f'one frame timer on the view ({anims(m)})')
    f0 = paint(m, v, 0)
    expect(not f0, f'at the press the tab is still under the edge ({len(f0)} fills)')
    f = paint(m, v, TIN // 2)
    expect(f and inside(f, TW, TH) and max(x + w for _, x, _, w, _ in f) < TW, 'half way out: drawn inside the view, not yet at its full width')
    full = paint(m, v, TIN)
    tab = [x for x in full if x[0] & 0xffffff == O['KR_TAB_RGB']]
    expect(inside(full, TW, TH) and tab and max(x + w for _, x, _, w, _ in tab) == TW and {x[0] >> 24 for x in tab if x[3] > 2} == {O['KR_TAB_A']},
           f'out: the dark tab reaches KR_TAB_W from the edge, #2C2C32 at KR_TAB_A ({sorted({x[0] >> 24 for x in tab})})')
    mid = rows(tab).get(TH // 2, [])
    top = rows(tab).get(0, [])
    expect(mid and mid[0][0] == 0 and top and top[-1][1] < TW - 10, f'its outer end round (the middle row full, the top row short) ({mid}, {top})')
    acc = [x for x in full if x[0] >> 24 == 255 and x[0] & WHITE != WHITE and x[0] & 0xffffff != O['KR_TAB_RGB']]
    expect(acc and max(x + w for _, x, _, w, _ in acc) <= O['KR_BAR_W'] - O['KR_BAR_HID'] + 1 and min(y for _, _, y, _, _ in acc) >= (TH - O['KR_BAR_H']) // 2 - 1,
           f'the accent bar at the edge, KR_BAR_H tall ({sorted({(x, y) for _, x, y, _, _ in acc})[:3]})')
    expect(arrow(full, TH // 2) == 'left', f'Previous: the symbol points left ({arrow(full, TH // 2)})')
    calls = []
    for _ in range(3): m.calls = []; m.run_wtimers(O['M1_FADE_MS'], PSYMS['kr_anim']); calls += m.calls
    inv = {c[1] for c in calls if c[0] == 'widget_invalidate_force'}
    expect(inv == {v}, f'each frame repaints the view alone ({inv})')
    n = m.run_wtimers(TMS * 2, PSYMS['kr_anim'])
    expect(not anims(m) and m.props.get((v, 'visible')) == 0 and n <= TMS // O['M1_FADE_MS'] + 2, f'the tab back after KR_TAB_MS: the timer goes, the view is hidden ({n} frames)')
    expect(not paint(m, v), 'and paints nothing')
    expect(key(m, NEXT) == [] and m.props.get((v, 'visible')) == 1 and rect(m, v)[1] == YS[NEXT] - TH // 2, 'the next press reuses the view, moved to that key, and shows it')
    expect(arrow(paint(m, v, TIN + 50), TH // 2) == 'right', 'Next: the symbol points right')
    other = m.alloc(0x80); m.top_main = m.top_window = other
    vs = key(m, PREV)
    expect(len(vs) == 1 and m.parent.get(vs[0]) == other and ('widget_destroy', v) in [c[:2] for c in m.calls],
           'a press over another page: the old view is destroyed, a new one made there')


def one_tab_tests(ctx):
    """Fast presses keep one tab: the same key again keeps it out and restarts its hold; another key moves it there."""
    expect = ctx.expect
    m = setup()
    v = key(m, NEXT)[0]
    paint(m, v, TIN + 100)
    key(m, NEXT)
    f = paint(m, v, 0)
    expect(f and max(x + w for _, x, _, w, _ in f) == TW and len(anims(m)) == 1, 'the same key while it is out: still out, the one timer')
    m.clock += THOLD - TIN - 50   # (out again: its hold runs from KR_TAB_IN_MS)
    expect(paint(m, v, 0) and max(x + w for _, x, _, w, _ in paint(m, v, 0)) == TW, 'its hold started again at the second press')
    m.clock += (TMS - THOLD) // 2
    back = max(x + w for _, x, _, w, _ in paint(m, v, 0))
    key(m, NEXT); again = max(x + w for _, x, _, w, _ in paint(m, v, 0))
    later = max(x + w for _, x, _, w, _ in paint(m, v, 40))
    expect(back < TW and again == back and later > again, f'pressed while going back in: on out from where it is, no jump ({back}, {again}, {later})')
    made = key(m, PREV); seen = [c[:2] for c in m.calls if c[0] in ('widget_invalidate_force', 'widget_move')]
    expect(rect(m, v)[1] == YS[PREV] - TH // 2 and not paint(m, v, 0) and not made, 'another key: the tab moves to it and comes out from the edge there')
    expect(seen[:2] == [('widget_invalidate_force', v), ('widget_move', v)], f'its old spot repainted before the move ({seen})')


def symbol_tests(ctx):
    expect = ctx.expect
    for playing, want in ((True, 'pause'), (False, 'right')):
        m = setup(playing=playing)
        v = key(m, PLAY)[0]
        got = arrow(paint(m, v, TIN + 20), TH // 2)
        expect(rect(m, v)[1] == YS[PLAY] - TH // 2 and got == want, f'play / pause {"while playing: pause" if playing else "while paused: play"} ({got})')


def wheel_tests(ctx):
    expect = ctx.expect
    m = setup()
    vs = wheel(m, 1)
    v = vs[0] if vs else 0
    expect(len(vs) == 1 and rect(m, v) == (SW - NW, WY - NH // 2, NW, NH), f'a wheel step: a view KR_NOTCH_W x KR_NOTCH_H at the right edge around the wheel ({rect(m, v)})')
    f = paint(m, v, O['KR_NOTCH_IN_MS'] + 10)
    expect(f and inside(f, NW, NH) and max(x + w for _, x, _, w, _ in f) == NW, 'the notches grow from the right edge, inside the view')
    accent = lambda f: [y for c, x, y, w, _ in f if c >> 24 > 128 and c & WHITE != WHITE]
    def centre(f):
        a = accent(f); return (min(a) + max(a) + 1) / 2 if a else None
    c0 = centre(f)
    expect(c0 is not None and abs(c0 - NH / 2) <= GAP / 2 + 1, f'the middle notch in the accent ({c0})')
    for _ in range(15): m.run_wtimers(O['M1_FADE_MS'], PSYMS['kr_anim'])
    f = paint(m, v, 0); c1 = centre(f)
    whites = [c >> 24 for c, *_ in white(f)]
    expect(c1 is not None and abs(c1 - NH / 2) <= GAP / 2 + 1 and whites and max(whites) <= O['KR_NOTCH_A'] + 1,
           f'one step up rolled the column one notch: the accent notch in the middle again, the others white, fainter ({c1}, {max(whites) if whites else None})')
    for up, way in ((1, -1), (0, 1)):
        m = setup(); v = wheel(m, up)[0]
        before = centre(paint(m, v, 60))
        m.run_wtimers(O['M1_FADE_MS'], PSYMS['kr_anim']); after = centre(paint(m, v, 0))
        expect(None not in (before, after) and way * (after - before) >= 3, f'volume {"up: the column starts up" if up else "down: down"} the screen ({before}, {after})')
    m = setup(); v = wheel(m, 1)[0]
    for i in range(8): m.clock += 120; wheel(m, i % 2)
    expect(len(anims(m)) == 1 and m.props.get((v, 'visible')) == 1, 'steps one after another: the one view and timer')
    n = m.run_wtimers(NLIFE * 3, PSYMS['kr_anim'])
    expect(not anims(m) and m.props.get((v, 'visible')) == 0 and n <= NLIFE // O['M1_FADE_MS'] + 3, f'after the last step, gone in KR_NOTCH_HOLD_MS + KR_NOTCH_OUT_MS: no timer, the view hidden ({n})')
    m = setup(rot=1); v = wheel(m, 0)[0]
    expect(rect(m, v) == (0, H - WY - NH // 2, NW, NH), f'Screen Rotation: the wheel\'s notches at the left edge, mirrored ({rect(m, v)})')
    f = paint(m, v, O['KR_NOTCH_IN_MS'] + 10)
    expect(f and min(x for _, x, _, _, _ in f) == 0 and inside(f, NW, NH), 'growing from the left edge there')


def guard_tests(ctx):
    expect = ctx.expect
    for what, kw in (('a dark screen', dict(lit=False)), ('the kill switch', dict(kill=True)), ('a dialog in front of the page', dict(front=False))):
        m = setup(**kw)
        expect(not key(m, PLAY) and not m.wtimers, f'{what}: no tab')
        expect(not wheel(m, 1) and not m.wtimers, f'{what}: no notches')
    m = setup(); m.create_fail = {'view_create'}
    expect(not key(m, PLAY) and not m.wtimers, 'no view: nothing')
    m = setup(); m.wtimer_fail = True
    vs = key(m, PLAY)
    expect(len(vs) == 1 and m.props.get((vs[0], 'visible')) == 0, 'no frame timer: no tab (the view stays hidden)')
    vs = wheel(m, 1)
    expect(len(vs) == 1 and m.props.get((vs[0], 'visible')) == 0, 'no frame timer: no notches')
    m = setup(); v = key(m, NEXT)[0]
    m.call(m.bound[(v, O['EVT_DESTROY'])][0], a0=v, a1=0, count=200000)
    expect(key(m, NEXT) and len(views(m)) == 1, 'the view gone with its window: the next press makes a new one')


def swap_rotation_tests(ctx):
    expect = ctx.expect
    m = setup()
    v = key(m, PREV, swapped=1)[0]
    expect(rect(m, v)[1] == YS[NEXT] - TH // 2 and arrow(paint(m, v, TIN + 20), TH // 2) == 'left',
           'Swap Prev / Next: the previous code from the lower key shows Previous at that key')
    m = setup(rot=1)
    v = key(m, PREV)[0]
    expect(rect(m, v) == (SW - TW, H - YS[PREV] - TH // 2, TW, TH), f'Screen Rotation: the tab at the right edge, upside down ({rect(m, v)})')
    f = paint(m, v, TIN + 20)
    expect(inside(f, TW, TH) and min(x for _, x, _, _, _ in f) == 0 and arrow(f, TH // 2) == 'right',
           f'out from the right edge, and stock\'s rotation swap makes that key Next: the symbol upright, pointing right ({arrow(f, TH // 2)})')


def handler_tests(ctx):
    expect = ctx.expect
    m = setup()
    m.call(PSYMS['kp_seek_boot'], count=400000)
    down, up = m.bound[(m.wm, O['EVT_KEY_DOWN_BEFORE'])], m.bound[(m.wm, O['EVT_KEY_UP_BEFORE'])]

    def ev(fn, k):
        e = m.alloc(0x40); m.u.mem_write(e, bytes(0x40)); m.setword(e + O['EV_KEY'], k)
        m.call(fn[0], a0=fn[1], a1=e, count=8000000)
        return m.calls
    starts = lambda calls: [c for c in calls if c[0] == 'widget_set_visible' and c[2] == 1]
    expect(starts(ev(down, PLAY)), 'a key down: a tab')
    expect(not starts(ev(down, PLAY)), 'its repeats: none')
    ev(up, PLAY)
    expect(starts(ev(down, PLAY)), 'after the key up, the next press shows it again')
    expect(not starts(ev(down, VUP)), 'the volume keys are not side keys (their notches come with the strip)')


def window_tests(ctx):
    """A window not at the screen's top (the Volume drawer is a plain window at y 30, under the status bar): the tab and the notches keep their screen places; a window closed under them takes
    them with it, and the next press makes them on the window in front."""
    expect = ctx.expect
    m = setup(); m.setword(m.win + O['W_Y'], 30)
    v = key(m, NEXT)[0]
    expect(rect(m, v) == (0, YS[NEXT] - TH // 2 - 30, TW, TH), f'the tab on a window at y 30: at the same screen place, level with the key ({rect(m, v)})')
    n = wheel(m, 1)[0]
    r = tuple(s32(x) for x in rect(m, n))
    expect(r == (SW - NW, WY - NH // 2 - 30, NW, NH), f'the notches too (their top above the window, cut at its edge as on every page under the status bar) ({r})')
    for w in (v, n): m.call(m.bound[(w, O['EVT_DESTROY'])][0], a0=m.bound[(w, O['EVT_DESTROY'])][1], a1=0, count=400000)
    page = m.alloc(0x80); m.top_main = m.top_window = page
    v2 = key(m, NEXT)
    expect(len(v2) == 1 and m.parent.get(v2[0]) == page and rect(m, v2[0]) == (0, YS[NEXT] - TH // 2, TW, TH), f'the drawer gone with its views: the next press makes the tab on the page in front ({v2})')


def light_tests(ctx):
    expect = ctx.expect
    m = setup(); m.fs['/mnt/data/m1plus/appearance-background'] = b'2\n'
    v = wheel(m, 1)[0]
    f = paint(m, v, O['KR_NOTCH_IN_MS'] + 10)
    lum = lambda c: ((c & 255) + (c >> 8 & 255) + (c >> 16 & 255)) // 3
    seen = [lum(c) for c, *_ in f if c >> 24]
    expect(seen and max(seen) <= 64, f'Light Mode: every notch dark on the paper (ink and the Neutral accent through ui_ink; brightest {max(seen) if seen else None})')
    m = setup(); v = wheel(m, 1)[0]
    f = paint(m, v, O['KR_NOTCH_IN_MS'] + 10)
    expect(white(f), 'Black: the notches white, as before')


def frames_of(m, steps, act=None):
    """Each frame of the effects on m's window: the areas our code invalidated (each view's screen rectangle when widget_invalidate_force named it) and the effect pixels painted
    (the views' fills, on the screen). act(m, i) runs before round i (a press during the effect). The rounds run the views' timers one M1_FADE_MS step each."""
    oy = s32(m.word(m.win + O['W_Y']))
    def scr(v): return tuple(s32(x) for x in rect(m, v))
    def at(v, r): x, y, w, h = scr(v); return (x + r[0], y + oy + r[1], r[2], r[3])
    out = []
    for i in range(steps):
        before = {v: scr(v) for v in set(views(m)) | set(getattr(m, 'kr_seen', ()))}
        m.calls = []
        if act: act(m, i)
        calls = list(m.calls)
        m.kr_seen = set(getattr(m, 'kr_seen', ())) | set(views(m)) | {c[1] for c in calls if c[0] == 'view_create' and c[1]}
        m.clock += O['M1_FADE_MS']   # (run_wtimers' round, each timer's calls kept: call() starts a new list)
        for t_id, (w, cb, _) in [(t_id, v) for t_id, v in m.wtimers.items() if v[1] == PSYMS['kr_anim']]:
            e = m.alloc(0x60); m.u.mem_write(e, bytes(0x60)); m.setword(e + O['TIMER_CTX'], w)
            if m.call(cb, a0=e, count=400000000) == O['RET_REMOVE']: m.wtimers.pop(t_id, None)
            calls += list(m.calls)
        inval = []
        for c in calls:   # (a view moved after its invalidate: the spot it had then)
            if c[0] == 'widget_invalidate_force' and c[1] in m.kr_seen:
                x, y, w, h = before.get(c[1], scr(c[1])); inval.append((x, y + oy, w, h))
        drawn = []
        for v in m.kr_seen:
            if m.props.get((v, 'visible')) == 1 and (v, O['EVT_BEFORE_PAINT']) in m.bound:
                drawn += [at(v, (x, y, w, h)) for _, x, y, w, h in paint(m, v, 0)]
        out.append((inval, drawn))
    return out


def twobuf_tests(ctx):
    """Both screen buffers (harness.two_buffers: stock's per-buffer changed-area lists) after each key effect has ended and two more frames: not a pixel of the tab or the notches left in
    either, the effect played whole, with presses during it (the same key, another key that moves the tab, wheel steps one after another), on a window under the status bar too."""
    expect = ctx.expect
    cases = {
        'tab': (lambda m: key(m, NEXT), None),
        'tab, the same key again while out': (lambda m: key(m, NEXT), lambda m, i: i == 8 and key(m, NEXT)),
        'tab, another key moves it': (lambda m: key(m, NEXT), lambda m, i: i == 10 and key(m, PREV)),
        'notches': (lambda m: wheel(m, 1), None),
        'notches, steps one after another': (lambda m: wheel(m, 1), lambda m, i: i % 6 == 3 and i < 40 and wheel(m, i % 2)),
        'tab and notches together': (lambda m: key(m, PLAY), lambda m, i: i == 4 and wheel(m, 0)),
    }
    for name, (start, act) in cases.items():
        for wy in (0, 30):
            m = setup(); m.setword(m.win + O['W_Y'], wy)
            first = start(m); m.kr_seen = set(first)
            f = frames_of(m, 160, act)
            left = two_buffers(f)
            shown = sum(1 for _, d in f if d)
            expect(shown > 3 and left == [0, 0] and not anims(m), f'{name} (window at y {wy}): played ({shown} frames with pixels), then nothing left in either buffer ({left})')


class PageMachine(Machine):
    """Machine whose landscape pages are the test's: tape_window / vupage_landscape / cf_landscape answer 1 for the window the test names (patch/tape.c, vupage.c, coverflow.c run
    their own tests on their structs)."""
    land = {}

    def _hook(self, u, address, size, _):
        name = self.handlers.get(address, '')
        if name in ('tape_window', 'vupage_landscape', 'cf_landscape'):
            u.reg_write(UC_MIPS_REG_V0, int(self.land.get(name) == u.reg_read(UC_MIPS_REG_A0) and u.reg_read(UC_MIPS_REG_A0) != 0))
            u.reg_write(UC_MIPS_REG_PC, u.reg_read(UC_MIPS_REG_RA)); return
        super()._hook(u, address, size, _)


def page_kind_tests(ctx):
    """The tab and the notches on each kind of page, as our code decides (the top main window, the window in front, the page's turn): shown on every upright page with nothing in front
    (Home, lists, the library pages, Now Playing and its sheets and "..." card, radio, podcasts, audiobooks, the iPod pages, upright Cover Flow, Vinyl, the VU page upright, Lock Screen,
    idle lyrics: each a plain window in front), skipped under a dialog in front (a banner or toast, the Control Center, a confirm dialog, the album flight's page not yet open: its
    source window under the grow is the top main and the top window, so shown there) and on a page turned a quarter (the cassette, the VU page's landscape view, Cover Flow in
    landscape: held sideways, an upright symbol would show on its side)."""
    expect = ctx.expect
    def machine(land=None, front=True):
        m = PageMachine(); m.land = {}
        for sym in ('kr_key', 'kr_wheel'): dict.pop(m.handlers, PSYMS[sym], None)
        for sym in ('tape_window', 'vupage_landscape', 'cf_landscape'):
            if sym in PSYMS: m.handlers[PSYMS[sym]] = sym   # (none in a payload that never asks)
        m.win = m.alloc(0x80); m.top_main = m.win; m.top_window = m.win if front else m.alloc(0x80)
        if land: m.land[land] = m.win
        m.screen(1); m.play_status = O['MB_PAUSED']; m.u.mem_write(pod.DATA['ROTATEMODE'][0], struct.pack('<i', 0))
        return m
    for kind, land, front, shown in (('an upright page in front', None, True, True), ('a dialog in front (banner, toast, Control Center, confirm)', None, False, False),
                                     ('the cassette', 'tape_window', True, False), ('the VU page in landscape', 'vupage_landscape', True, False),
                                     ('Cover Flow in landscape', 'cf_landscape', True, False)):
        m = machine(land, front); t = key(m, NEXT); m2 = machine(land, front); n = wheel(m2, 1)
        expect(bool(t) == shown and bool(n) == shown and (shown or (not anims(m) and not anims(m2))), f'{kind}: the tab and the notches {"shown" if shown else "skipped, no timer"} ({t}, {n})')
    m = machine('cf_landscape'); m.land = {'cf_landscape': m.alloc(0x80)}   # Cover Flow open but another window in front of it: that window's own answer
    expect(key(m, NEXT), 'a landscape page under another plain page: the page in front decides')


def over_tests(ctx):
    """A window opened in front while an effect is out (a toast or banner, the Control Center, a confirm dialog, the Volume drawer): stock paints the page into the picture it keeps
    of the page beneath (window_manager_default_snap_prev_window @0x694e4c, widget_paint of the windows under the new one, which is then the top window: a dialog's highlighter, a
    window's open slide, the drawer's glass) and shows that picture while the window is up, so the effect paints nothing then: a tab or notches caught in it would stand frozen
    until the window goes. The effect runs on meanwhile and shows again for what is left of it once its window is in front again."""
    expect = ctx.expect
    for name, start in (('the tab', lambda m: key(m, NEXT)), ('the notches', lambda m: wheel(m, 1))):
        m = setup(); v = start(m)[0]; m.run_wtimers(O['M1_FADE_MS'] * 4, PSYMS['kr_anim'])
        shown = paint(m, v, 0)
        m.top_window = m.alloc(0x80)   # the new window in front (the top main too for a plain window)
        hidden = paint(m, v, 0)
        m.top_main = m.top_window; hidden2 = paint(m, v, 0)
        m.top_main = m.top_window = m.win; back = paint(m, v, 0)
        expect(shown and not hidden and not hidden2 and back, f'{name}: painted, nothing while another window is in front (a dialog, or a plain window), painted again after ({len(shown)}, {len(hidden)}, {len(hidden2)}, {len(back)})')

    # the volume strip (patch/volume.c, VH_H high at the screen's top) shows at every wheel step; on a window under the status bar it is the bar's, over the notches' top
    # (cut by their window); on a page from the screen's top it is the page's own child, and the notches made after it would draw over its number: they never paint above it
    for wy in (0, 30):
        m = setup(); m.setword(m.win + O['W_Y'], wy); v = wheel(m, 1)[0]; m.run_wtimers(O['M1_FADE_MS'] * 12, PSYMS['kr_anim'])
        top = s32(rect(m, v)[1]) + wy
        f = [(y + top, h) for _, x, y, w, h in paint(m, v, 0)]
        expect(f and min(y for y, _ in f) >= O['VH_H'], f'the notches on a window at y {wy}: nothing painted above the volume strip (screen y {O["VH_H"]}; the top row painted at {min(y for y, _ in f) if f else None})')


SECTIONS = [view_tests, twobuf_tests, page_kind_tests, over_tests, one_tab_tests, symbol_tests, wheel_tests, light_tests, window_tests, guard_tests, swap_rotation_tests, handler_tests]
