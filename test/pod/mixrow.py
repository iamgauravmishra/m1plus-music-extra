"""Your Mixes on Home (patch/mixrow.c, docs/modules/mixrow.md): the mixes made from the library (one query a tick over a sqlite model of songtable, oftenplay and recentplay, through
the Library filter), the Home row (shown once a mix is made, its cards painted, a swipe sideways) and a card's tap opening the Daily Mix page for that mix.
Sections: mixes, home."""
import sqlite3
from harness import *   # noqa: F401,F403  (test/patch.py initialises the harness before loading a module)
import pod_ui   # noqa: E402

SWITCH = '/mnt/data/m1plus/home-made-for-you'
N = 40
PODCAST = '/mnt/mmc/podcasts/Show/ep1.mp3'


def path(i): return f'/mnt/mmc/A/{i:02d}.flac'


def db(rock=9, forgot=15):
    """40 songs: Jazz 0..22, Rock 23..23+rock-1, Pop the rest (8); the 1990s 10..25, the 2000s 26..39, no year 0..9. Played: 0..4 recently (and often), 5..5+forgot-1 often (3 plays),
    a podcast episode often; never played: the rest."""
    c = sqlite3.connect(':memory:')
    c.execute('create table songtable(id INTEGER PRIMARY KEY, filename, fileurl, style, year)')
    c.execute('create table oftenplay(id INTEGER PRIMARY KEY, filename, fileurl, track)')
    c.execute('create table recentplay(id INTEGER PRIMARY KEY, filename, fileurl)')
    for i in range(N):
        style = 'Jazz' if i < 23 else 'Rock' if i < 23 + rock else 'Pop'
        year = '' if i < 10 else str(1990 + i % 10) if i < 26 else str(2000 + i % 10)
        c.execute('insert into songtable(filename, fileurl, style, year) values (?,?,?,?)', (f'{i:02d}.flac', path(i), style, year))
    for i in range(5):
        c.execute('insert into oftenplay(filename, fileurl, track) values (?,?,?)', (f'{i:02d}.flac', path(i), '7'))
        c.execute('insert into recentplay(filename, fileurl) values (?,?)', (f'{i:02d}.flac', path(i)))
    for i in range(5, 5 + forgot):
        c.execute('insert into oftenplay(filename, fileurl, track) values (?,?,?)', (f'{i:02d}.flac', path(i), '2'))
    c.execute('insert into oftenplay(filename, fileurl, track) values (?,?,?)', ('ep1.mp3', PODCAST, '9'))
    c.execute("insert into songtable(filename, fileurl, style, year) values ('ep1.mp3', ?, 'Jazz', '1995')", (PODCAST,))
    return c


def home(files=None, **kw):
    m = Machine()
    m.clock = 1000
    m.sql_db = db(**kw)
    for k, v in (files or {}).items(): m.fs[k] = v
    for nm in pod_ui.MX_NAMES: m.widget(nm)
    m.props[(m.widgets['pod_mixes'], 'visible')] = m.props[(m.widgets['pod_mixes'], 'sensitive')] = 0
    m.widgets['pod_scrollview'] = m.alloc(0x100); m.u.mem_write(m.widgets['pod_scrollview'], bytes(0x100))
    for i in range(len(pod_pages.MENU.rows)): m.widget(f'pod_row{i}')
    m.win = m.alloc(0x80)
    return m


def start(m):
    m.calls = []
    m.call(PSYMS['mixrow_start'], a0=m.win, count=40000000)
    return m


def tick(m, after=0):
    m.clock += after; m.calls = []
    return m.call(PSYMS['mx_tick'], a0=0, count=400000000)


def make(m, steps=8):
    """Home opens and the mixes are made: the first tick, then one a step (a chunk of the library each)."""
    start(m); tick(m, O['MX_FIRST_MS'])
    for _ in range(steps): tick(m, O['MX_STEP_MS'])
    return m


def cards(m):
    """The cards as the row holds them: (title, [paths]) each (mx.m[i]: its title, then its line, tones, count and path pointers)."""
    base, out = PSYMS['mx'], []
    end = next(e + 1 for b, e, _ in m.u.mem_regions() if b <= base <= e)   # (mx may sit near the end of the mapped data: the release layout)
    raw = bytes(m.u.mem_read(base, min(0x800, end - base)))
    at = None
    for i in range(0, min(0x200, len(raw)), 4):   # the first card's title: the first of mx.m (after the window's widgets and the row's words)
        n = m.word(base + i + 140) if i + 144 < len(raw) else 0
        if raw[i] and 0 < n <= O['MIX_SONGS'] and raw[i:i + 64].split(b'\0')[0].decode('utf-8', 'replace').isprintable() and raw[i + 64]:
            at = i; break
    if at is None: return out
    for k in range(m.word(base + at - 4)):   # (mx.n, the word before mx.m)
        c = base + at + 252 * k
        title = m.read_cstr(c)
        out.append((title, [m.read_cstr(m.word(c + 144 + 4 * j)) for j in range(m.word(c + 140))]))
    return out


def up(m): return all(m.props.get((m.widgets['pod_mixes'], k), 1) == 1 for k in ('visible', 'sensitive'))
def hidden(m): return all(m.props.get((m.widgets['pod_mixes'], k), 1) == 0 for k in ('visible', 'sensitive'))
def armed(m, ms=None): return any(c[0] == 'timer_add' and c[1] == PSYMS['mx_tick'] and (ms is None or c[2] == ms) for c in m.calls)


def paint(m):
    ev = m.alloc(0x40); m.u.mem_write(ev, bytes(0x40)); m.setword(ev + O['EVENT_PAINT_CANVAS'], m.alloc(0x80))
    fn, cx = m.bound[(m.widgets['pod_mx_row'], O['EVT_AFTER_PAINT'])]
    m.blits, m.texts, m.fills = [], [], []
    m.call(fn, a0=cx, a1=ev, count=400000000)
    return [(t, r[0]) for t, r in m.texts]


def send(m, evt, x, y):
    e = m.alloc(0x40); m.u.mem_write(e, bytes(0x40)); m.setword(e + O['PE_X'], x); m.setword(e + O['PE_Y'], y)
    fn, cx = m.bound[(m.widgets['pod_mx_row'], O[evt])]
    m.call(fn, a0=cx, a1=e, count=1 << 32)


def mixes_tests(ctx):
    expect = ctx.expect
    m = start(home())
    expect(hidden(m) and armed(m, O['MX_FIRST_MS']) and not m.__dict__.get('queries'), 'Home opens: hidden, the timer armed, no query before it fires')
    m = make(home())
    qs = m.__dict__.get('queries', [])
    expect(len(qs) == 3 and all(q.endswith(f" order by id limit {O['MX_CHUNK']}") and ' where id>0 ' in q for q in qs),
           f'a small library: three queries, one a tick, each a chunk of MX_CHUNK rows by id from the start: Forgotten Favorites, the counts, the samples ({qs})')
    t = paint(m)
    X, TX = O['MX_X'], O['MX_TEXT_X']
    expect([s for s, _ in t] == ['Forgotten', 'Favorites', 'Not heard', 'lately', 'Never Played', 'Still unheard'] and t[4][1] == X + O['MX_STEP'] + TX,
           f'the cards in view: Forgotten Favorites (its name on two lines) and Never Played, each its name and line, MX_STEP apart ({t})')
    ys = [r[1] for _, r in m.texts]
    expect(ys[:5] == [O['MX_TITLE_Y'] - O['MX_TITLE_H'], O['MX_TITLE_Y'], O['MX_SUB_Y'], O['MX_SUB_Y'] + O['MX_SUB_H'], O['MX_TITLE_Y']],
           f'a name of two lines ends where a name of one is; a line of two goes on under it ({ys})')
    c = dict(cards(m))
    expect(list(c) == ['Forgotten Favorites', 'Never Played', '1990s', 'Jazz'], f'the cards: Rock has 9 songs, under MX_MIN: no card ({list(c)})')
    expect(sorted(c['Forgotten Favorites']) == [path(i) for i in range(5, 20)], f'Forgotten Favorites: played 3 times or more, not among the last played, no podcast ({sorted(c["Forgotten Favorites"])})')
    expect(sorted(c['Never Played']) == [path(i) for i in range(20, N)], f'Never Played: the songs in neither list (no podcast: the filter) ({c["Never Played"]})')
    expect(sorted(c['1990s']) == [path(i) for i in range(10, 26)] and sorted(c['Jazz']) == [path(i) for i in range(23)],
           f'the top decade (the 1990s) and the top genre (Jazz): all their songs, fewer than MIX_SONGS ({c["1990s"]}, {c["Jazz"]})')
    expect(c['Never Played'] != sorted(c['Never Played']), 'a mix is in a random order, not the library\'s')
    # a play list row with no path (NULL) leaves Never Played and Forgotten Favorites as they are (NOT IN over a NULL is no row)
    m = home(); m.sql_db.execute("insert into oftenplay(filename, fileurl, track) values ('x', NULL, '5')"); m.sql_db.execute("insert into recentplay(filename, fileurl) values ('x', NULL)"); make(m)
    c = dict(cards(m))
    expect(sorted(c.get('Never Played', [])) == [path(i) for i in range(20, N)] and len(c.get('Forgotten Favorites', [])) == 15,
           f'a NULL path in Most Played and Recently Played: the same mixes ({[(k, len(v)) for k, v in c.items()]})')
    # fewer than MX_MIN, a podcast dropped
    m = make(home(forgot=9))
    t = [s for s, _ in paint(m)]
    expect(t[:2] == ['Never Played', 'Still unheard'], f'9 forgotten songs (the podcast episode dropped): no Forgotten Favorites card ({t})')
    m = home(); m.sql_db = sqlite3.connect(':memory:'); make(m)
    expect(hidden(m) and not armed(m), 'no tables (every query fails): no card, hidden, the making over')
    # a large library: a chunk a step, the work of a step bounded; a fair sample of the whole library
    BIG = 5000
    m = home(); d = m.sql_db
    d.executemany('insert into songtable(filename, fileurl, style, year) values (?,?,?,?)',
                  [(f'b{i}.flac', f'/mnt/mmc/B/{i:05d}.flac', 'Rock' if i % 3 else 'Soul', str(1970 + i % 40)) for i in range(BIG)])
    d.executemany('insert into oftenplay(filename, fileurl, track) values (?,?,?)', [(f'b{i}.flac', f'/mnt/mmc/B/{i:05d}.flac', '4') for i in range(0, BIG, 7)])
    ops = []
    def counted(q):
        k = [0]; d.set_progress_handler(lambda: k.__setitem__(0, k[0] + 1), 100); d.execute(q).fetchall(); d.set_progress_handler(None, 0); return k[0] * 100
    start(m); tick(m, O['MX_FIRST_MS']); steps = 1
    while armed(m) and steps < 400:
        n0 = len(m.__dict__.get('queries', [])); tick(m, O['MX_STEP_MS']); steps += 1
        new = m.__dict__.get('queries', [])[n0:]
        expect(len(new) <= 1, f'one query a step at most ({len(new)})')
    qs = m.__dict__.get('queries', [])
    ops = [counted(q) for q in qs]
    per = BIG // O['MX_CHUNK'] + 1
    print(f'  {BIG} songs: {len(qs)} steps of the making, {O["MX_STEP_MS"]} ms apart; SQLite VM steps a query: max {max(ops):,}, all {sum(ops):,}')
    expect(not armed(m) and len(qs) <= 2 * per + 2 * (BIG // 7 // O['MX_CHUNK'] + 1) and max(ops) < 150000, f'{BIG} songs: made in {len(qs)} chunks, each under 150k SQLite steps ({max(ops):,})')
    c = dict(cards(m))
    nv = c.get('Never Played', [])
    idx = sorted(int(p[-10:-5]) for p in nv)
    expect(len(nv) == O['MIX_SONGS'] == len(set(nv)) and all(i % 7 for i in idx) and idx[-1] - idx[0] > BIG // 2,
           f'Never Played: MIX_SONGS songs, none played, from all over the library ({idx})')
    expect('Rock' in c and 'Soul' in c and len(c['Rock']) == O['MIX_SONGS'] and all(int(p[-10:-5]) % 3 for p in c['Rock']),
           f'the top genres by their songs, each a sample of its own ({[(k, len(v)) for k, v in c.items()]})')
    # the list moving: a step waits
    m = home(); start(m); tick(m, O['MX_FIRST_MS'])
    sv = m.widgets['pod_scrollview']; m.u.mem_write(sv + O['SC_PRESSED'], b'\1'); m.u.mem_write(sv + O['SC_DRAGGED'], b'\1')
    n0 = len(m.__dict__.get('queries', [])); tick(m, O['MX_STEP_MS'])
    expect(len(m.__dict__.get('queries', [])) == n0 and armed(m, O['MX_STEP_MS']), 'a finger dragging the list: the step waits for it')


def home_tests(ctx):
    expect = ctx.expect
    m = make(home())
    expect(up(m), 'a mix made: shown')
    X, TX = O['MX_X'], O['MX_TEXT_X']
    paint(m)
    bl = [b[2] for b in m.blits if b[2][2] == O['MX_W'] and b[2][3] == O['MX_H']]
    expect([b[0] for b in bl] == [X, X + O['MX_STEP']], f'the two cards in view are their bitmaps ({bl})')
    paint(m)
    expect(not [c for c in m.calls if c[0] == 'bitmap_create_ex'][2:], 'a second paint makes no bitmap')
    # a swipe holds the list
    send(m, 'EVT_POINTER_DOWN', 250, 40); send(m, 'EVT_POINTER_MOVE', 200, 40); send(m, 'EVT_POINTER_MOVE', 150, 40)
    expect(m.word(PSYMS['m1_lift_sv']) == m.widgets['pod_scrollview'], 'a swipe sideways holds the list still')
    send(m, 'EVT_POINTER_UP', 150, 40)
    for _ in range(40): tick(m, O['MX_TICK_MS'])
    t = paint(m)
    expect(m.word(PSYMS['m1_lift_sv']) == 0 and t[0] == ('Never Played', X + TX), f'released: the list free again, the row at the second card ({t[:2]})')
    # a tap opens the Daily Mix page for that mix
    m = make(home())
    for i in range(N): m.fs[path(i)] = b'x'
    m.class_lists[0xf001] = [m.record(path=path(i), title=f'{i:02d}.flac', name=f'{i:02d}.flac', album='A') for i in range(N)]
    for r in m.class_lists[0xf001]: m.setword(r + O['REC_TYPE'], 8)
    m.calls = []
    send(m, 'EVT_POINTER_DOWN', X + O['MX_STEP'] + 30, 40); send(m, 'EVT_POINTER_UP', X + O['MX_STEP'] + 30, 40)
    for _ in range(80):
        if ('window_open', 'm1plus_dailymix') in m.calls: break
        m.clock += 16
        for fn in [c[1] for c in m.calls if c[0] == 'timer_add' and c[1] != PSYMS['mx_tick']][-1:]: m.call(fn, a0=0, count=1 << 32)
    q = [c[2] for c in m.calls if c[0] == 'toolsQueryDbTable' and c[2].startswith('select * from songtable where fileurl in (')]
    expect(q and all(f"'{path(i)}'" in q[0] for i in range(20, N)) and ('window_open', 'm1plus_dailymix') in m.calls,
           f'a tap on Never Played: the page asks the library for its songs and opens ({[c[:2] for c in m.calls if c[0] == "window_open"]})')
    # the switch, the kill switch
    m = make(home(files={SWITCH: b'0\n'}))
    expect(hidden(m) and not m.__dict__.get('queries'), 'the switch off: hidden, no query')
    m = home(); m.present.add('/mnt/mmc/m1plus-off'); m.fs['/mnt/mmc/m1plus-off'] = b''; make(m)
    expect(hidden(m), 'the kill switch: hidden')


SECTIONS = [mixes_tests, home_tests]
