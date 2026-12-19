"""Key ripples (patch/keyripple.c, docs/modules/keyripple.md): the view each edge's rings paint in (where, over what, insensitive), the rings' place, colour and end, what keeps
them away (a dark screen, the kill switch, a window in front of the page), Swap Prev / Next, Screen Rotation, and the side keys' handler (a ring at a key's first down, none at its repeats)."""
from harness import *   # noqa: F401,F403  (test/patch.py initialises the harness before loading a module)

KILL = '/mnt/mmc/m1plus-off'
PREV, PLAY, NEXT, VUP, VDOWN = (O[k] for k in ('KEY_PREV', 'KEY_PLAY_PAUSE', 'KEY_NEXT', 'KEY_VOL_UP', 'KEY_VOL_DOWN'))
R, W, MS, H, SW = O['KR_R'], O['KR_W'], O['KR_MS'], O['SCREEN_H'], O['SCREEN_W']
YS = {PREV: O['KR_Y_PREV'], PLAY: O['KR_Y_PLAY'], NEXT: O['KR_Y_NEXT']}
LO, HI = min(YS.values()) - R, max(YS.values()) + R
WY, DRIFT = O['KR_Y_WHEEL'], O['KR_DRIFT']


def setup(lit=True, kill=False, front=True, rot=0):
    """A page in front (the top main window, the top window unless front is False), the screen lit or dark, the real ripples (the page tests stub them)."""
    m = Machine()
    for sym in ('kr_key', 'kr_wheel'): dict.pop(m.handlers, PSYMS[sym], None)
    if kill: m.fs[KILL] = b''
    m.win = m.alloc(0x80)
    m.top_main = m.win
    m.top_window = m.win if front else m.alloc(0x80)
    m.screen(lit)
    m.u.mem_write(pod.DATA['ROTATEMODE'][0], struct.pack('<i', rot))
    return m


def views(m): return [c[1] for c in m.calls if c[0] == 'view_create' and c[1]]


def key(m, k, swapped=0): m.call(PSYMS['kr_key'], a0=k, a1=swapped, count=4000000); return views(m)


def rings(m, v, ms):
    """The view's paint ms into its rings: the fills (colour, x, y, w, h)."""
    m.clock += ms
    m.fills = []
    e = m.alloc(0x40); m.u.mem_write(e, bytes(0x40)); m.setword(e + O['EVENT_PAINT_CANVAS'], 0x22220000)
    m.call(m.bound[(v, O['EVT_BEFORE_PAINT'])][0], a0=v, a1=e, count=40000000)
    return m.fills


def centre(fills):
    ys = [f[2] - (1 << 32) if f[2] >= 1 << 31 else f[2] for f in fills]   # (signed: a ring near the screen's end paints above the view's top)
    return (min(ys) + max(ys) + O['KR_STEP']) / 2 if ys else None


def view_tests(ctx):
    expect = ctx.expect
    m = setup()
    vs = key(m, PREV)
    v = vs[0] if vs else 0
    expect(len(vs) == 1 and m.parent.get(v) == m.win and m.props.get((v, 'sensitive')) == 0,
           f'a press on a lit screen: one view on the page, insensitive (touches pass to the page) ({vs})')
    expect((m.props.get((v, 'x')), m.props.get((v, 'y')), m.props.get((v, 'w')), m.props.get((v, 'h'))) == (0, LO, W, HI - LO),
           f'at the left edge over the keys\' band, a ring\'s radius past the outer keys ({[m.props.get((v, k)) for k in "xywh"]})')
    timers = [t for t in m.wtimers.values() if t[1] == PSYMS['kr_anim']]
    expect(timers == [(v, PSYMS['kr_anim'], O['M1_FADE_MS'])], f'one frame timer on the view ({timers})')
    f = rings(m, v, MS // 3)
    expect(f and all(0 <= x and x + w <= W for _, x, _, w, _ in f) and all(0 <= y < HI - LO for _, _, y, _, _ in f),
           'a third of the way: the ring is drawn inside the view, from its left edge')
    expect(abs(centre(f) - (YS[PREV] - LO)) <= O['KR_STEP'], f'level with the previous key ({centre(f)}, {YS[PREV] - LO})')
    alphas = {c >> 24 for c, *_ in f}
    expect(len(alphas) == 2 and all(0 < a < 255 for a in alphas), f'a ring and its fainter disc, both translucent ({alphas})')
    later = rings(m, v, MS // 3)
    expect(max(f[3] for f in later) > max(x[3] for x in f) and max(c >> 24 for c, *_ in later) < max(alphas), 'later: wider and fainter')
    n = m.run_wtimers(MS * 2, PSYMS['kr_anim'])
    expect(not [t for t in m.wtimers.values() if t[1] == PSYMS['kr_anim']] and m.props.get((v, 'visible')) == 0 and n <= MS // O['M1_FADE_MS'] + 2,
           f'the ring ends after KR_MS: the timer goes, the view is hidden ({n} frames)')
    expect(not rings(m, v, 0), 'and paints nothing')
    expect(key(m, NEXT) == [] and m.props.get((v, 'visible')) == 1, 'the next press reuses the view and shows it')
    expect(abs(centre(rings(m, v, MS // 3)) - (YS[NEXT] - LO)) <= O['KR_STEP'], 'level with the next key')
    key(m, PLAY)
    expect(len(set(round(centre([x for x in rings(m, v, 0) if abs(x[2] - (YS[k] - LO)) < R])) for k in (NEXT, PLAY))) == 2 and
           len([t for t in m.wtimers.values() if t[1] == PSYMS['kr_anim']]) == 1, 'two rings at once, on the one timer')
    other = m.alloc(0x80); m.top_main = m.top_window = other
    vs = key(m, PREV)
    expect(len(vs) == 1 and m.parent.get(vs[0]) == other and ('widget_destroy', v) in [c[:2] for c in m.calls],
           'a press over another page: the old view is destroyed, a new one made there')


def guard_tests(ctx):
    expect = ctx.expect
    for what, kw in (('a dark screen', dict(lit=False)), ('the kill switch', dict(kill=True)), ('a dialog in front of the page', dict(front=False))):
        m = setup(**kw)
        expect(not key(m, PLAY) and not m.wtimers, f'{what}: no ripple')
        m.call(PSYMS['kr_wheel'], a0=1, count=4000000)
        expect(not views(m) and not m.wtimers, f'{what}: no wheel ripple')
    m = setup(); m.create_fail = {'view_create'}
    expect(not key(m, PLAY) and not m.wtimers, 'no view: nothing')
    m = setup(); m.wtimer_fail = True
    vs = key(m, PLAY)
    expect(len(vs) == 1 and m.props.get((vs[0], 'visible')) == 0, 'no frame timer: no ripple (the view stays hidden)')


def wheel_tests(ctx):
    expect = ctx.expect
    for up, sign in ((1, -1), (0, 1)):
        m = setup()
        m.call(PSYMS['kr_wheel'], a0=up, count=4000000)
        vs = views(m)
        v = vs[0] if vs else 0
        top = max(0, WY - R - DRIFT)   # (the band stays on the screen)
        expect(len(vs) == 1 and (m.props.get((v, 'x')), m.props.get((v, 'y')), m.props.get((v, 'w')), m.props.get((v, 'h'))) == (SW - W, top, W, WY + R + DRIFT - top),
               f'wheel {"up" if up else "down"}: a view at the right edge around the wheel ({[m.props.get((v, k)) for k in "xyw"]})')
        f = rings(m, v, MS * 2 // 3)
        expect(f and max(x + w for _, x, _, w, _ in f) == W and min(x for _, x, _, _, _ in f) >= 0, 'the ring grows from the right edge')
        expect(sign * (centre(f) - (WY - top)) > DRIFT // 2, f'and drifts {"up" if up else "down"} ({centre(f)}, {WY - top})')
    cs = []   # both rings start from the one point, KR_Y_WHEEL: at any moment the up and down rings sit evenly either side of it
    for up in (1, 0):
        m = setup()
        m.call(PSYMS['kr_wheel'], a0=up, count=4000000)
        cs.append(centre(rings(m, views(m)[0], MS // 4)))
    top = max(0, WY - R - DRIFT)
    expect(None not in cs and cs[0] < cs[1] and abs((cs[0] + cs[1]) / 2 - (WY - top)) <= O['KR_STEP'], f'the up and down rings start from the one point ({cs}, {WY - top})')
    m = setup(rot=1)
    m.call(PSYMS['kr_wheel'], a0=0, count=4000000)
    v = views(m)[0]
    hi = min(H, WY + R + DRIFT)
    expect((m.props.get((v, 'x')), m.props.get((v, 'y')), m.props.get((v, 'h'))) == (0, H - hi, hi - max(0, WY - R - DRIFT)),
           f'Screen Rotation: the wheel\'s view at the left edge, its band mirrored and on the screen ({[m.props.get((v, k)) for k in "xyh"]})')
    f = rings(m, v, MS * 2 // 3)
    expect(centre(f) - (H - WY - (H - hi)) < -DRIFT // 2, f'and volume down drifts up the screen there, as mirrored ({centre(f)})')


def swap_rotation_tests(ctx):
    expect = ctx.expect
    m = setup()
    v = key(m, PREV, swapped=1)[0]
    expect(abs(centre(rings(m, v, MS // 3)) - (YS[NEXT] - LO)) <= O['KR_STEP'], 'Swap Prev / Next: the previous code from the lower key ripples at that key')
    m = setup(rot=1)
    v = key(m, PREV)[0]
    expect((m.props.get((v, 'x')), m.props.get((v, 'y'))) == (SW - W, H - HI), f'Screen Rotation: the keys\' view at the right edge, upside down ({m.props.get((v, "x"))}, {m.props.get((v, "y"))})')
    f = rings(m, v, MS // 3)
    expect(abs(centre(f) - (H - YS[PREV] - (H - HI))) <= O['KR_STEP'] and max(x + w for _, x, _, w, _ in f) == W, 'the ring from the right edge, at the mirrored height')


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
    expect(starts(ev(down, PLAY)), 'a key down: a ripple')
    expect(not starts(ev(down, PLAY)), 'its repeats: none')
    ev(up, PLAY)
    expect(starts(ev(down, PLAY)), 'after the key up, the next press ripples again')
    expect(not starts(ev(down, VUP)), 'the volume keys are not side keys (their ripple comes with the strip)')


def tinted_tests(ctx):
    """The Tinted background washes the page with the accent: the ring is lifted toward white and stronger, so it stands off a page of its own hue."""
    expect = ctx.expect

    def ring(bg):
        m = setup()
        m.fs['/mnt/data/m1plus/appearance-accent'] = b'4\n'   # Teal
        if bg is not None: m.fs['/mnt/data/m1plus/appearance-background'] = bg
        v = key(m, PREV)[0]
        return max(rings(m, v, MS // 6), key=lambda f: f[0] >> 24)[0]
    black, tint = ring(b'0\n'), ring(b'1\n')
    ch = lambda c: [(c >> s) & 0xff for s in (0, 8, 16)]
    lift = O['KR_TINT_LIFT']
    expect(all(t == b + (255 - b) * lift // 100 for b, t in zip(ch(black), ch(tint))),
           f'Tinted: each channel goes KR_TINT_LIFT % of the way to white ({ch(black)} -> {ch(tint)})')
    expect((tint >> 24) > (black >> 24) and (black >> 24) <= O['KR_ALPHA'] and (tint >> 24) <= O['KR_TINT_ALPHA'],
           f'and its alpha starts from KR_TINT_ALPHA, not KR_ALPHA ({black >> 24}, {tint >> 24})')
    expect(ring(None) == black, 'no background file: Black, the plain accent')


SECTIONS = [view_tests, guard_tests, wheel_tests, swap_rotation_tests, handler_tests, tinted_tests]
