"""Album of the Day on Home (patch/aotd.c, docs/modules/aotd.md): one album of the library a day, kept on the card in .m1plus/album-of-day with the last picks; a new day picks on the timer
AD_PICK_MS after Home opened (never before the first frame), from the day's start row the first album not among the last picks; no clock keeps the last pick; a damaged or long file is
ignored; the switch and the kill switch hide it; a tap on the card opens the album's page."""
from harness import *   # noqa: F401,F403  (test/patch.py initialises the harness before loading a module)
import pod_ui   # noqa: E402

AD_FILE = '/mnt/mmc/.m1plus/album-of-day'
AOTD = '/mnt/data/m1plus/home-album-of-day'
MAGIC = 'M1PLUS-AOTD 1\n'
DAY0 = 20000                      # 2024-10-04 (local = UTC in these tests)
ALBUMS = [(f'Album {i:02}', f'Artist {i % 4}', 1990 + i) for i in range(10)]
M32 = 0xffffffff
TRAPS = ('cc_open_album',)


def ad_mix(d):
    h = (d * 0x9e3779b1) & M32
    h ^= h >> 15; h = (h * 0x85ebca6b) & M32; h ^= h >> 13; h = (h * 0xc2b2ae35) & M32; h ^= h >> 16
    return h


def machine(albums=ALBUMS, day=DAY0, files=None, present=()):
    m = Machine()
    m.wall = day * 86400 + 9 * 3600; m.tz = 0; m.clock = 1000
    lib = [m.record(album=a, artist=r, path=f'/mnt/mmc/m/{i}/1.flac', rid=100 + i) for i, (a, r, _) in enumerate(albums)]
    m.class_lists[O['CLASS_ALBUMS']] = lib
    m.lib = lib
    for k, v in (files or {}).items(): m.fs[k] = v
    m.present.update(present)
    for n in pod_ui.AD_NAMES: m.widget(n)
    m.props[(m.widgets['pod_aotd'], 'visible')] = m.props[(m.widgets['pod_aotd'], 'sensitive')] = 0
    m.widgets['pod_scrollview'] = m.alloc(0x100); m.u.mem_write(m.widgets['pod_scrollview'], bytes(0x100))
    for i in range(len(pod_pages.MENU.rows)): m.widget(f'pod_row{i}')
    hook, at = m._hook, {PSYMS[n]: n for n in TRAPS}
    def trap(u, a, s, d):
        if a not in at: return hook(u, a, s, d)
        m.calls.append((at[a], u.reg_read(UC_MIPS_REG_A0), u.reg_read(UC_MIPS_REG_A2)))
        u.reg_write(UC_MIPS_REG_V0, 0); u.reg_write(UC_MIPS_REG_PC, u.reg_read(UC_MIPS_REG_RA))
    m._hook = trap
    for a, n in at.items(): m.handlers[a] = n
    m.win = m.alloc(0x80)
    return m


def start(m):
    m.calls = []
    m.call(PSYMS['aotd_start'], a0=m.win, count=40000000)
    return m


def tick(m, after=0):
    m.clock += after; m.calls = []
    return m.call(PSYMS['ad_tick'], a0=0, count=400000000)


def fg(m):
    fn, c = m.bound[(m.win, O['EVT_WINDOW_TO_FG'])]; m.calls = []
    m.call(fn, a0=c, a1=0, count=40000000)


def up(m): return all(m.props.get((m.widgets['pod_aotd'], k), 1) == 1 for k in ('visible', 'sensitive'))
def hidden(m): return all(m.props.get((m.widgets['pod_aotd'], k), 1) == 0 for k in ('visible', 'sensitive'))
def armed(m, ms=None): return any(c[0] == 'timer_add' and c[1] == PSYMS['ad_tick'] and (ms is None or c[2] == ms) for c in m.calls)
def lib_read(m): return any(c[0] == 'loadLocalClassList' for c in m.calls) or any(c[0] == 'loadAlbumList' for c in m.calls)


def paint(m):
    ev = m.alloc(0x40); m.u.mem_write(ev, bytes(0x40)); m.setword(ev + O['EVENT_PAINT_CANVAS'], m.alloc(0x80))
    fn, cx = m.bound[(m.widgets['pod_ad_card'], O['EVT_AFTER_PAINT'])]
    m.blits, m.texts, m.fills = [], [], []
    m.call(fn, a0=cx, a1=ev, count=40000000)
    return [t for t, _ in m.texts]


def parse(m):
    t = m.fs[AD_FILE].decode()
    assert t.startswith(MAGIC), t
    lines = t[len(MAGIC):].split('\n')
    day, key, ckey, tone = (int(x, 16) for x in lines[0].split(' '))
    album, artist, path = lines[1].split('\t')
    return dict(day=day, key=key, album=album, artist=artist, path=path, hist=[int(x, 16) for x in lines[2:-1]])


def key_of(m, i):
    return m.call(PSYMS['cc_album_key'], a0=m.lib[i], count=100000) & M32


def model_pick(m, day, hist):
    """ad_pick: from the day's start row, the first album not among the last picks (at most half the albums); else the start row's."""
    n = len(m.lib); use = hist[:min(len(hist), n // 2)]
    s = ad_mix(day) % n
    for i in range(n):
        k = (s + i) % n
        if key_of(m, k) not in use: return k
    return s


def file_text(day, key, album, artist, path, hist, ckey=None, tone=0):
    return (MAGIC + f'{day:x} {key:x} {ckey or key:x} {tone:x}\n{album}\t{artist}\t{path}\n' + ''.join(f'{h:x}\n' for h in hist)).encode()


def pick_tests(ctx):
    expect = ctx.expect
    m = start(machine())
    expect(hidden(m) and armed(m, O['AD_MS']) and not lib_read(m) and AD_FILE not in [c[1] for c in m.calls if c[0] == 'open'],
           'Home opens: hidden, the timer armed, nothing read before the first frame')
    tick(m, 150)
    expect(hidden(m) and armed(m) and not lib_read(m) and AD_FILE not in m.fs, f'the first tick, inside AD_PICK_MS: the file looked at, no pick yet, the timer again ({[c for c in m.calls if c[0] == "timer_add"]})')
    tick(m, O['AD_PICK_MS'])
    calls = list(m.calls)
    want = model_pick(m, DAY0, [])
    f = parse(m) if AD_FILE in m.fs else {}
    expect(up(m) and f.get('album') == ALBUMS[want][0] and f.get('day') == DAY0 and f.get('hist') == [key_of(m, want)],
           f'past AD_PICK_MS: the day\'s album picked, shown and written with its day and the history ({f}, want {ALBUMS[want][0]})')
    expect(('rename', AD_FILE + '.tmp', AD_FILE) in calls, 'written atomically')
    texts = paint(m)
    expect(texts == [ALBUMS[want][0], ALBUMS[want][1]], f'the card: the album and the artist ({texts})')
    # the next Home the same day: the file is not read again, no pick
    start(m); tick(m, 200)
    expect(up(m) and not lib_read(m) and not [c for c in m.calls if c[0] == 'rename'], 'the next Home the same day: the same card, the library not read, nothing written')
    # a new boot the same day: read from the file
    m2 = machine(files={AD_FILE: m.fs[AD_FILE]}); start(m2); tick(m2, 150)
    expect(up(m2) and not lib_read(m2) and paint(m2)[0] == ALBUMS[want][0], 'after a restart the same day: the file\'s pick, no library read')
    # day after day: no repeat while the history covers it
    seen, f = [want], m.fs[AD_FILE]
    for d in range(1, 5):
        md = machine(day=DAY0 + d, files={AD_FILE: f}); start(md); tick(md, 150); tick(md, O['AD_PICK_MS'])
        p = parse(md); f = md.fs[AD_FILE]
        idx = [a[0] for a in ALBUMS].index(p['album'])
        expect(idx == model_pick(md, DAY0 + d, [key_of(md, i) for i in reversed(seen)]) and idx not in seen and p['hist'][0] == key_of(md, idx) and len(p['hist']) == d + 1,
               f'day {d}: a new album, none of the last picks ({p["album"]}, seen {seen})')
        seen.append(idx)
    # a small library turns: half its albums at most are held back
    small = ALBUMS[:2]
    ms = machine(albums=small); start(ms); tick(ms, 150); tick(ms, O['AD_PICK_MS'])
    first = parse(ms)['album']
    ms2 = machine(albums=small, day=DAY0 + 1, files={AD_FILE: ms.fs[AD_FILE]}); start(ms2); tick(ms2, 150); tick(ms2, O['AD_PICK_MS'])
    expect(parse(ms2)['album'] != first, 'two albums: the other one the next day')
    # the history is capped
    hist = list(range(1, O['AD_HIST'] + 10))
    mh = machine(day=DAY0 + 1, files={AD_FILE: file_text(DAY0, 7, 'Gone', 'X', '/mnt/mmc/x', hist[:O['AD_HIST']])}); start(mh); tick(mh, 150); tick(mh, O['AD_PICK_MS'])
    expect(len(parse(mh)['hist']) == O['AD_HIST'], f'at most AD_HIST picks kept ({len(parse(mh)["hist"])})')


def clock_and_file_tests(ctx):
    expect = ctx.expect
    good = file_text(DAY0 - 3, 0x1234, 'Kept Album', 'Kept Artist', '/mnt/mmc/k/1.flac', [0x1234])
    m = machine(files={AD_FILE: good}); m.wall = 1000; start(m); tick(m, 150); tick(m, O['AD_PICK_MS'])
    expect(up(m) and paint(m)[:2] == ['Kept Album', 'Kept Artist'] and not lib_read(m) and m.fs[AD_FILE] == good, 'no clock: the last pick stays, nothing picked or written')
    m = machine(); m.wall = 1000; start(m); tick(m, 150); tick(m, O['AD_PICK_MS'])
    expect(hidden(m) and AD_FILE not in m.fs, 'no clock and no file: no card')
    for what, data in (('another magic', good.replace(b'AOTD 1', b'AOTD 9')), ('a cut line', good[:40]), ('too long', good + b'1\n' * 3000),
                       ('a bad history line', good + b'zz\n'), ('no album', file_text(DAY0, 5, '', 'A', '/p', [5]))):
        m = machine(files={AD_FILE: data}); m.wall = 1000; start(m); tick(m, 150)
        expect(hidden(m), f'{what}: the file is ignored (no clock: no card)')
        m = machine(files={AD_FILE: data}); start(m); tick(m, 150); tick(m, O['AD_PICK_MS'])
        expect(up(m) and parse(m)['day'] == DAY0 and len(parse(m)['hist']) == 1, f'{what}: with a clock, a new pick and a new history')
    m = machine(files={AOTD: b'0\n'}); start(m)
    expect(hidden(m) and not armed(m), 'the switch off: hidden, no timer')
    m = machine(present=('/mnt/mmc/m1plus-off',)); start(m); tick(m, 150); tick(m, O['AD_PICK_MS'])
    expect(hidden(m) and AD_FILE not in m.fs, 'the kill switch: no card, nothing written')
    m = machine(albums=[]); start(m); tick(m, 150); tick(m, O['AD_PICK_MS'])
    expect(hidden(m) and AD_FILE not in m.fs, 'no albums: no card')
    m = machine(); m.card_mounted = False; start(m); tick(m, 150); tick(m, O['AD_PICK_MS'])
    expect(AD_FILE not in m.fs, 'no card mounted: nothing written')
    # the switch turned on on return
    m = machine(files={AOTD: b'0\n'}); start(m); m.fs[AOTD] = b'1\n'; fg(m)
    expect(armed(m), 'the switch on again, back in front: the timer')


def touch_tests(ctx):
    expect = ctx.expect
    m = machine(); start(m); tick(m, 150); tick(m, O['AD_PICK_MS'])
    want = model_pick(m, DAY0, [])
    m.showlist = m.lib
    def send(evt, x, y):
        e = m.alloc(0x40); m.u.mem_write(e, bytes(0x40)); m.setword(e + O['PE_X'], x); m.setword(e + O['PE_Y'], y)
        fn, cx = m.bound[(m.widgets['pod_ad_card'], O[evt])]
        m.call(fn, a0=cx, a1=e, count=200000000)
    m.calls = []; send('EVT_POINTER_DOWN', 100, 60); send('EVT_POINTER_UP', 101, 61)
    opens = [c for c in m.calls if c[0] == 'cc_open_album']
    expect(len(opens) == 1 and opens[0][1] == 0 and opens[0][2] == want, f'a tap: the album\'s page (the Albums row {want}) ({opens})')
    m.calls = []; send('EVT_POINTER_DOWN', 100, 60); send('EVT_POINTER_UP', 100, 120)
    expect(not [c for c in m.calls if c[0] == 'cc_open_album'], 'a drag opens nothing')
    m.class_lists[O['CLASS_ALBUMS']] = m.lib = [r for i, r in enumerate(m.lib) if i != want]
    m.calls = []; send('EVT_POINTER_DOWN', 100, 60); send('EVT_POINTER_UP', 100, 60)
    expect(not [c for c in m.calls if c[0] == 'cc_open_album'] and 'Not found' in toasts(m), f'the album gone since: "Not found" ({toasts(m)})')


def grow_tests(ctx):
    """The tap with the grow (patch/cardgrow.c): the drawn cover's square grows into the album page's colour, the page opens at its end; a cover mostly out of the window opens at once."""
    expect = ctx.expect
    m = machine(); start(m); tick(m, 150); tick(m, O['AD_PICK_MS'])
    want = model_pick(m, DAY0, [])
    m.showlist = m.lib
    card = m.widgets['pod_ad_card']
    for off, v in ((0, 0), (4, 300), (8, 320), (0xc, 200)): m.setword(card + off, v)
    win, wm = m.alloc(0x80), m.alloc(0x80)   # a Home window under the window manager: the grow's source
    m.u.mem_write(win, bytes(0x80)); m.u.mem_write(wm, bytes(0x80))
    for off, v in ((8, 320), (0xc, 480), (0x44, wm)): m.setword(win + off, v)
    m.setword(card + 0x44, win)
    def send(evt, x, y):
        e = m.alloc(0x40); m.u.mem_write(e, bytes(0x40)); m.setword(e + O['PE_X'], x); m.setword(e + O['PE_Y'], y)
        fn, cx = m.bound[(card, O[evt])]
        m.call(fn, a0=cx, a1=e, count=200000000)
    grows = lambda: [v for v in m.wtimers.values() if v[1] == PSYMS['cg_on_tick']]
    m.grow, m.clock = True, 100000
    m.calls = []; send('EVT_POINTER_DOWN', 100, 60); send('EVT_POINTER_UP', 101, 61)
    expect(len(grows()) == 1 and not [c for c in m.calls if c[0] == 'cc_open_album'], f'a tap: the cover grows first, the page not open yet ({grows()})')
    m.calls = []; send('EVT_POINTER_DOWN', 100, 60); send('EVT_POINTER_UP', 101, 61)
    expect(len(grows()) == 1 and not [c for c in m.calls if c[0] == 'cc_open_album'], 'a second tap while it grows opens nothing')
    m.calls = []
    m.run_wtimers(O['CG_OPEN_MS'] + 3 * O['M1_FADE_MS'], PSYMS['cg_on_tick'])
    opens = [c for c in m.calls if c[0] == 'cc_open_album']
    expect(len(opens) == 1 and opens[0][2] == want and not grows(), f'at its end the album\'s page opens ({opens})')
    m.setword(card + 4, 480 - 10)   # the card scrolled almost out of the window: the slide
    m.calls = []; send('EVT_POINTER_DOWN', 100, 60); send('EVT_POINTER_UP', 101, 61)
    opens = [c for c in m.calls if c[0] == 'cc_open_album']
    expect(not grows() and len(opens) == 1 and opens[0][2] == want, f'the cover out of the window: the page at once ({opens})')


SECTIONS = [pick_tests, clock_and_file_tests, touch_tests, grow_tests]
