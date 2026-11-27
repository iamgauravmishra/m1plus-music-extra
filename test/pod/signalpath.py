"""Signal Path page: read-only status, entry and timer lifecycle."""
import os, struct
from harness import *  # noqa: F401,F403
import awtk_ui


class SM(Machine):
    def __init__(self):
        super().__init__()
        self.play_status = 2
        self.light = 1
        self.borrowed = False
        self.np = 0x10001234
        self.cur = self.record(path='/mnt/mmc/a.flac', title='Track', artist='Artist')
        self.play([self.cur], 0)
        for n in ('sp_view', 'sp_rail', 'sp_glow', 'sp_dot', 'sp_track', 'sp_artist', 'sp_source', 'sp_format', 'sp_processing', 'sp_output', 'sp_status', 'sp_card0', 'sp_card1', 'sp_card2', 'sp_card3', 'sp_badge0', 'sp_badge1', 'sp_badge2', 'sp_badge3'):
            self.widget(n)
        for n in ('np_window', 'm1_screen_lit', 'mb_art_cover', 'mb_art_settle', 'mclGetInfo', 'vu_lamp_open', 'vu_lamp_tick', 'vu_lamp_close'):
            self.handlers[PSYMS[n] if n in PSYMS else pod.FUNCTIONS[n][2]] = n

    def _hook(self, u, address, size, _):
        name = self.handlers.get(address)
        a0 = u.reg_read(UC_MIPS_REG_A0)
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
            self.u.mem_write(a0, struct.pack('<iiii32si', 900000, 96000, 1, 200, b'FLAC', 24)); ret = 1
        else: return super()._hook(u, address, size, _)
        u.reg_write(UC_MIPS_REG_V0, ret)
        u.reg_write(UC_MIPS_REG_PC, u.reg_read(UC_MIPS_REG_RA))


def page_tests(ctx):
    expect = ctx.expect
    path = os.path.join(WORK, 'rootfs/release/assets/default/raw/ui/m1plus_signalpath.bin')
    root = awtk_ui.parse(open(path, 'rb').read())
    expect(root.get('fullscreen') == 'true' and all(root.find(n) for n in ('sp_view', 'sp_dot', 'sp_glow', 'sp_rail', 'sp_track', 'sp_artist', 'sp_source', 'sp_format', 'sp_processing', 'sp_output', 'sp_status')), 'the Signal Path asset has all page widgets')
    m = SM(); r = m.call(PSYMS['signalpath_open'], count=4000000)
    expect(r == 0 and ('window_open', 'm1plus_signalpath') in m.calls, 'a playing page opens Signal Path')
    expect(any(c[0] == 'widget_set_text_utf8' and c[2] == 'Unknown' for c in m.calls), 'a new track does not show the previous track format')
    initial = [c[2] for c in m.calls if c[0] == 'widget_set_text_utf8']
    m.clock += 601; m.call(PSYMS['sp_refresh'], count=4000000)
    texts = [c[2] for c in m.calls if c[0] == 'widget_set_text_utf8']
    expect('Track' in initial and 'Artist' in initial and 'Local file' in texts and any('96000 Hz' in t and '24-bit' in t for t in texts), f'local metadata appears ({initial}, {texts})')
    m.call(PSYMS['sp_foreground'], a0=m.window, a1=0, count=4000000)
    m.call(PSYMS['sp_background'], a0=m.window, a1=0, count=4000000)
    expect(not m.borrowed, 'a redundant foreground event must not strand the lamp when the page is backgrounded')
    m.call(PSYMS['sp_foreground'], a0=m.window, a1=0, count=4000000)
    remote = m.record(path='http://server/stream', title='Remote')
    m.play([remote], 0); m.call(PSYMS['sp_refresh'], count=4000000)
    texts = [c[2] for c in m.calls if c[0] == 'widget_set_text_utf8']
    expect('Network stream' in texts and 'Unknown' in texts, 'a new network track is identified and cannot retain the previous format')
    m.calls = []; m.call(PSYMS['sp_tick'], a0=0, count=4000000)
    expect(any(c[0] == 'widget_move' for c in m.calls), 'playing advances the dot')
    m.play_status = 3; m.calls = []; m.call(PSYMS['sp_tick'], a0=0, count=4000000)
    expect(not any(c[0] == 'widget_move' for c in m.calls), 'paused playback leaves the dot still')
    m.light = 0; m.calls = []; m.call(PSYMS['sp_tick'], a0=0, count=4000000)
    expect(('timer_modify', 0x777, 250) in m.calls and ('vu_lamp_tick',) in m.calls and not any(c[0] == 'widget_move' for c in m.calls), 'the dark screen keeps only the lamp active without animation')
    m.calls = []; m.call(PSYMS['sp_background'], a0=m.window, a1=0, count=4000000)
    expect(('timer_remove', 0x777) in m.calls and ('vu_lamp_close',) in m.calls, 'background stops the timer and releases the lamp')
    m.calls = []; m.call(PSYMS['sp_foreground'], a0=m.window, a1=0, count=4000000)
    expect(any(c[0] == 'timer_add' for c in m.calls) and ('vu_lamp_open',) in m.calls, 'foreground restarts the timer and lamp')
    m.call(PSYMS['signalpath_on_dark'], count=4000000)
    m.calls = []; m.call(PSYMS['sp_background'], a0=m.window, a1=0, count=4000000)
    m.call(PSYMS['sp_tick'], a0=0, count=4000000)
    expect(m.borrowed and ('vu_lamp_tick',) in m.calls and not any(c[0] == 'widget_move' for c in m.calls), 'locking while Signal Path is visible keeps the lamp alive without painting')
    m.call(PSYMS['signalpath_on_wake'], count=4000000)
    expect(not m.borrowed, 'waking while still covered releases the lamp until the page returns')
    m.call(PSYMS['sp_foreground'], a0=m.window, a1=0, count=4000000)
    down = m.alloc(0x30); up = m.alloc(0x30)
    for e, kind in ((down, O['EVT_POINTER_DOWN']), (up, O['EVT_POINTER_UP'])):
        m.u.mem_write(e, bytes(0x30)); m.setword(e, kind); m.setword(e + O['PE_X'], 20); m.setword(e + O['PE_Y'], 20)
    m.calls = []; m.call(PSYMS['sp_touch'], a0=123, a1=down); m.call(PSYMS['sp_touch'], a0=123, a1=up)
    expect(not any(c[0] == 'window_close' for c in m.calls), 'a stale touch cannot close the current page')
    m.call(PSYMS['sp_touch'], a0=m.window, a1=down); m.call(PSYMS['sp_touch'], a0=m.window, a1=up)
    expect(('window_close', m.window) in m.calls, 'a tap on the back area closes this page')
    m.calls = []; m.call(PSYMS['sp_destroy'], a0=m.window, a1=0, count=4000000)
    expect(m.call(PSYMS['signalpath_open'], count=4000000) == 0, 'destroy permits the page to open again')
    m.np = 0; m.calls = []; m.call(PSYMS['sp_tick'], a0=0, count=4000000)
    expect(('window_close', m.window) in m.calls, 'the page closes when Now Playing is gone')
    m = SM(); m.np = 0
    expect(m.call(PSYMS['signalpath_open'], count=4000000) == 0xffffffff and not any(c[0] == 'window_open' for c in m.calls), 'no Now Playing: opening fails without a window')
    m = SM(); del m.widgets['sp_dot']
    expect(m.call(PSYMS['signalpath_open'], count=4000000) == 0xffffffff and ('window_close', m.window) in m.calls, 'a missing widget closes the incomplete window')
    m = SM(); m.timer_fail = True
    expect(m.call(PSYMS['signalpath_open'], count=4000000) == 0xffffffff and ('window_close', m.window) in m.calls, 'a refused timer closes the window')
    m = SM(); m.call(PSYMS['signalpath_open'], count=4000000)
    m.call(PSYMS['sp_background'], a0=m.window, a1=0, count=4000000)
    m.timer_fail = True; m.call(PSYMS['sp_foreground'], a0=m.window, a1=0, count=4000000)
    expect(not m.borrowed, 'if a foreground timer cannot be created the lamp is released')
    m = SM(); expect(m.call(PSYMS['signalpath_open_idle'], count=4000000) == 0, 'the idle entry opens the page')
    down = m.alloc(0x30); up = m.alloc(0x30)
    for e, kind in ((down, O['EVT_POINTER_DOWN']), (up, O['EVT_POINTER_UP'])):
        m.u.mem_write(e, bytes(0x30)); m.setword(e, kind); m.setword(e + O['PE_X'], 120); m.setword(e + O['PE_Y'], 250)
    m.calls = []; m.call(PSYMS['sp_touch'], a0=m.window, a1=down); m.call(PSYMS['sp_touch'], a0=m.window, a1=up)
    expect(('window_close', m.window) in m.calls, 'a tap anywhere closes the idle-opened page')


SECTIONS = [page_tests]
