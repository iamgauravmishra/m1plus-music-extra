"""Continue albums and playlists on Home (patch/contplaces.c, docs/modules/contplaces.md): what a queue load keeps of the album or playlist it replaces (mclLoadPlayList's hook,
patch/shuffle.c sh_load_playlist, beside Previous Queue), the card file (.m1plus/continue-places), the Home row and a card's tap playing the place again at its song and second.
The player is test/pod/shuffle.py's machine. Sections: keep, home, resume."""
from harness import *   # noqa: F401,F403  (test/patch.py initialises the harness before loading a module)
import pod_ui   # noqa: E402

SH = sibling('shuffle')
FILE = '/mnt/mmc/.m1plus/continue-places'
SWITCH = '/mnt/data/m1plus/home-continue-playing'
RESUME = pod.DATA['RESUME_POS'][0]
MAGIC = 'M1CP1'


def album(m, name, k=4, root=None):
    root = root or name.replace(' ', '')
    return [SH.song(m, f'/mnt/mmc/{root}/{i:02d}.flac', name, i + 1) for i in range(k)]


def machine(recs=None, pos=1, at=(95, 240), name='Blue Train'):
    m = SH.HookedMachine()
    m.stock_songlist = True
    recs = recs(m) if recs is not None else album(m, name)
    m.play(recs, pos)
    m.play_time = at
    m.calls = []
    return m


def leave(m, nxt=None):
    """A new queue loads (another album, 3 songs): the one playing is left."""
    q = nxt if nxt is not None else album(m, 'Other', 3)
    SH.load(m, m.new_deque(q), 0)
    m.play(q, 0)
    return q


def places(m):
    """The file's lines as dicts; None when there is no file."""
    if FILE not in m.fs: return None
    t = m.fs[FILE].decode().split('\n')
    assert t[0] == MAGIC, t
    out = []
    for l in t[1:]:
        if not l: continue
        f = l.split('\t')
        out.append(dict(kind=f[0], plid=int(f[1]), key=int(f[2], 16), at=int(f[3]), n=int(f[4]), sec=int(f[5]), len=int(f[6]), cue=int(f[7]), name=f[8], title=f[9], path=f[10]))
    return out


def names(m): return [(p['kind'], p['name']) for p in places(m) or []]


def played(m, pid, name):
    m.call(PSYMS['plm_played'], a0=pid, a1=m.cstr(name), count=200000000)


def keep_tests(ctx):
    expect = ctx.expect
    m = machine(); leave(m)
    p = places(m)
    expect(p and len(p) == 1 and p[0]['kind'] == 'a' and p[0]['name'] == 'Blue Train' and (p[0]['at'], p[0]['n'], p[0]['sec'], p[0]['len']) == (1, 4, 95, 240)
           and p[0]['path'] == '/mnt/mmc/BlueTrain/01.flac' and p[0]['title'] == '01.flac' and p[0]['plid'] == 0 and p[0]['key'],
           f'an album left part-way is kept: its row, rows, second, length, song and path ({p})')
    expect(('rename', FILE + '.tmp', FILE) in m.calls, 'written atomically')
    # not kept: the first seconds, an ended album, a queue that is no album, the kill switch
    for what, pos, at in (('left in its first 20 s', 0, (19, 240)), ('at its last song with under 30 s to go', 3, (215, 240)), ('at its last song stopped', 3, (0, 240))):
        m = machine(pos=pos, at=at); leave(m)
        expect(not places(m), f'{what}: nothing kept ({places(m)})')
    m = machine(pos=0, at=(20, 240)); leave(m)
    expect(names(m) == [('a', 'Blue Train')], 'its first song at 20 s: kept')
    m = machine(pos=3, at=(209, 240)); leave(m)
    expect(names(m) == [('a', 'Blue Train')], 'its last song with 31 s to go: kept')
    m = machine(recs=lambda m: album(m, 'One', 2) + album(m, 'Two', 2)); leave(m)
    expect(not places(m), 'a queue of two albums: nothing kept')
    m = machine(recs=lambda m: album(m, 'Single', 1), pos=0, at=(60, 240)); leave(m)
    expect(not places(m), 'one song: nothing kept')
    m = machine(); m.fs['/mnt/mmc/m1plus-off'] = b''; m.present.add('/mnt/mmc/m1plus-off'); leave(m)
    expect(not places(m), 'the kill switch: nothing kept')
    m = machine(); m.setword(PSYMS['cps'], 1); leave(m)   # (cps.wr, the places' writer flag: another thread's load is being written)
    expect(not places(m) and ('rename', FILE + '.tmp', FILE) not in m.calls and m.word(PSYMS['cps']) == 1, 'another thread writing the places: this load keeps nothing, writes nothing and leaves the flag to it')
    m.setword(PSYMS['cps'], 0); m.play(album(m, 'Blue Train'), 1); m.play_time = (95, 240); leave(m)
    expect(names(m) == [('a', 'Blue Train')] and m.word(PSYMS['cps']) == 0, 'the flag given back: the next load is kept, and the flag is let go after its write')
    # the newest first; the same album again moves up; one played again is not left; at most CP_MAX
    m = machine(); leave(m)
    m.play_pos = 1; m.play_time = (50, 200)
    leave(m, album(m, 'Third', 3))
    expect(names(m) == [('a', 'Other'), ('a', 'Blue Train')], f'the newest first ({names(m)})')
    m.play_pos = 1; m.play_time = (60, 200)
    leave(m, album(m, 'Blue Train'))
    expect(names(m) == [('a', 'Third'), ('a', 'Other')], f'Blue Train played again: its place goes, Third left goes first ({names(m)})')
    m.play_pos = 2; m.play_time = (70, 200)
    leave(m, album(m, 'Other', 3))
    expect(names(m) == [('a', 'Blue Train'), ('a', 'Third')], f'and Other again ({names(m)})')
    for i in range(6):
        m.play_pos = 1; m.play_time = (40, 200)
        leave(m, album(m, f'Album {i}', 3))
    expect(len(places(m)) == O['CP_MAX'] and names(m)[0] == ('a', 'Album 4'), f'at most CP_MAX, the newest first ({names(m)})')
    # a playlist: the last play the payload saw, no queue loaded since
    m = machine(recs=lambda m: [SH.song(m, f'/mnt/mmc/mix/{i}.flac', f'Album {i}', 1) for i in range(6)], pos=2, at=(33, 180))
    played(m, 7, 'Road Trip'); leave(m)
    p = places(m)
    expect(p and p[0]['kind'] == 'p' and p[0]['plid'] == 7 and p[0]['name'] == 'Road Trip' and (p[0]['at'], p[0]['n'], p[0]['sec']) == (2, 6, 33),
           f'a playlist left part-way is kept with its id and name ({p})')
    m.play([SH.song(m, f'/mnt/mmc/mix2/{i}.flac', f'Album {i}', 1) for i in range(6)], 2); m.play_time = (40, 180)
    leave(m)
    expect(names(m) == [('p', 'Road Trip')], f'a mixed queue loaded after it (no playlist play since): not kept ({names(m)})')
    played(m, 7, 'Road Trip')
    expect(names(m) == [], 'the playlist played again: its place goes')
    played(m, 7, 'Road Trip'); m.play_time = (10, 180); m.play_pos = 0; leave(m)
    expect(names(m) == [], 'a playlist left in its first seconds: nothing kept')
    # a damaged file is none (the next place is written alone)
    for what, data in (('another magic', b'M1CP9\n'), ('a cut line', b'M1CP1\na\t0\t12\t1\n'), ('too long', b'M1CP1\n' + b'x' * 5000), ('a bad kind', b'M1CP1\nz\t0\t1\t0\t2\t1\t1\t0\tA\tB\t/p\n')):
        m = machine(); m.fs[FILE] = data; leave(m)
        expect(names(m) == [('a', 'Blue Train')], f'{what}: the file is none, the new place written alone ({names(m)})')


# ---- the Home row

def home(files=None, n=3):
    m = Machine()
    m.clock = 1000
    lines = ''.join(f'a\t0\t{0x100 + i:x}\t{i}\t{4 + i}\t{65 + i}\t200\t0\tAlbum {i}\tSong {i}\t/mnt/mmc/a{i}/1.flac\n' for i in range(n))
    m.fs[FILE] = (MAGIC + '\n' + lines).encode() if n else b''
    for k, v in (files or {}).items(): m.fs[k] = v
    for nm in pod_ui.CP_NAMES: m.widget(nm)
    m.props[(m.widgets['pod_contp'], 'visible')] = m.props[(m.widgets['pod_contp'], 'sensitive')] = 0
    m.widgets['pod_scrollview'] = m.alloc(0x100); m.u.mem_write(m.widgets['pod_scrollview'], bytes(0x100))
    for i in range(len(pod_pages.MENU.rows)): m.widget(f'pod_row{i}')
    m.win = m.alloc(0x80)
    return m


def start(m):
    m.calls = []
    m.call(PSYMS['contplaces_start'], a0=m.win, count=40000000)
    return m


def tick(m, after=0):
    m.clock += after; m.calls = []
    return m.call(PSYMS['cpl_tick'], a0=0, count=400000000)


def up(m): return all(m.props.get((m.widgets['pod_contp'], k), 1) == 1 for k in ('visible', 'sensitive'))
def hidden(m): return all(m.props.get((m.widgets['pod_contp'], k), 1) == 0 for k in ('visible', 'sensitive'))
def armed(m, ms=None): return any(c[0] == 'timer_add' and c[1] == PSYMS['cpl_tick'] and (ms is None or c[2] == ms) for c in m.calls)


def paint(m):
    ev = m.alloc(0x40); m.u.mem_write(ev, bytes(0x40)); m.setword(ev + O['EVENT_PAINT_CANVAS'], m.alloc(0x80))
    fn, cx = m.bound[(m.widgets['pod_cp_row'], O['EVT_AFTER_PAINT'])]
    m.blits, m.texts, m.fills = [], [], []
    m.call(fn, a0=cx, a1=ev, count=40000000)
    return [(t, r[0]) for t, r in m.texts]


def send(m, evt, x, y):
    e = m.alloc(0x40); m.u.mem_write(e, bytes(0x40)); m.setword(e + O['PE_X'], x); m.setword(e + O['PE_Y'], y)
    fn, cx = m.bound[(m.widgets['pod_cp_row'], O[evt])]
    m.call(fn, a0=cx, a1=e, count=400000000)


def home_tests(ctx):
    expect = ctx.expect
    m = start(home())
    expect(hidden(m) and armed(m, O['CP_OPEN_MS']) and FILE not in [c[1] for c in m.calls if c[0] == 'open'], 'Home opens: hidden, the timer armed, nothing read before the first frame')
    m.setword(PSYMS['cps'], 1); tick(m, O['CP_OPEN_MS'])
    expect(hidden(m) and armed(m, O['CP_OPEN_MS']) and FILE not in [c[1] for c in m.calls if c[0] == 'open'], 'another thread writing the places (cps.wr): the tick reads nothing and looks again later')
    m.setword(PSYMS['cps'], 0); tick(m, O['CP_OPEN_MS'])
    expect(up(m) and m.word(PSYMS['cps']) == 0, 'the first tick: the file read, the row shown')
    for _ in range(4): tick(m, O['CP_TICK_MS'])
    t = paint(m)
    X, TX, STEP = O['CP_X'], O['CP_TEXT_X'], O['CP_W_N'] + O['CP_GAP']
    BARW = O['CP_W_N'] - TX - O['CP_PAD']
    expect(t == [('Album 0', X + TX), ('Song 0 \u00b7 1:05', X + TX), ('Album 1', X + STEP + TX), ('Song 1 \u00b7 1:06', X + STEP + TX)],
           f'the cards in view: the first and the start of the second, each the album, the song and its second ({t})')
    bars = [f for f in m.fills if f[4] == O['CP_BAR_H']]
    want0 = round((0 + 65 / 200) * BARW / 4)
    expect([(f[0] & 0xffffffff, f[1], f[3]) for f in bars[:2]] == [(O['CN_TRACK_RGB'], X + TX, BARW), (O['CP_BAR_RGB'], X + TX, want0)] and all(f[2] == O['CP_BAR_Y'] for f in bars),
           f'the progress bar: the track, then the part played (row and second of the rows) in #FF6B6B ({bars[:2]})')
    # a swipe sideways moves the row; it eases to the next card
    y = 30
    send(m, 'EVT_POINTER_DOWN', 200, y); send(m, 'EVT_POINTER_MOVE', 150, y); send(m, 'EVT_POINTER_MOVE', 100, y)
    expect(m.word(PSYMS['m1_lift_sv']) == m.widgets['pod_scrollview'], 'a swipe sideways holds the list still')
    send(m, 'EVT_POINTER_UP', 100, y)
    for _ in range(40): tick(m, O['CP_TICK_MS'])
    t = paint(m)
    expect(m.word(PSYMS['m1_lift_sv']) == 0 and ('Album 1', X + TX) in t and ('Album 2', X + TX + STEP) in t,
           f'released: the list free again, the row at the second card ({t[:3]})')
    # the widths: one place as wide as the other Home cards (x 12, 296 wide), two or more CP_W_N wide CP_GAP apart, the next one showing; the last rests at 308
    for n in (1, 2, 5):
        m = start(home(n=n)); tick(m, O['CP_OPEN_MS'])
        for _ in range(4): tick(m, O['CP_TICK_MS'])
        paint(m)
        w = O['CP_W'] if n == 1 else O['CP_W_N']
        cards = [b for b in m.blits if b[2][3] == O['CP_H']]
        expect(cards and all(b[1][2] == w and b[2][2] == w for b in cards) and cards[0][2][0] == 12,
               f'{n} place{"s" if n > 1 else ""}: each card is drawn {w} px wide from x 12 ({[b[2] for b in cards]})')
        disc_bars = [f for f in m.fills if f[4] == O['CP_BAR_H']]
        expect(disc_bars[0][3] == w - TX - O['CP_PAD'], f'{n}: the progress bar runs to {O["CP_PAD"]} px before the card\'s edge ({disc_bars[0][3]})')
        if n > 1:
            expect(any(b[2][0] == 12 + w + O['CP_GAP'] and 308 - (12 + w + O['CP_GAP']) == 12 for b in cards), f'{n}: the next card starts 8 px on, and shows to the row\'s right edge ({[b[2][0] for b in cards]})')
            m.call(PSYMS['cpl_go'], a0=n - 1)
            for _ in range(40): tick(m, O['CP_TICK_MS'])
            paint(m)
            last = max(b[2][0] for b in m.blits if b[2][3] == O['CP_H'])
            expect(last + w == 308, f'{n}: swiped to the end, the last card\'s right edge is on 308, in line with the other cards ({last + w})')
    # the width follows when the places go from one to two
    m = start(home(n=1)); tick(m, O['CP_OPEN_MS']); paint(m)
    one = [b[2][2] for b in m.blits if b[2][3] == O['CP_H']]
    expect(one == [O['CP_W']], f'one place: one card {O["CP_W"]} wide ({one})')
    # the switch, the kill switch, no file, a damaged file
    m = start(home(files={SWITCH: b'0\n'})); tick(m, O['CP_OPEN_MS'])
    expect(hidden(m) and not armed(m), 'the switch off: hidden, no timer')
    m = start(home(n=0)); tick(m, O['CP_OPEN_MS'])
    expect(hidden(m), 'no place: hidden')
    m = home(); m.fs[FILE] = m.fs[FILE][:-20]; start(m); tick(m, O['CP_OPEN_MS'])
    expect(hidden(m), 'a damaged file: hidden')
    m = home(); m.present.add('/mnt/mmc/m1plus-off'); m.fs['/mnt/mmc/m1plus-off'] = b''; start(m); tick(m, O['CP_OPEN_MS'])
    expect(hidden(m), 'the kill switch: hidden')


# ---- a tap plays the place again

def resume_machine():
    m = machine(pos=2, at=(95, 240))
    alb = list(SH.queue_of(m))
    for r in alb: m.fs[m.read_cstr(m.word(r + O['REC_PATH']))] = b'x'
    leave(m)
    fn = pod.FUNCTIONS['getMusicByAlbum'][2]
    m.handlers[fn] = 'getMusicByAlbum'
    hook = m._hook
    def trap(u, a, s, d):
        if m.handlers.get(a) != 'getMusicByAlbum': return hook(u, a, s, d)
        name = m.read_cstr(u.reg_read(UC_MIPS_REG_A0)); m.calls.append(('getMusicByAlbum', name))
        rows = alb if name == 'Blue Train' and m.lib_has else []
        m.setword(pod.DATA['PDEQ_TOOLS_TMP'][0], m.new_deque(rows))
        u.reg_write(UC_MIPS_REG_V0, len(rows)); u.reg_write(UC_MIPS_REG_PC, u.reg_read(UC_MIPS_REG_RA))
    m._hook = trap
    m.lib_has = True
    return m, alb


def started(m):
    """start_player: the queue Now Playing was given is loaded (the hook), then the song starts (pq_start in mclStartPlayer's hook)."""
    q, idx = m.played
    SH.load(m, m.new_deque(q), idx); m.play(q, idx)
    m.setword(RESUME, 0)
    m.call(PSYMS['pq_start'], count=100000000)
    return m.word(RESUME)


def resume_tests(ctx):
    expect = ctx.expect
    m, alb = resume_machine()
    m.calls = []; m.played = None
    r = m.call(PSYMS['cpl_resume'], a0=0, count=1 << 34)
    want = [m.read_cstr(m.word(x + O['REC_PATH'])) for x in alb]
    expect(r == 0 and m.played and [m.read_cstr(m.word(x + O['REC_PATH'])) for x in m.played[0]] == want and m.played[1] == 2,
           f'a tap on an album\'s card: the album in its order, from the song left ({m.played and m.played[1]})')
    expect(started(m) == 95, 'at its second')
    expect(names(m) == [('a', 'Other')], f'and its place goes (the album it left is kept in turn) ({names(m)})')
    m, alb = resume_machine(); m.lib_has = False; m.calls = []
    r = m.call(PSYMS['cpl_resume'], a0=0, count=1 << 34)
    expect(r != 0 and 'Not found' in toasts(m) and names(m) == [('a', 'Blue Train')], f'the album gone from the library: "Not found", the card stays ({toasts(m)})')
    m, alb = resume_machine(); del m.fs[m.read_cstr(m.word(alb[2] + O['REC_PATH']))]; m.played = None
    m.call(PSYMS['cpl_resume'], a0=0, count=1 << 34)
    expect(m.played and m.played[1] == 0 and len(m.played[0]) == 3 and started(m) == 0, 'the song left gone from the card: the album from its first song, from its start')
    # a playlist: its Songs list from the song left, at its second; its Last Played stamped
    m = machine(recs=lambda m: [SH.song(m, f'/mnt/mmc/mix/{i}.flac', f'Album {i}', 1) for i in range(6)], pos=3, at=(44, 180))
    songs = list(SH.queue_of(m))
    played(m, 9, 'Night Drive'); leave(m)
    pl = m.record(album='', path='', title='Night Drive'); m.setword(pl + O['REC_DISC'], 9)
    m.playlists = [pl]; m.playlist_songs = {9: songs}
    m.fs['/tmp/mmc_add'] = b''
    for x in songs: m.fs[m.read_cstr(m.word(x + O['REC_PATH']))] = b'x'
    m.played = None; m.calls = []
    m.play_time = (5, 180)   # (the queue it leaves, in its first seconds, is not kept: here Now Playing loads the queue after the tap returns, on the device inside it, before plm_played)
    r = m.call(PSYMS['cpl_resume'], a0=0, count=1 << 34)
    expect(r == 0 and m.played and m.played[1] == 3 and [m.read_cstr(m.word(x + O['REC_PATH'])) for x in m.played[0]] == [f'/mnt/mmc/mix/{i}.flac' for i in range(6)],
           f'a tap on a playlist\'s card: its songs from the one left ({m.played and m.played[1]})')
    expect(started(m) == 44 and names(m) == [], f'at its second, and its place goes ({names(m)})')
    m.playlists = []
    played(m, 9, 'x')   # (a later note)
    m2 = machine(recs=lambda m: [SH.song(m, f'/mnt/mmc/mix/{i}.flac', f'Album {i}', 1) for i in range(6)], pos=3, at=(44, 180))
    played(m2, 9, 'Night Drive'); leave(m2); m2.playlists = []; m2.calls = []
    r = m2.call(PSYMS['cpl_resume'], a0=0, count=1 << 34)
    expect(r != 0 and 'Not found' in toasts(m2) and names(m2) == [('p', 'Night Drive')], 'the playlist deleted since: "Not found", the card stays')


SECTIONS = [keep_tests, home_tests, resume_tests]
