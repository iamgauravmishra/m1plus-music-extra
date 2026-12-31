"""List gestures (patch/scroll.c): demo's own stock scroll_view, list_item and widget pointer-dispatch code (the window
manager's entry points widget_on_pointer_down / _move / _up and everything below them: hit testing, grab, the abort), executed
under Unicorn on a tree of real widget structs (list_view > scroll_view > list_item rows), with only the leaves mocked (timers,
animators, the emitter, widget states). Every scenario runs twice: with the slot of g_scroll_view_vtable zeroed, which is the
stock app (the failing gestures reproduce), and with the payload's hook in it (they are fixed); the gestures that must keep
working are checked in both."""
import struct
from harness import *   # noqa: F401,F403  (test/patch.py initialises the harness before loading a module)

SLOT = pod.SCROLL_SLOT
CLICK = O['EVT_CLICK']
ROW_H, ROWS, SV_W, SV_H = 64, 20, 310, 450
KILL_SD, KILL_FLASH = '/mnt/mmc/m1plus-off', '/mnt/data/m1plus-off'



ORIG = '/mnt/data/m1plus/list-scroll-original'


class SM(StockEventMachine):
    """The machine: demo's code and data, the payload, and the gesture mocks. log holds what the last pointer event caused."""
    EXTRA = ("widget_animator_destroy",)

    def __init__(self, hooked, glide=True):
        super().__init__()
        self.u.mem_write(SLOT, struct.pack("<I", PSYMS["m1plus_scroll_event"] if hooked else 0))
        if glide: self.fs[ORIG] = b'0\n'   # Settings > Developer > Original Scrolling off: the glide (its default, on, is stock's fling: orig_tests)

    def build(self, yslide=1, xslide=0, snap=0, button=False, virt=None):
        """root > list_view > scroll_view > ROWS list_item rows; row 0 also holds a switch image and, with button, an up-arrow button."""
        self.root = self.widget(LV_VT, 0, 0, 320, SV_H)
        self.lv = self.widget(LV_VT, 0, 0, 320, SV_H, self.root)
        self.sv = sv = self.widget(SV_VT, 0, 0, SV_W, SV_H, self.lv)
        self.kids(self.root, [self.lv]); self.kids(self.lv, [sv])
        self.rows = [self.widget(LI_VT, 0, i * ROW_H, SV_W, ROW_H, sv, emitter=True) for i in range(ROWS)]
        self.kids(sv, self.rows)
        self.switch = self.widget(IMG_VT, 240, 12, 40, 40, self.rows[0])
        kids = [self.switch]
        self.button = None
        if button:
            self.button = self.widget(BTN_VT, 180, 0, 40, ROW_H, self.rows[0], emitter=True); kids.append(self.button)
        self.kids(self.rows[0], kids)
        for off, v in ((0x78, SV_W), (0x7c, virt or ROWS * ROW_H), (0xec, 0x615650)): self.setword(sv + off, v)   # virtual size (virt: a long list, rows past ROWS not built); scroll_view_create's clamp hook
        self.u.mem_write(sv + 0x90, bytes([xslide, yslide, snap]))
        speed = self.word(0x75e544); self.setword(sv + 0x88, speed); self.setword(sv + 0x8c, speed)   # the speed scales scroll_view_create stores

    # ---- the window manager's pointer events
    def play(self, steps):
        """steps: (d|m|u, x, y[, ms since the last event]); returns the rows that got a click, in order."""
        out = []
        for s in steps:
            self.pointer(s[0], s[1], s[2], *s[3:])
            out += self.clicks()
        return out

    def pointer(self, kind, x, y, dt=16, abort=False, root=None, t=None):
        """As the harness's, the main loop getting to each touch as it comes (time_now_ms is the touch's time) unless t gives the touch thread's own."""
        if t is None: self.clock = self.t + dt
        return super().pointer(kind, x, y, dt, abort, root, t)

    def clicks(self): return [e[1] for e in self.log if e[0] == 'emit' and e[2] == CLICK]
    def gliding(self): return any(v[1] == PSYMS['sc_glide_tick'] and v[0] == self.sv for v in self.wtimers.values())
    def glide(self, ms=6000):
        """Run the glide's frames (the clock steps M1_FADE_MS a frame): the offsets it set, frame by frame."""
        out = []
        for _ in range(ms // O['M1_FADE_MS']):
            if not self.gliding(): break
            self.run_wtimers(O['M1_FADE_MS'], PSYMS['sc_glide_tick']); out.append(self.yoff())
        return out
    def flings(self): return self.wa() != 0 or self.gliding()   # stock's animator, or the glide
    def yoff(self): return struct.unpack('<i', self.u.mem_read(self.sv + 0x84, 4))[0]
    def wa(self): return self.word(self.sv + 0xe8)
    def row_at(self, y): return self.rows[(y + self.yoff()) // ROW_H]
    def row_flags(self, row): return tuple(self.u.mem_read(row + 0x7c, 3))     # list_item: cancelled, pressed, down


def swipe(speed, hz, moves, y0=430, gap=None, lift=None, burst=None, drop=None, x=100):
    """A swipe up at speed px/s sampled at hz: the press, moves samples, the release one sample on (the finger still moving). lift: the release at the last
    move's place, lift ms after it (the panel repeating it as the finger goes). burst: stall ms before the first move, then every sample at that one time (a
    frame that held them back, stamped when the main loop got to them). drop: the moves after the second lost (a full queue), the release drop ms later, where
    the finger got to."""
    dt = 1000 // hz
    step = speed * dt // 1000
    out = [('d', x, y0, 0)]
    for i in range(1, moves + 1): out.append(('m', x, y0 - step * i, dt))
    out.append(('u', x, y0 - step * (moves + 1), dt))
    if lift is not None: out[-1] = ('u', x, y0 - step * moves, lift)
    if burst is not None: out = [out[0], (*out[1][:3], burst)] + [(*e[:3], 0) for e in out[2:]]
    if drop is not None: out = out[:3] + [('u', x, y0 - 2 * step - speed * drop // 1000, drop)]
    return out


def law(v):
    """Android's fling law as patch/scroll.c sc_fling_law: (distance px, time ms) for a release at v px/s."""
    c, r = O['SC_FLING_C'], 2.3582
    a = 0.35 * abs(v) / c
    return c * a ** (r / (r - 1)), 1000 * a ** (1 / (r - 1))


def glided(m):
    """The glide after the release, to its end: how far it took the list (px)."""
    start = m.yoff(); m.glide(8000)
    return m.yoff() - start


def long_list(hooked=True): m = SM(hooked); m.build(virt=5000 * ROW_H); return m


def machine(hooked, steps=(), **build):
    m = SM(hooked); m.build(**build); m.clicked = m.play(steps)
    return m


FLICK = [('d', 100, 300, 0), ('m', 100, 270), ('m', 100, 200), ('u', 100, 150)]   # a quick swipe up that leaves a fling running
TAP = [('d', 100, 200, 0), ('u', 100, 200, 60)]


def run(ctx):
    expect = ctx.expect
    # -- the data word and everything the payload relies on
    d = built_demo_bytes(); image = bytearray(d)
    expect(struct.unpack_from('<I', d, pod.fileoff(image, SLOT))[0] == PSYMS['m1plus_scroll_event'] and 0xb00000 <= PSYMS['m1plus_scroll_event'] < 0xb00000 + MANIFEST['payload_len'],
           'the built demo has m1plus_scroll_event in the on_event_before_children slot of g_scroll_view_vtable')
    expect(MANIFEST['scroll_edit'] == [hex(SLOT), '0x0', hex(PSYMS['m1plus_scroll_event'])], 'the manifest records the one data word')
    for a, old, what in pod.SCROLL_PINS:   # every pinned word is still the stock word, but the slot itself
        got = struct.unpack_from('<I', d, pod.fileoff(image, a))[0]
        expect(got == (PSYMS['m1plus_scroll_event'] if a == SLOT else old), f'pinned {a:#x} ({what})')

    # -- 1. a swipe never plays a song --------------------------------------------------------------------------------
    holes = [   # the stock app clicks the row under the press in every one of these; each row cancels itself only on a MOVE of 11 px or more
        ('a MOVE of 5 px, UP 62 px away', [('d', 100, 200, 0), ('m', 100, 205), ('u', 100, 262)]),
        ('UP 80 px away, no MOVE at all', [('d', 100, 200, 0), ('u', 100, 280, 40)]),
        ('UP 12 px away, no MOVE', [('d', 100, 200, 0), ('u', 100, 212, 60)]),
        ('MOVEs of 2 px (8 px in all), UP 24 px away', [('d', 100, 200, 0)] + [('m', 100, 200 + 2 * i) for i in range(1, 5)] + [('u', 100, 224)]),
        ('a quick flick: MOVE 9 px, UP 100 px away', [('d', 100, 300, 0), ('m', 100, 291), ('u', 100, 200, 16)]),
        ('a MOVE of 9 px, UP 10 px from the press', [('d', 100, 200, 0), ('m', 100, 209), ('u', 100, 210, 40)]),
    ]
    for name, steps in holes:
        stock, hooked = machine(False, steps), machine(True, steps)
        expect(len(stock.clicked) == 1, f'STOCK {name}: the row under the press gets a click ({len(stock.clicked)})')
        expect(hooked.clicked == [], f'HOOKED {name}: no click ({len(hooked.clicked)})')
        row = hooked.rows[steps[0][2] // ROW_H]
        expect(hooked.row_flags(row) == (0, 0, 0) and hooked.states.get(row) in (None, 'normal'), f'HOOKED {name}: the row dropped its press ({hooked.row_flags(row)})')
        quick = name.startswith('a quick flick')   # stock: no fling (its velocity reads 0: no move dragged), so the list stays put; the hook glides from the finger's speed
        lift = steps[-1][2] - steps[-2][2]   # the hook takes the list to where the finger lifted (stock keeps the last MOVE's offset)
        expect(hooked.yoff() == min(max(0, stock.yoff() - lift), ROWS * ROW_H - SV_H) and ((stock.wa() != 0) or quick) == hooked.gliding() and hooked.wa() == 0, f'{name}: the offset is stock\'s moved to the lift point, and the hook glides where stock flings{" and where it does not move at all" if quick else ""} (offsets {stock.yoff()} / {hooked.yoff()}, stock fling {stock.wa() != 0}, glide {hooked.gliding()}, timers {hooked.wtimers})')
    # the quick flick flings in stock and glides with the hook; the list follows the finger from where the drag was claimed (stock jumps the 30 px of the claim)
    stock, hooked = machine(False, FLICK), machine(True, FLICK)
    expect(stock.wa() != 0 and hooked.wa() == 0 and hooked.gliding() and stock.clicked == hooked.clicked == [], 'a flick: stock\'s animator, the hook\'s glide, no click')
    expect(stock.yoff() == 100 and hooked.yoff() == 70 - (FLICK[-1][2] - FLICK[-2][2]), f'a flick: the list follows from the claim to the lift point (stock {stock.yoff()} px, the hook {hooked.yoff()} px)')

    # drag out and back near the start: a MOVE past the threshold cancels in stock (the row and the scroll_view); the hook adds nothing
    for name, steps in (('out 40 px and back to 3 px', [('d', 100, 200, 0), ('m', 100, 240), ('m', 100, 203), ('u', 100, 203)]),
                        ('a MOVE sampled 62 px out and the next one back', [('d', 100, 200, 0), ('m', 100, 202), ('m', 100, 262), ('m', 100, 202), ('u', 100, 203)])):
        stock, hooked = machine(False, steps), machine(True, steps)
        expect(stock.clicked == [] and hooked.clicked == [], f'{name}: no click, with and without the hook')

    # a genuine tap, a little shaky, or a long press, still clicks the row under the finger (both)
    for name, steps in (('tap', TAP), ('tap with 3 px of jitter', [('d', 100, 200, 0), ('m', 102, 202), ('u', 103, 203, 70)]),
                        ('9 px of movement', [('d', 100, 200, 0), ('u', 100, 209, 70)]), ('a long press, held still', [('d', 100, 200, 0), ('u', 100, 200, 1500)])):
        stock, hooked = machine(False, steps), machine(True, steps)
        expect(stock.clicked == [stock.rows[3]] and hooked.clicked == [hooked.rows[3]], f'{name}: one click on the pressed row, with and without the hook')
    # the 30 ms press highlight timer is still armed by a DOWN on an idle list
    h = machine(True); h.pointer('d', 100, 200)
    expect(h.row_flags(h.rows[3]) == (0, 1, 1) and h.word(h.sv + 0x4c) == h.rows[3] and h.word(h.rows[3] + 0x78) == 0x777,
           'a DOWN on an idle list presses the row, grabs and arms the highlight timer, as stock')

    # a slow drag scrolls and ends without a click, as before
    SLOW = [('d', 100, 300, 0)] + [('m', 100, 300 - 6 * i) for i in range(1, 25)] + [('u', 100, 150, 400)]
    stock, hooked = machine(False, SLOW), machine(True, SLOW)
    expect(stock.yoff() > 100 and hooked.yoff() == stock.yoff() - 12 - (SLOW[-1][2] - SLOW[-2][2]) and stock.clicked == hooked.clicked == [] and not stock.flings() and not hooked.flings(),
           f'a slow drag scrolls the list ({stock.yoff()} / {hooked.yoff()} px: the 12 px of the claim are not jumped) with no click and no fling, with and without the hook')
    # no jump: the first move after the claim moves the list by that move only
    for hooked_ in (False, True):
        m = machine(hooked_, [('d', 100, 300, 0), ('m', 100, 294), ('m', 100, 288), ('m', 100, 282)])
        expect(m.yoff() == (6 if hooked_ else 18), f'{"HOOKED" if hooked_ else "STOCK"}: the first scrolling move moves the list {m.yoff()} px')

    # what the hook leaves alone: a horizontal drag in a vertical list (a slider in a row), a list that cannot scroll, a page-snapping scroll_view
    for name, steps, kw in (('a horizontal drag of 75 px in a vertical list', [('d', 100, 200, 0), ('m', 130, 201), ('u', 175, 201, 60)], {}),
                            ('a swipe on a list that cannot scroll', [('d', 100, 200, 0), ('u', 100, 280, 40)], dict(yslide=0)),
                            ('a swipe on a page-snapping scroll_view', [('d', 100, 200, 0), ('u', 100, 280, 40)], dict(snap=1))):
        stock, hooked = machine(False, steps, **kw), machine(True, steps, **kw)
        expect(len(stock.clicked) == 1 and len(hooked.clicked) == 1, f'{name}: as stock')

    # -- 2. a touch on a coasting list stops it and presses nothing ---------------------------------------------------
    # stock's coast (the hook's glide without a timer falls back to it, so the DOWN path for a live animator is still tested) and the glide
    for hooked, mode in ((False, 'stock'), (True, 'animator'), (True, 'glide')):
        tag = 'HOOKED' if hooked else 'STOCK'
        m = SM(hooked); m.build(); m.wtimer_fail = mode == 'animator'; m.play(FLICK)
        wa = m.wa()
        if mode != 'glide': expect(wa != 0 and m.word(wa + 0x28) == 1, f'{tag} {mode}: the fling leaves a running scroll animator')
        else: expect(wa == 0 and m.gliding(), 'HOOKED: the flick glides')
        if mode == 'glide': m.glide(48)
        row = m.row_at(200)
        m.pointer('d', 100, 200, 100)
        down = list(m.log)
        m.pointer('u', 100, 200, 60)
        if not hooked:
            expect(m.clicks() == [row], 'STOCK: a tap on the coasting list clicks the row under the finger')
            expect(m.wa() == wa and not any(e[0] == 'anim_destroy' for e in down), 'STOCK: the touch does not stop the coast')
        else:
            expect(m.clicks() == [], f'HOOKED {mode}: a tap on the coasting list clicks nothing ({len(m.clicks())})')
            if mode == 'animator': expect(m.wa() == 0 and ('anim_destroy', wa) in down and m.word(wa + 0x28) == 0, 'HOOKED: the animator is destroyed and the scroll_view forgets it')
            else: expect(m.wa() == 0 and not m.gliding() and any(c[0] == 'widget_remove_timer' for c in m.calls_all), 'HOOKED: the glide stops: its timer goes')
            expect(('simple', m.sv, 0x14f) in down and ('simple', m.sv, 0x151) in down, f'HOOKED {mode}: the stock end-of-scroll events are sent')
            expect(m.row_flags(row) == (0, 0, 0) and m.states.get(row) in (None, 'normal') and m.word(m.sv + 0x4c) == 0, f'HOOKED {mode}: the row was never pressed')
            y = m.yoff()
            expect(m.play(TAP) == [m.row_at(200)] and m.yoff() == y, f'HOOKED {mode}: the next plain tap clicks the row, and the list stays')
    # a drag that starts on a coasting list scrolls it from there (stock: the list ignores the finger until the animation ends)
    for hooked in (False, True):
        m = machine(hooked, FLICK)
        before = m.yoff()
        m.play([('d', 100, 300, 100)] + [('m', 100, 300 - 8 * i) for i in range(1, 12)] + [('u', 100, 212, 400)])
        moved = abs(m.yoff() - before)
        if hooked: expect(moved > 0 and m.wa() == 0 and m.clicks() == [], f'HOOKED: a drag that starts on the coasting list scrolls it ({moved} px)')
        else: expect(moved == 0, f'STOCK: the finger cannot move the coasting list ({moved} px)')
    # a coast that is not a live animator of the list is left to stock (a stale pointer is never destroyed)
    m = SM(True); m.build(); m.wtimer_fail = True; m.play(FLICK); an = m.wa(); m.setword(an + 0x28, 4)   # finished
    m.play(TAP)
    expect(not any(e[0] == 'anim_destroy' for e in m.log) and m.wa() == an, 'an animator that is not running is left to stock')

    # -- 2b. the glide: from the finger's speed, slowing down, a soft stop at the end; covers decode once it is slow; another writer or a touch stops it
    maxy = ROWS * ROW_H - SV_H
    m = machine(True, [('d', 100, 300, 0), ('m', 100, 280), ('m', 100, 260), ('u', 100, 250)])
    start = m.yoff(); fast0 = m.call(PSYMS['m1_glide_fast'], a0=m.sv)
    ys = m.glide()
    want = start + round(law(2125)[0])   # the least-squares slope of 300, 280, 260, 250, each sample counted SC_GLIDE_DT_MS (8 ms) on: 2.125 px/ms
    steps = [b - a for a, b in zip([start] + ys, ys)]
    expect(start == 30 and abs(ys[-1] - want) <= 1 and not m.gliding(), f'a short flick glides to its target, the fling law\'s distance for its speed ({start} -> {ys[-1]}, want {want})')
    expect(all(d >= 0 for d in steps) and all(steps[i + 1] <= steps[i] + 1 for i in range(len(steps) - 1)), f'it slows down all the way ({steps[:6]} ... {steps[-4:]})')
    expect(('simple', m.sv, 0x14f) in m.log and ('simple', m.sv, 0x151) in m.log, 'the end of the glide sends stock\'s end-of-scroll events')
    expect(fast0 == 1 and m.call(PSYMS['m1_glide_fast'], a0=m.sv) == 0, 'grid_moving: covers wait while the glide is fast, and decode again once it is slow or over')
    m = machine(True, FLICK); ys = m.glide()
    steps = [b - a for a, b in zip([70] + ys, ys)]
    expect(ys[-1] == maxy and max(ys) == maxy and not m.gliding(), f'a flick past the end stops at the end, with no overshoot ({ys[-1]} of {maxy})')
    expect(steps[-1] <= steps[0] // 4, f'and slows into it (first step {steps[0]} px, last {steps[-1]} px)')
    # a long press that ends in a flick glides (stock: no fling after a press of 200 ms)
    LATE = [('d', 100, 300, 0), ('m', 100, 299, 600), ('m', 100, 270), ('m', 100, 230), ('u', 100, 200)]
    stock, hooked = machine(False, LATE), machine(True, LATE)
    expect(not stock.flings() and hooked.gliding(), f'a flick after a long hold: stock does not fling ({stock.flings()}), the hook glides ({hooked.gliding()})')
    # a finger that stood before it lifted does not glide
    m = machine(True, [('d', 100, 300, 0), ('m', 100, 270), ('m', 100, 230), ('u', 100, 230, 150)])
    expect(not m.flings(), 'a finger that stood 150 ms before the release: no glide')
    # another writer (a list scrolled to the playing song, a layout) stops the glide where it put the list
    m = machine(True, FLICK); m.glide(48); m.setword(m.sv + 0x84, 5)
    m.run_wtimers(32, PSYMS['sc_glide_tick'])
    expect(m.yoff() == 5 and not m.gliding(), f'another writer of the offset stops the glide ({m.yoff()})')
    # the kill switch: stock's fling
    m = SM(True); m.build(); m.present.add(KILL_SD); m.play(FLICK)
    expect(m.wa() != 0 and not m.gliding() and m.yoff() == 100, 'kill switch: stock\'s fling, and the claim jump as stock')
    # a horizontal list and a page-snapping one keep stock's fling
    for kw in (dict(xslide=1, yslide=1), dict(snap=1)):
        m = machine(True, FLICK, **kw)
        expect(not m.gliding(), f'{kw}: no glide')

    # -- 2c. fast swipes on a long list (Songs with 5,000 rows): the distance grows with the finger's speed whatever the panel's rate, the samples a frame
    # held back, a late lift or moves a full queue lost; quick swipes the same way add up
    stack = O['SC_GLIDE_STACK_PPS']
    def dist(steps):
        m = long_list(); m.play(steps); return glided(m), m
    for hz in (60, 120):
        for moves in (2, 3, 4):
            ds = [dist(swipe(v, hz, moves))[0] for v in (800, 1600, 3200)]
            print(f'  glide at {hz} Hz, {moves} moves, 800 / 1600 / 3200 px/s: {ds} px')
            # the speed counts each sample SC_GLIDE_DT_MS after the one before, whatever the rate (the glide through 1.30.0): px per sample x 125
            vs = [min((v * (1000 // hz) // 1000) * 1000 // O['SC_GLIDE_DT_MS'], O['SC_GLIDE_MAX_PPS']) for v in (800, 1600, 3200)]
            expect(0 < ds[0] < ds[1] <= ds[2] and all(abs(d - law(v)[0]) <= law(v)[0] / 4 for d, v in zip(ds, vs)),
                   f'{hz} Hz, {moves} moves: the glide grows with the px a sample, the fling law\'s distance for them at 8 ms a sample ({ds}, {vs} px/s)')
    # the fling law (Android's OverScroller): distance and time both grow with the speed, so a slow release goes a little way briefly; one swipe is capped at
    # SC_GLIDE_MAX_PPS (19 rows of 64 px). The coordinator's table: 300 px/s 20 px 0.19 s ... 3200 px/s 1216 px 1.09 s
    frame = O['M1_FADE_MS']
    for v, dd, tt in ((300, 20, 190), (500, 48, 280), (800, 110, 390), (1200, 221, 530), (1500, 326, 620), (2000, 537, 770), (2600, 848, 930), (3200, 1216, 1090)):
        expect(abs(law(v)[0] - dd) <= 2 and abs(law(v)[1] - tt) <= 10, f'the law at {v} px/s: {dd} px in {tt} ms ({law(v)[0]:.0f}, {law(v)[1]:.0f})')
    for v in (300, 500, 800, 1200, 1500, 2000, 2600, 3200, 6000):
        m = long_list(); m.play(swipe(v, 120, 14)); start = m.yoff(); n = len(m.glide(8000)); d = m.yoff() - start
        want, ms_ = law(min(v * 8 // 1000 * 125, O['SC_GLIDE_MAX_PPS']))   # (the swipe's whole px per 8 ms sample)
        print(f'  a swipe at {v} px/s: {d} px ({d / ROW_H:.1f} rows), still after {n * frame} ms; the law {want:.0f} px in {ms_:.0f} ms')
        expect(abs(d - want) <= max(4, want * 0.15) and n * frame <= ms_ + 2 * frame and not m.gliding(),
               f'{v} px/s: the law\'s {want:.0f} px within 15 % ({d}) and still by its {ms_:.0f} ms ({n * frame} ms)')
    # a slight scroll: a slow short drag stays put, a slow longer one glides a little and ends within 0.2 s
    nudge = [('d', 100, 300, 0)] + [('m', 100, 300 - 2 * i, 8) for i in range(1, 5)] + [('u', 100, 291, 8)]
    expect(dist(nudge)[0] == 0, f'a nudge of 9 px at 250 px/s: no glide ({dist(nudge)[0]})')
    slight = [('d', 100, 300, 0)] + [('m', 100, 300 - 2 * i, 8) for i in range(1, 17)] + [('u', 100, 266, 8)]
    m = long_list(); m.play(slight); start = m.yoff(); n = len(m.glide(8000)); d = m.yoff() - start
    expect(0 <= d <= 30 and n * frame <= 200 + frame, f'a slight scroll at about 300 px/s: at most a few px more, still within 0.2 s ({d} px, {n * frame} ms)')
    slow = [('d', 100, 300, 0)] + [('m', 100, 300 - i, 8) for i in range(1, 60)] + [('u', 100, 240, 8)]
    expect(dist(slow)[0] == 0, f'a slow drag of 60 px at 125 px/s: no glide ({dist(slow)[0]})')
    late = [('d', 100, 300, 0)] + [('m', 100, 300 - 20 * i, 16) for i in range(1, 5)] + [('u', 100, 220, 210)]
    expect(dist(late)[0] == 0, f'a swipe whose finger stood still 210 ms at the place it lifted: no glide, by the touch times ({dist(late)[0]})')
    end = law(O['SC_GLIDE_MAX_PPS'])[1]
    for rh, n_rows in ((50, 12), (52, 12), (64, 9)):   # a short page (Settings, a small album): the glide stops at the end, and no later
        m = SM(True); m.build(virt=rh * n_rows); m.play(swipe(2600, 120, 3)); n = len(m.glide(8000))
        expect(m.yoff() == max(0, rh * n_rows - SV_H) and n * frame <= end + frame, f'a short page of {n_rows} rows of {rh} px: the glide stops at its end ({m.yoff()}) by {end:.0f} ms ({n * frame} ms)')
    # the owner's "it does not follow my finger": the same swipe goes the same way, a finger that stopped does not glide
    import random
    rnd = random.Random(7)
    def jitter(steps, ms):
        return [steps[0]] + [(*e[:3], max(0, e[3] + rnd.randint(-ms, ms))) for e in steps[1:]]
    base = swipe(1600, 120, 6)
    ds = [dist(jitter(base, 4))[0] for _ in range(12)]
    print(f'  the same 1600 px/s swipe, touch times 4 ms early or late: {sorted(ds)} px')
    expect(min(ds) > 0 and (min(ds) / max(ds)) ** (1 / 1.7364) >= 0.85, f'the same swipe with uneven touch times: the speeds it reads are within 15 % (distance grows as speed^1.74: {min(ds)} .. {max(ds)} px)')
    for hold, moves in ((30, True), (60, False), (100, False)):
        d = dist(swipe(1600, 120, 4, lift=hold))[0]
        expect((d > 0) == moves, f'a finger that stood {hold} ms before it lifted: {"a glide" if moves else "no glide"} ({d} px)')
    slow_end = [('d', 100, 430, 0)] + [('m', 100, y, 8) for y in (412, 394, 380, 372, 368, 366)] + [('u', 100, 365, 8)]
    expect(dist(slow_end)[0] < dist(swipe(2200, 120, 6))[0] // 2, f'a swipe that slows before the lift goes less far than one at its first speed ({dist(slow_end)[0]} / {dist(swipe(2200, 120, 6))[0]})')
    m = long_list(); m.play(swipe(1600, 120, 3, lift=8)); end = m.yoff(); m.glide(8000)
    expect(m.yoff() - end > 0 and m.yoff() >= 1600 * 3 * 8 // 1000, f'the list goes to where the finger lifted first ({m.yoff()})')
    m = long_list(); m.play(swipe(2400, 120, 3)); m.glide(100)
    slow = [(*e[:3], 100 if j == 0 else e[3]) for j, e in enumerate(swipe(600, 120, 3))]
    m.play(slow); start = m.yoff(); m.glide(8000)
    expect(m.yoff() - start <= dist(swipe(600, 120, 3))[0] * 5 // 4 + 2, f'a slow swipe soon after a press stopped a glide does not take that glide\'s speed ({m.yoff() - start} px)')
    for stall in (40, 80, 150):
        ds = [dist(swipe(v, 120, 3, burst=stall))[0] for v in (800, 1600, 3200)]
        print(f'  glide after a {stall} ms held-back frame, 800 / 1600 / 3200 px/s: {ds} px')
        expect(0 < ds[0] < ds[1] < ds[2], f'the samples of a held-back frame ({stall} ms) share one time: still a glide, growing with the finger\'s speed ({ds})')
    for hz in (60, 120):
        plain, late = dist(swipe(1600, hz, 3))[0], dist(swipe(1600, hz, 3, lift=30))[0]
        expect(abs(late - plain) <= plain // 4, f'{hz} Hz: a release at the last move\'s place 30 ms on (the finger lifting) glides as far ({plain} / {late})')
    d, m = dist(swipe(1600, 120, 4, drop=150))
    expect(d > 0, f'moves a full queue lost, the release 150 ms after the last one, far from it: still a glide ({d})')
    expect(dist(swipe(1600, 120, 3, lift=150))[0] == 0, 'a finger that stood 150 ms before it lifted: no glide')
    one = dist(swipe(2400, 120, 3))[0]
    m = long_list(); ds = []
    for i in range(5):
        if i: m.play([(*e[:3], 100 if j == 0 else e[3]) for j, e in enumerate(swipe(2400, 120, 3))][:1]); m.play(swipe(2400, 120, 3)[1:])
        else: m.play(swipe(2400, 120, 3))
        start = m.yoff(); m.glide(100 if i < 4 else 8000); ds.append(m.yoff() - start)
    print(f'  five quick swipes at 2400 px/s: {ds} px ({one} alone)')
    expect(ds[4] > 2 * one and m.clicks() == [] and max(ds) <= law(stack)[0] + 1, f'five quick swipes up: each goes on with what was left, up to {stack} px/s ({one} alone; {ds})')
    m = long_list(); m.play(swipe(2400, 120, 3)); m.glide(100)
    m.play([('d', 100, 300, 100), ('u', 100, 300, 60)])
    still = m.yoff()
    expect(not m.gliding() and m.clicks() == [] and (m.glide(200), m.yoff())[1] == still, 'a still press on the gliding list stops it there, no click, no glide')
    m = long_list(); m.play(swipe(2400, 120, 3)); m.glide(100)
    back = [('d', 100, 100, 100)] + [(k, x, 200 - y + 200, *t) for k, x, y, *t in swipe(2400, 120, 3, y0=300)[1:]]
    m.play(back); start = m.yoff(); m.glide(8000)
    expect(start - m.yoff() <= one * 5 // 4, f'a swipe the other way does not add the glide it stopped ({start - m.yoff()}, {one} alone)')
    nxt = [(*e[:3], 100 if j == 0 else e[3]) for j, e in enumerate(swipe(2400, 120, 3))]
    m = long_list(); m.play(swipe(2400, 120, 3)); m.glide(100)
    m.play(nxt[:1]); m.call(PSYMS['m1_scroll_stop'], a0=m.sv); m.play(nxt[1:]); start = m.yoff(); m.glide(8000)
    expect(0 < m.yoff() - start <= one * 5 // 4, f'a jump meanwhile (the A-Z rail: m1_scroll_stop): the swipe after it is a fresh one ({m.yoff() - start}, {one} alone)')
    m = long_list(); m.play(swipe(2400, 120, 3)); m.glide(100)
    m.setword(PSYMS['m1_lift_sv'], m.sv); m.play(nxt); start = m.yoff(); m.glide(8000); m.setword(PSYMS['m1_lift_sv'], 0)
    expect(not m.gliding() and m.yoff() == start, f'a row lifted meanwhile (Edit mode: m1_lift_sv): its drop flings nothing, the stopped glide\'s speed included ({m.yoff() - start})')

    # -- 3. the other widgets in a row: the up-arrow button and the switch image of the Main Menu rows ---------------------
    for hooked in (False, True):
        tag = 'HOOKED' if hooked else 'STOCK'
        m = machine(hooked, [('d', 200, 30, 0), ('u', 200, 30, 60)], button=True)
        expect(m.clicked[:1] == [m.button], f'{tag}: a tap on the up-arrow button clicks the button first ({len(m.clicked)} clicks)')
        m = machine(hooked, [('d', 255, 30, 0), ('u', 255, 30, 60)], button=True)
        expect(m.clicked == [m.rows[0]], f'{tag}: a tap on the switch image clicks its row')
        m = machine(hooked, [('d', 100, 30, 0), ('u', 100, 30, 60)], button=True)
        expect(m.clicked == [m.rows[0]], f'{tag}: a tap on the row text clicks its row')
    tap = [('d', 200, 30, 0), ('u', 200, 30, 60)]
    expect(machine(False, tap, button=True).clicked == machine(True, tap, button=True).clicked, 'a tap on the arrow: the same clicks with and without the hook')
    for name, steps in (('arrow', [('d', 200, 30, 0), ('u', 200, 100, 60)]), ('switch', [('d', 255, 30, 0), ('m', 255, 36), ('u', 255, 100, 40)])):
        stock, hooked = machine(False, steps, button=True), machine(True, steps, button=True)
        expect(stock.clicked and hooked.clicked == [], f'a swipe that starts on the {name} (UP 70 px away): stock clicks {len(stock.clicked)}, the hook none')

    # -- 4. the kill switch, the syscalls and the cost ------------------------------------------------------------------
    for kill in (KILL_SD, KILL_FLASH):
        m = SM(True); m.build(); m.present.add(kill)
        expect(len(m.play([('d', 100, 200, 0), ('u', 100, 280, 40)])) == 1, f'kill switch {kill}: a late-drag release is stock (the row clicks)')
        m = SM(True); m.build(); m.present.add(kill); m.play(FLICK)
        expect(m.play(TAP) == [m.row_at(200)] and m.wa() != 0, f'kill switch {kill}: a touch on a coasting list is stock (the row clicks, the coast runs)')
    m = SM(True); m.build()
    seen = []
    def probe(steps):
        for s in steps:
            m.pointer(s[0], s[1], s[2], *s[3:])
            seen.extend(c for c in m.calls if c[0] == 'access')
    probe(TAP)
    expect(seen == [('access', KILL_SD), ('access', KILL_FLASH)], f'the first press reads the kill switch, both files, once: {seen}')
    probe([('d', 100, 200, 100)] + [('m', 100, 200 + i) for i in range(1, 8)] + [('u', 100, 207, 60)] + SLOW + [('d', 100, 200, 0), ('u', 100, 280, 40)] + FLICK)
    expect(len(seen) == 2, 'and never again')
    # instructions of the hook itself (called directly, on a fresh list)
    c = SM(True).count(); c.build()
    e = c.alloc(0x30); c.u.mem_write(e, bytes(0x30))
    cost = {}
    c.play([('d', 100, 200, 0), ('u', 100, 200, 60)])   # (the session's first press read the kill switch)
    for kind in ('m', 'd', 'u'):
        c.setword(e, POINTER_EVT[kind]); c.call(PSYMS['m1plus_scroll_event'], a0=c.sv, a1=e, count=1000); cost[kind] = c.icount
        expect(c.calls == [], f'an idle {kind} event: the hook calls nothing')
    expect(cost['m'] <= 48 and cost['d'] <= 110 and cost['u'] <= 56, f'hook cost per event, instructions: MOVE {cost["m"]}, idle DOWN {cost["d"]}, idle UP {cost["u"]}')
    print(f'  hook cost per event (instructions, incl. call/return): MOVE {cost["m"]}, idle DOWN {cost["d"]}, idle UP {cost["u"]}')

    # -- 5. Settings > Developer > Original Scrolling: on by default (no file) every list keeps stock's fling, exactly as 1.27.0, and nothing of the glide runs; off, the glide.
    # The switch is in force at once, with no restart
    def orig(steps=(), **build):
        m = SM(True, glide=False); m.build(**build); m.clicked = m.play(steps); return m
    LATE2 = [('d', 100, 300, 0), ('m', 100, 299, 600), ('m', 100, 270), ('m', 100, 230), ('u', 100, 200)]
    SLOW = [('d', 100, 300, 0)] + [('m', 100, 300 - 6 * i) for i in range(1, 25)] + [('u', 100, 156, 60)]
    for name, steps in (('a flick', FLICK), ('a flick after a long hold', LATE2), ('a slow drag', SLOW), ('a short flick', [('d', 100, 300, 0), ('m', 100, 280), ('m', 100, 260), ('u', 100, 250)])):
        o, s_ = orig(steps), machine(False, steps)
        expect(not o.gliding() and o.yoff() == s_.yoff() and bool(o.wa()) == bool(s_.wa()) and o.clicks() == [],
               f'original, {name}: stock\'s offset and fling exactly ({o.yoff()} / {s_.yoff()}, fling {bool(o.wa())} / {bool(s_.wa())}), no glide, no click')
    o = orig(FLICK); an = o.wa(); o.play(TAP[:1]); stopped = any(e[0] == 'anim_destroy' for e in o.log) and o.wa() == 0; o.play(TAP[1:])
    expect(an and stopped and o.clicks() == [] and not o.gliding(), f'original: a touch on a coasting list still stops it and clicks nothing (1.27.0) ({an:#x}, {stopped})')
    sw = [('d', 255, 30, 0), ('m', 255, 36), ('u', 255, 100, 40)]
    expect(orig(sw, button=True).clicked == [], 'original: a swipe that starts on a row\'s switch still clicks nothing')
    o = orig(FLICK)
    expect(o.call(PSYMS['m1_glide_fast'], a0=o.sv) == 0, 'original: grid_moving never waits on a glide (there is none)')
    an = o.wa(); o.call(PSYMS['m1_scroll_stop'], a0=o.sv)
    expect(an and o.wa() == 0, 'original: m1_scroll_stop stops stock\'s fling')
    # the switch: its state, the file, in force at once both ways
    o = orig()
    expect(o.call(PSYMS['scroll_orig_setting']) == 1 and ORIG not in o.fs, 'no file: Original Scrolling is on')
    expect(o.call(PSYMS['scroll_orig_toggle']) == 0 and o.fs.get(ORIG) == b'0\n' and o.call(PSYMS['scroll_orig_setting']) == 0, 'the switch off: "0" saved')
    o.play(FLICK)
    expect(o.gliding() and o.wa() == 0, 'and the next flick glides, with no restart')
    expect(o.call(PSYMS['scroll_orig_toggle']) == 1 and o.fs.get(ORIG) == b'1\n' and not o.gliding(), 'on again while it glides: "1" saved, the glide stops where it is')
    o.play(TAP); o.play(FLICK)
    expect(not o.gliding() and o.wa() != 0, 'and the next flick is stock\'s fling again')
    o = orig(); o.fail.add(('rename', ORIG))
    expect(o.call(PSYMS['scroll_orig_toggle']) & 0xffffffff == 0xffffffff and ORIG not in o.fs, 'a file that cannot be written: -1, the setting stays')
    o.fail.discard(('rename', ORIG)); o.play(FLICK)
    expect(not o.gliding() and o.wa() != 0, 'and the lists keep stock\'s fling')

    # -- 5b. Soft ends (sc_resist): past an end a dragged list follows the finger a third as far, in both modes; inside the ends stock's offset exactly; the release springs it back
    PULL = [('d', 100, 100, 0), ('m', 100, 115), ('m', 100, 160), ('m', 100, 190)]
    o, s_ = orig(PULL), machine(False, PULL)
    expect(s_.yoff() == -90 and o.yoff() == -90 // O['SC_RESIST_DIV'], f'original: pulled 90 px down past the top, the list moves a third as far (stock {s_.yoff()}, ours {o.yoff()})')
    o.play([('u', 100, 190)])
    expect(o.wa() != 0 and o.clicks() == [], f'and the release springs it back with stock\'s fling ({o.wa():#x})')
    g = machine(True, PULL)
    expect(g.yoff() == -75 // O['SC_RESIST_DIV'], f'the glide too, from where it claimed the drag ({g.yoff()})')
    bottom = ROWS * ROW_H - SV_H
    o = orig(); o.setword(o.sv + 0x84, bottom); o.play([('d', 100, 400, 0), ('m', 100, 385), ('m', 100, 340), ('m', 100, 280)])
    expect(o.yoff() == bottom + 120 // O['SC_RESIST_DIV'], f'past the bottom: a third of the 120 px ({o.yoff() - bottom})')
    o = orig(); o.setword(o.sv + 0x84, 200); o.play([('d', 100, 300, 0), ('m', 100, 315), ('m', 100, 360), ('m', 100, 400)])
    s_ = machine(False); s_.setword(s_.sv + 0x84, 200); s_.play([('d', 100, 300, 0), ('m', 100, 315), ('m', 100, 360), ('m', 100, 400)])
    expect(o.yoff() == s_.yoff() == 100, f'inside the ends: stock\'s offset exactly ({o.yoff()}, {s_.yoff()})')
    o = orig(PULL[:2] + [('m', 100, 140)])
    expect(o.yoff() == -40 // O['SC_RESIST_DIV'] + (1 if -40 % O['SC_RESIST_DIV'] else 0) or o.yoff() == -13, f'a short pull: rounded towards the end ({o.yoff()})')
    o = orig(PULL, snap=1)
    expect(o.yoff() != -30, 'a page-snapping list is stock\'s')

    # -- 6. Original Scrolling on is 1.27.0's list, touch times included. The touch thread (hook 45) now stamps each sample when the panel gives it; 1.27.0's
    # stock emitter_dispatch stamped it when the main loop got to it, so the samples a busy frame held back shared one time. Each track: (kind, y, the touch
    # thread's time, the main loop's time). The reference is 1.27.0: the event carries the main loop's time. The new list with the switch on gets the touch
    # thread's time and must end the same; stock reading the touch thread's time (1.29.0's original state) must not, for the held-back frames
    def replay(track, ref=False, hooked=True, glide=False):
        m = SM(hooked, glide=glide); m.build(virt=5000 * ROW_H)
        for kind, y, t_in, t_ml in track:
            m.clock = t_ml; m.pointer(kind, 100, y, t=t_ml if ref else t_in)
        an = [a for a in m.anims if m.word(a + 0x28) == 1]
        return m.yoff(), (m.anims[an[-1]]['y1'], m.anims[an[-1]]['dur']) if an else None, m.clicks()
    def held(n, y0, step, dt, frame):   # n moves dt apart on the panel, the main loop getting to them frame ms after the first, all at once
        t0 = 1000
        return [('d', y0, t0, t0)] + [('m', y0 - step * i, t0 + dt * i, t0 + frame) for i in range(1, n + 1)] + [('u', y0 - step * n, t0 + dt * n + 4, t0 + frame)]
    def smooth(n, y0, step, dt):
        t0 = 1000
        return [('d', y0, t0, t0)] + [('m', y0 - step * i, t0 + dt * i, t0 + dt * i) for i in range(1, n + 1)] + [('u', y0 - step * n, t0 + dt * n + 4, t0 + dt * n + 4)]
    def late(n, y0, step, dt, lag):   # every sample reaches the main loop lag ms late (a steady busy loop)
        t0 = 1000
        return [('d', y0, t0, t0 + lag)] + [('m', y0 - step * i, t0 + dt * i, t0 + dt * i + lag) for i in range(1, n + 1)] + [('u', y0 - step * n, t0 + dt * n + 4, t0 + dt * n + 4 + lag)]
    tracks = {'a smooth flick': smooth(4, 400, 30, 16), 'a slow drag': smooth(20, 400, 6, 16), 'a flick held back 60 ms': held(4, 400, 30, 8, 60),
              'a flick held back 120 ms': held(5, 400, 30, 8, 120), 'a drag held back 40 ms': held(3, 400, 12, 16, 40), 'a steady 30 ms late flick': late(4, 400, 30, 16, 30),
              'a hold then a flick': [('d', 400, 1000, 1000), ('m', 399, 1500, 1500)] + held(3, 399, 30, 8, 50)[1:]}
    differs = []
    for name, tr in tracks.items():
        ref, new, old = replay(tr, ref=True), replay(tr), replay(tr, hooked=False)
        expect(new == ref, f'original, {name}: the list ends as in 1.27.0 (offset, fling target and time {new[:2]} / 1.27.0 {ref[:2]})')
        if old[:2] != ref[:2]: differs.append(name)
        print(f'  original, {name}: offset {new[0]}, fling {new[1]}; stock on the touch thread\'s times (1.29.0): offset {old[0]}, fling {old[1]}')
    expect(any('held back' in n for n in differs), f'and stock reading the touch thread\'s times (1.29.0) does not, for a frame held back ({differs})')
    g = SM(True); g.build(virt=5000 * ROW_H)
    for kind, y, t_in, t_ml in held(4, 400, 30, 8, 60): g.clock = t_ml; g.pointer(kind, 100, y, t=t_in)
    expect(g.gliding(), 'off, the glide still reads the touch thread\'s times (a held-back flick glides)')
    o = SM(True, glide=False).count(); o.build(); o.play([('d', 100, 200, 0), ('u', 100, 200, 60)])
    e = o.alloc(0x30); o.u.mem_write(e, bytes(0x30)); o.setword(e, POINTER_EVT['m']); o.clock = 4321
    o.call(PSYMS['m1plus_scroll_event'], a0=o.sv, a1=e, count=1000)
    expect(o.word(e + 8) == 4321 and o.word(e + 12) == 0 and o.icount <= 74, f'original: a MOVE gets the main loop\'s time, in {o.icount} instructions')

    # -- 7. A sideways row in a list (Your Mixes, Continue, Your Months, the Home pins pages: patch/mixrow.c, contplaces.c, months.c, pins.c) claims a sideways swipe
    # past its 8 px, more than up or down: it holds the list's sliding (yslidable 0, m1_lift_sv) and gives it back in its own UP or abort handler, which runs
    # before the list's own (children first). The list must get no part of that press: no move and no fling at the lift, in both states of Original Scrolling
    YS = 0x91   # scroll_view_t.yslidable (build(): xslide, yslide, snap @0x90)
    class Row(SM):
        """The list with a sideways row as the four do it: the claim on the first MOVE 8 px sideways (more than up or down), the release in the row's UP or abort."""
        def __init__(self, glide):
            super().__init__(True, glide=glide); self.x0 = self.y0 = None; self.locked = False; self.slide = 1
        def pointer(self, kind, x, y, dt=16, abort=False, root=None, t=None):
            if kind == 'd': self.x0, self.y0 = x, y
            elif kind == 'm' and not self.locked and abs(x - self.x0) > 8 and abs(x - self.x0) > abs(y - self.y0):
                self.locked = True; self.slide = self.u.mem_read(self.sv + YS, 1)[0]
                self.u.mem_write(self.sv + YS, b'\0'); self.setword(PSYMS['m1_lift_sv'], self.sv)
            return super().pointer(kind, x, y, dt, abort, root, t)
        def lift(self, x, y, dt=8, abort=False):
            """The release as the window dispatches it to the list: the hook (before the children), the row's handler (its release), then the list's own on_event."""
            self.t += dt; self.clock = self.t
            e = self.alloc(0x30); self.u.mem_write(e, bytes(0x30))
            self.setword(e, O['EVT_POINTER_ABORT'] if abort else POINTER_EVT['u']); self.setword(e + 4, 0x30); self.setword(e + 8, self.t)
            self.setword(e + 0x18, x); self.setword(e + 0x1c, y + self.WIN_Y)
            self.queue, self.log = [], []
            self.call(PSYMS['m1plus_scroll_event'], a0=self.sv, a1=e, count=8000000)
            if self.locked: self.locked = False; self.setword(PSYMS['m1_lift_sv'], 0); self.u.mem_write(self.sv + YS, bytes([self.slide]))
            self.call(0x614924, a0=self.sv, a1=e, count=8000000)   # scroll_view_on_event
    def swipe_side(drift, glide, abort=False, n=8):
        r = Row(glide); r.build(virt=5000 * ROW_H); r.setword(r.sv + 0x84, 2000)
        r.play([('d', 200, 300, 0)] + [('m', 200 - 20 * i, 300 + drift * i // n) for i in range(1, n + 1)])
        mid = r.yoff()
        r.lift(200 - 20 * n, 300 + drift, abort=abort)
        if r.gliding(): r.glide(8000)
        an = [a for a in r.anims if r.word(a + 0x28) == 1]
        return mid, r.yoff(), an, r.u.mem_read(r.sv + YS, 1)[0], r.word(PSYMS['m1_lift_sv'])
    for glide in (False, True):
        tag = 'glide' if glide else 'original'
        for drift in (5, 15, 40, -15, -40):
            mid, end, an, ys, lift = swipe_side(drift, glide)
            expect(mid == 2000 and end == 2000 and not an and ys == 1 and lift == 0,
                   f'{tag}: a sideways swipe with {drift} px of drift leaves the page where it was (during {mid - 2000}, after the lift {end - 2000}, fling {bool(an)}), its sliding given back')
        mid, end, an, ys, lift = swipe_side(30, glide, abort=True)
        expect(mid == 2000 and end == 2000 and not an and ys == 1 and lift == 0, f'{tag}: an abort mid-swipe (the power key) leaves it too ({end - 2000}, fling {bool(an)})')
        r = Row(glide); r.build(virt=5000 * ROW_H); r.setword(r.sv + 0x84, 2000)
        r.play([('d', 200, 300, 0), ('m', 202, 280), ('m', 220, 250), ('m', 240, 200), ('u', 245, 180, 16)])
        expect(not r.locked and r.yoff() != 2000, f'{tag}: a swipe that starts up the page scrolls the page, the row never claims it ({r.yoff() - 2000})')
