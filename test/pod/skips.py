"""Learns from Skips (patch/skips.c, docs/modules/skips.md): what the listening poll (patch/scrobble.c) counts as a skip and as a song heard to its end, the weights
and their floor, the card file (a damaged one ignored, at most SK_MAX songs), Forget Skips, and the two readers: Daily Mix's weights (tools/pod_mix.py weights) and
Shuffle's order. Sections: count, file, readers."""
from harness import *   # noqa: F401,F403  (test/patch.py initialises the harness before loading a module)
import struct

SC = sibling('scrobble')
SH = sibling('shuffle')
FILE = '/mnt/mmc/.m1plus/skips'
FLOOR, BACK, EARLY, MAX = O['SK_FLOOR'], O['SK_BACK'], O['SK_EARLY_S'], O['SK_MAX']
FNV = 2166136261


def fnv(s):
    import pod_mix
    return pod_mix.cc_fnv(s)


def table(m):
    """The card file as {hash: percent}, or None when there is none or it does not check."""
    b = m.fs.get(FILE)
    if b is None: return None
    magic, n = struct.unpack_from('<II', b)
    pairs = struct.unpack_from(f'<{2 * n}I', b, 8)
    h = FNV
    for x in pairs:
        for k in range(4): h = ((h ^ (x >> (8 * k) & 255)) * 16777619) & 0xffffffff
    assert magic == 0x0a314b53 and len(b) == 12 + 8 * n and struct.unpack_from('<I', b, 8 + 8 * n)[0] == h
    return dict(zip(pairs[0::2], pairs[1::2]))


def make(pairs):
    body = b''.join(struct.pack('<II', h, w) for h, w in sorted(pairs.items()))
    h = FNV
    for x in [v for k in sorted(pairs) for v in (k, pairs[k])]:
        for k in range(4): h = ((h ^ (x >> (8 * k) & 255)) * 16777619) & 0xffffffff
    return struct.pack('<II', 0x0a314b53, len(pairs)) + body + struct.pack('<I', h)


def album(m, n=4, ln=200):
    recs = []
    for i in range(n):
        p = f'/mnt/mmc/Music/A/{i}.flac'
        r = m.record(album='A', artist='X', path=p, title=f'T{i}', name=f'{i}.flac')
        m.setword(r + O['REC_TRACK'], i + 1); m.setword(r + O['REC_CUE_START'], 0)
        recs.append(r)
    m.play(recs, 0)
    return recs


def go(m, recs, i, start, end, ln=200):
    """Song i of the queue plays from start to end seconds, a look a second."""
    m.play_pos = i
    SC.note(m, recs[i], start, ln, 1000)
    SC.play(m, recs[i], start + 1, end, ln)


def count_tests(ctx):
    expect = ctx.expect
    m = SC.machine(); q = album(m)
    go(m, q, 0, 0, 10); go(m, q, 1, 0, 3)
    h0 = fnv('/mnt/mmc/Music/A/0.flac')
    expect(table(m) == {h0: 50}, f'Next after 10 s: the song is at 50 % ({table(m)})')
    go(m, q, 0, 0, 5); go(m, q, 1, 0, 3)
    expect(table(m) == {h0: 25}, f'skipped again: halved again ({table(m)})')
    for _ in range(3): go(m, q, 0, 0, 5); go(m, q, 1, 0, 3)
    expect(table(m) == {h0: FLOOR}, f'never under the floor, {FLOOR} % ({table(m)})')
    go(m, q, 0, 0, 200); go(m, q, 1, 0, 200)
    expect(table(m) == {h0: FLOOR + BACK}, f'heard to its end: {BACK} % back ({table(m)})')
    for _ in range(4): go(m, q, 0, 0, 200); go(m, q, 1, 0, 200)
    expect(table(m) == {}, f'back at 100 %: forgotten ({table(m)})')
    h1 = fnv('/mnt/mmc/Music/A/1.flac')
    go(m, q, 1, 0, 40); go(m, q, 2, 0, 200)
    expect(table(m) == {}, f'Next after {EARLY} s or more: no skip ({table(m)})')
    go(m, q, 2, 0, 10); go(m, q, 1, 0, 200)
    expect(table(m) == {}, f'Previous (the row before plays next): no skip ({table(m)})')
    go(m, q, 2, 0, 10); go(m, q, 0, 0, 200)
    expect(table(m) == {}, f'a jump to another row: no skip ({table(m)})')
    go(m, q, 1, 0, 3); go(m, q, 2, 0, 200)
    expect(table(m) == {h1: 50}, f'the second song skipped ({table(m)})')
    before = m.fs[FILE]
    go(m, q, 3, 0, 200); go(m, q, 0, 0, 200)
    expect(m.fs[FILE] == before, 'a song at 100 % heard to its end: nothing written')
    # a failed file: the player never had a length for it
    m = SC.machine(); q = album(m)
    m.play_pos = 0; m.pt = (0, 0, 1); SC.note(m, q[0], 0, 0, 1000); SC.note(m, q[0], 0, 0, 1000)
    go(m, q, 1, 0, 3)
    expect(FILE not in m.fs, 'a file that never played (no length): not a skip')
    # a short song, a podcast
    m = SC.machine(); q = album(m)
    go(m, q, 0, 0, 5, ln=EARLY); go(m, q, 1, 0, 3)
    expect(FILE not in m.fs, f'a song of {EARLY} s: Next on it is no skip')
    m = SC.machine(); p = SC.song(m, path='/mnt/mmc/Podcasts/Show/ep.mp3'); r = SC.song(m)
    m.play([p, r], 0); SC.note(m, p, 0, 300); SC.play(m, p, 1, 5, 300); m.play_pos = 1; SC.note(m, r, 0, 300, 1000); SC.note(m, r, 1, 300, 1000)
    expect(FILE not in m.fs, 'a podcast episode: not counted')


def file_tests(ctx):
    expect = ctx.expect
    h0 = fnv('/mnt/mmc/Music/A/0.flac')
    for what, data in (('a bad checksum', make({5: 40})[:-1] + b'\0'), ('cut short', make({5: 40, 7: 30})[:-4]), ('a weight out of range', make({5: 4}))):
        m = SC.machine(); q = album(m); m.fs[FILE] = data
        go(m, q, 0, 0, 5); go(m, q, 1, 0, 3)
        expect(table(m) == {h0: 50}, f'{what}: the file is ignored and replaced at the next change ({table(m)})')
    m = SC.machine(); q = album(m); m.fs[FILE] = make({5: 40, h0: 40})
    go(m, q, 0, 0, 5); go(m, q, 1, 0, 3)
    expect(table(m) == {5: 40, h0: 20}, f'a good file is read and kept ({table(m)})')
    # a full table: the song most nearly forgotten makes room
    full = {i * 16 + 1: 15 + i % 80 for i in range(MAX)}
    top = max(full, key=lambda k: (full[k], -k))
    m = SC.machine(); q = album(m); m.fs[FILE] = make(full)
    go(m, q, 0, 0, 5); go(m, q, 1, 0, 3)
    t = table(m)
    expect(len(t) == MAX and t[h0] == 50 and top not in t, f'{MAX} songs already: the highest weight is dropped for the new one ({len(t)})')
    # Forget Skips
    m = SC.machine(); q = album(m); m.fs[FILE] = make({5: 40}); m.calls = []
    m.call(PSYMS['skips_clear'], count=2000000)
    expect(FILE not in m.fs and ('toast', 'Skips forgotten') in [c[:2] for c in m.calls], f'Forget Skips: the file is gone, a toast ({[c for c in m.calls if c[0] == "toast"]})')
    m = SC.machine(); m.card_mounted = False; m.calls = []
    m.call(PSYMS['skips_clear'], count=2000000)
    expect(("toast", "Can't forget skips") in [c[:2] for c in m.calls], 'no card: a toast says it could not')


def weight(m, h): return m.call(PSYMS['sk_weight'], a0=h, count=2000000)


def readers_tests(ctx):
    expect = ctx.expect
    import pod_mix as X
    s = dict(plays=10, fav=True, recpos=None, artist='a', album='b', path='/p')
    a, b = X.weights(s, 3, 0), X.weights(dict(s, skip=50), 3, 0)
    expect(b[0] == a[0] // 2 and b[1] == a[1] // 2 and b[3] == 1, f'the model: a song at 50 % has half its weights ({a} {b})')
    expect(X.weights(dict(s, plays=0, fav=False, skip=15), 0, 0)[2] >= 1, 'never down to 0')
    m = SC.machine(); m.fs[FILE] = make({fnv('/p'): 40})
    expect(weight(m, fnv('/p')) == 40 and weight(m, 12345) == 100, 'sk_weight: the table\'s percent, 100 for a song not in it')
    # Shuffle: a song at the floor comes later on average; without a table the order is the uniform one (the same generator draws)
    n, runs = 12, 60
    places = {False: [], True: []}
    for skip in (False, True):
        for k in range(runs):
            m = SH.apple_machine(n=n, pos=0, flag=True)
            if skip: m.fs[FILE] = make({fnv(f'/mnt/mmc/m/{n - 1}.flac'): FLOOR})
            q = m.new_deque([SH.song(m, f'/mnt/mmc/m/{i}.flac', 'A', i + 1) for i in range(n)])
            m.seed = k
            SH.load(m, q, -1)
            got = [m.read_cstr(m.word(r + O['REC_PATH'])) for r in SH.queue_of(m)]
            expect(sorted(got) == sorted(f'/mnt/mmc/m/{i}.flac' for i in range(n)), 'every song once')
            places[skip].append(got.index(f'/mnt/mmc/m/{n - 1}.flac'))
    plain, skipped = sum(places[False]) / runs, sum(places[True]) / runs
    expect(skipped > plain + 2, f'a song at {FLOOR} % plays later in a Shuffle (mean place {skipped:.1f} against {plain:.1f})')


SECTIONS = [count_tests, file_tests, readers_tests]
