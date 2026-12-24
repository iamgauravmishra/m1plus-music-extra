"""Battery Saver (patch/saver.c, docs/modules/battery.md "Battery Saver"): the switch and its file, the stock words it sets in memory and puts back (Screen Timeout, Follow Screen),
the screen's light, what it slows or holds (the display pages' frames, the Background fill's flag, Keep Screen On), the kill switch, and Auto Turn-On (its level, the looks at the gauge,
what ends it, its message and its picker)."""
import os
from harness import *   # noqa: F401,F403  (test/patch.py initialises the harness before loading a module)
import cdefs
import pod_pages as P

FILE, AUTO = '/mnt/data/m1plus/battery-saver', '/mnt/data/m1plus/battery-saver-auto'
KILL, BAD = '/mnt/mmc/m1plus-off', '/mnt/data/m1plus-off'
GAUGE = cdefs.defines(os.path.join(ROOT, 'patch', 'battery.h'), strings=True)['BP_GAUGE']
LIGHT, FOLLOW, LIGHTNESS = (pod.DATA[k][0] for k in ('LIGHT_MODE', 'LED_FOLLOW', 'LIGHTNESS'))


def setup(saved=None, light=0, follow=0, lightness=80, kill=False):
    m = Machine()
    if saved is not None: m.fs[FILE] = saved
    if kill: m.fs[KILL] = b''
    m.setword(LIGHT, light); m.u.mem_write(FOLLOW, bytes([follow])); m.setword(LIGHTNESS, lightness)
    return m


def words(m): return m.word(LIGHT), m.u.mem_read(FOLLOW, 1)[0]


def lights(m): return [c[1] for c in m.calls if c[0] == 'toolSetBackLight']


def switch_tests(ctx):
    expect = ctx.expect
    expect(P.ACT_SAVER == 277 and P.ACT_SAVER in P.SWITCH_ACTIONS and 'battery-saver' in P.SETTING_FILES, 'ACT 277, a switch row, listed on Settings Files')
    rows = [r.label for r in P.PAGES[P.BATTERY_PAGE_INDEX].rows]
    expect(rows[-2:] == ['Battery Saver', 'Auto Turn-On'], f'the last card of Settings > Battery ({rows})')
    m = setup()
    expect(m.call(PSYMS['saver_setting']) == 0, 'off by default')
    r = m.call(PSYMS['saver_toggle'], count=4000000)
    expect(r == 1 and m.fs.get(FILE) in (b'1', b'1\n'), f'the toggle saves "1" ({r}, {m.fs.get(FILE)})')
    expect(m.call(PSYMS['saver_setting']) == 1 and m.call(PSYMS['saver_on']) == 1 and m.call(PSYMS['saver_hold']) == 1, 'on: the setting, in effect, and the flag the worker reads')
    r = m.call(PSYMS['saver_toggle'], count=4000000)
    expect(r == 0 and m.call(PSYMS['saver_hold']) == 0, 'and off again')
    m = setup(saved=b'1', kill=True)
    expect(m.call(PSYMS['saver_setting']) == 1 and m.call(PSYMS['saver_on']) == 0, 'the kill switch: the file is kept, nothing is in effect')
    m.call(PSYMS['saver_boot'], count=4000000)
    expect(words(m) == (0, 0), 'and the boot sets nothing')


def words_tests(ctx):
    expect = ctx.expect
    for light, want in ((0, 2), (1, 1), (2, 2), (3, 2), (4, 2)):
        m = setup(light=light)
        m.call(PSYMS['saver_toggle'], count=4000000)
        expect(words(m) == (want, 1), f'Screen Timeout {light} becomes {want} (never longer than 30 s), Follow Screen on ({words(m)})')
        expect((('reset_poweroptions_timer', 0, 0, 1) in m.calls) == (want != light), 'the countdown starts again from a changed timeout only')
        m.call(PSYMS['saver_toggle'], count=4000000)
        expect(words(m) == (light, 0), f'off: both as they were ({words(m)})')
    m = setup(light=4)
    m.call(PSYMS['saver_toggle'], count=4000000)
    m.setword(LIGHT, 3); m.u.mem_write(FOLLOW, bytes([0]))   # the user's own choices while on
    m.call(PSYMS['saver_toggle'], count=4000000)
    expect(words(m) == (3, 0), f'a choice made while on is kept ({words(m)})')
    m = setup(saved=b'1', light=4)
    m.call(PSYMS['saver_boot'], count=4000000)
    expect(words(m) == (2, 1), 'on at boot: set again from the config\'s values')


def light_tests(ctx):
    expect = ctx.expect
    m = setup(lightness=80)
    m.call(PSYMS['saver_toggle'], count=4000000)
    expect(lights(m) == [O['SV_LIGHT'] + 1], f'turned on while lit: the light at the cap at once ({lights(m)})')
    m.call(PSYMS['saver_toggle'], count=4000000)
    expect(lights(m) == [81], f'off: the user\'s brightness again ({lights(m)})')
    m = setup(saved=b'1', lightness=80)
    expect(m.call(PSYMS['saver_light'], a0=81) == O['SV_LIGHT'] + 1 and m.call(PSYMS['saver_light'], a0=10) == 10, 'a wake\'s level is capped, a lower one kept')
    m.call(PSYMS['bp_light_on'], a0=81, count=4000000)
    expect(lights(m) == [O['SV_LIGHT'] + 1], f'the screen wakes at the cap ({lights(m)})')
    m = setup(lightness=80)
    expect(m.call(PSYMS['saver_light'], a0=81) == 81, 'off: no cap')
    m = setup(saved=b'1', lightness=80); m.screen(False)
    m.call(PSYMS['saver_toggle'], count=4000000)
    expect(not lights(m), 'a dark screen is left dark')


def pace_tests(ctx):
    expect = ctx.expect
    m = setup(saved=b'1')
    expect([m.call(PSYMS['saver_frame_ms'], a0=ms) for ms in (33, 50, 70, 100, 500)] == [O['SV_FRAME_MS']] * 4 + [500], 'on: lit frames no faster than SV_FRAME_MS, slower ones kept')
    m = setup()
    expect([m.call(PSYMS['saver_frame_ms'], a0=ms) for ms in (33, 50)] == [33, 50], 'off: as they were')
    for saved, want in ((None, True), (b'1', False)):
        m = setup(saved=saved); m.play_status = 2; m.clock = 5000; m.fs['/mnt/data/m1plus/nowplaying-awake'] = b'1'
        m.call(PSYMS['idle_keep_awake'], count=4000000)
        expect((('reset_poweroptions_timer', 0, 0, 1) in m.calls) == want, f'Keep Screen On on and playing: it keeps the screen on with the saver off ({want}), not while on')


def ticks(m, n=1, external=0, pct=-1):
    """n status bar ticks (patch/battery.c bp_capacity's call); the calls of all of them."""
    out = []
    for _ in range(n):
        m.call(PSYMS['saver_auto_tick'], a0=external, a1=pct, count=4000000); out += m.calls
    return out


def low(auto=None, gauge=b'15\n', **kw):
    """A player on battery at 15 %, with a page in front."""
    m = setup(**kw)
    if auto is not None: m.fs[AUTO] = auto
    m.fs[GAUGE] = gauge
    m.top_main = m.top_window = m.icon('m1plus_home_page')
    return m


def is_on(m): return m.call(PSYMS['saver_on'], count=200000) == 1 == m.call(PSYMS['saver_setting']) == m.call(PSYMS['saver_hold'])


def is_off(m): return m.call(PSYMS['saver_on'], count=200000) == 0 == m.call(PSYMS['saver_setting']) == m.call(PSYMS['saver_hold'])


def reads(calls): return [c for c in calls if c[0] == 'open' and c[1] == GAUGE]


def tell(m):
    """The message's timer as a tick left it, run: the messages."""
    fn, ms = m.timers.pop()
    r = m.call(fn, a0=0, count=4000000)
    assert r == O['RET_REMOVE'] and ms == O['SV_TELL_MS'], (r, ms)
    return toasts(m)


def auto_tests(ctx):
    expect, LOOK = ctx.expect, O['SV_LOOK_TICKS']
    # the level
    for saved, want in ((None, 20), (b'0\n', 0), (b'1\n', 10), (b'2', 20), (b'3\n', 30), (b'4\n', 20), (b'x', 20), (b'', 20), (b'20\n', 20)):
        m = setup()
        if saved is not None: m.fs[AUTO] = saved
        expect(m.call(PSYMS['saver_auto'], count=200000) == want, f'saved {saved!r}: the level is {want}')
    # two low looks in a row, SV_LOOK_TICKS apart
    m = low(gauge=b'20\n', light=4)
    first = ticks(m, 2 * LOOK - 1)
    expect(is_off(m) and len(reads(first)) == 1 and not lights(m), f'20 % (the default level): one look is not enough ({len(reads(first))} gauge reads)')
    second = ticks(m)
    expect(is_on(m) and len(reads(second)) == 1 and words(m) == (2, 1) and FILE not in m.fs and AUTO not in m.fs, f'the second low look turns it on, the words set, nothing saved ({words(m)})')
    expect([c[1] for c in second if c[0] == 'toolSetBackLight'] == [O['SV_LIGHT'] + 1] and ('reset_poweroptions_timer', 0, 0, 1) in second, 'lit: the light at the cap and the countdown from the new timeout at once')
    expect(not reads(ticks(m, 3 * LOOK)), 'on: the gauge is not read again')
    for gauge in (b'21\n', b'', b'garbage', b'0\n'):
        m = low(gauge=gauge); ticks(m, 5 * LOOK)
        expect(is_off(m), f'gauge {gauge!r}: off (above the level, or unreadable)')
    m = low()
    for g in (b'15\n', b'50\n', b'15\n'): m.fs[GAUGE] = g; ticks(m, LOOK)
    expect(is_off(m), 'low, high, low: one odd reading turns nothing on')
    ticks(m, LOOK)
    expect(is_on(m), 'and the next low one does')
    m = low(); got = ticks(m, 2 * LOOK, pct=15)
    expect(is_on(m) and not reads(got), 'the gauge bp_capacity has read (Battery Percentage on) is used as it is')
    m = low(auto=b'0\n', gauge=b'1\n'); got = ticks(m, 5 * LOOK)
    expect(is_off(m) and not reads(got), 'Off: never, and the gauge is not read')
    for saved, at, over in ((b'1\n', 10, 11), (b'3\n', 30, 31)):
        m = low(auto=saved, gauge=b'%d\n' % over); ticks(m, 3 * LOOK); a = is_off(m)
        m.fs[GAUGE] = b'%d\n' % at; ticks(m, 2 * LOOK)
        expect(a and is_on(m), f'level {at} %: off at {over} %, on at {at} %')
    # the switch, by hand
    m = low(saved=b'1'); got = ticks(m, 3 * LOOK); ticks(m, 2, external=1)
    expect(is_on(m) and not reads(got) and m.fs[FILE] == b'1', 'on by hand: no look, and external power does not turn it off')
    m = low(light=4); ticks(m, 2 * LOOK)
    r = m.call(PSYMS['saver_toggle'], count=4000000)
    expect(r == 0 and is_off(m) and FILE not in m.fs and words(m) == (4, 0), 'on by itself, the switch turns it off: nothing saved, the words back')
    got = ticks(m, 10 * LOOK)
    expect(is_off(m) and not reads(got), 'and it stays off')
    ticks(m, external=1); ticks(m, 2 * LOOK)
    expect(is_on(m), 'until external power was there: the next low battery turns it on again')
    m = low(saved=b'1'); m.call(PSYMS['saver_boot'], count=4000000)
    r = m.call(PSYMS['saver_toggle'], count=4000000); ticks(m, 5 * LOOK)
    expect(r == 0 and m.fs[FILE].strip() == b'0' and is_off(m), 'turned off by hand at a low battery: not on again by itself')
    m = low(saved=b'1', gauge=b'50\n'); m.call(PSYMS['saver_toggle'], count=4000000); m.fs[GAUGE] = b'15\n'; ticks(m, 2 * LOOK)
    expect(is_on(m), 'turned off by hand at 50 %: on by itself at the level')
    # external power
    m = low(light=4, follow=0); ticks(m, 2 * LOOK); got = ticks(m, external=1)
    expect(is_off(m) and words(m) == (4, 0) and [c[1] for c in got if c[0] == 'toolSetBackLight'] == [81], f'external power turns it off: the words and the brightness back ({words(m)})')
    m = low(); got = ticks(m, 5 * LOOK, external=1)
    expect(is_off(m) and got == [], 'on external power a tick makes no call')
    # not in effect, not at all
    m = low(); m.present.add(BAD); ticks(m, 5 * LOOK)
    expect(m.call(PSYMS['saver_setting']) == 0 and words(m) == (0, 0), 'the bad-boot note: never')
    # the screen dark: the words only
    m = low(light=4); m.screen(False); got = ticks(m, 3 * LOOK)
    expect(is_on(m) and words(m) == (2, 1) and not [c for c in got if c[0] in ('toolSetBackLight', 'reset_poweroptions_timer', 'timer_add', 'toast')],
           'in the dark it comes on without a light, a countdown or a message (the wake starts the countdown from the word)')
    m.screen(True); ticks(m)
    expect(len(m.timers) == 1 and tell(m) == ['Battery Saver is on'], 'the message comes once the screen is lit')
    # through the hook: bp_capacity gives it stock's own test for external power, and nothing with the kill switch
    ext = pod.DATA['POWER_EXT'][0]
    def hook(m, n):
        for _ in range(n): m.call(PSYMS['bp_capacity'], count=4000000)
    m = low(); m.stock_cap = 40
    for k in ('POWER_EXT', 'POWER_USBSTATE', 'POWER_FLAG', 'USBDAC_CHARGEFLAG', 'SYSTEM_BAR'): m.setword(pod.DATA[k][0], 0)
    hook(m, 2 * LOOK); a = is_on(m)
    m.setword(ext, 1); hook(m, 1)
    expect(a and is_off(m), 'the status bar\'s tick turns it on at 15 %, and off with the charger in')
    m.setword(ext, 0); m.present.add(KILL); hook(m, 5 * LOOK)
    expect(m.call(PSYMS['saver_setting']) == 0, 'with the kill switch the tick does not look')


def tell_tests(ctx):
    """The message that it came on by itself: once, from a timer of its own, over a page at rest."""
    expect, LOOK = ctx.expect, O['SV_LOOK_TICKS']
    m = low(); got = ticks(m, 2 * LOOK)
    expect(is_on(m) and not m.timers and not [c for c in got if c[0] == 'toast'], 'the tick that turns it on says nothing itself')
    ticks(m)
    expect(len(m.timers) == 1 and toasts(m) == [] and tell(m) == ['Battery Saver is on'], 'the next one adds the timer, and the timer the message')
    ticks(m, 3 * LOOK)
    expect(m.timers == [], 'once')
    def slide(m): m.setword(m.wm + O['WM_ANIMATOR'], 0x1234)
    def rest(m): m.setword(m.wm + O['WM_ANIMATOR'], 0)
    def dialog(m): m.top_window = m.icon('dropdown_dialog')
    def closed(m): m.top_window = m.top_main
    def locked(m): m.top_main = m.top_window = m.icon('screensaver_page')
    def unlocked(m): m.top_main = m.top_window = m.icon('m1plus_home_page')
    for what, on, off in (('a window slides', slide, rest), ('a dialog is open', dialog, closed), ('the lock screen is in front', locked, unlocked), ('the screen is dark', lambda m: m.screen(False), lambda m: m.screen(True))):
        m = low(); ticks(m, 2 * LOOK); on(m); ticks(m, 5)
        a = list(m.timers); off(m); ticks(m)
        expect(a == [] and len(m.timers) == 1, f'{what}: the message waits')
        on(m); b = tell(m); off(m); ticks(m)
        expect(b == [] and len(m.timers) == 1 and tell(m) == ['Battery Saver is on'], f'{what} by the time the timer runs: it waits again, then comes')
    m = low(); ticks(m, 2 * LOOK + 1); m.call(PSYMS['saver_toggle'], count=4000000)
    expect(tell(m) == [], 'turned off before the timer runs: no message')


def picker_tests(ctx):
    """Settings > Battery > Auto Turn-On: the value row, the picker, the setter."""
    expect, LOOK = ctx.expect, O['SV_LOOK_TICKS']
    B, L = P.PAGES[P.BATTERY_PAGE_INDEX], P.PAGES[P.SAVERAUTO_PAGE_INDEX]
    expect([(r.label, r.action, r.arg) for r in B.rows[-2:]] == [('Battery Saver', P.ACT_SAVER, 0), ('Auto Turn-On', P.ACT_SAVERAUTO, P.SAVERAUTO_PAGE_INDEX)] and P.row_kind(B.rows[-1]) == 'value'
           and P.VALUE_INIT[P.ACT_SAVERAUTO] == '20%' and L.key == 'm1plus_saverauto' and L.title == 'Auto Turn-On' and P.PAGE_ORDER.index('m1plus_saverauto') > P.PAGE_ORDER.index('m1plus_ppreamp'),
           'the value row under the switch, in its card, and its picker (a new page, after the others)')
    expect([(r.label, r.action, r.arg) for r in L.rows] == [('Off', P.ACT_SAVERAUTOSET, 0)] + [(f'{p}%', P.ACT_SAVERAUTOSET, p) for p in (10, 20, 30)] and all(P.row_kind(r) == 'check' for r in L.rows)
           and P.SAVERAUTO_VALUES[1] == O['SV_AUTO'] and 'battery-saver-auto' in P.SETTING_FILES, 'the picker: Off, 10%, 20%, 30%, a check each; the file is listed on Settings Files')
    m = setup()
    for pct, ch in ((0, b'0\n'), (10, b'1\n'), (30, b'3\n'), (20, b'2\n')):
        expect(m.call(PSYMS['saver_auto_set'], a0=pct, count=4000000) == pct == m.call(PSYMS['saver_auto']) and m.fs[AUTO] == ch, f'{pct} % is saved as {ch!r} and read back')
    for bad in (-10, 5, 15, 40, 100):
        expect(m.call(PSYMS['saver_auto_set'], a0=bad, count=4000000) == 0xffffffff and m.fs[AUTO] == b'2\n', f'{bad} is refused')
    m.fail.add(('write', AUTO + '.tmp'))
    expect(m.call(PSYMS['saver_auto_set'], a0=30, count=4000000) == 0xffffffff and m.call(PSYMS['saver_auto']) == 20 and m.fs[AUTO] == b'2\n', 'a failed save changes nothing')
    for pct, stays in ((30, True), (20, True), (10, False), (0, False)):
        m = low(light=4); ticks(m, 2 * LOOK); m.call(PSYMS['saver_auto_set'], a0=pct, count=4000000)
        expect(is_on(m) == stays and words(m) == ((2, 1) if stays else (4, 0)), f'on by itself at 15 %, then {pct} % chosen: it {"stays on" if stays else "goes off"}')
    m = low(); ticks(m, 2 * LOOK); m.call(PSYMS['saver_toggle'], count=4000000); m.call(PSYMS['saver_auto_set'], a0=20, count=4000000); ticks(m, 2 * LOOK)
    expect(is_on(m), 'a level chosen after it was turned off by hand counts at once')

    def page(index, saved, rows, kind):
        m = setup()
        if saved is not None: m.fs[AUTO] = saved
        m.widgets = {n: 0x30000000 + 0x100 * i for i, n in enumerate(['btn_return', 'btn_backtoplayer'] + [f'{k}{i}' for k in ('pod_row', kind, 'pod_label') for i in range(rows)])}
        row = m.alloc(12); m.setword(row, m.cstr('pod_row0')); m.setword(row + 4, P.ACT_PAGE); m.setword(row + 8, index)
        m.call(PSYMS['on_row'], a0=row, count=6000000)
        return m

    def checks(m): return [([c[2] for c in m.calls if c[0] == 'widget_set_visible' and c[1] == m.widgets[f'pod_check{i}']] or [None])[-1] for i in range(4)]
    for saved, want in ((None, [0, 0, 1, 0]), (b'0\n', [1, 0, 0, 0]), (b'1\n', [0, 1, 0, 0]), (b'3\n', [0, 0, 0, 1])):
        m = page(P.SAVERAUTO_PAGE_INDEX, saved, 4, 'pod_check')
        expect(('window_open', L.key) in m.calls and checks(m) == want, f'saved {saved!r}: the picker\'s check {checks(m)}')
    m = page(P.SAVERAUTO_PAGE_INDEX, None, 4, 'pod_check'); m.click('pod_row0', count=6000000)
    expect(m.fs.get(AUTO) == b'0\n' and checks(m) == [1, 0, 0, 0], 'a tap on Off: saved, the check follows')
    at = len(B.rows) - 1
    for saved, want in ((None, '20%'), (b'0\n', 'Off'), (b'1\n', '10%'), (b'3\n', '30%')):
        m = page(P.BATTERY_PAGE_INDEX, saved, at + 1, 'pod_value')
        got = [c[2] for c in m.calls if c[0] in ('widget_set_text_utf8', 'widget_set_tr_text') and c[1] == m.widgets[f'pod_value{at}']]
        expect(got[-1:] == [want], f'saved {saved!r}: the row shows {got}')   # (a translated text is logged by widget_set_tr_text and again by the text it sets)


SECTIONS = [switch_tests, words_tests, light_tests, pace_tests, auto_tests, tell_tests, picker_tests]
