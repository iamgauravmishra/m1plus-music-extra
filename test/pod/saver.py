"""Battery Saver (patch/saver.c, docs/modules/battery.md "Battery Saver"): the switch and its file, the stock words it sets in memory and puts back (Screen Timeout, Follow Screen),
the screen's light, what it slows or holds (the display pages' frames, the Background fill's flag, Keep Screen On), and the kill switch."""
from harness import *   # noqa: F401,F403  (test/patch.py initialises the harness before loading a module)
import pod_pages as P

FILE = '/mnt/data/m1plus/battery-saver'
KILL = '/mnt/mmc/m1plus-off'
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
    expect(rows[-1] == 'Battery Saver', f'the last row of Settings > Battery ({rows})')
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


SECTIONS = [switch_tests, words_tests, light_tests, pace_tests]
