"""Album End card (patch/albumend.c, docs/modules/albumend.md): what ae_watch counts as an album played to its end (Now Playing's lit tick), what keeps the card away (Continue Playing,
Shuffle, a Repeat mode, a Sleep Timer, another kind of queue, a stop seen late), and the More sheet's end page (patch/playmore.c): its rows, its texts and its taps. Sections: watch, sheet."""
from harness import *   # noqa: F401,F403  (test/patch.py initialises the harness before loading a module)
import sqlite3

PMT = sibling('playmore')
NPT = sibling('nowplaying')
SLACK, LOOK = O['AEND_SLACK'], O['AEND_LOOK_MS']
END = [19, 20, 21, 22]   # pod_endhd, pod_again, pod_moreby, pod_similar (patch/playmore.c PM_ENDHD ..)
COVERS = '/mnt/mmc/.m1plus/covers'


def album(m, n=3, alb='Kind of Blue', paths=None):
    recs = []
    for i in range(n):
        p = (paths or [f'/mnt/mmc/Music/KoB/{i}.flac' for i in range(n)])[i]
        recs.append(m.record(album=alb, artist='Miles Davis', path=p, title=f'T{i}', name=p.rsplit('/', 1)[1]))
    m.play(recs, n - 1)
    return recs


def watch(m): return m.call(PSYMS['ae_watch'], count=2000000)


def ending(m, left=2, dt=500):
    """The last song plays with `left` seconds to go, then (dt ms later) the player has stopped on it: what ae_watch answers then."""
    m.play_status, m.play_time = 2, (300 - left, 300)
    r1 = watch(m)
    m.clock += dt
    m.play_status = 1
    return r1, watch(m)


def machine(**kw):
    m = PMT.PM()
    m.clock = 100000
    for k, v in kw.items(): setattr(m, k, v)
    return m


def watch_tests(ctx):
    expect = ctx.expect
    m = machine(); album(m)
    expect(ending(m) == (0, 1), 'the last song of an album plays to its end and the player stops: the card is asked for, once')
    expect(watch(m) == 0, 'the next look: nothing more')
    expect(m.call(PSYMS['ae_take'], count=10000) == 1 and m.call(PSYMS['ae_take'], count=10000) == 0, 'the sheet takes the ask once')
    m = machine(); album(m)
    expect(ending(m, left=SLACK + 20)[1] == 0, 'stopped with time left (the Stop button): no card')
    m = machine(); album(m)
    expect(ending(m, dt=LOOK + 500)[1] == 0, f'a stop seen more than {LOOK} ms after the last look (the page was not in front): no card')
    m = machine(); recs = album(m); m.play_pos = 1
    expect(ending(m)[1] == 0, 'a stop on a row that is not the last: no card')
    for what, setup in (('Continue Playing on', lambda m: m.fs.__setitem__('/mnt/data/m1plus/playback-next-album', b'1\n')),
                        ('Repeat all', lambda m: setattr(m, 'mode', 3)), ('Repeat one', lambda m: setattr(m, 'mode', 1)),
                        ('Shuffle on', lambda m: m.fs.__setitem__('/mnt/data/m1plus/playback-shuffle', b'1\n')),
                        ('the kill switch', lambda m: (m.fs.__setitem__('/mnt/mmc/m1plus-off', b''), m.present.add('/mnt/mmc/m1plus-off')))):
        m = machine(); album(m); setup(m)
        if what == 'Shuffle on': m.call(PSYMS['pod_shuffle_on'], count=100000)
        expect(ending(m)[1] == 0, f'{what}: no card')
    m = machine(); album(m, n=1)
    expect(ending(m)[1] == 0, 'a queue of one song: no card')
    m = machine(); recs = [m.record(album='A', path='/mnt/mmc/a/1.flac'), m.record(album='B', path='/mnt/mmc/b/2.flac')]; m.play(recs, 1)
    expect(ending(m)[1] == 0, 'songs of two albums (a playlist, the Songs page): no card')
    m = machine(); album(m, alb='')
    expect(ending(m)[1] == 0, 'no album tag: no card')
    m = machine(); album(m, paths=['/mnt/mmc/Podcasts/S/1.mp3', '/mnt/mmc/Podcasts/S/2.mp3', '/mnt/mmc/Podcasts/S/3.mp3'])
    expect(ending(m)[1] == 0, 'podcast episodes: no card')
    # a Sleep Timer's End of Album: armed, or it ended the music a moment ago
    m = machine(); album(m)
    st = PSYMS['st_end']
    m.setword(st, 2)   # (mode: End of Album armed)
    expect(ending(m)[1] == 0, 'End of Album armed: no card')
    m = machine(); album(m)
    m.setword(PSYMS['st_end'] + 12, (m.clock - 2000) | 1)   # (done_ms: it ended the music 2 s ago)
    expect(ending(m)[1] == 0, 'a Sleep Timer that ended the music a moment ago: no card')


# the library: (album, artist, year, genre, songs); the first is the album that ends
LIB = [('Kind of Blue', 'Miles Davis', 1959, 'Jazz', 3), ('Sketches of Spain', 'Miles Davis', 1960, 'Jazz', 4), ('Bitches Brew', 'Miles Davis', 1970, 'Jazz', 3),
       ('Tutu', 'Miles Davis', 1986, 'Jazz', 2), ('Time Out', 'Dave Brubeck', 1959, 'Jazz', 6), ('Mingus Ah Um', 'Charles Mingus', 1959, 'Jazz', 5),
       ('Surf Days', 'The Waves', 1962, 'Rock', 8), ('Later Pop', 'Someone', 1990, 'Pop', 5), ('Cue Image', 'Imager', 1959, 'Jazz', 0)]


class EM(PMT.PM):
    """The More sheet with the library in SQLite: the end page's own queries (patch/albumend.c ae_query: `select * from songtable where (...)`) run on it as written, stock's getMusicByAlbum
    lists an album's songs, and the plays are trapped (dailymix_play_paths: the paths; pod_open_player: the queue's paths)."""
    def __init__(self, lib=LIB, *a, **k):
        super().__init__(*a, **k)
        self.stock_songlist = True   # loadSongList copies the shown list, as stock does
        for n in ('start_playqueue', 'getMusicByAlbum'): self.handlers[pod.FUNCTIONS[n][2]] = n
        for n in ('shuffle_play', 'pm_go_artist', 'dailymix_play_paths', 'pod_open_player'): self.handlers[PSYMS[n]] = n
        self.sql = sqlite3.connect(':memory:')
        self.sql.execute('create table songtable(id, album, songer, style, fileurl, year)')
        self.songs, self.plays = {}, []
        for alb, who, year, genre, n in lib:
            for i in range(n):
                path = f'/mnt/mmc/Music/{alb}/{i + 1}.flac'
                rid = len(self.songs) + 1
                self.sql.execute('insert into songtable values (?,?,?,?,?,?)', (rid, alb, who, genre, path, str(year)))
                r = self.record(album=alb, artist=who, path=path, title=f'{alb} {i + 1}', name=f'{i + 1}.flac', rid=rid)
                self.setword(r + O['REC_YEAR'], year)
                self.songs[path] = r; self.fs[path] = b'x'
        cue = self.record(album='Cue Image', artist='Imager', path='/mnt/mmc/Music/cue.flac', rid=999)   # a CUE track: never picked
        self.setword(cue + O['REC_CUE_START'], 1); self.setword(cue + O['REC_YEAR'], 1959); self.songs['/mnt/mmc/Music/cue.flac'] = cue
        self.sql.execute("insert into songtable values (999,'Cue Image','Imager','Jazz','/mnt/mmc/Music/cue.flac','1959')")

    def put_rows(self, recs):
        self.setword(pod.DATA['PDEQ_TOOLS_TMP'][0], self.new_deque(recs))
        return len(recs)

    def _hook(self, u, address, size, _):
        name = self.handlers.get(address, '')
        a0, a1 = u.reg_read(UC_MIPS_REG_A0), u.reg_read(UC_MIPS_REG_A1)
        ret = None
        if name in ('start_playqueue', 'shuffle_play', 'pm_go_artist'):
            self.calls.append((name, a0)); ret = 0
        elif name == 'toolsQueryDbTable' and self.read_cstr(a1).startswith('select * from songtable where ('):
            sql = self.read_cstr(a1); self.calls.append(('ae_query', sql))
            ret = 0; self.put_rows([self.songs[p] for (p,) in self.sql.execute(sql.replace('select *', 'select fileurl', 1))])
        elif name == 'getMusicByAlbum':
            alb = self.read_cstr(a0); self.calls.append(('getMusicByAlbum', alb))
            ret = self.put_rows([self.songs[p] for (p,) in self.sql.execute('select fileurl from songtable where album=? COLLATE NOCASE order by fileurl', (alb,))])
        elif name == 'dailymix_play_paths':
            self.plays.append(('paths', [self.read_cstr(self.word(a0 + 4 * i)) for i in range(a1)])); ret = 0
        elif name == 'pod_open_player':
            self.plays.append(('queue', [self.read_cstr(self.word(r + O['REC_PATH'])) for r in self.deques[a0]], a1)); ret = 0
        if ret is not None:
            u.reg_write(UC_MIPS_REG_V0, ret & 0xffffffff); u.reg_write(UC_MIPS_REG_PC, u.reg_read(UC_MIPS_REG_RA)); return
        return super()._hook(u, address, size, _)


def end_sheet(artist='Miles Davis', lib=LIB, cover=False):
    m = EM(lib); m.clock = 100000
    recs = [m.songs[f'/mnt/mmc/Music/Kind of Blue/{i + 1}.flac'] for i in range(3)]
    for r in recs: m.setword(r + O['REC_ARTIST'], m.cstr(artist))
    if cover:   # the album list's record of Sketches of Spain and its cache file
        alb = m.record(album='Sketches of Spain', artist='Miles Davis', path='/mnt/mmc/Music/Sketches of Spain/1.flac', rid=5)
        m.class_lists[O['CLASS_ALBUMS']] = [alb]
        key = m.call(PSYMS['cc_album_key'], alb, count=100000)
        m.cover = f'{COVERS}/r{key:08x}-168.jpg'; m.fs[m.cover] = b'\xff\xd8cover'
    m.play(recs, 2)
    m.setword(PSYMS['aend'] + 16 if 'aend' in PSYMS else PSYMS['aend.4'], 1)   # (want: ae_watch asked for the end page; the compiler may split the struct into its fields)
    m.open()
    return m


def texts(m): return [c[2] for c in m.calls if c[0] == 'widget_set_text_utf8']
def vis(m, name): return bool(m.flags(m.nodes[name]) & F_VISIBLE)


def sheet_tests(ctx):
    expect = ctx.expect
    m = end_sheet()
    expect(m.shown() == END and m.top() == PMT.SCREEN_H - 4 * PMT.ROW_H and m.size(m.dialog) == (320, 200),
           f'asked for: the sheet opens on the end page, four rows on the bottom ({m.shown()}, {m.top()})')
    t = texts(m)
    expect(any('Kind of Blue has ended' in c for c in t) and any('More by Miles Davis' in c for c in t) and any('Sketches of Spain, 1960' in c for c in t),
           f'the caption names the album; More by the artist, and under it the other album nearest in year with its year ({t})')
    expect(not m.live(END[0]) and all(m.live(i) for i in END[1:]), 'the caption takes no tap, the three rows do')
    expect(vis(m, 'pod_moreby_icon') and not vis(m, 'pod_moreby_cover'), 'no cover cached: the glyph stays')
    m.calls = []; m.click_row(END[1])
    expect(('window_close', m.dialog) in m.calls and ('start_playqueue', 0) in m.calls, f'Play Again: the sheet closes, the queue plays from its first row ({m.calls[-3:]})')
    # Something Similar: the genre first, then near years; never the album itself, a far year, another genre's far year or a CUE track
    m = end_sheet(); m.calls = []; m.click_row(END[3])
    got = m.plays[0][1] if m.plays and m.plays[0][0] == 'paths' else []
    jazz = [p for p in got if 'Rock' not in p and 'Surf' not in p]
    expect(('window_close', m.dialog) in m.calls and len(got) == O['MIX_SONGS'] and len(set(got)) == len(got), f'Something Similar: the sheet closes, {O["MIX_SONGS"]} songs play ({len(got)})')
    expect(len(jazz) == 20 and all('Surf Days' in p for p in got[20:]), f'the 20 other jazz songs first, then songs of a near year ({got})')
    expect(not any(x in p for p in got for x in ('Kind of Blue', 'Later Pop', 'cue.flac')), 'never the album that ended, a far year of another genre, or a CUE track')
    m = end_sheet()
    qs = [c[1] for c in m.calls if c[0] == 'ae_query']
    expect(len(qs) == 3 and all('limit' in q for q in qs), f'bounded queries: More by, then the genre, then the years ({qs})')
    # More by: that album from its first song
    m = end_sheet(); m.plays = []; m.click_row(END[2])
    expect(m.plays == [('queue', [f'/mnt/mmc/Music/Sketches of Spain/{i}.flac' for i in range(1, 5)], 0)], f'More by: Sketches of Spain plays from its first song ({m.plays})')
    # its cover in place of the glyph
    m = end_sheet(cover=True)
    expect(vis(m, 'pod_moreby_cover') and not vis(m, 'pod_moreby_icon') and any(('file://' + m.cover) in str(c) for c in m.calls if c[0] == 'image_base_set_image'),
           f'a cached cover: shown on the row in place of the glyph ({[c for c in m.calls if c[0] == "image_base_set_image"][-2:]})')
    # nothing to offer: the rows are left out, the sheet is shorter
    small = [LIB[0], ('Other', 'Someone', 1980, 'Pop', 4)]
    m = end_sheet(lib=small)
    expect(m.shown() == END[:2] and m.top() == PMT.SCREEN_H - 2 * PMT.ROW_H, f'no other album by the artist and too few similar songs: only Play Again ({m.shown()})')
    m = end_sheet(lib=small + [('More Jazz', 'Someone', 1950, 'Jazz', O['AE_SIM_MIN'])])
    expect(m.shown() == [END[0], END[1], END[3]] and m.top() == PMT.SCREEN_H - 3 * PMT.ROW_H, f'{O["AE_SIM_MIN"]} similar songs: Something Similar shows, three rows ({m.shown()})')
    m = end_sheet(lib=small + [('More Jazz', 'Someone', 1950, 'Jazz', O['AE_SIM_MIN'] - 1)])
    expect(m.shown() == END[:2], f'one fewer: left out ({m.shown()})')
    m = end_sheet(artist='')
    expect(END[2] not in m.shown(), 'a song without an artist tag: no More by row')
    m = PMT.PM(); m.open()
    expect(m.shown() == PMT.PAGE1, 'not asked for: the sheet opens on page 1 as before')


class DM(NPT.NowMachine):
    """Now Playing with ae_watch trapped (its answers in self.ae, then 0) and a window over it (top_window: a page of that name; top_main: the window in front)."""
    def __init__(self):
        super().__init__()
        self.ae, self.top_name = [], None
        self.handlers[PSYMS['ae_watch']] = 'ae_watch'
        self.handlers[PSYMS['ae_take']] = 'ae_take'
        self.handlers[pod.FUNCTIONS['widget_dispatch'][2]] = 'widget_dispatch'

    def _hook(self, u, address, size, _):
        name = self.handlers.get(address, '')
        ret = None
        if name == 'ae_watch': self.calls.append(('ae_watch',)); ret = self.ae.pop(0) if self.ae else 0
        elif name == 'ae_take': self.calls.append(('ae_take',)); ret = 0
        elif name == 'widget_dispatch': self.calls.append(('widget_dispatch', u.reg_read(UC_MIPS_REG_A0))); ret = 0
        if ret is not None:
            u.reg_write(UC_MIPS_REG_V0, ret); u.reg_write(UC_MIPS_REG_PC, u.reg_read(UC_MIPS_REG_RA)); return
        return super()._hook(u, address, size, _)

    def cover_with(self, name):
        """A page named `name` opened over Now Playing."""
        w = self.alloc(0x80); self.u.mem_write(w, bytes(0x80)); self.setword(w + O['WIDGET_NAME'], self.cstr(name))
        self.fire(O['EVT_WINDOW_TO_BG'], NPT.WIN); self.top_main = self.top_window = w
        return w


def display_tests(ctx):
    expect = ctx.expect
    more = lambda m: m.widget('btn_more')
    for page in ('m1plus_vinyl', 'm1plus_vinyl_white', 'm1plus_tape', 'm1plus_vu', 'm1plus_idlelyrics'):
        m = DM().with_bar(); m.page(); m.widget('btn_more'); m.src(0); m.top_main = NPT.WIN; m.init()
        m.cover_with(page); m.ae = [1]; m.calls = []; m.tick()
        expect(('ae_watch',) in m.calls and ('navigator_back',) in m.calls and not [c for c in m.calls if c[0] == 'widget_dispatch'],
               f'{page} in front when the album ends: the page closes (its own Back), no sheet over it yet')
        m.top_main = NPT.WIN; m.top_window = NPT.WIN; m.fire(O['EVT_WINDOW_TO_FG'], NPT.WIN); m.calls = []; m.tick()
        expect(('widget_dispatch', more(m)) in m.calls and ('ae_watch',) not in m.calls, f'... then Now Playing in front opens its More sheet on the end page ({[c for c in m.calls if c[0] in ("widget_dispatch", "ae_watch")]})')
    m = DM().with_bar(); m.page(); m.widget('btn_more'); m.src(0); m.top_main = NPT.WIN; m.init()
    m.cover_with('m1plus_queue'); m.ae = [1]; m.calls = []; m.tick()
    expect(('ae_watch',) not in m.calls and ('navigator_back',) not in m.calls, 'another page in front (the Queue page): nothing is watched, nothing closes')
    m = DM().with_bar(); m.page(); m.widget('btn_more'); m.src(0); m.top_main = NPT.WIN; m.init()
    m.cover_with('m1plus_vinyl'); m.ae = [1]; m.tick()
    m.clock += O['NP_AE_WAIT_MS'] + 500; m.calls = []; m.tick()
    expect(('ae_take',) in m.calls and not [c for c in m.calls if c[0] == 'widget_dispatch'], 'Now Playing not back in front in time: the ask is dropped, no sheet')


SECTIONS = [watch_tests, sheet_tests, display_tests]
