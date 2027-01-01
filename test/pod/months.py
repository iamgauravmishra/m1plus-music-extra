"""Your Months (patch/months.c, docs/modules/months.md): the load on the section's own worker (nothing read on the UI thread), one postcard a past month newest first with its longest heard
album, empty months skipped, at most YM_MONTHS, the month a year back tagged; hidden with no postcard or the switch off; the cache across Home windows; the postcards turned in the section's timer
(a ring around the middle one); the paint; a swipe, a tap on a side postcard, a tap on the middle one (its album plays). The ledger is test/pod/listens.py's format."""
from harness import *   # noqa: F401,F403  (test/patch.py initialises the harness before loading a module)

LS = sibling('listens')
P = pod_pages
NOW = LS.utc(2026, 12, 6, 12)
MONTHS = '/mnt/data/m1plus/home-your-months'
NAMES = ('pod_months', 'pod_ym_month', 'pod_ym_album', 'pod_ym_tag')
CARD = 8 + 2 * O['LSS_NAME'] + O['YM_PATH']   # struct ym_card
STEP, CX, PW = O['YM_STEP'], O['YM_CX'], O['YM_PAPER_W']


def month(y, m, *albums):
    """A month file: each (album, seconds) heard once on the 10th, a listen of its own path."""
    t = LS.utc(y, m, 10, 9)
    return 'M1L1\n' + ''.join(LS.ln(t + 1000 * i, 0, secs, f'Artist {a}', a, f'Song {a}', f'/mnt/mmc/Music/{a}/01.flac') for i, (a, secs) in enumerate(albums))


def fixture():
    return {'2026-12': month(2026, 12, ('Now', 900)),                     # this month: no postcard
            '2026-11': month(2026, 11, ('Rumours', 900), ('Blue', 300)),  # the longest heard album
            '2026-10': month(2026, 10, ('Blue', 200), ('Kind of Blue', 600)),
            '2026-08': month(2026, 8, ('Abbey Road', 500)),               # September: no listen, no postcard
            '2025-12': month(2025, 12, ('Hounds', 400)),                  # a year back: the tag
            '2025-11': month(2025, 11, ('Too Old', 999))}                 # 13 months back: not shown


def home(fs, files=None):
    m = LS.reader(fs); m.wall = NOW
    for k, v in (files or {}).items(): m.fs[k] = v
    for n in NAMES: m.widget(n)
    m.props[(m.widgets['pod_months'], 'visible')] = m.props[(m.widgets['pod_months'], 'sensitive')] = 0
    m.widgets['pod_scrollview'] = m.alloc(0x100); m.u.mem_write(m.widgets['pod_scrollview'], bytes(0x100))
    for i in range(len(P.MENU.rows)): m.widget(f'pod_row{i}')
    hook, at = m._hook, PSYMS['pins_album_act']
    def trap(u, a, s, d):
        if a != at: return hook(u, a, s, d)
        m.calls.append(('play', m.read_cstr(u.reg_read(UC_MIPS_REG_A0)), u.reg_read(UC_MIPS_REG_A3)))
        u.reg_write(UC_MIPS_REG_PC, u.reg_read(UC_MIPS_REG_RA))
    m._hook = trap; m.handlers[at] = 'pins_album_act'
    m.win = m.alloc(0x80); m.calls = []
    m.call(PSYMS['months_start'], a0=m.win, count=40000000)
    return m


def tick(m): m.calls = []; return m.call(PSYMS['ym_data_tick'], a0=0, count=40000000)


def load(m):
    r = tick(m)
    if not m.thread: return r
    fn, arg = m.thread; m.thread = None
    m.call(fn, a0=arg, count=900000000)
    return tick(m)


def up(m): return all(m.props.get((m.widgets['pod_months'], k), 1) == 1 for k in ('visible', 'sensitive'))
def hidden(m): return all(m.props.get((m.widgets['pod_months'], k), 1) == 0 for k in ('visible', 'sensitive'))


def cards(m):
    c = PSYMS['ym_cache']
    n = m.word(c + 4)
    s = lambda a, k: bytes(m.u.mem_read(a, k)).split(b'\0')[0].decode()
    base = c + 12
    return [(m.word(base + i * CARD), m.word(base + i * CARD + 4), s(base + i * CARD + 8, O['LSS_NAME'])) for i in range(n)]


def sec_ticks(m, n=40):
    """The section's own timer, n ticks of YM_TICK_MS."""
    for _ in range(n):
        mine = [(i, v) for i, v in m.wtimers.items() if v[0] == m.widgets['pod_months']]
        if not mine: return
        m.clock += O['YM_TICK_MS']
        for i, (w, fn, _) in mine:
            t = m.alloc(0x60); m.u.mem_write(t, bytes(0x60)); m.setword(t + O['TIMER_CTX'], w)
            if m.call(fn, a0=t, count=900000000) == O['RET_REMOVE']: m.wtimers.pop(i, None)


def paint(m, fonts=True):
    cv = m.alloc(0x80); m.u.mem_write(cv, bytes(0x80))
    if fonts: m.canvas_mem = cv   # the canvas takes each style's font (the harness' block glyphs)
    ev = m.alloc(0x40); m.u.mem_write(ev, bytes(0x40)); m.setword(ev + O['EVENT_PAINT_CANVAS'], cv)
    fn, cx = m.bound[(m.widgets['pod_months'], O['EVT_BEFORE_PAINT'])]
    m.blits, m.fills = [], []
    m.calls = []
    m.texts = []
    m.call(fn, a0=cx, a1=ev, count=40000000)
    return list(m.blits), list(m.fills), list(m.texts)


def pixels(m, b):
    data, w, h = m.bitmaps[b]
    return w, h, struct.unpack(f'<{w * h}I', bytes(m.u.mem_read(data, w * h * 4)))


def turned_at(m, blits, x):
    """The turned postcard bitmap drawn with its centre at x."""
    return next(b[0] for b in blits if b[2][2:] == (O['YM_BMP_W'], O['YM_BMP_H']) and b[2][0] + O['YM_BMP_W'] // 2 == x)


def ink(px, w, x0, y0, x1, y1, rgb):
    """How many pixels of the box are the colour rgb (alpha ignored)."""
    return sum(1 for y in range(y0, y1) for x in range(x0, x1) if px[y * w + x] & 0xffffff == rgb & 0xffffff)


def send(m, evt, x, y):
    e = m.alloc(0x40); m.u.mem_write(e, bytes(0x40)); m.setword(e + O['PE_X'], x); m.setword(e + O['PE_Y'], y)
    fn, cx = m.bound[(m.widgets['pod_months'], evt)]
    m.calls = []
    m.call(fn, a0=cx, a1=e, count=40000000)
    return list(m.calls)


def load_tests(ctx):
    expect = ctx.expect
    m = home(fixture())
    expect(hidden(m) and ('timer_add', PSYMS['ym_data_tick'], O['YM_MS']) in m.calls and not m.thread and not [c for c in m.calls if c[0] == 'open' and '/listens/' in str(c[1])],
           'Home opens: hidden, the timer armed, no worker yet, nothing read on the UI thread')
    r = tick(m)
    expect(r == O['RET_REPEAT'] and m.thread and not [c for c in m.calls if c[0] == 'open' and '/listens/' in str(c[1])], 'the first tick starts the worker')
    fn, arg = m.thread; m.thread = None; m.calls = []
    m.call(fn, a0=arg, count=900000000)
    expect(not [c for c in m.calls if c[0] in ('widget_set_visible', 'widget_set_text_utf8', 'timer_add')], 'the worker touches no widget')
    tick(m)
    got = cards(m)
    expect(got == [(2026, 11, 'Rumours'), (2026, 10, 'Kind of Blue'), (2026, 8, 'Abbey Road'), (2025, 12, 'Hounds')],
           f'the postcards: the past months newest first, each its longest heard album; this month, an empty month and one 13 months back left out ({got})')
    expect(up(m), 'the section shows')
    # the cache: the next Home shows them at once
    m2 = home(fixture()); m2.u.mem_write(PSYMS['ym_cache'], bytes(m.u.mem_read(PSYMS['ym_cache'], 12 + CARD * O['YM_MONTHS'])))
    m2.calls = []; m2.call(PSYMS['months_start'], a0=m2.alloc(0x80), count=40000000)
    expect(up(m2) and not [c for c in m2.calls if c[0] == 'timer_add' and c[1] == PSYMS['ym_data_tick']], 'the same month: the next Home shows the postcards at once and reads nothing')
    # no past month: hidden
    m = home({'2026-12': month(2026, 12, ('Now', 900))}); load(m)
    expect(hidden(m) and cards(m) == [], 'only this month\'s listens: no postcard, hidden')
    m = home({'2026-11': month(2026, 11, ('One', 300))}); load(m)
    expect(up(m) and cards(m) == [(2026, 11, 'One')], 'one past month: one postcard')
    m = home(fixture(), files={MONTHS: b'0\n'}); load(m)
    expect(hidden(m) and not m.thread, 'the switch off: hidden, nothing read')
    m2 = home({}); m2.fs.clear(); load(m2)
    expect(hidden(m2), 'no ledger: hidden')
    # midnight between the start and the worker's run: the worker reads the day the job was started on (the UI thread's localtime: never called on the worker, whose buffer it shares)
    m = home(fixture()); m.wall = LS.utc(2026, 11, 30, 23) + 3599
    tick(m); fn, arg = m.thread; m.thread = None
    m.wall = LS.utc(2026, 12, 1, 0) + 1; m.calls = []; reads = getattr(m, 'clock_reads', 0)
    m.call(fn, a0=arg, count=900000000)
    reads = getattr(m, 'clock_reads', 0) - reads; m.wall = LS.utc(2026, 11, 30, 23) + 3599; tick(m)
    got = cards(m)
    expect(reads == 0 and got == [(2026, 10, 'Kind of Blue'), (2026, 8, 'Abbey Road'), (2025, 12, 'Hounds'), (2025, 11, 'Too Old')],
           f'a worker that runs after midnight lists the months before the one it was started in (November: not shown; a year back from it, November 2025, is), and reads no clock ({got})')


def paint_tests(ctx):
    expect = ctx.expect
    m = home(fixture()); load(m)
    blits, fills, texts = paint(m)
    paper = [f for f in fills if f[0] == O['YM_PAPER_RGB']]
    py = O['YM_CARD_Y'] + O['YM_BMP_H'] // 2 - O['YM_PAPER_H'] // 2
    expect(sorted(f[1:3] for f in paper) == [(CX - PW // 2, py), (CX + STEP - PW // 2, py)] and paper[-1][1] == CX - PW // 2,
           f'before they are turned: the middle postcard and the next one, level papers at their places, the middle one last (on top) ({[f[1:3] for f in paper]})')
    sec_ticks(m, 20)
    blits, fills, texts = paint(m)
    xs = sorted(b[2][0] for b in blits if b[2][2:] == (O['YM_BMP_W'], O['YM_BMP_H']))
    expect(xs == [CX - O['YM_BMP_W'] // 2, CX + STEP - O['YM_BMP_W'] // 2] and not [f for f in fills if f[0] == O['YM_PAPER_RGB']],
           f'turned: two postcards drawn as their bitmaps, the middle one and the next ({xs})')
    live = len([b for b in m.bitmaps])
    expect(live >= 3 and live <= 2 * O['YM_RING'] + 3, f'the ring: the middle one and {O["YM_RING"]} each side at most ({live} bitmaps)')
    expect(not texts, f'the lines are in the turned postcards, not drawn over them ({texts})')
    w, h, px = pixels(m, turned_at(m, blits, CX))
    oy, ox = (h - O['YM_PAPER_H']) // 2, (w - PW) // 2
    month_ink = ink(px, w, ox, oy + O['YM_MONTH_Y'], ox + PW, oy + O['YM_MONTH_Y'] + O['YM_MONTH_H'], O['YM_MONTH_RGB'])
    album_ink = ink(px, w, ox, oy + O['YM_ALBUM_Y'], ox + PW, oy + O['YM_ALBUM_Y'] + O['YM_ALBUM_H'], O['YM_ALBUM_INK'])
    expect(month_ink > 100 and album_ink > 50, f'the month and the album are inked into the paper under the cover, in their colours ({month_ink}, {album_ink} px)')
    rows = [y for y in range(h) if any(px[y * w + x] & 0xffffff == O['YM_MONTH_RGB'] & 0xffffff for x in range(w))]
    left = [min(x for x in range(w) if px[y * w + x] & 0xffffff == O['YM_MONTH_RGB'] & 0xffffff) for y in (rows[1], rows[-2])]
    expect(abs(left[0] - left[1]) >= 1, f'the month line is turned with the postcard: its left edge moves from its top row to its bottom row ({left})')
    m2 = home(fixture()); load(m2); paint(m2, fonts=False); sec_ticks(m2, 20)
    _, _, texts2 = paint(m2, fonts=False)
    expect(len(texts2) >= 4, f'without the fonts the lines are drawn level over each postcard ({len(texts2)} lines)')
    y = O['YM_CARD_Y'] + 80
    m.glyphs = []
    for _ in range(3):   # to the last postcard, the month a year back
        send(m, O['EVT_POINTER_DOWN'], CX + PW // 2 + 10, y); send(m, O['EVT_POINTER_UP'], CX + PW // 2 + 10, y); sec_ticks(m, 30)
    blits, _, _ = paint(m)
    w, h, px = pixels(m, turned_at(m, blits, CX))
    oy, ox = (h - O['YM_PAPER_H']) // 2, (w - PW) // 2
    t0 = O['YM_PAD'] + O['YM_TAG_INSET']
    tag = ink(px, w, ox + t0, oy + t0, ox + t0 + 40, oy + t0 + O['YM_TAG_H'], O['YM_TAG_RGB'])
    expect(tag > 100, f'the month a year back: the tag\'s capsule on its cover\'s top left corner ({tag} px)')
    drawn = ''.join(chr(c) for c, _ in m.glyphs)
    expect('December 2025' in drawn and 'a year ago' in drawn, f'its month line whole and the tag\'s words inked ({drawn[-60:]!r})')


def touch_tests(ctx):
    expect = ctx.expect
    DOWN, MOVE, UP = O['EVT_POINTER_DOWN'], O['EVT_POINTER_MOVE'], O['EVT_POINTER_UP']
    y = O['YM_CARD_Y'] + 80
    m = home(fixture()); load(m); paint(m); sec_ticks(m, 20)   # (the first paint lays the lines out: the postcards are turned after it)
    send(m, DOWN, CX, y)
    send(m, MOVE, CX - 20, y + 2); send(m, MOVE, CX - 60, y + 3); send(m, UP, CX - 60, y + 3)
    sec_ticks(m, 30)
    blits, _, _ = paint(m)
    xs = sorted(b[2][0] + O['YM_BMP_W'] // 2 for b in blits if b[2][2:] == (O['YM_BMP_W'], O['YM_BMP_H']))
    expect(CX in xs and CX - STEP in xs, f'a swipe left of 60 px: the next postcard settles in the middle, the first at the left ({xs})')
    send(m, DOWN, CX + PW // 2 + 10, y); send(m, UP, CX + PW // 2 + 10, y); sec_ticks(m, 30)
    send(m, DOWN, CX, y); calls = send(m, UP, CX, y)
    played = [c for c in calls if c[0] == 'play']
    expect(played and played[0][1] == 'Abbey Road', f'a tap on the right postcard brings it to the middle; a tap on the middle one plays its album ({played})')
    send(m, DOWN, CX - PW // 2 - 10, y); send(m, UP, CX - PW // 2 - 10, y); sec_ticks(m, 30)
    send(m, DOWN, CX, y); calls = send(m, UP, CX, y)
    played = [c for c in calls if c[0] == 'play']
    expect(played and played[0][1] == 'Kind of Blue', f'a tap on the left one goes back a postcard ({played})')
    # the direction lock: a sideways swipe turns the list's vertical sliding off until the release
    SV, LIFT = m.widgets['pod_scrollview'], PSYMS['m1_lift_sv']
    send(m, DOWN, CX, y); send(m, MOVE, CX - 9, y + 2)
    locked = m.props.get((SV, 'yslidable')) == 0 and m.word(LIFT) == SV
    send(m, MOVE, CX - 9, y + 40); send(m, UP, CX - 9, y + 40); sec_ticks(m, 30)
    expect(locked and m.props.get((SV, 'yslidable')) == 1 and m.word(LIFT) == 0, f'a swipe 9 px sideways locks the list (yslidable 0, m1_lift_sv), the release gives it back ({m.props.get((SV, "yslidable"))})')
    send(m, DOWN, CX, y); send(m, MOVE, CX - 9, y + 1)
    fn, cx = m.bound[(m.widgets['pod_months'], O['EVT_POINTER_ABORT'])]; m.call(fn, a0=cx, a1=0, count=4000000); sec_ticks(m, 30)
    expect(m.props.get((SV, 'yslidable')) == 1 and m.word(LIFT) == 0, 'an abort gives the list back too')
    send(m, DOWN, CX, y); send(m, MOVE, CX + 3, y + 12)
    expect(m.props.get((SV, 'yslidable'), 1) == 1 and m.word(LIFT) == 0, 'a move more up or down than sideways leaves the list alone')
    send(m, UP, CX + 3, y + 12); sec_ticks(m, 30)
    # a vertical drag: the list takes it (abort), the stack stays
    send(m, DOWN, CX, y); send(m, MOVE, CX + 3, y + 40)
    fn, cx = m.bound[(m.widgets['pod_months'], O['EVT_POINTER_ABORT'])]; m.call(fn, a0=cx, a1=0, count=4000000); sec_ticks(m, 30)
    send(m, DOWN, CX, y); calls = send(m, UP, CX, y)
    expect([c for c in calls if c[0] == 'play'][0][1] == 'Kind of Blue', 'a drag up or down moves nothing: the list keeps it')


SECTIONS = [load_tests, paint_tests, touch_tests]
