"""A page's level slide (patch/grid.c grid_level_*, docs/modules/rows.md "Level slide"): the picture stock's slides take (window_manager_snap_prev_window, mocked: the
whole screen or nothing), the window's paint moved by the canvas' origin from its EVT_BEFORE_PAINT to its EVT_AFTER_PAINT with the picture in the strip it leaves, the
timing and direction of M1_SLIDE, touches waiting it out, and the fade it falls back to (no picture, a late level, a dark screen, a slide or dialog running)."""
from harness import *   # noqa: F401,F403  (test/patch.py initialises the harness before loading a module)

W, H, MS = O['SCREEN_W'], O['SCREEN_H'], O['GRID_LEVEL_MS']
BEFORE, AFTER = O['EVT_BEFORE_PAINT'], O['EVT_AFTER_PAINT']
DOWN, MOVE, UP = O['EVT_POINTER_DOWN_BEFORE'], O['EVT_POINTER_MOVE_BEFORE'], O['EVT_POINTER_UP_BEFORE']


class LM(Machine):
    def _hook(self, u, address, size, _):
        if self.handlers.get(address) == 'window_manager_snap_prev_window':
            b = u.reg_read(UC_MIPS_REG_A2); self.calls.append(('snap', u.reg_read(UC_MIPS_REG_A1)))
            if self.snap_ok: self.setword(b, W); self.setword(b + 4, H); self.bitmaps[b] = (0, W, H)
            u.reg_write(UC_MIPS_REG_V0, 0); u.reg_write(UC_MIPS_REG_PC, u.reg_read(UC_MIPS_REG_RA))
            return
        return super()._hook(u, address, size, _)
    snap_ok = 1


def page(y=0):
    m = LM()
    m.win = m.alloc(0x80); other = m.alloc(0x80)
    m.children[m.wm] = [other, m.win]
    m.top_main = m.win
    m.props[(m.win, 'y')] = y
    m.g = m.alloc(0x400); m.u.mem_write(m.g, bytes(0x400))
    return m


def snap(m): return m.call(PSYMS['grid_level_snap'], a0=m.win, count=4000000)


def go(m, back=0): m.call(PSYMS['grid_level_go'], a0=m.win, a1=m.g, a2=back, count=4000000)


def paint(m, ev, ox=0):
    """The window's handler for ev run with a canvas whose origin is ox; the origin after it."""
    c = m.alloc(0x80); m.u.mem_write(c, bytes(0x80)); m.setword(c + O['CANVAS_OX'], ox)
    e = m.alloc(0x40); m.u.mem_write(e, bytes(0x40)); m.setword(e + O['EVENT_PAINT_CANVAS'], c)
    fn, ctx = m.bound[(m.win, ev)]
    m.call(fn, a0=ctx, a1=e, count=4000000)
    return m.word(c + O['CANVAS_OX']) - (1 << 32 if m.word(c + O['CANVAS_OX']) & 0x80000000 else 0)


def frame(m):
    """One paint of the window: the shift BEFORE_PAINT gives, then AFTER_PAINT's picture (dst x, width) or None."""
    m.blits = []
    dx = paint(m, BEFORE)
    back = paint(m, AFTER, dx)
    pic = [(d[0], d[2], s[0], s[1]) for _, s, d in m.blits]
    return dx, back, pic


def slide_tests(ctx):
    expect = ctx.expect
    m = page()
    expect(snap(m) == 1 and [c for c in m.calls if c[0] == 'snap'] == [('snap', m.win)], 'a lit page in front: its own picture is taken (stock\'s slide picture of the window itself)')
    binds = sorted(c[2] for c in m.calls if c[0] == 'widget_on' and c[1] == m.win)
    expect(binds == sorted([BEFORE, AFTER, DOWN, MOVE, UP, O['EVT_DESTROY']]), f'the window\'s paint, touch and destroy handlers are bound once ({binds})')
    m.calls = []; snap(m)
    expect(not [c for c in m.calls if c[0] in ('snap', 'widget_on')], 'a second snap before the level is set is free: the picture is the one before the change began')
    go(m, 0)
    dx, back, pic = frame(m)
    expect(dx == W and back == 0 and pic == [(0, W, 0, 0)], f'forward: the new level starts a screen to the right, the picture covers the screen (shift {dx}, origin back to {back}, picture {pic})')
    tm = [k for k, v in m.wtimers.items() if v[1] == PSYMS['grid_level_tick']]
    expect(len(tm) == 1 and m.wtimers[tm[0]][0] == m.win, 'one widget timer on the window drives it')
    xs = []
    for _ in range(40):
        if not [1 for v in m.wtimers.values() if v[1] == PSYMS['grid_level_tick']]: break
        m.run_wtimers(O['M1_FADE_MS'], PSYMS['grid_level_tick']); freed = any(c[0] == 'bitmap_destroy' for c in m.calls)
        if [1 for v in m.wtimers.values() if v[1] == PSYMS['grid_level_tick']]: xs.append(frame(m))
    shifts = [x[0] for x in xs]
    print(f'  forward shifts, one a frame of {O["M1_FADE_MS"]} ms: {shifts}')
    expect(shifts and all(a >= b for a, b in zip(shifts, shifts[1:])) and shifts[0] < W and shifts[0] > W // 2, f'the level comes in from the right, slowing (cubic out): {shifts}')
    expect(all(x[2] == [(0, x[0], W - x[0], 0)] for x in xs if x[0]), f'the picture goes out to the left, in the strip the level leaves ({[x for x in xs if x[2] != [(0, x[0], W - x[0], 0)]][:3]})')
    expect(len(xs) + 1 <= MS // O['M1_FADE_MS'] + 1, f'it is over by {MS} ms ({len(xs)} frames)')
    dx, back, pic = frame(m)
    expect(dx == 0 and pic == [] and freed and m.call(PSYMS['grid_level_sliding'], count=10000) == 0, f'at the end: no shift, no picture, the picture freed ({dx}, {pic}, {freed})')
    # Back: from the left
    m = page(); snap(m); go(m, 1)
    dx, _, pic = frame(m)
    expect(dx == -W and pic == [(0, W, 0, 0)], f'Back: the level starts a screen to the left ({dx}, {pic})')
    m.run_wtimers(O['M1_FADE_MS'] * 3, PSYMS['grid_level_tick'])
    dx, _, pic = frame(m)
    expect(-W < dx < 0 and pic and pic[0][0] == W + dx and pic[0][1] == -dx and pic[0][2] == 0, f'... and the picture goes out to the right ({dx}, {pic})')
    # a page under the status bar: the picture's rows from the window's top
    m = page(y=30); snap(m); go(m, 0); m.run_wtimers(O['M1_FADE_MS'] * 3, PSYMS['grid_level_tick'])
    _, _, pic = frame(m)
    expect(pic and pic[0][3] == 30, f'a window at y 30: the picture is read from its row 30 ({pic})')


def touch_tests(ctx):
    expect = ctx.expect
    m = page(); snap(m); go(m, 0)
    answers = [m.call(m.bound[(m.win, k)][0], a0=m.win, a1=0, count=400000) for k in (DOWN, MOVE, UP)]
    expect(answers == [O['RET_STOP']] * 3, f'touches during the slide go nowhere, as during a page slide ({answers})')
    m.run_wtimers(MS + 100, PSYMS['grid_level_tick'])
    answers = [m.call(m.bound[(m.win, k)][0], a0=m.win, a1=0, count=400000) for k in (DOWN, MOVE, UP)]
    expect(answers == [O['RET_OK']] * 3, f'after it, they are the page\'s again ({answers})')
    expect(m.call(PSYMS['grid_level_sliding'], count=10000) == 0, 'grid_level_sliding: 0 after it (Left-edge Back looks at it)')


def fallback_tests(ctx):
    expect = ctx.expect
    def case(name, prep, want_snap=0):
        m = page(); prep(m)
        r = snap(m); go(m, 0); faded = ('grid_reveal', m.g) in m.calls
        dx, _, pic = frame(m) if (m.win, BEFORE) in m.bound else (0, 0, [])
        expect(r == want_snap and dx == 0 and pic == [] and faded, f'{name}: no slide, the rows fade in ({r}, {dx}, {pic}, {faded})')
    case('the screen dark', lambda m: m.screen(0))
    case('another window in front', lambda m: setattr(m, 'top_main', m.alloc(0x80)))
    case('a dialog over the page', lambda m: m.setword(m.wm + O['WM_HIGHLIGHTER'], 0x1234))
    case('no picture (memory)', lambda m: setattr(m, 'snap_ok', 0))
    case('no timer', lambda m: setattr(m, 'wtimer_fail', 1))
    # a picture the level did not take soon enough (the level came after a wait): dropped, the rows fade in
    m = page(); snap(m)
    m.run_wtimers(O['GRID_LEVEL_SNAP_MS'] + 40, PSYMS['grid_level_tick'])
    expect(any(c[0] == 'bitmap_destroy' for c in m.calls) and not [1 for v in m.wtimers.values() if v[1] == PSYMS['grid_level_tick']], 'an unused picture is freed after GRID_LEVEL_SNAP_MS')
    go(m, 0); faded = ('grid_reveal', m.g) in m.calls
    expect(frame(m)[0] == 0 and faded, 'a level that came later fades in')
    # the screen goes dark during the slide: it ends at once
    m = page(); snap(m); go(m, 0); m.screen(0)
    m.run_wtimers(O['M1_FADE_MS'], PSYMS['grid_level_tick'])
    expect(frame(m)[0] == 0 and not [1 for v in m.wtimers.values() if v[1] == PSYMS['grid_level_tick']], 'the screen off during the slide: it ends, no timer left in the dark')
    # the window goes during the slide: nothing of it is kept
    m = page(); snap(m); go(m, 0)
    m.call(m.bound[(m.win, O['EVT_DESTROY'])][0], a0=m.win, a1=0, count=400000); freed = any(c[0] == 'bitmap_destroy' for c in m.calls)
    expect(m.call(PSYMS['grid_level_sliding'], count=10000) == 0 and freed, 'the window destroyed mid-slide: the picture freed, no slide')


SECTIONS = (slide_tests, touch_tests, fallback_tests)
