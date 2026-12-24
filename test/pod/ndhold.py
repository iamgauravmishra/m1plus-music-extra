"""A Navidrome song waits for the Wi-Fi (patch/ndhold.c, docs/modules/queue.md "A Navidrome stream that fails"): the three ways in (the open fails, the position stands still, the song ends early),
the server's answer (skipped as not on the server, held as unreachable, a refused login), the hold (stock's stop, one message, the queue's place and second), the tries (the Wi-Fi up 2 s,
5 s then doubled to 60 s), the second after a try, the awake limit, what ends it, and what is left as it was (local songs, the kill switch). The radio machine (test/pod/radio.py) runs the
idle pass (hook 36) and the home timer (hook 37); the player and the server's ping are mocks that set what stock and the worker set."""
import os, re
from harness import *   # noqa: F401,F403  (test/patch.py initialises the harness before loading a module)

R = sibling('radio')
_e = re.search(r'enum \{\s*SBA_OK = 0,(.*?)\};', open(os.path.join(ROOT, 'patch', 'sbapi.h')).read(), re.S).group(1)
SBA = {n: i + 1 for i, n in enumerate(re.findall(r'^\s*(SBA_[A-Z]+)', _e, re.M))}   # SBA_NOCONF 1, SBA_NOWIFI 2 ...
ST_LOAD, ST_OK, ST_FAIL = 1, 2, 3
MARK = '/tmp/notfile'
URL = 'http://srv/rest/stream.view?id=%d&t=x'
NOWIFI, SERVER, LOGIN, GONE = "No Wi-Fi. Music continues when it's back.", "Can't connect to the server", 'Incorrect username or password', 'Song not found on the server'


class HM(R.RM):
    """The radio machine with a player that starts a queue song (mclStartPlayer: playing, or failing with the marker when start_fails), stock's mclOrderStop, the seek, and the ping."""
    def __init__(self):
        super().__init__()
        self.start_fails, self.ping = 0, (ST_LOAD, 0)
        self.pings, self.starts, self.seeks, self.awake, self.usb = 0, [], [], 0, 0

    def _hook(self, u, address, size, _):
        name = self.handlers.get(address, '')
        a0 = u.reg_read(UC_MIPS_REG_A0)
        if name == 'stock_start_player_trampoline':
            self.starts.append(self.play_pos); self.ps, self.hs = 2, 0
            if self.start_fails: self.run = 0; self.fs[MARK] = b''
            else: self.run = 1
            return self.ret(u, 1)
        if name == 'mclOrderStop': self.calls.append(('mclOrderStop',)); self.ps, self.run, self.hs = 1, 0, 0; return self.ret(u, 1)
        if name == 'mclSetSeek': self.seeks.append(a0); return self.ret(u, 1)
        if name == 'navigator_window_is_exist' and self.read_cstr(a0) == 'usbmode_page': return self.ret(u, self.usb)
        if name == 'reset_poweroptions_timer': self.awake += 1; return self.ret(u, 0)
        if name == 'sba_ping': self.pings += 1; self.ping = (ST_LOAD, 0); return self.ret(u, self.ping_rc)
        if name == 'sba_ping_state':
            st, code = self.ping
            if a0: self.setword(a0, code)
            return self.ret(u, st)
        return super()._hook(u, address, size, _)

    def ret(self, u, v):
        u.reg_write(UC_MIPS_REG_V0, v & 0xffffffff); u.reg_write(UC_MIPS_REG_PC, u.reg_read(UC_MIPS_REG_RA))


def machine(n=3, pos=0, local=False, wifi=3):
    m = HM(); m.ping_rc = 0; m.log = []; m.went = False
    for sym in ('stock_start_player_trampoline', 'stock_save_stop_trampoline', 'stock_save_start_trampoline', 'sba_ping', 'sba_ping_state'):
        m.handlers[PSYMS[sym]] = sym
    m.fs['/tmp/mmc_add'] = b''; m.ps, m.ptype, m.wifi, m.clock = 2, 0, wifi, 1_000_000
    m.play([m.record(path=f'/mnt/mmc/a/{i}.flac' if local else URL % i) for i in range(n)], pos)
    m.run = 1
    return m


def run(m, sym, *a):
    """A payload call; its stock calls go on m.log (m.calls is each call's own)."""
    r = m.call(PSYMS[sym], *a, count=8000000); m.log += m.calls; return r
def auto(m):
    """One idle pass; m.went: stock's mclAutoChange was called on a song that ended (it starts the next one; on a stopped player or a running song it does nothing)."""
    m.proc = []; ended = m.ps == 2 and not m.run; r = run(m, 'rd_auto_change'); m.went = ended and m.proc == [('mclAutoChange',)]; return r
def notice(m): return run(m, 'rd_notice', m.buf(MARK), 4)
def active(m): return m.call(PSYMS['nd_hold_active'], count=200000) == 1
def advanced(m): return m.went
def stops(m): return sum(c == ('mclOrderStop',) for c in m.log)
def toasts(m): return [c[1] for c in m.log if c[0] == 'toast']


def wait(m, ms, step=250):
    """ms of idle passes, step apart: the passes that advanced (stock's mclAutoChange called)."""
    went = 0
    for _ in range(ms // step):
        m.clock += step; auto(m); went += advanced(m)
    return went


def fail_open(m, how='auto'):
    """The playing song's open fails: hciplayer's marker, the running byte 0 while stock still says playing; one idle pass (or the home timer)."""
    m.fs[MARK] = b''; m.run = 0
    return auto(m) if how == 'auto' else notice(m)


def open_tests(ctx):
    expect = ctx.expect
    # without Wi-Fi: held at once, no dialog, no skip
    for how in ('auto', 'timer'):
        m = machine(wifi=0); fail_open(m, how)
        expect(active(m) and MARK not in m.fs and toasts(m) == [NOWIFI] and stops(m) == 1 and m.ps == 1 and not advanced(m) and m.pings == 0,
               f'{how}: a stream that cannot open without Wi-Fi: held, stock\'s stop, "{NOWIFI}", the marker taken, nothing skipped ({toasts(m)}, {stops(m)}, {m.ps}, {m.proc}, {m.pings})')
        expect(wait(m, 30000) == 0 and m.starts == [] and toasts(m) == [NOWIFI], f'the Wi-Fi stays away: nothing starts, nothing more is said ({m.starts}, {toasts(m)})')
    # the Wi-Fi back: 2 s later the same song again, from its start (it had not played)
    m = machine(wifi=0); fail_open(m); wait(m, 10000)
    m.wifi = 3; wait(m, 1750)
    expect(m.starts == [], 'the Wi-Fi up for under 2 s: not yet')
    wait(m, 500)
    expect(m.starts == [0] and m.play_pos == 0 and active(m), f'up for 2 s: the held song starts again ({m.starts})')
    m.play_time = (1, 240); m.hs = 1; wait(m, 500)
    expect(not active(m) and m.seeks == [] and wait(m, 2000) == 0, f'it plays: the hold is over (no seek: it had not played) ({active(m)}, {m.seeks})')
    # with Wi-Fi: the server is asked first; the idle pass waits
    m = machine(); fail_open(m)
    expect(active(m) and m.pings == 1 and toasts(m) == [] and stops(m) == 0 and not advanced(m), 'Wi-Fi up: the server is asked, nothing said yet, no stop')
    expect(wait(m, 3000) == 0, 'while it is asked, the idle pass starts nothing')
    m.ping = (ST_OK, 0); auto(m)
    expect(not active(m) and toasts(m) == [GONE] and advanced(m), f'the server answers: the song is not there, "{GONE}", and the idle pass plays the next one')
    for code, word in ((SBA['SBA_NET'], SERVER), (SBA['SBA_HTTP'], SERVER), (SBA['SBA_AUTH'], LOGIN), (SBA['SBA_NOWIFI'], NOWIFI)):
        m = machine(); fail_open(m); m.ping = (ST_FAIL, code); auto(m)
        expect(active(m) and toasts(m) == [word] and stops(m) == 1 and not advanced(m), f'the ping fails with {code}: held, "{word}" ({active(m)}, {toasts(m)}, {stops(m)}, {m.proc})')
    m = machine(); m.ping_rc = SBA['SBA_NOCONF']; fail_open(m)
    expect(active(m) and toasts(m) == [SERVER] and stops(m) == 1, 'no ping can be asked (signed out): held as unreachable')
    # what stays as it was
    m = machine(local=True, wifi=0); fail_open(m, 'timer')
    expect(not active(m) and toasts(m) == ['File not found'], 'a song on the card: "File not found" and the next one, as before')
    for k in (R.KILL, R.KILL_DATA):
        m = machine(wifi=0); m.fs[k] = b''; fail_open(m)
        expect(not active(m) and MARK in m.fs and advanced(m), f'the kill switch {k}: stock\'s')


def tries_tests(ctx):
    expect = ctx.expect
    # the server does not answer: tries 5 s after, then 10, 20, 40, then every 60 s, each asking again
    m = machine(); m.start_fails = 1; fail_open(m); m.ping = (ST_FAIL, SBA['SBA_NET']); auto(m)
    t0, at = m.clock, []
    for _ in range(int(300000 / 250)):
        m.clock += 250; n = len(m.starts); auto(m)
        if len(m.starts) > n: at.append((m.clock - t0) // 1000)
        if m.pings > len(at) and m.ping[0] == ST_LOAD: m.ping = (ST_FAIL, SBA['SBA_NET'])
    gaps = [b - a for a, b in zip([0] + at, at)]
    expect(len(gaps) >= 6 and all(abs(g - w) <= 1 for g, w in zip(gaps, [5, 10, 20, 40, 60, 60])) and toasts(m) == [SERVER], f'tries 5, 10, 20, 40, then 60 s apart (each the server\'s answer later), one message ({gaps})')
    # ten minutes: kept awake, then no more tries; the user's Play still continues it
    m = machine(wifi=0); fail_open(m)
    wait(m, 590000, step=5000); a = m.awake
    expect(25 <= a <= 31, f'kept awake while it waits ({a} calls in about ten minutes)')
    wait(m, 20000, step=5000); a = m.awake; m.wifi = 3; wait(m, 120000, step=1000)
    expect(m.starts == [] and m.awake == a and active(m), f'after ten minutes: no tries and no longer kept awake ({m.starts}, {m.awake - a})')
    run(m, 'rd_start_player'); m.play_time = (1, 300); m.hs = 1; wait(m, 500)
    expect(not active(m), 'the user\'s Play of the held song: it plays, the hold is over')
    # a try that does not get going: after 10 s it is held again, and tried later
    m = machine(); fail_open(m); m.ping = (ST_FAIL, SBA['SBA_NET']); auto(m); wait(m, 5500)
    a = list(m.starts); m.ping = (ST_FAIL, SBA['SBA_NET']); wait(m, 10500)
    expect(a == [0] and m.ps == 1 and active(m) and m.pings == 2 and stops(m) == 2, f'a try that hangs: stopped again after 10 s and the server asked again ({a}, {m.pings}, {stops(m)})')
    m.ping = (ST_FAIL, SBA['SBA_NET']); wait(m, 12000)
    expect(m.starts == [0, 0], f'and tried again after the doubled wait ({m.starts})')
    # a refused login: never tried again by itself
    m = machine(); fail_open(m); m.ping = (ST_FAIL, SBA['SBA_AUTH']); auto(m); wait(m, 120000, step=1000)
    expect(m.starts == [] and active(m) and toasts(m) == [LOGIN], 'a refused login: no tries')


def stall_tests(ctx):
    expect = ctx.expect
    m = machine(wifi=0); m.play_time = (73, 300); wait(m, 9500)
    expect(not active(m) and stops(m) == 0, 'the position still for under 10 s: nothing')
    m.wifi = 0; wait(m, 1000)
    expect(active(m) and stops(m) == 1 and toasts(m) == [NOWIFI], 'still for 10 s without Wi-Fi: stopped and held at 1:13')
    m.wifi = 3; m.play_time = (0, 300); wait(m, 6000)   # (a start clears the player's position until its first answer)
    expect(m.starts == [0], f'the Wi-Fi back: the song again ({m.starts})')
    m.hs = 1; wait(m, 500)
    expect(m.seeks == [73] and not active(m), f'and once it plays, at its second ({m.seeks})')
    m = machine(); m.play_time = (40, 300); wait(m, 10500)
    expect(active(m) and m.pings == 1 and stops(m) == 1 and toasts(m) == [], 'still for 10 s with Wi-Fi: stopped, the server asked')
    m.ping = (ST_OK, 0); auto(m); wait(m, 500)
    expect(m.starts == [0] and toasts(m) == [], 'it answers: the song again at once, nothing said')
    m = machine(); m.play_time = (40, 300)
    for k in range(80):
        m.play_time = (40 + k // 4, 300); m.clock += 250; auto(m)
    expect(not active(m), 'a moving position: nothing')
    m = machine(wifi=0); m.play_time = (40, 300); m.ps = 3; wait(m, 20000)
    expect(not active(m), 'paused: no stall')
    m = machine(local=True, wifi=0); m.play_time = (40, 300); wait(m, 20000)
    expect(not active(m), 'a song on the card: no stall watch')


def early_tests(ctx):
    expect = ctx.expect
    m = machine(wifi=0); m.play_time = (100, 300); wait(m, 1000)
    m.run = 0; auto(m)
    expect(active(m) and not advanced(m) and toasts(m) == [NOWIFI], f'ended at 1:40 of 5:00 without Wi-Fi: held, not skipped ({active(m)}, {toasts(m)}, {m.proc})')
    m.wifi = 3; m.play_time = (0, 300); wait(m, 6000); m.hs = 1; wait(m, 500)
    expect(m.seeks == [100], f'and played again at 1:40 ({m.seeks})')
    m = machine(wifi=0); m.play_time = (295, 300); wait(m, 1000); m.run = 0; auto(m)
    expect(not active(m) and advanced(m), 'ended at its end: the next one, as always')
    m = machine(wifi=0); m.play_time = (100, 300); wait(m, 1000); m.ps = 1; m.run = 0; auto(m)
    expect(not active(m), 'stopped by the user: nothing')


def ends_tests(ctx):
    """What ends a hold, and the hook the coordinator's queue resume calls."""
    expect = ctx.expect
    m = machine(wifi=0); fail_open(m)
    m.play_pos = 1; run(m, 'rd_start_player')
    expect(not active(m), 'Next (another song started): the hold is over')
    m = machine(wifi=0); fail_open(m); run(m, 'pod_play_replaced'); auto(m)
    expect(not active(m), 'a new queue or station: over')
    m = machine(wifi=0); fail_open(m); m.wifi = 3; m.usb = 1
    wait(m, 20000)
    expect(m.starts == [] and active(m), 'USB drive mode: no tries')
    m = machine(wifi=0); m.ps = 1; m.run = 0; m.play_pos = 2
    run(m, 'nd_hold_start', 90)
    expect(active(m) and toasts(m) == [NOWIFI], 'nd_hold_start: held as without Wi-Fi, with the message')
    m.wifi = 3; wait(m, 6000)
    expect(m.starts == [2], f'the Wi-Fi up: the song at the play position ({m.starts})')
    m.play_time = (0, 300); m.hs = 1; wait(m, 500)
    expect(m.seeks == [90] and not active(m), f'at its second ({m.seeks})')


SECTIONS = [open_tests, tries_tests, stall_tests, early_tests, ends_tests]
