"""Navidrome fetches ahead (patch/sbahead.c, docs/modules/subsonic.md "Fetch ahead"): test/pod/ndhold.py's player and server, with the server's download.view answered. The next songs of a server
queue are fetched to the card once the playing one has played on for a while, and their rows then play the copy, also without Wi-Fi. Sections: fetch, limits, resume, sweep."""
from harness import *   # noqa: F401,F403  (test/patch.py initialises the harness before loading a module)

NH = sibling('ndhold')
DL = sibling('sbdl')
AHEAD = '/mnt/mmc/.m1plus/subsonic/ahead'   # FA_DIR
SAVER = '/mnt/data/m1plus/battery-saver'


def copy(i, suffix='flac'): return f'{AHEAD}/t{i}.{suffix}'


class Live(dict):
    """The machine's directory listings, with the copies' folder read from its files as they are now (opendir)."""
    def __init__(self, m, base): super().__init__(base); self.m = m
    def _names(self): return [(k[len(AHEAD) + 1:], 8) for k in sorted(self.m.fs) if k.startswith(AHEAD + '/')]
    def __contains__(self, k): return (k == AHEAD and bool(self._names())) or dict.__contains__(self, k)
    def __getitem__(self, k): return self._names() if k == AHEAD else dict.__getitem__(self, k)


def player(n=4, at=0, saver=False, **kw):
    """A server album of n songs played from song `at`; the server answers download.view with each song's bytes (its size in the rows)."""
    m = NH.machine(n, kw.pop('seconds', 200))
    if saver: m.fs[SAVER] = b'1'
    m.fetched, m.dl_fail = [], False
    plain = m.length
    m.length = lambda ident: plain(ident.rsplit('/', 1)[1].split('.')[0] if ident.startswith(AHEAD + '/') else ident)   # a copy is its song
    m.listing = Live(m, m.listing)
    answer = m.answer

    def site(url, o):
        if '/rest/download.view' not in url: return answer(url, o)
        ident = url.split('&id=')[1].split('&')[0]
        m.fetched.append(ident)
        if not (m.wifi > 0 and m.server) or m.dl_fail: return {'rc': 7}
        size = next(t['size'] for t in m.tracks if t['id'] == ident)
        return DL.server(m, data=b'\xff' * size)(url, o)
    m.curl_site = NH.SB.quiet_site()
    NH.SB.playit(m, NH.SB.play_setup(m, m.tracks), at)
    m.recs, m.thread, m.curl_site = m.played[0], None, site
    m.load(m.recs, at)
    for k, v in kw.items(): setattr(m, k, v)
    return m


def paths(m): return [m.read_cstr(m.word(r + O['REC_PATH'])) for r in m.queue()]
def copies(m): return sorted(p for p in m.fs if p.startswith(AHEAD + '/'))


def fetch_tests(ctx):
    expect = ctx.expect
    m = player(); m.go(12)
    expect(m.fetched == [] and copies(m) == [], f'the playing song has played 12 s: nothing is fetched yet ({m.fetched})')
    old = m.word(m.queue()[1] + O['REC_PATH'])
    m.go(15)
    kept = [m.word(PSYMS['old_paths'] + 4 * i) for i in range(32)]
    expect(old in kept and m.read_cstr(old).startswith('http'), 'the stream address a copy replaced is kept, freed 32 replacements later (the player\'s thread may be reading it)')
    expect(m.fetched[:1] == ['t2'] and copy(2) in m.fs and len(m.fs[copy(2)]) == m.tracks[1]['size'], f'after 20 s of play the next song is fetched to the card ({m.fetched}, {copies(m)})')
    m.go(5)
    expect(m.fetched == ['t2', 't3'] and copies(m) == [copy(2), copy(3)], f'then the one after it; two ahead, one at a time ({m.fetched})')
    p = paths(m)
    expect(p[1:3] == [copy(2), copy(3)] and p[0].startswith('http') and p[3].startswith('http'), f'their rows now play the copies; the playing one and the rest stream ({[x[:40] for x in p]})')
    expect(not any(b'alice' in v or b'secret' in v for k, v in m.fs.items() if k.startswith(AHEAD)), 'a copy is the music alone')
    m.go(200 - 32 - 3)   # the playing stream's last seconds are in the player's buffer
    m.wifi = -1
    log = m.go(200)
    expect(NH.starts(log)[:1] == [(copy(2), 0)] and m.ps == NH.PLAYING and NH.words(log) == [], f'the Wi-Fi gone: the next song plays from the card, nothing is said ({NH.starts(log)}, {NH.words(log)})')
    expect(m.call(PSYMS['sbs_playing_stream'], count=100000) == 1 and m.call(PSYMS['sbs_playing_server'], count=100000) == 1, 'a copy plays as the stream it stands for (no Delete, no stock play record)')
    m.go(120)
    expect(m.fetched == ['t2', 't3'], 'nothing more is asked without Wi-Fi')
    # Gapless on: the copy lands before the preload opens the next song, so the next song plays it
    m = player(seconds=60); m.u.mem_write(NH.GAPLESS, b'\x01'); m.go(30)
    expect(paths(m)[1] == copy(2) and m.word(NH.PRELOAD) != 1, f'Gapless on: the next row has its copy well before the preload ({paths(m)[1][:40]})')
    log = m.go(40)
    expect(NH.starts(log)[:1] == [(copy(2), 0)] or m.play_pos == 1 and paths(m)[1] == copy(2), f'... and the preload opens the copy ({NH.starts(log)}, pos {m.play_pos})')
    # a song so short that the preload opens the next song's stream before the 20 s: that song is not fetched (its copy could not be used), the one after it is
    m = player(seconds=23); m.u.mem_write(NH.GAPLESS, b'\x01'); m.go(21.5)
    expect(m.word(NH.PRELOAD) == 1 and 't2' not in m.fetched and m.fetched[:1] == ['t3'], f'the preload opened first: t2 is not fetched, t3 is ({m.fetched})')


def limits_tests(ctx):
    expect = ctx.expect
    m = player(saver=True); m.go(60)
    expect(m.fetched == [] and copies(m) == [], 'Battery Saver on: nothing is fetched')
    m = player(); m.fs['/mnt/mmc/m1plus-off'] = b''; m.present.add('/mnt/mmc/m1plus-off'); m.go(60)
    expect(m.fetched == [], 'the kill switch: nothing is fetched')
    m = player(); m.wifi = -1; m.go(5); m.wifi = 4; m.go(10)
    expect(m.fetched == [], f'a song that started again after a drop counts its 20 s from then ({m.fetched})')
    # the song ends before it settled: the next one's own 20 s
    m = player(seconds=15); m.go(14)
    expect(m.fetched == [], 'a song shorter than 20 s fetches nothing for the next')
    # a failed fetch is not tried again while the same song plays
    m = player(); m.dl_fail = True; m.go(30); m.dl_fail = False; m.go(20)
    expect(m.fetched.count('t2') == 1, f'a failed fetch is not asked again for the same playing song ({m.fetched})')
    # full: as many copies as FA_FILES that a queue row holds
    m = player(n=12); m.go(25 * 6)
    expect(len(copies(m)) <= O['FA_FILES'], f'never more than {O["FA_FILES"]} copies ({copies(m)})')


def resume_tests(ctx):
    """A fetch cut off part way (the Wi-Fi went, the server stopped) keeps its part file and the server's ETag; the next try asks for the rest only."""
    expect = ctx.expect
    m = player(); site, asks = m.curl_site, []

    def cut(url, o):
        r = site(url, o)
        if '/rest/download.view' in url:
            rng = o.get(10007); ident = url.split('&id=')[1].split('&')[0]; asks.append((ident, int(rng.rstrip('-')) if rng else 0))
            if ident == 't3' and len(asks) == 2: r = dict(r, body=r['body'][:len(r['body']) // 2], rc=18, partial=True)   # CURLE_PARTIAL_FILE half way
        return r
    m.curl_site = cut
    m.go(30)
    size = m.tracks[2]['size']
    expect(asks == [('t2', 0), ('t3', 0)] and copy(3) not in m.fs and len(m.fs.get(copy(3) + '.part', b'')) == size // 2 and copy(3) + '.part.etag' in m.fs,
           f'the second song ahead cut off half way: the half and its resume record are kept ({asks}, {sorted(k for k in m.fs if k.startswith(AHEAD))})')
    m.go(70)
    expect(copy(3) + '.part' in m.fs and asks.count(('t3', 0)) == 1, f'the minute\'s sweep leaves the part file of a song still to come; not tried again while the same song plays ({asks})')
    m.go(200)
    expect(('t3', size // 2) in asks and asks.count(('t3', 0)) == 1 and copy(3) in m.fs and len(m.fs[copy(3)]) == size and copy(3) + '.part' not in m.fs,
           f'the next song: the try asks from the byte it had, and the copy is whole ({asks})')


def sweep_tests(ctx):
    expect = ctx.expect
    m = player(); m.go(32)
    expect(copies(m) == [copy(2), copy(3)], 'two copies')
    m.fs[f'{AHEAD}/old.flac'] = b'x'; m.fs[f'{AHEAD}/t9.flac.part'] = b'x'
    m.go(65)
    expect(f'{AHEAD}/old.flac' not in m.fs and f'{AHEAD}/t9.flac.part' not in m.fs and copy(2) in m.fs and copy(3) in m.fs, f'a minute later the copies no row holds are deleted, the held ones kept ({copies(m)})')
    # the same album loaded again: its rows stream again, but the songs still to come have their copies, which they play (nothing fetched again)
    site = m.curl_site; m.curl_site = NH.SB.quiet_site()
    NH.SB.playit(m, NH.SB.play_setup(m, m.tracks), 0); again = m.played[0]; m.curl_site = site
    m.load(again, 0); m.go(95)
    expect(copy(2) in m.fs and copy(3) in m.fs and paths(m)[1:3] == [copy(2), copy(3)] and m.fetched.count('t2') == 1 and m.fetched.count('t3') == 1,
           f'the album again: the copies of the songs to come stay and are played, none is fetched again ({m.fetched}, {copies(m)})')
    m.fs[NH.card(1)] = b'x'
    m.load([m.record(album='Local', path=NH.card(1), title='a', name='1.flac')], 0); m.go(65)
    expect(copies(m) == [], f'another queue: the copies go ({copies(m)})')


SECTIONS = [fetch_tests, limits_tests, resume_tests, sweep_tests]
