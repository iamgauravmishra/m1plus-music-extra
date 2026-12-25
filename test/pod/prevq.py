"""Previous Queue (patch/prevq.c, docs/modules/prevq.md): what a queue load keeps of the queue it replaces (mclLoadPlayList's hook, patch/shuffle.c sh_load_playlist), the card file, and the
More sheet's restore: the old queue in its order, from its song, at its second. The player is test/pod/shuffle.py's machine; start_player is the test calling the hook again with the queue
Now Playing was given. Sections: keep, back, edges."""
from harness import *   # noqa: F401,F403  (test/patch.py initialises the harness before loading a module)

SH = sibling('shuffle')
FILE = '/mnt/mmc/.m1plus/prev-queue'
RESUME = pod.DATA['RESUME_POS'][0]
FLAG = '/mnt/data/m1plus/playback-shuffle'


def machine(n=8, pos=3, flag=False, at=(95, 240)):
    m = SH.apple_machine(n=n, pos=pos, flag=flag)
    m.play_time = at
    m.stock_songlist = True
    return m


def paths(m, recs): return [m.read_cstr(m.word(r + O['REC_PATH'])) for r in recs]
def new_album(m, k=5): return m.new_deque([SH.song(m, f'/mnt/mmc/new/{i}.flac', 'New', i + 1) for i in range(k)])
def lines(m): return m.fs.get(FILE, b'').decode().split('\n')
def toasts(m): return [c[1] for c in m.calls if c[0] == 'toast']


def library(m, recs):
    """The library the restore reads: every song record of the queue (getAllMusic's rows), the files on the card."""
    m.class_lists[0xf001] = list(recs)
    for p in paths(m, recs): m.fs.setdefault(p, b'x')


def keep_tests(ctx):
    expect = ctx.expect
    m = machine(); old = SH.queue_of(m); old_paths = paths(m, old); library(m, old)
    SH.load(m, new_album(m), 0)
    got = lines(m)
    expect(got[0] == 'M1PQ1' and got[1] == 'L\t3\t95' and [l.split('\t', 2)[2] for l in got[2:] if l] == old_paths and [l.split('\t')[:2] for l in got[2:4]] == [['0', '0'], ['0', '1']],
           f'a new queue: the old one is kept, the row that played, its second, a line a song (CUE start, place, path) in play order ({got[:4]})')
    expect(paths(m, SH.queue_of(m)) == [f'/mnt/mmc/new/{i}.flac' for i in range(5)], 'and the new queue plays as loaded')
    m2 = machine(); m2.setword(PSYMS['pq'], 1); SH.load(m2, new_album(m2), 0)   # (pq.wr: another thread's copy is being written)
    expect(FILE not in m2.fs and m2.word(PSYMS['pq']) == 1, 'another thread writing its copy: this load keeps none, writes nothing and leaves the flag to it')
    m2.setword(PSYMS['pq'], 0); SH.load(m2, new_album(m2, 4), 0)
    expect(lines(m2)[0] == 'M1PQ1' and m2.word(PSYMS['pq']) == 0, 'the flag given back: the next load is kept, and let go after its write')
    before = m.fs[FILE]
    SH.load(m, m.new_deque(list(SH.queue_of(m))), 2)
    expect(m.fs[FILE] == before, 'the same queue loaded again (a tap on another of its songs) keeps the previous queue')
    # a long queue: PRQ_MAX songs from PRQ_BEFORE before the playing one (near its end, more of the songs before it)
    big, MX, BF = 250, O['PRQ_MAX'], O['PRQ_BEFORE']
    for pos, first, row in ((60, 60 - BF, BF), (240, big - MX, 240 - (big - MX))):
        m = machine(n=big, pos=pos)
        SH.load(m, new_album(m), 0)
        got = [l for l in lines(m)[2:] if l]
        expect(len(got) == MX and got[0].split('\t')[1] == str(first) and lines(m)[1] == f'L\t{row}\t95',
               f'{big} songs, the {pos}th playing: {MX} kept from song {first}, the playing one row {row} ({lines(m)[1]} {len(got)})')
    # nothing playing, or the kill switch: nothing kept
    m = machine(); m.play_pos = -1; SH.load(m, new_album(m), 0)
    expect(FILE not in m.fs, 'nothing playing: nothing kept')
    m = machine(); m.fs['/mnt/mmc/m1plus-off'] = b''; m.present.add('/mnt/mmc/m1plus-off'); SH.load(m, new_album(m), 0)
    expect(FILE not in m.fs, 'the kill switch: nothing kept')
    # a song at its end keeps second 0
    m = machine(at=(240, 240)); SH.load(m, new_album(m), 0)
    expect(lines(m)[1] == 'L\t3\t0', 'a song at its end is kept at second 0')
    # Shuffle: the place each song had before the shuffle
    m = machine(n=8, pos=0, flag=True)
    SH.load(m, m.new_deque(list(SH.queue_of(m))[:0] + [SH.song(m, f'/mnt/mmc/s/{i}.flac', 'S', i + 1) for i in range(8)]), 0)
    order = paths(m, SH.queue_of(m))
    SH.load(m, new_album(m), 0)
    got = [l.split('\t') for l in lines(m)[2:] if l]
    expect([g[2] for g in got] == order and sorted(int(g[1]) for g in got) == list(range(8)) and [f'/mnt/mmc/s/{int(g[1])}.flac' for g in got] == order,
           'a shuffled queue: kept in its play order, each song with the place it had before the shuffle')


def start(m):
    """start_player: the queue Now Playing was given is loaded (the hook), then the song starts (pq_start in mclStartPlayer's hook)."""
    q, idx = m.played
    SH.load(m, m.new_deque(q), idx)
    m.setword(RESUME, 0)
    m.call(PSYMS['pq_start'], count=100000000)
    return m.word(RESUME)


def back_tests(ctx):
    expect = ctx.expect
    m = machine(); old = SH.queue_of(m); old_paths = paths(m, old); library(m, old)
    SH.load(m, new_album(m), 0)
    m.calls = []; m.call(PSYMS['pq_restore'], count=1 << 34)
    expect(m.played and paths(m, m.played[0]) == old_paths and m.played[1] == 3 and not toasts(m), f'the restore: Now Playing gets the old queue, on the song that played ({m.played and m.played[1]})')
    sec = start(m)
    expect(paths(m, SH.queue_of(m)) == old_paths and m.play_pos == 3 and sec == 95, f'it plays in its order from that song, at its second ({sec})')
    expect([l.split('\t', 2)[2] for l in lines(m)[2:] if l] == [f'/mnt/mmc/new/{i}.flac' for i in range(5)], 'and the queue it replaced is the previous one now (the two swap)')
    expect(m.call(PSYMS['pq_have'], count=100000) == 1, 'a previous queue is there')
    # another start later is from the beginning
    m.setword(RESUME, 0); m.call(PSYMS['pq_start'], count=100000000)
    expect(m.word(RESUME) == 0, 'the second is used once')
    # a song gone from the card: left out; the playing one gone: the next one plays from its beginning
    m = machine(); old = SH.queue_of(m); old_paths = paths(m, old); library(m, old)
    SH.load(m, new_album(m), 0)
    del m.fs[old_paths[3]]; del m.fs[old_paths[5]]
    m.call(PSYMS['pq_restore'], count=1 << 34)
    want = [p for i, p in enumerate(old_paths) if i not in (3, 5)]
    expect(m.played and paths(m, m.played[0]) == want and paths(m, m.played[0])[m.played[1]] == old_paths[4], f'missing songs are left out; with the playing one gone the next one plays ({m.played and m.played[1]})')
    expect(start(m) == 0, 'from its beginning')
    # Shuffle on: the old order comes back as it played, not shuffled again, and Shuffle off restores the order before it
    m = machine(n=8, pos=0, flag=True)
    SH.load(m, m.new_deque([SH.song(m, f'/mnt/mmc/s/{i}.flac', 'S', i + 1) for i in range(8)]), 0)
    order = paths(m, SH.queue_of(m)); library(m, SH.queue_of(m))
    SH.load(m, new_album(m), 0)
    m.call(PSYMS['pq_restore'], count=1 << 34); start(m)
    expect(paths(m, SH.queue_of(m)) == order, 'Shuffle on: the queue comes back in the order it played')
    m.play_pos = 0; SH.hook(m, O['MODE_ORDER'])
    expect(paths(m, SH.queue_of(m)) == [f'/mnt/mmc/s/{i}.flac' for i in range(8)], f'and Shuffle off puts back the order before the shuffle ({paths(m, SH.queue_of(m))})')


def edges_tests(ctx):
    expect = ctx.expect
    m = machine()
    m.calls = []; m.call(PSYMS['pq_restore'], count=1 << 34)
    expect(toasts(m) == ['No previous queue'] and not getattr(m, 'played', None) and m.call(PSYMS['pq_have'], count=100000) == 0, 'none on the card: "No previous queue", nothing plays')
    for bad, what in ((b'junk\n', 'not ours'), (b'M1PQ1\nL\t0\t5\n', 'no song lines'), (b'M1PQ1\nX\t0\t0\n0\t0\t/a.flac\n', 'another kind')):
        m = machine(); m.fs[FILE] = bad; m.calls = []; m.call(PSYMS['pq_restore'], count=1 << 34)
        expect(toasts(m) == ['No previous queue'] and not getattr(m, 'played', None), f'a damaged file ({what}): "No previous queue"')
    m = machine(); old = SH.queue_of(m); library(m, old)
    SH.load(m, new_album(m), 0)
    for p in paths(m, old): m.fs.pop(p, None)
    m.calls = []; m.call(PSYMS['pq_restore'], count=1 << 34)
    expect(toasts(m) == ['No previous queue'] and not getattr(m, 'played', None), 'none of its songs on the card any more: "No previous queue"')
    # a file cut in a line keeps the lines before it
    m = machine(); old = SH.queue_of(m); old_paths = paths(m, old); library(m, old)
    SH.load(m, new_album(m), 0)
    m.fs[FILE] = m.fs[FILE][:m.fs[FILE].index(old_paths[6].encode()) + 4]
    m.call(PSYMS['pq_restore'], count=1 << 34)
    expect(m.played and paths(m, m.played[0]) == old_paths[:6], 'a file cut in a line: the songs before it come back')
    # the card cannot be written: nothing changes, no previous queue claimed
    m = machine(); m.card_mounted = False; SH.load(m, new_album(m), 0)
    expect(FILE not in m.fs and m.call(PSYMS['pq_have'], count=100000) == 0, 'no card: nothing written')


def server_tests(ctx):
    """A Navidrome queue (test/pod/ndhold.py's player and server): its rows kept as the power-off queue's are (ids and tags, no address or login), back from its song at its second."""
    expect = ctx.expect
    NH = sibling('ndhold'); SA = NH.SA
    m = NH.player(n=5, at=1); m.go(38); sec = m.at
    album = m.new_deque([SH.song(m, f'/mnt/mmc/new/{i}.flac', 'New', i + 1) for i in range(3)])
    m.pay('sh_load_playlist', a0=album, a1=0, a2=0xf001)
    got = SA.read_rows(m, '/mnt/mmc/.m1plus/subsonic/prevq.idx', 'track')
    expect(lines(m)[:2] == ['M1PQ1', 'S\t0\t0'] and got and got[0][8] == 1 and got[0][7] == sec and [r[0] for r in got[1:]] == ['t1', 't2', 't3', 't4', 't5'],
           f'a server queue: the text file says so; its rows are the power-off queue\'s (the song, its second {sec}, the ids in order) ({got and got[0][7:9]})')
    blob = m.fs['/mnt/mmc/.m1plus/subsonic/prevq.idx'] + m.fs[FILE]
    expect(not any(x in blob for x in (b'nd.example', b'alice', b'http', b'stream', b'secret')), 'no address, user or login in either file')
    m.played = None; m.wifi = 3; m.pay('pq_restore')
    expect(m.played and [m.ident(r) for r in m.played[0]] == ['t1', 't2', 't3', 't4', 't5'] and m.played[1] == 1, f'the restore: Now Playing gets the server queue on its song ({m.played and m.played[1]})')
    q, idx = m.played
    m.pay('sh_load_playlist', a0=m.new_deque(q), a1=idx, a2=0xf001); m.log = []; m.pay('rd_start_player')
    expect(NH.starts(m.log) == [('t2', sec)], f'and the song starts at its second ({NH.starts(m.log)})')
    # offline, a song that is not downloaded: nothing changes
    m = NH.player(n=5, at=1); m.go(20)
    m.pay('sh_load_playlist', a0=m.new_deque([SH.song(m, '/mnt/mmc/new/0.flac', 'New', 1)]), a1=0, a2=0xf001)
    m.played = None; m.wifi = -1; m.calls = []; m.pay('pq_restore')
    expect(not m.played and NH.words(m.log)[-1:] == ['Connect to Wi-Fi first'], f'offline: "Connect to Wi-Fi first", nothing plays ({NH.words(m.log)})')


SECTIONS = [keep_tests, back_tests, edges_tests, server_tests]
