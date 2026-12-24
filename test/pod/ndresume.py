"""A server queue over a power-off (patch/ndresume.c, docs/modules/ndkeep.md "Over a power-off"): what the power-off writes (the hook on into_poweroff's save_memoryplay_info), what the next start
makes of it before any Wi-Fi, and the first Play. Two machines share the card's and the flash's files: the one that is switched off and the one that starts. The player and the server are the model of
test/pod/ndhold.py. Sections: keep, back, edges, shuffled, cars, build."""
import struct
from harness import *   # noqa: F401,F403  (test/patch.py initialises the harness before loading a module)

NH = sibling('ndhold')
SB, SA, SD, D = NH.SB, NH.SA, NH.SB.SD, NH.D
STOPPED, PLAYING, PAUSED = NH.STOPPED, NH.PLAYING, NH.PAUSED
QUEUE = '/mnt/mmc/.m1plus/subsonic/queue.idx'
RECORD = '/mnt/data/memoryfile'   # stock's own, one song
SHUFFLE = '/mnt/data/m1plus/playback-shuffle'
OFF, TRACK, LOCATION = 0, 1, 2     # Resume, in Playback Settings
ALL_SONGS = 0xf001                 # the class a queue that came back has


def resume(m, mode): m.setword(D['MEMORY_PLAY'], mode)
def car(m, on): m.u.mem_write(D['CAR_MODE'], bytes([on]))


def power_off(m, mode=LOCATION):
    """into_poweroff's saving call; the stock calls it made. Every power-off finds stock's record of an earlier one."""
    resume(m, mode); m.fs[RECORD] = b'stock'
    m.pay('nr_power_off')
    return [c[0] for c in m.calls if c[0] == 'save_memoryplay_info']


def rows(m):
    """The kept file: (the song the player is on, its second, the songs' ids in the queue's order), None: there is none."""
    got = SA.read_rows(m, QUEUE, 'track')
    if got is None: return None
    names = ('id', 'title', 'artist', 'album', 'album_id', 'cover', 'suffix', 'seconds', 'track', 'disc', 'year', 'size', 'bitrate', 'sample_rate', 'bit_depth', 'created', 'starred')
    got = [dict(zip(names, r)) for r in got]
    m.kept = got[1:]
    return got[0]['track'], got[0]['seconds'], [r['id'] for r in got[1:]]


def start(old, mode=LOCATION, car_mode=0, queue=None, wifi=-1, clear=()):
    """The next start: a new machine with the files of the one that was switched off (clear: but these), the Wi-Fi not up yet; nr_boot, where home_boot calls it."""
    m = NH.machine(); m.tracks = old.tracks
    m.fs, m.dirs = {k: v for k, v in old.fs.items() if k not in clear and not k.startswith('/tmp/not')}, set(old.dirs)
    m.gone, m.deleted, m.wifi = old.gone, old.deleted, wifi
    resume(m, mode); car(m, car_mode)
    if queue: m.play(queue(m), 0)
    m.played = None
    m.pay('nr_boot'); m.boot = list(m.calls)
    return m


def page(m): return [c[1:] for c in m.boot if c[0] == 'navigator_to_with_context']
def songs(m): return [m.ident(r) for r in m.queue()]


def keep(ctx):
    """Power-off: the queue, the song, its second."""
    expect = ctx.expect
    m = NH.player(n=5, at=1); m.go(38)
    calls = power_off(m)
    expect(rows(m) == (1, 39, ['t1', 't2', 't3', 't4', 't5']) and calls == [] and RECORD not in m.fs, f'a server song plays: the queue is kept, stock writes nothing and its old record goes ({rows(m)}, {calls})')
    expect(m.kept[1]['title'] == 'Song 2' and m.kept[1]['seconds'] == 200 and m.kept[1]['cover'] == 'cv-t2' and m.kept[1]['album'] == 'An Album' and m.kept[1]['suffix'] == 'flac', f'each song as its list row ({m.kept[1]})')
    blob = m.fs[QUEUE]
    expect(not any(s in blob for s in (b'nd.example', b'alice', b'http', b'stream', b'secret')), 'no address, user or login in the file')
    m.press_play(); m.go(1); power_off(m); expect(rows(m) == (1, 39, ['t1', 't2', 't3', 't4', 't5']), 'paused: the same')
    # stopped: the queue ended, or a wait for the Wi-Fi (stock saves nothing for a stopped player)
    m = NH.player(); m.go(30); m.wifi = -1; m.go(12); at = m.at; calls = power_off(m)
    expect(rows(m) == (0, at, ['t1', 't2', 't3']) and at > 30 and calls == [], f'while it waits for the Wi-Fi: its place ({rows(m)})')
    m = NH.player(n=2, seconds=20); m.go(60); power_off(m)
    expect(m.ps == STOPPED and m.at > 15 and rows(m) == (1, 0, ['t1', 't2']), f'the queue has ended: its last song, from the beginning ({rows(m)})')
    # Resume off, and Car Mode, which resumes whatever Resume says
    m = NH.player(); m.fs[QUEUE] = b'old'; calls = power_off(m, OFF)
    expect(QUEUE not in m.fs and calls == ['save_memoryplay_info'], f'Resume off: no file is kept, and stock writes none ({calls})')
    m = NH.player(); car(m, 1); power_off(m, OFF); expect(rows(m) == (0, m.at, ['t1', 't2', 't3']), 'Car Mode: kept with Resume off too')
    # a song of the library: stock's record, and the server queue of an earlier power-off goes
    m = NH.player(); m.play([m.record(path='/mnt/mmc/a.flac', rid=7)], 0); m.fs[QUEUE] = b'old'; calls = power_off(m)
    expect(calls == ['save_memoryplay_info'] and QUEUE not in m.fs and RECORD in m.fs, f'a library song plays: stock saves it, the kept queue goes ({calls})')
    m.ps = STOPPED; m.fs[QUEUE] = b'old'; calls = power_off(m)
    expect(calls == ['save_memoryplay_info'] and m.fs[QUEUE] == b'old', 'a stopped library song: stock saves nothing for it, so both stay as they are')
    m = NH.player(play=False); m.setword(D['PLAY_QUEUE'], 0); m.play_pos = -1; m.fs[QUEUE] = b'old'; calls = power_off(m)
    expect(calls == ['save_memoryplay_info'] and m.fs[QUEUE] == b'old', 'nothing was played since the start: the queue of the last time stays')
    # the kill switch
    m = NH.player(); m.fs[NH.KILL] = b''; calls = power_off(m); expect(calls == ['save_memoryplay_info'] and QUEUE not in m.fs, 'the kill switch: stock\'s call alone')
    # no room on the card: nothing is kept, and still no stream address goes to stock
    m = NH.player(); m.fs[QUEUE] = b'old'; m.fail.add(('fopen', QUEUE + '.tmp')); m.fail.add(('open', QUEUE + '.tmp')); m.fail.add(('rename', QUEUE)); m.fail.add(('fwrite', QUEUE + '.tmp')); calls = power_off(m)
    expect(calls == [] and RECORD not in m.fs and rows(m) is None, f'the file cannot be written: no old queue comes back, and stock does not write the stream\'s address either ({calls}, {rows(m)})')
    # a station played last: its clock is not the song's
    m = NH.player(); m.go(20); NH.RA.play(m); m.clock_is(500, 0); power_off(m)
    expect(rows(m) == (0, 0, ['t1', 't2', 't3']), f'a station had the player last: the song\'s place is its beginning, not the station\'s 500 s ({rows(m)})')


def back(ctx):
    """The next start, and Play."""
    expect = ctx.expect
    a = NH.player(n=5, at=1); a.go(38); power_off(a)
    m = start(a)
    expect(songs(m) == ['t1', 't2', 't3', 't4', 't5'] and m.play_pos == 1 and [c for c in m.boot if c[0] == 'stock_loadplaylist'] == [('stock_loadplaylist', 1, ALL_SONGS)], f'the queue is the player\'s again, in its order, on its song ({songs(m)}, {m.play_pos})')
    expect(page(m) == [('playing_page', 1, 0xff, 0)] and ('get_id3info',) in m.boot and m.ps == STOPPED and m.log == [], f'Now Playing opens on it and starts nothing ({page(m)})')
    expect((m.at, m.word(NH.INFO + 8)) == (39, 200), f'its clock shows the second it will start at ({m.at})')
    expect(m.asked == [] and m.thread is None and m.worker is None and not [c for c in m.boot if c[0] in ('curl_easy_perform', 'pthread_create')], 'nothing is sent: the Wi-Fi comes up later')
    rec = SB.rec(m, m.queue()[1])
    expect(rec['path'].startswith('http://nd.example:4533/rest/stream') and rec['title'] == 'Song 2' and rec['artist'] == 'An Artist' and rec['album'] == 'An Album', f'its address is made from the saved login ({rec["path"][:40]})')
    m.wifi = 4; m.go(3); expect(m.log == [], 'it waits for Play')
    m.press_play(); expect(m.log == [('start', 't2', 39)], f'Play: from that second ({m.log})')
    log = m.go(3); expect(m.ps == PLAYING and m.at >= 40 and m.hold == 0, f'and on ({log}, {m.at})')
    expect(any(t[0] == PSYMS['nl_awake_tick'] for t in m.timers) and m.awake > 0, 'the player is kept awake for it, as for any stream')
    m.press_next(); expect(m.log[-1] == ('start', 't3', 0), f'the next song starts at its beginning ({m.log})')
    m.play_pos = 0; m.press_next(); expect(m.log[-1] == ('start', 't2', 0), f'and so does the same song, later ({m.log})')
    # another song first
    m = start(a, wifi=4); m.press_next(); expect(m.log == [('start', 't3', 0)], f'Next first: that song, from its beginning ({m.log})')
    m = start(a, wifi=4); m.load(list(m.queue()), 1); expect(m.log == [('start', 't2', 0)], f'the song tapped in a list: from its beginning ({m.log})')
    # Play before the Wi-Fi is up: it waits for it (patch/ndhold.c), at its second
    m = start(a); m.press_play(); log = m.go(4)
    expect(NH.words(log) == [NH.WAITS] and (m.ps, m.at) == (STOPPED, 39), f'Play with no Wi-Fi yet: it waits at its second ({log}, {m.at})')
    m.wifi = 4; log = m.go(5); expect(NH.starts(log) == [('t2', 39)] and m.ps == PLAYING, f'and starts there when it is up ({log})')
    # Resume: Track is the song from its beginning, Off nothing
    m = start(a, TRACK, wifi=4); m.press_play()
    expect(page(m) == [('playing_page', 1, 0xff, 0)] and m.log == [('start', 't2', 0)], f'Resume Track: the song from its beginning ({m.log})')
    m = start(a, OFF); expect(m.queue() == [] and page(m) == [], 'Resume off at the start: nothing comes back')
    # switched off again before Play
    m = start(a); power_off(m); expect(rows(m) == (1, 39, ['t1', 't2', 't3', 't4', 't5']), f'never started: the next power-off keeps the same second ({rows(m)})')
    b = start(m, wifi=4); b.press_play(); expect(b.log == [('start', 't2', 39)], f'({b.log})')


def edges(ctx):
    """What may have changed between the two, and files that are not right."""
    expect = ctx.expect
    a = NH.player(n=4, at=2); a.go(18); power_off(a)
    m = start(a, queue=lambda m: [m.record(path='/mnt/mmc/a.flac', rid=7)])
    expect(songs(m) == ['/mnt/mmc/a.flac'] and page(m) == [], 'stock resumed a library song: left alone')
    m = start(a, clear=(SA.CONF,)); expect(m.queue() == [] and page(m) == [], 'signed out: nothing')
    a.pay('sba_conf_clear'); expect(QUEUE not in a.fs, 'Sign Out removes the kept queue with the cache')
    a = NH.player(n=4, at=2); a.go(18); power_off(a); good = a.fs[QUEUE]; size = (len(good) - 16) // 5
    for label, blob in (('an empty file', b''), ('no rows', good[:16]), ('the state row alone', good[:16 + size]), ('another kind of file', b'SBA9' + good[4:]), ('a cut file', good[:-7])):
        a.fs[QUEUE] = blob; m = start(a)
        expect(m.queue() == [] and page(m) == [] or label == 'a cut file' and songs(m)[:1] == ['t1'], f'{label}: nothing comes back, nothing breaks ({songs(m)})')
    full = bytearray(good); full[16:] = b'\xff' * (len(good) - 16); a.fs[QUEUE] = bytes(full); m = start(a)
    expect(m.play_pos in (-1, 0), f'a file of rubbish: every text ends, the place is inside the queue ({m.play_pos})')
    a.fs[QUEUE] = good
    # a length that shrank below the second
    r = SA.read_rows(a, QUEUE, 'track'); pos = 16 + size * 3 + SA_OFF['seconds']; short = bytearray(good); struct.pack_into('<I', short, pos, 10); a.fs[QUEUE] = bytes(short)
    m = start(a, wifi=4); m.press_play(); expect(m.log == [('start', 't3', 0)] and r[0][8] == 2, f'the second is past the song\'s length: from its beginning ({m.log})')
    # downloads: a song that is on the card plays from there, also without Wi-Fi; a DSD song needs its file
    a = NH.player(n=4, at=1); a.go(18); power_off(a)
    t = SD.track('t2', 'Song 2', 'flac'); SB.dl_two_tracks(a, [t])
    m = start(a); m.press_play(); path = m.ident(m.queue()[1])
    expect(path == f'{SD.MUSIC}/{SD.name_of(t)}' and m.log == [('start', path, 19)], f'downloaded meanwhile: its file, no Wi-Fi needed ({m.log})')
    a = NH.player(n=4, at=1); a.go(18); power_off(a)
    blob = bytearray(a.fs[QUEUE]); size = (len(blob) - 16) // 5; blob[16 + 2 * size + SA_OFF['suffix']:16 + 2 * size + SA_OFF['suffix'] + 4] = b'dsf\0'; a.fs[QUEUE] = bytes(blob)
    m = start(a, wifi=4); m.press_play()
    expect(songs(m) == ['t1', 't3', 't4'] and m.log == [('start', 't3', 0)], f'a DSD song whose file is gone is left out; the next one, from its beginning ({songs(m)}, {m.log})')
    # a long queue: the songs from the playing one on
    a = NH.player(n=4); recs = [a.recs[i % 4] for i in range(620)]; a.load(recs, 300); a.go(5); power_off(a)
    at, sec, ids = rows(a)
    expect(len(ids) == 500 and ids[at] == 't1' and at == 180 and sec == a.at > 2, f'620 songs, on the 301st: the last 500, the place kept ({len(ids)}, {at}, {sec})')
    a.load(recs, 10); a.go(5); power_off(a); at, sec, ids = rows(a)
    expect(len(ids) == 500 and at == 0 and ids[0] == 't3', f'on the 11th: 500 from the playing one on ({len(ids)}, {at})')
    m = start(a, wifi=4); m.press_play(); expect(len(m.queue()) == 500 and m.log == [('start', 't3', a.at)], f'({len(m.queue())}, {m.log})')
    # a queue of both kinds: the server's songs come back
    a = NH.player(n=4, at=2); recs = list(a.recs); recs.insert(1, a.record(path='/mnt/mmc/a.flac', rid=7)); a.load(recs, 3); a.go(9); power_off(a)
    expect(rows(a) == (2, a.at, ['t1', 't2', 't3', 't4']) and a.at > 5, f'a library song among them is left out, the place stays on its song ({rows(a)})')


def shuffled(ctx):
    """Shuffle on: the shuffled order comes back, and Shuffle off still gives the order before."""
    expect = ctx.expect
    a = NH.player(n=6, play=False); a.fs[SHUFFLE] = b'1\n'; a.pay('pod_shuffle_kind')
    a.load(a.recs, 2); order = songs(a); a.go(12); power_off(a)
    was = [r['created'] for r in a.kept] if rows(a) else None
    expect(order != ['t1', 't2', 't3', 't4', 't5', 't6'] and rows(a)[2] == order and sorted(was) == [0, 1, 2, 3, 4, 5], f'the order it plays in, with each song\'s place before the shuffle ({order}, {was})')
    m = start(a, wifi=4)
    expect(songs(m) == order and m.play_pos == rows(a)[0], f'it is not shuffled again ({songs(m)})')
    song = songs(m)[m.play_pos]; m.pay('pod_set_shuffle', a0=0)
    expect(songs(m) == ['t1', 't2', 't3', 't4', 't5', 't6'] and songs(m)[m.play_pos] == song, f'Shuffle off: the order before, on the same song ({songs(m)}, {m.play_pos})')


def cars(ctx):
    """Car Mode: the song starts by itself once it can."""
    expect = ctx.expect
    tick = lambda m: m.pay('nr_car_tick')
    a = NH.player(n=3, at=1); a.go(28); power_off(a)
    m = start(a, OFF, car_mode=1)
    expect((PSYMS['nr_car_tick'], 2000) in [t[:2] for t in m.timers] and m.log == [], 'a stream: a check every two seconds for the Wi-Fi')
    r = [tick(m) for _ in range(3)]; m.wifi = 4; r += [tick(m)]; early = list(m.log); r += [tick(m)]
    expect(r == [O['RET_REPEAT']] * 4 + [O['RET_REMOVE']] and early == [] and m.log == [('start', 't2', 29)], f'the Wi-Fi seen twice in a row: it plays, from its second ({r}, {m.log})')
    m = start(a, OFF, car_mode=1); r = [tick(m) for _ in range(151)]
    expect(r == [O['RET_REPEAT']] * 150 + [O['RET_REMOVE']] and m.log == [], f'no Wi-Fi for five minutes: it gives up ({r.count(O["RET_REPEAT"])})')
    m = start(a, OFF, car_mode=1, wifi=4); m.press_play(); n = len(m.log); expect(tick(m) == O['RET_REMOVE'] and len(m.log) == n, 'Play came first: no second start')
    m = start(a, OFF, car_mode=1, wifi=4); car(m, 0); expect(tick(m) == O['RET_REMOVE'] and m.log == [], 'Car Mode switched off meanwhile: nothing')
    m = start(a, OFF, car_mode=1, wifi=4); m.pay('sh_load_playlist', a0=m.new_deque(m.queue()), a1=0, a2=0xf003); expect(tick(m) == O['RET_REMOVE'] and m.log == [], 'another queue loaded meanwhile: nothing')
    SB.dl_two_tracks(a, [SD.track('t2', 'Song 2', 'flac')]); m = start(a, OFF, car_mode=1)
    expect(tick(m) == O['RET_REMOVE'] and [(s[1]) for s in NH.starts(m.log)] == [29], f'a downloaded song needs no Wi-Fi ({m.log})')
    m = start(a, LOCATION); expect(PSYMS['nr_car_tick'] not in [t[0] for t in m.timers], 'without Car Mode there is no such check')


def build(ctx):
    """The one word in into_poweroff, and the stock code around it."""
    expect = ctx.expect
    raw, built = stock_demo_bytes(), built_demo_bytes()
    w = lambda b, a: struct.unpack_from('<I', b, pod.fileoff(b, a))[0]
    site = pod.POWEROFF_SITE
    expect(site == 0x4e7750 and w(raw, site) == 0x0411f007 and w(built, site) >> 26 == 3 and (w(built, site) & 0x3ffffff) << 2 == PSYMS['nr_power_off'], 'into_poweroff\'s `bal save_memoryplay_info` is `jal nr_power_off`')
    expect(all(w(raw, a) == old and (a == site or w(built, a) == old) for a, old, _ in pod.POWEROFF_PINS), 'every pinned word is stock\'s, but the site')
    expect(MANIFEST['hook_poweroff'] == {'addr': site, 'target': PSYMS['nr_power_off']}, 'the manifest records the hook')


SA_OFF = {}


def layout():
    """The byte of each member of a track row (test/pod/sbapi.py's format)."""
    names = ('id', 'title', 'artist', 'album', 'album_id', 'cover', 'suffix', 'seconds')
    fmt, at = SA.FMT['track'], 0
    import re
    for (count, code), name in zip(re.findall(r'(\d*)([sIB])', fmt[1:]), names):
        SA_OFF[name] = at; at += int(count or 1) if code == 's' else 4


layout()
SECTIONS = [keep, back, edges, shuffled, cars, build]


def run(ctx):
    for section in SECTIONS:
        section(ctx)
