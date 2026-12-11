"""Left-edge Back (patch/edgeback.c, docs/modules/gestures.md "Left-edge Back"): the handlers on the window manager, which presses they look at, the claim (the press
cancelled under the finger, the moves taken), the release that clicks the page's own btn_return, and what keeps a press for the page (Home's hidden navbar, a dialog
on top, a slide, a sideways control under the finger, eb_cancel, the kill switch)."""
from harness import *   # noqa: F401,F403  (test/patch.py initialises the harness before loading a module)

DOWN, MOVE, UP = O['EVT_POINTER_DOWN_BEFORE'], O['EVT_POINTER_MOVE_BEFORE'], O['EVT_POINTER_UP_BEFORE']
EDGE, TOP, BOTTOM, CLAIM, BACK = (O[k] for k in ('EB_EDGE_PX', 'EB_TOP_PX', 'EB_BOTTOM_PX', 'EB_CLAIM_PX', 'EB_BACK_PX'))
STOP = O['RET_STOP']
KILL = '/mnt/mmc/m1plus-off'


class EM(Machine):
    """The window manager's emitter as the payload binds it; widget_dispatch and the target-chain dispatch are recorded with the event's type."""
    def _hook(self, u, address, size, _):
        name = self.handlers.get(address)
        if name not in ('widget_dispatch', 'widget_dispatch_event_to_target_recursive'): return super()._hook(u, address, size, _)
        a0, a1 = u.reg_read(UC_MIPS_REG_A0), u.reg_read(UC_MIPS_REG_A1)
        self.calls.append(('click' if name == 'widget_dispatch' else 'abort_chain', a0, self.word(a1), self.word(a1 + 0x10)))
        u.reg_write(UC_MIPS_REG_V0, 0); u.reg_write(UC_MIPS_REG_PC, u.reg_read(UC_MIPS_REG_RA))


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
    expect(binds == [MOVE, UP, DOWN], f'eb_boot binds MOVE, UP, then DOWN on the window manager ({binds})')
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


SECTIONS = [bind_tests, swipe_tests, page_tests, kept_tests]
