"""Sample Rate, the lamp's fourth mode (patch/tracklamp.c, docs/modules/display.md "Sample Rate"): the hook's cost with the setting off and on, the rate's colour (every band, DSD, USB DAC
mode), the six themes as the timer draws them, the pause fade, what lets the lamp go (stop, the kill switch, Follow Screen, the radio) and what it then shows, the saved setting, and the
LED Light and Theme pickers."""
import os
from harness import *   # noqa: F401,F403  (test/patch.py initialises the harness before loading a module)
import cdefs

DEFS = cdefs.defines(os.path.join(ROOT, 'patch', 'tracklamp.h'), strings=True)
FILE, LAMP, UAC, KILL = DEFS['TL_FILE'], DEFS['TL_LAMP'], DEFS['TL_UAC'], '/mnt/mmc/m1plus-off'
POLL, IDLE, FAST, LIT_MS, FADE, PAUSE, GONE, LEVEL = (DEFS[k] for k in ('TL_POLL_MS', 'TL_IDLE_MS', 'TL_FAST_MS', 'TL_LIT_MS', 'TL_FADE_MS', 'TL_PAUSE_MS', 'TL_GONE', 'TL_LEVEL'))
REFERENCE, BREATHE, HEARTBEAT, LIGHTHOUSE, CANDLE, OCEAN = range(6)
STATE, LED, FOLLOW, LIT = pod.DATA['ATMOSPHERE_RGB_STATE'][0], pod.DATA['LED_MODE'][0], pod.DATA['LED_FOLLOW'][0], pod.DATA['BACKLIGHT_STATUS'][0]
EXT, PMU, USBSTATE, USBFLAG = (pod.DATA[k][0] for k in ('POWER_EXT', 'PMUCHARGE_STATUS', 'POWER_USBSTATE', 'POWER_FLAG'))
PASS = 10   # the main loop's pass in these runs, ms (finer than the lit pace, TL_LIT_MS)
RED = LEVEL << 16


class LM(Machine):
    """The player: its status (1 stopped, 2 playing, 3 paused) and its information record (mclGetInfo: bit/s, Hz, the codec's name at 0x10, bits at 0x30)."""
    def __init__(self):
        super().__init__()
        self.status, self.info = 2, dict(rate=44100, fmt='FLAC', bits=16)
        self.clock = 100000
        self.timer = None   # our timer as the loop holds it: [period, due]
        self.setword(pod.DATA['G_VOLUME'][0], 75)  # default-on volume brightness: full reference output
        for n in ('mclGetPlayStatus', 'mclGetInfo'): self.handlers[pod.FUNCTIONS[n][2]] = n

    def _hook(self, u, address, size, _):
        name = self.handlers.get(address)
        if name not in ('mclGetPlayStatus', 'mclGetInfo', 'reset_atmosphereled_rgb'): return super()._hook(u, address, size, _)
        ret = self.status
        if name == 'mclGetInfo':
            i = self.info
            u.mem_write(u.reg_read(UC_MIPS_REG_A0), struct.pack('<iiii32si', 900000, i['rate'], 0, 0, i['fmt'].encode(), i['bits'])); ret = 1
        self.calls.append((name,))
        u.reg_write(UC_MIPS_REG_V0, ret); u.reg_write(UC_MIPS_REG_PC, u.reg_read(UC_MIPS_REG_RA))

    def byte(self, a): return self.u.mem_read(a, 1)[0]


def machine(saved=b'1\n', rate=44100, bits=16, fmt='FLAC', name='1.flac', status=2):
    """A track that plays, the screen lit, Follow Screen off, on battery; saved: the setting file (None: missing)."""
    m = LM()
    if saved is not None: m.fs[FILE] = saved
    m.fs[LAMP] = b''
    m.status, m.info = status, dict(rate=rate, fmt=fmt, bits=bits)
    m.play([m.record(name=name, path='/mnt/mmc/a/' + name)], 0)
    for a in (EXT, PMU, USBSTATE): m.setword(a, 0)
    m.u.mem_write(USBFLAG, b'\0'); m.u.mem_write(FOLLOW, b'\0'); m.u.mem_write(LED, b'\0'); m.u.mem_write(LIT, b'\1'); m.u.mem_write(STATE, bytes(4))
    return m


def run(m, ms):
    """The main loop for ms: the hook on every pass, our timer when it is due (at the period it was added with; RET_REPEAT keeps it). Returns the lamp writes as (red, green, blue);
    m.log is every call the payload made, m.periods the periods of the timers it added."""
    out, m.log, m.periods = [], [], []

    def took():
        m.log += m.calls
        for c in m.calls:
            if c[0] == 'timer_add':
                m.timer = [c[2], m.clock + c[2]]; m.periods.append(c[2])
            if c[0] == 'write' and c[1] == LAMP:
                v = int(c[2]); out.append((v >> 16, v >> 8 & 255, v & 255))

    for _ in range(ms // PASS):
        m.clock += PASS
        m.hook_ret = m.call(PSYMS['tl_play_status'], count=400000); took()
        if m.timer and m.clock >= m.timer[1]:
            held = m.timer; m.timer = None
            r = m.call(PSYMS['tl_tick'], count=400000); took()
            if r == O['RET_REPEAT']: held[1] += held[0]; m.timer = held
    return out


def lamp(m):
    """Stock's state as (red, green, blue): it is stored red, blue, green."""
    r, b, g, _ = m.u.mem_read(STATE, 4)
    return (r, g, b)


# Follow Accent's colours as set by eye on the device (patch/tracklamp.c tl_accent_led), each channel 0 .. 100, by accent name
ACCENT_LED = {'neutral': (100, 100, 55), 'red': (100, 0, 0), 'orange': (100, 18, 0), 'green': (4, 100, 15), 'teal': (7, 77, 100), 'purple': (59, 12, 100),
              'champagne': (100, 69, 25), 'blue': (7, 35, 100), 'pink': (100, 13, 29), 'yellow': (100, 100, 0), 'mint': (12, 100, 53)}


def follow(name):
    """Follow Accent's lamp levels for an accent (its tl_accent_led row at full brightness)."""
    return tuple((LEVEL * v * 100 + 5000) // 10000 for v in ACCENT_LED[name])


def names(m): return [c[0] for c in m.log]


def smooth(writes):
    """No channel moves more than one level from one write to the next."""
    return all(abs(a - b) <= 1 for p, q in zip(writes, writes[1:]) for a, b in zip(p, q))


def hook_tests(ctx):
    """Opt in: nothing but a compare with the setting off; with it on the hook starts one timer and the timer does the work."""
    expect = ctx.expect
    expect(MANIFEST['hook_format_lamp'] == {'addr': pod.FORMAT_LAMP_SITE, 'target': PSYMS['tl_play_status']} and pod.FORMAT_LAMP_SITE == 0x4cec70, 'the hook is on_wm_idle_status\'s mclGetPlayStatus call')
    m = machine()
    m.call(PSYMS['tl_vu_begin'], count=400000)
    def vu_level(level):
        bits = struct.unpack('<Q', struct.pack('<d', level))[0]
        m.u.reg_write(UC_MIPS_REG_F12, bits)
        m.u.reg_write(UC_MIPS_REG_F14, bits)
        m.call(PSYMS['tl_vu_levels'], count=400000)
    m.fail.add(('open', LAMP))
    vu_level(0.5)
    m.fail.clear()
    vu_level(0.5)
    expect(any(c[0] == 'write' and c[1] == LAMP for c in m.calls), 'VU retries a failed lamp write even when its level remains unchanged')
    m.setword(EXT, 1); m.setword(PMU, 1)
    vu_level(0.0)
    m.clock += DEFS['TL_VU_CHARGE_FALLBACK_MS'] + 1
    m.fail.add(('open', LAMP))
    vu_level(0.0)
    m.fail.clear()
    vu_level(0.0)
    expect(lamp(m) == (LEVEL, 0, 0), 'VU retries a failed charging-red fallback while the signal remains quiet')
    m = machine()
    m.fs[DEFS['TL_OPTIONS']] = b'01\n'  # old format: volume brightness off, reminders on
    expect(m.call(PSYMS['tl_vu_enabled'], count=400000) == 1, 'legacy options default the new VU light switch on')
    expect(m.call(PSYMS['tl_vu_enabled_set'], a0=0, count=400000) == 0 and m.fs[DEFS['TL_OPTIONS']] == b'010\n',
           'disabling VU preserves the two legacy preferences')
    m.call(PSYMS['tl_vu_begin'], count=400000)
    bits = struct.unpack('<Q', struct.pack('<d', 0.5))[0]
    m.u.reg_write(UC_MIPS_REG_F12, bits); m.u.reg_write(UC_MIPS_REG_F14, bits)
    m.call(PSYMS['tl_vu_levels'], count=400000)
    expect(not any(c[0] == 'write' and c[1] == LAMP for c in m.calls), 'VU light disabled: the page does not write the lamp')
    saved_options = m.fs[DEFS['TL_OPTIONS']]
    m = machine(); m.fs[DEFS['TL_OPTIONS']] = saved_options
    expect(m.call(PSYMS['tl_vu_enabled'], count=400000) == 0 and m.call(PSYMS['tl_reminders'], count=400000) == 1 and m.call(PSYMS['tl_volume_brightness'], count=400000) == 0,
           'VU choice and existing preferences persist after restart')
    # Each selectable VU style persists and reacts without changing the LED mode; a retired one is refused and a saved one reads as its twin.
    styles = [s for s in range(DEFS['TL_VU_STYLES']) if s not in pod_pages.VU_LIGHT_RETIRED]
    expect(DEFS['TL_VU_STYLES'] == len(pod_pages.VU_LIGHT_STYLES) == 20 and DEFS['TL_VU_PEAK_LAMP'] == 19 and pod_pages.VU_LIGHT_STYLES[19] == 'Peak Lamp'
           and sorted(pod_pages.VU_LIGHT_ORDER) == styles, 'twenty VU styles by number, Peak Lamp the newest; the picker offers all but the three retired')
    for old, twin in pod_pages.VU_LIGHT_RETIRED.items():
        v = machine(); v.fs[DEFS['TL_VU_STYLE_FILE']] = f'{old}\n'.encode()
        expect(v.call(PSYMS['tl_vu_style'], count=400000) == twin and v.call(PSYMS['tl_vu_style_set'], a0=old, count=4000000) == 0xffffffff and v.fs[DEFS['TL_VU_STYLE_FILE']] == f'{old}\n'.encode(),
               f'retired VU style {old}: a saved one reads as {twin}, choosing it is refused, the file is left alone')
    for style in styles:
        v = machine()
        expect(v.call(PSYMS['tl_vu_style_set'], a0=style, count=4000000) == style
               and v.fs[DEFS['TL_VU_STYLE_FILE']] == f'{style}\n'.encode(), f'VU style {style} saves atomically')
        restored = machine(); restored.fs[DEFS['TL_VU_STYLE_FILE']] = v.fs[DEFS['TL_VU_STYLE_FILE']]
        expect(restored.call(PSYMS['tl_vu_style'], count=400000) == style, f'VU style {style} survives restart')
        restored.call(PSYMS['tl_vu_begin'], count=400000)
        def signal(value):
            bits = struct.unpack('<Q', struct.pack('<d', value))[0]
            restored.u.reg_write(UC_MIPS_REG_F12, bits); restored.u.reg_write(UC_MIPS_REG_F14, bits)
            restored.call(PSYMS['tl_vu_levels'], count=400000)
        def hit(): restored.call(PSYMS['tl_vu_hit'], count=400000)   # a beat in the stream (patch/vupage.c vp_beat)
        restored.clock += 50; signal(0.05)
        restored.clock += 50; hit(); signal(0.9)
        if style == 16:
            for _ in range(20):
                restored.clock += 50; signal(0.9)
        peak = lamp(restored)
        expect(all(0 <= x <= LEVEL for x in peak) and any(peak), f'VU style {style} responds within lamp limits: {peak}')
        if style == 3:
            restored.clock += 50; signal(0.0); mid = lamp(restored)
            restored.clock += 150; signal(0.0); end = lamp(restored)
            expect(mid[0] > end[0] and end == (0, 0, 2), 'percussive flash decays to the blue baseline through silence')
            restored.clock += 50; signal(0.05); restored.clock += 50; signal(0.9)
            expect(lamp(restored) == (0, 0, 2), 'percussive: the needle jumping is no beat; only tl_vu_hit flashes')
        if style == 4:
            expect(peak == (17, 17, 0), f'peak flash reacts yellow: {peak}')
            restored.clock += 150; signal(0.0); melt = lamp(restored)
            restored.clock += 100; signal(0.0)
            expect(5 < melt[0] < 17 and 0 < melt[1] < 17 and lamp(restored) == (5, 0, 8), f'peak flash melts back to purple after its 100 ms hold, not at once ({melt})')
            restored.clock += 50; signal(0.05); restored.clock += 50; signal(0.9)
            expect(lamp(restored) == (5, 0, 8), 'peak flash: the needle jumping is no beat')
            restored.clock += 200; hit(); signal(0.9)
            expect(lamp(restored) == (17, 17, 0), 'peak flash: a beat at a steady level flashes')
        if style == 6:
            restored.clock += 50; signal(0.0)
            expect(lamp(restored)[0] > 0, 'Afterglow fades rather than going dark at once')
            for _ in range(8):
                restored.clock += 250; signal(0.0)
            expect(lamp(restored) == (0, 0, 0), 'Afterglow eventually reaches darkness')
        if style == DEFS['TL_VU_PEAK_LAMP']:
            def peak(level): restored.call(PSYMS['tl_vu_peak'], a0=level, count=400000)
            looks = []
            for lit in (255, 128, 0):
                peak(lit); restored.clock += 50; signal(0.9); looks.append(lamp(restored))
            peak(0); restored.clock += 50; signal(0.0); looks.append(lamp(restored))
            expect(looks == [(16, 0, 0), (9, 1, 1), (3, 3, 3), (0, 0, 0)], f'Peak Lamp: red with the PEAK lamp, fading with it, a dim white glow on the needle between peaks ({looks})')
            restored.call(PSYMS['tl_vu_end'], count=400000); peak(255); restored.call(PSYMS['tl_vu_begin'], count=400000); restored.clock += 50; signal(0.9)
            expect(lamp(restored) == (3, 3, 3), 'tl_vu_peak while the VU Light is not running is ignored, and tl_vu_begin starts it out')
        if style >= 6:
            restored.setword(EXT, 1); restored.setword(PMU, 1)
            restored.clock += 50; signal(0.0)
            restored.clock += DEFS['TL_VU_CHARGE_FALLBACK_MS'] + 1; signal(0.0)
            expect(lamp(restored) == (LEVEL, 0, 0), f'VU style {style}: charging red returns during silence')
    invalid = machine()
    expect(invalid.call(PSYMS['tl_vu_style_set'], a0=20, count=4000000) == 0xffffffff, 'out of range VU style is refused')
    pins = {a: w for a, w, _ in pod.FORMAT_LAMP_PINS}
    expect(pins[0x4cec70] == 0x0320f809 and pins[0x4cec74] == 0 and all(a in pins for a in (0x4d0290, 0x4d02a4, 0x4e7038, 0x4e705c, 0x4e7068, 0x4e706c)),
           'pinned: the call and its delay slot, stock\'s lamp timer (the state and its pending byte), and reset_atmosphereled_rgb\'s charging rule')
    for saved in (None, b'0\n', b'16\n', b'x\n', b''):
        m = machine(saved=saved)
        for st in (1, 2, 3):
            m.status = st
            w = run(m, PASS)
            expect(m.hook_ret == st and not w and 'timer_add' not in names(m), f'the file {saved}, status {st}: stock\'s answer, no timer, no lamp write')
        w = run(m, 2000)
        expect(not w and set(names(m)) == {'mclGetPlayStatus'} and names(m).count('mclGetPlayStatus') == 2000 // PASS and lamp(m) == (0, 0, 0),
               f'the file {saved}: after the first read a pass is stock\'s call alone (no file, no kill switch test, no timer) ({set(names(m))})')
    m = machine()
    run(m, PASS)
    expect(m.hook_ret == 2 and m.periods == [POLL] and not any(n in names(m) for n in ('access', 'mclGetInfo', 'write')), 'on: the first pass adds the timer (the poll\'s pace) and does nothing else')
    w = run(m, 2000)
    expect(w == [(11, 2, 4)] and 'timer_add' not in names(m) and names(m).count('access') == 2000 // POLL == names(m).count('mclGetInfo'),
           f'then the timer asks every {POLL} ms (the kill switch, the track) and the lamp is written once: 44.1 kHz ({w})')
    m = machine(); m.timer_fail = True
    w = run(m, 3 * PASS)
    expect(not w and names(m).count('timer_add') == 3, 'no timer to be had: the hook tries again on the next pass, the lamp is stock\'s')
    m.timer_fail = False
    expect(run(m, 2 * POLL) == [(11, 2, 4)], 'and the lamp follows once there is one')


def colour_tests(ctx):
    """Reference: the rate's colour, steady. The ten bands, DSD as its DoP carrier's rate, USB DAC mode."""
    expect = ctx.expect
    import palette
    m = machine(saved=None)
    m.fs[DEFS['TL_CUSTOM']] = b'2\n'
    m.fs['/mnt/data/m1plus/appearance-accent'] = b'4\n'
    want = follow('teal')
    expect(run(m, 1000) == [want], f'Follow Accent shows the accent\'s lamp colour, set by eye ({want})')
    for index, name in enumerate(palette.ACCENTS):
        m = machine(saved=None)
        m.fs[DEFS['TL_CUSTOM']] = b'2\n'
        m.fs['/mnt/data/m1plus/appearance-accent'] = f'{index}\n'.encode()
        shown = palette.ACCENTS[pod_pages.ACCENT_RETIRED.get(index, index)]
        want = follow(shown)
        expect(run(m, 1000) == [want], f'Follow Accent shows {name}{"" if shown == name else f" (retired: as {shown})"} ({want})')
    expect((follow('neutral'), follow('red'), follow('orange'), follow('yellow')) == ((17, 17, 9), (17, 0, 0), (17, 3, 0), (17, 17, 0)),
           'Neutral is white (blue turned down: it is the lamp\'s strongest), Red pure red, Orange a deep orange, Yellow the volume reminder\'s (full red and green)')
    m = machine(saved=None, status=0)
    m.fs[DEFS['TL_CUSTOM']] = b'1\n'
    run(m, 1000)
    m.u.mem_write(LIT, b'\0')
    run(m, 3000)
    expect(m.periods and m.periods[-1] == IDLE, f'Red with the screen dark and nothing playing: the timer slows to the idle pace ({m.periods})')
    m.u.mem_write(LIT, b'\1')
    run(m, 1000)
    expect(m.periods and m.periods[-1] == POLL, f'the screen coming on brings the steady colour back to the poll pace ({m.periods})')
    bands = ((8000, (11, 2, 4)), (44100, (11, 2, 4)), (44101, (9, 2, 7)), (48000, (9, 2, 7)), (88200, (5, 2, 10)), (96000, (2, 3, 12)), (176400, (2, 6, 9)), (192000, (2, 9, 7)),
             (352800, (2, 11, 4)), (384000, (3, 13, 2)), (705600, (2, 14, 2)), (768000, (2, 14, 2)), (1411199, (2, 14, 2)), (1411200, (0, 17, 0)))
    for rate, want in bands:
        m = machine(rate=rate)
        w = run(m, 1000)
        expect(w == [want] and lamp(m) == want and m.byte(STATE + 3) == 0 and m.fs[LAMP] == f'{want[0] << 16 | want[1] << 8 | want[2]}\n'.encode(),
               f'{rate} Hz: {want}, one write of the decimal number, stock\'s state the same with no pending byte ({w})')
    for what, kw, want in (('DSD64 (1 bit)', dict(rate=2822400, bits=1, fmt='DSD', name='1.dsf'), (2, 6, 9)), ('DSD128', dict(rate=5644800, bits=1, fmt='DSD', name='1.dff'), (2, 11, 4)),
                           ('DSD256', dict(rate=11289600, bits=1, fmt='DSD', name='1.dsf'), (2, 14, 2)), ('DSD512', dict(rate=22579200, bits=1, fmt='DSD', name='1.dsf'), (0, 17, 0)),
                           ('a .dsf file whose record has no bit depth', dict(rate=2822400, bits=0, fmt='', name='1.DSF'), (2, 6, 9)),
                           ('the codec label DSD128', dict(rate=5644800, bits=0, fmt='DSD128', name='stream'), (2, 11, 4)),
                           ('a FLAC named dsd.flac', dict(rate=96000, bits=24, fmt='FLAC', name='dsd.flac'), (2, 3, 12))):
        m = machine(**kw)
        w = run(m, 1000)
        expect(w == [want], f'{what}: {want} ({w})')
    # the next track: another colour on the next poll, written once
    m = machine(rate=44100); run(m, 1000)
    m.info['rate'] = 192000
    w = run(m, 1000)
    expect(w == [(2, 9, 7)], f'the track changes to 192 kHz: one write ({w})')
    # nothing to show
    m = machine(rate=0)
    expect(not run(m, 1000) and lamp(m) == (0, 0, 0), 'the player has no rate yet: no write')
    m = machine(); m.play_pos = -1
    expect(not run(m, 1000), 'no track in the queue: no write')
    # USB DAC mode: the host's rate from the gadget driver, no queue record
    for text, want in ((b'96000\n', (2, 3, 12)), (b'44100\n', (11, 2, 4)), (b'2822400\n', (2, 6, 9)), (b'384000\n', (3, 13, 2))):
        m = machine(status=1); m.play_pos = -1
        m.setword(USBSTATE, 2); m.u.mem_write(USBFLAG, b'\1'); m.fs[UAC] = text
        w = run(m, 1000)
        expect(w == [want] and 'mclGetInfo' not in names(m), f'USB DAC mode, the host sends {text}: {want} ({w})')
    m = machine(status=1); m.setword(USBSTATE, 2); m.u.mem_write(USBFLAG, b'\1'); m.fs[UAC] = b'48000\n'
    run(m, 1000); m.fs[UAC] = b'0\n'
    w = run(m, 2000)
    expect(w == [(0, 0, 0)], f'the host stops sending (rate 0): the lamp is let go ({w})')
    m = machine(status=1); m.setword(USBSTATE, 2); m.u.mem_write(USBFLAG, b'\1')
    expect(not run(m, 1000), 'no rate file: no write')
    # the lamp file
    m = machine(); m.fail.add(('open', LAMP))
    w = run(m, 1000)
    expect(not w and lamp(m) == (0, 0, 0), 'the lamp file cannot be opened: stock\'s state is left alone')
    m.fail.clear()
    expect(run(m, POLL) == [(11, 2, 4)], 'and the colour is written on the next tick that can')
    m = machine(); run(m, 1000)
    m.u.mem_write(STATE, bytes([LEVEL, 0, 0, 0]))   # stock lit its red (power was plugged in) and its timer applied it
    w = run(m, POLL)
    expect(w == [(11, 2, 4)] and lamp(m) == (11, 2, 4), 'stock changed the lamp under a playing track: ours is written again on the next tick')


def theme_tests(ctx):
    """The moving themes: the timer runs TL_LIT_MS apart while the screen is lit (TL_FAST_MS while dark) and every frame's levels are in range; the gentle ones never skip a level;
    a fade's dim end is eye-shaped (tl_eye)."""
    expect = ctx.expect
    expect(LIT_MS == 20 and FAST == 50 and POLL == 250 and LEVEL == 17, 'the paces: 20 ms while a theme moves on a lit screen, 50 ms in the dark, 250 ms otherwise; 17 is the brightest level')

    def play(theme, ms, **kw):
        m = machine(saved=f'{theme + 1}\n'.encode(), **kw)
        return m, run(m, ms)

    m, w = play(BREATHE, 8500)
    expect(m.periods == [POLL, LIT_MS] and names(m).count('access') in range(8500 // POLL - 2, 8500 // POLL + 1), f'Gentle Breathe: the timer turns to {LIT_MS} ms (50 frames a second); the player is still asked every {POLL} ms ({m.periods})')
    expect(max(w) == (11, 2, 4) and min(w) == (3, 0, 1) and smooth(w) and len(w) > 30, f'two 4 s breaths between 15 % (eye-shaped: 26 %) and the full colour of 44.1 kHz in Reference\'s palette (one palette for every rate theme), a level at a time ({min(w)} .. {max(w)}, {len(w)} writes)')
    reds = [p[0] for i, p in enumerate(w) if i == 0 or p[0] != w[i - 1][0]]   # (a write that moved only another channel is no turn)
    turns = sum(1 for a, b, c in zip(reds, reds[1:], reds[2:]) if (b - a) * (c - b) < 0)
    expect(turns in (3, 4), f'it rises and falls twice in 8 s ({turns} turns)')
    m, w = play(BREATHE, 4500, rate=192000)
    expect(max(w, key=sum) == (2, 9, 7), f'192 kHz as Reference shows it ({max(w, key=sum)})')
    m, w = play(HEARTBEAT, 3400)
    full, dark = (11, 2, 4), (0, 0, 0)
    expect(m.periods == [POLL, LIT_MS] and w.count(full) == 2 and dark in w and all(sum(p) <= sum(full) for p in w), f'Heartbeat: two beats in 3.2 s reach the full colour, dark between them ({w.count(full)} full)')
    soft = max(sum(p) for i, p in enumerate(w) if 0 < i < len(w) - 1 and sum(w[i - 1]) < sum(p) > sum(w[i + 1]) and p != full)
    expect(sum(full) * 5 // 10 <= soft <= sum(full) * 8 // 10, f'and a softer second beat ({soft} of {sum(full)})')
    m, w = play(LIGHTHOUSE, 6500)
    expect(m.periods == [POLL, LIT_MS] and max(w, key=sum) == (11, 2, 4) and (0, 0, 0) in w and len(w) > 12, f'Lighthouse: one 6 s turn reaches Reference\'s colour and goes dark ({max(w, key=sum)})')
    m, w = play(CANDLE, 6000, rate=192000)
    expect(m.periods == [POLL, LIT_MS] and all(b == 0 and 9 <= r <= 17 and 1 <= g <= 9 and g < r for r, g, b in w) and len(set(w)) > 3 and smooth(w), f'Candle: red over a little green, never blue, flickering a level at a time ({sorted(set(w))})')
    m2, w2 = play(CANDLE, 6000, rate=44100)
    m3 = machine(saved=f'{BREATHE + 1}\n'.encode()); m3.u.mem_write(LIT, b'\0'); w3 = run(m3, 8500)
    expect(m3.periods == [POLL, FAST] and min(w3) == (3, 0, 1) and smooth(w3), f'the screen dark (Follow Screen off): the same breath at {FAST} ms, 20 frames a second ({m3.periods})')
    expect(w2 == w, 'its colours are its own: the rate does not change them')
    for old, twin in pod_pages.RGB_RETIRED.items():
        _, a = play(old, 6000, rate=192000); _, b = play(twin, 6000, rate=192000)
        expect(a == b and a, f'retired {pod_pages.RGB_THEMES[old]}: a saved one plays as {pod_pages.RGB_THEMES[twin]}')
    for name in ('TL_SAWTOOTH', 'TL_GLITCH', 'TL_PENDULUM'):
        m, values = play(DEFS[name], 12000)
        expect(values and len(set(values)) >= (2 if name == 'TL_GLITCH' else 4) and all(0 <= c <= LEVEL for rgb in values for c in rgb),
               f'{name}: animated output stays within hardware channel limits')
        _, other = play(DEFS[name], 12000, rate=192000)
        expect(values == other, f'{name}: independent of sample rate')
    _, saw = play(DEFS['TL_SAWTOOTH'], 4500)
    expect((0, 0, 0) in saw, 'Sawtooth reaches black between ramps')
    _, glitch = play(DEFS['TL_GLITCH'], 12000)
    expect((17, 17, 17) in glitch and any(r != g for r, g, b in glitch), 'Glitch alternates its neon background with white flashes')
    m, w = play(DEFS['TL_FOREST'], 124000)
    expect(w and max(max(abs(a[i] - b[i]) for i in range(3)) for a, b in zip(w, w[1:])) <= 1,
           'Forest changes continuously across both long cycle boundaries')
    # lifelike motion (docs/modules/display.md "Themes"): Candle is timed, not counted in frames; Ember Fade loops without a snap; Pendulum loses height
    _, lit_c = play(CANDLE, 6000)
    dark_m = machine(saved=f'{CANDLE + 1}\n'.encode()); dark_m.u.mem_write(LIT, b'\0'); dark_c = run(dark_m, 6000)
    span = lambda w: (min(r for r, _, _ in w), max(r for r, _, _ in w))
    expect(lit_c and dark_c and abs(len(lit_c) - len(dark_c)) <= len(dark_c) // 2 and abs(span(lit_c)[0] - span(dark_c)[0]) <= 2,
           f'Candle flickers at the same speed at 50 and 20 frames a second ({len(lit_c)} and {len(dark_c)} writes, reds {span(lit_c)} and {span(dark_c)})')
    expect(all(g <= r * 46 // 100 + 1 for r, g, _ in lit_c), 'and is redder as it dims (green follows the flame)')
    _, ember = play(DEFS['TL_EMBER'], 116000)
    expect(ember and max(max(abs(a[i] - b[i]) for i in range(3)) for a, b in zip(ember, ember[1:])) <= 1,
           'Ember Fade fades from violet back to white-hot instead of snapping at the end of its loop')
    _, pend = play(DEFS['TL_PENDULUM'], 10800)
    tops = [sum(p) for i, p in enumerate(pend) if 0 < i < len(pend) - 1 and sum(pend[i - 1]) < sum(p) >= sum(pend[i + 1])]
    expect(len(tops) >= 4 and tops[0] > tops[-1], f'Pendulum: each swing a little lower ({tops})')
    m = machine(saved=b'9\n'); run(m, 1000)
    # The device reports no duration: simulate time already spent on the first track.
    m.setword(PSYMS['tl'] + 96, 600000)
    run(m, 500); before = lamp(m)
    m.play([m.record(name='2.flac', path='/mnt/mmc/a/2.flac')], 0)
    run(m, 500)
    expect(lamp(m) != before and m.word(PSYMS['tl'] + 96) < 2000,
           'Focus restarts its fallback clock when a different track starts without a duration')
    m, w = play(OCEAN, 12500)
    expect(m.periods == [POLL, LIT_MS] and smooth(w) and {(17, 0, 0), (0, 17, 0), (0, 0, 17)} <= set(w) and all(sum(p) in (16, 17, 18) for p in w), f'Wave: 12 s around the wheel through red, green and blue at full brightness, a level at a time ({len(w)} writes)')
    # the screen goes dark without Follow Screen: the theme goes on (the lamp is what is left to see)
    m, w = play(BREATHE, 1000)
    m.u.mem_write(LIT, b'\0')
    expect(len(run(m, 2000)) > 5, 'a dark screen without Follow Screen: the theme goes on')
    # a new theme from the page: the next frame is the new theme's
    m, w = play(REFERENCE, 1000)
    expect(w == [(11, 2, 4)] and m.periods == [POLL], f'Reference: steady, at the poll\'s pace ({m.periods})')
    expect(m.call(PSYMS['tl_theme_set'], a0=OCEAN, count=4000000) == 0 and m.fs[FILE] == b'6\n', 'Wave is chosen')
    added = [c[2] for c in m.calls if c[0] == 'timer_add']
    first = lamp(m)
    m.timer = [added[-1], m.clock + added[-1]] if added else None
    w = run(m, 1000)
    expect(added == [LIT_MS] and first[0] >= 15 and first[2] == 0 and smooth([first] + w) and len(w) >= 3, f'the choice draws it from its start at once and the timer turns fast ({first}, {w[:2]}, {added})')
    m.call(PSYMS['tl_theme_set'], a0=REFERENCE, count=4000000)
    added = [c[2] for c in m.calls if c[0] == 'timer_add']
    m.timer = [added[-1], m.clock + added[-1]] if added else None
    w = run(m, 1000)
    expect(lamp(m) == (11, 2, 4) and w == [] and added == [POLL], f'back to Reference: the rate\'s colour at once, the slow pace ({w}, {added})')


def pause_tests(ctx):
    """A pause fades to a fifth and then lets the lamp go; a stop lets it go after a second; the kill switch, Follow Screen and the radio at once. Let go, the lamp is stock's."""
    expect = ctx.expect
    m = machine(); m.fs[DEFS['TL_OPTIONS']] = b'110\n'; m.u.mem_write(FOLLOW, b'\1')
    run(m, 1000); m.setword(pod.DATA['G_VOLUME'][0], 80); run(m, POLL)
    m.u.mem_write(LIT, b'\0'); w = run(m, 2 * POLL)
    expect(lamp(m) == (0, 0, 0) and not any(r and g for r, g, _ in w),
           'Follow Screen immediately ends a pending high-volume reminder when the screen goes dark')
    m = machine(); run(m, 1000)
    m.status = 3
    w = run(m, POLL + FADE + 100)
    expect(w[-1] == (3, 1, 1) and smooth(w) and len(w) >= 8 and LIT_MS in m.periods, f'a pause: down to a fifth of the colour (eye-shaped: 31 %) in {FADE} ms, a level at a time, the timer fast for it ({w})')
    w = run(m, 1000)
    expect(not w and m.timer[0] == POLL, f'then it holds, at the slow pace ({w}, {m.timer})')
    w = run(m, PAUSE)
    expect(w == [(0, 0, 0)] and lamp(m) == (0, 0, 0), f'{PAUSE} ms after the pause the lamp is let go ({w})')
    w = run(m, 5000)
    expect(not w and m.timer[0] == IDLE and names(m).count('access') <= 5000 // IDLE + 1, f'and stays so while paused, the player asked every {IDLE} ms ({m.timer})')
    m.status = 2
    expect(run(m, 2 * POLL) == [(11, 2, 4)], 'play again: the colour is back')
    m.status = 3; run(m, POLL + 200); m.status = 2
    w = run(m, 2 * POLL)
    expect(w[-1] == (11, 2, 4), 'play during the fade: the full colour again')
    # a moving theme stands still while paused
    m = machine(saved=b'6\n'); run(m, 3000)
    m.status = 3; run(m, POLL + FADE + 100)
    expect(not run(m, 1000), 'Wave paused: the wheel stands still')
    # stop: the gap between two tracks does not blink
    m = machine(); run(m, 1000)
    m.status = 1
    expect(not run(m, (GONE - 1) * POLL - PASS), f'the player stops: the colour stays for {GONE - 1} polls (the gap between two tracks)')
    m.status = 2
    expect(not run(m, 1000), 'the next track of the same rate: nothing was written at all')
    m.status = 1
    w = run(m, (GONE + 1) * POLL)
    expect(w == [(0, 0, 0)], f'stopped for {GONE} polls: the lamp is let go ({w})')
    # let go: what stock shows with its mode Off (reset_atmosphereled_rgb's rule), and no config is saved
    for ext, pmu, want, what in ((1, 1, (LEVEL, 0, 0), 'charging: stock\'s red'), (1, 0, (LEVEL, 0, 0), 'external power, the status not Full: red'), (1, 2, (0, 0, 0), 'full: dark'), (0, 1, (0, 0, 0), 'on battery: dark')):
        m = machine(); m.setword(EXT, ext); m.setword(PMU, pmu); run(m, 1000)
        m.status = 1
        w = run(m, (GONE + 1) * POLL)
        expect(w == [want] and lamp(m) == want and not any(n in names(m) for n in ('write_int_config', 'reset_atmosphereled_rgb')), f'{what} ({w}); nothing is saved to the config')
    # a release whose write fails stays owed until one succeeds
    m = machine(); run(m, 1000)
    m.status = 1; m.fail.add(('open', LAMP))
    w = run(m, (GONE + 1) * POLL + 1000)
    expect(not w and lamp(m) == (11, 2, 4), f'stopped, the lamp file cannot be opened: nothing written ({w})')
    m.fail.clear()
    w = run(m, 2 * POLL)
    expect(w == [(0, 0, 0)] and lamp(m) == (0, 0, 0), f'it can be opened again: the lamp is let go within two polls ({w})')
    expect(not run(m, 2000), 'once')
    m = machine(); run(m, 1000)
    m.fail.add(('open', LAMP))
    r = m.call(PSYMS['tl_led_set'], a0=0, count=4000000)
    w = run(m, 1000)
    expect(r == 0 and m.fs[FILE] == b'0\n' and not w and m.timer, f'LED Light Off while the lamp file cannot be opened: saved, the timer lives on ({w})')
    m.fail.clear()
    w = run(m, 2 * POLL)
    expect(w == [(0, 0, 0)] and m.timer is None, f'it can be opened again: the lamp is let go and the timer ends ({w}, {m.timer})')
    expect(not run(m, 2000) and m.timer is None and not m.periods, 'and no timer starts again')
    m = machine(saved=b'6\n'); run(m, 1000)   # Wave: the timer is at the fast pace
    m.fail.add(('open', LAMP))
    m.call(PSYMS['tl_led_set'], a0=0, count=4000000)
    run(m, 1000)
    run(m, 5000)
    tries = sum(1 for c in m.log if c[0] == 'open' and c[1] == LAMP)
    expect(m.timer and m.timer[0] == POLL and tries <= 5000 // POLL + 1, f'Off from a moving theme, the lamp file cannot be opened: the release is tried at the slow pace ({tries} opens in 5 s, {m.timer})')
    m.fail.clear()
    w = run(m, 2 * POLL)
    expect(w == [(0, 0, 0)] and m.timer is None, f'and the lamp is let go once it can ({w})')
    m = machine(saved=b'6\n'); run(m, 1000)
    m.fail.add(('open', LAMP)); m.timer_fail = True
    m.call(PSYMS['tl_led_set'], a0=0, count=4000000)
    run(m, 1000)
    m.timer_fail = False; m.fail.clear()
    w = run(m, 3 * POLL)
    expect(w == [(0, 0, 0)] and m.timer is None, f'the slow timer could not be added either: the hook starts one, the lamp is let go ({w}, {m.timer})')
    m = machine(); run(m, 1000)
    m.fail.add(('open', LAMP))
    r = m.call(PSYMS['tl_led_set'], a0=2, count=4000000)
    m.fail.clear()
    w = run(m, 1000)
    expect(r == 0 and not w and m.timer is None, f'Green while the lamp file cannot be opened: the lamp is stock\'s, nothing of ours is written later ({w})')
    # the kill switch, Follow Screen with a dark screen, the radio: at the next poll
    def kill(m): m.present.add(KILL)
    def unkill(m): m.present.discard(KILL)
    def dark(m): m.u.mem_write(FOLLOW, b'\1'); m.u.mem_write(LIT, b'\0')
    def lit(m): m.u.mem_write(LIT, b'\1')
    def radio(m): m.setword(PSYMS['rd'], 2)   # (rd.state = RD_PLAYING)
    def noradio(m): m.setword(PSYMS['rd'], 0)
    for what, on, off in (('the kill switch', kill, unkill), ('Follow Screen and a dark screen', dark, lit), ('the radio plays', radio, noradio)):
        for theme in (REFERENCE, OCEAN):
            m = machine(saved=f'{theme + 1}\n'.encode()); run(m, 1000)
            on(m)
            w = run(m, POLL)
            expect(w[-1:] == [(0, 0, 0)] and lamp(m) == (0, 0, 0), f'{what}, theme {theme}: the lamp is let go at the next poll ({w[-1:]})')
            expect(not run(m, 2000) and m.periods in ([], [IDLE]), 'no write while it lasts, the timer at the idle pace')
            off(m)
            w = run(m, 2 * POLL if on is dark else IDLE + POLL)   # (the screen coming on asks at once; the others wait for the idle tick)
            expect(w and w[0] != (0, 0, 0), f'it ends: the theme is back ({w[:1]})')
    m = machine(); m.u.mem_write(FOLLOW, b'\1')
    expect(run(m, 1000) == [(11, 2, 4)], 'Follow Screen with the screen lit: the colour shows')


def setting_tests(ctx):
    """The saved setting, LED Light's fourth mode and the Theme picker."""
    expect = ctx.expect
    display = sibling('display')
    P = pod_pages
    T = P.RGB_THEME_PAGE
    expect(DEFS['TL_THEMES'] == len(P.RGB_THEMES) == 15 and P.RGB_THEMES == ('Reference', 'Gentle Breathe', 'Heartbeat', 'Lighthouse', 'Candle', 'Ocean Wave', 'Forest', 'Nebula', 'Focus', 'Ember Fade', 'Tube Glow', 'Sawtooth', 'Polyrhythm', 'Glitch', 'Pendulum')
           and [DEFS[k] for k in ('TL_REFERENCE', 'TL_BREATHE', 'TL_HEARTBEAT', 'TL_LIGHTHOUSE', 'TL_CANDLE', 'TL_OCEAN', 'TL_FOREST', 'TL_NEBULA', 'TL_FOCUS', 'TL_EMBER', 'TL_TUBE', 'TL_SAWTOOTH', 'TL_POLYRHYTHM', 'TL_GLITCH', 'TL_PENDULUM')] == list(range(15)), 'ten themes numbered from Reference (the default)')
    expect([(r.label, r.action, r.arg) for r in T.rows] == [(n, P.ACT_RGBTHEME, i) for i, n in list(enumerate(P.RGB_THEMES))[4:] + list(enumerate(P.RGB_THEMES))[:4] if i not in P.RGB_RETIRED] and all(P.row_kind(r) == 'theme' for r in T.rows) and P.ACT_RGBTHEME == 140
           and (T.key, T.title) == ('m1plus_rgbtheme', 'Theme') and P.PAGES[P.RGB_THEME_PAGE_INDEX] is T, 'the Theme picker groups ambient and sample-rate themes, with a two-line row each')
    lay = [x.label if isinstance(x, P.Row) else (type(x).__name__, x.text) for x in T.layout]
    expect(lay == [('Hdr', 'Ambient'), 'Candle', 'Ocean Wave', 'Forest', 'Nebula', 'Focus', 'Ember Fade', 'Sawtooth', 'Glitch', 'Pendulum', ('Hdr', 'Sample Rate'), 'Reference', 'Gentle Breathe', 'Heartbeat', 'Lighthouse'],
           f'two headed cards: nine ambient themes (Tube Glow and Polyrhythm retired), then four sample-rate themes ({lay})')
    led = [x.label if isinstance(x, P.Row) else x.text if isinstance(x, P.Note) else x for x in P.LED_PAGE.layout]
    expect(led == ['Off', 'Red', 'Green', 'Blue', 'Follow Accent', 'Follow Cover', 'Dynamic', P.GAP, 'Follow Screen', 'The light is off while the screen is off', 'Volume Brightness', 'Lighting Reminders', 'Full brightness from volume 75; reminders flash at volume 75 and low battery.', 'VU Light', 'VU Light Style', 'Lights to the music while the VU page is open; reminders wait.'], f'LED Light: stock and private modes, then the outer-page switches and notes ({led})')
    expect(all(not isinstance(x, P.Row) or P.row_kind(x) != 'switch' for x in T.layout), 'the Theme page remains a simple picker')
    expect(FILE == '/mnt/data/m1plus/led-dynamic' and 'led-dynamic' in P.SETTING_FILES, 'the Dynamic selection file is listed on Settings Files')
    import pod_i18n
    for loc in pod_i18n.LOCALES:
        expect(all(pod_i18n.TEXT[k][loc] for k in P.RGB_THEMES + ('Dynamic', 'Theme', 'Sample Rate', 'Ambient', 'The light is off while the screen is off') + tuple(n for i, n in enumerate(P.RGB_NOTES) if i not in P.RGB_RETIRED)), f'the page texts have a translation in {loc}')
    # the saved character
    for saved, led, theme in ((None, 0, 0), (b'0\n', 0, 0), (b'1\n', 6, 0), (b'1', 6, 0), (b'4\n', 6, 3), (b'6\n', 6, 5), (b'10\n', 6, 9), (b'11\n', 6, 4), (b'12\n', 6, 11), (b'13\n', 6, 11), (b'15\n', 6, 14), (b'16\n', 0, 0), (b'x\n', 0, 0)):
        m = machine(saved=saved)
        expect((m.call(PSYMS['tl_led'], count=400000), m.call(PSYMS['tl_theme'], count=400000)) == (led, theme), f'the file {saved}: LED Light {led}, theme {theme}')
    for stock, want in ((1, 2), (2, 3)):
        m = machine(saved=b'0\n'); m.u.mem_write(LED, bytes([stock]))
        expect(m.call(PSYMS['tl_led'], count=400000) == want, f'off: LED Light maps stock mode {stock} to its picker row {want}')
    # LED Light
    def dm(saved, led=0):
        m = machine(saved=saved); m.u.mem_write(LED, bytes([led]))
        return m

    def led_set(m, mode):
        r = m.call(PSYMS['tl_led_set'], a0=mode & 0xffffffff, count=4000000)
        return r, [c[:4] for c in m.calls if c[0] in ('write_int_config', 'reset_atmosphereled_rgb')]

    m = dm(None, led=2)
    r, saves = led_set(m, 6)
    expect(r == 0 and m.fs[FILE] == b'1\n' and FILE + '.tmp' not in m.fs and m.byte(LED) == 0 and saves[0] == ('write_int_config', 0, 'SYSSET', 'ATMOSPHERELEDMODE') and saves[1][0] == 'reset_atmosphereled_rgb',
           f'Dynamic from Blue: the file is 1 (Reference), stock\'s mode goes Off the way stock\'s page sets it ({saves})')
    expect(lamp(m) == (11, 2, 4) and run(m, 2 * POLL) == [], 'and the lamp shows the rate at once, not on the next poll')

    # the 1 s preview: a theme chosen with nothing playing shows on the lamp (as 44.1 kHz), then the lamp is stock's again
    def timers(m):   # the timer the call added (tl_preview), as run() keeps one
        for c in m.calls:
            if c[0] == 'timer_add': m.timer = [c[2], m.clock + c[2]]
    m = machine(saved=None, status=0); m.u.mem_write(LED, b'\2')
    r, _ = led_set(m, 6); timers(m)
    expect(r == 0 and lamp(m) == (11, 2, 4), f'Dynamic with nothing playing: Reference\'s 44.1 kHz colour at once ({lamp(m)})')
    w = run(m, 700)
    expect(lamp(m) == (11, 2, 4) and w == [], 'it holds for the preview')
    w = run(m, 800)
    expect(lamp(m) == (0, 0, 0) and w == [(0, 0, 0)], f'then the lamp is stock\'s again, dark on battery ({w})')
    m = machine(saved=b'1\n', status=0)
    run(m, 1000)
    r = m.call(PSYMS['tl_theme_set'], a0=4, count=4000000); timers(m)
    first, pace = lamp(m), m.timer and m.timer[0]
    w = run(m, 800)
    expect(r == 0 and first != (0, 0, 0) and len(w) >= 3 and pace == LIT_MS, f'a theme chosen with nothing playing: Candle flickers on the lamp at the fast pace ({first}, {len(w)} writes, {pace})')
    w = run(m, 700)
    expect(lamp(m) == (0, 0, 0) and w and w[-1] == (0, 0, 0), 'and ends after 1 s')
    m = machine(saved=b'1\n')
    run(m, 1000)
    m.call(PSYMS['tl_theme_set'], a0=1, count=4000000); timers(m)
    w = run(m, 3000)
    expect(lamp(m) != (0, 0, 0) and (0, 0, 0) not in w, 'with a track playing the theme simply stays')
    m = dm(b'5\n')
    r, saves = led_set(m, 6)
    expect(r == 0 and m.fs[FILE] == b'5\n' and not saves and not any(c[0] == 'open' and c[1] == FILE + '.tmp' for c in m.calls), 'Dynamic while on: the theme stays, nothing written')
    m = dm(None); m.fail.add(('open', FILE + '.tmp'))
    r, saves = led_set(m, 6)
    expect(r == 0xffffffff and FILE not in m.fs and not saves and m.call(PSYMS['tl_led'], count=400000) == 0, 'the file cannot be written: refused, nothing changed')
    for mode in (0, 2, 3):
        m = dm(b'3\n'); m.setword(EXT, 1); m.setword(PMU, 1)
        run(m, 1000)
        r, saves = led_set(m, mode)
        rel = [c[2] for c in m.calls if c[0] == 'write' and c[1] == LAMP]
        stock = 0 if mode == 0 else mode - 1
        want = [] if mode == 0 else [('write_int_config', stock, 'SYSSET', 'ATMOSPHERELEDMODE')]
        expect(r == 0 and m.fs[FILE] == b'0\n' and rel == [f'{RED}\n'.encode()] and saves[:1] == want and m.byte(LED) == stock, f'mode {mode} from Dynamic: the file is 0, the lamp is let go at once, then stock\'s own change ({saves})')
        w = run(m, 1000)
        expect(not w and m.timer is None and names(m)[-3:] == ['mclGetPlayStatus'] * 3, 'the timer ends on its next tick: the hook is a compare again')
    for bad in (-1, 7, 9):
        m = dm(b'2\n')
        r, saves = led_set(m, bad)
        expect(r == 0xffffffff and m.fs[FILE] == b'2\n' and not saves, f'mode {bad}: refused')
    # the theme
    m = machine(saved=b'1\n')
    for theme in (5, 0, 3):
        r = m.call(PSYMS['tl_theme_set'], a0=theme, count=4000000)
        expect(r == 0 and m.fs[FILE] == f'{theme + 1}\n'.encode() and m.call(PSYMS['tl_theme'], count=400000) == theme, f'theme {theme}: saved as {theme + 1}')
    m.call(PSYMS['tl_theme_set'], a0=3, count=4000000)
    expect(not any(c[0] == 'open' for c in m.calls), 'the chosen theme again: nothing written')
    for bad in (-1, 15, 16, DEFS['TL_TUBE'], DEFS['TL_POLYRHYTHM']):
        expect(m.call(PSYMS['tl_theme_set'], a0=bad & 0xffffffff, count=4000000) == 0xffffffff and m.fs[FILE] == b'4\n', f'theme {bad}: refused')
    # the pickers on the device: LED Light's Dynamic row saves and shows the Theme row, which opens the theme page; a theme row moves the check
    def page(index, nrows, saved):
        m = machine(saved=saved)
        m.widgets = {n: 0x30000000 + 0x100 * i for i, n in enumerate(['btn_return', 'btn_backtoplayer', 'pod_note0_t'] + [f'{k}{i}' for k in ('pod_row', 'pod_check', 'pod_label', 'pod_value') for i in range(nrows)])}
        row = m.alloc(12)
        m.setword(row, m.cstr('pod_row0')); m.setword(row + 4, P.ACT_PAGE); m.setword(row + 8, index)
        m.call(PSYMS['on_row'], a0=row, count=6000000)
        return m

    def checks(m, n):
        out = []
        for i in range(n):
            v = [c[2] for c in m.calls if c[0] == 'widget_set_visible' and c[1] == m.widgets[f'pod_check{i}']]
            out.append(v[-1] if v else None)
        return out

    def row_state(m, i):
        vis = [c[2] for c in m.calls if c[0] == 'widget_set_visible' and c[1] == m.widgets[f'pod_row{i}']]
        sens = [c[2] for c in m.calls if c[0] == 'widget_set_sensitive' and c[1] == m.widgets[f'pod_row{i}']]
        return (vis[-1] if vis else None, sens[-1] if sens else None)

    def note(m):
        t = [c[2] for c in m.calls if c[0] == 'widget_set_tr_text' and c[1] == m.widgets['pod_note0_t']]
        return t[-1] if t else None

    def theme_value(m):
        t = [c[2] for c in m.calls if c[0] == 'widget_set_tr_text' and c[1] == m.widgets['pod_value5']]
        return t[-1] if t else None

    m = page(P.LED_PAGE_INDEX, len(P.LED_PAGE.rows), b'0\n')
    expect(checks(m, 7) == [1, 0, 0, 0, 0, 0, 0], 'the LED Light picker with the setting off: Off is checked')
    rows = [r.action for r in P.LED_PAGE.rows]
    vb, rm = rows.index(P.ACT_RGBVOLUME), rows.index(P.ACT_RGBREMINDERS)
    expect(row_state(m, vb)[1] == 0 and row_state(m, rm)[1] == 0 and row_state(m, rows.index(P.ACT_RGBVU))[1] is None,
           'with Off, Volume Brightness and Lighting Reminders are dimmed and take no tap (they act only on Red, Follow Accent, Follow Cover and Dynamic); VU Light stays')
    m.click('pod_row1')
    live = (row_state(m, vb)[1], row_state(m, rm)[1], checks(m, 7))
    expect(live == (1, 1, [0, 1, 0, 0, 0, 0, 0]) and m.call(PSYMS['tl_led'], count=400000) == 1, f'Red: both are live again, Red has the check ({live})')
    m.click('pod_row5')
    live = (row_state(m, vb)[1], row_state(m, rm)[1], checks(m, 7))
    expect(m.fs[DEFS['TL_CUSTOM']] == b'3\n' and live == (1, 1, [0, 0, 0, 0, 0, 1, 0]) and m.call(PSYMS['tl_led'], count=400000) == 5, f'Follow Cover: saved as 3, both stay live, it has the check ({live})')
    m.click('pod_row6')
    expect(m.fs[FILE] == b'1\n' and ('window_open', T.key) in m.calls, 'a tap on Dynamic enables Reference and opens the Theme page directly')
    m = page(P.RGB_THEME_PAGE_INDEX, len(T.rows), b'1\n')
    expect(checks(m, len(T.rows)) == [0] * 9 + [1, 0, 0, 0], 'Reference has its check in the Sample Rate group')
    m.click('pod_row0')
    expect(m.fs[FILE] == b'5\n' and checks(m, len(T.rows))[0] == 1, 'Candle saves as theme five and moves the check')
    m = page(P.RGB_THEME_PAGE_INDEX, len(T.rows), b'10\n')
    expect(checks(m, len(T.rows))[5] == 1, 'Ember Fade, the tenth theme, persists and is checked')
    m = page(P.RGB_THEME_PAGE_INDEX, len(T.rows), b'11\n')
    expect(checks(m, len(T.rows)) == [1] + [0] * 12, 'a saved Tube Glow: Candle has the check')
    expect(display is not None, 'Display\'s own tests cover Off, Green and Blue')


def cover_led(rgb):
    """Follow Cover's lamp levels for a cover whose average colour is rgb (patch/tracklamp.c tl_cover_led of m1_tone, at full brightness): the tone back to full
    brightness with TL_COVER_SAT % of the saturation, into the lamp's light (about x^2.3), blue turned down as it nears white."""
    tone = tone_word(rgb)
    c = [tone & 255, tone >> 8 & 255, tone >> 16 & 255]; v = max(c)
    curve = (0, 1, 2, 6, 12, 20, 31, 44, 60, 78, 100)
    lin = lambda x: 100 if x >= 100 else curve[x // 10] + (curve[x // 10 + 1] - curve[x // 10]) * (x % 10) // 10
    f = []
    for ch in c:
        d = (v - ch) * O['NP_SAT_DEN'] * DEFS['TL_COVER_SAT'] // (v * O['NP_SAT_NUM']) if v else 0
        f.append(lin(0 if d >= 100 else 100 - d))
    wb = DEFS['TL_WHITE_BLUE']
    f[2] = f[2] * (wb + (100 - wb) * (100 - min(f[0], f[1])) // 100) // 100
    return tuple((LEVEL * x * 100 + 5000) // 10000 for x in f)


def cover_tests(ctx):
    """Follow Cover: the playing album's tone (the tone cache, else its cached cover reduced to one pixel, once per album) as a lamp colour; the accent's while there is
    none; a soft move to the next cover's colour."""
    expect = ctx.expect
    COVER = DEFS['TL_CUSTOM']

    def cm(album='Album', artist='Artist', status=2):
        m = machine(saved=None, status=status)
        m.fs[COVER] = b'3\n'
        m.fs['/mnt/data/m1plus/appearance-accent'] = b'4\n'   # Teal: the colour while there is no cover
        m.play([m.record(album=album, artist=artist, name='1.flac', path='/mnt/mmc/a/1.flac')], 0)
        m.top_main = m.window
        return m

    def tone_in(m, rgb, artist='Artist', album='Album'):
        m.call(PSYMS['m1_tone_put'], a0=album_key(artist, album), a1=tone_word(rgb), count=200000)

    def art(m, rgb, artist='Artist', album='Album'):
        f = art_file(album_key(artist, album))
        m.present.add(f); m.files[f] = 4096; m.images['file://' + f] = (2, 2, bytes(rgb + (255,)) * 4); m.load_image = 0
        return f

    expect((cover_led((200, 30, 30)), cover_led((120, 120, 120)), cover_led((230, 120, 20)), cover_led((30, 160, 60)), cover_led((40, 90, 200)), cover_led((0, 0, 0))) ==
           ((17, 0, 0), (17, 17, 9), (17, 2, 0), (0, 17, 1), (0, 2, 17), (17, 17, 9)),
           'the model: a red cover is red, a grey one white (blue down), an orange one a deep orange, green green, blue blue, a black one white')
    for rgb in ((200, 30, 30), (120, 120, 120), (230, 120, 20), (30, 160, 60), (40, 90, 200), (150, 60, 170)):
        m = cm(); tone_in(m, rgb)
        w = run(m, 1000)
        expect(w == [cover_led(rgb)], f'a known tone {rgb}: the lamp shows {cover_led(rgb)} at once, written once ({w})')
    m = cm(); art(m, (40, 90, 200))
    w = run(m, 1000)
    loads = [c for c in m.log if c[0] == 'widget_load_image']
    expect(w == [cover_led((40, 90, 200))] and len(loads) == 1, f'no tone yet: the album\'s cached cover is reduced to one pixel, once ({w}, {len(loads)} loads)')
    expect(m.call(PSYMS['m1_tone_get'], a0=album_key('Artist', 'Album'), a1=m.alloc(4), count=200000) == 1, 'and its tone is kept in the tone cache for Now Playing and the album page')
    m = cm()
    w = run(m, 2000)
    loads = [c for c in m.log if c[0] == 'widget_load_image']
    expect(w == [follow('teal')] and not loads, f'no tone and no cached cover: the accent\'s colour, and no decode is tried without a file ({w})')
    tone_in(m, (200, 30, 30))
    w = run(m, 2000)
    expect(w and w[-1] == cover_led((200, 30, 30)) and len(w) > 2 and smooth(w), f'Now Playing finds the tone later: the lamp moves softly to it ({w})')
    m = cm(album='')
    w = run(m, 1000)
    expect(w == [follow('teal')], f'a track without an album tag: the accent\'s colour ({w})')
    # the next track: a soft move over TL_COVER_FADE_MS at the fast pace, then the idle pace again
    m = cm(); tone_in(m, (200, 30, 30)); tone_in(m, (40, 90, 200), album='Blue')
    run(m, 1000)
    m.play([m.record(album='Blue', artist='Artist', name='2.flac', path='/mnt/mmc/a/2.flac')], 0)
    w = run(m, 300)
    expect(w and w[0] != cover_led((40, 90, 200)) and smooth(w) and LIT_MS in m.periods, f'the next album: the colour moves, one level at a time, at the fast pace ({w}, {m.periods})')
    w2 = run(m, DEFS['TL_COVER_FADE_MS'] + 500)
    expect((w + w2)[-1] == cover_led((40, 90, 200)) and smooth(w + w2) and m.periods and m.periods[-1] == POLL, f'and arrives in {DEFS["TL_COVER_FADE_MS"]} ms, then the poll pace ({w2[-3:]}, {m.periods})')
    w = run(m, 2000)
    expect(not w, 'a steady colour: no more writes')
    # paused or stopped: the colour stays, as Follow Accent's does
    m = cm(status=3); tone_in(m, (30, 160, 60))
    expect(run(m, 3500) == [cover_led((30, 160, 60))], 'paused: the cover\'s colour stays on')
    # the kill switch, Follow Screen and the radio let the lamp go as with Follow Accent
    m = cm(); tone_in(m, (200, 30, 30)); run(m, 1000)
    m.fs[KILL] = b''
    expect(run(m, 1000) == [(0, 0, 0)], 'the kill switch: the lamp is stock\'s again')
    m = cm(); tone_in(m, (200, 30, 30)); run(m, 1000)
    m.u.mem_write(FOLLOW, b'\1'); m.u.mem_write(LIT, b'\0')
    w = run(m, 1000)
    expect(w == [(0, 0, 0)], f'Follow Screen with the screen dark: dark ({w})')
    m.u.mem_write(LIT, b'\1')
    w = run(m, 1000)
    expect(w == [cover_led((200, 30, 30))], f'the screen on again: the colour at once, no fade from dark ({w})')


def vu_share_tests(ctx):
    """VU Light shares the lamp with the rest of LED Light: Follow Screen darkens it with the screen, the kill switch gives the lamp back to stock,
    the Lighting Reminders blink over it, and its dark pace is fast for a flashing style or a blink (tl_vu_fast, also Signal Path's)."""
    expect = ctx.expect

    def level(m, v):
        bits = struct.unpack('<Q', struct.pack('<d', v))[0]
        m.u.reg_write(UC_MIPS_REG_F12, bits); m.u.reg_write(UC_MIPS_REG_F14, bits)
        m.call(PSYMS['tl_vu_levels'], count=400000)

    def vu(follow=0, options=b'111\n'):
        m = machine(); m.fs[DEFS['TL_OPTIONS']] = options; m.u.mem_write(FOLLOW, bytes([follow]))
        m.call(PSYMS['tl_vu_begin'], count=400000); m.clock += 50; level(m, 0.9)
        return m

    m = vu(follow=1); lit = lamp(m)
    expect(lit != (0, 0, 0) and m.call(PSYMS['tl_vu_dark'], count=400000) == 0, f'Follow Screen on: VU Light draws while lit and holds nothing in the dark ({lit})')
    m.u.mem_write(LIT, b'\0'); m.clock += 50; level(m, 0.9)
    expect(lamp(m) == (0, 0, 0), f'the screen goes dark: the lamp goes dark with it, as for every other LED choice ({lamp(m)})')
    m.u.mem_write(LIT, b'\1'); m.clock += 50; level(m, 0.9)
    expect(lamp(m) == lit, 'lit again: the style draws at once')
    m = vu(follow=1); m.u.mem_write(LIT, b'\0'); m.call(PSYMS['tl_play_status'], count=400000)
    expect(lamp(m) == (0, 0, 0), 'no level arrives in the dark (the page stopped its tick): the hook darkens the lamp')
    m = vu(follow=1); m.setword(EXT, 1); m.setword(PMU, 1); m.u.mem_write(LIT, b'\0'); m.clock += 50; level(m, 0.9)
    expect(lamp(m) == (LEVEL, 0, 0), 'dark while charging: stock\'s charging red')
    expect(vu(follow=0).call(PSYMS['tl_vu_dark'], count=400000) == 1, 'Follow Screen off: VU Light keeps the lamp in the dark (tl_vu_dark)')

    m = machine(); m.fs[KILL] = b''; m.call(PSYMS['tl_vu_begin'], count=400000); m.calls = []; level(m, 0.9)
    expect(not any(c[0] == 'write' and c[1] == LAMP for c in m.calls), 'the kill switch: VU Light does not start, the lamp stays stock\'s')
    m = vu(); m.fs[KILL] = b''; m.clock += POLL; level(m, 0.9); m.calls = []; m.clock += 50; level(m, 0.2)
    expect(not any(c[0] == 'write' and c[1] == LAMP for c in m.calls), 'the kill switch made while it runs: VU Light gives the lamp back within a poll')

    m = vu(); m.setword(pod.DATA['G_VOLUME'][0], 70); m.clock += POLL; level(m, 0.9)
    m.setword(pod.DATA['G_VOLUME'][0], 80); m.clock += POLL; level(m, 0.9)
    expect(lamp(m) == (LEVEL, LEVEL, 0) and m.call(PSYMS['tl_vu_fast'], count=400000) == DEFS['TL_VU_FAST_MS'],
           f'the volume passes 75 on the VU page: the high-volume reminder blinks there, at the fast pace ({lamp(m)})')
    m.clock += 1000; level(m, 0.9)
    expect(lamp(m) == lit, 'after the blink the style draws again')

    for style, fast in ((0, 0), (3, DEFS['TL_VU_FAST_MS']), (DEFS['TL_VU_PEAK_LAMP'], DEFS['TL_VU_FAST_MS'])):
        v = machine(); v.fs[DEFS['TL_VU_STYLE_FILE']] = f'{style}\n'.encode()
        expect(v.call(PSYMS['tl_vu_fast'], count=400000) == fast, f'style {style}: dark pace {fast or "slow"} (the VU page and Signal Path both ask tl_vu_fast)')


SECTIONS = [hook_tests, colour_tests, cover_tests, theme_tests, pause_tests, setting_tests, vu_share_tests]
