"""The Home cascade (patch/cascade.c, docs/modules/menu.md "Home cascade"): what is cleared at the open, the order from the layout, the staggered rise and fade, the mini
player last, what is below the list's foot, a layout that moves an item meanwhile, the stale clock and a refused timer."""
from harness import *   # noqa: F401,F403  (test/patch.py initialises the harness before loading a module)

ROW_MS, RISE, STEP, SPAN, FIRST, PILL_MS, PILL_GAP, STALE = (O[k] for k in ('HCA_ROW_MS', 'HCA_RISE_PX', 'HCA_STEP_MS', 'HCA_SPAN_MS', 'HCA_FIRST_MS', 'HCA_PILL_MS', 'HCA_PILL_GAP_MS', 'HCA_STALE_MS'))
TICK = O['M1_FADE_MS']
LIST_H = 430


def home(rows=7, pins=0, shelf=0, pill=True, hidden=(), list_h=LIST_H):
    """The Home instance as laid out: rows 52 px apart in the scroll view (some hidden), a pins section of tiles on top, a shelf of tiles under the rows, the
    spacer and the mini player."""
    m = Machine()
    m.mem_geometry = False
    win, lv, sv = m.alloc(0x80), m.alloc(0x80), m.alloc(0x80)
    m.win_, m.sv_ = win, sv
    kids, y = [], 0
    m.widgets.update({'pod_listview': lv, 'pod_scrollview': sv})
    m.props[(lv, 'h')] = list_h

    def w(parent, x, y_, name=None):
        a = m.alloc(0x80); m.setword(a + O['W_PARENT'], parent)
        m.props[(a, 'x')], m.props[(a, 'y')] = x, y_
        if name: m.widgets[name] = a
        return a
    if pins:
        sec = w(sv, 0, 0, 'pod_pins'); kids.append(sec)
        m.children[sec] = [w(sec, 6 + 98 * (i % 3), 10 + 124 * (i // 3)) for i in range(pins)]
        y = 10 + 124 * ((pins + 2) // 3)
    m.rows = []
    for i in range(rows):
        r = w(sv, 0, y, f'pod_row{i}'); kids.append(r); m.rows.append(r)
        if i in hidden: m.props[(r, 'visible')] = 0
        else: y += 52
    if shelf:
        sec = w(sv, 0, y, 'pod_shelf'); kids.append(sec)
        m.children[sec] = [w(sec, 12, 0)] + [w(sec, 12 + 152 * (i % 2), 44 + 200 * (i // 2)) for i in range(shelf)]
    pad = w(sv, 0, y + 400, 'pod_pad'); kids.append(pad)
    m.children[sv] = kids
    m.pill = w(win, 8, 340, 'pod_minibar')
    if not pill: m.props[(m.pill, 'visible')] = 0
    m.clock = 50000
    m.call(PSYMS['hca_start'], a0=win, count=4000000)
    return m


def tick(m, ms):
    """The window's cascade timer for ms (each tick TICK ms later); the answers."""
    out = []
    for _ in range(ms // TICK):
        timers = [(i, t) for i, t in m.wtimers.items() if t[0] == m.win_]
        if not timers: break
        tid, (w_, fn, _) = timers[-1]
        m.clock += TICK
        t = m.alloc(0x60); m.u.mem_write(t, bytes(0x60)); m.setword(t + O['TIMER_CTX'], w_)
        r = m.call(fn, a0=t, count=4000000); out.append(r)
        if r == O['RET_REMOVE']: m.wtimers.pop(tid, None)
    return out


def op(m, w): return m.props.get((w, 'opacity'), 255)
def y_of(m, w): return m.props.get((w, 'y'))


def order_tests(ctx):
    expect = ctx.expect
    m = home(rows=7, hidden=(2,))
    shown = [r for i, r in enumerate(m.rows) if i != 2]
    expect(all(op(m, r) == 0 for r in shown) and op(m, m.pill) == 0 and op(m, m.rows[2]) == 255 and op(m, m.widgets['pod_pad']) == 255,
           'the open clears the shown rows and the mini player at once (a hidden row and the spacer are left)')
    expect(len([t for t in m.wtimers.values() if t[0] == m.win_ and t[2] == TICK]) == 1, f'one {TICK} ms timer on the window')
    ys = [y_of(m, r) for r in shown]
    tick(m, TICK)
    expect([y_of(m, r) for r in shown] == [y + RISE for y in ys], f'the first tick puts each one {RISE} px below its place ({[y_of(m, r) for r in shown]})')
    starts = []
    for _ in range(ROW_MS // TICK + 1):
        tick(m, TICK)
        starts += [i for i, r in enumerate(shown) if op(m, r) > 0 and i not in starts]
    expect(starts == sorted(starts) and starts[:3] == [0, 1, 2], f'top to bottom ({starts})')
    m = home(rows=6)
    seen = {}
    for k in range(80):
        tick(m, TICK)
        for i, r in enumerate(m.rows):
            if op(m, r) > 0 and i not in seen: seen[i] = m.clock - 50000
    gaps = [seen[i + 1] - seen[i] for i in range(5)]
    expect(all(abs(g - STEP) <= TICK for g in gaps) and abs(seen[0] - FIRST) <= 2 * TICK, f'{STEP} ms apart, the first at {FIRST} ms ({seen})')
    m = home(rows=7, pins=6, list_h=1000)
    tick(m, TICK)
    tiles = m.children[m.widgets['pod_pins']]
    seen = []
    for _ in range(80):
        tick(m, TICK)
        for w in tiles + m.rows:
            if op(m, w) > 0 and w not in seen: seen.append(w)
    expect(seen[:6] == tiles and seen[6:7] == [m.rows[0]], 'pins first, tile by tile, left to right and row by row, then the menu rows')
    n = 6 + 7
    expect(STEP * (n - 1) > SPAN, 'more items than fit at the full step ...')
    m = home(rows=7, pins=6, list_h=1000)
    marks = {}
    for _ in range(100):
        tick(m, TICK)
        for w in m.children[m.widgets['pod_pins']] + m.rows:
            if op(m, w) > 0 and w not in marks: marks[w] = m.clock - 50000
    last = max(marks.values())
    expect(last <= FIRST + SPAN + 2 * TICK, f'... so the step shrinks and the last starts by {FIRST + SPAN} ms ({last})')


def motion_tests(ctx):
    expect = ctx.expect
    m = home(rows=3)
    r = m.rows[0]; rest = 0
    tick(m, TICK)
    ops, ys = [], []
    for _ in range((FIRST + ROW_MS) // TICK + 2):
        tick(m, TICK); ops.append(op(m, r)); ys.append(y_of(m, r))
    expect(ops == sorted(ops) and ops[-1] == 255 and ys == sorted(ys, reverse=True) and ys[-1] == rest, f'a row: opacity only up, y only up, to 255 at its place ({ops[:6]}.., {ys[:6]}..)')
    mid = ops[(FIRST + ROW_MS // 2) // TICK]
    expect(mid > 200, f'eased out: past 200 halfway through ({mid})')
    m = home(rows=3)
    tick(m, TICK)
    dl = FIRST + 2 * STEP + PILL_GAP
    for _ in range(dl // TICK - 2):
        tick(m, TICK)
    before = op(m, m.pill)
    tick(m, PILL_MS + 4 * TICK)
    expect(before == 0 and op(m, m.pill) == 255, f'the mini player waits until {PILL_GAP} ms after the last row started, then fades in over {PILL_MS} ms ({before})')
    out = tick(m, 2000)
    expect(not out and not [t for t in m.wtimers.values() if t[0] == m.win_], 'then the timer ends')
    m = home(rows=3, pill=False)
    tick(m, 1500)
    expect(op(m, m.pill) == 255 and all(op(m, r) == 255 for r in m.rows), 'no mini player: the rows alone')
    # a layout moves a row meanwhile: its rise stops at the layout's place, it still fades in
    m = home(rows=3)
    tick(m, TICK); tick(m, FIRST + 3 * TICK)
    m.props[(m.rows[0], 'y')] = 200
    tick(m, 1500)
    expect(y_of(m, m.rows[0]) == 200 and op(m, m.rows[0]) == 255, 'a row a layout moved keeps the layout\'s place and still ends at full opacity')


def fold_tests(ctx):
    expect = ctx.expect
    m = home(rows=12)
    below = [r for r in m.rows if y_of(m, r) >= LIST_H]
    tick(m, TICK)
    expect(below and all(op(m, r) == 255 for r in below) and all(y_of(m, r) % 52 == 0 for r in below), f'rows below the list\'s foot are shown at once, in place ({len(below)})')
    above = [r for r in m.rows if r not in below]
    expect(all(op(m, r) < 255 for r in above), 'the ones on screen cascade')
    m = home(rows=6, shelf=4)
    tick(m, TICK)
    sh = m.children[m.widgets['pod_shelf']]
    expect(op(m, sh[0]) == 0 and op(m, sh[-1]) == 255, 'the shelf: its heading and the covers on screen cascade, the row of covers below the foot is in place')
    # the clock jumps, no timer
    m = home(rows=3); tick(m, TICK)
    m.clock += STALE + 10
    tick(m, TICK)
    expect(all(op(m, r) == 255 for r in m.rows) and op(m, m.pill) == 255 and all(y_of(m, r) == 52 * i for i, r in enumerate(m.rows)), 'a jumped clock: everything at once, in place')
    m = Machine(); m.wtimer_fail = True
    win, sv = m.alloc(0x80), m.alloc(0x80)
    r = m.alloc(0x80); m.setword(r + O['W_PARENT'], sv)
    m.widgets.update({'pod_scrollview': sv}); m.children[sv] = [r]
    m.call(PSYMS['hca_start'], a0=win, count=4000000)
    expect(op(m, r) == 255, 'no timer: shown at once, as before')


SECTIONS = [order_tests, motion_tests, fold_tests]
