"""Sample Rate RGB classification and volume-scaled channel mixing (patch/tracklamp.c)."""
from harness import *  # noqa: F401,F403


def sample(m, name, rate, depth, codec, volume=85):
    record = m.record(name=name, path='/mnt/mmc/' + name)
    info = m.alloc(52)
    m.u.mem_write(info, bytes(52))
    m.setword(info + 4, rate)
    m.u.mem_write(info + 16, codec.encode('ascii')[:15].ljust(16, b'\0'))
    m.setword(info + 48, depth)
    return m.call(PSYMS['formatlamp_rgb_levels'], a0=record, a1=info, a2=volume)


def packed(red, green, blue):
    return red << 16 | green << 8 | blue


class LampMachine(Machine):
    def __init__(self):
        super().__init__()
        self.status = 2
        self.resets = 0
        self.fs['/mnt/data/m1plus/rgb-options'] = b'001\n'
        self.fs['/sys/class/led_ktd2026/led_config_rgb'] = b''

    def _hook(self, u, address, size, data):
        name = self.handlers.get(address, '')
        if name in ('mclGetPlayStatus', 'mclGetInfo', 'reset_atmosphereled_rgb', 'config_atmosphere_light'):
            if name == 'mclGetInfo':
                dst = u.reg_read(UC_MIPS_REG_A0)
                info = bytearray(52)
                struct.pack_into('<I', info, 4, 96000)
                info[16:21] = b'flac\0'
                struct.pack_into('<I', info, 48, 24)
                u.mem_write(dst, bytes(info))
            if name == 'reset_atmosphereled_rgb':
                self.resets += 1
            u.reg_write(UC_MIPS_REG_V0, self.status if name == 'mclGetPlayStatus' else 0)
            u.reg_write(UC_MIPS_REG_PC, u.reg_read(UC_MIPS_REG_RA))
            return
        return super()._hook(u, address, size, data)


def lifecycle_tests(ctx):
    m = LampMachine()
    track = m.record(name='track.flac')
    m.play([track], 0)
    m.setword(pod.DATA['G_VOLUME'][0], 85)
    state = pod.DATA['ATMOSPHERE_RGB_STATE'][0]
    ret = m.call(PSYMS['tl_play_status'])
    ctx.expect(ret == 2 and bytes(m.u.mem_read(state, 4)) == bytes((2, 12, 3, 0)),
               'format hook returns stock playing status and stages the expected RGB channels')
    m.status = 3
    ret = m.call(PSYMS['tl_play_status'])
    ctx.expect(ret == 3 and m.resets == 0, 'pause preserves stock status and begins fading')
    m.call(PSYMS['tl_play_status'])
    ctx.expect(m.resets == 0, 'repeated paused polls do not reset the lamp')
    m.status = 2
    m.call(PSYMS['tl_play_status'])
    m.present.add('/mnt/mmc/m1plus-off')
    ret = m.call(PSYMS['tl_play_status'])
    ctx.expect(ret == 2 and m.resets == 1, 'the kill switch restores stock lamp behavior')
    m.present.remove('/mnt/mmc/m1plus-off')
    m.status = 1
    m.setword(pod.DATA['TL_USB_LINK'][0], 2)
    m.u.mem_write(pod.DATA['TL_USB_MODE'][0], b'\x01')
    ratefile = '/sys/class/uac2/uac2_samprate'
    for rate, want in ((44100, (11, 4, 2, 0)), (192000, (2, 7, 9, 0)),
                       (2822400, (2, 9, 6, 0)), (22579200, (0, 0, 17, 0))):
        m.fs[ratefile] = f'{rate}\n'.encode()
        ret = m.call(PSYMS['tl_play_status'])
        ctx.expect(ret == 1 and bytes(m.u.mem_read(state, 4)) == bytes(want),
                   f'USB DAC input {rate} uses its rate while normal playback is stopped')
    del m.fs[ratefile]
    before = m.resets
    m.call(PSYMS['tl_play_status'])
    ctx.expect(m.resets == before + 1, 'missing USB rate restores stock lamp')


def run(ctx):
    expect = ctx.expect
    import csv
    with open(os.path.join(ROOT, 'assets', 'sample_rate_color_profiles.csv'), newline='') as source:
        reader = csv.DictReader(source)
        profile_names = reader.fieldnames[2:]
        profiles = list(reader)
    expect(profile_names == [r.label for r in pod_pages.RGB_THEME_PAGE.rows], 'theme menu matches the supplied CSV order')
    rates = (44100, 48000, 88200, 96000, 176400, 192000, 352800, 384000, 705600, 1411200)
    for theme, name in enumerate(profile_names):
        machine = LampMachine()
        expect(machine.call(PSYMS['formatlamp_set_theme'], a0=theme) == theme, f'{name} can be selected')
        for row, rate in zip(profiles, rates):
            levels = [int(v.strip()) for v in row[name].split('/')]
            for volume in (0, 25, 85):
                intensity = (volume + 4) // 5
                want = packed(*[(intensity * value + 50) // 100 for value in levels])
                expect(sample(machine, 'track.flac', rate, 24, 'flac', volume) == want,
                       f'{name} at {rate} and volume {volume} preserves CSV channels')
            if row['Corresponding DSD'].startswith('DSD'):
                want = packed(*[(17 * value + 50) // 100 for value in levels])
                expect(sample(machine, 'track.dsf', rate * 16, 1, 'DSD') == want, f'{name} maps its DSD carrier row')
        restored = LampMachine()
        restored.fs['/mnt/data/m1plus/rgb-options'] = machine.fs['/mnt/data/m1plus/rgb-options']
        expect(restored.call(PSYMS['formatlamp_theme']) == theme, f'{name} survives restart')
    m = Machine()
    cases = (
        ('lossy', 'track.mp3', 44100, 16, 'mp3', packed(11, 2, 4)),
        ('PCM 16/44.1', 'track.flac', 44100, 16, 'flac', packed(11, 2, 4)),
        ('PCM 24/44.1', 'track.flac', 44100, 24, 'flac', packed(11, 2, 4)),
        ('PCM 24/48', 'track.flac', 48000, 24, 'flac', packed(9, 2, 7)),
        ('PCM 24/88.2', 'track.flac', 88200, 24, 'flac', packed(5, 2, 10)),
        ('PCM 24/96', 'track.flac', 96000, 24, 'flac', packed(2, 3, 12)),
        ('PCM 24/176.4', 'track.flac', 176400, 24, 'flac', packed(2, 6, 9)),
        ('PCM 24/192', 'track.flac', 192000, 24, 'flac', packed(2, 9, 7)),
        ('PCM 352.8', 'track.flac', 352800, 24, 'flac', packed(2, 11, 4)),
        ('PCM 384', 'track.flac', 384000, 24, 'flac', packed(3, 13, 2)),
        ('PCM 705.6', 'track.flac', 705600, 24, 'flac', packed(2, 14, 2)),
        ('DSD64', 'track.dsf', 2822400, 1, 'DSD', packed(2, 6, 9)),
        ('DSD128', 'track.dsf', 5644800, 1, 'DSD128', packed(2, 11, 4)),
        ('DSD256', 'track.dsf', 11289600, 1, 'DSD256', packed(2, 14, 2)),
        ('DSD512', 'track.dsf', 22579200, 1, 'DSD512', packed(0, 17, 0)),
    )
    for label, name, rate, depth, codec, want in cases:
        expect(sample(m, name, rate, depth, codec) == want, f'{label}: requested RGB proportions at full level')
    expect(sample(m, 'track.flac', 48000, 24, 'flac', 50) == packed(5, 1, 4),
           'volume scales the three-channel mix')
    expect(sample(m, 'track.dsf', 11289600, 1, 'DSD256', 50) == packed(1, 8, 1),
           'volume scales the DSD mix')
    expect(sample(m, 'track.flac', 48000, 24, 'flac', 0) == 0,
           'volume zero turns every mixed color off')
    expect(sample(m, 'track.flac', 192000, 24, 'flac', 100) == packed(2, 9, 7),
           'volume above 85 stays at full channel level')
    lifecycle_tests(ctx)
    for dac in (False, True):
        m = LampMachine()
        m.play([m.record(name='track.flac')], 0)
        if dac:
            m.status = 1
            m.setword(pod.DATA['TL_USB_LINK'][0], 2)
            m.u.mem_write(pod.DATA['TL_USB_MODE'][0], b'\x01')
            m.fs['/sys/class/uac2/uac2_samprate'] = b'96000\n'
        volume = pod.DATA['G_VOLUME'][0]
        state = pod.DATA['ATMOSPHERE_RGB_STATE'][0]
        m.setword(volume, 75)
        m.call(PSYMS['tl_play_status'])
        m.setword(volume, 76)
        observed = []
        for tick in range(7):
            m.clock = 100 + tick * 150
            ret = m.call(PSYMS['tl_play_status'])
            observed.append(bytes(m.u.mem_read(state, 3)))
            expect(ret == m.status, 'alert preserves playback status')
        yellow, off = bytes((17, 0, 17)), bytes(3)
        expect(observed[:6] == [yellow, off] * 3 and observed[6] != yellow,
               f'three yellow pulses then ordinary colour, USB DAC={dac}')
        m.call(PSYMS['tl_play_status'])
        expect(bytes(m.u.mem_read(state, 3)) != yellow, 'high volume does not repeat alert')
        m.setword(volume, 75)
        m.call(PSYMS['tl_play_status'])
        m.setword(volume, 76)
        m.call(PSYMS['tl_play_status'])
        expect(bytes(m.u.mem_read(state, 3)) == yellow, 'crossing threshold again rearms alert')
    for effect in range(15):
        m = LampMachine()
        code = str(effect) if effect < 10 else chr(ord('A') + effect - 10)
        m.fs['/mnt/data/m1plus/rgb-options'] = f'{code}01\n'.encode()
        m.play([m.record(name='track.flac')], 0)
        m.setword(pod.DATA['G_VOLUME'][0], 85)
        state = pod.DATA['ATMOSPHERE_RGB_STATE'][0]
        colours = []
        for tick in (0, 100, 300, 600, 1000, 2000, 5000, 7000, 12000, 24000, 60000, 120000, 600000, 1500000):
            m.clock = tick + 100
            m.call(PSYMS['tl_play_status'])
            colours.append(bytes(m.u.mem_read(state, 3)))
        expect(all(max(c) <= 17 for c in colours), f'effect {effect} stays inside hardware range')
        expect(len(set(colours)) == 1 if effect == 0 else len(set(colours)) > 1,
               f'effect {effect} is stable or animated as selected')
        m.setword(pod.DATA['G_VOLUME'][0], 0)
        m.call(PSYMS['tl_play_status'])
        expect(bytes(m.u.mem_read(state, 3)) == bytes(3), f'effect {effect} respects volume zero')
        m.setword(pod.DATA['G_VOLUME'][0], 75)
        m.call(PSYMS['tl_play_status'])
        m.status = 3
        m.call(PSYMS['tl_play_status'])
        for tick in range(1, 28):
            m.clock += 100
            m.call(PSYMS['tl_play_status'])
            m.call(PSYMS['tl_animate'])
        expect(bytes(m.u.mem_read(state, 3)) == bytes(3), f'effect {effect} fades off when paused')
    m = LampMachine()
    expect(m.call(PSYMS['formatlamp_set_theme'], a0=4) == 4 and
           m.call(PSYMS['formatlamp_theme']) == 4, 'theme choice is saved and applied')
    expect(m.call(PSYMS['formatlamp_set_effect'], a0=5) == 5 and
           m.call(PSYMS['formatlamp_effect']) == 5, 'effect choice is saved and applied')
    expect(m.call(PSYMS['formatlamp_set_warning'], a0=0) == 0 and
           m.call(PSYMS['formatlamp_warning']) == 0, 'volume warning can be disabled')
    expect(m.call(PSYMS['formatlamp_set_theme'], a0=10) == 0xffffffff and
           m.call(PSYMS['formatlamp_theme']) == 4, 'invalid theme leaves the saved selection intact')
    m.fail.add(('rename', '/mnt/data/m1plus/rgb-options'))
    expect(m.call(PSYMS['formatlamp_set_theme'], a0=2) == 0xffffffff and
           m.call(PSYMS['formatlamp_theme']) == 4, 'failed option save preserves the active theme')
    m = LampMachine()
    m.fs['/mnt/data/m1plus/rgb-options'] = b'001\nextra'
    expect(m.call(PSYMS['formatlamp_effect']) == 1, 'oversized options fall back to default breathing')
    m = LampMachine()
    m.play([m.record(name='track.flac')], 0)
    m.setword(pod.DATA['G_VOLUME'][0], 50)
    m.fs['/sys/class/power_supply/battery/status'] = b'Discharging\n'
    state = pod.DATA['ATMOSPHERE_RGB_STATE'][0]
    for level in (25, 20, 10, 5):
        m.clock += 1000
        m.fs['/sys/class/power_supply/battery/capacity'] = f'{level}\n'.encode()
        m.call(PSYMS['tl_play_status'])
        expect((bytes(m.u.mem_read(state, 3)) == bytes((17, 0, 6))) == (level != 25),
               f'battery {level} triggers each crossed threshold')
    import pod_pages as P
    m = Machine()
    names = ['btn_return', 'btn_backtoplayer'] + [f'pod_row{i}' for i in range(15)] + [f'pod_switch{i}' for i in range(15)] + [f'pod_check{i}' for i in range(15)]
    m.widgets = {name: 0x30000000 + 0x100 * i for i, name in enumerate(names)}
    row = next(i for i, r in enumerate(P.SETTINGS_PAGE.rows) if r.label == 'Sample Rate RGB')
    m.call(PSYMS['on_row'], a0=PSYMS[f'pod_rows_{P.SETTINGS_PAGE_INDEX}'] + 12 * row)
    expect(('window_open', P.RGB_PAGE.key) in m.calls, 'System settings opens the RGB settings page')
    m.click('pod_row0')
    expect(m.call(PSYMS['formatlamp_enabled']) == 0, 'RGB page master switch disables the controller')
    m.click('pod_row1')
    expect(m.call(PSYMS['formatlamp_warning']) == 0, 'RGB page warning switch saves its own preference')
    for row, page in ((2, P.RGB_EFFECT_PAGE), (3, P.RGB_THEME_PAGE)):
        m.call(PSYMS['on_row'], a0=PSYMS['pod_rows_60'] + 12 * row)
        expect(('window_open', page.key) in m.calls, f'RGB page opens {page.title}')
    for page, getter in ((P.RGB_EFFECT_PAGE, 'formatlamp_effect'), (P.RGB_THEME_PAGE, 'formatlamp_theme')):
        index = P.PAGES.index(page)
        for choice in range(len(page.rows)):
            m.call(PSYMS['on_row'], a0=PSYMS[f'pod_rows_{index}'] + 12 * choice)
            expect(m.call(PSYMS[getter]) == page.rows[choice].arg, f'{page.title} row selects its saved effect or theme ID')
    expect([r.arg for r in P.RGB_EFFECT_PAGE.rows] == [0, 1, 4, 5, 12, 13, 2, 3, 6, 7, 8, 9, 10, 11, 14] and
           [r.text for r in P.RGB_EFFECT_PAGE.layout if isinstance(r, P.Hdr)] == ['Sample-rate colours', 'Independent colours'],
           'effect groups preserve saved IDs while separating sample-rate and independent palettes')
    for effect in range(15):
        m = LampMachine()
        expect(m.call(PSYMS['formatlamp_set_effect'], a0=effect) == effect, f'effect {effect} saves successfully')
        saved = m.fs['/mnt/data/m1plus/rgb-options']
        restored = LampMachine()
        restored.fs['/mnt/data/m1plus/rgb-options'] = saved
        expect(restored.call(PSYMS['formatlamp_effect']) == effect, f'effect {effect} reloads after restart')
    expect(m.call(PSYMS['formatlamp_set_effect'], a0=15) == 0xffffffff and
           m.call(PSYMS['formatlamp_effect']) == 14, 'invalid effect does not replace Focus Fade')
