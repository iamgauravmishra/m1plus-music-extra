"""Left-edge Back (patch/edgeback.c, docs/modules/gestures.md "Left-edge Back"): the handlers on the window manager, which presses they look at, the claim (the press
cancelled under the finger, the moves taken), the release that clicks the page's own btn_return, and what keeps a press for the page (Home's hidden navbar, a dialog
on top, a slide, a sideways control under the finger, eb_cancel, the kill switch)."""
from harness import *   # noqa: F401,F403  (test/patch.py initialises the harness before loading a module)

DOWN, MOVE, UP, ABORT = O['EVT_POINTER_DOWN_BEFORE'], O['EVT_POINTER_MOVE_BEFORE'], O['EVT_POINTER_UP_BEFORE'], O['EVT_POINTER_ABORT']
EDGE, TOP, BOTTOM, CLAIM, BACK = (O[k] for k in ('EB_EDGE_PX', 'EB_TOP_PX', 'EB_BOTTOM_PX', 'EB_CLAIM_PX', 'EB_BACK_PX'))
STOP = O['RET_STOP']
KILL = '/mnt/mmc/m1plus-off'


class EM(Machine):
    """The window manager's emitter as the payload binds it; widget_dispatch and the target-chain dispatch are recorded with the event's type."""
    def _hook(self, u, address, size, _):
        name = self.handlers.get(address)
        a0, a1, ret = u.reg_read(UC_MIPS_REG_A0), u.reg_read(UC_MIPS_REG_A1), 0
        if name in ('widget_dispatch', 'widget_dispatch_event_to_target_recursive'):
            self.calls.append(('click' if name == 'widget_dispatch' else 'abort_chain', a0, self.word(a1), self.word(a1 + 0x10)))
            if name == 'widget_dispatch' and self.on_click: self.on_click()
        elif name == 'widget_is_normal_window': ret = int(self.types.get(a0) == 'window')
        elif name == 'window_manager_snap_prev_window':   # stock's picture of the page beneath: the whole screen (snap_ok), or nothing
            b = u.reg_read(UC_MIPS_REG_A2); self.calls.append(('snap', a0, a1))
            if self.snap_ok: self.setword(b, O['SCREEN_W']); self.setword(b + 4, O['SCREEN_H']); self.bitmaps[b] = (0, O['SCREEN_W'], O['SCREEN_H'])
        else: return super()._hook(u, address, size, _)
        u.reg_write(UC_MIPS_REG_V0, ret); u.reg_write(UC_MIPS_REG_PC, u.reg_read(UC_MIPS_REG_RA))
    on_click, snap_ok = None, 1


def setup(kill=False):
    """A page in front: its window, a navbar holding btn_return, and a child under the finger (the window manager's target chain wm > window > child)."""
    m = EM()
    if kill: m.fs[KILL] = b''
    m.win, m.nav, m.btn, m.child = (m.alloc(0x80) for _ in range(4))
    m.setword(m.btn + O['W_PARENT'], m.nav); m.setword(m.nav + O['W_PARENT'], m.win)
    m.setword(m.wm + O['W_TARGET'], m.win); m.setword(m.win + O['W_TARGET'], m.child)
    m.widgets['btn_return'] = m.btn
    m.props[(m.btn, 'w')], m.props[(m.btn, 'h')] = 44, 50
    m.top_main = m.top_window = m.win
    m.call(PSYMS['eb_boot'], count=400000)
    return m


def touch(m, kind, x, y):
    """One pointer event to the handler bound on the window manager for it (None when there is none); its answer."""
    if (m.wm, kind) not in m.bound: return None
    fn, ctx = m.bound[(m.wm, kind)]
    e = m.alloc(0x30); m.u.mem_write(e, bytes(0x30))
    m.setword(e, kind); m.setword(e + 4, 0x30); m.setword(e + O['PE_X'], x & 0xffffffff); m.setword(e + O['PE_Y'], y & 0xffffffff)
    return m.call(fn, a0=ctx, a1=e, count=400000)


def swipe(m, points, x0=6, y0=200):
    """A press at (x0, y0), moves through points (dx, dy), the release at the last one. (the answers of the moves, the release's answer, the calls of the release
    and every abort sent)."""
    m.calls, aborts = [], []
    touch(m, DOWN, x0, y0); aborts += [c for c in m.calls if c[0] == 'abort_chain']
    moves = []
    for dx, dy in points:
        moves.append(touch(m, MOVE, x0 + dx, y0 + dy)); aborts += [c for c in m.calls if c[0] == 'abort_chain']
    dx, dy = points[-1] if points else (0, 0)
    up = touch(m, UP, x0 + dx, y0 + dy)
    return moves, up, [c for c in m.calls if c[0] == 'click'], aborts


RIGHT = [(4, 0), (10, 1), (CLAIM, 2), (30, 3), (45, 2), (BACK + 4, 3)]


def bind_tests(ctx):
    expect = ctx.expect
    m = setup()
    binds = [c[2] for c in m.calls if c[0] == 'widget_on' and c[1] == m.wm]
    expect(binds == [MOVE, UP, ABORT, DOWN], f'eb_boot binds MOVE, UP, ABORT, then DOWN on the window manager ({binds})')
    m.calls = []; m.call(PSYMS['eb_boot'], count=400000)
    expect('widget_on' not in m.names(), 'once')
    m = setup(kill=True)
    expect(not [c for c in m.calls if c[0] == 'widget_on'], 'with the kill switch nothing is bound')
    m = EM(); m.widget_on_fail = {UP}
    m.call(PSYMS['eb_boot'], count=400000)
    expect((m.wm, DOWN) not in m.bound, 'a refused bind leaves DOWN unbound: no half gesture')


def swipe_tests(ctx):
    expect = ctx.expect
    m = setup()
    moves, up, clicks, aborts = swipe(m, RIGHT)
    expect(moves[:2] == [0, 0] and moves[2:] == [STOP] * 4, f'the moves are the page\'s until {CLAIM} px right, ours after ({moves})')
    expect([(c[1], c[2]) for c in aborts] == [(m.win, O['EVT_POINTER_ABORT'])], f'the claim cancels the press under the finger once, down the window\'s chain ({aborts})')
    expect(up == STOP and [(c[1], c[2], c[3]) for c in clicks] == [(m.btn, O['EVT_CLICK'], m.btn)], f'a release {BACK} px right clicks btn_return, as its own tap would ({clicks})')
    moves, up, clicks, aborts = swipe(m, [(5, 0), (CLAIM + 2, 1), (BACK - 10, 2)])
    expect(up == STOP and not clicks and len(aborts) == 1, 'a claimed release short of Back does nothing (the press stays cancelled)')
    moves, up, clicks, aborts = swipe(m, [(5, 0), (CLAIM + 2, 1), (BACK + 10, 2), (20, 2)])
    expect(up == STOP and not clicks, 'back to near the edge before the release: nothing')
    moves, up, clicks, aborts = swipe(m, [(CLAIM, 2), (BACK, BACK + 10)])
    expect(not clicks, 'a release further down than right: nothing')
    moves, up, clicks, aborts = swipe(m, [(2, 10), (3, CLAIM + 2), (BACK + 10, CLAIM)])
    expect(moves == [0, 0, 0] and up == 0 and not clicks and not aborts, f'mostly down first (a list scroll): the page keeps the press, also when it turns right later ({moves})')
    moves, up, clicks, aborts = swipe(m, [(-4, 0), (BACK + 10, 0)])
    expect(moves == [0, 0] and not clicks and not aborts, 'left first: the page\'s')
    moves, up, clicks, aborts = swipe(m, RIGHT, x0=EDGE)
    expect(moves == [0] * len(RIGHT) and up == 0 and not clicks, f'a press at x {EDGE} (outside the strip): nothing')
    for y in (TOP - 1, BOTTOM):
        moves, up, clicks, aborts = swipe(m, RIGHT, y0=y)
        expect(not clicks and not aborts and up == 0, f'a press at y {y} (the status bar, stock\'s Home-swipe zone): nothing')
    moves, up, clicks, aborts = swipe(m, RIGHT, x0=0)
    expect(len(clicks) == 1, 'from x 0 too')


def page_tests(ctx):
    expect = ctx.expect

    def back(m, **kw):
        return len(swipe(m, RIGHT, **kw)[2])
    m = setup(); m.props[(m.nav, 'visible')] = 0
    expect(back(m) == 0 and swipe(m, RIGHT)[0] == [0] * len(RIGHT), 'Home: the menu\'s navbar is hidden, so no Back and the moves stay the page\'s')
    m = setup(); m.props[(m.btn, 'sensitive')] = 0
    expect(back(m) == 0, 'an insensitive Back button: nothing')
    m = setup(); m.props[(m.btn, 'enable')] = 0
    expect(back(m) == 0, 'a disabled one: nothing')
    m = setup(); m.widgets.pop('btn_return')
    expect(back(m) == 0, 'a page without one: nothing')
    m = setup(); m.top_window = m.alloc(0x80)
    expect(back(m) == 0, 'a dialog over the page: nothing')
    m = setup(); m.setword(m.wm + O['WM_ANIMATOR'], 1)
    expect(back(m) == 0, 'a window sliding: nothing')
    m = setup(); m.top_main = 0
    expect(back(m) == 0, 'no main window: nothing')
    m = setup()
    m.calls = []; touch(m, DOWN, 6, 200); touch(m, MOVE, 6 + CLAIM, 200)
    m.top_main = m.top_window = m.alloc(0x80)
    expect(touch(m, UP, 6 + BACK + 5, 200) == STOP and not [c for c in m.calls if c[0] == 'click'], 'another page in front by the release: no click')


def kept_tests(ctx):
    expect = ctx.expect
    for kind, props, kept, what in (('slider', {}, 1, 'a horizontal slider'), ('slider', {'vertical': 1}, 0, 'a vertical slider'),
                                    ('slide_view', {'value': 1}, 1, 'a slide_view past its first page'), ('slide_view', {'value': 0}, 0, 'a slide_view on its first page'),
                                    ('scroll_view', {'xslidable': 1, 'xoffset': 40}, 1, 'a scroll_view scrolled right'), ('scroll_view', {'xslidable': 1, 'xoffset': 0}, 0, 'a scroll_view at its left end'),
                                    ('scroll_view', {'xoffset': 40}, 0, 'a scroll_view that does not slide sideways')):
        m = setup()
        deep = m.alloc(0x80); m.setword(m.child + O['W_TARGET'], deep)
        m.types[deep] = kind
        for k, v in props.items(): m.props[(deep, k)] = v
        moves, up, clicks, aborts = swipe(m, RIGHT)
        if kept: expect(not clicks and not aborts and moves == [0] * len(RIGHT) and up == 0, f'{what} under the finger keeps the press ({moves})')
        else: expect(len(clicks) == 1, f'{what}: Back')
    m = setup()
    grab, deep = m.alloc(0x80), m.alloc(0x80)
    m.setword(m.win + O['W_GRAB'], grab); m.types[grab] = 'slider'; m.types[deep] = 'widget'
    expect(not swipe(m, RIGHT)[2], 'the grab is followed before the target, as AWTK does')
    m = setup()
    m.calls = []; touch(m, DOWN, 6, 200)
    m.call(PSYMS['eb_cancel'], count=40000)
    expect([touch(m, MOVE, 6 + x, 200) for x in (CLAIM, 40)] == [0, 0] and touch(m, UP, 6 + BACK + 5, 200) == 0 and not [c for c in m.calls if c[0] in ('click', 'abort_chain')],
           'eb_cancel on the press (Cover Flow\'s shelf, the 10-Band sliders): the page\'s')
    moves, up, clicks, aborts = swipe(m, RIGHT)
    expect(len(clicks) == 1, 'and the next press is looked at again')


def follow_setup(kids=3, **kw):
    """setup() with the page beneath (a hidden window between them is passed over) and kids children in the window (x 0, 10, 20 ...)."""
    m = setup(**kw)
    m.below, m.hid = m.alloc(0x80), m.alloc(0x80)
    for w in (m.below, m.hid, m.win): m.types[w] = 'window'
    m.props[(m.hid, 'visible')] = 0
    m.children[m.wm] = [m.below, m.hid, m.win]
    m.kids = [m.nav, m.child] + [m.alloc(0x80) for _ in range(kids - 2)]
    m.children[m.win] = list(m.kids)
    for i, k in enumerate(m.kids): m.props[(k, 'x')] = 10 * i
    return m


def follow_tests(ctx):
    expect = ctx.expect
    TICK, W = PSYMS['eb_tick'], O['SCREEN_W']
    xs = lambda m: [m.props[(k, 'x')] for k in m.kids]
    home = lambda m: xs(m) == [10 * i for i in range(len(m.kids))]
    timers = lambda m: [v for v in m.wtimers.values() if v[1] == TICK]

    def paint(m):
        fn, c = m.bound[(m.win, O['EVT_AFTER_PAINT'])]
        e = m.alloc(0x30); m.u.mem_write(e, bytes(0x30)); m.setword(e + O['EVENT_PAINT_CANVAS'], m.alloc(0x40))
        m.calls = []; m.blits = []; m.call(fn, a0=c, a1=e, count=400000)
        return [c for c in m.calls if c[0] == 'canvas_draw_image']

    m = follow_setup()
    m.calls = []; touch(m, DOWN, 6, 200); touch(m, MOVE, 6 + CLAIM, 200)
    snaps = [c for c in m.calls if c[0] == 'snap']
    expect(snaps == [('snap', m.wm, m.below)] and home(m), f'the claim takes the picture of the nearest shown page beneath; the page is still in its place ({snaps}, {xs(m)})')
    expect(touch(m, MOVE, 6 + CLAIM + 30, 202) == STOP and xs(m) == [30 + 10 * i for i in range(3)], f'the page follows the finger from the claim, no jump ({xs(m)})')
    expect(len(paint(m)) == 1, 'the strip it leaves shows the page beneath')
    (_, src, dst), = m.blits
    expect(src[0] == (W - 30) // O['EB_PAR_DIV'] and src[2] == dst[2] == 30 and dst[0] == 0, f'parallax: its picture lags a third of the way the page has still to go ({src}, {dst})')
    expect(touch(m, MOVE, 6 + CLAIM - 20, 202) == STOP and home(m), f'never left of its place ({xs(m)})')
    touch(m, MOVE, 6 + CLAIM + 20, 202)
    m.calls = []
    expect(touch(m, UP, 6 + CLAIM + 20, 202) == STOP and not [c for c in m.calls if c[0] == 'click'] and timers(m), 'a short release: no Back, the page eases back')
    expect(touch(m, DOWN, 6, 200) == STOP, 'a press while it eases waits (as during a slide)')
    m.run_wtimers(400, TICK)
    expect(home(m) and not timers(m) and any(c[0] == 'bitmap_destroy' for c in m.calls), f'and is in its place again, the picture freed ({xs(m)})')
    expect(paint(m) == [], 'nothing painted over it then')

    # the drag cut off: the screen went off (patch/keyspower.c sends EVT_POINTER_ABORT down the window manager's chain), another window came over the page
    m = follow_setup()
    touch(m, DOWN, 6, 200); touch(m, MOVE, 6 + CLAIM, 200); touch(m, MOVE, 6 + CLAIM + 40, 202)
    m.calls = []; touch(m, ABORT, 6 + CLAIM + 40, 202)
    expect(home(m) and not timers(m) and any(c[0] == 'bitmap_destroy' for c in m.calls) and not [c for c in m.calls if c[0] == 'click'],
           f'an abort mid-drag (the screen off): the page is in its place at once, the picture freed, no Back ({xs(m)})')
    expect(touch(m, UP, 6 + CLAIM + 40, 202) == 0 and home(m), 'a release after it is not ours')
    m = follow_setup()
    touch(m, DOWN, 6, 200); touch(m, MOVE, 6 + CLAIM, 200); touch(m, MOVE, 6 + CLAIM + 40, 202)
    m.top_window = m.alloc(0x80)
    m.calls = []
    expect(touch(m, MOVE, 6 + CLAIM + 60, 202) == 0 and timers(m) and xs(m)[0] == 40, f'a window came over the page mid-drag: the move is not ours, the page eases back from where it was ({xs(m)})')
    m.run_wtimers(400, TICK)
    expect(home(m) and not timers(m) and touch(m, UP, 6 + CLAIM + 60, 202) == 0 and not [c for c in m.calls if c[0] == 'click'], f'and is in its place, no Back at the release ({xs(m)})')

    # a Back: the page goes on to the edge, then the page's own Back; its slide out keeps the page there until the window goes
    m = follow_setup()
    m.on_click = lambda: m.setword(m.wm + O['WM_ANIMATOR'], 1)
    moves, up, clicks, aborts = swipe(m, RIGHT)
    expect(not clicks and timers(m) and xs(m)[0] == BACK + 4 - CLAIM, f'a Back release: no click yet, the page goes on from where it is ({xs(m)})')
    m.calls = []; m.run_wtimers(400, TICK)
    clicks = [c for c in m.calls if c[0] == 'click']
    expect(xs(m)[0] == W and [(c[1], c[2]) for c in clicks] == [(m.btn, O['EVT_CLICK'])], f'at the edge the page\'s own Back runs ({xs(m)}, {clicks})')
    expect(not timers(m) and len(paint(m)) == 1 and m.blits[0][1][0] == 0 and m.blits[0][1][2] == W, 'it slides out: the page stays at the edge, the picture covering the window in its place')
    fn, c = m.bound[(m.win, O['EVT_DESTROY'])]
    m.calls = []; m.call(fn, a0=c, a1=0, count=400000)
    expect(any(c[0] == 'bitmap_destroy' for c in m.calls), 'the window goes: the picture with it')
    m.setword(m.wm + O['WM_ANIMATOR'], 0)

    # a page that followed the finger to the edge closes with no slide (a second slide would show it again): its close hint is "" during the click, and only then
    for hint in ('htranslate', None):
        m = follow_setup()
        if hint: m.props[(m.win, 'close_anim_hint')] = hint
        seen = []; m.on_click = lambda m=m, seen=seen: seen.append(m.props.get((m.win, 'close_anim_hint')))
        swipe(m, RIGHT); m.run_wtimers(400, TICK)
        expect(seen == [''], f'a page at the edge: its Back click runs with no close slide (hint {hint!r}: {seen})')
    m = follow_setup(); m.props[(m.win, 'close_anim_hint')] = 'htranslate'
    seen = []; m.on_click = lambda: seen.append(m.props.get((m.win, 'close_anim_hint')))
    swipe(m, RIGHT); m.run_wtimers(400, TICK)
    expect(seen == [''] and m.props.get((m.win, 'close_anim_hint')) == 'htranslate' and home(m), f'a Back that closes nothing: the page\'s own close hint again, the page back in place ({seen}, {m.props.get((m.win, "close_anim_hint"))})')
    m = follow_setup(); m.snap_ok = 0; m.props[(m.win, 'close_anim_hint')] = 'htranslate'
    seen = []; m.on_click = lambda: seen.append(m.props.get((m.win, 'close_anim_hint')))
    swipe(m, RIGHT)
    expect(seen == ['htranslate'], f'no follow (no picture): the page\'s own slide, as before ({seen})')
    expect(m.call(PSYMS['eb_closing'], a0=m.win, count=400000) == 0, 'eb_closing answers 0 outside that click')
    # Now Playing's Back handler asks for its drop (m1_drop_hint): during that click it would set the drop again, the page at the edge then falling out of view a second time
    quiet = PSYMS['eb'] + 24 + 8 * O['EB_KIDS'] + 20 + O['BITMAP_T_SIZE'] + 4
    m = follow_setup(); m.props[(m.win, 'close_anim_hint')] = ''; m.handlers.pop(PSYMS['m1_drop_hint'])   # (the harness stubs it)
    m.setword(quiet, m.win); expect(m.call(PSYMS['eb_closing'], a0=m.win, count=400000) == 1, '(the click\'s window, as eb_click_quiet sets it)')
    m.call(PSYMS['m1_drop_hint'], a0=m.win, count=400000)
    expect(m.props.get((m.win, 'close_anim_hint')) == '', f'during that click Now Playing\'s drop is not set: one movement ({m.props.get((m.win, "close_anim_hint"))!r})')
    m.setword(quiet, 0); m.call(PSYMS['m1_drop_hint'], a0=m.win, count=400000)
    expect(m.props.get((m.win, 'close_anim_hint')) == 'bottom_to_top(duration=250,easing=cubic_out)', 'outside it the drop as before (M1_DROP)')

    # a Back that leaves the page open (select mode): it comes back
    m = follow_setup()
    n = []; m.on_click = lambda: n.append(1)
    swipe(m, RIGHT); m.run_wtimers(400, TICK)
    expect(n == [1] and home(m) and not timers(m), f'a Back that closes nothing: the page eases back to its place ({xs(m)})')

    # no picture or too many children: no follow, the Back at the release as before
    for what, m in (('no picture', follow_setup()), ('more children than EB_KIDS', follow_setup(kids=O['EB_KIDS'] + 1))):
        if what == 'no picture': m.snap_ok = 0
        moves, up, clicks, aborts = swipe(m, RIGHT)
        expect(len(clicks) == 1 and home(m) and not timers(m), f'{what}: the page stays, Back at the release ({xs(m)})')
    m = follow_setup(); m.children[m.wm] = [m.win]
    expect(len(swipe(m, RIGHT)[2]) == 1, 'no page beneath: as before')


SECTIONS = [bind_tests, swipe_tests, page_tests, kept_tests, follow_tests]
