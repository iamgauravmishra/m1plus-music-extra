"""Line Out guard (patch/loguard.c, docs/modules/lineout.md "Line Out guard"): hooks 56 (on_wm_idle_status's check_headset_status call) and 57 (into_standby's toolsIntoStandby call), the
boot trip in hook 47 (config_init's set_devicevolume), the owed warning, the Settings switch and the warning page.

The payload runs in Unicorn against the built demo. Stock's check_headset_status, set_hs_po_output, set_hs_bal_output, set_outputchannel and judge_outputdevice run for real, with the detect
pins (toolsGpioGetValue) as the test sets them; set_devicevolume is the built demo's jump to the hook (patch/btsync.c), and stock's own body behind it is a mock that sends what stock sends:
the Line Out step 100 while the byte is set on the jacks, else the volume. The DAC level, the mute and the play state are followed through every call, so a test can say whether Line Out's
level ever reached an unmuted jack."""
import os, struct
from harness import *   # noqa: F401,F403  (test/patch.py initialises the harness before loading a module)
import cdefs

G = cdefs.defines(os.path.join(ROOT, 'patch', 'loguard.h'), strings=True)
BT = cdefs.defines(os.path.join(ROOT, 'patch', 'btsync.h'), strings=True)
FILE, KILL, SAFE = G['LG_FILE'], '/mnt/mmc/m1plus-off', G['LG_SAFE_VOL']
BYTE, VOL, OUT = pod.DATA['LINEOUT_FLAG'][0], pod.DATA['G_VOLUME'][0], pod.DATA['HEADSET_OUTPUT'][0]
BAL_STATE, PO_STATE = 0xa0a124, 0xa0a128   # stock's remembered pins (check_headset_status)
REAL = {'check_headset_status': 0x4ce148}   # (set_hs_po_output, set_hs_bal_output run for real too: no FUNCTIONS entry)
QUIET = ('usleep', 'airplayGetFlag', 'mclSetDacPwr', 'save_stop_player', 'save_start_player', 'notifyPlayStatus', 'dmrNotifyPlayStatus', 'sendBtHeadsetPlayStatus', 'awake_screen',
         'toolsGpioSetValue', 'mclSetOutChannel', 'set_dacmode', 'mclSetLineOut', 'notifyVolume', 'set_outputchannel', 'judge_outputdevice', 'stop_player')
PAYLOAD_RA = 0xb00000   # a caller that is not config_init


class GM(Machine):
    COUNT = True

    def __init__(self):
        super().__init__()
        self.handlers[PSYMS['stock_devicevolume_trampoline']] = 'stock_devicevolume'
        self.handlers.pop(pod.DEVVOL, None)   # set_devicevolume is the built demo's `j btsync_devicevolume`: stock's callers reach the hook for real
        for a in REAL.values(): self.handlers.pop(a, None)
        self.handlers[PSYMS['pd_open_page']] = 'pd_open_page'
        self.handlers[0x746610] = 'usleep'   # demo's own PLT stub (set_hs_po_output, set_hs_bal_output wait between their steps)
        self.pins = {G['LG_PIN_BAL']: 0, G['LG_PIN_PO']: 0}
        self.play, self.mute, self.dac, self.gain_saved = 2, 0, 0, 0
        self.ev = []            # what reached the sound: ('mute', m), ('dac', step), ('pause',), ('gain', mode), ('cfg', key, v), ('open',), ('stock', vol)
        self.loud = []          # each moment the jacks were unmuted with the DAC above SAFE: (step, the event index)
        self.top = None         # window_manager_get_top_window
        self.dialog = False     # widget_is_dialog(top)
        self.standby = 0

    def note(self, e):
        self.ev.append(e)
        if not self.mute and self.dac > SAFE and getattr(self, 'out_way', 0) == 0: self.loud.append((self.dac, len(self.ev) - 1))

    def _hook(self, u, address, size, _):
        name = self.handlers.get(address, '')
        a0, a1, a2 = (u.reg_read(r) for r in (UC_MIPS_REG_A0, UC_MIPS_REG_A1, UC_MIPS_REG_A2))
        ret = None
        if name == 'toolsGpioGetValue': ret = self.pins.get(self.read_cstr(a0), 0)
        elif name == 'mclGetPlayStatus': ret = self.play
        elif name == 'mclSetPause': self.play = 3; self.note(('pause',)); ret = 0
        elif name == 'mclSetMute': self.mute = a0; self.note(('mute', a0)); ret = 1
        elif name == 'stock_devicevolume':   # stock's body: the Line Out branch sends 100 while the byte is set on the jacks, else the volume
            step = 100 if self.u.mem_read(BYTE, 1)[0] and getattr(self, 'out_way', 0) == 0 else a0
            self.dac = step; self.note(('stock', a0)); ret = 0
        elif name == 'mclSetVol': self.dac = a0; self.note(('dac', a0)); ret = 0
        elif name == 'mclSetGainMode': self.note(('gain', a0, a1)); ret = 0
        elif name == 'mclGetGainMode': ret = self.gain_saved
        elif name == 'write_int_config': self.note(('cfg', self.read_cstr(a2), a0)); ret = 0
        elif name == 'pd_open_page': self.note(('open', self.read_cstr(a0))); ret = 0 if getattr(self, 'open_fail', False) else 1
        elif name == 'toolsIntoStandby': self.standby += 1; self.note(('standby',)); ret = 0
        elif name == 'window_manager_get_top_window': ret = self.top or 0
        elif name == 'widget_is_dialog': ret = int(self.dialog)
        elif name in QUIET: self.note((name,)); ret = 0
        if ret is None: return super()._hook(u, address, size, _)
        u.reg_write(UC_MIPS_REG_V0, ret & 0xffffffff); u.reg_write(UC_MIPS_REG_PC, u.reg_read(UC_MIPS_REG_RA))


def machine(lineout=1, bal=0, po=0, play=2, volume=60, way=0, output=None, known=True):
    """The player with Line Out as given, the pins plugged as given (1 plugged), playing (2) or paused (3). known: stock's remembered pins match (the jacks were seen by an earlier pass)."""
    m = GM()
    m.u.mem_write(BYTE, bytes([lineout]))
    m.setword(VOL, volume); m.out_way = way
    m.setword(OUT, output if output is not None else (bal if bal else 0))
    m.pins = {G['LG_PIN_BAL']: bal, G['LG_PIN_PO']: po}
    if known: m.setword(BAL_STATE, bal); m.setword(PO_STATE, po if not bal else 0)
    m.play = play; m.dac = 100 if lineout and way == 0 else volume
    m.clock = 100000
    return m


def poll(m, n=1):
    for _ in range(n): m.call(PSYMS['lg_poll'], count=4000000)
    return m.ev


def byte(m): return m.u.mem_read(BYTE, 1)[0]
def opened(m): return [e for e in m.ev if e[0] == 'open']
def cfg(m): return [e[1:] for e in m.ev if e[0] == 'cfg']


# ---------------------------------------------------------------------------------------------------------------------------------------------------------------- the build

def pin_tests(ctx):
    expect = ctx.expect
    stock, built = stock_demo_bytes(), built_demo_bytes()
    w = lambda b, a: struct.unpack_from('<I', b, pod.fileoff(b, a))[0]
    sites = (pod.LGPOLL_SITE, pod.LGWAKE_SITE)
    expect(all(w(stock, a) == old and (a in sites or w(built, a) == old) for a, old, _ in pod.LOGUARD_PINS), 'every Line Out guard pin is stock\'s in the stock demo and unchanged in the build, but the two sites')
    expect(w(built, pod.LGPOLL_SITE) == (3 << 26 | PSYMS['lg_poll'] >> 2) and w(built, pod.LGWAKE_SITE) == (3 << 26 | PSYMS['lg_standby'] >> 2),
           'hook 56 is `jal lg_poll` at the idle pass\'s check_headset_status call, hook 57 `jal lg_standby` at into_standby\'s toolsIntoStandby call')
    expect(MANIFEST['hook_lineout_guard'] == {'addr': pod.LGPOLL_SITE, 'target': PSYMS['lg_poll']} and MANIFEST['hook_lineout_wake'] == {'addr': pod.LGWAKE_SITE, 'target': PSYMS['lg_standby']},
           'the manifest records both hooks')
    expect(G['LG_RA_BOOT'] == BT['BSY_RA_BOOT'] == 0x4e6f54 and any(a == 0x4e6f4c for a, *_ in pod.LOGUARD_PINS), 'the boot trip\'s return address is config_init\'s set_devicevolume call, pinned')
    expect(FILE == '/mnt/data/m1plus/playback-lineout-guard' and 'playback-lineout-guard' in pod_pages.SETTING_FILES, 'the owed warning\'s file is listed on Settings Files')
    import math
    m = GM()
    tab = [struct.unpack_from('<h', m.u.mem_read(PSYMS['lg_sin'], 38), 2 * i)[0] for i in range(19)]
    expect(tab == [round(1024 * math.sin(math.radians(5 * i))) for i in range(19)], f'the ring\'s sine table is sin(5 i degrees) x 1024: {tab}')


# ---------------------------------------------------------------------------------------------------------------------------------------------------------------- the jacks

def jack_tests(ctx):
    """Hook 56 with stock's own check_headset_status behind it: every plug change while Line Out is on ends with Line Out off, paused, unmuted at the headphone level, never louder than
    LG_SAFE_VOL on an unmuted jack after the change was seen; with Line Out off the idle pass is exactly stock's."""
    expect = ctx.expect

    def change(start, to, label, play=2, volume=60, **kw):
        m = machine(bal=start[0], po=start[1], play=play, volume=volume, **kw)
        poll(m)   # the pass that notes the pins (no change yet)
        expect(byte(m) == 1 and not [e for e in m.ev if e[0] in ('mute', 'pause', 'gain')], f'{label}: the first pass with Line Out on only notes the pins: {m.ev}')
        m.ev, m.loud = [], []
        m.pins = {G['LG_PIN_BAL']: to[0], G['LG_PIN_PO']: to[1]}
        poll(m)
        return m

    cases = [((0, 1), (1, 1), 'amp in 3.5 mm, an IEM into 4.4 mm (stock: moves the sound to 4.4 mm)'),
             ((1, 0), (1, 1), 'amp in 4.4 mm, an IEM into 3.5 mm (stock ignores 3.5 mm while 4.4 mm is in)'),
             ((0, 1), (0, 0), 'the amp pulled out of 3.5 mm'), ((1, 0), (0, 0), 'the amp pulled out of 4.4 mm'),
             ((0, 0), (0, 1), 'an IEM into an empty 3.5 mm'), ((0, 0), (1, 0), 'an IEM into an empty 4.4 mm'),
             ((1, 1), (0, 1), '4.4 mm pulled with 3.5 mm in'), ((1, 1), (1, 0), '3.5 mm pulled with 4.4 mm in'),
             ((0, 1), (1, 0), 'a swap between the jacks in one pass')]
    for start, to, label in cases:
        for play in (2, 3):
            for volume in (60, 12):
                m = change(start, to, label, play=play, volume=volume)
                k = next((i for i, e in enumerate(m.ev) if e[0] == 'mute'), None)
                tail = m.ev[k:] if k is not None else []
                expect(k is not None and m.ev[k] == ('mute', 1) and k == 0, f'{label} ({"playing" if play == 2 else "paused"}, volume {volume}): muted first: {m.ev}')
                expect(byte(m) == 0 and ('OUTPUTWAY', 0) in cfg(m) and m.mute == 0, f'{label}: Line Out off and saved, the sound back on: {m.ev}')
                expect(not m.loud, f'{label}: never Line Out\'s level (or more than {SAFE}) on an unmuted jack after the change: {m.loud} in {m.ev}')
                expect(m.word(VOL) == min(volume, SAFE) and (volume <= SAFE or ('VOLUME', SAFE) in cfg(m)), f'{label}: the volume {min(volume, SAFE)} (saved when lowered): {cfg(m)}')
                expect(m.play == 3, f'{label}: paused (it was {"playing" if play == 2 else "paused"})')
                expect(m.dac <= SAFE and [e for e in tail if e[0] == 'gain'] == [('gain', 0, 0)], f'{label}: the DAC at the headphone level, stock\'s own gain back (not stored): {m.dac}, {tail}')
                expect(m.fs.get(FILE, b'').strip() == b'1', f'{label}: the warning owed (the file says 1)')
    # the same pass, then the owed warning opens at the next one (screen lit)
    m = change((0, 1), (1, 1), 'IEM into 4.4 mm'); m.screen(1)
    m.clock += 600; m.ev = []; poll(m)
    expect(opened(m) == [('open', 'm1plus_lowarn_page')], f'the next pass opens the warning (rooted, through pd_open_page): {m.ev}')
    m.ev = []; m.clock += 100; poll(m)
    expect(not opened(m), 'at most one try every 500 ms')
    m.ev = []; m.top = m.alloc(0x80); m.dialog = True; m.clock += 600; poll(m)
    expect(not opened(m), 'a dialog in front (the pull-down, a question): it waits')
    m.dialog = False; m.clock += 600; m.ev = []; poll(m)
    expect(opened(m), 'the dialog gone: it opens')
    m.clock += G['LG_RAISE_MS'] + 1000; m.ev = []; poll(m)
    expect(not opened(m), f'after LG_RAISE_MS it stops trying (Line Out stays off): {m.ev}')
    # dark screen: lit first
    m = change((0, 1), (1, 1), 'dark'); m.screen(0); m.clock += 600; m.ev = []; poll(m)
    expect([e[0] for e in m.ev if e[0] in ('awake_screen', 'open')] == ['awake_screen', 'open'], f'a dark screen is lit before the warning opens: {m.ev}')
    # the page refused (pd_open_page fails, a hook missing): Line Out is already off, headphones it stays
    m = change((0, 1), (1, 1), 'refused'); m.screen(1); m.open_fail = True
    for _ in range(30): m.clock += 600; poll(m)
    expect(byte(m) == 0 and m.word(VOL) <= SAFE and m.dac <= SAFE, 'the warning never opens: headphones, the safe volume')
    # a plug bouncing after the trip: Line Out is already off, nothing more
    m = change((0, 1), (1, 1), 'bounce')
    for p in ((1, 0), (1, 1), (0, 1), (1, 1)):
        m.ev, m.loud = [], []; m.pins = {G['LG_PIN_BAL']: p[0], G['LG_PIN_PO']: p[1]}; poll(m)
        expect(byte(m) == 0 and not m.loud and not [e for e in m.ev if e == ('mute', 1)], f'a bounce {p} after the trip: headphones as stock has them, never Line Out: {m.ev}')
    # a plug changed after stock's last pass, before the guard's first: the first pass compares with stock's own remembered pins
    for bal, po, sb, sp, trip, nm in ((0, 1, 0, 0, True, 'an IEM into 3.5 mm just as Line Out went on'), (1, 0, 0, 1, True, 'a plug into 4.4 mm just then'),
                                      (0, 0, 0, 1, True, 'the amp pulled just then'), (0, 1, 0, 1, False, 'nothing changed'), (1, 1, 1, 0, False, '3.5 mm while 4.4 mm is in (stock keeps no reading of it)')):
        m = machine(bal=bal, po=po, known=False); m.setword(BAL_STATE, sb); m.setword(PO_STATE, sp)
        poll(m)
        expect((byte(m) == 0 and not m.loud) if trip else (byte(m) == 1 and ('mute', 1) not in m.ev), f'{nm}: {"the first pass trips" if trip else "the first pass notes the pins"}: {m.ev}')
    # no change: nothing
    m = machine(bal=0, po=1); poll(m, 4)
    expect(byte(m) == 1 and not [e for e in m.ev if e[0] in ('mute', 'pause', 'gain', 'cfg')], f'Line Out on, the amp left alone: nothing for passes on end: {m.ev}')
    # Line Out off: stock's idle pass exactly, no pin read of ours
    for start, to, label in cases:
        m = machine(lineout=0, bal=start[0], po=start[1], volume=60); m.dac = 60
        poll(m)
        m.pins = {G['LG_PIN_BAL']: to[0], G['LG_PIN_PO']: to[1]}; m.ev = []
        poll(m)
        expect(not [e for e in m.ev if e[0] in ('cfg', 'gain')] and m.word(VOL) == 60 and FILE not in m.fs, f'Line Out off, {label}: stock\'s switch only, the volume as it was: {m.ev}')
    m = machine(lineout=0, bal=0, po=1); m.icount = 0
    m.call(PSYMS['lg_poll'], count=4000000)
    expect(not opened(m), 'Line Out off: no warning')
    # Bluetooth or USB audio as the output: Line Out off and the warning, the stream left alone (no mute, no pause)
    for way, out, nm in ((1, 2, 'Bluetooth'), (2, 0, 'USB audio')):
        m = machine(bal=0, po=1, way=way, output=out); poll(m)
        m.ev = []; m.pins = {G['LG_PIN_BAL']: 1, G['LG_PIN_PO']: 1}; poll(m)
        expect(byte(m) == 0 and ('mute', 1) not in m.ev and ('pause',) not in m.ev and m.fs.get(FILE, b'').strip() == b'1', f'{nm}: Line Out off and owed, the stream not muted or paused by us: {m.ev}')
    # the kill switch: stock's pass, Line Out stays
    m = machine(bal=0, po=1); m.present.add(KILL); poll(m)
    m.ev = []; m.pins = {G['LG_PIN_BAL']: 1, G['LG_PIN_PO']: 1}; poll(m)
    expect(byte(m) == 1 and FILE not in m.fs and ('mute', 1) not in m.ev and not [e for e in m.ev if e[0] in ('gain', 'cfg')], f'the kill switch: stock\'s behaviour (no guard): {m.ev}')
    # cost with Line Out off: a load and stock's call
    m = machine(lineout=0, bal=0, po=1); m.icount = 0; m.calls = []
    m.call(PSYMS['lg_poll'], count=4000000)
    expect(not [c for c in m.calls if c[0] == 'access'], 'Line Out off: no access() per pass')


# ---------------------------------------------------------------------------------------------------------------------------------------------------------------- boot and wake

def boot_tests(ctx):
    """Hook 47 at config_init (its return address): with the byte set from config.ini, Line Out off before anything plays and the call sends the headphone volume; the owed warning opens
    LG_SHOW_DELAY_MS after the first idle pass. A warning owed from before a power cut shows again."""
    expect = ctx.expect
    for volume in (80, 15):
        m = machine(bal=0, po=1, volume=volume, play=1); m.dac = 0   # (nothing plays yet at config_init)
        m.call(PSYMS['btsync_dispatch'], a0=volume, a1=G['LG_RA_BOOT'], count=4000000)
        st = [e for e in m.ev if e[0] == 'stock']
        expect(byte(m) == 0 and st == [('stock', min(volume, SAFE))] and m.dac == min(volume, SAFE) and not m.loud,
               f'boot with Line Out on (volume {volume}): the byte off before config_init\'s own call, which sends {min(volume, SAFE)}: {m.ev}')
        expect(('OUTPUTWAY', 0) in cfg(m) and ('gain', 0, 0) in m.ev and not [e for e in m.ev if e[0] in ('mute', 'pause')] and m.fs.get(FILE, b'').strip() == b'1',
               f'boot: saved off, stock\'s gain mode back, nothing to pause, the warning owed: {m.ev}')
        m.ev = []; m.screen(1); poll(m)
        expect(not opened(m), 'the first idle pass: not yet (Home and its menu first)')
        m.clock += G['LG_SHOW_DELAY_MS'] + 10; poll(m)
        expect(opened(m), f'LG_SHOW_DELAY_MS after the first pass: the warning: {m.ev}')
    # owed from before: Line Out already off, the warning again
    m = machine(lineout=0, volume=20); m.fs[FILE] = b'1\n'
    m.call(PSYMS['btsync_dispatch'], a0=20, a1=G['LG_RA_BOOT'], count=4000000)
    m.screen(1); poll(m); m.clock += G['LG_SHOW_DELAY_MS'] + 10; poll(m)
    expect(opened(m) and byte(m) == 0, 'a warning owed before the power went: shown again at boot')
    for v, why in ((b'0\n', 'answered'), (None, 'no file')):
        m = machine(lineout=0, volume=20)
        if v is not None: m.fs[FILE] = v
        m.call(PSYMS['btsync_dispatch'], a0=20, a1=G['LG_RA_BOOT'], count=4000000)
        m.screen(1); poll(m); m.clock += G['LG_SHOW_DELAY_MS'] + 10; poll(m)
        expect(not opened(m) and [e for e in m.ev if e[0] == 'stock'] == [('stock', 20)], f'boot, Line Out off, {why}: stock\'s, no warning')
    # any other caller with the byte set: not the guard (the tile's own switch-on, a key, DLNA)
    m = machine(bal=0, po=1)
    m.call(PSYMS['btsync_dispatch'], a0=60, a1=PAYLOAD_RA, count=4000000)
    expect(byte(m) == 1 and FILE not in m.fs, 'another caller: Line Out as it is')
    m = machine(bal=0, po=1); m.present.add(KILL)
    m.call(PSYMS['btsync_dispatch'], a0=60, a1=G['LG_RA_BOOT'], count=4000000)
    expect(byte(m) == 1 and FILE not in m.fs, 'boot with the kill switch: stock\'s Line Out')


def wake_tests(ctx):
    """Hook 57: toolsIntoStandby returns at wake; with the byte set Line Out goes off before into_standby restarts the player, and the warning opens at the next idle pass."""
    expect = ctx.expect
    m = machine(bal=0, po=1, play=3, volume=70)
    m.call(PSYMS['lg_standby'], count=4000000)
    expect(m.standby == 1 and m.ev[0] == ('standby',), 'stock\'s suspend first')
    expect(byte(m) == 0 and m.word(VOL) == SAFE and ('OUTPUTWAY', 0) in cfg(m) and m.dac <= SAFE and m.fs.get(FILE, b'').strip() == b'1', f'woken with Line Out on: off, volume {SAFE}, owed: {m.ev}')
    m.ev = []; m.screen(1); m.clock += 10; poll(m)
    expect(opened(m), 'the next idle pass opens the warning')
    # the plug swapped while asleep: the first pass after wake sees headphones as stock has them
    m = machine(bal=0, po=1, play=3); m.call(PSYMS['lg_standby'], count=4000000)
    m.ev, m.loud = [], []; m.pins = {G['LG_PIN_BAL']: 1, G['LG_PIN_PO']: 0}; poll(m)
    expect(not m.loud and byte(m) == 0, f'a plug swapped during sleep: stock\'s first check after wake at the headphone level: {m.ev}')
    m = machine(lineout=0, bal=0, po=1, play=3, volume=70); m.call(PSYMS['lg_standby'], count=4000000)
    expect(m.ev == [('standby',)] and m.word(VOL) == 70, 'woken with Line Out off: stock\'s, nothing else')
    m = machine(bal=0, po=1, play=3); m.present.add(KILL); m.call(PSYMS['lg_standby'], count=4000000)
    expect(byte(m) == 1, 'the kill switch: stock\'s')


# ---------------------------------------------------------------------------------------------------------------------------------------------------------------- the switch and the page

def switch_tests(ctx):
    """Settings > Output > Line Out: off as the tile turns it off (no clamp); on only after stock's own question, then the tile's on (gain, byte, saved, set_devicevolume)."""
    expect = ctx.expect
    m = machine(volume=60)
    r = m.call(PSYMS['lg_toggle'], count=4000000)
    expect(r == 0 and byte(m) == 0 and ('OUTPUTWAY', 0) in cfg(m) and m.word(VOL) == 60, f'on -> off: the tile\'s off, the volume kept: {m.ev}')
    m = machine(lineout=0, volume=40); m.confirm_answer = 0
    m.call(PSYMS['lg_toggle'], count=4000000)
    asked = [c for c in m.calls if c[0] == 'confirm']
    expect(byte(m) == 0 and not cfg(m) and len(asked) == 1 and asked[0][2] == G['LG_CONFIRM_KIND'], f'off -> on, stock\'s question (kind 1, the tile\'s) answered No: nothing: {asked}')
    m = machine(lineout=0, volume=40, bal=0, po=1); m.confirm_answer = O['CONFIRM_YES']; m.dac = 40
    m.call(PSYMS['lg_toggle'], count=4000000)
    expect(byte(m) == 1 and ('OUTPUTWAY', 1) in cfg(m) and [e for e in m.ev if e[0] == 'gain'] == [('gain', 1, 0)] and m.dac <= 100, f'answered Yes: the tile\'s on (Gain High, the byte, saved): {m.ev}')
    expect(FILE not in m.fs, 'the Settings switch never owes a warning (it asked its own question)')
    expect(pod_pages.LINEOUT_NOTE == 'Applies to both jacks. Unplug headphones first.', 'the Output page\'s note')
    out = pod_pages.PSOUTPUT_PAGE.layout
    labels = [getattr(r, 'label', None) for r in out]
    expect(labels[:2] == ['Line Out', 'Line Out Level'] and out[0].action == pod_pages.ACT_LINEOUT and pod_pages.ACT_LINEOUT in pod_pages.SWITCH_ACTIONS,
           f'Playback Settings > Output starts with the Line Out switch and Line Out Level: {labels}')
    expect(not any(getattr(r, 'action', None) == pod_pages.ACT_LOLEVEL for r in pod_pages.PSVOLUME_PAGE.layout), 'Line Out Level is no longer on Volume & Sound (one place)')


def page_tests(ctx):
    """The warning page: no navbar, one full-window view, its texts; Use Headphones closes it (Line Out stays off); the hold turns Line Out on only after LG_HOLD_MS, an early release or a slide
    off cancels; with both jacks empty the hold does nothing."""
    expect = ctx.expect
    W = G['LG_W']

    def page(bal=0, po=1):
        m = machine(lineout=0, bal=bal, po=po, play=3, volume=20)
        m.fs[FILE] = b'1\n'
        win = m.widget('lowarn_win'); m.widget('navigationbar_view'); m.widget('pod_listview')
        m.call(PSYMS['lowarn_opened'], a0=win, count=40000000)
        m.win = win
        m.view = next(c[1] for c in m.calls if c[0] == 'view_create')
        return m

    def ptr(m, kind, x, y):
        e = m.alloc(0x30); m.u.mem_write(e, bytes(0x30)); m.setword(e + 0x18, x); m.setword(e + 0x1c, y)
        fn, ctx_ = m.bound[(m.view, O['EVT_POINTER_' + kind])]
        return m.call(fn, a0=ctx_, a1=e, count=4000000)

    def hold_ticks(m, ms):
        fn = PSYMS['lg_hold_tick']
        t = 0
        while t < ms and any(v[1] == fn for v in m.wtimers.values()):
            m.clock += G['LG_FRAME_MS']; t += G['LG_FRAME_MS']
            for i, (w, cb, _) in list(m.wtimers.items()):
                if cb != fn: continue
                e = m.alloc(0x60); m.u.mem_write(e, bytes(0x60)); m.setword(e + O['TIMER_CTX'], w)
                if m.call(cb, a0=e, count=40000000) == O['RET_REMOVE']: m.wtimers.pop(i, None)

    m = page()
    texts = [c[2] for c in m.calls if c[0] == 'widget_set_text_utf8']
    expect(all(t in texts for t in ('Very loud', 'Can damage your hearing', 'Never use with earphones. Is an amplifier connected?', 'Use Headphones', 'Hold 3 seconds for Line Out')),
           f'the page\'s texts: {texts}')
    expect(('widget_set_visible', m.widgets['navigationbar_view'], 0) in [c[:3] for c in m.calls if c[0] == 'widget_set_visible'], 'the navbar hidden (and insensitive)')
    vc = [c for c in m.calls if c[0] == 'view_create']
    expect(len(vc) == 1, 'one full-window view')
    # the paint: the red ground, the dark band, the button, the disc and the ring (dots lit as the hold runs)
    def paint(m):
        m.fills = []
        e = m.alloc(0x40); m.u.mem_write(e, bytes(0x40)); m.setword(e + O['EVENT_PAINT_CANVAS'], m.alloc(0x80))
        fn, ctx_ = m.bound[(m.view, O['EVT_BEFORE_PAINT'])]
        m.call(fn, a0=ctx_, a1=e, count=40000000)
        return m.fills
    f = paint(m)
    expect(f[:2] == [(G['LG_BG'], 0, 0, W, G['LG_H']), (G['LG_BAND'], 0, G['LG_BAND_Y'], W, G['LG_BAND_H'])] and any(x[0] == G['LG_BTN_INK'] for x in f) and not any(x[0] & 0xffffff == 0xffffff and x[0] >> 24 > 0x80 and x[2] > G['LG_HOLD_CY'] - G['LG_RING_R'] - 10 for x in f),
           f'the page paints its ground, band, button and disc; the ring all dim at rest ({len(f)} fills)')
    hx, hy = G['LG_HOLD_CX'], G['LG_HOLD_CY']
    m2 = page(); ptr(m2, 'DOWN', hx, hy); hold_ticks(m2, G['LG_HOLD_MS'] // 2)
    lit = {(x[1] // 8, x[2] // 8) for x in paint(m2) if x[0] & 0xffffff == 0xffffff and x[0] >> 24 > 0x80 and x[2] > G['LG_HOLD_CY'] - G['LG_RING_R'] - 10}
    expect(lit and all(x >= hx // 8 - 1 for x, _ in lit), f'half way: lit dots on the right half only (clockwise from the top): {sorted(lit)[:6]}')
    ptr(m2, 'UP', hx, hy)
    # Use Headphones: a tap on the white button
    bx, by = W // 2, G['LG_BTN_Y'] + G['LG_BTN_H'] // 2
    ptr(m, 'DOWN', bx, by); ptr(m, 'UP', bx, by)
    expect(m.fs.get(FILE, b'').strip() == b'0' and byte(m) == 0 and any(c[0] == 'window_close' for c in m.calls), f'Use Headphones: answered, Line Out stays off, the page closes: {[c for c in m.calls if c[0] in ("window_close",)]}')
    # the hold: early release cancels
    hx, hy = G['LG_HOLD_CX'], G['LG_HOLD_CY']
    m = page(); ptr(m, 'DOWN', hx, hy); hold_ticks(m, G['LG_HOLD_MS'] - 300); ptr(m, 'UP', hx, hy)
    expect(byte(m) == 0 and m.fs.get(FILE, b'').strip() == b'1', 'let go 300 ms early: nothing, still owed')
    m = page(); ptr(m, 'DOWN', hx, hy); hold_ticks(m, 1000); ptr(m, 'MOVE', hx + G['LG_HOLD_HIT'] + 5, hy); hold_ticks(m, G['LG_HOLD_MS'])
    expect(byte(m) == 0, 'the finger slid off the button: cancelled')
    m = page(); ptr(m, 'DOWN', hx, hy); hold_ticks(m, 1000); m.pins = {G['LG_PIN_BAL']: 0, G['LG_PIN_PO']: 0}; hold_ticks(m, G['LG_HOLD_MS'])
    expect(byte(m) == 0, 'the amplifier pulled out during the hold: cancelled')
    m = page(); ptr(m, 'DOWN', hx, hy); hold_ticks(m, G['LG_HOLD_MS'] + 100)
    expect(byte(m) == 1 and ('OUTPUTWAY', 1) in cfg(m) and m.fs.get(FILE, b'').strip() == b'0' and m.play == 3, f'a full hold: Line Out on, saved, answered, still paused: {m.ev}')
    # Play pressed while the page was up: the hold's end pauses before Line Out goes on (never Line Out's level while playing)
    m = page(); m.play = 2; ptr(m, 'DOWN', hx, hy); m.ev = []; hold_ticks(m, G['LG_HOLD_MS'] + 100)
    kinds = [e[0] for e in m.ev]
    expect(byte(m) == 1 and m.play == 3, f'music playing at the hold\'s end: Line Out on, paused: {m.ev}')
    loud = [i for i, k in enumerate(kinds) if k in ('gain', 'cfg', 'dac')]
    expect('pause' in kinds and loud and kinds.index('pause') < loud[0], f'paused before Line Out\'s gain, setting or level: {m.ev}')
    expect([e for e in m.ev if e[0] == 'gain'][:1] == [('gain', 1, 0)], 'Gain High as the tile sets it (hook 53\'s body first)')
    # both jacks empty: the hold does nothing
    m = page(bal=0, po=0)
    texts = [c[2] for c in m.calls if c[0] == 'widget_set_text_utf8']
    expect('Plug in the amplifier first' in texts, 'both jacks empty: the caption says plug in the amplifier first')
    ptr(m, 'DOWN', hx, hy); hold_ticks(m, G['LG_HOLD_MS'] + 100); ptr(m, 'UP', hx, hy)
    expect(byte(m) == 0, 'both jacks empty: the hold never turns Line Out on')
    # closed any other way (Back, Home): heard, Line Out off
    m = page(); fn, ctx_ = m.bound[(m.win, O['EVT_DESTROY'])]; m.call(fn, a0=ctx_, a1=0, count=4000000)
    expect(m.fs.get(FILE, b'').strip() == b'0' and byte(m) == 0, 'closed by Back or Home: answered, Line Out stays off')


LG_TEXTS = (('Very loud', 'TITLE', 1), ('Can damage your hearing', 'BAND', 1), ('Never use with earphones. Is an amplifier connected?', 'BODY', 3), ('Use Headphones', 'BTN', 1),
            ('Hold 3 seconds for Line Out', 'CAP', 2), ('Plug in the amplifier first', 'CAP', 2), ('Line Out', 'HOLD', 2))


def wrap_lines(width, text, room):
    """The lines a wrapping label breaks text into: at spaces where the text has them (word_wrap), else at any character (CJK, Thai)."""
    words = text.split(' ') if ' ' in text else list(text)
    sep = ' ' if ' ' in text else ''
    lines, cur = [], ''
    for w_ in words:
        t = cur + sep + w_ if cur else w_
        if width(t) <= room or not cur: cur = t
        else: lines.append(cur); cur = w_
    lines.append(cur)
    return lines if all(width(x) <= room for x in lines) else lines + ['(too wide)']


def text_tests(ctx):
    """The warning's texts in every language fit their boxes in the built font: one line for the title, the band and the button, at most three for the body, two for the caption and the disc."""
    expect = ctx.expect
    from awtk_text import Ttf, awtk_width
    raw = os.path.join(WORK, 'rootfs/release/assets/default/raw/fonts')
    ui, bold = Ttf(os.path.join(raw, 'default.ttf')), Ttf(os.path.join(raw, 'lyrics.ttf'))
    room = {'TITLE': G['LG_W'] - 2 * G['LG_PAD'], 'BAND': G['LG_W'] - 2 * G['LG_PAD'], 'BODY': G['LG_W'] - 2 * G['LG_PAD'], 'BTN': G['LG_W'] - 2 * G['LG_PAD'] - 24,
            'CAP': G['LG_W'] - 2 * G['LG_PAD'], 'HOLD': 2 * G['LG_HOLD_R'] - 16}
    tall = {'BODY': G['LG_BODY_H'], 'CAP': G['LG_CAP_H'], 'HOLD': 2 * G['LG_HOLD_R'] - 16}
    for key, box, most in LG_TEXTS:
        for loc in pod_i18n.LOCALES:
            text = pod_i18n.TEXT[key][loc]
            px = G[f'LG_{box}_PX']
            face = bold if box == 'TITLE' and all(bold.glyph(c) for c in text) else ui
            lines = wrap_lines(lambda t: awtk_width(face, t, px), text, room[box])
            fits = len(lines) <= most and (box not in tall or len(lines) * round(px * 1.25) <= tall[box])
            expect(fits, f'{loc} {key!r} ({box}, {px} px): {len(lines)} line(s) in {room[box]} px, at most {most}: {lines}')


SECTIONS = [pin_tests, jack_tests, boot_tests, wake_tests, switch_tests, page_tests, text_tests]
