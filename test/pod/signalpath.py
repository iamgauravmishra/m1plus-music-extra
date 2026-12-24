"""Signal Path page (patch/signalpath.c, docs/modules/signalpath.md): the layout, the stages and the Bit-Perfect verdict, entry and timer lifecycle."""
import os, struct
from harness import *  # noqa: F401,F403
import awtk_ui

ONE = ('sp_view', 'sp_rail', 'sp_glow', 'sp_dot', 'sp_track', 'sp_artist', 'sp_hero', 'sp_ring', 'sp_hero_icon', 'sp_verdict', 'sp_reason', 'sp_status')
STAGED = tuple(f'{k}{i}' for i in range(4) for k in ('sp_node', 'sp_icon', 'sp_key', 'sp_val', 'sp_sub'))
FLAC_96 = dict(bitrate=4608000, rate=96000, fmt='FLAC', bits=24)


class SM(Machine):
    def __init__(self):
        super().__init__()
        self.play_status = 2
        self.light = 1
        self.borrowed = False
        self.np = 0x10001234
        self.info = dict(FLAC_96)
        self.output = 0           # mclGetOutputWay: 0 the jacks, 1 Bluetooth, 2 USB
        self.flags = dict(eq=0, mono=0, crossfeed=0, rg=0, xfade=0, usbvol=0, dsd=2, gain=1, lineout=0)
        self.cur = self.record(path='/mnt/mmc/a.flac', title='Track', artist='Artist')
        self.play([self.cur], 0)
        for n in ONE + STAGED:
            self.widget(n)
        stock = ('mclGetInfo', 'mclGetOutputWay')
        ours = ('np_window', 'm1_screen_lit', 'mb_art_cover', 'mb_art_settle', 'vu_lamp_open', 'vu_lamp_tick', 'vu_lamp_close', 'stereo_mono', 'stereo_crossfeed',
                'ps_replaygain', 'xfade_on', 'ps_usbvol', 'ps_dsd', 'ps_gain', 'peqout_current', 'sba_rec_track')
        for n in stock: self.handlers[pod.FUNCTIONS[n][2]] = n
        for n in ours: self.handlers[PSYMS[n]] = n
        self.set_eq(0)

    def set_eq(self, on):
        self.flags['eq'] = on
        self.u.mem_write(pod.DATA['EQ_FLAG'][0], bytes([on]))

    def _hook(self, u, address, size, _):
        name = self.handlers.get(address)
        a0 = u.reg_read(UC_MIPS_REG_A0)
        f = self.flags
        if name == 'np_window': ret = self.np
        elif name == 'm1_screen_lit': ret = self.light
        elif name in ('mb_art_cover', 'mb_art_settle'): ret = 0
        elif name in ('vu_lamp_open', 'vu_lamp_tick', 'vu_lamp_close'):
            self.calls.append((name,))
            if name == 'vu_lamp_open':
                ret = int(not self.borrowed); self.borrowed = True
            else:
                if name == 'vu_lamp_close': self.borrowed = False
                ret = 0
        elif name == 'mclGetInfo':
            i = self.info or dict(bitrate=0, rate=0, fmt='', bits=0)
            self.u.mem_write(a0, struct.pack('<iiii32si', i['bitrate'], i['rate'], 1 if self.info else 0, 200, i['fmt'].encode(), i['bits'])); ret = 1
        elif name == 'mclGetOutputWay': ret = self.output
        elif name == 'stereo_mono': ret = f['mono']
        elif name == 'stereo_crossfeed': ret = f['crossfeed']
        elif name == 'ps_replaygain': ret = f['rg']
        elif name == 'xfade_on': ret = f['xfade']
        elif name == 'ps_usbvol': ret = f['usbvol']
        elif name == 'ps_dsd': ret = f['dsd']
        elif name == 'ps_gain': ret = f['gain']
        elif name == 'peqout_current': ret = 1 if f['lineout'] else 0   # patch/peqout.h PO_LINEOUT
        elif name == 'sba_rec_track': ret = self.cstr('')
        else: return super()._hook(u, address, size, _)
        u.reg_write(UC_MIPS_REG_V0, ret & 0xffffffff)
        u.reg_write(UC_MIPS_REG_PC, u.reg_read(UC_MIPS_REG_RA))

    def look(self, ms=601):
        self.clock += ms; self.calls = []
        self.call(PSYMS['sp_refresh'], count=8000000)
        return self

    def text(self, name):
        w = self.widgets[name]
        got = [c[2] for c in self.calls if c[0] == 'widget_set_text_utf8' and c[1] == w]
        return got[-1].encode('latin-1').decode('utf-8') if got else None


def page_tests(ctx):
    expect = ctx.expect
    path = os.path.join(WORK, 'rootfs/release/assets/default/raw/ui/m1plus_signalpath.bin')
    root = awtk_ui.parse(open(path, 'rb').read())
    expect(root.get('fullscreen') == 'true' and all(root.find(n) for n in ONE + STAGED), 'the Signal Path asset has every widget the page looks up')
    m = SM(); r = m.call(PSYMS['signalpath_open'], count=8000000)
    expect(r == 0 and ('window_open', 'm1plus_signalpath') in m.calls, 'a playing page opens Signal Path')
    texts = [c[2] for c in m.calls if c[0] == 'widget_set_text_utf8']
    expect(all(k in texts for k in ('SOURCE', 'DECODE', 'PROCESSING', 'OUTPUT')) and 'Track' in texts and 'Artist' in texts, 'the stage names, the title and the artist')
    expect('Checking' in texts and 'Reading the stream' in texts, 'a new track does not trust the player\'s report of the last one at once')
    expect(all((m.widgets[n], 'opacity') not in m.props for n in ('sp_ring', 'sp_hero_icon', 'sp_verdict', 'sp_reason')), 'the first verdict the page shows is there at once')
    m.look()
    expect(all(m.props.get((m.widgets[n], 'opacity')) == 0 for n in ('sp_ring', 'sp_hero_icon', 'sp_verdict', 'sp_reason')),
           'Checking to Bit-Perfect: the ring, glyph, verdict and reason fade in (m1_card_in)')
    for n in ('sp_ring', 'sp_hero_icon', 'sp_verdict', 'sp_reason'): m.props.pop((m.widgets[n], 'opacity'))
    m.look()
    expect(all((m.widgets[n], 'opacity') not in m.props for n in ('sp_ring', 'sp_hero_icon', 'sp_verdict', 'sp_reason')), 'the same verdict again: no fade')
    expect(m.text('sp_val0') == 'Local file' and m.text('sp_sub0') == 'microSD card', f'Source: a local file ({m.text("sp_val0")})')
    expect(m.text('sp_val1') == 'FLAC · 24-bit · 96 kHz' and m.text('sp_sub1') == 'Lossless', f'Decode: the format, depth and rate ({m.text("sp_val1")})')
    expect(m.text('sp_val2') == 'None' and m.text('sp_sub2') == 'Samples pass untouched', 'Processing: none')
    expect(m.text('sp_val3') == 'Headphones' and 'Gain High' in m.text('sp_sub3'), f'Output: the headphone jack ({m.text("sp_sub3")})')
    expect(m.text('sp_verdict') == 'Bit-Perfect' and m.text('sp_reason') == 'Untouched from file to DAC'
           and ('image_base_set_image', m.widgets['sp_hero_icon'], 'pod_ci_check') in m.calls, 'everything off on the jacks: Bit-Perfect, with the check')

    # every setting that changes the samples turns the verdict, and is named
    for key, label in (('eq', 'EQ'), ('mono', 'Mono'), ('crossfeed', 'Crossfeed'), ('rg', 'ReplayGain'), ('xfade', 'Crossfade')):
        m = SM(); m.call(PSYMS['signalpath_open'], count=8000000)
        if key == 'eq': m.set_eq(1)
        else: m.flags[key] = 1
        m.look()
        expect(m.text('sp_verdict') == 'Not Bit-Perfect' and m.text('sp_val2') == label and m.text('sp_reason') == f'Changed by {label}'
               and ('image_base_set_image', m.widgets['sp_hero_icon'], 'pod_ci_sliders_horizontal') in m.calls, f'{label} on: Not Bit-Perfect, "{m.text("sp_reason")}"')
    m = SM(); m.call(PSYMS['signalpath_open'], count=8000000); m.set_eq(1); m.flags['crossfeed'] = 1; m.look()
    expect(m.text('sp_val2') == 'EQ, Crossfeed' and m.text('sp_sub2') == 'These change the samples', 'two at once are both named')
    # the output
    m = SM(); m.call(PSYMS['signalpath_open'], count=8000000); m.output = 1; m.look()
    expect(m.text('sp_val3') == 'Bluetooth' and m.text('sp_verdict') == 'Not Bit-Perfect' and m.text('sp_reason') == 'Re-encoded by Bluetooth', 'Bluetooth is never Bit-Perfect')
    m.output = 2; m.look()
    expect(m.text('sp_val3') == 'USB Audio' and m.text('sp_verdict') == 'Bit-Perfect' and m.text('sp_reason') == 'Untouched from file to USB DAC', 'a USB DAC at fixed volume is')
    m.flags['usbvol'] = 1; m.look()
    expect(m.text('sp_verdict') == 'Not Bit-Perfect' and 'USB volume' in m.text('sp_val2'), 'USB variable volume scales the samples')
    m = SM(); m.call(PSYMS['signalpath_open'], count=8000000); m.flags['lineout'] = 1; m.look()
    expect(m.text('sp_val3') == 'Line Out' and m.text('sp_verdict') == 'Bit-Perfect', 'Line Out')
    lo_byte = pod.DATA['LINEOUT_FLAG'][0]
    for lv, name in ((b'1', '\u22123 dB'), (b'3', '\u221210 dB')):   # Line Out Level below Full (patch/lineout.c): the DAC lowers the level
        m = SM(); m.fs['/mnt/data/m1plus/playback-lineout-level'] = lv; m.u.mem_write(lo_byte, b'\1'); m.out_way = 0
        m.call(PSYMS['signalpath_open'], count=8000000); m.flags['lineout'] = 1; m.look()
        expect(m.text('sp_verdict') == 'Not Bit-Perfect' and m.text('sp_val2') == 'Line Out ' + name and m.text('sp_sub3') == 'Fixed level, lowered in the DAC',
               f'Line Out Level {name}: Not Bit-Perfect, the level named ({m.text("sp_val2")!r}, {m.text("sp_sub3")!r})')
    m = SM(); m.fs['/mnt/data/m1plus/playback-lineout-level'] = b'0'; m.u.mem_write(lo_byte, b'\1'); m.out_way = 0
    m.call(PSYMS['signalpath_open'], count=8000000); m.flags['lineout'] = 1; m.look()
    expect(m.text('sp_verdict') == 'Bit-Perfect' and m.text('sp_sub3') == 'Fixed level from the DAC', 'Line Out Level Full: as before')
    # formats
    m = SM(); m.call(PSYMS['signalpath_open'], count=8000000)
    m.play([m.record(path='/mnt/mmc/b.mp3', title='Lossy')], 0); m.info = dict(bitrate=320000, rate=44100, fmt='MP3', bits=16); m.look(); m.look()
    expect(m.text('sp_val1') == 'MP3 · 44.1 kHz' and m.text('sp_sub1') == 'Lossy · 320 kbps', f'a lossy file: rate and bit rate ({m.text("sp_val1")}, {m.text("sp_sub1")})')
    m.play([m.record(path='/mnt/mmc/c.dsf', title='DSD')], 0); m.info = dict(bitrate=5644800, rate=2822400, fmt='DSD', bits=1); m.look(); m.look()
    expect(m.text('sp_val1') == 'DSD64 · 2.8 MHz' and m.text('sp_verdict') == 'Bit-Perfect', f'native DSD ({m.text("sp_val1")})')
    m.flags['dsd'] = 0; m.look()
    expect(m.text('sp_val2') == 'DSD to PCM' and m.text('sp_verdict') == 'Not Bit-Perfect', 'DSD converted to PCM (D2P) is named')
    # sources
    m = SM(); m.call(PSYMS['signalpath_open'], count=8000000)
    m.play([m.record(path='http://server/stream', title='Remote')], 0); m.look(); m.look()
    expect(m.text('sp_val0') == 'Network stream' and m.text('sp_sub0') == 'Streamed over Wi-Fi', 'a network track')
    m.play([m.record(path='/mnt/mmc/Subsonic/A/x.flac', title='Dl')], 0); m.look(); m.look()
    expect(m.text('sp_sub0') == 'Downloaded from Navidrome', 'a Navidrome download')
    m = SM(); m.play_pos = -1; m.call(PSYMS['signalpath_open'], count=8000000)
    texts = [c[2] for c in m.calls if c[0] == 'widget_set_text_utf8']
    expect('Waiting' in texts and 'Not Playing' in texts and 'Play a track to trace it' in texts, 'nothing playing: Waiting')


def life_tests(ctx):
    expect = ctx.expect
    m = SM(); m.call(PSYMS['signalpath_open'], count=8000000)
    m.call(PSYMS['sp_foreground'], a0=m.window, a1=0, count=8000000)
    m.call(PSYMS['sp_background'], a0=m.window, a1=0, count=8000000)
    expect(not m.borrowed, 'a redundant foreground event must not strand the lamp when the page is backgrounded')
    m.call(PSYMS['sp_foreground'], a0=m.window, a1=0, count=8000000)
    m.calls = []; m.call(PSYMS['sp_tick'], a0=0, count=8000000)
    expect(any(c[0] == 'widget_move' for c in m.calls), 'playing advances the pulse')
    ys = []
    for _ in range(3 * 30):
        m.calls = []; m.call(PSYMS['sp_tick'], a0=0, count=8000000)
        ys += [c[3] for c in m.calls if c[0] == 'widget_move' and c[1] == m.widgets['sp_dot']]
    d = [b - a for a, b in zip(ys, ys[1:]) if b >= a]   # (the loop's jump back to the top left out)
    rel = [y - 220 for y in ys]   # SP_RAIL_Y
    expect(len(ys) == 90 and min(rel) >= 0 and max(rel) < 180 and {0, 60, 120} <= set(rel), f'one loop is 90 ticks, on the rail, through each stage ({min(rel)}..{max(rel)})')
    expect(min(x for x in d if x > 0) <= 1 and max(d) >= 3, f'eased: slow at the stages, fast between them ({d[:30]})')
    m.play_status = 3; m.calls = []; m.call(PSYMS['sp_tick'], a0=0, count=8000000)
    expect(not any(c[0] == 'widget_move' for c in m.calls), 'paused playback leaves the pulse still')
    m.light = 0; m.calls = []; m.call(PSYMS['sp_tick'], a0=0, count=8000000)
    expect(('timer_modify', 0x777, O['VU_LED_DARK_MS']) in m.calls and ('vu_lamp_tick',) in m.calls and not any(c[0] == 'widget_move' for c in m.calls),
           'the dark screen keeps only the lamp active without animation')
    m.calls = []; m.call(PSYMS['sp_background'], a0=m.window, a1=0, count=8000000)
    expect(('timer_remove', 0x777) in m.calls and ('vu_lamp_close',) in m.calls, 'background stops the timer and releases the lamp')
    m.calls = []; m.call(PSYMS['sp_foreground'], a0=m.window, a1=0, count=8000000)
    expect(any(c[0] == 'timer_add' for c in m.calls) and ('vu_lamp_open',) in m.calls, 'foreground restarts the timer and lamp')
    m.call(PSYMS['signalpath_on_dark'], count=8000000)
    m.calls = []; m.call(PSYMS['sp_background'], a0=m.window, a1=0, count=8000000)
    m.call(PSYMS['sp_tick'], a0=0, count=8000000)
    expect(m.borrowed and ('vu_lamp_tick',) in m.calls and not any(c[0] == 'widget_move' for c in m.calls), 'locking while Signal Path is visible keeps the lamp alive without painting')
    m.call(PSYMS['signalpath_on_wake'], count=8000000)
    expect(not m.borrowed, 'waking while still covered releases the lamp until the page returns')
    m.call(PSYMS['sp_foreground'], a0=m.window, a1=0, count=8000000)
    down = m.alloc(0x30); up = m.alloc(0x30)
    for e, kind in ((down, O['EVT_POINTER_DOWN']), (up, O['EVT_POINTER_UP'])):
        m.u.mem_write(e, bytes(0x30)); m.setword(e, kind); m.setword(e + O['PE_X'], 20); m.setword(e + O['PE_Y'], 20)
    m.calls = []; m.call(PSYMS['sp_touch'], a0=123, a1=down); m.call(PSYMS['sp_touch'], a0=123, a1=up)
    expect(not any(c[0] == 'window_close' for c in m.calls), 'a stale touch cannot close the current page')
    m.call(PSYMS['sp_touch'], a0=m.window, a1=down); m.call(PSYMS['sp_touch'], a0=m.window, a1=up)
    expect(('window_close', m.window) in m.calls, 'a tap on the back area closes this page')
    m.calls = []; m.call(PSYMS['sp_destroy'], a0=m.window, a1=0, count=8000000)
    expect(m.call(PSYMS['signalpath_open'], count=8000000) == 0, 'destroy permits the page to open again')
    m.np = 0; m.calls = []; m.call(PSYMS['sp_tick'], a0=0, count=8000000)
    expect(('window_close', m.window) in m.calls, 'the page closes when Now Playing is gone')
    m = SM(); m.np = 0
    expect(m.call(PSYMS['signalpath_open'], count=8000000) == 0xffffffff and not any(c[0] == 'window_open' for c in m.calls), 'no Now Playing: opening fails without a window')
    m = SM(); del m.widgets['sp_dot']
    expect(m.call(PSYMS['signalpath_open'], count=8000000) == 0xffffffff and ('window_close', m.window) in m.calls, 'a missing widget closes the incomplete window')
    m = SM(); m.timer_fail = True
    expect(m.call(PSYMS['signalpath_open'], count=8000000) == 0xffffffff and ('window_close', m.window) in m.calls, 'a refused timer closes the window')
    m = SM(); m.call(PSYMS['signalpath_open'], count=8000000)
    m.call(PSYMS['sp_background'], a0=m.window, a1=0, count=8000000)
    m.timer_fail = True; m.call(PSYMS['sp_foreground'], a0=m.window, a1=0, count=8000000)
    expect(not m.borrowed, 'if a foreground timer cannot be created the lamp is released')
    m = SM(); expect(m.call(PSYMS['signalpath_open_idle'], count=8000000) == 0, 'the idle entry opens the page')
    down = m.alloc(0x30); up = m.alloc(0x30)
    for e, kind in ((down, O['EVT_POINTER_DOWN']), (up, O['EVT_POINTER_UP'])):
        m.u.mem_write(e, bytes(0x30)); m.setword(e, kind); m.setword(e + O['PE_X'], 120); m.setword(e + O['PE_Y'], 250)
    m.calls = []; m.call(PSYMS['sp_touch'], a0=m.window, a1=down); m.call(PSYMS['sp_touch'], a0=m.window, a1=up)
    expect(('window_close', m.window) in m.calls, 'a tap anywhere closes the idle-opened page')


def language_tests(ctx):
    """The page speaks the device's language: the stage names, every line and the verdict are keys of the translation table (they were English in every language)."""
    expect = ctx.expect
    for loc in ('de_DE', 'zh_CN'):
        R, T = tr_of(loc), lambda k: pod_i18n.TEXT[k][pod_i18n.table_for(loc)]   # (R: as the calls record it; T: the text m.text returns)
        m = SM(); m.set_language(loc); m.call(PSYMS['signalpath_open'], count=8000000)
        texts = [c[2] for c in m.calls if c[0] == 'widget_set_text_utf8']
        expect(all(R(k) in texts for k in ('SOURCE', 'DECODE', 'PROCESSING', 'OUTPUT')) and R('Checking') in texts, f'{loc}: the stage names and the first verdict')
        m.look()
        expect(m.text('sp_val0') == T('Local file') and m.text('sp_sub0') == T('microSD card') and m.text('sp_sub1') == T('Lossless')
               and m.text('sp_val2') == T('None') and m.text('sp_val3') == T('Headphones') and m.text('sp_sub3') == T('Volume set in the DAC · Gain High')
               and m.text('sp_verdict') == T('Bit-Perfect') and m.text('sp_reason') == T('Untouched from file to DAC'), f'{loc}: every stage and the verdict ({m.text("sp_reason")})')
        m = SM(); m.set_language(loc); m.call(PSYMS['signalpath_open'], count=8000000); m.flags['mono'] = 1; m.look()
        want = T('Changed by %s').replace('%s', T('Mono'))
        expect(m.text('sp_val2') == T('Mono') and m.text('sp_reason') == want, f'{loc}: a setting that changes the samples, named in the language ({m.text("sp_reason")})')


SECTIONS = [page_tests, life_tests, language_tests]
