"""Album End card (patch/albumend.c, docs/modules/albumend.md): what ae_watch counts as an album played to its end (Now Playing's lit tick), what keeps the card away (Continue Playing,
Shuffle, a Repeat mode, a Sleep Timer, another kind of queue, a stop seen late), and the More sheet's end page (patch/playmore.c): its rows, its texts and its taps. Sections: watch, sheet."""
from harness import *   # noqa: F401,F403  (test/patch.py initialises the harness before loading a module)

PMT = sibling('playmore')
SLACK, LOOK = O['AEND_SLACK'], O['AEND_LOOK_MS']
END = [19, 20, 21, 22]   # pod_endhd, pod_again, pod_moreby, pod_endshuf (patch/playmore.c PM_ENDHD ..)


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


class EM(PMT.PM):
    def __init__(self, *a, **k):
        super().__init__(*a, **k)
        for n in ('start_playqueue',): self.handlers[pod.FUNCTIONS[n][2]] = n
        self.handlers[PSYMS['shuffle_play']] = 'shuffle_play'
        self.handlers[PSYMS['pm_go_artist']] = 'pm_go_artist'

    def _hook(self, u, address, size, _):
        name = self.handlers.get(address, '')
        if name in ('start_playqueue', 'shuffle_play', 'pm_go_artist'):
            self.calls.append((name, u.reg_read(UC_MIPS_REG_A0)))
            u.reg_write(UC_MIPS_REG_V0, 0); u.reg_write(UC_MIPS_REG_PC, u.reg_read(UC_MIPS_REG_RA)); return
        return super()._hook(u, address, size, _)


def end_sheet(artist='Miles Davis'):
    m = EM(); m.clock = 100000
    recs = [m.record(album='Kind of Blue', artist=artist, path=f'/mnt/mmc/KoB/{i}.flac') for i in range(3)]
    m.play(recs, 2)
    m.setword(PSYMS['aend'] + 16 if 'aend' in PSYMS else PSYMS['aend.4'], 1)   # (want: ae_watch asked for the end page; the compiler may split the struct into its fields)
    m.open()
    return m


def sheet_tests(ctx):
    expect = ctx.expect
    m = end_sheet()
    expect(m.shown() == END and m.top() == PMT.SCREEN_H - 4 * PMT.ROW_H and m.size(m.dialog) == (320, 200),
           f'asked for: the sheet opens on the end page, four rows on the bottom ({m.shown()}, {m.top()})')
    texts = [c for c in m.calls if c[0] in ('widget_set_text_utf8',)]
    expect(any('Kind of Blue has ended' in str(c) for c in texts) and any('More by Miles Davis' in str(c) for c in texts), f'the caption names the album, the row the artist ({texts})')
    expect(not m.live(END[0]) and all(m.live(i) for i in END[1:]), 'the caption takes no tap, the three rows do')
    m.calls = []; m.click_row(END[1])
    expect(('window_close', m.dialog) in m.calls and ('start_playqueue', 0) in m.calls, f'Play Again: the sheet closes, the queue plays from its first row ({m.calls[-3:]})')
    m = end_sheet(); m.calls = []; m.click_row(END[3])
    expect(('window_close', m.dialog) in m.calls and ('shuffle_play', 0) in m.calls, 'Shuffle Songs: the sheet closes, the library shuffles')
    m = end_sheet(); m.calls = []; m.click_row(END[2])
    expect([c for c in m.calls if c[0] == 'pm_go_artist'], 'More by: the artist\'s page (Look up artist)')
    m = end_sheet(artist='')
    expect(any(c[0] == 'widget_set_tr_text' and 'Go to Artist' in str(c) for c in m.calls), 'a song without an artist tag: the row reads Go to Artist')
    m = PMT.PM(); m.open()
    expect(m.shown() == PMT.PAGE1, 'not asked for: the sheet opens on page 1 as before')


SECTIONS = [watch_tests, sheet_tests]
