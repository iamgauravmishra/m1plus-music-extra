"""A song of the queue that cannot be played (docs/modules/ndkeep.md "A stream that fails", docs/modules/queue.md "A missing file while playing"): the payload's idle pass (hook 36), home timer
(hook 37), start hook (16) and keep-awake tick run as the main loop runs them, against a model of stock's player client and of hciplayer that keeps stock's own words (the status, the running
byte, the second to start at, the clock): what a song that cannot be opened, one that ends early and one whose data stops do to them is written from the code (docs/modules/ndkeep.md). The
server answers, or does not, through the scripted libcurl. Sections: wifi, server, gone, early, user, limits, local, stock."""
import struct
from harness import *   # noqa: F401,F403  (test/patch.py initialises the harness before loading a module)

SB = sibling('sbsrc')
RA = sibling('radio')
SA = SB.SA
D = {k: v[0] for k, v in pod.DATA.items()}
STATUS, RUNNING, ENGINE, RESUME, SAVED, INFO, PRELOAD, NEXT, GAPLESS = (D['MCL_STATUS'], D['HCI_RUNNING'], D['HCI_RUNNING'] + 1, D['RESUME_POS'], 0xa0f344, D['MCL_PLAYINFO'], D['MCL_PRELOAD'],
                                                                        D['MCL_PRELOAD_NEXT'], D['MCL_GAPLESS'])
NOTFILE, NOTSUPPORT = '/tmp/notfile', '/tmp/notsupport'
KILL = '/mnt/mmc/m1plus-off'
STOPPED, PLAYING, PAUSED = 1, 2, 3
STEP = 50         # ms: one round of the main loop
BUFFER = 4000     # ms of music hciplayer holds when the data stops
GIVES_UP = 30000  # and when it takes a silent connection for dead
WAITS = 'No Wi-Fi. Music continues when it’s back.'
NO_SERVER = "Can't connect to the server"
NOT_THERE, CANT = 'Song not found on the server', "Can't play"


def card(i): return f'/mnt/mmc/Music/{i}.flac'


class Player(SB.SM, RA.RM):
    """The Navidrome tests' card and server with stock's player behind it. `log`: what a listener would notice, in order: ('start', song, second), ('toast', text), ('dialog',), ('stop',), ('ends',) the queue."""
    def __init__(self):
        super().__init__()
        self.log, self.msgs, self.song, self.pending = [], [], None, None
        self.gone, self.short, self.once, self.slow, self.dead = {}, {}, set(), {}, set()   # songs: not to be played and what hciplayer does then (a marker and "error", or an "exit" at once: the
        # demuxer knows nothing of an error page); the second they end at (once: the first time only); ms to open; opened, then no data
        self.deleted = set()   # songs the server says it does not have
        self.server, self.refuses, self.repeat, self.silent = True, False, 0, False   # refuses: a wrong login; repeat: stock's mode (0 off, 1 one, 3 all); silent: hciplayer answers nothing while it waits for data
        self.worker, self.latency, self.asked, self.awake = None, 150, [], 0
        self.workers, self.made = [], []   # threads made and not run yet (the fetch ahead's worker beside the requests'), each (due, thread); every pthread_create of a call
        self.since = dict(poll=0, home=0, tick=0)
        self.setword(STATUS, STOPPED); self.setword(RESUME, -1)
        self.ptype = 0xf003
        self.handlers[PSYMS['stock_start_player_trampoline']] = 'stock_start_player_trampoline'

    ps = property(lambda self: self.word(STATUS), lambda self, v: self.setword(STATUS, v))
    hs = property(lambda self: self.u.mem_read(ENGINE, 1)[0], lambda self, v: self.u.mem_write(ENGINE, bytes([v])))

    # ---- stock's client (demo's mcl* functions)
    def clock_is(self, cur, total): self.setword(INFO + 8, total); self.setword(INFO + 12, cur)
    def queue(self):
        q = self.word(D['PLAY_QUEUE']); return self.deques.get(q, []) if q else []

    def ident(self, rec):
        path = self.read_cstr(self.word(rec + SB.REC_PATH)); return path.split('id=')[1].split('&')[0] if '://' in path else path

    def start_player(self):   # mclStartPlayer @0x5d791c
        q, pos = self.queue(), self.play_pos
        if not 0 <= pos < len(q): return 0xffffffff
        at = self.s32(RESUME)
        if at >= 0: self.setword(RESUME, -1)
        self.pending = (self.ident(q[pos]), max(at, 0)); self.log.append(('start', *self.pending))
        self.run, self.ps, self.msgs = 1, PLAYING, []
        self.clock_is(0, 0); self.setword(PRELOAD, 0)
        return 1

    def stop(self, order=False):   # mclStop @0x5d4dac, mclOrderStop @0x5d4c44
        if self.run or order:
            self.song = self.pending = None; self.msgs = []; self.run = 0; self.clock_is(0, 0); self.log.append(('stop',))
            if order: self.setword(RESUME, -1)
        self.ps = STOPPED

    def next_song(self, ended):   # mclNextSong @0x5d7e40; True: mclStartPlayer comes next
        self.setword(RESUME, -1)
        if ended and self.u.mem_read(GAPLESS, 1)[0] and self.word(PRELOAD) == 1:
            self.play_pos = self.word(NEXT); self.run = 1; self.clock_is(0, 0); self.setword(PRELOAD, 0)
            return False
        if ended and self.repeat == 1: return True
        if self.play_pos + 1 < len(self.queue()): self.play_pos += 1; return True
        if self.repeat == 3 or not ended: self.play_pos = 0; return True
        self.stop(); self.log.append(('ends',))
        return False

    def poll(self):   # the status poll @0x5d2508: the oldest answer; an "exit" or an "error" drops those behind it
        said = self.msgs.pop(0) if self.msgs else None
        if said == 'exit': self.run = 0; self.msgs = []
        elif said == 'error':
            self.setword(SAVED, self.ps); self.setword(RESUME, self.word(INFO + 12)); self.ps = STOPPED; self.run = 0; self.msgs = []
        return bool(self.run) and said is None and self.song is not None and self.song['playing'] and not (self.silent and self.song['still'])   # ("ready" while a song is opened)

    def auto_change(self):   # mclAutoChange @0x5d8944; True: mclStartPlayer comes next
        if self.ps == STOPPED or self.ptype == 2 or not 0 <= self.play_pos < len(self.queue()): return False
        if not self.run: return self.next_song(True)
        cur, total = self.word(INFO + 12), self.word(INFO + 8)
        if self.u.mem_read(GAPLESS, 1)[0] and self.poll() and self.word(PRELOAD) == 0 and total >= 3 and 0 < total - cur < 6 and self.play_pos + 1 < len(self.queue()):
            self.setword(NEXT, self.play_pos + 1); self.setword(PRELOAD, 1)
        return False

    # ---- hciplayer: one song at a time; a newer start replaces the one that is being opened
    def net(self, ident): return '/' == ident[0] or (self.wifi > 0 and self.server)

    def length(self, ident): return next(int(t['seconds']) for i, t in enumerate(self.tracks) if ident in (t['id'], card(i + 1)))

    def engine(self):
        if self.pending:
            ident, at = self.pending; self.pending = None
            self.song = dict(id=ident, at=at * 1000, open=self.clock + self.slow.get(ident, 200), playing=False, still=0, since=self.clock)
        s = self.song
        if not s: return
        step, s['since'] = self.clock - s['since'], self.clock
        if not s['playing']:
            if self.clock < s['open']: return
            how = NOTFILE if not self.net(s['id']) else self.gone.get(s['id'])
            if how:
                if how != 'exit': self.fs[how] = b''
                self.msgs.append('exit' if how == 'exit' else 'error'); self.song = None
                return
            s['playing'] = True
        if self.ps == PAUSED: return
        if self.net(s['id']) and s['id'] not in self.dead: s['still'] = 0
        else: s['still'] += step
        if s['still'] >= GIVES_UP + BUFFER: self.msgs.append('exit'); self.song = None; return
        if s['still'] <= BUFFER: s['at'] += step
        if s['at'] >= 1000 * self.short.get(s['id'], self.length(s['id']) or 200):
            if s['id'] in self.once: self.once.remove(s['id']); del self.short[s['id']]
            after = self.word(NEXT) if self.word(PRELOAD) == 1 else -1   # the song opened ahead (Gapless) comes at once
            self.msgs.append('exit'); self.song = None
            if after >= 0: self.pending = (self.ident(self.queue()[after]), 0)

    # ---- the main loop
    def pay(self, name, **regs):
        r = self.call(PSYMS[name], count=1 << 40, **regs)
        self.log += [('toast', c[1].encode('latin-1').decode()) for c in self.calls if c[0] == 'toast']
        self.awake += sum(c[0] == 'reset_poweroptions_timer' for c in self.calls)
        for th in self.made or ([self.thread] if self.thread else []): self.workers.append((self.clock + self.latency, th))
        self.made, self.thread = [], None
        self.worker = self.workers[0] if self.workers else None
        return r

    def due(self, what, ms):
        if self.clock - self.since[what] < ms: return False
        self.since[what] = self.clock
        return True

    def round(self, step=STEP):
        self.clock += step
        self.engine()
        if self.due('poll', 200):   # mclSyncPlayerStatus's thread @0x5d3044
            self.hs = int(self.poll()) if self.run else 0
            if self.hs: self.clock_is(self.song['at'] // 1000, self.length(self.song['id']))
        while self.workers and self.clock >= self.workers[0][0]:
            th = self.workers.pop(0)[1]
            self.worker = self.workers[0] if self.workers else None
            self.pay_worker(th)
        self.pay('rd_auto_change')
        if self.due('home', 500):
            for path, at in self.marks:
                if self.pay('rd_notice', a0=at, a1=0) == 0: self.fs.pop(path, None); self.log.append(('dialog', path)); self.stop(order=True)
        if self.due('tick', 1000) and any(t[0] == PSYMS['nl_awake_tick'] for t in self.timers) and self.pay('nl_awake_tick') != O['RET_REPEAT']:
            self.timers = [t for t in self.timers if t[0] != PSYMS['nl_awake_tick']]

    def pay_worker(self, th):
        self.call(th[0], a0=th[1], count=1 << 40)

    def answer(self, url, opts):
        ident = url.split('&id=')[1].split('&')[0] if '/rest/getSong' in url else None
        if ident: self.asked.append(ident)
        if not (self.wifi > 0 and self.server): return {'rc': 7}
        return {'body': SA.err_json(40) if self.refuses else SA.err_json(70) if ident in self.deleted else SA.ok_json(song={'id': ident, 'title': 'x'})}

    def go(self, seconds, step=STEP):
        """The player runs for so long; what happened meanwhile."""
        del self.log[:]
        for _ in range(int(seconds * 1000 / step)): self.round(step)
        return list(self.log)

    # ---- the listener
    def press_play(self):
        if self.ps == PLAYING: self.ps = PAUSED
        elif self.ps == PAUSED: self.ps = PLAYING
        else: self.stop(); self.pay('rd_start_player')

    def press_next(self):
        if self.next_song(False): self.pay('rd_start_player')

    def load(self, recs, at=0):
        self.stop(); self.pay('sh_load_playlist', a0=self.new_deque(recs), a1=at, a2=0xf003); self.pay('rd_start_player')

    at = property(lambda self: self.word(INFO + 12))
    hold = property(lambda self: self.call(PSYMS['nd_holding'], count=1 << 20))

    def _hook(self, u, address, size, _):
        name = self.handlers.get(address, '')
        a0, a1 = u.reg_read(UC_MIPS_REG_A0), u.reg_read(UC_MIPS_REG_A1)
        ret, then = None, None
        if name == 'mclGetPlayStatus': ret = self.ps
        elif name == 'mclGetSavePlayStatus': ret = self.word(SAVED)
        elif name == 'mclGetHciplayerStatus': ret = self.hs
        elif name == 'mclGetPlayTime': self.setword(a0, self.word(INFO + 12)); self.setword(a1, self.word(INFO + 8)); ret = 1
        elif name == 'mclStop': self.stop(); ret = 1
        elif name == 'mclOrderStop': self.stop(order=True); ret = 1
        elif name == 'stock_start_player_trampoline': ret = self.start_player()
        elif name == 'mclNextSong': ret = 1; then = self.next_song(a0 != 0)
        elif name == 'mclAutoChange': ret = 1; then = self.auto_change()
        elif name == 'pthread_create' and self.thread_ok:   # (the harness's own model, and each thread kept)
            super()._hook(u, address, size, _); self.made.append(self.thread)
            return
        elif name == 'play_pause_music':   # @0x4e47e4, for a stopped player: the output, mclStop, mclStartPlayer
            assert self.ps == STOPPED, 'play_pause_music for a player that is not stopped'
            self.stop(); then = True; ret = 1
        if ret is None: return super()._hook(u, address, size, _)
        u.reg_write(UC_MIPS_REG_V0, ret & 0xffffffff)
        if then: u.reg_write(UC_MIPS_REG_T9, PSYMS['rd_start_player'])   # stock's bal mclStartPlayer is the last thing it does: the hook runs, then returns to the payload
        u.reg_write(UC_MIPS_REG_PC, PSYMS['rd_start_player'] if then else u.reg_read(UC_MIPS_REG_RA))


def machine(n=3, seconds=200):
    """The player just started, signed in, the card in, the Wi-Fi up; `tracks`: a server album of n songs of `seconds`."""
    m = Player()
    m.dirs.update({'/mnt/mmc', '/mnt/mmc/.m1plus'}); m.present.add(SB.PCN.CA); m.reuse_heap = True
    m.fs['/dev/urandom'] = bytes(range(1, 65))
    m.put(SA.CONF, b'http://nd.example:4533|alice|secret')
    m.card_mounted, m.wifi, m.curl_site, m.thread = True, 4, m.answer, None
    m.fs['/tmp/mmc_add'] = b''
    m.marks = [(p, m.cstr(p)) for p in (NOTFILE, NOTSUPPORT)]
    m.tracks = [SB.trk(i + 1, seconds=seconds) for i in range(n)]
    return m


def player(n=3, at=0, play=True, seconds=200, local=()):
    """The album as the queue, as its page plays it (local: the songs that are files on the card), started on song `at`; it ran for a few seconds."""
    m = machine(n, seconds)
    m.curl_site = SB.quiet_site()
    SB.playit(m, SB.play_setup(m, m.tracks), at)
    m.recs, m.thread, m.curl_site = m.played[0], None, m.answer
    for i in local: m.setword(m.recs[i] + SB.REC_PATH, m.cstr(card(i + 1)))
    if play: m.load(m.recs, at); m.go(2)
    return m


def starts(log): return [e[1:] for e in log if e[0] == 'start']
def words(log): return [e[1] for e in log if e[0] == 'toast']
def state(m): return m.ps, m.play_pos, m.at
def dialogs(log): return [e[1] for e in log if e[0] == 'dialog']


def wifi(ctx):
    """The Wi-Fi goes: the queue stays on the song at its second, and it plays on from there when the Wi-Fi is back."""
    expect = ctx.expect
    m = player(); log = m.go(40)
    expect(log == [] and m.hold == 0 and m.asked == [] and state(m) == (PLAYING, 0, 41), f'a song that plays: nothing is asked, nothing said ({log}, {state(m)})')
    m.wifi = -1; log = m.go(20)
    held = m.at
    expect(starts(log) == [] and words(log) == [WAITS] and not dialogs(log) and state(m) == (STOPPED, 0, held) and 43 <= held <= 47, f'the Wi-Fi gone: stopped where the music ended, one line says why ({log}, {state(m)})')
    expect(m.word(INFO + 8) == 200, 'the clock shows that second and the length, as the paused song did')
    m.awake = 0; log = m.go(60)
    expect(log == [] and m.asked == [] and state(m) == (STOPPED, 0, held) and m.hold == 2 and m.awake >= 55, f'it waits: no other song, no request, the player kept awake ({log}, {m.awake})')
    m.wifi = 4; log = m.go(5)
    expect(starts(log) == [('t1', held)] and words(log) == [] and m.asked == ['t1'] and m.ps == PLAYING, f'the Wi-Fi back: the server is asked for the song, then it plays from its second ({log}, {m.asked})')
    log = m.go(4)
    expect(log == [] and m.at > held and m.hold == 0, f'and it plays on ({state(m)})')
    log = m.go(200)
    expect(starts(log) == [('t2', 0)] and words(log) == [], f'its end is an end: the next song starts at its beginning ({log})')
    # the drop is shorter than what hciplayer holds
    m = player(); m.go(10); m.wifi = -1; a = m.go(3); m.wifi = 4; b = m.go(20)
    expect(a + b == [] and m.at >= 30, f'a short drop: nothing happens ({a + b}, {m.at})')
    # the connection dies at once: an early end instead of a clock that stands still
    m = player(); m.go(30); m.short['t1'] = m.at + 1; m.wifi = -1; log = m.go(5)
    expect(starts(log) == [] and words(log) == [WAITS] and state(m)[:2] == (STOPPED, 0) and m.at >= 31, f'the stream ends at once without Wi-Fi: the same ({log}, {state(m)})')
    m.short.clear(); held = m.at; m.wifi = 4; log = m.go(5)
    expect(starts(log) == [('t1', held)], f'and on from there ({log})')
    # the next song cannot be opened: it waits at its beginning
    m = player(seconds=30); m.go(20); m.wifi = -1; m.server = True; m.short['t1'] = m.at + 1; log = m.go(3)
    expect(state(m)[:2] == (STOPPED, 1) or state(m)[:2] == (STOPPED, 0), f'near the end ({state(m)})')
    m = player(); m.wifi = -1; m.press_next(); log = m.go(4)
    expect(starts(log) == [] and words(log) == [WAITS] and state(m) == (STOPPED, 1, 0) and not dialogs(log), f'Next without Wi-Fi: that song waits, at its beginning; no "File Not Found", no run through the queue ({log}, {state(m)})')
    m.wifi = 4; log = m.go(5)
    expect(starts(log) == [('t2', 0)] and m.ps == PLAYING, f'and starts when the Wi-Fi is back ({log})')
    # the address comes a moment after the signal
    m = player(); m.go(20); m.wifi = -1; m.go(12); held = m.at; m.wifi, m.server = 4, False; log = m.go(4)
    expect(log == [] and m.asked == ['t1'] and m.ps == STOPPED, f'the signal is back, the address is not: no word yet ({log})')
    m.server = True; log = m.go(6)
    expect(starts(log) == [('t1', held)] and words(log) == [], f'the next try, five seconds on ({log})')
    # Gapless and Shuffle change nothing for songs that play
    m = player(n=4, seconds=20); m.u.mem_write(GAPLESS, b'\x01'); log = m.go(50)
    expect(starts(log) == [] and words(log) == [] and m.asked == [] and m.play_pos == 2 and m.hold == 0, f'Gapless: hciplayer goes on by itself, nothing is asked ({log}, {state(m)})')
    # twice in one song
    m = player(); m.go(20); m.wifi = -1; m.go(12); m.wifi = 4; m.go(30); at = m.at; m.wifi = -1; log = m.go(12)
    expect(words(log) == [WAITS] and m.at > at, f'a second drop further on is a trouble of its own, said again ({log}, {state(m)})')


def server(ctx):
    """The Wi-Fi is there and the server is not, or does not take the login."""
    expect = ctx.expect
    m = player(); m.go(20); m.server = False; m.short['t1'] = m.at + 1; log = m.go(3); held = m.at
    expect(starts(log) == [] and words(log) == [NO_SERVER] and state(m) == (STOPPED, 0, held) and held >= 21, f'the server restarts: the song waits, one line says why ({log}, {state(m)})')
    m.short.clear(); del m.asked[:]; log = m.go(70)
    expect(log == [] and 3 <= len(m.asked) <= 4 and m.hold == 2, f'asked again after 5, 10, 20, 40 s, without a word ({m.asked}, {log})')
    m.server = True; log = m.go(61)
    expect(starts(log) == [('t1', held)] and words(log) == [] and m.hold == 0, f'it answers: the song goes on ({log})')
    # the connection stands, no data comes, and hciplayer does not give up by itself: the clock is what tells
    for silent in (False, True):
        m = player(); m.go(20); m.silent = silent; m.dead.add('t1'); m.latency = 100
        log = m.go(BUFFER // 1000 + 28)
        expect(log == [] and m.ps == PLAYING, f'silent {silent}: no data for less than hciplayer waits itself: nothing is done ({log})')
        m.dead.clear(); log = m.go(10)
        expect(log == [] and m.ps == PLAYING and m.at > 25, f'silent {silent}: the data comes again: it plays on ({log}, {state(m)})')
    m = player(); m.go(20); m.server = False; log = m.go(60)
    expect(words(log) == [NO_SERVER] and starts(log) == [] and m.ps == STOPPED and 22 <= m.at <= 27, f'the server gone without a word: hciplayer gives up, the song waits at its second ({log}, {state(m)})')
    # the login
    m = player(); m.go(20); m.refuses = True; m.gone['t1'] = NOTSUPPORT; m.short['t1'] = m.at + 1; log = m.go(3)
    expect(words(log) == ['Incorrect username or password'] and state(m)[:2] == (STOPPED, 0) and m.hold == 1, f'the login is refused: said, and it goes on with Play only ({log})')
    del m.asked[:]; log = m.go(90); expect(log == [] and m.asked == [], 'no request after request with a wrong password')
    # signed out meanwhile
    m = player(); m.go(20); m.wifi = -1; m.go(12); m.pay('sba_conf_clear'); m.wifi = 4; log = m.go(20)
    expect(starts(log) == [], f'signed out while it waits: nothing starts ({log})')


def gone(ctx):
    """A song the server does not have, or that hciplayer cannot play: left out, and the queue goes on."""
    expect = ctx.expect
    for how in (NOTFILE, NOTSUPPORT, 'exit'):
        m = player(n=4, seconds=30); m.gone['t2'] = how; m.deleted.add('t2'); log = m.go(40)
        expect(starts(log) == [('t2', 0), ('t3', 0)] and words(log) == [NOT_THERE] and not dialogs(log) and state(m)[:2] == (PLAYING, 2) and m.asked == ['t2'] and m.hold == 0,
               f'{how}, and the server says it does not have it: left out at once, the next one plays ({log}, {m.asked})')
        m = player(n=4, seconds=30); m.gone['t2'] = how; log = m.go(40)
        expect(starts(log) == [('t2', 0), ('t2', 0), ('t3', 0)] and words(log) == [CANT] and not dialogs(log) and state(m)[:2] == (PLAYING, 2) and m.asked == ['t2', 't2'],
               f'{how}, and the server has it: tried once more, then left out ({log}, {m.asked})')
        m = player(n=2, seconds=30); m.gone['t2'] = how; m.deleted.add('t2'); log = m.go(40)
        expect(words(log) == [NOT_THERE] and ('ends',) in log and m.ps == STOPPED, f'{how}, the last song: the queue ends as after any last song ({log})')
        m = player(n=3, seconds=30); m.repeat = 3; m.gone.update(t1=how, t2=how, t3=how); log = m.go(90)
        expect(len(starts(log)) <= 9 and words(log) == [CANT] * 4 and m.ps == STOPPED and m.go(60) == [], f'{how}, Repeat All and no song that plays: it stops, it does not go round ({log})')
        m = player(n=3, seconds=30); m.repeat = 1; m.go(5); m.gone['t1'] = how; m.deleted.add('t1'); log = m.go(60)
        expect(m.ps == STOPPED and m.play_pos == 0 and words(log) == [NOT_THERE] * 2 and m.go(30) == [], f'{how}, Repeat One on a song that went: it stops ({log})')
    m = player(n=40, seconds=30); m.gone.update({f't{i}': 'exit' for i in range(2, 41)}); m.deleted.update(m.gone); log = m.go(90)
    expect(words(log) == [NOT_THERE] * 21 and m.ps == STOPPED and m.play_pos == 21, f'twenty in a row, and it stops at the next ({len(words(log))}, {state(m)})')
    # deleted while it waits for the Wi-Fi
    m = player(n=3); m.go(20); m.wifi = -1; m.go(12); m.wifi = 4; m.deleted.add('t1'); log = m.go(6)
    expect(starts(log) == [('t2', 0)] and words(log) == [NOT_THERE], f'gone meanwhile: the next song ({log})')
    # Gapless: the next song is opened when this one ends, and stock's poll can drop the "error" behind the "exit"
    for how in (NOTFILE, NOTSUPPORT):
        for lost in (False, True):
            m = player(n=4, seconds=30); m.u.mem_write(GAPLESS, b'\x01'); m.gone['t2'] = how; m.deleted.add('t2'); m.slow['t2'] = 0 if lost else 200; log = m.go(40)
            expect(words(log) == [NOT_THERE] and starts(log) == [('t3', 0)] and m.play_pos == 2 and not dialogs(log), f'Gapless, {how}, the "error" {"lost" if lost else "read"}: the same ({log}, {state(m)})')


def early(ctx):
    """The stream ends before the song does."""
    expect = ctx.expect
    m = player(); m.short['t1'] = 60; m.once.add('t1'); log = m.go(66)
    expect(starts(log) == [('t1', 59)] or starts(log) == [('t1', 60)], f'the server answers: started again at that second ({log})')
    expect(words(log) == [] and m.at > 60 and m.play_pos == 0, f'without a word ({state(m)})')
    m = player(); m.short['t1'] = 60; log = m.go(70)
    expect([s[0] for s in starts(log)] == ['t1', 't2'] and words(log) == [] and m.play_pos == 1 and m.asked == ['t1', 't1'], f'it ends at the same second again: the file is shorter than its length, the next song plays ({log})')
    m = player(); m.short['t1'] = 192; log = m.go(200)
    expect(starts(log) == [('t2', 0)] and m.asked == [], f'an end less than ten seconds early is its end ({log})')
    m = player(seconds=0); log = m.go(3)
    m.short['t1'] = 20; log = m.go(25)
    expect(starts(log) == [('t2', 0)] and m.asked == [], f'no length known: an end is an end ({log})')
    # a paused song whose connection the server closes
    m = player(); m.go(20); m.press_play(); m.msgs.append('exit'); m.song = None; log = m.go(20)
    expect(starts(log) == [] and words(log) == [] and state(m)[:2] == (STOPPED, 0) and 20 <= m.at <= 22 and m.hold == 1 and m.asked == [], f'closed while paused: it stays silent at its second (stock would start the next song) ({log}, {state(m)})')
    held = m.at; m.press_play(); log = m.go(3)
    expect(m.at >= held and m.ps == PLAYING and m.play_pos == 0, f'Play goes on there ({log}, {state(m)})')


def user(ctx):
    """What the listener does meanwhile."""
    expect = ctx.expect
    def waiting(**kw):
        m = player(**kw); m.go(30); m.wifi = -1; m.go(12); assert m.hold == 2, state(m); return m
    m = waiting(); held = m.at; del m.log[:]; m.press_play()
    expect(m.log == [('start', 't1', held)], f'Play while it waits: tried at once, at its second ({m.log})')
    log = m.go(3); expect(words(log) == [WAITS] and state(m) == (STOPPED, 0, held) and m.hold == 2, f'still no Wi-Fi: it waits on, and says so again ({log}, {state(m)})')
    m = waiting(); m.wifi = 4; held = m.at; m.press_play(); log = m.go(4)
    expect(starts(log) == [] and m.at > held and m.hold == 0 and words(log) == [], f'Play with the Wi-Fi just back: it plays, and is not started a second time ({log}, {state(m)})')
    m = waiting(); m.wifi = 4; m.press_next(); log = m.go(10)
    expect(starts(log) == [] and state(m)[:2] == (PLAYING, 1) and m.hold == 0, f'Next: that song plays, the wait is over ({log})')
    m = waiting(local=(1,)); m.press_next(); log = m.go(5); m.wifi = 4; log += m.go(20)
    expect(starts(log) == [] and state(m)[:2] == (PLAYING, 1), f'Next to a downloaded song: it plays, the Wi-Fi coming back changes nothing ({log})')
    m = waiting(); m.load([m.recs[0], m.recs[2]], 0); log = m.go(3); m.wifi = 4; log = m.go(6)
    expect(starts(log) == [('t1', 0)], f'another queue with the same song first: it waits for that one, from its beginning ({log})')
    m = waiting(); at = m.play_pos; row = m.alloc(0x58); m.u.mem_write(row, bytes(m.u.mem_read(m.recs[2], 0x58)))
    q = m.queue(); q.insert(at + 1, row); held = m.at; m.wifi = 4; log = m.go(6)
    expect(starts(log) == [('t1', held)], f'Play Next while it waits: the wait goes on ({log})')
    m = waiting(); m.wifi = 4; RA.play(m); m.pay('rd_stop'); log = m.go(20)
    expect(starts(log) == [] and m.asked == [] and m.hold == 0, f'a station started meanwhile: the wait is over, also after the station ({log})')
    # pause while the server is asked, or while the song is tried again
    m = player(); m.go(20); m.latency = 5000; m.short['t1'] = m.at + 1; m.go(2); expect(m.ps == PLAYING and m.hold == 2, 'the server is being asked: the page looks as before')
    m.press_play(); m.short.clear(); log = m.go(20)
    expect(starts(log) == [] and words(log) == [] and m.ps == STOPPED and m.hold == 1, f'Pause then: it stays silent ({log}, {state(m)})')
    held = m.at; m.press_play(); log = m.go(4); expect(m.ps == PLAYING and m.at > held >= 20, f'and Play goes on there ({state(m)})')
    # something else has the sound
    for what, on, off in (('Wi-Fi Transfer', lambda m: m.u.mem_write(D['WIFITRANSPORT_FLAG'], b'\x01'), lambda m: m.u.mem_write(D['WIFITRANSPORT_FLAG'], b'\0')),
                          ('the Bluetooth receiver', lambda m: m.setword(D['BT_RECV_PAGE'], 2), lambda m: m.setword(D['BT_RECV_PAGE'], 0)),
                          ('a USB DAC', lambda m: m.setword(D['POWER_USBSTATE'], 2), lambda m: m.setword(D['POWER_USBSTATE'], 0))):
        m = waiting(); on(m); m.wifi = 4; log = m.go(15); held = m.at
        expect(log == [] and m.asked == [], f'{what} is on: nothing is asked or started ({log})')
        off(m); log = m.go(5); expect(starts(log) == [('t1', held)], f'{what} off again: it goes on ({log})')


def limits(ctx):
    """It does not wait for ever, and the kill switch turns it off."""
    expect = ctx.expect
    m = player(); m.go(30); m.wifi = -1; m.go(12); held = m.at; log = m.go(600, step=250)
    expect(log == [] and m.hold == 1 and state(m) == (STOPPED, 0, held), f'ten minutes without Wi-Fi: it stays at its place ({log}, {state(m)})')
    m.awake = 0; m.go(20); expect(m.awake == 0, 'and the player may go to standby')
    m.wifi = 4; log = m.go(30); expect(log == [] and m.asked == [], f'the Wi-Fi back after that: nothing starts by itself ({log})')
    del m.log[:]; m.press_play(); expect(m.log == [('start', 't1', held)], f'Play goes on at that second ({m.log})')
    log = m.go(5); expect(m.ps == PLAYING and m.at > held and m.hold == 0, f'({state(m)})')
    m = player(); m.go(30); m.fs[KILL] = b''; m.wifi = -1; log = m.go(60)
    expect(m.asked == [] and words(log) == [] and dialogs(log) == [NOTFILE], f'the kill switch: stock\'s "File Not Found" and stop ({log})')
    # a slow start is not a failure
    m = player(play=False); m.slow['t1'] = 40000; m.load(m.recs, 0); log = m.go(43)
    expect(log == [] and m.ps == PLAYING and m.asked == [] and m.at >= 1, f'a server that takes 40 s to begin: waited for ({log}, {state(m)})')
    # the song a restart brought back, without Wi-Fi
    m = player(play=False); m.pay('sh_load_playlist', a0=m.new_deque(m.recs), a1=1, a2=0xf003); m.wifi = -1; m.setword(RESUME, 77); m.clock_is(77, 200); m.pay('rd_start_player'); log = m.go(3)
    expect(words(log) == [WAITS] and state(m) == (STOPPED, 1, 77), f'a start at a second that fails keeps that second ({log}, {state(m)})')
    m.wifi = 4; log = m.go(6); expect(starts(log) == [('t2', 77)], f'and goes on there ({log})')


def local(ctx):
    """A song on the card whose file is gone: left out with "File not found", the queue goes on (docs/modules/queue.md)."""
    expect = ctx.expect
    FILE = 'File not found'
    files = lambda n, **kw: player(n=n, seconds=30, local=range(n), **kw)
    p = card
    m = files(4); m.gone[p(2)] = NOTFILE; log = m.go(40)
    expect(starts(log) == [(p(2), 0), (p(3), 0)] and words(log) == [FILE] and not dialogs(log) and state(m)[:2] == (PLAYING, 2) and m.asked == [], f'one missing file: tried once, said, the next song plays ({log})')
    for gapless in (0, 1):
        for ms in (0, 60, 200):
            m = files(4); m.u.mem_write(GAPLESS, bytes([gapless])); m.gone[p(2)] = NOTFILE; m.slow[p(2)] = ms; log = m.go(40)
            expect(words(log) == [FILE] and m.play_pos == 2 and starts(log)[-1] == (p(3), 0) and not dialogs(log), f'Gapless {gapless}, opened after {ms} ms: the same ({log}, {state(m)})')
    m = files(3); m.gone[p(3)] = NOTFILE; m.play_pos = 1; log = m.go(80)
    expect(('ends',) in log and words(log) == [FILE] and m.ps == STOPPED, f'the last file: the queue ends ({log})')
    m = files(3); m.repeat = 3; m.gone.update({p(i): NOTFILE for i in (1, 2, 3)}); log = m.go(60)
    expect(dialogs(log) == [NOTFILE] and m.ps == STOPPED and len(starts(log)) <= 6 and m.go(30) == [], f'Repeat All and every file gone: stock\'s dialog and stop, once ({log})')
    m = files(30); m.gone.update({p(i): NOTFILE for i in range(2, 31)}); log = m.go(60)
    expect(words(log) == [FILE] * 20 and dialogs(log) == [NOTFILE] and m.ps == STOPPED, f'twenty in a row, then stock\'s dialog ({len(words(log))})')
    m = files(3); m.repeat = 1; m.go(3); m.gone[p(1)] = NOTFILE; log = m.go(60)
    expect(words(log) == [FILE] and dialogs(log) == [NOTFILE] and m.ps == STOPPED, f'Repeat One on a file that went: once more, then stock\'s ({log})')
    m = files(3); del m.fs['/tmp/mmc_add']; m.gone.update({p(i): NOTFILE for i in (1, 2, 3)}); log = m.go(40)
    expect(dialogs(log) == [NOTFILE] and words(log) == [] and m.play_pos == 1, f'the card is out: stock\'s dialog, the queue is not run through ({log})')
    m = files(3); m.press_next(); m.fs[NOTFILE] = b''; m.stop(); log = m.go(2)
    expect(dialogs(log) == [NOTFILE] and words(log) == [], f'a marker with a player somebody stopped is stock\'s ({log})')
    m = files(3); m.gone[p(2)] = NOTSUPPORT; log = m.go(40)
    expect(dialogs(log) == [NOTSUPPORT] and words(log) == [] and m.ps == STOPPED and m.play_pos == 1, f'a file hciplayer cannot play stays stock\'s: its dialog and stop ({log})')
    # a marker of the song before, left as this one was started
    m = files(3); m.fs[NOTFILE] = b''; m.press_next(); log = m.go(3)
    expect(words(log) == [] and state(m)[:2] == (PLAYING, 1), f'an old marker goes with the next start ({log}, {state(m)})')
    # a queue of both
    m = player(n=4, seconds=30, local=(1,)); m.gone[p(2)] = NOTFILE; log = m.go(40)
    expect(starts(log) == [(p(2), 0), ('t3', 0)] and words(log) == [FILE], f'a missing file among server songs ({log})')
    m = player(n=4, seconds=30, local=(0, 2)); m.gone['t2'] = 'exit'; m.deleted.add('t2'); log = m.go(40)
    expect(starts(log) == [('t2', 0), (p(3), 0)] and words(log) == [NOT_THERE], f'a missing server song among files ({log})')


def stock(ctx):
    """The words the model keeps are the ones stock's code reads (docs/modules/addresses.md)."""
    expect = ctx.expect
    raw = stock_demo_bytes()
    w = lambda a: struct.unpack_from('<I', raw, pod.fileoff(raw, a))[0]
    lo = lambda a: w(a) & 0xffff
    off = lambda a: (0xa10000 - a) and (a - 0xa10000) & 0xffff
    expect(lo(0x5d2508 + 0x15c) == off(STATUS) and lo(0x5d2638) == off(SAVED) and lo(0x5d2658) == off(RESUME) and lo(0x5d2678) == off(RUNNING), 'the poll\'s "error": the status 1, the old one saved, the clock\'s second kept, the running byte 0')
    expect(lo(0x5d25b8) == off(RUNNING) and lo(0x5d8974) == off(STATUS) and lo(0x5d8a64) == off(RUNNING), 'its "exit": the running byte 0; mclAutoChange reads both')
    expect(lo(0x5d7e90) == off(PRELOAD) and lo(0x5d7e7c) == off(GAPLESS) and lo(0x5d7ed0) == off(PRELOAD) and lo(0x5d7edc) == off(NEXT), 'mclNextSong: the preload taken over once, with the Gapless byte on')


SECTIONS = [wifi, server, gone, early, user, limits, local, stock]


def run(ctx):
    for section in SECTIONS:
        section(ctx)
