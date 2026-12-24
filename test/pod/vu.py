"""VU Meter Mode's level tap (docs/modules/vu.md): patch/vu.c called from patch/peq_player.c, run inside the patched hciplayer under Unicorn.
What is proved: the record's layout against patch/vu.h; no measuring, no write and no delay call unless the page's mark (VU_FILE with its magic) is there;
the levels (peak, sum of squares) of known float and native integer blocks, after the stages in the float path; a block is never written, with everything
off bit for bit; one-channel and many-channel streams; DSD, special formats and the kill switch give no levels; the audible time (now plus the output's
delay); short blocks merged, the ring wrapping, the sequence counter.

The page (patch/vupage.c, tools/pod_ui.py build_vu_page, from page_tests on), on the real compiled payload under Unicorn with the level file and CLOCK_MONOTONIC answered by
a machine (VUM): the asset and the open / close, the mark created and unlinked, the stale mark at boot (page_tests); the record read and what parks the needles (level_tests); the
needle's step response, 99 % at about 300 ms with about 1 % overshoot (step_tests); the PEAK lamp and its hold (lamp_tests); the frame against tools/vu_art.py's reference renderer
(compose, from the generator's own pictures) within 2 per channel, incremental drawing against drawing from scratch, the dirty rectangles (pixel_tests); the per-tick instruction
budgets (motion_tests); touch, text, life and idle power as the Vinyl page's (touch_tests, text_tests, life_tests); the emulated frames out/preview/vu-emu-*.png (preview_tests)."""
import math, os, re, struct
from harness import *   # noqa: F401,F403  (test/patch.py initialises the harness before loading a module)
import vu_art as A
import cdefs
from PIL import Image, ImageChops, ImageDraw
from unicorn.mips_const import UC_MIPS_REG_A0, UC_MIPS_REG_A1, UC_MIPS_REG_A2, UC_MIPS_REG_A3, UC_MIPS_REG_V0, UC_MIPS_REG_PC, UC_MIPS_REG_RA

PEQ, STE = sibling('peq'), sibling('stereo')
VU, KILL, MAGIC = '/tmp/m1plus-vu', '/mnt/mmc/m1plus-off', b'M1VU001\0'
RING = 64
TLDEFS = cdefs.defines(os.path.join(ROOT, 'patch', 'tracklamp.h'), strings=True)
HEAD, ENTRY, TAIL = 40, 32, 8
S16, S24, S32, U8, BE16, FLOAT = 0x09, 0x11, 0x19, 0x03, 0x08, 0x1d   # MPlayer's af formats: bit 0 LE, bit 1 unsigned, bit 2 float, bits 3..5 the width
MPCTX = 0xafb030


class VP(STE.SP):
    """SP with the level file's stdio (r+b, fread, fseek, fwrite, fclose) answered on a mutable file, the delay function and the writes counted."""
    def __init__(self, files=None, delay=0.0):
        super().__init__(files)
        self.vh, self.writes = {}, 0
        self.set_delay(delay)

    def set_delay(self, seconds, wild=None):
        """mpctx + 8 -> the ao table, whose +0x1c get_delay is MIPS code returning a float read from memory."""
        if wild is not None: seconds = wild
        at = self.malloc(8); self.u.mem_write(at, struct.pack('<f', seconds))
        hi = (at + 0x8000) >> 16; lo = at - (hi << 16)
        code = self.malloc(32)
        self.u.mem_write(code, struct.pack('<4I', 0x3c020000 | hi, 0xc4400000 | (lo & 0xffff), 0x03e00008, 0))
        ao = self.malloc(0x40); self.setword(ao + 0x1c, code)
        self.setword(self.mpctx() + 8, ao)
        self.delay_at = at

    def no_output(self): self.setword(self.mpctx() + 8, 0)

    def _trap(self, u, address, size, user):
        name = self.traps[address]
        a0, a1, a2, a3 = (u.reg_read(r) for r in (UC_MIPS_REG_A0, UC_MIPS_REG_A1, UC_MIPS_REG_A2, UC_MIPS_REG_A3))
        ret = None
        if name == 'fopen' and self.read_cstr(a0).decode() == VU:
            self.calls.append(('fopen', VU, self.read_cstr(a1).decode()))
            if VU in self.files:
                ret = self.malloc(4); self.vh[ret] = 0
            else: ret = 0
        elif name in ('fread', 'fseek', 'fwrite', 'fclose') and (a3 if name in ('fread', 'fwrite') else a0) in self.vh:
            h = a3 if name in ('fread', 'fwrite') else a0
            data = self.files[VU]
            if name == 'fread':
                chunk = bytes(data[self.vh[h]:self.vh[h] + a1 * a2]); u.mem_write(a0, chunk); self.vh[h] += len(chunk); ret = len(chunk) // a1
            elif name == 'fseek':
                assert a2 == 0; self.vh[h] = a1; ret = 0
            elif name == 'fwrite':
                chunk = bytes(u.mem_read(a0, a1 * a2)); pos = self.vh[h]
                self.files[VU] = data = bytearray(data).ljust(pos, b'\0'); data[pos:pos + len(chunk)] = chunk
                self.vh[h] = pos + len(chunk); self.writes += 1; self.calls.append(('fwrite', VU, pos, len(chunk))); ret = len(chunk) // a1
            else:
                self.vh.pop(h); self.calls.append(('fclose', VU)); ret = 0
        if ret is None: return super()._trap(u, address, size, user)
        u.reg_write(UC_MIPS_REG_V0, ret & 0xffffffff)
        u.reg_write(UC_MIPS_REG_PC, u.reg_read(UC_MIPS_REG_RA))

    def watch(self): self.files[VU] = bytearray(MAGIC)
    def vu_opens(self): return len([c for c in self.calls if c[:2] == ('fopen', VU)])
    def start_vu(self, rate=48000, nch=2, **k):
        self.watch(); return self.start(rate, nch=nch, **k)


def rd(p):
    """The record, read whole as the page would: a header dict, entries oldest first, the tail check."""
    raw = bytes(p.files[VU])
    assert len(raw) == HEAD + ENTRY * RING + TAIL, len(raw)
    magic, seq, rate, ch, count, head, _, now = struct.unpack_from('<8siiiiiiq', raw, 0)
    es = [dict(zip(('due', 'dur', 'frames', 'pk', 'sq'), (a, b, c, (d, e), (f, g)))) for a, b, c, d, e, f, g in
          (struct.unpack_from('<qiiffff', raw, HEAD + ENTRY * i) for i in range(RING))]
    order = [es[(head - count + 1 + i) % RING] for i in range(count)]
    seq_end, _ = struct.unpack_from('<ii', raw, HEAD + ENTRY * RING)
    return dict(magic=magic, seq=seq, rate=rate, ch=ch, count=count, head=head, now=now, seq_end=seq_end, es=order)


def stats(x, nch, ch):
    v = x[ch::nch]
    return max(abs(s) for s in v), sum(s * s for s in v)


def close(a, b, tol=1e-5): return abs(a - b) <= tol * max(1.0, abs(b))


def layout_tests(ctx):
    expect = ctx.expect
    h = open(os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..', 'patch', 'vu.h')).read()
    d = {k: v for k, v in re.findall(r'#define (VU_\w+) (\S+)', h)}
    expect(d['VU_FILE'] == '"/tmp/m1plus-vu"' and d['VU_MAGIC'] == '"M1VU001"' and int(d['VU_RING']) == RING, 'vu.h: the file, the magic and the ring size')
    expect(VU.startswith('/tmp/'), 'the record lives on tmpfs')
    expect('sizeof(vu_entry) == 32' in h and 'sizeof(vu_record) == 40 + 32 * VU_RING + 8' in h and 'offsetof(vu_record, ring) == 40' in h, 'vu.h pins the sizes and the ring offset the tests decode')
    p = VP(); af = p.start_vu(); p.play(af, PEQ.tone(512, 2, 48000), 48000)
    expect(len(p.files[VU]) == HEAD + ENTRY * RING + TAIL, 'the record is 2096 bytes')
    r = rd(p)
    expect(r['magic'] == MAGIC and r['seq'] == r['seq_end'] and r['rate'] == 48000 and r['ch'] == 2 and r['count'] == 1 and r['head'] == 0, f'header: magic, seq == seq_end, rate, channels, one entry ({r["seq"]})')


def wanted_tests(ctx):
    expect = ctx.expect
    x = PEQ.tone(1024, 2, 48000)
    # no mark: one failed open a block, no write, no level, nothing created, the output's delay not asked
    p = VP(); af = p.start(48000)
    p.calls = []
    for _ in range(3): same, y = p.play(af, x, 48000)
    expect(p.vu_opens() == 3 and p.writes == 0 and VU not in p.files and y == x and not [c for c in p.calls if c[0] in ('fwrite', 'fclose')], 'no mark: one open a block (3 blocks, 3 opens), nothing written or created, samples untouched')
    # the mark's magic must be there
    for what, data in (('empty file', b''), ('wrong magic', b'M1VU000\0'), ('no NUL', b'M1VU001X'), ('short', MAGIC[:7])):
        p = VP({VU: bytearray(data)}); af = p.start(48000); p.play(af, x, 48000)
        expect(p.writes == 0 and bytes(p.files[VU]) == data, f'{what}: not the mark, nothing written')
    # the mark: the page's file with just the magic; the player extends it to the whole record
    p = VP(); af = p.start_vu(); w = p.writes; p.calls = []
    p.play(af, x, 48000)
    expect(w == 1 and p.writes == 2 and len(p.files[VU]) == 2096 and ('fclose', VU) in p.calls, 'the mark: the stream note and each block write the whole record once, the file closed')
    # the page closing (the file unlinked): measuring stops at the next block, nothing is made again
    del p.files[VU]; p.calls = []
    p.play(af, x, 48000)
    expect(VU not in p.files and p.writes == 2, 'the mark removed: nothing measured, nothing created')
    # the delay is asked only when wanted
    p = VP(delay=0.0); af = p.start(48000)
    p.u.mem_write(p.delay_at, struct.pack('<f', float('nan')))
    p.play(af, x, 48000)
    expect(p.writes == 0, 'not wanted: no write (the delay code is never run: a NaN there would show)')


def float_tests(ctx):
    expect = ctx.expect
    # known blocks: a constant, a sine, silence; the record keeps peak and sum of squares per channel, normalised to full scale
    n = 4800
    blk = [0.5, -0.25] * n
    p = VP(delay=0.0); p.clock = 123456; af = p.start_vu(); p.play(af, blk, 48000)
    r = rd(p); e = r['es'][0]
    expect(r['count'] == 1 and e['frames'] == n and e['dur'] == 100000 and e['pk'] == (0.5, 0.25) and close(e['sq'][0], n * 0.25) and close(e['sq'][1], n * 0.0625), f'constant block: peaks 0.5 / 0.25, sum of squares n/4 and n/16 ({e})')
    expect(e['due'] == 123456 * 1000 and r['now'] == 123456 * 1000, 'due = the time it was filtered (no output delay), now = the write time')
    x = PEQ.tone(n, 2, 48000, freqs=(997.0,), amp=0.8)
    p = VP(); af = p.start_vu(); _, y = p.play(af, x, 48000)
    e = rd(p)['es'][0]
    want = [stats(x, 2, c) for c in (0, 1)]
    expect(y == x and all(close(e['pk'][c], want[c][0]) and close(e['sq'][c], want[c][1]) for c in (0, 1)), f'a sine at 0.8: its peak and sum of squares (rms {math.sqrt(e["sq"][0] / n):.4f}), samples untouched')
    p = VP(); af = p.start_vu(); p.play(af, [0.0] * 2000, 48000)
    e = rd(p)['es'][0]
    expect(e['pk'] == (0.0, 0.0) and e['sq'] == (0.0, 0.0) and e['frames'] == 1000, 'silence: zeros (a level, not a missing record)')
    p = VP(); af = p.start_vu(); p.play(af, [float('nan'), 1.5, float('inf'), -2.0, -0.5, 0.25], 48000)
    e = rd(p)['es'][0]
    expect(e['pk'] == (0.5, 2.0) and close(e['sq'][0], 0.25) and close(e['sq'][1], 6.3125) and e['frames'] == 3, 'full scale is 1.0 (over shows as above 1.0); a NaN or infinity counts as 0')
    # after the stages: Mono Audio, Crossfeed and the EQ are in what is measured, nothing else is written
    x = PEQ.tone(4096, 2, 48000, freqs=(997.0, 61.0), amp=0.25)
    for what, files in (('Mono Audio', {STE.STEREO: STE.rec(1, 0)}), ('Crossfeed', {STE.STEREO: STE.rec(0, 3)}),
                        ('an EQ band', {STE.STATE: PEQ.pack_state(1, PEQ.pack_preset([(2, 0, 1000, 9.0, 1.0)], preamp=-2.0, automatic=2), b'x.txt')}),
                        ('all three', {STE.STEREO: STE.rec(1, 2), STE.STATE: PEQ.tenband([6.0] * 10, 0)})):
        p = VP(files); af = p.start_vu(); _, y = p.play(af, x, 48000)
        e = rd(p)['es'][0]
        ok = all(close(e['pk'][c], stats(y, 2, c)[0], 1e-6) and close(e['sq'][c], stats(y, 2, c)[1], 1e-4) for c in (0, 1))
        expect(ok and y != x, f'{what}: the levels are those of the block sent on (peaks {e["pk"][0]:.4f} / {e["pk"][1]:.4f})')
    # one channel: both meters get it; more than two: the first two
    x = PEQ.tone(2048, 1, 44100, freqs=(500.0,), amp=0.3)
    p = VP(); af = p.start_vu(44100, nch=1); _, y = p.play(af, x, 44100, nch=1)
    r = rd(p); e = r['es'][0]
    expect(r['ch'] == 1 and e['pk'][0] == e['pk'][1] and e['sq'][0] == e['sq'][1] and close(e['pk'][0], stats(x, 1, 0)[0]) and e['frames'] == 2048 and y == x, 'one channel: channels 1, both meters the same, the samples untouched')
    x = PEQ.tone(1200, 6, 48000, freqs=(300.0, 1100.0), amp=0.1)
    x = PEQ.f32([v * (i % 6 + 1) for i, v in enumerate(x)])
    p = VP(); af = p.start_vu(48000, nch=6); _, y = p.play(af, x, 48000, nch=6)
    r = rd(p); e = r['es'][0]
    expect(r['ch'] == 2 and all(close(e['pk'][c], stats(x, 6, c)[0]) for c in (0, 1)) and e['frames'] == 1200 and y == x, 'six channels: the first two are measured, nothing is written')


def exact_tests(ctx):
    expect = ctx.expect
    # everything off, bit for bit, wanted or not (float and the native pass-through)
    for mark in (False, True):
        for what, files in (('no record', {}), ('records with both off', {STE.STEREO: STE.rec(0, 0)})):
            xs = PEQ.tone(512, 2, 44100)
            p = VP(files); af = p.start_vu(44100) if mark else p.start(44100)
            expect(p.play(af, xs, 44100)[1] == xs, f'float, {what}, level tap {"on" if mark else "off"}: untouched')
            pcm = bytes((i * 37) & 255 for i in range(2048))
            p = VP(files); p.flag('0')
            if mark: p.watch()
            af = p.open(); r, _, data = p.reinit(af, 44100, fmt=S16, bps=2)
            same, out = p.play(af, None, 44100, fmt=S16, bps=2, raw=pcm)
            expect(r == 1 and same and out == pcm, f'native S16, {what}, level tap {"on" if mark else "off"}: the block is the very same bytes')


def native_tests(ctx):
    expect = ctx.expect
    n = 3000
    vals = [int(30000 * math.sin(i * 0.05)) for i in range(2 * n)]
    vals[1::2] = [v // 4 for v in vals[1::2]]
    cases = [('S16', S16, 2, struct.pack(f'<{2 * n}h', *vals), 32768.0, vals),
             ('S24', S24, 3, b''.join(struct.pack('<i', v * 256)[:3] for v in vals), 32768.0, vals),
             ('S32', S32, 4, struct.pack(f'<{2 * n}i', *[v * 65536 for v in vals]), 32768.0, vals),
             ('U8', U8, 1, bytes((v >> 8) + 128 for v in vals), 128.0, [v >> 8 for v in vals]),
             ('float', FLOAT, 4, struct.pack(f'<{2 * n}f', *[v / 32768 for v in vals]), 32768.0, vals)]
    for what, fmt, bps, raw, scale, ref in cases:
        p = VP(); p.flag('0'); p.watch()
        af = p.open(); r, _, data = p.reinit(af, 48000, fmt=fmt, bps=bps)
        same, out = p.play(af, None, 48000, fmt=fmt, bps=bps, raw=raw)
        rec = rd(p); e = rec['es'][0]
        want = [stats([v / scale for v in ref], 2, c) for c in (0, 1)]
        ok = all(close(e['pk'][c], want[c][0], 1e-5) and close(e['sq'][c], want[c][1], 1e-4) for c in (0, 1))
        expect(r == 1 and data[4] == fmt and out == raw and ok and e['frames'] == n and rec['rate'] == 48000 and rec['ch'] == 2,
               f'native {what}: accepted as it is, bytes untouched, peak {e["pk"][0]:.4f} / {e["pk"][1]:.4f} as the model ({want[0][0]:.4f} / {want[1][0]:.4f})')
    # full scale: -32768 is 1.0; a one-channel native stream
    raw = struct.pack('<4h', -32768, 32767, 0, -16384)
    p = VP(); p.flag('0'); p.watch(); af = p.open(); p.reinit(af, 48000, nch=1, fmt=S16, bps=2); p.play(af, None, 48000, nch=1, fmt=S16, bps=2, raw=raw)
    e = rd(p)['es'][0]
    expect(e['pk'] == (1.0, 1.0) and e['frames'] == 4 and e['sq'][0] == e['sq'][1] and close(e['sq'][0], 1 + (32767 / 32768) ** 2 + 0.25), 'one native channel: -32768 is 1.0, both meters the same')
    # Equalizer on with a flat curve and nothing else: the float path measures too (what the engine ran)
    p = VP(); p.watch(); af = p.start(48000); p.play(af, [0.5] * 400, 48000)
    expect(rd(p)['es'][0]['pk'] == (0.5, 0.5), 'Equalizer on, flat: float blocks are measured')
    # formats that cannot be measured pass untouched and publish nothing: big endian, a width that disagrees with bps, unsigned 16 bit, 8 bit signed, a special format
    for what, fmt, bps in (('S16 big endian', BE16, 2), ('S16 with bps 4', S16, 4), ('U16', 0x0b, 2), ('S8', 0x01, 1), ('IMA ADPCM-style special', 0x140, 2)):
        raw = bytes((i * 11) & 255 for i in range(1024))
        p = VP(); p.flag('0'); p.watch(); af = p.open(); p.reinit(af, 48000, fmt=fmt, bps=bps)
        same, out = p.play(af, None, 48000, fmt=fmt, bps=bps, raw=raw)
        expect(out == raw and bytes(p.files[VU])[:8] == MAGIC and not (len(p.files[VU]) > 8 and rd(p)['count']), f'{what}: untouched, no entry')
    # a block that does not match what REINIT agreed (rate, channels, format) or is cut off mid-frame is not measured
    raw = struct.pack('<8h', *range(1, 9))
    p = VP(); p.flag('0'); p.watch(); af = p.open(); p.reinit(af, 48000, fmt=S16, bps=2)
    p.play(af, None, 44100, fmt=S16, bps=2, raw=raw); p.play(af, None, 48000, nch=1, fmt=S16, bps=2, raw=raw); p.play(af, None, 48000, fmt=S16, bps=2, raw=raw[:-2])
    expect(p.writes == 1 and bytes(p.files[VU]) == bytes(p.files[VU])[:2096] and rd(p)['count'] == 0, 'a block of another rate, channel count or a cut frame: not measured (the one write is the REINIT note)')


def none_tests(ctx):
    expect = ctx.expect
    raw = bytes(range(256)) * 8
    # DSD: the bytes pass, no levels, the header says "none" (rate 0)
    for what, setup in (('dsdiff driver', lambda p: p.codec(drv='dsdiff')), ('FFmpeg ffdsd codec', lambda p: p.codec(name='ffdsd_msbf'))):
        for eq in (False, True):
            p = VP({STE.STEREO: STE.rec(1, 2)}); setup(p); p.flag('1' if eq else '0'); p.watch()
            af = p.open(); r, _, data = p.reinit(af, 352800, fmt=0x0a, bps=4)
            same, out = p.play(af, None, 352800, fmt=0x0a, raw=raw)
            rec = rd(p)
            expect(out == raw and rec['rate'] == 0 and rec['ch'] == 0 and rec['count'] == 0 and rec['seq'] == 1, f'{what}, Equalizer {"on" if eq else "off"}: untouched, rate 0 / channels 0, no entry')
    # a DSD file after a PCM one: the ring keeps the PCM end (still audible) while the header says none
    p = VP(); p.watch(); af = p.start(48000); p.play(af, PEQ.tone(2400, 2, 48000), 48000); old = rd(p)['es'][0]
    p.codec(drv='dsdiff'); af2 = p.open(); p.reinit(af2, 352800, fmt=0x0a, bps=4); p.play(af2, None, 352800, fmt=0x0a, raw=raw)
    rec = rd(p)
    expect(rec['rate'] == 0 and rec['es'] == [old], 'DSD after PCM: the earlier entries stay (they expire by their own times), the header drops to rate 0')
    # a rate out of the filter's range
    p = VP(); p.watch(); af = p.start(768000); xs = PEQ.tone(128, 2, 768000)
    expect(p.play(af, xs, 768000)[1] == xs and rd(p)['rate'] == 0 and rd(p)['count'] == 0, 'a rate past 384 kHz: untouched, no levels')
    # the kill switch: hands off, not even the check
    p = VP({KILL: b''}); p.watch(); af = p.start(48000); xs = PEQ.tone(512, 2, 48000); p.calls = []
    expect(p.play(af, xs, 48000)[1] == xs and p.vu_opens() == 0 and bytes(p.files[VU]) == MAGIC, 'kill switch: the file is never opened')


def timing_tests(ctx):
    expect = ctx.expect
    x = PEQ.tone(2400, 2, 48000)
    for delay, want in ((0.25, 250000), (0.0, 0), (0.0625, 62500)):
        p = VP(delay=delay); p.clock = 5000; af = p.start_vu(); p.play(af, x, 48000)
        e = rd(p)['es'][0]
        expect(e['due'] == 5000 * 1000 + want, f'output delay {delay} s: audible {want} us after the block was filtered')
    for what, mk in (('negative', lambda p: p.set_delay(-0.5)), ('NaN', lambda p: p.set_delay(float('nan'))), ('a wild 99 s', lambda p: p.set_delay(99.0)), ('no output', lambda p: p.no_output())):
        p = VP(); p.clock = 7000; mk(p); af = p.start_vu(); p.play(af, x, 48000)
        expect(rd(p)['es'][0]['due'] == 7000 * 1000, f'{what}: no delay is assumed')
    p = VP(); p.clock = 100; p.setword(p.mpctx() + 8, 0); af = p.start_vu(); p.play(af, x, 48000)
    expect(rd(p)['count'] == 1, 'mpctx without an output: still measured')
    # a delay that changes: each entry has its own time; the entries are in order
    p = VP(delay=0.1); p.clock = 1000; af = p.start_vu()
    for i in range(4):
        p.clock = 1000 + 100 * i; p.play(af, x, 48000)
    es = rd(p)['es']
    expect([e['due'] // 1000 for e in es] == [1100, 1200, 1300, 1400] and all(e['dur'] == 50000 for e in es), 'one entry a block, each stamped with its own time')
    # no new blocks: the sequence and the write time stand still; a block moves them
    p = VP(); af = p.start_vu(); p.clock = 2000; p.play(af, x, 48000); a = rd(p)
    p.clock = 9000
    b = rd(p)
    expect(a['seq'] == b['seq'] == a['seq_end'] and b['now'] == a['now'] == 2000000, 'pause or stop: nothing is written, seq and now_us stay (the page sees the stall)')
    p.play(af, x, 48000); c = rd(p)
    expect(c['seq'] == a['seq'] + 1 and c['now'] == 9000000, 'a new block: seq + 1 and now_us moves')
    # a new stream (REINIT) is a new sequence number with the new rate and channels
    af2 = p.open(); p.reinit(af2, 44100, nch=1)
    d = rd(p)
    expect(d['seq'] > c['seq'] and d['rate'] == 44100 and d['ch'] == 1 and d['es'] == c['es'], 'a stream starts: seq moves, the header has its rate and channels, the earlier entries stay')


def merge_tests(ctx):
    expect = ctx.expect
    # short blocks (128 frames, 2.67 ms) join into entries of at least 10 ms: four blocks make one
    x = PEQ.tone(128 * 40, 2, 48000, freqs=(440.0,), amp=0.5)
    p = VP(); p.clock = 1000; af = p.start_vu()
    for i in range(40):
        p.clock = 1000 + i * 2.6667; p.clock = int(p.clock); p.play(af, x[256 * i:256 * (i + 1)], 48000)
    r = rd(p); es = r['es']
    expect(len(es) == 10 and all(e['frames'] == 512 and e['dur'] == 10664 for e in es), f'40 blocks of 128 frames: 10 entries of 512 frames ({len(es)} entries, {es[0]["frames"]} frames)')
    ok = all(close(e['pk'][c], stats(x[1024 * k:1024 * (k + 1)], 2, c)[0]) and close(e['sq'][c], stats(x[1024 * k:1024 * (k + 1)], 2, c)[1], 1e-4) for k, e in enumerate(es) for c in (0, 1))
    expect(ok, 'a merged entry: the peak is the largest and the sums of squares add')
    # a gap (a pause, a seek) starts a new entry instead of stretching one
    p = VP(); p.clock = 1000; af = p.start_vu(); y = x[:256]
    p.play(af, y, 48000); p.clock = 1500; p.play(af, y, 48000)
    expect(rd(p)['count'] == 2, 'blocks 500 ms apart are two entries')
    # a new stream does not merge into the last entry of the old one
    p = VP(); p.clock = 1000; af = p.start_vu(); p.play(af, y, 48000); af2 = p.start(48000); p.play(af2, y, 48000)
    expect(rd(p)['count'] == 2, 'a new stream opens its own entry')
    # the ring wraps: 64 entries kept, the newest last
    p = VP(); af = p.start_vu(); big = PEQ.tone(960, 2, 48000, amp=0.1)
    for i in range(70):
        p.clock = 1000 + 25 * i; p.play(af, [v * (1 + i / 100) for v in big], 48000)
    r = rd(p)
    expect(r['count'] == RING and r['head'] == 69 % RING and [e['due'] // 1000 for e in r['es']] == [1000 + 25 * i for i in range(6, 70)], 'a ring of 64 entries: the oldest six dropped, entries in order, head at the newest')
    expect(r['seq'] == r['seq_end'] and r['seq'] == 70 + 1, f'seq counts every write (the stream note and 70 blocks: {r["seq"]})')


def art_tests(ctx):
    """tools/vu_art.py without the page: the layout's sanity, the VU -> angle law, the needle's dirty rectangles, and the installed pictures (their sizes, and that the
    built ones hold the generator's pixels)."""
    expect = ctx.expect
    wins, ok = A.WINDOWS, True
    for m in (0, 1):
        w = wins[m]; b = A.BOXES[m]
        ok = ok and (w[2] - w[0], w[3] - w[1]) == (A.DIAL_W, A.DIAL_H) and b[0] < w[0] and b[1] < w[1] and w[2] < b[2] and w[3] < b[3]
        ok = ok and A.PIVOTS[m] == (w[0] + 143, w[1] + 180) and A.PIVOTS[m][1] > w[3]
        hx, hy = A.HOOD_AT[m]; lx, ly = A.LAMP_AT[m]
        ok = ok and w[0] <= hx and hx + 84 <= w[2] and w[1] <= hy and hy + 18 <= w[3] and w[0] <= lx and lx + 33 <= w[2] and w[1] <= ly and ly + 31 <= w[3]
    expect(ok and wins[1][1] - wins[0][1] == A.METER_DY == 162, 'two 286 x 144 windows inside their frames, the pivots 36 px below them, the hood and lamp rectangles inside the windows')
    expect(A.PIVOTS == ((160, 211), (160, 373)) and A.R0 == 20 and A.R1 == 151 and A.SCALE_R == 139, 'pivots (160, 211) and (160, 373), the needle drawn over radius 20 .. 151')
    deg = math.degrees
    expect(abs(A.frac(3) - 1) < 1e-12 and abs(A.frac(0) - 10 ** -0.15) < 1e-12 and abs(A.frac(-20) - 0.0708) < 1e-4, 'the law 10^(VU/20) / 10^(3/20): +3 VU is full sweep, 0 VU 70.8 %, -20 VU 7.1 %')
    expect(abs(deg(A.angle(3)) - 46) < 1e-9 and abs(deg(A.angle(0)) - (-46 + 2 * 46 * 0.7079)) < 0.01 and abs(deg(A.angle(99)) - (-46 + 1.03 * 92)) < 1e-9 and abs(deg(A.angle(None)) + 46) < 1e-9
           and abs(deg(A.REST) + 48.5) < 1e-9, 'the sweep is +-46 degrees, +3 VU at the end, 3 % past it at most; parked at its start, the stop 2.5 degrees before it')
    # the dirty rectangles
    res = True
    for m in (0, 1):
        w = wins[m]
        for a in (A.REST, A.PARK, A.angle(-20), A.angle(0), A.angle(3), A.angle(99)):
            r = A.needle_rect(m, a)
            res = res and w[0] <= r[0] < r[2] <= w[2] and w[1] <= r[1] < r[3] <= w[3]
        r0, r1, u = A.needle_rect(m, A.angle(-5)), A.needle_rect(m, A.angle(1)), A.move_rect(m, A.angle(-5), A.angle(1))
        res = res and u[0] <= min(r0[0], r1[0]) and u[1] <= min(r0[1], r1[1]) and u[2] >= max(r0[2], r1[2]) and u[3] >= max(r0[3], r1[3])
    expect(res, 'needle_rect stays in the window at the rest and the sweep ends; move_rect holds both ends')
    # the reference needle: it writes only inside its rectangle, and it is dark on the axis and on the shadow side
    base = Image.new('RGBA', (A.W, A.H), (0xE0, 0xD0, 0xB0, 255)); im = base.copy(); a = A.angle(-2.4)
    A.draw_needle(im, 0, a); r = A.needle_rect(0, a)
    diff = ImageChops.difference(im, base).getbbox(alpha_only=False)
    expect(diff is not None and r[0] <= diff[0] and r[1] <= diff[1] and diff[2] <= r[2] and diff[3] <= r[3], 'the needle changes pixels only inside its dirty rectangle')
    px, py = A.PIVOTS[0]; mid = (px + 100 * math.sin(a), py - 100 * math.cos(a)); c = im.getpixel((int(mid[0]), int(mid[1])))
    expect(c[0] < 0x80, f'the needle is dark on its axis (r 100: {c})')
    # the pictures
    imgs = A.images()
    size = dict(base=(320, 480), keys=(286, 58), hood=(84, 18))
    want = {A.FACE_ART[f][k]: s for f in A.FACES for k, s in size.items()} | {'vu_lamp': (33, 31)}
    expect(A.FACES == ('blue', 'cream', 'olive', 'glass') and {n: im.size for n, im in imgs.items()} == want and tuple(imgs) == A.NAMES and len(A.NAMES) == 13,
           'four faces (Blue the default), each a base, a key sheet and a hood, and the one lamp: 13 pictures and their sizes')
    expect(all(imgs[A.FACE_ART[f][k]].getchannel('A').getextrema() == (255, 255) for f in A.FACES for k in ('base', 'keys')), 'every base and key sheet is opaque')
    shaped = [imgs[A.FACE_ART[f]['hood']].getchannel('A') for f in A.FACES] + [imgs['vu_lamp'].getchannel('A')]
    expect(all(a.getextrema()[1] == 255 and a.getpixel((0, 0)) == 0 for a in shaped), 'the hoods and the lamp are shaped: transparent at the corners, opaque inside')
    same = all(ImageChops.difference(asset_image(n), im).getbbox(alpha_only=False) is None for n, im in imgs.items())
    expect(same, 'the built pictures hold the generator\'s pixels')


# =============================================================================================================================================================
# The page (patch/vupage.c, tools/pod_ui.py build_vu_page, docs/modules/vu.md)
UI = os.path.join('rootfs', 'release/assets/default/raw/ui/m1plus_vu.bin')
EVT_DOWN, EVT_MOVE, EVT_UP, EVT_ABORT = O['EVT_POINTER_DOWN'], O['EVT_POINTER_MOVE'], O['EVT_POINTER_UP'], O['EVT_POINTER_ABORT']
EVT_BG, EVT_FG, EVT_DESTROY, EVT_PAINT = O['EVT_WINDOW_TO_BG'], O['EVT_WINDOW_TO_FG'], O['EVT_DESTROY'], O['EVT_AFTER_PAINT']
WIN = 0x24200000
SYSBAR = pod.DATA['SYSTEM_BAR'][0]
OUT = os.path.join(ROOT, 'out', 'preview')
LABELS = ('vu_title', 'vu_artist', 'vu_times', 'vu_status')
K_NONE, K_CLOSE, K_PREV, K_PLAY, K_NEXT, K_BODY, K_FACE, K_ROTATE, K_HOLD = range(9)
OFF_M, SIZE_M = 136, 112  # patch/vupage.c: the offset of vu.m[] in the page's state, and sizeof(vp_meter): x, v, tgt, ad (doubles), drawn, r[4], lit, lvl, lvl_drawn, until, (pad), mk, mkd (doubles), hold, mk_drawn, mr[4]
OFF_FACE = 2516           # vu.face, vu.nohold; vu.output just before them
FULL = 10 ** (-11 / 20)   # the rms at +3 VU with the reference pinned at -14 dBFS rms (the default of every test but the auto level's: VUM.pin)
FS = 10 ** (-0.1 / 20)    # the PEAK lamp always lights from here, -0.1 dBFS (digital full scale)
REF0, REF_MIN, REF_MAX = -12.0, -24.0, -6.0   # the reference (dBFS rms at 0 VU): the start value on page open and the clamps
LT = lambda ref: 10 ** ((ref - 3) / 10)       # the long-term power that gives the reference ref (ref = lt + 3 dB)


def lamp_at(ref): return 10 ** ((ref + 8) / 20)   # the PEAK lamp's relative threshold: 8 dB above 0 VU
TICK_MAX = 1500000        # instructions of the heaviest tick: the Vinyl page's playing-tick budget (2.3 M per 50 ms, test/pod/vinyl.py motion_tests) at VU_TICK_MS, 2.3 M x 33 / 50
TOL_MAX, TOL_MANY = 2, 0  # the C frame against the reference renderer: no channel off by more than TOL_MAX, at most TOL_MANY channels off by more than 2


def deg(a): return math.degrees(a)


def ang(rms):
    """The needle's angle for an rms: tools/vu_art.py's law (linear in the voltage), written out."""
    return -A.SWEEP + min(1.03, rms / FULL) * 2 * A.SWEEP



def entry(due, dur, rms=(0.1, 0.1), peak=None, rate=48000):
    frames = int(dur * rate / 1e6)
    peak = peak or (min(1.0, rms[0] * 1.5), min(1.0, rms[1] * 1.5))
    return dict(due=due, dur=dur, frames=frames, pk=peak, sq=(rms[0] ** 2 * frames, rms[1] ** 2 * frames))


def record(es, now, rate=48000, ch=2, seq=5, seq_end=None, magic=MAGIC):
    ring = bytearray(ENTRY * RING)
    for i, e in enumerate(es): struct.pack_into('<qiiffff', ring, ENTRY * i, e['due'], e['dur'], e['frames'], e['pk'][0], e['pk'][1], e['sq'][0], e['sq'][1])
    return magic + struct.pack('<iiiiiiq', seq, rate, ch, len(es), len(es) - 1, 0, now) + bytes(ring) + struct.pack('<ii', seq if seq_end is None else seq_end, 0)


class VUM(Machine):
    """The machine plus what the page calls that the shared mocks do not know (as test/pod/vinyl.py's VM): the player, the playing time, the quick clicks, the status bar, the invalidate; and the
    level file (fopen / fread / fwrite / fclose / unlink of VU_FILE answered on `vufile`) and the monotonic clock (`mono_us`, in step with time_now_ms)."""
    def __init__(self):
        super().__init__()
        self.status, self.pt, self.cmds, self.rects = 2, None, [], []
        self.window = WIN
        self.load_image = 0
        self.canvas = self.alloc(0x80)
        for w in ('vu_view', 'label_volume') + LABELS: Machine.widget(self, w)
        self.setword(SYSBAR, self.alloc(0x80))
        self.volume = '42'
        self.wall = 1800000000 + 13 * 3600 + 7 * 60
        self.tz = 8 * 3600
        self.mock_ms = 1000
        self.mono_us = 5000000000
        self.vufile, self.vh, self.feed, self.log = None, {}, None, []
        self.fail_bitmap_lock = None
        self.mark_fail = False   # True: VU_FILE cannot be created (fopen "wb" answers NULL)
        self.info = dict(bitrate=915000, rate=44100, fmt='FLAC', bits=16)   # mclGetInfo's record (test/pod/tape.py TM); None: the player has no stream yet
        self.pin = -14.0   # the reference every call of the page's look is made at (dBFS rms at 0 VU; None: the page's automatic level runs)
        self.view = self.widgets['vu_view']
        win = self.alloc(0x80)
        for off, v in ((0, 0), (4, 0), (8, 320), (0xc, 480), (0x44, 0)): self.setword(win + off, v)
        for off, v in ((0, 0), (4, 0), (8, 320), (0xc, 480), (0x44, win)): self.setword(self.view + off, v)
        self.images = {n: (im.width, im.height, im.tobytes()) for n, im in ((n, asset_image(n)) for n in A.NAMES)}
        for n in ('mclGetPlayStatus', 'playpause_quick_click', 'next_quick_click', 'prev_quick_click', 'get_playtimeandlength', 'widget_get_text', 'time_now_ms', 'reset_atmosphereled_rgb', 'mclGetInfo'):
            self.handlers[pod.FUNCTIONS[n][2]] = n
        for n in ('sba_rec_track', 'sba_rec_cover'): self.handlers[PSYMS[n]] = n

    def set_ref(self, ref):
        """The page's reference level (vp_lv: lt, peg, fast) set to the reference ref dBFS, the quick-rise state cleared."""
        self.u.mem_write(PSYMS['vp_lv.0'], struct.pack('<dii', LT(ref), 0, 0))

    def ref(self):
        lt, peg, fast = struct.unpack('<dii', bytes(self.u.mem_read(PSYMS['vp_lv.0'], 16)))
        return 10 * math.log10(lt) + 3

    def lv(self):
        return struct.unpack('<dii', bytes(self.u.mem_read(PSYMS['vp_lv.0'], 16)))

    def call(self, addr, *a, **k):
        if self.pin is not None and addr in (PSYMS['vp_tick'], PSYMS['vp_first'], PSYMS['vp_on_touch']): self.set_ref(self.pin)
        return super().call(addr, *a, **k)

    def reading(self, i, key='tgt'):
        """The VU a needle's target (or its angle: key 'x') stands for at the page's present reference: the angle is linear in the voltage, +3 VU at the end of the sweep."""
        f = (self.needle(i)[key] + A.SWEEP) / (2 * A.SWEEP)
        return 3 + 20 * math.log10(f) if f > 1e-9 else -99.0

    def _hook(self, u, address, size, _):
        name = self.handlers.get(address, '')
        a0, a1, a2, a3 = (u.reg_read(r) for r in (UC_MIPS_REG_A0, UC_MIPS_REG_A1, UC_MIPS_REG_A2, UC_MIPS_REG_A3))
        ret = None
        if name == self.fail_bitmap_lock: ret = 0
        elif name == 'mclGetPlayStatus': ret = self.status
        elif name == 'reset_atmosphereled_rgb': self.calls.append(('reset_atmosphereled_rgb',)); ret = 0
        elif name == 'mclGetInfo':
            i = self.info or dict(bitrate=0, rate=0, fmt='', bits=0)
            self.u.mem_write(a0, struct.pack('<iiii32si', i['bitrate'], i['rate'], 0, 0, i['fmt'].encode(), i['bits'])); ret = 1
        elif name == 'sba_rec_track': ret = self.cstr('')
        elif name == 'sba_rec_cover': ret = 0xffffffff
        elif name == 'time_now_ms': ret = self.mock_ms
        elif name == 'clock_gettime':
            self.log.append(('clock_gettime', a0))
            if a0 != 1: ret = 0xffffffff
            else: self.setword(a1, self.mono_us // 1000000); self.setword(a1 + 4, self.mono_us % 1000000 * 1000); ret = 0
        elif name == 'fopen' and self.read_cstr(a0) == VU:
            mode = self.read_cstr(a1); self.calls.append(('fopen', VU, mode)); self.log.append(('fopen', mode))
            made = 'w' not in mode or not self.mark_fail
            if 'w' in mode and made: self.vufile = bytearray()
            ret = 0
            if made and self.vufile is not None: ret = self.alloc(4); self.vh[ret] = 0
        elif name in ('fread', 'fwrite', 'fclose', 'fseek') and (a0 if name in ('fclose', 'fseek') else a3) in self.vh:
            h = a0 if name in ('fclose', 'fseek') else a3
            if name == 'fread':
                chunk = bytes(self.vufile[self.vh[h]:self.vh[h] + a1 * a2]); self.u.mem_write(a0, chunk) if chunk else None; self.vh[h] += len(chunk); ret = len(chunk) // a1
            elif name == 'fwrite':
                chunk = bytes(self.u.mem_read(a0, a1 * a2)); self.vufile[self.vh[h]:self.vh[h] + len(chunk)] = chunk; self.vh[h] += len(chunk); self.log.append(('fwrite', chunk)); ret = len(chunk) // a1
            elif name == 'fclose': self.vh.pop(h); ret = 0
            else: ret = 0
        elif name == 'unlink' and self.read_cstr(a0) == VU:
            self.calls.append(('unlink', VU)); self.log.append(('unlink',)); self.vufile = None; ret = 0
        elif name == 'playpause_quick_click':
            self.calls.append(('playpause_quick_click',)); self.cmds.append(('playpause',)); self.status = 2 if self.status != 2 else 3; ret = 1
        elif name in ('next_quick_click', 'prev_quick_click'):
            self.calls.append((name, a1)); self.cmds.append((name[:4], self.word(a0 + 8), a1)); ret = 1
        elif name == 'get_playtimeandlength':
            if self.pt: self.setword(a0, self.pt[0]); self.setword(a1, self.pt[1])
            ret = 1 if self.pt else 0
        elif name == 'widget_get_text':   # a label the page set: its text (the landscape text reads the labels); any other widget: the volume label's
            set_ = [c[2] for c in getattr(self, 'calls_all', []) + self.calls if c[0] == 'widget_set_text_utf8' and c[1] == a0]
            t = set_[-1] if set_ and isinstance(set_[-1], str) else self.volume
            ret = self.alloc(4 * len(t) + 4); self.u.mem_write(ret, struct.pack(f'<{len(t) + 1}I', *map(ord, t), 0))
        elif name == 'widget_invalidate_force':
            self.rects.append(tuple(struct.unpack('<4i', self.u.mem_read(a1, 16))) if a1 else None)
        if ret is None: return super()._hook(u, address, size, _)
        u.reg_write(UC_MIPS_REG_V0, ret & 0xffffffff)
        u.reg_write(UC_MIPS_REG_PC, u.reg_read(UC_MIPS_REG_RA))

    def playing(self, title='Midnight City', artist='M83', album='Hurry Up', pos=200, length=243, path='/mnt/mmc/m/midnight.flac'):
        self.play([self.record(album=album, artist=artist, path=path, title=title, name=os.path.basename(path))], 0)
        self.pt = (pos, length)

    def open(self):
        self.calls = []
        return self.call(PSYMS['vupage_open'], count=60000000) & 0xffffffff

    def open_idle(self):
        self.calls = []
        return self.call(PSYMS['vupage_open_idle'], count=60000000) & 0xffffffff

    def first(self):
        self.calls = []; self.rects = []
        self.call(PSYMS['vp_first'], a0=0, count=400000000)

    def signal(self, left, right=None, pl=None, pr=None):
        """The player writes a block every tick from now on: rms left / right (None: no signal), peaks (default 1.5 x rms)."""
        right = left if right is None else right
        self.feed = None if left is None else (left, right, None if pl is None else (pl, pl if pr is None else pr))

    def write_feed(self):
        l, r, pk = self.feed
        self.vufile = bytearray(record([entry(self.mono_us - 50000, 100000, (l, r), pk)], self.mono_us))

    def tick(self, ms=50):
        self.mock_ms += ms; self.mono_us += ms * 1000
        if self.feed and self.vufile is not None: self.write_feed()
        self.calls = []; self.rects = []
        self.call(PSYMS['vp_tick'], a0=0, count=400000000)

    def paint(self):
        ev = self.paint_event()
        self.blits = []
        self.call(PSYMS['vp_on_paint'], a0=0, a1=ev, count=2000000)
        return list(self.blits)

    def frame(self):
        """The picture shown: the landscape image while there is one (vu.output), else the portrait frame (vu.frame)."""
        data, w, h = self.bitmaps[self.word(PSYMS['vu'] + OFF_FACE - 4) or self.word(PSYMS['vu'] + 24)]
        return Image.frombytes('RGBA', (w, h), bytes(self.u.mem_read(data, w * h * 4)))

    def needle(self, i):
        at = PSYMS['vu'] + OFF_M + SIZE_M * i
        x, v, tgt, ad = struct.unpack('<4d', bytes(self.u.mem_read(at, 32)))
        drawn, *r = struct.unpack('<5i', bytes(self.u.mem_read(at + 32, 20)))
        lit, lvl, lvl_drawn = struct.unpack('<3i', bytes(self.u.mem_read(at + 52, 12)))
        mk, mkd, hold, mk_drawn, *mr = struct.unpack('<2d6i', bytes(self.u.mem_read(at + 72, 40)))
        return dict(x=x, v=v, tgt=tgt, ad=ad, drawn=drawn, r=tuple(r), lit=lit, lvl=lvl, lvl_drawn=lvl_drawn, mk=mk, mkd=mkd, hold=hold, mk_drawn=mk_drawn, mr=tuple(mr))

    def face(self):
        """(vu.face, vu.nohold)."""
        return struct.unpack('<2i', bytes(self.u.mem_read(PSYMS['vu'] + OFF_FACE, 8)))

    def unkick(self):
        """The needles' opening kick taken away (speed 0), so a test can start from a still needle."""
        for i in (0, 1): self.u.mem_write(PSYMS['vu'] + OFF_M + SIZE_M * i + 8, struct.pack('<d', 0.0))

    def text_of(self, name):
        t = [c[2] for c in self.calls_all if c[0] == 'widget_set_text_utf8' and c[1] == self.widgets[name]]
        return t[-1] if t else None

    def ptr(self, kind, x, y, t=0):
        e = self.alloc(0x30); self.u.mem_write(e, bytes(0x30))
        self.setword(e, {'down': EVT_DOWN, 'move': EVT_MOVE, 'up': EVT_UP, 'abort': EVT_ABORT}[kind]); self.setword(e + 8, t); self.setword(e + 0x18, x); self.setword(e + 0x1c, y)
        self.calls = []; self.rects = []
        return self.call(PSYMS['vp_on_touch'], a0=0, a1=e, count=200000000)

    def gesture(self, a, b, t=1000):
        calls = []
        self.ptr('down', *a, t); calls += self.calls
        for i in range(1, 4):
            self.ptr('move', a[0] + (b[0] - a[0]) * i // 4, a[1] + (b[1] - a[1]) * i // 4, t + 20 * i); calls += self.calls
        self.ptr('up', *b, t + 100); self.calls = calls + self.calls
        return list(self.calls)


def machine(playing=True, status=2, pin=-14.0, h24=1, **kw):
    m = VUM(); m.status = status; m.pin = pin; m.u.mem_write(pod.DATA['TIME_24H'][0], bytes([h24]))   # 24-Hour Time (stock's byte; the tests' clocks are 24 h unless they say)
    if playing: m.playing(**kw)
    return m


def opened(settle=False, kick=False, **kw):
    """The page open and drawn once (the opening kick taken off the needles unless kick: tests that start from a still needle)."""
    m = machine(**kw)
    assert m.open() == 0
    m.timers = []
    m.calls_all = []
    m.first(); m.calls_all += m.calls
    if not kick: m.unkick()
    return m


_REF = {}
def reference(vu, peak=(False, False), playing=True, mark=(None, None), face='blue', hold=True, drawn=None):
    """tools/vu_art.py compose (the generator's own pictures, the reference needle) for needles at the levels vu (dB; None: parked), lamps lit as peak says, drag pointers at
    mark (dB; None: not shown), the face and the peak-hold key's state. drawn: a page whose needles and drag pointers are drawn where it drew them (vu and mark unused)."""
    at = None if drawn is None else (tuple(drawn.needle(i)['ad'] for i in (0, 1)), tuple(drawn.needle(i)['mkd'] if drawn.needle(i)['mk_drawn'] else None for i in (0, 1)))
    key = (tuple(vu), tuple(peak), playing, tuple(mark), face, hold, at)
    if key not in _REF:
        if 'imgs' not in _REF: _REF['imgs'] = A.images()
        f = dict(playing=playing, vu=list(vu), peak=list(peak), mark=list(mark), face=face, hold=hold)
        if at: f.update(at=at[0], mark_at=at[1])
        _REF[key] = A.compose(f, _REF['imgs'])
    return _REF[key]


def marks(m):
    """The drag pointers as the page drew them, as levels in VU for reference (None: not drawn)."""
    out = []
    for i in (0, 1):
        n = m.needle(i); f = (n['mkd'] + A.SWEEP) / (2 * A.SWEEP)
        out.append(3 + 20 * math.log10(f) if n['mk_drawn'] and f > 0 else None)
    return tuple(out)


def vu_of(rms, ref=-14.0): return 20 * math.log10(rms) - ref


def compare(a, b, box=None):
    """(the largest channel difference, the number of channels that differ by more than 2) of two RGBA frames, over `box` (default all)."""
    d = ImageChops.difference(a.convert('RGB'), b.convert('RGB'))
    if box: d = d.crop(box)
    h = d.histogram()
    big = sum(sum(h[256 * c + 3:256 * (c + 1)]) for c in range(3))
    top = max((i for c in range(3) for i in range(256) if h[256 * c + i]), default=0)
    return top, big


def side():
    import preview_icons as PI
    return PI.Side(WORK, True)


def dump(m, name, f):
    """out/preview/vu-emu-<name>.png: the emulated frame with the labels' text drawn as the AWTK labels draw it."""
    os.makedirs(OUT, exist_ok=True)
    im = m.frame().convert('RGBA')
    A.text(side(), im, f)
    im.convert('RGB').save(os.path.join(OUT, f'vu-emu-{name}.png'))


def settle(m, n=60, ms=10):
    for _ in range(n): m.tick(ms)


def page_tests(ctx):
    """The asset, the open and close, the mark."""
    expect = ctx.expect
    tree = awtk_ui.parse(open(os.path.join(WORK, UI), 'rb').read())
    expect(tree.name == 'm1plus_vu_page' and tree.get('fullscreen') == 'true', 'the window is fullscreen (480 px, the status bar not drawn)')
    by = {w.name: w for w in tree.walk() if w.name}
    v = by['vu_view']
    expect((v.x, v.y, v.w, v.h) == (0, 0, 320, 480) and v.get('sensitive') != 'false' and v.get('visible') != 'false' and tree.children[0] is v, 'vu_view is the whole window, first, and takes the touches')
    for name, field, dx in (('vu_title', 'title', 0), ('vu_artist', 'artist', 0), ('vu_times', 'times', 0), ('vu_status', 'status', 0)):
        w = by[name]; x, y, bw, bh = A.label_box(field); t = A.TEXT[field]
        expect(w.type == 'hscroll_label' and (w.x, w.y, w.w, w.h) == (x + dx, y, bw, bh) and w.get('sensitive') == 'false' and w.get('ellipses') == 'true' and w.get('only_parent_focus') == 'true'
               and w.get('style:normal:font_size') == str(t['px']) and w.get('style:normal:text_color') == '#%02X%02X%02X' % t['rgb'], f'{name}: an insensitive, non-scrolling label with an ellipsis at {(x + dx, y, bw, bh)}, {t["px"]} px')
    expect('vu_title2' not in by and by['vu_title'].get('style:normal:font_name') is None, 'no twin label; the title\'s font is the payload\'s to set (ly_title_face)')
    expect(by['label_title'].get('visible') == 'false' and by['label_title'].get('sensitive') == 'false' and by['label_title'].get('tr_text') == 'VU Meter Mode', 'label_title (hidden) carries the page\'s name')
    root = asset_tree(os.path.join(WORK, UI)); root.h = 480
    for x, y in ((160, 240), (5, 5), (246, 449), (30, 367), (315, 475)):
        expect(stock_target(Machine(), root, x, y)[-1] == 'vu_view', f'a touch at ({x}, {y}) reaches vu_view (the labels are insensitive)')
    order = pod_pages.PAGE_ORDER
    expect(order.index('m1plus_vu') == order.index('m1plus_general') - 1 and pod_pages.PAGES[pod_pages.page_index('m1plus_vu')] is pod_pages.VU_PAGE, 'the page sits just before General in PAGE_ORDER (the pages pinned from the end keep their places)')
    # opens, the mark
    m = machine(); m.vufile = None
    expect(m.open() == 0 and ('window_open', 'm1plus_vu') in m.calls, 'the page opens')
    expect(m.vufile == bytearray(MAGIC) and ('fopen', VU, 'wb') in m.calls and ('fwrite', MAGIC) in m.log, f'open creates the mark: VU_FILE holding just VU_MAGIC ({bytes(m.vufile)})')
    on = {(a, e) for _, a, e, f, x in (c for c in m.calls if c[0] == 'widget_on')}
    expect(on == {(m.view, EVT_DOWN), (m.view, EVT_UP), (m.view, EVT_ABORT), (m.view, EVT_PAINT), (WIN, EVT_DESTROY), (WIN, EVT_BG), (WIN, EVT_FG)}, 'the view takes down, up, abort and its paint; the window its three events')
    expect(len(m.bitmaps) == 5 and m.names().count('timer_add') == 1 and ('timer_add', PSYMS['vp_first'], O['VN_FIRST_MS']) in m.calls, 'five bitmaps (frame, base, keys, hood, lamp); one 50 ms one-shot')
    m.vufile = bytearray(record([entry(1, 1)], 2))
    expect(m.open() == 0 and 'window_open' not in m.names() and bytes(m.vufile) == record([entry(1, 1)], 2), 'opening again while it is up does nothing (the record is not touched)')
    # the mark's reader: the player's own check (patch/vu.c vu_open) accepts what the page wrote
    m = machine(); m.open(); w = m.vufile
    expect(len(w) == 8 and bytes(w) == MAGIC and VU == '/tmp/m1plus-vu', 'the mark is exactly what the player\'s check reads: 8 bytes, "M1VU001" and its NUL, on tmpfs')
    # close: destroy unlinks it; another window's destroy does not
    m.timers = []; m.first()
    fn, cx = m.bound[(WIN, EVT_DESTROY)]
    m.calls = []; m.call(fn, a0=WIN + 8, a1=0)
    expect(m.vufile is not None and 'bitmap_destroy' not in m.names(), 'another window\'s destroy leaves the page and its mark alone')
    m.calls = []; m.call(fn, a0=cx, a1=0)
    expect(m.vufile is None and ('unlink', VU) in m.calls and m.names().count('bitmap_destroy') == 5 and len(m.bitmaps) == 0, 'destroy: the mark is unlinked, the five bitmaps freed')
    m.timers = []; m.calls = []
    expect(m.open() == 0 and m.vufile == bytearray(MAGIC) and ('window_open', 'm1plus_vu') in m.calls, 'the state is clean: it opens again and makes the mark again')
    # a failed open leaves no mark
    for what, mk in (('a window that will not open', lambda m: m.windows.update({'m1plus_vu': 0})), ('no vu_view', lambda m: m.widgets.pop('vu_view')), ('a picture that will not load', lambda m: setattr(m, 'load_image', 1)),
                     ('no memory', lambda m: setattr(m, 'bitmap_ok', False))):
        m = machine(); mk(m)
        expect(m.open() == 0xffffffff and m.vufile is None and len(m.bitmaps) == 0 and 'timer_add' not in m.names(), f'{what}: -1, no mark, nothing allocated')
    for n in ('vu_base_blue', 'vu_keys_blue', 'vu_hood_blue', 'vu_lamp'):
        m = machine(); m.images[n] = (10, 10, bytes(400))
        expect(m.open() == 0xffffffff and m.vufile is None and len(m.bitmaps) == 0 and 'navigator_back' in m.names(), f'{n} of another size is refused, every bitmap freed, no mark')
    for n in ('vu_base', 'vu_keys_olive', 'vu_hood_glass'):
        m = machine(); m.images[n] = (10, 10, bytes(400))
        expect(m.open() == 0 and len(m.bitmaps) == 5 and m.face() == (0, 0), f'a bad {n} (another face\'s) is not read at open: the default face opens')
    m = machine(); m.fs['/mnt/data/m1plus/vu-view'] = b'2\n'; m.images['vu_keys_olive'] = (10, 10, bytes(400))
    expect(m.open() == 0 and len(m.bitmaps) == 5 and m.face() == (0, 0) and m.props.get((m.widgets['vu_title'], 'style:normal:text_color')) == '#EEEEEE',
           'the saved face (Field Olive) with a bad picture: the page opens on the default face, its replacement freed')
    # a stale mark and the boot
    m = machine(); m.vufile = bytearray(record([entry(1, 1)], 2)); m.call(PSYMS['vupage_boot'], count=100000)
    expect(m.vufile is None and ('unlink', VU) in m.calls, 'demo start: a mark (and record) left by an earlier run is unlinked')
    HM = sibling('home')
    m = Machine(); m.fs = {}; HM.boot(m)
    expect(('unlink', VU) in m.calls, 'home_boot, the existing boot hook, calls it')
    # the idle-opened variant
    m = machine(status=3); expect(m.open_idle() == 0 and m.vufile == bytearray(MAGIC), 'the idle open makes the mark too')


def level_tests(ctx):
    """The record the page reads: which entry is audible, what parks the needles, and the needle's target."""
    expect = ctx.expect
    # a signal: the needles go to the law's angles
    for left, right in ((0.1995, 0.0200), (0.2818, 0.5), (0.0, 0.05), (0.6, 0.1)):
        m = opened(); m.signal(left, right); settle(m, 150, 10)
        n0, n1 = m.needle(0), m.needle(1)
        expect(abs(n0['x'] - ang(left)) < 1e-6 and abs(n1['x'] - ang(right)) < 1e-6 and abs(n0['ad'] - n0['x']) < math.radians(0.05) + 1e-9,
               f'rms {left} / {right}: the needles settle at {deg(ang(left)):.2f} / {deg(ang(right)):.2f} degrees ({deg(n0["x"]):.2f} / {deg(n1["x"]):.2f}); 0 VU (rms {10 ** (-14 / 20):.4f}) is at {deg(A.angle(0)):.2f}')
    expect(abs(ang(10 ** (-14 / 20)) - A.angle(0)) < 1e-9 and abs(ang(FULL) - A.angle(3)) < 1e-9 and abs(ang(10 ** (-34 / 20)) - A.angle(-20)) < 1e-9 and abs(ang(1.0) - A.angle(99)) < 1e-9, 'the page\'s law is vu_art.angle: 0 VU = -14 dBFS rms, +3 VU the end, -20 VU, over +3 stops 3 % past the end')
    # the rms is sqrt(sumsq / frames) of the entries audible since the last tick
    m = opened(); t = m.mono_us + 50000
    m.mock_ms += 50; m.mono_us = t
    m.vufile = bytearray(record([entry(t - 90000, 40000, (0.9, 0.9)), entry(t - 50000, 50000, (0.05, 0.2))], t))   # the loud one ended before the window; the current ones
    m.calls = []; m.call(PSYMS['vp_tick'], a0=0, count=400000000)
    expect(abs(m.needle(0)['tgt'] - ang(0.05)) < 1e-5 and abs(m.needle(1)['tgt'] - ang(0.2)) < 1e-5, 'an entry that ended before the window is not looked at: the audible one gives the target')
    m.mock_ms += 50; m.mono_us += 50000; t = m.mono_us
    m.vufile = bytearray(record([entry(t - 40000, 20000, (0.3, 0.3)), entry(t - 20000, 20000, (0.1, 0.1)), entry(t + 30000, 20000, (0.9, 0.9))], t))
    m.call(PSYMS['vp_tick'], a0=0, count=400000000)
    want = math.sqrt((0.3 ** 2 * 960 + 0.1 ** 2 * 960) / 1920)
    expect(abs(m.needle(0)['tgt'] - ang(want)) < 1e-4, f'two entries audible in the tick\'s window: their sums of squares and frames added ({want:.4f}); an entry not yet audible is ignored')
    # parked: no signal
    def parked(what, mk, after=None):
        m = opened(); m.signal(0.1995); settle(m, 150, 10)
        up = abs(m.needle(0)['x'] - A.angle(0)) < 1e-3
        mk(m)
        settle(m, 150, 10)
        if after: after(m)
        n = m.needle(0)
        expect(up and abs(n['x'] - A.PARK) < 1e-6 and abs(m.needle(1)['x'] - A.PARK) < 1e-6 and n['tgt'] == A.PARK, f'{what}: the needles fall back to park ({deg(A.PARK):.1f} degrees, {deg(n["x"]):.2f})')
        return m
    parked('the player writes nothing more (paused, stopped, no new block)', lambda m: m.signal(None))
    parked('rate 0 (DSD, a special format)', lambda m: (m.signal(None), setattr(m, 'vufile', bytearray(record([entry(m.mono_us - 50000, 100000, (0.3, 0.3))], m.mono_us, rate=0, ch=0))), setattr(m, 'mono_us', m.mono_us)))
    parked('the kill switch (only the mark in the file)', lambda m: (m.signal(None), setattr(m, 'vufile', bytearray(MAGIC))))
    parked('no file at all', lambda m: (m.signal(None), setattr(m, 'vufile', None)))
    parked('a wrong magic', lambda m: (m.signal(None), setattr(m, 'vufile', bytearray(b'M1VU000\0' + bytes(2088)))))
    parked('a stalled record: now_us older than VU_STALL_MS although its entry still covers now', lambda m: (m.signal(None), setattr(m, 'vufile', bytearray(record([entry(m.mono_us - 50000, 3000000, (0.3, 0.3))], m.mono_us - 600000)))))
    m = opened(); m.signal(0.3); settle(m, 30, 10); m.status = 3
    m.tick(10)
    expect(m.needle(0)['tgt'] == A.PARK, 'a known paused player: parked at once, with a fresh record')
    settle(m, 150, 10)
    expect(abs(m.needle(0)['x'] - A.PARK) < 1e-6, 'and the needles fall there')
    m.status = 2; m.tick(10); m.tick(10)
    expect(abs(m.needle(0)['tgt'] - ang(0.3)) < 1e-5, 'resumed: the needle follows the record again')
    # a torn read keeps what the page knew: seq != seq_end on every read
    m = opened(); m.signal(0.2); settle(m, 30, 10); a = m.needle(0)['tgt']
    m.signal(None); m.mono_us += 10000; m.mock_ms += 10
    m.vufile = bytearray(record([entry(m.mono_us - 50000, 100000, (0.05, 0.05))], m.mono_us, seq=7, seq_end=8))
    m.calls = []; m.call(PSYMS['vp_tick'], a0=0, count=400000000)
    expect(m.needle(0)['tgt'] == a and len([c for c in m.calls if c[:2] == ('fopen', VU)]) == 3, 'a record that never reads consistent (seq 7, seq_end 8): three tries, then the last target is kept')
    # the clock is the monotonic one: clock_gettime(CLOCK_MONOTONIC) once a tick
    expect(m.log.count(('clock_gettime', 1)) >= 1 and all(c[1] == 1 for c in m.log if c[0] == 'clock_gettime'), 'CLOCK_MONOTONIC (1) is the clock asked')
    # nothing playing: the record is not even opened
    m = opened(playing=False, status=3); m.signal(0.3); m.tick(50)
    expect(m.needle(0)['tgt'] == A.PARK, 'nothing playing: parked')


def step_tests(ctx):
    """The needle's step response."""
    expect = ctx.expect
    m = opened(); m.signal(0.2818); m.tick(1)
    x0, tg = A.PARK, ang(0.2818)
    fr = []
    for i in range(1, 100): m.tick(10); fr.append((m.needle(0)['x'] - x0) / (tg - x0))
    t99 = next(i for i, f in enumerate(fr) if f >= 0.99) + 1
    over = max(fr) - 1
    expect(280 <= t99 * 10 + 1 <= 320, f'a step to +3 VU: 99 % reached at {t99 * 10 + 1} ms (the aim is 300)')
    expect(0.004 <= over <= 0.016, f'overshoot {over * 100:.2f} % (the aim is about 1 %)')
    expect(abs(fr[-1] - 1) < 1e-3 and all(f < 1.02 for f in fr), 'and it settles on the target')
    # the real elapsed time: the same 500 ms in 10 ms ticks or 100 ms ticks (the cap) arrives at the same place
    a, b = opened(), opened()
    for q in (a, b): q.signal(0.1995)
    for _ in range(5): a.tick(100)
    for _ in range(50): b.tick(10)
    expect(abs(a.needle(0)['x'] - b.needle(0)['x']) < 1e-9, 'the model is stepped by the elapsed time: 5 ticks of 100 ms = 50 ticks of 10 ms')
    c = opened(); c.signal(0.1995); c.tick(1000)
    d = opened(); d.signal(0.1995); d.tick(O['VN_DT_MAX'])
    expect(abs(c.needle(0)['x'] - d.needle(0)['x']) < 1e-9, f'a tick after a stall moves things as VN_DT_MAX ({O["VN_DT_MAX"]} ms) would')
    # no signal: the same model back to park
    m = opened(); m.signal(0.2818); settle(m, 150, 10)
    m.signal(None); m.vufile = bytearray(MAGIC); m.tick(1)   # (the record stops at once: the entries of the last block would still cover 50 ms)
    x1 = m.needle(0)['x']; fr = []
    for i in range(1, 100): m.tick(10); fr.append((m.needle(0)['x'] - x1) / (A.PARK - x1))
    t99 = next(i for i, f in enumerate(fr) if f >= 0.99) + 1
    expect(280 <= t99 * 10 + 1 <= 330 and max(fr) < 1.02, f'falling to park takes the same {t99 * 10 + 1} ms to 99 %')
    # a long silence: no denormals (the tail lands), the state stands still
    settle(m, 20, 100)
    n = m.needle(0)
    expect(n['x'] == A.PARK and n['v'] == 0.0, 'parked: the needle is at park exactly, speed 0 (never a denormal tail)')


def kick_tests(ctx):
    """The needles' swing when the page opens: a kick of VP_KICK through the ballistics."""
    expect = ctx.expect
    K = 12.15
    wd = 14.05 * math.sqrt(1 - 0.826 ** 2); tp = math.atan2(wd, 0.826 * 14.05) / wd
    want = math.radians(-46 + 10 ** (-13 / 20) * 92) - A.PARK   # the -10 VU mark above park
    expect(abs(K * math.exp(-0.826 * 14.05 * tp) * math.sin(wd * tp) / wd - want) < 0.001 and abs(tp - 0.0756) < 0.0005, f'VP_KICK {K}: the peak of the damped swing is the -10 VU mark ({math.degrees(want):.1f} degrees above park) at {tp * 1000:.0f} ms')
    for path in ('open', 'open_idle'):
        m = machine(status=3); m.signal(None)
        expect(getattr(m, path)() == 0, f'{path} opens')
        m.timers = []; m.first()
        n = [m.needle(0), m.needle(1)]
        expect(all(q['x'] == A.PARK and q['mk'] == A.PARK and abs(q['v'] - K) < 1e-9 for q in n), f'{path}: both needles (and drag pointers) parked, the needles with the kick speed {K} rad/s')
        xs, drawn = [], []
        for i in range(150):
            m.tick(10); xs.append(m.needle(0)['x']); drawn.append(m.needle(1)['ad'])
            if i == 99: held = m.needle(0)
        peak = max(xs); at = (xs.index(peak) + 1) * 10
        expect(abs(peak - A.PARK - want) < 0.01 and 70 <= at <= 80, f'{path}: no signal: the needle peaks {math.degrees(peak - A.PARK):.1f} degrees above park (the -10 VU mark: {math.degrees(want):.1f}) at {at} ms')
        back = next(i for i, x in enumerate(xs) if i > 10 and x == A.PARK) * 10 + 10
        expect(back <= 1100 and min(xs) >= A.REST and min(drawn) >= A.REST and all(x == A.PARK for x in xs[back // 10:]), f'{path}: back at park at {back} ms (within 1100), never under the stop, still afterwards')
        q = m.needle(0)
        expect(q['v'] == 0.0 and q['ad'] == A.PARK and q['r'] == tuple(A.needle_rect(0, A.PARK)), f'{path}: drawn at park, speed 0 (no denormal tail)')
        expect(m.needle(1)['x'] == A.PARK, f'{path}: both meters swing')
        expect(0 <= held['mk'] - peak < 0.003 and held['mk_drawn'] and abs(held['mkd'] - held['mk']) < A.SWEEP / 900, f'{path}: the drag pointer stands at the kick\'s peak a second on ({math.degrees(held["mk"] - A.PARK):.2f} degrees above park), drawn')
        for _ in range(100): m.tick(10)
        q = m.needle(0)
        expect(q['mk'] == q['x'] == A.PARK and not q['mk_drawn'], f'{path}: then it glides down and lands on the needle, no longer drawn')
    # the kick is in the ballistics, not an animation: the speed halves the rise to a signal
    a, b = opened(kick=True), opened()
    for q in (a, b): q.signal(0.2818); q.tick(30)
    expect(a.needle(0)['x'] > b.needle(0)['x'] + 0.05, 'with a signal the kick joins the level: it rises faster than from standing')
    for _ in range(200): a.tick(10); b.tick(10)
    expect(abs(a.needle(0)['x'] - b.needle(0)['x']) < 0.001 and abs(a.needle(0)['x'] - ang(0.2818)) < 0.005, 'and ends on the same level')
    # the stop as the clamp: a fall overshoots park a little, never past the stop; one flung down stops on it
    m = opened(); m.signal(0.2818); settle(m, 100, 10); m.signal(None); m.vufile = bytearray(MAGIC)
    xs = []
    for _ in range(150): m.tick(10); xs.append(m.needle(0)['x'])
    expect(A.REST < min(xs) < A.PARK and xs[-1] == A.PARK, f'a fall to park overshoots it by {math.degrees(A.PARK - min(xs)):.2f} degrees, never to the stop, and settles on park')
    m = opened(); m.u.mem_write(PSYMS['vu'] + OFF_M + 8, struct.pack('<d', -20.0)); xs = []
    for _ in range(150): m.tick(10); xs.append(m.needle(0)['x'])
    expect(0 <= min(xs) - A.REST < 1e-3 and xs[-1] == A.PARK, f'a needle flung down stops on the stop (-48.5 degrees; {math.degrees(min(xs)):.3f} at the first look) and comes back to park')


def lamp_tests(ctx):
    expect = ctx.expect
    # the reference pinned at -20 dBFS: the lamp is 8 dB above 0 VU, -12 dBFS (0.251)
    thr = lamp_at(-20.0)
    expect(abs(thr - 10 ** (-12 / 20)) < 1e-12 and abs(FS - 0.98855) < 1e-5, f'the lamp rule at ref -20: ref + 8 dB = -12 dBFS ({thr:.4f}); always from -0.1 dBFS ({FS:.5f})')
    m = opened(pin=-20.0); m.signal(0.1, 0.1, 0.2, 0.2); settle(m, 5, 10)
    expect(not m.needle(0)['lit'] and not m.needle(1)['lit'], 'peak -14 dBFS (ref + 6 dB): the PEAK lamps stay off')
    m.signal(0.1, 0.1, thr - 0.002, thr - 0.002); m.tick(10)
    expect(not m.needle(0)['lit'], 'just under ref + 8 dB: off')
    m.signal(0.1, 0.1, thr + 0.002, 0.2); m.tick(10)
    expect(m.needle(0)['lit'] and not m.needle(1)['lit'], 'at or over ref + 8 dB in the left channel: the left lamp lights, the right stays off')
    t_lit = m.mock_ms
    lamp0 = A.LAMP_AT[0]
    px = m.frame().getpixel((lamp0[0] + 16, lamp0[1] + 16))
    expect(px[0] > 0xC0 and px[1] < 0x80, f'the lit lamp is drawn (the centre {px[:3]} is red)')
    m.signal(0.1, 0.1, 0.2, 0.2)
    for _ in range(3): m.tick(100)
    expect(m.needle(0)['lit'] and m.needle(0)['lvl'] == 255 and m.mock_ms - t_lit == 300, 'held: still fully lit 300 ms after the peak')
    m.tick(100)
    expect(m.mock_ms - t_lit == 400 and not m.needle(0)['lit'], 'the hold ends after 400 ms (VU_HOLD_MS)')
    m.tick(60)
    mid = m.frame().getpixel((lamp0[0] + 16, lamp0[1] + 16))
    base = asset_image('vu_base_blue').getpixel((lamp0[0] + 16, lamp0[1] + 16))
    lit_px = reference([vu_of(0.1, -20.0)] * 2, (True, False)).getpixel((lamp0[0] + 16, lamp0[1] + 16))
    expect(0 < m.needle(0)['lvl'] < 255 and mid != base and mid != lit_px, f'the hold is over: the lamp fades, not out and not lit (level {m.needle(0)["lvl"]}, centre {mid[:3]} between {base[:3]} and {lit_px[:3]})')
    m.tick(O['VU_GLOW_MS'])
    off = m.frame().getpixel((lamp0[0] + 16, lamp0[1] + 16))
    expect(m.needle(0)['lvl'] == 0 and off == base, 'and the lamp\'s rectangle is restored from vu_base when the fade is over')
    # a new peak while lit holds it longer
    m.signal(0.1, 0.1, 0.95); m.tick(10)
    m.signal(0.1, 0.1, 0.2)
    for _ in range(3): m.tick(100)
    m.signal(0.1, 0.1, 0.95); m.tick(100)
    m.signal(0.1, 0.1, 0.2)
    for _ in range(3): m.tick(100)
    expect(m.needle(0)['lit'], 'a peak while lit starts the hold again (the lamp is still on 300 ms after the second peak)')
    m.tick(100); m.tick(100)
    expect(not m.needle(0)['lit'], 'and ends after it')
    # the afterglow: linear in alpha over VU_GLOW_MS, drawn only when the level changes, a new peak relights at once
    GL = O['VU_GLOW_MS']
    expect(O['VU_HOLD_MS'] == 400 and GL == 180 and O['VU_TICK_MS'] == 33, 'VU_HOLD_MS 400, VU_GLOW_MS 180, VU_TICK_MS 33')
    m = opened(pin=-20.0); m.signal(0.1, 0.1, 0.95, 0.2); m.tick(10)
    m.signal(0.1, 0.1, 0.2, 0.2); m.tick(390)
    expect(m.needle(0)['lvl'] == 255 and m.needle(0)['lit'], 'lit until the hold ends')
    m.tick(20)
    n = m.needle(0)
    expect(not n['lit'] and n['lvl'] == 255 * (GL - 10) // GL and n['lvl_drawn'] == n['lvl'], f'10 ms into the fade (the tick after the hold): level {n["lvl"]}, drawn')
    m.tick(80)
    n = m.needle(0)
    expect(n['lvl'] == 255 * (GL - 90) // GL, f'90 ms into the fade: half the alpha ({n["lvl"]})')
    lamp_r = (lamp0[0], lamp0[1], 33, 31)
    m.tick(0)
    expect(m.rects == [], 'a look in which the level does not change draws nothing')
    m.signal(0.1, 0.1, 0.95, 0.2); m.tick(5)
    n = m.needle(0)
    expect(n['lit'] and n['lvl'] == 255 and n['lvl_drawn'] == 255 and any(q[0] <= lamp_r[0] and q[1] <= lamp_r[1] and q[0] + q[2] >= lamp_r[0] + 33 and q[1] + q[3] >= lamp_r[1] + 31 for q in m.rects), 'a peak during the fade relights fully at once')
    m.signal(0.1, 0.1, 0.2, 0.2); m.tick(O['VU_HOLD_MS'])
    levels = []
    for _ in range(8): m.tick(30); levels.append(m.needle(0)['lvl'])
    expect(levels == sorted(levels, reverse=True) and levels[-1] == 0 and len(set(levels)) > 4, f'the fade steps down to 0 ({levels})')
    n = m.needle(0)
    expect(ImageChops.difference(m.frame().convert('RGB'), opened(pin=-20.0).frame().convert('RGB')).crop((lamp0[0], lamp0[1], lamp0[0] + 33, lamp0[1] + 31)).getbbox() is None,
           'at the end of the fade the lamp rectangle is vu_base exactly')

    # the frame with the lamp on is the reference's, and off again the base's
    m = opened(pin=-20.0); m.signal(0.1, 0.1, 0.95, 0.2); settle(m, 150, 10)
    got = m.frame(); ref = reference([vu_of(0.1, -20.0)] * 2, (True, False))
    top, big = compare(got, ref, A.LAMP_RECT)
    expect(top <= TOL_MAX and big <= TOL_MANY, f'the lit left lamp: the reference\'s pixels (largest difference {top}, {big} channels over 2)')
    r1 = A.LAMP_AT[1]
    top, big = compare(got, ref, (r1[0], r1[1], r1[0] + 33, r1[1] + 31))
    expect(top <= TOL_MAX, f'the right lamp, off, is the reference\'s ({top})')
    # the rule follows the reference: -24 (the floor of ref) lights from -16 dBFS, -14 from -6 dBFS, -6 (the ceiling) only at digital full scale
    for ref_db, pk, want in ((-24.0, 10 ** (-16 / 20) + 0.002, True), (-24.0, 10 ** (-16 / 20) - 0.002, False), (-6.0, 0.95, False), (-6.0, 0.9, False), (-6.0, FS - 0.001, False), (-6.0, FS, True),
                             (-14.0, 0.45, False), (-14.0, 0.55, True), (-16.0, lamp_at(-16.0) + 0.002, True), (-16.0, lamp_at(-16.0) - 0.002, False)):
        m = opened(pin=ref_db); m.signal(0.05, 0.05, min(pk, 1.0)); m.tick(10); m.tick(10)
        expect(bool(m.needle(0)['lit']) == want, f'ref {ref_db:g}: a peak of {20 * math.log10(pk):.2f} dBFS {"lights" if want else "leaves off"} the lamp (ref + 8 dB = {ref_db + 8:g} dBFS, always from -0.1 dBFS)')
    expect(lamp_at(-6.0) > 1.0, 'with ref at its -6 ceiling the relative rule is +2 dBFS, unreachable: only the full-scale rule lights the lamp')


def pixel_tests(ctx):
    """The C needle, shadow, lamp and hood against the reference renderer (tools/vu_art.py compose), pixel for pixel within a tolerance; and the dirty rectangles."""
    expect = ctx.expect
    results = []
    for left, right, pk in ((0.1995, 0.0200, (0.5, 0.5)), (0.2818, 0.5, (0.99, 0.99)), (0.0, 0.0707, (0.2, 0.2)), (0.04, 0.2, (0.3, 0.3))):
        m = opened(); m.signal(left, right, *pk); settle(m, 150, 10)
        n = [m.needle(0), m.needle(1)]
        # (the needle is drawn at the angle the model has reached, which is the target once settled)
        vu = [vu_of(v) if v > 0 else -200 for v in (left, right)]
        peak = tuple(p >= FS or p >= lamp_at(-14.0) for p in pk)   # (ref pinned at -14: lit from -6 dBFS, 0.501, or at full scale)
        ref = reference(vu, peak, drawn=m)
        top, big = compare(m.frame(), ref)
        results.append((top, big))
        expect(n[0]['lit'] == int(peak[0]) and top <= TOL_MAX and big <= TOL_MANY, f'rms {left} / {right}: the page against vu_art.compose: largest channel difference {top}, {big} channels over 2 (tolerance {TOL_MAX} / {TOL_MANY})')
    print('  vu frame against the reference renderer (largest channel difference, channels over 2):', results)
    # the rest and the first look
    m = opened(status=3)
    top, big = compare(m.frame(), reference([None, None], (False, False), playing=False))
    expect(top <= TOL_MAX and big <= TOL_MANY, f'paused, parked: the reference\'s frame ({top}, {big})')
    # incremental drawing equals drawing from scratch: after a long walk of the needles and the lamps the frame is exactly the fresh one
    a = opened(); b = opened()
    seq = [(0.05, 0.2), (0.28, 0.01), (0.15, 0.15), (0.4, 0.3), (0.02, 0.08), (0.1995, 0.1995)]
    for left, right in seq:
        a.signal(left, right, 0.99 if left > 0.25 else 0.2, 0.99 if right > 0.25 else 0.2)
        for _ in range(12): a.tick(20)
    a.signal(0.1995, 0.1995, 0.2, 0.2)
    for _ in range(120): a.tick(20)
    b.signal(0.1995, 0.1995, 0.2, 0.2)
    for _ in range(120): b.tick(20)
    same = ImageChops.difference(a.frame().convert('RGB'), b.frame().convert('RGB')).getbbox()
    expect(same is None and a.needle(0)['drawn'] and not a.needle(0)['lit'], f'after a long walk (needles, lamps on and off) the frame is exactly the frame drawn from scratch ({same})')
    # confinement: a tick changes pixels only inside what it invalidates, and the rectangles are the old and new needle's (vu_art.move_rect; the drag pointer off here)
    m = opened(); m.signal(0.05, 0.05); settle(m, 150, 10); m.call(PSYMS['vp_toggle'], a0=K_HOLD, count=400000000)
    ok, rects_ok, n_rect = True, True, 0
    for level in (0.12, 0.2, 0.08, 0.25):
        m.signal(level, level * 0.7)
        for _ in range(14):
            before = m.frame(); old = [m.needle(0), m.needle(1)]
            m.tick(20)
            after = m.frame(); new = [m.needle(0), m.needle(1)]
            dimg = ImageChops.difference(before.convert('RGB'), after.convert('RGB'))
            rs = m.rects
            for r in rs: ImageDraw.Draw(dimg).rectangle((r[0], r[1], r[0] + r[2] - 1, r[1] + r[3] - 1), fill=(0, 0, 0))
            diff = dimg.getbbox()   # what changed outside every invalidated rectangle
            n_rect += len(rs)
            want = []
            for i in (0, 1):
                if old[i]['drawn'] and new[i]['ad'] != old[i]['ad']:
                    r = A.move_rect(i, old[i]['ad'], new[i]['ad']); want.append((r[0], r[1], r[2] - r[0], r[3] - r[1]))
            rects_ok = rects_ok and sorted(rs) == sorted(want)
            ok = ok and diff is None
    expect(ok and n_rect > 20, f'a moving tick changes pixels only inside the invalidated rectangles ({n_rect} rectangles)')
    expect(rects_ok, 'and each rectangle is vu_art.move_rect of the needle\'s old and new angle (one per meter that moved, never the union of both)')
    wins = A.WINDOWS
    inside = all(any(w[0] <= r[0] and w[1] <= r[1] and r[0] + r[2] <= w[2] and r[1] + r[3] <= w[3] for w in wins) for r in m.rects)
    expect(inside, 'the rectangles lie inside a dial\'s window')
    n = m.needle(0)
    expect(n['r'] == tuple(A.needle_rect(0, n['ad'])), f'the rectangle the page keeps for a needle is vu_art.needle_rect ({n["r"]})')
    m3 = opened()
    expect(m3.needle(0)['r'] == tuple(A.needle_rect(0, A.PARK)) and m3.needle(1)['r'] == tuple(A.needle_rect(1, A.PARK)), 'the first look: the needles parked, their rectangles vu_art.needle_rect')
    # a change below what shows is not drawn (the drag pointer landed first)
    m = opened(); m.signal(0.1995); settle(m, 300, 10)
    m.signal(0.1995 + 0.00004); m.tick(10); m.tick(10)
    expect(m.rects == [] and 0 < abs(m.needle(0)['x'] - m.needle(0)['ad']) < 0.0008, 'an angle that changes by less than 0.05 degrees is not redrawn while it moves')
    n = 0
    for _ in range(100): m.tick(10); n += len(m.rects)
    expect(n == 2 and m.needle(0)['x'] == m.needle(0)['ad'], f'each meter\'s needle is drawn once, where it comes to rest ({n} rectangles for two meters)')
    m.signal(0.1995 + 0.01); m.tick(50)
    expect(len(m.rects) >= 1, 'a visible one is')
    # steady state: nothing is drawn or invalidated
    m = opened(); m.signal(0.1995, 0.1995, 0.2, 0.2); settle(m, 300, 10); m.tick(50); m.tick(50)
    expect(m.rects == [], 'a steady signal: nothing invalidated')


def motion_tests(ctx):
    """Per-tick instruction costs against the Vinyl page's yardstick (its playing tick 2.3 M, a swing 4.5 M; the tick is 50 ms)."""
    expect = ctx.expect
    m = opened(); m.count()
    m.signal(0.02, 0.02, 0.1, 0.1); settle(m, 40, 10)
    worst, costs = 0, []
    # both needles sweeping, a lamp changing in the same tick
    for i, (lv, pk) in enumerate(((0.28, 0.99), (0.01, 0.1), (0.28, 0.99), (0.005, 0.1), (0.2, 0.1), (0.03, 0.1))):
        m.signal(lv, lv, pk, pk)
        for _ in range(8):
            m.tick(O['VU_TICK_MS']); costs.append((m.icount, len(m.rects), (m.needle(0)['lit'], m.needle(1)['lit'])))
    worst = max(c[0] for c in costs)
    both = [c for c in costs if c[1] == 2]
    lampchg = [costs[i][0] for i in range(1, len(costs)) if costs[i][2] != costs[i - 1][2] and costs[i][1] == 2]
    print(f'  vu tick cost (instructions): worst {worst}, both needles moving {max(c[0] for c in both)} (typical {sorted(c[0] for c in both)[len(both) // 2]}), with a lamp change {max(lampchg) if lampchg else None}')
    expect(both and worst < TICK_MAX, f'a tick with both needles moving (and a lamp changing: {len(lampchg)} such ticks) costs under the Vinyl playing-tick budget, {TICK_MAX}: worst {worst}')
    # a steady tick (the record read, the model, no drawing)
    m.signal(0.1995); settle(m, 150, 10); m.tick(50); steady = m.icount
    expect(steady < 20000 and m.rects == [], f'a tick with nothing to draw: {steady} instructions (under 20 k)')
    # the tick the page asks for: 33 ms while a needle or lamp moves or the player plays, VN_IDLE_MS at rest
    m = opened(status=3, kick=True); mods = []
    expect(('timer_add', PSYMS['vp_tick'], O['VU_TICK_MS']) in m.calls_all and O['VU_TICK_MS'] == 33, 'a kicked needle asks for the 33 ms tick')
    for _ in range(200): m.tick(10); mods += [c for c in m.calls if c[0] == 'timer_modify']
    expect(mods == [('timer_modify', 0x777, O['VN_IDLE_MS'])] and O['VN_IDLE_MS'] == 500, f'at rest again (the drag pointer landed too) it slows to VN_IDLE_MS ({mods})')
    m = opened(); m.signal(0.1); m.tick(33); m.tick(33)
    m.signal(None); m.vufile = bytearray(MAGIC); m.status = 3; mods = []
    for _ in range(80): m.tick(33); mods += [c[2] for c in m.calls if c[0] == 'timer_modify']
    expect(mods == [O['VN_IDLE_MS']], f'a needle that returns to the rest and a lamp that is out: one change, to the idle interval ({mods})')
    # the full sweep: rest to +3 VU in one 100 ms tick, the biggest rectangle
    m = opened(); m.count(); m.signal(0.2818); m.tick(100); sweep = m.icount
    expect(sweep < TICK_MAX, f'the first tick of a step to +3 VU: {sweep}')
    # the first look, the widest draw (hoods, lamps and needles composed)
    m = machine(); m.count(); assert m.open() == 0; m.timers = []; m.first()
    print(f'  vu: a tick with nothing to draw {steady}, the first tick of a step to +3 VU {sweep}, the first full draw {m.icount}')
    expect(m.icount < 2000000, f'the first full draw (hoods, lamps and both needles composed): {m.icount} instructions')


def face(q): q.call(PSYMS['vp_toggle'], a0=K_FACE, count=400000000)   # the next face, as the face key does


def ink(q, name='vu_title'): return q.props.get((q.widgets[name], 'style:normal:text_color'))


def hexrgb(rgb): return '#%02X%02X%02X' % rgb


def touch_tests(ctx):
    expect = ctx.expect
    m = opened(status=3)
    names = lambda c: [x[0] for x in c]
    calls = m.gesture((16, 12), (18, 14))
    expect('navigator_back' in names(calls) and not m.cmds, 'a tap on the chevron closes the page')
    m.cmds = []; calls = m.gesture((16, 12), (160, 300))
    expect('navigator_back' not in names(calls) and not m.cmds, 'began on the chevron, lifted elsewhere: nothing')
    m.ptr('down', 246, 449, 3000)
    ref = asset_image('vu_keys_blue')
    held = m.frame().crop((223, 420, 269, 478)).convert('RGB')
    cell = ref.crop((A.KEY_CELLS[('play', 2)], 0, A.KEY_CELLS[('play', 2)] + 46, 58)).convert('RGB')
    expect(held.tobytes() == cell.tobytes() and m.rects == [(223, 420, 46, 58)], f'the play key held: drawn pressed from vu_keys, only its cell invalidated ({m.rects})')
    m.cmds = []; m.ptr('up', 248, 452, 3080)
    expect(m.cmds == [('playpause',)] and m.status == 2, 'released on it: play / pause (stock playpause_quick_click)')
    expect(m.frame().crop((223, 420, 269, 478)).convert('RGB').tobytes() == ref.crop((A.KEY_CELLS[('play', 1)], 0, A.KEY_CELLS[('play', 1)] + 46, 58)).convert('RGB').tobytes(), 'and the play key shows the pause glyph while it plays')
    for k, pt, cmd in ((K_PREV, (200, 449), 'prev'), (K_NEXT, (292, 449), 'next')):
        m.cmds = []
        m.ptr('down', *pt, 5000); held = m.frame().tobytes()
        m.ptr('up', pt[0] + 2, pt[1], 5060)
        expect(m.cmds == [(cmd, 5000 + 60, 0)], f'{cmd}: released on the key, {cmd}_quick_click(e, 0) with the click\'s own event')
        expect(held != m.frame().tobytes(), f'{cmd}: drawn pressed while held and back on release')
    m.cmds = []; calls = m.gesture((200, 449), (292, 449))
    expect(not m.cmds, 'a drag from one key to another does nothing')
    m.cmds = []; before = m.frame().tobytes(); calls = m.gesture((160, 240), (162, 238))
    expect(not m.cmds and not m.rects and 'timer_add' not in names(calls) and m.frame().tobytes() == before and len(m.bitmaps) == 5,
           'a single tap on the dials does nothing: no playback, no face change, no timer, nothing drawn')
    m.cmds = []; m.gesture((160, 366), (160, 368))
    expect(not m.cmds, 'a tap on the text never plays or pauses')
    m.cmds = []; m.gesture((96, 196), (200, 196))
    expect(not m.cmds, 'a drag across the page does nothing')
    m.cmds = []; m.gesture((10, 460), (11, 460))
    expect(not m.cmds, 'a tap in the band beside the keys does nothing')
    m.cmds = []; m.ptr('down', 246, 449, 9000); m.ptr('abort', 246, 449, 9010); m.ptr('up', 246, 449, 9020)
    expect(not m.cmds, 'an abort lets the key go; the up after it does nothing')
    expect((m.view, EVT_MOVE) not in m.bound and 'widget_grab' not in names(m.calls), 'no move handler, no grab')
    rets = [m.ptr(k, 150, y, 10000 + y) for k, y in (('down', 40), ('move', 80), ('move', 160), ('up', 160), ('abort', 160))]
    expect(set(rets) == {0}, f'a drag from the top edge (the pull-down) is passed on: every call returns RET_OK ({rets})')
    m2 = machine(); e = m2.alloc(0x30); m2.u.mem_write(e, bytes(0x30)); m2.setword(e, EVT_DOWN)
    m2.call(PSYMS['vp_on_touch'], a0=0, a1=e, count=100000)
    expect(not m2.cmds and 'navigator_back' not in m2.names(), 'no page: a touch handler left behind does nothing')
    q = opened(status=3)
    expect(q.face() == (0, 0) and ink(q) == '#EEEEEE' and q.frame().getpixel((100, 80)) == asset_image('vu_base_blue').getpixel((100, 80)), 'the page opens on Blue, light text on the black metal')
    for i, f in enumerate(A.FACES[1:] + A.FACES[:1]):
        art = A.FACE_ART[f]; q.cmds = []; face(q)
        expect(not q.cmds and len(q.bitmaps) == 5 and q.face() == ((i + 1) % 4, 0) and q.frame().getpixel((100, 80)) == asset_image(art['base']).getpixel((100, 80))
               and (ink(q), ink(q, 'vu_artist'), ink(q, 'vu_times'), ink(q, 'vu_status')) == tuple(hexrgb(art['text'][k]) for k in (0, 1, 2, 2)),
               f'face key press {i + 1}: {f}, its base and its label colours, playback untouched, the old face freed')
    top, big = compare(q.frame(), reference([None, None], playing=False), A.TOP_BOX)
    expect(top <= TOL_MAX and big <= TOL_MANY, f'the top keys are vu_art.draw_top_keys\' ({top}, {big})')
    q.gesture((150, 120), (150, 120)); q.mock_ms += 150; q.gesture((150, 120), (150, 120))
    expect(len(q.bitmaps) == 6 and not q.cmds and 'bitmap_destroy' not in q.names() and ink(q) == '#EEEEEE',
           'a double tap rotates without changing playback or the face')
    ev = q.paint_event(); q.blits = []; q.count()
    q.call(PSYMS['vp_on_paint'], a0=0, a1=ev, count=100000000)
    print(f'  landscape composition: {q.icount} instructions')
    expect(q.blits and q.icount < 30000000, f'landscape paints the composed frame ({q.icount} instructions)')
    q.count(); q.call(PSYMS['vp_on_paint'], a0=0, a1=ev, count=100000000)
    print(f'  subsequent landscape composition: {q.icount} instructions')
    expect(q.icount < 10000, f'an unchanged landscape reuses its finished image ({q.icount} instructions)')
    q.status = 2; q.signal(0.2, 0.05); costs = []; land_50ms = False
    for i in range(4):
        q.tick(100); land_50ms |= ('timer_modify', 0x777, 50) in q.calls
        q.count(); q.call(PSYMS['vp_on_paint'], a0=0, a1=ev, count=100000000)
        incremental, cost = q.frame().tobytes(), q.icount
        costs.append(cost)
        q.call(PSYMS['vp_toggle'], a0=7, count=4000000); q.call(PSYMS['vp_toggle'], a0=7, count=4000000)
        q.call(PSYMS['vp_on_paint'], a0=0, a1=ev, count=100000000)
        expect(q.frame().tobytes() == incremental, f'landscape moving needles match a complete redraw at step {i}')
        expect(cost < 7000000, f'landscape moving-needle redraw is bounded ({cost} instructions)')
    print(f'  landscape incremental moving needles: {costs} instructions')
    expect(land_50ms, 'landscape playback selects a 50 ms meter refresh')
    q.signal(0.12, 0.24)
    for _ in range(3): q.tick(50)
    q.call(PSYMS['vp_on_paint'], a0=0, a1=ev, count=100000000)
    incremental = q.frame().tobytes()
    q.call(PSYMS['vp_toggle'], a0=7, count=4000000); q.call(PSYMS['vp_toggle'], a0=7, count=4000000)
    q.call(PSYMS['vp_on_paint'], a0=0, a1=ev, count=100000000)
    expect(q.frame().tobytes() == incremental, 'needle changes accumulated between paints match a complete redraw')
    q.status = 3; q.tick(100)
    q.cmds = []; face(q)
    expect(not q.cmds and len(q.bitmaps) == 6 and q.face() == (1, 0), 'a face change in landscape keeps the landscape and never touches playback')
    expect(ink(q) == '#1A1A1C', 'Cream brings its dark text')
    q.gesture((200, 200), (200, 200)); q.mock_ms += 150; q.gesture((200, 200), (200, 200))
    expect(not q.cmds and len(q.bitmaps) == 5, 'returning to portrait frees the landscape bitmap without changing playback')
    q.calls = []; fn, cx = q.bound[(WIN, EVT_DESTROY)]; q.call(fn, a0=cx, a1=0)
    expect(len(q.bitmaps) == 0 and q.vufile is None, 'closing after face and rotation changes frees every bitmap and removes the mark')
    for n in ('vu_base', 'vu_keys', 'vu_hood'):
        q = opened(status=3); q.images[n] = (10, 10, bytes(400)); q.cmds = []; before = q.frame().tobytes(); face(q)
        expect(len(q.bitmaps) == 5 and not q.cmds and q.vufile is not None and q.face() == (0, 0) and ink(q) == '#EEEEEE' and q.frame().tobytes() == before,
               f'a bad {n} (the next face\'s): the face shown stays, unchanged, its replacements freed')
    q.bitmap_ok = False; q.gesture((150, 120), (150, 120)); q.mock_ms += 150; q.gesture((150, 120), (150, 120))
    expect(len(q.bitmaps) == 5 and not q.cmds and q.vufile is not None, 'an allocation failure leaves portrait mode usable')
    q = opened(status=3); q.gesture((150, 120), (150, 120)); q.calls = []
    fn, cx = q.bound[(WIN, EVT_DESTROY)]; q.call(fn, a0=cx, a1=0)
    expect(len(q.bitmaps) == 0 and 'timer_add' not in q.names(), 'closing right after a tap frees the page')
    q = opened(status=3); q.cmds = []; q.gesture((150, 120), (150, 120))
    q.call(PSYMS['vupage_on_dark'], a0=0); q.mock_ms += 150; q.gesture((150, 120), (150, 120))
    expect(len(q.bitmaps) == 5 and not q.cmds, 'the screen going dark forgets a tap: the next one is a first tap')
    q = opened(status=3); q.cmds = []
    q.gesture((150, 120), (150, 120)); q.mock_ms += 300
    q.ptr('down', 150, 120); q.mock_ms += 400; q.ptr('up', 150, 120)
    expect(len(q.bitmaps) == 6 and not q.cmds, 'a second press within 500 ms rotates even when released after it')
    q = opened(status=3); q.gesture((150, 120), (150, 120)); q.mock_ms += 501; q.gesture((150, 120), (150, 120))
    expect(len(q.bitmaps) == 5, 'a second tap more than 500 ms later is another single tap: nothing')
    q.mock_ms += 100; q.gesture((150, 120), (150, 120))
    expect(len(q.bitmaps) == 6, 'and that tap arms the double tap itself')
    q = opened(status=3); q.gesture((150, 120), (150, 120)); q.mock_ms += 150; q.gesture((223, 120), (223, 120))
    expect(len(q.bitmaps) == 5, 'a second tap more than 72 px away is another single tap')
    q = opened(status=3); q.gesture((150, 120), (150, 120)); q.mock_ms += 150; q.gesture((150, 120), (150, 200))
    expect(len(q.bitmaps) == 5, 'a drag after a tap does not rotate')
    q.mock_ms += 100; q.gesture((150, 120), (150, 120))
    expect(len(q.bitmaps) == 5, 'and the drag used up the tap before it')
    q = opened(status=3); q.cmds = []; q.gesture((150, 120), (150, 120)); q.mock_ms += 150
    q.ptr('down', 150, 120); q.ptr('abort', 150, 120); q.ptr('up', 150, 120)
    expect(len(q.bitmaps) == 5 and not q.cmds, 'an aborted second tap does nothing')
    q = opened(status=3); q.cmds = []; q.gesture((150, 120), (150, 120)); q.mock_ms += 150
    q.ptr('down', 150, 120); q.ptr('up', 16, 12)
    expect(len(q.bitmaps) == 5 and not q.cmds and 'navigator_back' not in q.names(), 'a second tap lifted on the chevron does nothing')
    q = opened(status=3); q.gesture((150, 120), (150, 120)); q.mock_ms += 150; q.gesture((150, 120), (150, 120))
    ev = q.paint_event()
    q.call(PSYMS['vp_on_paint'], a0=0, a1=ev, count=100000000)
    q.pt = (5, 243); q.tick(100)
    expect(q.rects == [(18, 16, 22, 145)], f'a paused time change invalidates only the rotated time label ({q.rects})')
    cached = q.blits[-1][0]
    for lock in ('bitmap_lock_buffer_for_read', 'bitmap_lock_buffer_for_write'):
        q.fail_bitmap_lock = lock
        q.blits.clear()
        q.call(PSYMS['vp_on_paint'], a0=0, a1=ev, count=100000000)
        expect(q.blits and q.blits[-1][0] == cached, f'a failed {lock} keeps the cached landscape frame')
    q.fail_bitmap_lock = None
    q.tick(100)
    expect((0, 0, 320, 480) in q.rects, 'a failed landscape repaint is retried while paused')
    q.call(PSYMS['vp_on_paint'], a0=0, a1=ev, count=100000000)
    q.tick(100)
    expect(not q.rects, 'a successful retry clears the invalidation while paused')
    # the idle-opened page: its taps are the page's own
    def auto():
        q = machine(status=3); assert q.open_idle() == 0
        q.timers = []; q.first()
        return q
    q = auto(); q.cmds = []; calls = q.gesture((160, 240), (162, 240))
    expect(q.cmds == [] and 'navigator_back' not in names(calls) and len(q.bitmaps) == 5, 'idle-opened: a single tap neither closes nor pauses')
    q = auto(); calls = q.gesture((16, 12), (18, 14))
    expect('navigator_back' in names(calls) and not q.cmds, 'idle-opened: the chevron still closes')
    q.ptr('down', 246, 449, 3000); q.cmds = []; q.ptr('up', 248, 452, 3080)
    expect(q.cmds == [('playpause',)] and 'navigator_back' not in names(q.calls), 'idle-opened: the play key still plays / pauses')
    q.cmds = []; calls = q.gesture((160, 240), (260, 240))
    expect(not q.cmds and 'navigator_back' not in names(calls), 'idle-opened: a drag does nothing')
    q = machine(status=3); q.open(); q.timers = []; q.first()
    expect(q.open_idle() == 0, 'the timer on a page that is already up: 0, left alone')
    q.cmds = []; calls = q.gesture((160, 240), (162, 240))
    expect(not q.cmds and 'navigator_back' not in names(calls), 'and its tap does not play or pause')
    q = auto(); fn, cx = q.bound[(WIN, EVT_DESTROY)]; q.call(fn, a0=cx, a1=0, count=3000000)
    q.windows = {}; q.bound = {}
    assert q.open() == 0; q.timers = []; q.first()
    q.cmds = []; calls = q.gesture((160, 240), (162, 240))
    expect(not q.cmds and 'navigator_back' not in names(calls), 'after the idle-opened page is destroyed a normal page does not play or pause on a tap')


def view_memory_tests(ctx):
    expect = ctx.expect
    path = '/mnt/data/m1plus/vu-view'
    q = opened(status=3); q.cmds = []
    q.gesture((150, 120), (169, 120))
    expect(path not in q.fs and not q.cmds, 'a single tap, even one that moves a little, saves nothing')
    face(q)
    expect(q.fs.get(path) == b'1\n' and not q.cmds, 'a face change saves the face (Cream, 1)')
    q.call(PSYMS['vp_toggle'], a0=K_HOLD, count=400000000)
    expect(q.fs.get(path) == b'9\n' and q.face() == (1, 1), 'the peak-hold key saves the drag pointer off (8)')
    q.mock_ms += 1000; q.gesture((150, 120), (150, 120)); q.mock_ms += 450; q.gesture((215, 120), (215, 120))
    expect(q.fs.get(path) == b'=\n' and len(q.bitmaps) == 6 and not q.cmds,
           'a slower double tap with finger movement saves landscape (4) too, without changing playback')
    fn, cx = q.bound[(WIN, EVT_DESTROY)]; q.call(fn, a0=cx, a1=0)
    q.windows = {}; q.bound = {}
    expect(q.open() == 0 and len(q.bitmaps) == 6 and q.props.get((q.widgets['vu_title'], 'visible')) == 0 and ink(q) == '#1A1A1C' and q.face() == (1, 1),
           'closing and reopening the page restores Cream, landscape, the drag pointer off')
    restarted = machine(status=3); restarted.fs[path] = b'=\n'; restarted.call(PSYMS['vupage_boot'], count=100000)
    expect(restarted.fs.get(path) == b'=\n' and restarted.open() == 0 and len(restarted.bitmaps) == 6
           and restarted.props.get((restarted.widgets['vu_title'], 'visible')) == 0,
           'a restart (the file is on the data partition) keeps the view')
    for value in range(16):
        n = machine(status=3); n.fs[path] = bytes([48 + value])
        expect(n.open() == 0 and len(n.bitmaps) == 5 + (value >> 2 & 1) and n.face() == (value & 3, value >> 3) and ink(n) == hexrgb(A.FACE_ART[A.FACES[value & 3]]['text'][0]),
               f'view state {value} restores the face, the orientation and the drag pointer')
    fresh = machine(status=3)
    expect(fresh.open() == 0 and len(fresh.bitmaps) == 5 and path not in fresh.fs and fresh.face() == (0, 0),
           'no saved view: the default, Blue, portrait, the drag pointer on')
    for bad in (b'@', b'/', b'x'):
        invalid = machine(status=3); invalid.fs[path] = bad
        expect(invalid.open() == 0 and len(invalid.bitmaps) == 5 and invalid.face() == (0, 0), f'an invalid view record {bad!r} safely uses the default')
    q = opened(status=3); q.gesture((150, 120), (180, 120)); q.mock_ms += 150; q.gesture((150, 120), (150, 120))
    expect(len(q.bitmaps) == 5 and path not in q.fs, 'a swipe is not mistaken for a tap: the tap after it is a first tap')
    q = opened(status=3); q.fs[path] = b'0\n'; q.fail.add(('rename', path))
    face(q)
    expect(q.fs.get(path) == b'0\n' and path + '.tmp' not in q.fs, 'a failed state-file rename preserves the previous record')
    fn, cx = q.bound[(WIN, EVT_DESTROY)]; q.call(fn, a0=cx, a1=0); q.windows = {}; q.bound = {}
    expect(q.open() == 0 and ink(q) == '#1A1A1C' and q.face() == (1, 0),
           'even if the write fails, the current interface process remembers the choice (Cream)')
    import pod_pages as P
    expect('vu-view' in P.SETTING_FILES, 'the view file is listed on Settings Files (and so Reset All Settings clears it)')


def top_tests(ctx):
    """The two top keys (vp_hit, vp_top_keys): where they are touched in portrait and landscape, what they change, how they are drawn; the Volume panel's status bar tap
    stays shut while the page is in front (vupage_front)."""
    expect = ctx.expect
    q = opened(status=3); q.cmds = []
    hits = [q.call(PSYMS['vp_hit'], a0=x, a1=y, count=100000) for x, y in ((259, 0), (284, 26), (285, 0), (310, 26), (258, 10), (311, 10), (272, 27), (16, 12))]
    expect(hits == [K_HOLD, K_HOLD, K_FACE, K_FACE, K_BODY, K_BODY, K_BODY, K_CLOSE], f'portrait: peak hold over x 259 .. 284, face over 285 .. 310, above y 27; the chevron is still the chevron ({hits})')
    q.gesture((298, 13), (299, 14))
    expect(q.face() == (1, 0) and not q.cmds and q.rects and q.rects[-1] == (0, 0, 320, 480), f'a tap on the face key: the next face, the whole page invalidated ({q.rects})')
    q.gesture((272, 13), (272, 13))
    expect(q.face() == (1, 1) and not q.cmds and q.rects == [(261, 2, 48, 22)], f'a tap on the peak-hold key: the drag pointer off, only the top keys invalidated ({q.rects})')
    top, big = compare(q.frame(), reference([None, None], playing=False, face='cream', hold=False), A.TOP_BOX)
    expect(top <= TOL_MAX and big <= TOL_MANY, f'drawn as vu_art.draw_top_keys draws them, the peak-hold key faint ({top}, {big})')
    q.gesture((272, 13), (160, 240))
    expect(q.face() == (1, 1), 'a tap that leaves the key changes nothing')
    q.gesture((272, 13), (272, 13))
    top, big = compare(q.frame(), reference([None, None], playing=False, face='cream'), A.TOP_BOX)
    expect(q.face() == (1, 0) and top <= TOL_MAX and big <= TOL_MANY, f'on again: the key at full ink ({top}, {big})')
    # landscape: the same keys VP_LAND_TOP_DX further right, over the landscape's own plate
    q = opened(status=3); q.gesture((150, 120), (150, 120)); q.mock_ms += 150; q.gesture((150, 120), (150, 120))
    q.call(PSYMS['vp_on_paint'], a0=0, a1=q.paint_event(), count=100000000)
    hits = [q.call(PSYMS['vp_hit'], a0=319 - y, a1=x, count=100000) for x, y in ((419, 0), (444, 26), (445, 0), (470, 26), (418, 10), (432, 27))]
    expect(hits == [K_HOLD, K_HOLD, K_FACE, K_FACE, K_BODY, K_BODY], f'landscape: peak hold over x 419 .. 444, face over 445 .. 470, above y 27 ({hits})')
    out, base = q.frame(), asset_image('vu_base_blue').convert('RGB')
    key = A.FACE_ART['blue']['text'][1]; bad = 0
    for y in range(A.TOP_BOX[1], A.TOP_BOX[3]):
        for x in range(A.TOP_BOX[0], A.TOP_BOX[2]):
            X = x + 160; bg = base.getpixel((X * 320 // 480, 350 + y % 70))
            a = max(A.top_cov(x, y, 'mark'), A.top_cov(x, y, 'face'))
            want = tuple(int(c + (k - c) * a + 0.5) for c, k in zip(bg, key)) if a > 0 else bg
            bad += max(abs(g - w) for g, w in zip(out.getpixel((319 - y, X))[:3], want)) > 1
    expect(bad == 0, f'drawn over the landscape plate with no seam: every pixel of the box is the plate with the keys\' ink over it ({bad} differ)')
    # the landscape plate is the portrait band of rows 350 .. 419 mirrored down (no step every 70 rows), and the keys and the chevron sit on it with no box of the
    # portrait's plate round them (vp_land_lift); Field Olive's wrinkles mix at the edges, where the texture hides it
    def plate(base, X, y): r = y % 140; return base.getpixel((X * 320 // 480, 350 + (r if r < 70 else 139 - r)))
    for f, edge_max in zip(A.FACES, (0, 6, 30, 0)):
        ql = opened(status=3)
        for _ in range(A.FACES.index(f)): face(ql)
        ql.gesture((150, 120), (150, 120)); ql.mock_ms += 150; ql.gesture((150, 120), (150, 120))
        ql.call(PSYMS['vp_on_paint'], a0=0, a1=ql.paint_event(), count=100000000)
        lo, lb = ql.frame(), asset_image(A.FACE_ART[f]['base']).convert('RGB')
        diff = lambda X, y: max(abs(a - b) for a, b in zip(lo.getpixel((319 - y, X))[:3], plate(lb, X, y)))
        edges = [(X, y) for X in range(167, 313) for y in (254, 309)] + [(X, y) for y in range(254, 310) for X in (167, 312)] + [(X, 23) for X in range(32)] + [(31, y) for y in range(24)]
        rest = [(X, y) for X in range(0, 480, 3) for y in range(0, 320, 3) if not (10 <= X < 470 and 42 <= y < 160) and not (167 <= X < 313 and 254 <= y < 310)
                and not (X < 32 and y < 24) and not (419 <= X < 471 and y < 27)]
        expect(max(diff(*p) for p in edges) <= edge_max and max(diff(*p) for p in rest) == 0,
               f'{f} landscape: the mirrored plate everywhere, the keys and chevron with no box round them ({max(diff(*p) for p in edges)})')
    q.gesture((306, 458), (306, 458))
    expect(q.face() == (1, 0) and len(q.bitmaps) == 6, 'a tap on the landscape face key: the next face, still landscape')
    q.gesture((306, 432), (306, 432))
    expect(q.face() == (1, 1), 'and on its peak-hold key: the drag pointer off')
    # the status bar tap: nothing while the page is in front
    q = opened(status=3); front = lambda: q.call(PSYMS['vupage_front'], count=100000)
    a = front(); fn, cx = q.bound[(WIN, EVT_BG)]; q.call(fn, a0=cx, a1=0); b = front()
    fn, cx = q.bound[(WIN, EVT_FG)]; q.call(fn, a0=cx, a1=0); c = front()
    fn, cx = q.bound[(WIN, EVT_DESTROY)]; q.call(fn, a0=cx, a1=0)
    expect((a, b, c, front()) == (1, 0, 1, 0), f'vupage_front: 1 while the page is open and in front, 0 covered or closed ({a, b, c})')


def mark_tests(ctx):
    """The drag pointer (vp_step, vp_meter_draw): pushed up by the needle, held VU_MARK_HOLD_MS after the last push, then gliding down to it with VU_MARK_TAU_MS; drawn as
    vu_art.compose draws it, its rectangles invalidated with the needle's; hidden by the peak-hold key."""
    expect = ctx.expect
    HOLD, TAU = O['VU_MARK_HOLD_MS'], O['VU_MARK_TAU_MS']
    expect((HOLD, TAU) == (1000, 160), 'VU_MARK_HOLD_MS 1000, VU_MARK_TAU_MS 160')
    m = opened(); m.signal(0.2818, 0.05); settle(m, 300, 10)
    n = m.needle(0)
    expect(n['mk'] == n['x'] and not n['mk_drawn'] and m.needle(1)['mk'] == m.needle(1)['x'], 'a steady level: the drag pointer lies on the needle (it rode up with it), not drawn')
    hi = n['x']; m.signal(0.02, 0.05); xs, mks = [], []
    for _ in range(100): m.tick(10); xs.append(m.needle(0)['x']); mks.append(m.needle(0)['mk'])
    n = m.needle(0)
    expect(all(k == hi for k in mks) and xs[-1] < hi - 0.5 and n['mk_drawn'] and abs(n['mkd'] - hi) < 1e-12, f'a drop: it holds where the needle was for {HOLD} ms after the last push, drawn there')
    got = m.frame(); ref = reference([vu_of(0.02), vu_of(0.05)], drawn=m)
    top, big = compare(got, ref)
    expect(marks(m)[1] is None and top <= TOL_MAX and big <= TOL_MANY, f'the frame with it is vu_art.compose\'s (only the left one shows; {top}, {big})')
    gaps, ok = [], True
    for _ in range(30):
        before = m.frame(); old = m.needle(0); m.tick(10); new = m.needle(0)
        gaps.append(new['mk'] - new['x'])
        dimg = ImageChops.difference(before.convert('RGB'), m.frame().convert('RGB'))
        for r in m.rects: ImageDraw.Draw(dimg).rectangle((r[0], r[1], r[0] + r[2] - 1, r[1] + r[3] - 1), fill=(0, 0, 0))
        ok = ok and dimg.getbbox() is None
        if old['mk_drawn'] and new['mkd'] != old['mkd']:
            u = A.move_rect(0, old['mkd'], new['mkd']) if new['mk_drawn'] else A.needle_rect(0, old['mkd'])
            ok = ok and any(r[0] <= u[0] and r[1] <= u[1] and r[0] + r[2] >= u[2] and r[1] + r[3] >= u[3] for r in m.rects)
    ratio = (1 - 1 / TAU) ** 10
    glide = [b / a for a, b in zip(gaps, gaps[1:]) if a > 0 and b > 0]
    expect(glide and all(abs(g - ratio) < 1e-3 for g in glide), f'then it glides down: the gap shrinks by {ratio:.4f} every 10 ms (tau {TAU} ms; {glide[:3]})')
    settle(m, 100, 10)
    expect(m.needle(0)['mk'] == m.needle(0)['x'] and not m.needle(0)['mk_drawn'], 'and lands on the needle, no longer drawn')
    expect(ok, 'each tick changes pixels only inside what it invalidates, and the pointer\'s old and new rectangles are in it')
    # pushed higher before the hold ends: it rides up and holds from that push
    m.signal(0.2818, 0.05); settle(m, 300, 10); m.signal(0.02, 0.05); settle(m, 60, 10)
    m.signal(0.4, 0.05); settle(m, 30, 10)
    m.signal(0.02, 0.05); settle(m, 10, 10); peak = m.needle(0)['mk']; settle(m, 80, 10)
    expect(peak > hi and m.needle(0)['mk'] == peak and m.needle(0)['mk_drawn'], f'a higher push 600 ms into the hold: it rides up ({math.degrees(peak - hi):.2f} degrees) and holds a full second from there')
    # off: hidden at once, the needle alone; on again: where it is now
    m.call(PSYMS['vp_toggle'], a0=K_HOLD, count=400000000)
    top, big = compare(m.frame(), reference([vu_of(0.02), vu_of(0.05)], hold=False, drawn=m))
    expect(not m.needle(0)['mk_drawn'] and top <= TOL_MAX and big <= TOL_MANY, f'the peak-hold key off: the pointer is gone from the frame at once ({top}, {big})')
    m.call(PSYMS['vp_toggle'], a0=K_HOLD, count=400000000)
    top, big = compare(m.frame(), reference([vu_of(0.02), vu_of(0.05)], drawn=m))
    expect(m.needle(0)['mk_drawn'] and top <= TOL_MAX and big <= TOL_MANY, f'on again: drawn where it stands ({top}, {big})')
    # every face draws it in its own colour
    for f in A.FACES[1:]:
        face(m)
        top, big = compare(m.frame(), reference([vu_of(0.02), vu_of(0.05)], face=f, drawn=m))
        expect(m.needle(0)['mk_drawn'] and top <= TOL_MAX and big <= TOL_MANY, f'{f}: the needle, the pointer and the top keys in its colours ({top}, {big})')


def peak_lamp_tests(ctx):
    """The VU Light's Peak Lamp (TL_VU_PEAK_LAMP): the page hands the PEAK lamp (the brighter meter's, held and fading) to the light at every look, lit or dark, and looks every
    VP_LED_FAST_MS in the dark so a hold of VU_HOLD_MS is seen."""
    expect = ctx.expect
    def run(dark):
        m = machine(pin=-20.0); m.fs[TLDEFS['TL_VU_STYLE_FILE']] = b'19\n'
        assert m.open() == 0
        m.timers = []; m.first(); m.unkick()
        if dark: m.screen(False)
        m.watch[PSYMS['tl_vu_peak']] = 'tl_vu_peak'
        m.signal(0.1, 0.1, 0.95, 0.2); m.tick(50)
        lit = [c[1] for c in m.calls if c[0] == 'tl_vu_peak']
        m.signal(0.1, 0.1, 0.2, 0.2); fade = []
        for _ in range(14): m.tick(50); fade += [c[1] for c in m.calls if c[0] == 'tl_vu_peak']
        return m, lit, fade
    for dark in (False, True):
        m, lit, fade = run(dark)
        expect(lit == [255] and fade[:7] == [255] * 7 and fade[-1] == 0 and fade == sorted(fade, reverse=True) and any(0 < v < 255 for v in fade),
               f'{"dark" if dark else "lit"}: the light gets the lamp at every look: 255 held {O["VU_HOLD_MS"]} ms, then its fade to 0 ({fade})')
    expect(m.word(PSYMS['vu'] + 48) == 50 and O['VU_LED_DARK_MS'] == 250, 'in the dark Peak Lamp is looked at every 50 ms, not every VU_LED_DARK_MS')


def text_tests(ctx):
    expect = ctx.expect
    m = opened(title='So What', artist='Miles Davis', pos=14, length=562)
    expect(m.text_of('vu_title') == 'So What' and m.text_of('vu_artist') == 'Miles Davis' and m.text_of('vu_times') == '0:14  -9:08', 'the title, the artist, the times (no twin label)')
    import time as _t
    tm = _t.gmtime(m.wall + m.tz); clock = f'{tm.tm_hour:02d}:{tm.tm_min:02d}'
    expect(m.text_of('vu_status') == f'VOL 42 | FLAC 16/44.1 | {clock}', f'the status line: the format, depth and rate as the cassette writes them ({m.text_of("vu_status")})')
    m2 = opened(h24=0, title='So What', artist='Miles Davis', pos=14, length=562)
    h12 = f'{tm.tm_hour % 12 or 12}:{tm.tm_min:02d}'
    expect(m2.text_of('vu_status') == f'VOL 42 | FLAC 16/44.1 | {h12}', f'24-Hour Time off: the lock screen\'s 12-hour clock ({m2.text_of("vu_status")})')
    m.pt = (15, 562); m.volume = '55'
    m.tick(500); m.calls_all = m.calls
    expect(m.text_of('vu_times') == '0:15  -9:07' and m.text_of('vu_status') == f'VOL 55 | FLAC 16/44.1 | {clock}' and m.text_of('vu_title') is None, 'a second on: the times and the status line, the title not set again')
    m.tick(500); m.calls_all = m.calls
    expect(all(m.text_of(n) is None for n in LABELS), 'nothing changed: no label is set')
    m.info = None
    m.play([m.record(title='', name='track 07.mp3', path='/mnt/mmc/x/track 07.mp3', artist='')], 0); m.tick(500); m.calls_all = m.calls
    expect(m.text_of('vu_title') == 'track 07.mp3' and m.text_of('vu_artist') == '', 'a track without a title: its file name (track change handled)')
    expect(m.text_of('vu_status') == f'VOL 55 | MP3 | {clock}', f'before the player reports the new stream: the extension alone ({m.text_of("vu_status")})')
    m.info = dict(bitrate=320000, rate=44100, fmt='MP3', bits=16)
    m.wall += 1; m.tick(500); m.calls_all = m.calls
    expect(m.text_of('vu_status') == f'VOL 55 | MP3 320 | {clock}', f'a second on, once it has: a lossy stream shows its bit rate ({m.text_of("vu_status")})')
    m.info = dict(bitrate=256000, rate=44100, fmt='MP3', bits=16)
    m.wall += 1; m.tick(500); m.calls_all = m.calls
    expect(m.text_of('vu_status') == f'VOL 55 | MP3 256 | {clock}', f'the line follows the player each second ({m.text_of("vu_status")})')
    m.play([m.record(title='Hi', artist='X', path='/mnt/mmc/x/hi.flac')], 0)
    m.info = dict(bitrate=4608000, rate=96000, fmt='FLAC', bits=24); m.wall += 1; m.tick(500); m.calls_all = m.calls
    expect(m.text_of('vu_status') == f'VOL 55 | FLAC 24/96 | {clock}', f'a 24-bit 96 kHz file ({m.text_of("vu_status")})')
    m = opened(playing=False, status=3)
    expect(m.text_of('vu_title') == 'Not Playing', 'nothing playing: "Not Playing"')
    # the title's face (patch/lyrics.c ly_title_face): drawn once, in the lyrics face when every code point is in lyrics.ttf, else in the default font; the face is loaded with its gamma
    FM, STB, TG = 0x24000000, O['STB_GET_GLYPH'], PSYMS['tg_get_glyph']

    def face(m): return tuple(m.props.get((m.widgets['vu_title'], f'style:{s}:font_name')) for s in ('normal', 'disable', 'focused'))

    def asked(m): return ('font_manager_get_font', FM, 'lyrics', 0) in m.calls

    def play(m, title):
        m.play([m.record(title=title, artist='X')], 0); m.tick(500); m.calls_all = m.calls
    m = opened(title='So What', artist='Miles Davis')
    expect(face(m) == ('lyrics',) * 3, 'a Latin title: the lyrics face in all three states')
    f = m.malloc(0xd4); m.u.mem_write(f, bytes(0xd4)); m.setword(f + O['FONT_MATCH'], O['STB_MATCH']); m.setword(f + O['FONT_GET_GLYPH'], STB); m.u.mem_write(f + O['FONT_MONO'], bytes([0])); m.fm, m.font = FM, f
    play(m, 'Kind of Blue')
    expect(face(m) == ('lyrics',) * 3 and asked(m) and m.word(f + O['FONT_GET_GLYPH']) == TG, 'a Latin title asks for the lyrics font and installs the coverage gamma on it, without Now Playing\'s lyrics code having run')
    play(m, 'Привет мир Ελληνικά')
    expect(face(m) == ('lyrics',) * 3, 'Cyrillic and Greek are in the face too')
    play(m, '夜に駆ける')
    expect(face(m) == ('default',) * 3 and m.text_of('vu_title') == '夜に駆ける'.encode().decode('latin-1') and not asked(m), 'a CJK title: the default font, drawn once, the lyrics face not asked for')
    play(m, 'Hello 世界')
    expect(face(m) == ('default',) * 3, 'a mixed title: the default font (AWTK takes a glyph from one font only)')
    play(m, 'Back In Black')
    expect(face(m) == ('lyrics',) * 3, 'a track change back to a Latin title switches the style back')
    play(m, 'Back In Black')
    expect(face(m) == ('lyrics',) * 3 and m.text_of('vu_title') is None, 'the same track again: nothing is set')
    m = opened(playing=False, status=3)
    expect(face(m) == ('lyrics',) * 3, 'nothing playing: "Not Playing" in the lyrics face')
    m = opened(title='So What'); m.fm, m.font = FM, 0
    play(m, 'Kind of Blue')
    expect(face(m) == ('lyrics',) * 3 and m.text_of('vu_title') == 'Kind of Blue', 'a lyrics font that cannot be loaded (none returned): the label still names it and the page works (the stock fallback draws the default font)')
    # the idle-opened page: the same face and the gamma on its first look, with no Now Playing lyrics code run before
    m = machine(status=3, title='Midnight City'); m.fm = FM; m.font = f2 = m.malloc(0xd4)
    m.u.mem_write(f2, bytes(0xd4)); m.setword(f2 + O['FONT_MATCH'], O['STB_MATCH']); m.setword(f2 + O['FONT_GET_GLYPH'], STB); m.u.mem_write(f2 + O['FONT_MONO'], bytes([0]))
    expect(m.open_idle() == 0, 'opened by the idle timer')
    m.timers = []; m.first()
    expect(face(m) == ('lyrics',) * 3 and m.word(f2 + O['FONT_GET_GLYPH']) == TG, 'the idle-opened page: its first look sets the face and installs the gamma on the lyrics font')
    from stb_raster import StbFont
    font = StbFont(os.path.join(WORK, 'rootfs', 'release/assets/default/raw/fonts/default.ttf'))
    wide = A.status_text(100, 'WAVE 32/384', '23:59', 20)
    expect(font.width(wide, A.TEXT['status']['px']) <= A.TEXT['status']['w'], f'"{wide}" fits the {A.TEXT["status"]["w"]} px status label ({font.width(wide, A.TEXT["status"]["px"])} px)')
    bold = StbFont(os.path.join(WORK, 'rootfs', 'release/assets/default/raw/fonts/lyrics.ttf'))
    sample = 'The quick brown fox jumps over the lazy dog, ABCDEFGHIJKLMNOPQRSTUVWXYZ 0123456789'
    wb, wr = bold.width(sample, A.TEXT['title']['px']), font.width(sample, A.TEXT['title']['px'])
    expect(wb <= wr, f'the bold face is no wider than the default font (measured 0.94 - 0.98 of its width): {wb} px against {wr} px for an 80-character line at 22 px ({wb / wr:.3f}); the label clips by its own ellipsis at {A.TEXT["title"]["w"]} px, so the width rule holds')


def life_tests(ctx):
    expect = ctx.expect
    locked = opened(); locked.signal(0.2)
    locked.call(PSYMS['vupage_on_dark'], count=4000000)
    locked.fire(EVT_BG, WIN); locked.screen(False); locked.tick(250)
    expect(locked.vufile is not None and not locked.rects, 'locking over the VU page keeps its level mark without painting')
    locked.call(PSYMS['vupage_on_wake'], count=4000000)
    expect(locked.vufile is None, 'waking while still covered releases the VU mark')
    m = opened(); m.signal(0.1995)
    m.calls = []; m.call(PSYMS['vp_first'], a0=0, count=400000000)
    expect(('timer_add', PSYMS['vp_tick'], O['VU_TICK_MS']) in m.calls, 'playing: the tick at VU_TICK_MS (33 ms)')
    m.status = 3; m.signal(None)
    for _ in range(80): m.tick(50)
    m.tick(50)
    expect('timer_add' not in m.names(), 'no second timer')
    m.tick(500)
    expect(m.names().count('timer_modify') == 0 and not m.rects, 'paused and parked: 500 ms, nothing drawn')
    m2 = opened(status=3)
    m2.tick(500); seen = [c for c in m2.calls if c[0] == 'timer_modify']
    m2.status = 2; m2.signal(0.1); m2.tick(500); seen += [c for c in m2.calls if c[0] == 'timer_modify']
    expect(('timer_modify', 0x777, O['VU_TICK_MS']) in seen, f'playing again: back to 33 ms in place ({seen})')
    m2.screen(False); m2.tick(50)
    expect(('timer_modify', 0x777, 250) in m2.calls and not m2.rects and any(c[0] == 'fopen' for c in m2.log) and not any(c[0] in ('get_playtimeandlength', 'widget_set_text_utf8') for c in m2.calls), 'screen off: 250 ms, only the read-only level path runs; nothing is drawn or laid out')
    reads = len([c for c in m2.log if c[0] == 'fopen'])
    m2.tick(1000)
    expect('timer_modify' not in m2.names() and not m2.rects and len([c for c in m2.log if c[0] == 'fopen']) > reads, 'dark: the 250 ms interval stays in place; the level record advances the lamp only')
    m2.screen(True); m2.tick(1000)
    expect(('timer_modify', 0x777, O['VU_TICK_MS']) in m2.calls, 'lit again: the interval returns')
    m2.calls = []; m2.fire(EVT_BG, WIN)
    expect(('timer_remove', 0x777) in m2.calls, 'to the background: the timer goes')
    m2.calls = []; m2.call(PSYMS['vp_tick'], a0=0, count=100000)
    expect(not any(c[0] in ('widget_invalidate_force', 'timer_modify') for c in m2.calls), 'a stray tick in the background draws nothing')
    m2.screen(False); m2.calls = []; m2.fire(EVT_FG, WIN); m2.first()
    expect(('timer_add', PSYMS['vp_first'], O['VU_LED_DARK_MS']) in m2.calls and not m2.rects, 'the first look in the dark keeps the lamp moving without drawing')
    m2.screen(True)
    fn, cx = m2.bound[(WIN, EVT_DESTROY)]
    m2.calls = []; m2.call(fn, a0=cx, a1=0)
    expect(m2.vufile is None and len(m2.bitmaps) == 0, 'destroy: the mark unlinked, every bitmap freed')
    m2.timers = []
    expect(m2.open() == 0 and m2.vufile == bytearray(MAGIC), 'it opens again with a clean state')
    expect(not any('click' in n.lower() and n not in ('playpause_quick_click', 'next_quick_click', 'prev_quick_click') for n in m2.names()), 'no click sound')
    m3 = opened(); m3.fs['/mnt/data/m1plus/scrobbling'] = b'1\n'
    m3.screen(False); m3.calls = []; m3.tick(1000)
    expect(('open', '/mnt/data/m1plus/scrobbling', 0) in m3.calls and not m3.rects, 'screen off: the tick still polls scrobbling and draws nothing')
    # With VU Light disabled, the upstream screen-off optimization removes the mark.
    m = machine(); m.fs['/mnt/data/m1plus/led-dynamic-options'] = b'100\n'
    expect(m.open() == 0, 'the VU page opens with VU Light disabled'); m.first()
    expect(m.vufile is not None, 'open and lit: the mark exists')
    m.screen(False); m.tick(1000)
    expect(m.vufile is None, 'a dark tick: the mark is gone (the player stops measuring)')
    m.tick(1000)
    expect(m.vufile is None, 'dark again: still none')
    m.screen(True); m.tick(1000)
    expect(m.vufile is not None and bytes(m.vufile[:8]) == bytes(MAGIC), 'the first lit tick: the mark is back')
    m.screen(False); m.tick(1000); m.mark_fail = True; m.screen(True); m.calls = []; m.tick(1000)
    expect(m.vufile is None and ('fopen', VU, 'wb') in m.calls, 'a mark that cannot be made: none')
    m.mark_fail = False; m.tick(1000)
    expect(m.vufile is not None and bytes(m.vufile[:8]) == bytes(MAGIC), 'the next lit tick tries again: the mark is there')
    fn, cx = m.bound[(WIN, EVT_BG)]
    m.call(fn, a0=cx, a1=0)
    expect(m.vufile is None, 'covered by another window (the lock screen as the screen goes dark): the mark is gone')
    m.screen(False)
    fn, cx = m.bound[(WIN, EVT_FG)]
    m.call(fn, a0=cx, a1=0)
    expect(m.vufile is None, 'back in front in the dark: still none')
    m.call(m.bound[(WIN, EVT_BG)][0], a0=cx, a1=0); m.screen(True); m.call(fn, a0=cx, a1=0)
    expect(m.vufile is not None and bytes(m.vufile[:8]) == bytes(MAGIC), 'back in front and lit: the mark is back')
    fn, cx = m.bound[(WIN, EVT_DESTROY)]
    m.call(fn, a0=cx, a1=0)
    expect(m.vufile is None, 'destroy: the mark is gone')
    m = machine(); m.fs['/mnt/data/m1plus/led-dynamic-options'] = b'100\n'; m.screen(False)
    expect(m.open() == 0 and m.vufile is None, 'opened with the screen off: no mark')
    m.first()
    expect(m.vufile is None, 'the first look in the dark: still none')
    m.screen(True); m.first()
    expect(m.vufile is not None, 'the first look once lit: the mark')
    # the paint blits the frame 1:1
    m = opened()
    expect(m.paint() != [], 'the paint blits the frame')


def auto_tests(ctx):
    """The automatic reference level (patch/vupage.c vp_level, docs/modules/vu.md "Automatic level"): ref = the long-term level of the louder channel + 3 dB, common to both channels, kept over
    tracks, reset on page open; every other test pins the reference (VUM.pin) instead."""
    expect = ctx.expect
    dbfs = lambda db: 10 ** (db / 20)

    def fresh(**k): return opened(pin=None, **k)

    def run(m, secs, ms=100, probe=None):
        """Ticks of ms for secs seconds (100 ms is the page's own cap); the probe's results (called after each tick), with the time."""
        out = []
        for i in range(int(round(secs * 1000 / ms))):
            m.tick(ms)
            if probe: out.append(((i + 1) * ms / 1000, probe(m)))
        return out

    def first(series, ok):
        """The time of the first sample where ok holds, or None."""
        return next((t for t, v in series if ok(v)), None)
    # the start value, and the constants the doc names
    m = fresh()
    expect(abs(m.ref() - REF0) < 1e-9 and m.lv()[1:] == (0, 0), f'page open: ref {m.ref():.3f} dBFS (the start value {REF0:g}), no peg time, no quick rise')
    expect(PSYMS['vp_lv.1'] == PSYMS['vp_lv.0'] + 8 and PSYMS['vp_lv.2'] == PSYMS['vp_lv.0'] + 12, 'the state (lt, peg, fast) is contiguous (the test reads it as one struct)')
    # a loud master, -8 dBFS rms: pegged at first (reading +4 VU), then it settles; the ceiling of ref (-6) leaves it at -2 VU
    m = fresh(); m.signal(dbfs(-8)); m.tick(100)
    expect(m.reading(0) > 3.2 and m.reading(1) > 3.2, f'-8 dBFS rms against ref {REF0:g}: both needles are pegged at first (target {m.reading(0):.2f} VU: past +3, stopped 3 % past the end)')
    res = run(m, 40, probe=lambda m: (m.reading(0), m.ref(), m.lv()[2]))
    t_unpeg = first(res, lambda v: v[0] < 3.0)
    final = res[-1][1]
    expect(t_unpeg is not None and t_unpeg <= 2.0, f'-8 dBFS rms: the needle stops pegging after {t_unpeg:.1f} s (a couple of seconds at most)')
    expect(abs(final[1] - REF_MAX) < 1e-6 and -2.3 < final[0] < -1.7, f'-8 dBFS rms for 40 s: ref reaches its ceiling {final[1]:.3f} dBFS, the needle reads {final[0]:.2f} VU (-3 VU would need ref -5)')
    print(f'  vu auto level: -8 dBFS rms stops pegging at {t_unpeg:.1f} s; ref {first(res, lambda v: v[1] > REF_MAX - 1.0)} s to within 1 dB of -6')
    # louder still, -4 dBFS rms: pegged for 1 s, then the quick rise (2 s constant) ends it before the slow one would
    m = fresh(); m.signal(dbfs(-4))
    res = run(m, 6, probe=lambda m: (m.reading(0), m.ref(), m.lv()[2]))
    t4 = first(res, lambda v: v[0] < 3.0)
    print(f'  vu auto level: -4 dBFS rms stops pegging at {t4} s (quick rise)')
    expect(res[0][1][0] > 3.2 and t4 is not None and 1.0 <= t4 <= 2.0 and any(v[2] for _, v in res), f'-4 dBFS rms: pegged ({res[0][1][0]:.1f} VU) for {t4:.1f} s, the quick rise on (it takes the needle off the stop at once after the 1 s)')
    expect(res[-1][1][1] > REF_MAX - 0.5, f'and ref goes to the ceiling ({res[-1][1][1]:.2f})')
    # a master of -10 dBFS: ref goes to -7, the needle settles at -3 VU
    m = fresh(); m.signal(dbfs(-10))
    res = run(m, 60, probe=lambda m: (m.reading(0), m.ref()))
    t_in = first(res, lambda v: abs(v[0] + 3) < 1.0)
    expect(abs(res[-1][1][0] + 3) < 0.15 and abs(res[-1][1][1] + 7) < 0.15, f'-10 dBFS rms for 60 s: ref {res[-1][1][1]:.2f} dBFS (the programme + 3 dB), the needle at {res[-1][1][0]:.2f} VU (-3)')
    print(f'  vu auto level: -10 dBFS rms is within 1 dB of -3 VU at {t_in:.1f} s')
    # a quiet one, -20 dBFS rms: -8 VU at first, rises (ref falls to -17) over the long time constant
    m = fresh(); m.signal(dbfs(-20)); m.tick(100)
    start = m.reading(0)
    expect(abs(start + 8) < 0.3, f'-20 dBFS rms against ref {REF0:g}: it starts at {start:.2f} VU')
    res = run(m, 60, probe=lambda m: (m.reading(0), m.ref()))
    rising = all(res[i + 1][1][0] >= res[i][1][0] - 1e-6 for i in range(len(res) - 1))
    t_q = first(res, lambda v: v[0] > -4.0)
    expect(rising and abs(res[-1][1][0] + 3) < 0.25 and abs(res[-1][1][1] + 17) < 0.25, f'-20 dBFS rms: the needle rises steadily to {res[-1][1][0]:.2f} VU in 60 s (ref {res[-1][1][1]:.2f}, -17)')
    expect(t_q is not None and 15 < t_q < 40, f'and passes -4 VU at {t_q:.1f} s (the 12 s constant: 12 ln 5 = 19 s to 1 dB)')
    print(f'  vu auto level: -20 dBFS rms passes -4 VU at {t_q:.1f} s')
    # within a settled track a burst of +6 dB swings the needle by about 6 dB and it comes back; ref hardly moves
    m = fresh(); m.set_ref(-11.0); m.signal(dbfs(-14))
    run(m, 3)
    base, ref_a = m.reading(0, 'x'), m.ref()
    m.signal(dbfs(-8)); seen = []
    for _ in range(5): m.tick(100); seen.append(m.reading(0, 'x'))
    top = max(seen)
    m.signal(dbfs(-14)); run(m, 1.5)
    back, ref_b = m.reading(0, 'x'), m.ref()
    expect(abs(base + 3) < 0.4 and abs((top - base) - 6) < 1.0 and abs(back - base) < 0.6 and abs(ref_b - ref_a) < 0.8,
           f'a settled track (ref {ref_a:.2f}, {base:.2f} VU): a +6 dB burst of 0.5 s takes the needle to {top:.2f} VU (+{top - base:.2f}), back to {back:.2f} after it; ref {ref_b:.2f}')
    # silence and pauses do not move ref
    m = fresh(); m.set_ref(-15.0); lt0 = m.lv()
    m.signal(dbfs(-70)); run(m, 5)
    expect(m.lv() == lt0, 'a block below the floor (-70 dBFS rms): nothing moves')
    m.signal(None); run(m, 5)
    expect(m.lv() == lt0, 'no signal at all (the player writes nothing): nothing moves')
    m.signal(dbfs(-10)); m.status = 3; run(m, 5); m.status = 2
    expect(m.lv() == lt0, 'a paused player: nothing moves')
    m.signal(dbfs(-45)); run(m, 5)
    expect(m.lv()[0] < lt0[0], 'a quiet passage just above the floor (-45 dBFS rms) does count: lt falls')
    m = fresh(); m.signal(dbfs(-14)); run(m, 5); a = m.lv()[0]
    m.signal(None); run(m, 8); m.signal(dbfs(-14)); run(m, 0.1)
    expect(abs(m.ref() - 10 * math.log10(a) - 3) < 0.05, 'a pause of 8 s between two passages leaves ref where the first one put it (no drag towards zero)')
    # one reference for both channels: the L/R relation is kept, and lt follows the louder one
    m = fresh(); m.signal(0.1, 0.05); run(m, 10)
    f = [(m.needle(i)['tgt'] + A.SWEEP) / (2 * A.SWEEP) for i in (0, 1)]
    expect(abs(f[0] / f[1] - 2) < 1e-6, f'L at twice R (rms 0.1 / 0.05): the needles are in the ratio {f[0] / f[1]:.6f} (6.02 dB, one reference)')
    b = fresh(); b.signal(0.1, 0.1); run(b, 10)
    c = fresh(); c.signal(0.05, 0.1); run(c, 10)
    expect(m.lv() == b.lv() == c.lv(), 'lt follows the louder channel: the same ref for (0.1, 0.05), (0.1, 0.1) and (0.05, 0.1)')
    fc = [(c.needle(i)['tgt'] + A.SWEEP) / (2 * A.SWEEP) for i in (0, 1)]
    expect(abs(fc[1] / fc[0] - 2) < 1e-6, 'and right louder than left reads the other way round')
    # the clamps
    m = fresh(); m.set_ref(REF_MIN + 0.1); m.signal(dbfs(-40)); run(m, 20)
    expect(abs(m.ref() - REF_MIN) < 1e-6, f'quiet: ref stops at its floor {REF_MIN:g} dBFS ({m.ref():.4f})')
    m.signal(dbfs(-20)); r = run(m, 5, probe=lambda m: m.ref())
    expect(r[-1][1] > REF_MIN + 0.2, 'and it comes back up at once (the long-term level is clamped too: no wind-up)')
    m = fresh(); m.set_ref(REF_MAX - 0.1); m.signal(dbfs(-3)); run(m, 20)
    expect(abs(m.ref() - REF_MAX) < 1e-6, f'loud: ref stops at its ceiling {REF_MAX:g} dBFS ({m.ref():.4f})')
    m.signal(dbfs(-20)); r = run(m, 20, probe=lambda m: m.ref())
    expect(r[-1][1] < REF_MAX - 1.0, 'and a quiet passage after it brings ref down at the slow rate (no wind-up above the ceiling)')
    # kept over a track change, reset on page open
    m = fresh(); m.signal(dbfs(-10)); run(m, 10)
    r1 = m.ref()
    m.play([m.record(title='Next', artist='X')], 0); m.tick(100)
    expect(abs(m.ref() - r1) < 0.3 and abs(m.ref() - REF0) > 0.5, f'a track change keeps ref ({r1:.2f} before, {m.ref():.2f} after: the next track adapts from there)')
    fn, cx = m.bound[(WIN, EVT_DESTROY)]
    m.call(fn, a0=cx, a1=0); m.timers = []
    expect(m.open() == 0 and abs(m.ref() - REF0) < 1e-9 and m.lv()[1:] == (0, 0), f'closed and opened again: ref is the start value {REF0:g} again ({m.ref():.3f})')
    # the lamps follow the automatic level: a loud master with peaks at -0.9 dBFS (the old fixed rule lit them at once and for good) lights them only until ref has risen past -8.9 (ref + 8 dB above the peaks)
    m = fresh(); m.signal(dbfs(-8), dbfs(-8), 0.9)
    lit = run(m, 6, probe=lambda m: (m.needle(0)['lit'], m.needle(1)['lit']))
    on = [t for t, (a, b) in lit if a or b]
    expect(on and on[0] < 0.2 and on[-1] < 5.0, f'a loud master (-8 dBFS rms, peaks at -0.9 dBFS): the lamps light at the start and are out for good by {on[-1] if on else -1:.1f} s (ref + 8 dB has passed the peaks)')
    m = fresh(); m.signal(dbfs(-8), dbfs(-8), 0.995); m.tick(100)
    expect(m.needle(0)['lit'] and m.needle(1)['lit'], 'and a peak at -0.04 dBFS (digital full scale) lights them at any reference')


# =============================================================================================================================================================
# Each entry once: the beat (patch/vupage.c vp_take, vp_beat; docs/modules/vu.md "Beat")
VPF = {k: float(v) for k, v in re.findall(r'#define (VP_BEAT_\w+) ([0-9.e+-]+)', open(os.path.join(ROOT, 'patch', 'vupage.c'), encoding='utf-8').read())}
DUR = 20000   # the beat tests' entries: 20 ms (the player's are 10 ms and up)


def f32(x): return struct.unpack('<f', struct.pack('<f', x))[0]   # a value as the record carries it


def beat_ref(es):
    """The beat written out (docs/modules/vu.md "Beat"): the due_us of each entry of es that is a beat, the record's float32 values read as the page reads them."""
    K, R, F = VPF['VP_BEAT_K'], VPF['VP_BEAT_R'], VPF['VP_BEAT_F']
    MEAN, AVG, LONG, GAP, WARM = (O[k] for k in ('VU_BEAT_MEAN_MS', 'VU_BEAT_AVG_MS', 'VU_BEAT_LT_MS', 'VU_BEAT_GAP_MS', 'VU_BEAT_WARM_MS'))
    mean = var = avg = lt = prev = 0.0; on = 0; last = -10 ** 18; out = []
    for e in es:
        p = max(f32(e['sq'][c]) / e['frames'] for c in (0, 1)); ms = e['dur'] * 0.001
        if p > 1e-5:
            d = p - mean; a = 1.0 if ms >= MEAN else ms / MEAN
            if on >= WARM and p > prev and d > 0 and d * d >= K * K * var and p >= R * avg and p >= F * lt and e['due'] - last >= GAP * 1000:
                out.append(e['due']); last = e['due']
            if not on: mean = avg = lt = p; d = 0.0
            mean += a * d; var = (1 - a) * (var + a * d * d); var = 0.0 if var < 1e-30 else var
            avg += (p - avg) * (1.0 if ms >= AVG else ms / AVG); lt += (p - lt) * (1.0 if ms >= LONG else ms / LONG)
            if on < WARM: on += e['dur'] // 1000 if e['dur'] >= 1000 else 1
        prev = p
    return out


def kicks(t0, secs, every=500000, bed=0.05, kick=(0.3, 0.2, 0.12), flam=None):
    """A kick drum over a bed: every `every` us three entries falling from `kick`, the bed between; flam: a second kick that many entries after each."""
    es = []
    for i in range(int(secs * 1e6 // DUR)):
        k = i * DUR % every // DUR
        lv = kick[k] if k < len(kick) else kick[0] if k == flam else bed
        es.append(entry(t0 + i * DUR, DUR, (lv, lv * 0.9), (min(1.0, lv * 2), min(1.0, lv * 1.8))))
    return es


def steady(t0, secs, lv=0.1, dur=DUR):
    return [entry(t0 + i * dur, dur, (lv, lv), (lv * 1.4, lv * 1.4)) for i in range(int(secs * 1e6 // dur))]


def stream(m, es, secs, ms=33, ahead=100000, rate=48000):
    """The player writing the stream es while the page looks every ms for secs: before each look the record holds the last VU_RING entries due by then plus `ahead` (the output's delay).
    [(the look's clock, the beats it flashed (tl_vu_hit calls), the status line it set or None)]."""
    import bisect
    dues, out = [e['due'] for e in es], []
    m.feed = None
    for _ in range(int(round(secs * 1000 / ms))):
        t = m.mono_us + ms * 1000; j = bisect.bisect_right(dues, t + ahead)
        m.vufile = bytearray(record(es[max(0, j - RING):j], t, rate=rate))
        m.tick(ms)
        st = [c[2] for c in m.calls if c[0] == 'widget_set_text_utf8' and c[1] == m.widgets['vu_status']]
        out.append((t, sum(1 for c in m.calls if c[0] == 'tl_vu_hit'), st[-1] if st else None))
    return out


def looks_of(res, dues):
    """The looks that take the entries due at dues (the first look at or after each), once each: where the page should flash."""
    ts = [t for t, _, _ in res]
    return sorted({next(t for t in ts if t >= d) for d in dues if d <= ts[-1]})


def beat_tests(ctx):
    """The VU Light's beat (patch/vupage.c vp_beat): from the entries' power, each entry once, as the reference detector finds it; no beat from a steady level or a swell."""
    expect = ctx.expect

    def run(es_of, secs, ms=33, dark=False, style=None):
        m = machine()
        if style is not None: m.fs[TLDEFS['TL_VU_STYLE_FILE']] = f'{style}\n'.encode()
        assert m.open() == 0
        m.timers = []; m.first(); m.unkick()
        if dark: m.screen(False)
        m.watch[PSYMS['tl_vu_hit']] = 'tl_vu_hit'
        es = es_of(m.mono_us + 1000)
        return es, stream(m, es, secs, ms)

    def hits(res): return [t for t, h, _ in res if h]
    es, res = run(lambda t0: kicks(t0, 8), 8.2)
    ref = beat_ref(es)
    expect(len(ref) == 13 and ref[0] - es[0]['due'] == O['VU_BEAT_WARM_MS'] * 1000, f'the reference: a kick every 500 ms is a beat once 1.5 s of signal is in ({len(ref)} beats)')
    expect(hits(res) == looks_of(res, ref) and all(h == 1 for _, h, _ in res if h), f'lit, a look every 33 ms: the page flashes at the look that takes each beat, once ({len(hits(res))} of {len(ref)})')
    es, res = run(lambda t0: steady(t0, 8), 8.2)
    expect(not hits(res) and not beat_ref(es), 'a steady level: no beat (the needle moves, nothing flashes)')
    es, res = run(lambda t0: [entry(t0 + i * DUR, DUR, (0.05 * 10 ** (6 * i / 400 / 20),) * 2) for i in range(400)], 8.2)
    expect(not hits(res) and not beat_ref(es), 'a swell of 6 dB over 8 s: no beat')
    es, res = run(lambda t0: kicks(t0, 8, flam=3), 8.2)
    expect(hits(res) == looks_of(res, beat_ref(es)) and len(beat_ref(es)) == 13, f'a flam (a second kick 60 ms after each): one beat a kick ({len(hits(res))})')
    es, res = run(lambda t0: kicks(t0, 1.4), 1.6)
    expect(not hits(res), 'the first 1.5 s of signal: no beat (the statistics settle)')
    es, res = run(lambda t0: kicks(t0, 4) + kicks(t0 + 6000000, 4), 10.2)
    expect(hits(res) == looks_of(res, beat_ref(es)) and len(beat_ref(es)) == 13, f'2 s of silence between: the statistics wait, the kicks after it are beats at once ({len(hits(res))})')
    es, res = run(lambda t0: kicks(t0, 8), 8.2, ms=50, dark=True, style=4)
    expect(hits(res) == looks_of(res, beat_ref(es)) and len(hits(res)) == 13, f'screen off, Peak Flash: a look every 50 ms takes the beats too ({len(hits(res))})')
    # a look that came late takes what is audible and passes over what ended VU_TAKE_AGE_MS before it: three seconds of kicks, then the bed with one kick at 3.3 s
    def late(stall_ms):
        m = opened(); m.watch[PSYMS['tl_vu_hit']] = 'tl_vu_hit'
        t0 = m.mono_us + 1000
        es = kicks(t0, 3) + steady(t0 + 3000000, 0.3, lv=0.05) + kicks(t0 + 3300000, 2.7, every=10 ** 12)
        res = stream(m, es, 3.0)
        m.mono_us += stall_ms * 1000; m.mock_ms += stall_ms   # the loop stalls
        return es, t0, [t - t0 for t, h, _ in res + stream(m, es, 2.0) if h]
    es, t0, on_time = late(0)
    expect([d - t0 for d in beat_ref(es)][-1] == 3300000 and any(3300000 <= t < 3400000 for t in on_time), f'on time: the lone kick at 3.3 s flashes ({[t / 1e6 for t in on_time]})')
    es, t0, late_ = late(1200)
    expect(late_ and not any(t >= 3000000 for t in late_), f'a look 1.2 s late: that kick ended long before it, so it is passed over, no flash ({[t / 1e6 for t in late_]})')
    # a ring left from an earlier watch: what ended long ago is only marked taken (taken, its 64 s would have settled the statistics and the kicks of the first 1.5 s would flash)
    m = machine(); assert m.open() == 0
    m.timers = []; m.first(); m.unkick(); m.watch[PSYMS['tl_vu_hit']] = 'tl_vu_hit'
    t = m.mono_us
    m.vufile = bytearray(record([entry(t - 70000000 + i * 1000000, 1000000, (0.05, 0.05), (0.1, 0.1)) for i in range(RING)], t)); m.tick(100)
    res = stream(m, kicks(m.mono_us + 1000, 1.4), 1.4)
    expect(not hits(res), f'a ring of 64 s that ended a while ago: none of it is taken, the first 1.5 s of kicks still settle ({len(hits(res))} flashes)')


# =============================================================================================================================================================
# The DR tag (patch/drtag.c dr_tag; docs/modules/vu.md "DR"): files laid out here as the taggers write them
def le32(n): return struct.pack('<I', n)
def syncsafe(n): return bytes([n >> 21 & 0x7f, n >> 14 & 0x7f, n >> 7 & 0x7f, n & 0x7f])


def vorbis(fields, vendor=b'reference libFLAC 1.4.3 20230623'):
    """A Vorbis comment (FLAC's VORBIS_COMMENT block; an Ogg comment packet after its magic): the vendor, the count, each field's length and NAME=value."""
    out = le32(len(vendor)) + vendor + le32(len(fields))
    for f in fields:
        f = f.encode() if isinstance(f, str) else f
        out += le32(len(f)) + f
    return out


def flac(fields, before=(), head=b''):
    """A FLAC file after head (an ID3v2 tag): STREAMINFO, the blocks before (type, data), the VORBIS_COMMENT block (fields None: none), a frame."""
    blocks = [(0, bytes(34))] + list(before) + ([] if fields is None else [(4, vorbis(fields))])
    out = head + b'fLaC'
    for i, (k, d) in enumerate(blocks): out += bytes([k | (0x80 if i == len(blocks) - 1 else 0)]) + len(d).to_bytes(3, 'big') + d
    return out + b'\xff\xf8' + bytes(2000)


def frame(fid, body, ver=4, flags=0):
    """An ID3v2 frame: 2.2 a 3-character id and a 24-bit size, 2.3 a 32-bit size, 2.4 a synchsafe one; flags its second flag byte."""
    if ver == 2: return fid[:3] + len(body).to_bytes(3, 'big') + body
    return fid + (syncsafe(len(body)) if ver == 4 else len(body).to_bytes(4, 'big')) + bytes([0, flags]) + body


def txxx(desc, val, enc=3, ver=4, flags=0, order='le'):
    """A TXXX frame (2.2: TXX) in text encoding enc: 0 Latin-1, 1 UTF-16 each string after its byte order mark (order), 2 UTF-16BE, 3 UTF-8."""
    if enc == 1:
        bom, codec = (b'\xff\xfe', 'utf-16-le') if order == 'le' else (b'\xfe\xff', 'utf-16-be')
        body = bom + desc.encode(codec) + b'\0\0' + bom + val.encode(codec)
    elif enc == 2: body = desc.encode('utf-16-be') + b'\0\0' + val.encode('utf-16-be')
    else: body = desc.encode('latin-1' if enc == 0 else 'utf-8') + b'\0' + val.encode('latin-1' if enc == 0 else 'utf-8')
    return frame(b'TXX' if ver == 2 else b'TXXX', bytes([enc]) + body, ver, flags)


def id3(frames, ver=4, pad=200, flags=0, ext=b''):
    """An ID3v2 tag: the header (its size synchsafe), the extended header ext as given, the frames, the padding."""
    body = ext + b''.join(frames) + bytes(pad)
    return b'ID3' + bytes([ver, 0, flags]) + syncsafe(len(body)) + body


def unsync(b):
    """ID3v2 unsynchronisation: a 0 after each 0xff that comes before 0xe0 or more, a 0, or the end."""
    out = bytearray()
    for i, c in enumerate(b):
        out.append(c)
        if c == 0xff and (i + 1 == len(b) or b[i + 1] >= 0xe0 or b[i + 1] == 0): out.append(0)
    return bytes(out)


def ape(items, v1=False):
    """An APEv2 tag (the items, the footer) for the end of a file, an ID3v1 tag after it when v1; each item (key, value[, flags])."""
    body = b''
    for k, v, *fl in items:
        v = v.encode() if isinstance(v, str) else v
        body += le32(len(v)) + le32(fl[0] if fl else 0) + k.encode() + b'\0' + v
    return body + b'APETAGEX' + struct.pack('<IIII', 2000, len(body) + 32, len(items), 0) + bytes(8) + (b'TAG' + bytes(125) if v1 else b'')


def mpeg(): return b'\xff\xfb\x90\x64' + bytes(3000)   # MPEG audio
def box(k, d): return struct.pack('>I', 8 + len(d)) + k + d


def m4a(items, full=True, big=False):
    """An M4A file that is not 'fast start': ftyp, mdat (big: a 64-bit size), moov / udta / meta (full: version and flags first) / ilst with a title and the freeform items (name, value)."""
    ilst = box(b'\xa9nam', box(b'data', struct.pack('>II', 1, 0) + b'Title'))
    for name, val in items:
        ilst += box(b'----', box(b'mean', bytes(4) + b'com.apple.iTunes') + box(b'name', bytes(4) + name.encode()) + box(b'data', struct.pack('>II', 1, 0) + val.encode()))
    meta = box(b'meta', (bytes(4) if full else b'') + box(b'hdlr', bytes(8) + b'mdirappl' + bytes(9)) + box(b'ilst', ilst))
    mdat = struct.pack('>I', 1) + b'mdat' + struct.pack('>Q', 16 + 3000) + bytes(3000) if big else box(b'mdat', bytes(3000))
    return box(b'ftyp', b'M4A ' + bytes(4) + b'M4A mp42isom') + mdat + box(b'moov', box(b'mvhd', bytes(100)) + box(b'udta', meta))


def ogg(packets, per_page=255):
    """An Ogg stream as libogg lays it out: the first packet alone on the first page, the others laced over pages of at most per_page lacing values (a page that goes on with a packet says so),
    then a page of audio."""
    def page(lacing, data, cont, seq): return b'OggS' + bytes([0, int(cont) | (0 if seq else 2)]) + bytes(8) + le32(0x4d31) + le32(seq) + bytes(4) + bytes([len(lacing)]) + bytes(lacing) + data
    def lace(p): return [255] * (len(p) // 255) + [len(p) % 255]
    out, segs = page(lace(packets[0]), packets[0], False, 0), []
    for p in packets[1:]:
        o = 0
        for v in lace(p): segs.append((v, p[o:o + v])); o += v
    cont, seq = False, 1
    for i in range(0, len(segs), per_page):
        pg = segs[i:i + per_page]
        out += page([v for v, _ in pg], b''.join(d for _, d in pg), cont, seq)
        cont, seq = pg[-1][0] == 255, seq + 1
    return out + page([200], bytes(200), False, seq)


def ogg_vorbis(fields, per_page=255): return ogg([b'\x01vorbis' + bytes(23), b'\x03vorbis' + vorbis(fields) + b'\x01', b'\x05vorbis' + bytes(300)], per_page)
def ogg_opus(fields, per_page=255): return ogg([b'OpusHead' + bytes(11), b'OpusTags' + vorbis(fields)], per_page)


def ogg_flac(fields):
    c = vorbis(fields)
    return ogg([b'\x7fFLAC\x01\x00\x00\x01fLaC\x00' + (34).to_bytes(3, 'big') + bytes(34), b'\x84' + len(c).to_bytes(3, 'big') + c])


def chunks(cs, size):
    """Chunks (id, data), each padded to an even size; size(n) packs a chunk's size."""
    return b''.join(cid + size(len(d)) + d + (b'\0' if len(d) & 1 else b'') for cid, d in cs)


def wav(cs): b = chunks(cs, le32); return b'RIFF' + le32(4 + len(b)) + b'WAVE' + b
def aiff(cs): b = chunks(cs, lambda n: struct.pack('>I', n)); return b'FORM' + struct.pack('>I', 4 + len(b)) + b'AIFF' + b
def dff(cs): b = chunks(cs, lambda n: struct.pack('>Q', n)); return b'FRM8' + struct.pack('>Q', 4 + len(b)) + b'DSD ' + b


def dsf(tag):
    """A DSF file: the DSD chunk (its size, the file's, the metadata's offset, 0 for none), fmt, data, the ID3v2 tag."""
    fmt, data = b'fmt ' + struct.pack('<Q', 52) + bytes(40), b'data' + struct.pack('<Q', 12 + 4096) + bytes(4096)
    at = 28 + len(fmt) + len(data)
    return b'DSD ' + struct.pack('<QQQ', 28, at + len(tag), at if tag else 0) + fmt + data + tag


def dr_tests(ctx):
    """The DR on the status line: the playing file's DR tag as foobar2000's DR Meter writes it (patch/drtag.c dr_tag), read once a track; nothing is measured."""
    expect = ctx.expect
    import random
    import time as _t
    t = machine(playing=False)
    where = '/mnt/mmc/Music/t'

    def tag(data):
        """dr_tag of a file holding data (None: no file); each descriptor it opened is closed again."""
        t.fs.pop(where, None)
        if data is not None: t.fs[where] = data
        r = t.call(PSYMS['dr_tag'], a0=t.cstr(where), count=200000000)
        assert not any(f[0] == where for f in t.fds.values()), 'a descriptor left open'
        return r - (1 << 32) if r & 0x80000000 else r

    def reads(): return sum(1 for c in t.calls if c[0] == 'read')
    # FLAC: the names and the values
    expect(tag(flac(['TITLE=Song', 'DYNAMIC RANGE=9', 'ARTIST=X'])) == 9, 'FLAC: DYNAMIC RANGE in the VORBIS_COMMENT block')
    expect(tag(flac(['DYNAMIC RANGE=9'], before=[(6, bytes(1 << 20)), (1, bytes(8192))])) == 9 and reads() <= 3, f'a 1 MB picture and padding before it: passed over, not read ({reads()} reads of 2 KB)')
    expect(tag(flac(['ALBUM DYNAMIC RANGE=11'])) == 11, 'only ALBUM DYNAMIC RANGE: the album\'s')
    expect(tag(flac(['ALBUM DYNAMIC RANGE=11', 'DYNAMIC RANGE=8'])) == 8, 'both: the track\'s, whichever comes first')
    expect(tag(flac(['TITLE=Song'])) == -1 and tag(flac(None)) == -1, 'no such field, or no VORBIS_COMMENT block: -1')
    expect(all(tag(flac([f'{n}=7'])) == 7 for n in ('dynamic range', 'DYNAMICRANGE', 'Dynamic_Range', 'DR', 'dr')), 'the name in any case, without its space or with an underscore, or DR')
    expect(all(tag(flac([f'{n}=12'])) == 12 for n in ('album dynamic range', 'ALBUM_DYNAMIC_RANGE', 'ALBUMDYNAMICRANGE', 'Album DR')), 'the album\'s alike')
    expect(all(tag(flac([f'{n}=7'])) == -1 for n in ('DYNAMIC RANGE X', 'DRX', 'ADR', 'DYNAMIC', 'REPLAYGAIN_TRACK_GAIN')), 'other names are not it')
    values = {'9': 9, 'DR9': 9, 'DR 12': 12, ' 9 ': 9, 'dr10': 10, '9.6': 10, '9.4': 9, '9,5': 10, '09': 9, '0': 0, '99': 99, '9 dB': 9,
              '': -1, 'n/a': -1, '-': -1, 'DR': -1, 'DR -': -1, '.5': -1, '100': -1}
    got = {v: tag(flac([f'DYNAMIC RANGE={v}'])) for v in values}
    expect(got == values, f'the values: blanks, an optional DR, the number rounded at its first decimal; 100 or more is not one ({ {v: g for v, g in got.items() if g != values[v]} })')
    expect(tag(flac(['DYNAMIC RANGE=n/a', 'DYNAMIC RANGE=10'])) == 10, 'a field without a number: the next one counts')
    expect(tag(flac(['DYNAMIC RANGE=8'], head=id3([frame(b'TIT2', b'\x03Song')]))) == 8, 'an ID3v2 tag before fLaC is passed')
    expect(tag(flac(['DYNAMIC RANGE=8'], head=id3([txxx('DYNAMIC RANGE', '6')]))) == 6, 'and a DR in it is read first')
    # ID3v2 (MP3): TXXX in each version and text encoding, past a picture
    for ver, enc, order in ((4, 3, 'le'), (4, 0, 'le'), (4, 1, 'le'), (4, 2, 'le'), (3, 1, 'le'), (3, 1, 'be'), (3, 0, 'le'), (2, 1, 'le'), (2, 0, 'le')):
        fs = [frame(b'TT2' if ver == 2 else b'TIT2', b'\x00Song', ver), frame(b'PIC' if ver == 2 else b'APIC', b'\x00' + bytes(100000), ver), txxx('DYNAMIC RANGE', '10', enc, ver, order=order)]
        got = tag(id3(fs, ver) + mpeg())
        expect(got == 10 and reads() <= 3, f'ID3v2.{ver}, text encoding {enc} ({order}): TXXX DYNAMIC RANGE past a 100 KB picture ({got}, {reads()} reads)')
    expect(tag(id3([txxx('ALBUM DYNAMIC RANGE', '7', 1, 3)], 3) + mpeg()) == 7, 'ID3v2.3: the album\'s alone')
    expect(tag(id3([txxx('DYNAMIC RANGE', '10', 3, 3)], 3, flags=0x40, ext=struct.pack('>IHI', 6, 0, 0)) + mpeg()) == 10, 'ID3v2.3 with an extended header')
    expect(tag(id3([txxx('DYNAMIC RANGE', '10')], flags=0x40, ext=syncsafe(6) + b'\x01\x00') + mpeg()) == 10, 'ID3v2.4 with an extended header')
    body = b'\x01\xff\xfe' + 'DYNAMIC RANGE'.encode('utf-16-le') + b'\0\0\xff\xfe' + '11'.encode('utf-16-le')
    expect(unsync(body) != body and tag(id3([frame(b'TXXX', syncsafe(len(body)) + unsync(body), 4, 0x03)]) + mpeg()) == 11, 'ID3v2.4: an unsynchronised TXXX with a data length')
    expect(tag(id3([frame(b'TXXX', b'\x41' + txxx('DYNAMIC RANGE', '10', 3, 3)[10:], 3, 0x20)], 3) + mpeg()) == 10, 'ID3v2.3: a TXXX with a group byte')
    expect(tag(id3([txxx('DYNAMIC RANGE', '10', 3, 3, flags=0x80)], 3) + mpeg()) == -1, 'a compressed frame is passed over')
    expect(tag(id3([txxx('DYNAMIC RANGE', '10', 3, 3)], 3, flags=0x80) + mpeg()) == -1, 'as is a 2.3 tag unsynchronised as a whole')
    expect(tag(b'ID3\x03\x00\x00' + syncsafe(100) + b'TXXX\xff\xff\xff\xf0\x00\x00' + bytes(90) + mpeg()) == -1, 'a frame larger than its tag: the frames stop there')
    # APEv2 (WavPack, Monkey's Audio, Musepack, MP3)
    expect(tag(mpeg() + ape([('Title', 'Song'), ('DYNAMIC RANGE', '12')], v1=True)) == 12, 'APEv2 before an ID3v1 tag')
    expect(tag(b'wvpk' + bytes(3000) + ape([('Album Dynamic Range', '13')])) == 13, 'APEv2 alone: the album\'s')
    expect(tag(mpeg() + ape([('Cover Art (Front)', b'x' * 5000, 2), ('DYNAMIC RANGE', '12', 2)])) == -1, 'binary items are not text')
    expect(tag(id3([frame(b'TIT2', b'\x03Song')]) + mpeg() + ape([('DYNAMIC RANGE', '12')])) == 12, 'an MP3 with ID3v2 first and APEv2 at the end: both looked at')
    expect(tag(id3([txxx('DYNAMIC RANGE', '9')]) + mpeg() + ape([('DYNAMIC RANGE', '12')])) == 9, 'the ID3v2 tag first')
    # MP4 (M4A, ALAC)
    expect(tag(m4a([('DYNAMIC RANGE', '13')])) == 13, 'M4A: a freeform item, moov after mdat')
    expect(tag(m4a([('iTunNORM', ' 0000'), ('ALBUM DYNAMIC RANGE', '10')], big=True)) == 10, 'past an mdat with a 64-bit size: the album\'s')
    expect(tag(m4a([('DYNAMIC RANGE', '13')], full=False)) == 13, 'a meta box without version and flags (QuickTime)')
    expect(tag(m4a([])) == -1, 'none: -1')
    # Ogg: the comment packet across pages
    fields = ['TITLE=Song', 'ARTIST=' + 'Someone with a long name ' * 6, 'DYNAMIC RANGE=9', 'ALBUM DYNAMIC RANGE=8']
    expect(tag(ogg_vorbis(fields)) == 9, 'Ogg Vorbis: the comment packet on the second page')
    expect(tag(ogg_vorbis(fields, per_page=1)) == 9, 'its fields across pages of one lacing value (255 bytes): read on over the pages')
    expect(tag(ogg_opus(['METADATA_BLOCK_PICTURE=' + 'A' * 300000] + fields)) == 9 and reads() <= 12, f'Opus: a 300 KB picture first, passed over by the pages\' lacing ({reads()} reads)')
    expect(tag(ogg_flac(fields)) == 9, 'Ogg FLAC')
    expect(tag(ogg_vorbis(['ALBUM DYNAMIC RANGE=8'])) == 8, 'the album\'s alone')
    # the tag inside WAV, AIFF, DFF and DSF
    t3 = id3([txxx('DYNAMIC RANGE', '9', 1, 3)], 3)
    expect(tag(wav([(b'fmt ', bytes(16)), (b'data', bytes(4001)), (b'id3 ', t3)])) == 9, 'WAV: the id3 chunk after an odd-sized data chunk (padded)')
    expect(tag(wav([(b'fmt ', bytes(16)), (b'LIST', b'INFO' + bytes(40)), (b'data', bytes(4000)), (b'ID3 ', t3)])) == 9, 'WAV: or ID3')
    expect(tag(aiff([(b'COMM', bytes(18)), (b'SSND', bytes(4001)), (b'ID3 ', t3)])) == 9, 'AIFF: the ID3 chunk')
    expect(tag(dff([(b'FVER', bytes(4)), (b'PROP', b'SND ' + bytes(20)), (b'DSD ', bytes(4097)), (b'ID3 ', t3)])) == 9, 'DFF: the ID3 chunk')
    expect(tag(dsf(t3)) == 9 and tag(dsf(b'')) == -1, 'DSF: the tag at the metadata offset; none at 0')
    # what cannot be read
    expect(tag(None) == -1, 'no file: -1')
    t.fail.add(('read', where)); got = tag(flac(['DYNAMIC RANGE=9'])); t.fail.discard(('read', where))
    expect(got == -1, 'a read error: -1')
    expect(tag(b'') == -1 and tag(b'fLa') == -1 and tag(bytes(5000)) == -1, 'an empty, short or unknown file: -1')
    files = [flac(['DYNAMIC RANGE=9']), id3([txxx('DYNAMIC RANGE', '9', 1, 3)], 3) + mpeg(), m4a([('DYNAMIC RANGE', '9')]), ogg_vorbis(fields, per_page=1),
             wav([(b'data', bytes(100)), (b'id3 ', t3)]), dsf(t3), mpeg() + ape([('DYNAMIC RANGE', '9')], v1=True)]
    rnd, bad = random.Random(7), []
    for f in files:
        for cut in sorted({rnd.randrange(len(f)) for _ in range(12)}):
            if tag(f[:cut]) not in (-1, 9): bad.append(('cut', len(f), cut))
        for _ in range(12):
            g = bytearray(f); at = rnd.randrange(len(g) - 4); g[at:at + 4] = rnd.choice((b'\xff\xff\xff\xff', b'\x7f\x7f\x7f\x7f', bytes(4), b'\x00\x00\x01\x00'))
            if not -1 <= tag(bytes(g)) <= 99: bad.append(('poke', len(f), at))
    expect(not bad, f'files cut short or with sizes changed: -1 or a DR, always back, every descriptor closed ({bad[:4]})')
    # the page: the playing file's tag, read once a track
    tm = _t.gmtime(t.wall + t.tz); clock = f'{tm.tm_hour:02d}:{tm.tm_min:02d}'
    def line(dr=None): return A.status_text(42, 'FLAC 16/44.1', clock, dr)
    song = '/mnt/mmc/m/midnight.flac'

    def page(data, path=song):
        m = machine(path=path)
        if data is not None: m.fs[path] = data
        assert m.open() == 0
        m.timers = []; m.calls_all = list(m.calls); m.first(); m.calls_all += m.calls
        return m

    def ticks(m, n):
        for _ in range(n): m.tick(100); m.calls_all += m.calls

    def songs(m): return [c[1] for c in m.calls_all if c[0] == 'open' and c[1].startswith('/mnt/mmc/m/')]
    m = page(flac(['DYNAMIC RANGE=9']))
    expect(m.text_of('vu_status') == line(9), f'open: the playing file\'s DR on the status line ({m.text_of("vu_status")})')
    ticks(m, 5)
    expect(songs(m) == [song], f'read once, at the first look, not at every look ({songs(m)})')
    m.status = 3; ticks(m, 2); m.status = 2; ticks(m, 2)
    expect(songs(m) == [song] and m.text_of('vu_status') == line(9), 'paused and playing on: not read again, still shown')
    other = '/mnt/mmc/m/other.flac'; m.fs[other] = flac(['ALBUM DYNAMIC RANGE=12'])
    m.play([m.record(title='Other', artist='X', path=other, name='other.flac')], 0); ticks(m, 3)
    expect(songs(m) == [song, other] and m.text_of('vu_status') == line(12), f'another track: its own tag (the album\'s here), read once ({m.text_of("vu_status")})')
    plain = '/mnt/mmc/m/plain.flac'; m.fs[plain] = flac(['TITLE=Plain'])
    m.play([m.record(title='Plain', artist='X', path=plain, name='plain.flac')], 0); ticks(m, 2)
    expect(m.text_of('vu_status') == line(), f'a file without the tag: no DR on the line ({m.text_of("vu_status")})')
    url = 'http://nd.local:4533/rest/stream?id=7&u=me&t=token&s=salt'
    m.play([m.record(title='Streamed', artist='X', path=url, name='Streamed')], 0); ticks(m, 2)
    expect(not any(c[0] == 'open' and c[1].startswith('http') for c in m.calls_all) and m.text_of('vu_status') == line(), 'a streamed track: its address is never opened, no DR')
    m = page(None)
    expect(m.text_of('vu_status') == line(), f'the file missing: no DR ({m.text_of("vu_status")})')


def preview_tests(ctx):
    """The emulated frames: out/preview/vu-emu-playing.png and vu-emu-paused.png, with the labels' text as the AWTK labels draw it."""
    expect = ctx.expect
    import time as _t
    m = opened(title='Midnight City', artist='M83', pos=79, length=243); m.signal(0.17, 0.12, 0.99, 0.4); settle(m, 150, 10)
    tm = _t.gmtime(m.wall + m.tz); clock = f'{tm.tm_hour:02d}:{tm.tm_min:02d}'
    f = dict(title='Midnight City', artist='M83', pos=79, len=243, fmt='FLAC', vol=42, clock=clock, playing=True, vu=[vu_of(0.17), vu_of(0.12)], peak=[True, False])
    dump(m, 'playing', f)
    p = opened(status=3, title='Midnight City', artist='M83', pos=79, length=243)
    dump(p, 'paused', dict(f, playing=False, vu=[None, None], peak=[False, False]))
    ok = os.path.getsize(os.path.join(OUT, 'vu-emu-playing.png')) > 20000 and os.path.getsize(os.path.join(OUT, 'vu-emu-paused.png')) > 20000
    expect(ok, 'out/preview/vu-emu-playing.png and vu-emu-paused.png written')
    # landscape draws its own text (vp_land_text): the emulator gives it the built font's real glyphs
    from stb_raster import StbFont
    q = opened(title='Midnight City', artist='M83', pos=79, length=243); q.stb_font = StbFont(os.path.join(WORK, 'rootfs', 'release/assets/default/raw/fonts/default.ttf'))
    q.signal(0.17, 0.12, 0.99, 0.4); settle(q, 150, 10)
    q.gesture((150, 120), (150, 120)); q.mock_ms += 150; q.gesture((150, 120), (150, 120))
    settle(q, 20, 10); q.paint()
    land = q.frame().convert('RGB').rotate(90, expand=True)
    land.save(os.path.join(OUT, 'vu-emu-landscape.png'))
    title = land.crop((16, 190, 464, 218)).convert('L').getextrema()
    expect(land.size == (480, 320) and title[1] - title[0] > 100, f'out/preview/vu-emu-landscape.png written, its title line drawn ({land.size}, {title})')


SECTIONS = [layout_tests, wanted_tests, float_tests, exact_tests, native_tests, none_tests, timing_tests, merge_tests, art_tests,
            page_tests, level_tests, step_tests, kick_tests, lamp_tests, pixel_tests, motion_tests, touch_tests, view_memory_tests, top_tests, mark_tests, peak_lamp_tests, text_tests, life_tests, auto_tests, beat_tests, dr_tests,
            preview_tests]


