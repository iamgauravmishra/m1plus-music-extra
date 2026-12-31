"""Our pages' parallax push (patch/pagepush.c, docs/modules/boot.md "M1+ page slides"): the "m1_push" animator registered once (not with the kill switch), its creator
(stock's slide_left with our vtable, a slide_left of another vtable left alone), our draw of the page beneath (percent x w / 3 to the left, the open's and the close's
percent alike), and the hint our pages take (M1_PUSH once registered, else M1_SLIDE)."""
import os, re, struct
from harness import *   # noqa: F401,F403  (test/patch.py initialises the harness before loading a module)

KILL = '/mnt/mmc/m1plus-off'
VT = O['WA_SLIDE_LEFT_VT']
S = dict(re.findall(r'#define (M1_PUSH|M1_SLIDE|PP_NAME) "([^"]*)"', open(os.path.join(ROOT, 'patch', 'offsets.inc')).read()))   # the hint strings (O holds numbers)


class PM(Machine):
    """The factory, slide_left's create and the lcd's draw, as the payload calls them."""
    def __init__(self):
        super().__init__()
        self.regs, self.draws, self.vt_at = [], [], VT
        self.vtmem = self.alloc(4 * O['WA_VT_WORDS'])
        self.u.mem_write(self.vtmem, struct.pack('<8I', 0x764234, 0x764234, 0xd0, 1, 0x6d68b0, 0, 0x6d690c, 0x6917c4))

    def _hook(self, u, address, size, _):
        name = self.handlers.get(address)
        (a0, a1, a2, a3), ret = (u.reg_read(r) for r in (UC_MIPS_REG_A0, UC_MIPS_REG_A1, UC_MIPS_REG_A2, UC_MIPS_REG_A3)), None
        if name == 'window_animator_factory': ret = self.factory
        elif name == 'window_animator_factory_register':
            self.regs.append((a0, self.cstr_at(a1), a2)); ret = 0
        elif name == 'window_animator_slide_left_create':
            self.made = (a0, a1)
            wa = self.alloc(0xd0); self.u.mem_write(wa, bytes(0xd0)); self.setword(wa + O['WA_VT'], self.vt_at); self.wa = wa; ret = wa
        elif name == 'lcd_draw_image':
            self.draws.append((a0, a1, struct.unpack('<4f', self.u.mem_read(a2, 16)), struct.unpack('<4f', self.u.mem_read(a3, 16)))); ret = 0
        if ret is None: return super()._hook(u, address, size, _)
        u.reg_write(UC_MIPS_REG_V0, ret & 0xffffffff)
        u.reg_write(UC_MIPS_REG_PC, u.reg_read(UC_MIPS_REG_RA))
    factory = 0x5a5a00

    def cstr_at(self, a):
        return bytes(self.u.mem_read(a, 32)).split(b'\0')[0].decode()


def booted(kill=False, factory=None):
    m = PM()
    if kill: m.fs[KILL] = b''
    if factory is not None: m.factory = factory
    m.call(PSYMS['pp_boot'], count=200000)
    return m


def boot_tests(ctx):
    expect = ctx.expect
    m = booted()
    expect([(f, n) for f, n, _ in m.regs] == [(PM.factory, 'm1_push')] and S['PP_NAME'] == 'm1_push' and m.call(PSYMS['pp_ready'], count=1000) == 1,
           f'home_boot registers "m1_push" with stock\'s factory once ({m.regs})')
    m.call(PSYMS['pp_boot'], count=200000)
    expect(len(m.regs) == 1, 'a second boot registers nothing more')
    k = booted(kill=True)
    expect(not k.regs and k.call(PSYMS['pp_ready'], count=1000) == 0, 'the kill switch: nothing registered, our pages keep stock\'s slide')
    n = booted(factory=0)
    expect(not n.regs and n.call(PSYMS['pp_ready'], count=1000) == 0, 'no factory: nothing registered')
    expect(S['M1_PUSH'] == S['M1_SLIDE'].replace('slide_left', 'm1_push'), 'M1_PUSH is M1_SLIDE\'s timing and curve under our name')


def create_tests(ctx):
    expect = ctx.expect
    m = booted(); m.vt_at = m.vtmem
    create = m.regs[0][2]
    wa = m.call(create, a0=1, a1=0x777000, count=200000)
    expect(m.made == (1, 0x777000) and wa == m.wa and m.word(wa + O['WA_VT']) == m.vtmem, 'the creator makes stock\'s slide_left with the hint\'s args; one of another vtable is left as it is')
    m2 = booted(); create = m2.regs[0][2]   # (demo's data is mapped: stock's slide_left vtable at 0x9809f0)
    wa = m2.call(create, a0=0, a1=0x777000, count=200000)
    vt = m2.word(wa + O['WA_VT'])
    words = struct.unpack('<8I', m2.u.mem_read(vt, 32))
    expect(vt not in (VT, 0) and words[:6] == (0x764234, 0x764234, 0xd0, 1, 0x6d68b0, 0) and words[7] == 0x6917c4 and words[6] == PSYMS['pp_draw_prev'],
           f'stock\'s slide_left gets a copy of its vtable with our draw_prev, the rest stock\'s ({[hex(w) for w in words]})')
    wa2 = m2.call(create, a0=1, a1=0, count=200000)
    expect(m2.word(wa2 + O['WA_VT']) == vt, 'every push shares the one copy')


def draw_tests(ctx):
    expect = ctx.expect
    m = PM()
    win, canvas, lcd, wa = m.alloc(0x80), m.alloc(0x80), m.alloc(0x80), m.alloc(0xd0)
    m.u.mem_write(win, struct.pack('<4i', 0, 30, 320, 450)); m.setword(canvas + O['CANVAS_LCD'], lcd)
    m.setword(wa + O['WA_PREV_WIN'], win); m.setword(wa + O['WA_CANVAS'], canvas)
    def draw(p, ratio=1.0):
        m.u.mem_write(wa + O['WA_RATIO'], struct.pack('<f', ratio)); m.u.mem_write(wa + O['WA_PERCENT'], struct.pack('<f', p))
        m.draws = []; m.call(PSYMS['pp_draw_prev'], a0=wa, count=200000)
        return m.draws
    (l, img, src, dst), = draw(0.0)
    expect(l == lcd and img == wa + O['WA_PREV_IMG'] and src == dst == (0.0, 30.0, 320.0, 450.0), f'percent 0 (out of view): the page beneath in its place, all of it ({src}, {dst})')
    (_, _, src, dst), = draw(1.0)
    expect(src == (107.0, 30.0, 213.0, 450.0) and dst == (0.0, 30.0, 213.0, 450.0), f'percent 1 (in): a third of the width to the left ({src}, {dst})')
    (_, _, src, dst), = draw(0.5)
    expect(src[0] == 53.0 and dst[2] == 267.0 and src[0] + dst[2] == 320, f'half way: a sixth ({src}, {dst})')
    (_, _, src, dst), = draw(0.5, 2.0)
    expect(src == (106.0, 60.0, 534.0, 900.0) and dst == (0.0, 30.0, 267.0, 450.0), 'the source in the lcd\'s pixels (the ratio), as stock\'s draw')
    m.setword(canvas + O['CANVAS_LCD'], 0)
    expect(draw(1.0) == [], 'no lcd: nothing drawn')


def hint_tests(ctx):
    expect = ctx.expect
    for kill, hint in ((False, S['M1_PUSH']), (True, S['M1_SLIDE'])):
        m = booted(kill=kill)
        for f in ('m1_back', 'm1_slide_in'): m.handlers.pop(PSYMS[f])   # the real ones (the harness makes them plain for the other tests)
        m.u.mem_write(m.wm + O['WM_ANIMATOR'], bytes(4))
        win = m.alloc(0x40); m.u.mem_write(win, bytes(0x40)); m.setword(win + O['WIDGET_NAME'], m.cstr('m1plus_test'))
        m.call(PSYMS['m1_slide_in'], a0=win, count=200000)
        expect(m.props.get((win, 'open_anim_hint')) == hint, f'{"the kill switch" if kill else "registered"}: our page opens with {hint}')
        m.top_main = win
        m.call(PSYMS['m1_back'], count=200000)
        expect(m.props.get((win, 'close_anim_hint')) == hint, f'and its Back closes with {hint}')


SECTIONS = [boot_tests, create_tests, draw_tests, hint_tests]
