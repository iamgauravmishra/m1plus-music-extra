"""The Volume page (patch/volume.c, docs/modules/volume.md): our page for the status bar tap, running stock's own volume dialog code (refresh, - / + / slider / key handlers) on our window.

The payload and stock's handlers run under the emulator: the stock handlers' stores, saves and calls are stock's (the loudness machine of test/pod/playset.py, LM), the window manager is a stack of named windows, and the widgets'
timers are ids a test can let run (stock's 3 s auto-close callback 0x47e090 runs from the stock bytes when it comes due)."""
import os, struct
from harness import *   # noqa: F401,F403  (test/patch.py initialises the harness before loading a module)
import awtk_ui
import paths
import pod_settings

CARD_H = pod_settings.VOLUME_CARD_H   # the Volume card (tools/pod_settings.py)
PS = sibling('playset')
D = pod.DATA
VOLUME, BTVOL, MAXV, HEADSET, SHOWPAGE = (D[n][0] for n in ('G_VOLUME', 'BT_VOLUME', 'MAX_VOLUME', 'HEADSET_OUTPUT', 'VOLP_SHOWPAGE'))
STOCK = {n: D[n][0] for n in ('VOLP_REFRESH', 'VOLP_STOP', 'VOLP_ADD', 'VOLP_DEC', 'VOLP_SLIDER', 'VOLP_KEY')}
NAME, ASSET = 'm1plus_volume_page', 'm1plus_volume'
EVT_CHANGING, EVT_CLICK_, EVT_KEY, EVT_FG, EVT_BG = 0x11d, 0x10c, 0x113, 0x12d, 0x12c
KEY_UP_, KEY_DOWN_, RET_STOP_ = 0xdc, 0xdd, 0xb
RET_REMOVE_ = O["RET_REMOVE"]
TIMER_CB, ADD_TIMER, SLIDER_INTERNAL = 0x47e090, 0x66ce78, 0x635770   # stock's auto-close callback, widget_add_timer, slider_set_value_internal (the cap's pull-back)
MINE = {'window_manager_get_top_window', 'window_manager_switch_to', 'window_open', 'window_close', 'navigator_to_with_context', 'widget_is_window_opened', 'widget_on', 'widget_get_prop', 'widget_set_prop', 'value_uint32',
        'timer_count', 'timer_modify', 'widget_remove_timer', 'v_add_timer', 'v_slider_internal', 'window_manager_get_top_main_window'}
WIDGETS = ('btn_return', 'btn_backtoplayer', 'vol_label', 'pod_volnum', 'pod_volinfo', 'vol_slider', 'btn_add', 'btn_dec', 'pod_volbar', 'pod_row0', 'pod_row1', 'pod_row2', 'pod_row3', 'pod_row4', 'pod_value0', 'pod_value1', 'pod_value2', 'pod_value3', 'navigationbar_view', 'pod_listview')
PAGES_OF = {'m1plus_volume': 'm1plus_volume_page', 'm1plus_psgain': 'm1plus_psgain_page', 'm1plus_psmaxvol': 'm1plus_psmaxvol_page', 'm1plus_psbal': 'm1plus_psbal_page', 'm1plus_peq': 'm1plus_peq_page', 'm1plus_psvolume': 'm1plus_psvolume_page', 'm1plus_psoutput': 'm1plus_psoutput_page', 'm1plus_settings': 'm1plus_settings_page', 'm1plus_sleeptimer': 'm1plus_sleeptimer_page', 'm1plus_playset': 'm1plus_playset_page', 'm1plus_autoeq': 'm1plus_autoeq_page'}   # the assets the page's rows open, and their windows
IMG = os.path.join('rootfs', 'release/assets/default/raw/images/xx')   # (under WORK)
UI = os.path.join('rootfs', 'release/assets/default/raw/ui/m1plus_volume.bin')


def art():
    """The bar's four images as the built tree has them (what widget_load_image decodes): name -> (w, h, RGBA bytes)."""
    from PIL import Image
    out = {}
    for n in ('pod_vol_track', 'pod_vol_fill', 'pod_vol_ink', 'pod_ci_volume'):
        im = Image.open(os.path.join(WORK, IMG, n + '.png')).convert('RGBA'); out[n] = (im.width, im.height, im.tobytes())
    return out


class VM(PS.LM):
    """Stock's volume handlers for real, the payload's page over a stack of named windows, widget timers as ids."""

    def __init__(self, stack=('home_page',), open_fail=False, page_widgets=True, timer_fail=False, **kw):
        super().__init__(**kw)
        self.stack, self.open_fail, self.win, self.bindings, self.closed = [], open_fail, None, {}, []
        self.active, self.removed, self.next_id, self.fg_pending = {}, [], 21, False
        self.dying, self.timer_fail, self.scoped = [], timer_fail, not page_widgets   # (page_widgets False: widget_lookup answers only what a test registered in self.lookups, as AWTK scopes it to the widget's subtree)
        for a, n in ((ADD_TIMER, 'v_add_timer'), (SLIDER_INTERNAL, 'v_slider_internal')): self.handlers[a] = n
        for n in WIDGETS if page_widgets else (): self.widget(n)
        self.load_image, self.images = 0, art()   # the bar's four images decode (m1_asset_rgba)
        self.sysbar = 0   # the status bar window (with_sysbar), first among the window manager's children
        self.anim = False   # the strip's frame timer (vh_anim) is refused unless a test allows it
        for n in stack: self.push(n)
        self.screen(True)
        self.timer_info = self.alloc(0x60); self.u.mem_write(self.timer_info, bytes(0x60))

    def push(self, name, opener=None):
        """A window on top. opener: the name of the window it was opened from (a row tap on that page): recorded as open_page does."""
        w = self.alloc(0x40); self.u.mem_write(w, bytes(0x40)); self.setword(w + O['WIDGET_NAME'], self.cstr(name))
        if self.sysbar: self.setword(w + O['W_Y'], 30)   # a normal window starts under the bar
        self.stack.append((name, w)); self.sync()
        if opener: self.call(PSYMS['pd_note_opener'], a0=w, a1=next(h for n, h in reversed(self.stack) if n == opener))
        return w

    def tile_eq(self, tile=10):
        """A Control Center tile (10: Equalizer, 9: Settings): the tap stored pd_pending (tile id + 1) and quit the dialog; the modal navigator_to returns 0xd and pd_open_dialog runs the action."""
        self.setword(PSYMS['pd_pending'], tile + 1)
        return self.call(PSYMS['pd_open_dialog'], a0=self.cstr('dialog/dropdown_dialog'), count=6000000)

    def sync(self): self.children[self.wm] = ([self.sysbar] if self.sysbar else []) + [w for _, w in self.stack]

    def with_sysbar(self):
        """The status bar: a window of type system_bar at (0, 0), 320 x 30; the windows already stacked move under it."""
        b = self.alloc(0x40); self.u.mem_write(b, bytes(0x40)); self.setword(b + O['WIDGET_NAME'], self.cstr('system_bar'))
        self.setword(b + O['W_W'], 320); self.setword(b + O['W_H'], 30); self.types[b] = 'system_bar'; self.sysbar = b
        for _, w in self.stack: self.setword(w + O['W_Y'], 30)
        self.sync()
        return self
    def name_of(self, w): return next((n for n, h in self.stack if h == w), None)
    def names_(self): return [n for n, _ in self.stack]
    def seen(self, *names): return [c for c in self.calls if c[0] in names]

    def _hook(self, u, address, size, _):
        name = self.handlers.get(address, '')
        if name == 'widget_lookup' and self.scoped:
            u.reg_write(UC_MIPS_REG_V0, self.lookups.get((u.reg_read(UC_MIPS_REG_A0), self.read_cstr(u.reg_read(UC_MIPS_REG_A1))), 0)); u.reg_write(UC_MIPS_REG_PC, u.reg_read(UC_MIPS_REG_RA)); return
        if name == 'widget_destroy': self.dying.append(u.reg_read(UC_MIPS_REG_A0))
        if name == 'navigator_to' and self.read_cstr(u.reg_read(UC_MIPS_REG_A0)) == 'dialog/dropdown_dialog':   # the pull-down's modal call: a tile quit it (0xd)
            u.reg_write(UC_MIPS_REG_V0, 0xd); u.reg_write(UC_MIPS_REG_PC, u.reg_read(UC_MIPS_REG_RA)); return
        if name not in MINE: return super()._hook(u, address, size, _)
        a0, a1, a2, a3 = (u.reg_read(r) for r in (UC_MIPS_REG_A0, UC_MIPS_REG_A1, UC_MIPS_REG_A2, UC_MIPS_REG_A3))
        ret = 0
        if name == 'widget_on':
            self.bindings.setdefault((a0, a1), []).append((a2, a3))
            return super()._hook(u, address, size, _)
        elif name == 'window_open':
            asset = self.read_cstr(a0)
            if asset not in PAGES_OF: return super()._hook(u, address, size, _)
            self.calls.append(('window_open', asset))
            if not self.open_fail:
                ret = self.push(PAGES_OF[asset])
                if asset == ASSET: self.win = ret
        elif name == 'window_manager_get_top_window': ret = self.stack[-1][1] if self.stack else 0
        elif name == 'window_manager_get_top_main_window': ret = next((w for n, w in reversed(self.stack) if not n.endswith('dialog')), 0)   # (a dialog is not a main window)
        elif name == 'window_manager_switch_to':
            self.calls.append(('switch_to', self.name_of(a1), self.name_of(a2)))
            ent = next(e for e in self.stack if e[1] == a2)
            self.stack.remove(ent); self.stack.append(ent); self.sync()
            self.fg_pending = ent[0] == NAME   # (EVT_WINDOW_TO_FG is delivered once the call is over)
        elif name == 'window_close':
            nm = self.name_of(a0); self.calls.append(('window_close', nm))
            if nm: self.closed.append(nm); self.stack.remove(next(e for e in self.stack if e[1] == a0)); self.sync()
        elif name == 'navigator_to_with_context': self.calls.append(('nav_ctx', self.read_cstr(a0), a1))
        elif name == 'widget_is_window_opened': ret = 1
        elif name == 'widget_get_prop':   # stock's value_t: the uint32 at 8; a missing property is an error result and leaves the value alone
            key = (a0, self.read_cstr(a1))
            if key in self.props: self.setword(a2 + 8, self.props[key])
            else: ret = 9
        elif name == 'widget_set_prop': self.props[(a0, self.read_cstr(a1))] = self.word(a2 + 8)
        elif name == 'value_uint32': ret = self.word(a0 + 8)
        elif name == 'timer_count': ret = len(self.active)
        elif name == 'timer_modify':   # stock's reset: a live id gets the new interval, an unknown one answers RET_NOT_FOUND (9)
            self.calls.append(('timer_modify', a0, a1)); ret = 9
            if a0 in self.active: self.active[a0] = self.active[a0][:2] + (a1,); ret = 0
        elif name == 'widget_remove_timer': self.removed.append((a0, a1)); self.active.pop(a1, None)
        elif name == 'v_add_timer':
            self.calls.append(('add_timer', a0, a1, a2))
            if a1 == PSYMS['vh_anim'] and not self.anim: pass   # (the strip's frame timer refused: it shows and hides at once; motion_tests allow it)
            elif not self.timer_fail: ret = self.next_id; self.next_id += 1; self.active[ret] = (a0, a1, a2)
        elif name == 'v_slider_internal': self.calls.append(('slider_internal', a0, struct.unpack('<d', struct.pack('<II', a2, a3))[0]))
        u.reg_write(UC_MIPS_REG_V0, ret & 0xffffffff); u.reg_write(UC_MIPS_REG_PC, u.reg_read(UC_MIPS_REG_RA))

    def dispatch(self, w, evt, e=0):
        """The emitter: every handler bound to (widget, event), the newest first, until one answers RET_STOP. The calls of all of them."""
        ret, acc = 0, []
        for fn, ctx in reversed(self.bindings.get((w, evt), [])):
            ret = self.call(fn, a0=ctx, a1=e, count=6000000); acc += self.calls
            if ret == RET_STOP_: break
        self.calls = acc
        return ret

    def tap(self):
        """The status bar tap: on_wm_tsup_fun's call, now vol_tap_open(name, 2); a restacked page then gets EVT_WINDOW_TO_FG."""
        self.fg_pending = False
        ret = self.call(PSYMS['vol_tap_open'], a0=self.cstr('dialog/volume_dialog'), a1=2, count=6000000)
        calls = list(self.calls)
        if self.fg_pending: self.dispatch(self.win, EVT_FG); calls += self.calls
        self.calls = calls
        return ret

    def advance(self, ms=4000):
        """Let the widget timers due within ms run: stock's callback, which closes the window it was added to; True when one did."""
        ran = False
        for tid, (w, cb, d) in sorted(self.active.items()):
            if d <= ms:
                self.setword(self.timer_info + 0x24, w); self.call(cb, a0=self.timer_info, count=2000000); ran = True
                self.active.pop(tid, None)   # (RET_REMOVE)
        return ran

    def settle(self):
        """What AWTK does after the payload's calls: the widgets it destroyed (now, or in an idle) leave their parents and their EVT_DESTROY handlers run (the children go with them, no handler of ours on those)."""
        dying, self.dying = self.dying, []
        for w in dying:
            for kids in self.children.values():
                if w in kids: kids.remove(w)
            for fn, c in reversed(self.bindings.get((w, 0x0c), [])): self.call(fn, a0=c, a1=0, count=1000000)

    def txt(self, name): return [c[2] for c in self.calls if c[0] == 'widget_set_text_utf8' and c[1] == self.widgets[name]]
    def slider_sets(self): return [c[2] for c in self.calls if c[0] == 'slider_set_value' and c[1] == self.widgets['vol_slider']]
    def words(self): return (self.word(VOLUME), self.word(BTVOL), self.word(MAXV))
    def idle(self): return not self.active and self.props.get((self.win, 'timer_idex'), 0xffffffff) == 0xffffffff


def page(stack=('home_page',), **state):
    """A machine with the page opened by the tap."""
    m = VM(stack, **state)
    m.tap()
    return m


def act(m, what, v=0):
    """One change on the page: 'add' / 'dec' (the buttons), 'slider' (value v), 'up' / 'down' (the volume keys: the window's EVT_KEY_UP, the key's code in the event). The calls of every handler it ran; the last answer."""
    if what == 'slider':
        s = m.widgets['vol_slider']
        return m.dispatch(s, EVT_CHANGING, PS.event(m, s, v))
    if what in ('add', 'dec'): return m.dispatch(m.widgets['btn_' + what], EVT_CLICK_)
    e = m.alloc(0x30); m.u.mem_write(e, bytes(0x30)); m.setword(e + 0x18, KEY_UP_ if what == 'up' else KEY_DOWN_)
    return m.dispatch(m.win, EVT_KEY, e)


def word_of(b, a): return struct.unpack_from('<I', b, pod.fileoff(b, a))[0]


def stores(m):
    """The saves and device calls a change made (stock's reset_poweroptions_timer, which every handler ends with, apart)."""
    return [c for c in PS.loud_calls(m) if c[0] != 'reset_poweroptions_timer']


def pin_tests(ctx):
    expect = ctx.expect
    stock, built = stock_demo_bytes(), built_demo_bytes()
    site = pod.VOLUME_SITE
    sw, bw = word_of(stock, site), word_of(built, site)
    expect(site == 0x4cdc04 and sw == 0x0411111d and word_of(stock, site + 4) == 0x2484df08 and word_of(stock, 0x4cdbfc) == 0x24050002,
           'stock\'s status bar tap is `bal navigator_to_with_context` at 0x4cdc04, a0 = "dialog/volume_dialog" in the delay slot, a1 = 2 before it')
    expect(bw >> 26 == 3 and (bw & 0x3ffffff) << 2 == PSYMS['vol_tap_open'] and word_of(built, site + 4) == 0x2484df08 and word_of(built, site + 8) == 0x8fbc0010, 'the build replaced it by `jal vol_tap_open`; the delay slot and the gp reload are stock\'s')
    expect(MANIFEST['hook_volume'] == {'addr': site, 'target': PSYMS['vol_tap_open']}, 'the manifest records the hook')
    expect(all(word_of(stock, a) == w for a, w, _ in pod.VOLUME_PINS) and all(word_of(built, a) == w for a, w, _ in pod.VOLUME_PINS if a != site), 'every pinned word is stock\'s, in the stock image and the build (the hook site apart)')
    pins = {a for a, _, _ in pod.VOLUME_PINS}
    expect(all(a in pins for a in STOCK.values()) and word_of(stock, 0x4d207c) == 0x3c1c0053, 'the six stock entries the page binds or calls are pinned by their prologues')
    expect((D['VOLP_SHOWPAGE'], D['BT_VOLUME'], D['G_VOLUME']) == ((0x980e20, 'volume_showpage'), (0x981198, 'btsource_volume'), (0x98119c, 'volume')), 'the words are stock\'s (checked against demo\'s dynsym by the build)')
    expect(all(a in pins for a in (0x47e628, 0x47e67c, 0x47e6a8, 0x47e6d4, 0x47e6dc, 0x47eef4, 0x47ef10)) or all(word_of(stock, a) == w for a, w in ((0x47eef4, 0x24050113), (0x47ef10, 0x24c6ed90))),
           'stock\'s init binds the keys (0x113), the buttons (0x10c) and the slider (0x11d) to the handlers we run')
    expect(word_of(stock, 0x47e908) == 0x24050bb8 and word_of(stock, 0x47e748) == 0x24060bb8 and word_of(stock, 0x47e0b0) == 0x8c840024, 'the auto-close timer: 3000 ms, its callback closes the window the timer belongs to')
    expect(pod_pages.PAGES[pod_pages.VOLUME_PAGE_INDEX] is pod_pages.VOLUME_PAGE and pod_pages.VOLUME_PAGE.key == ASSET and pod_pages.VOLUME_PAGE.name == NAME and pod_pages.PAGE_ORDER[121] == ASSET, 'the Volume page keeps its original index')


def page_tests(ctx):
    """The asset as built: stock's names, the card and the room for the next phase."""
    expect = ctx.expect
    import pod_i18n
    t = awtk_ui.parse(open(os.path.join(WORK, UI), 'rb').read())
    expect(t.get('name') == NAME and t.find('label_title') is not None and t.find('label_title').get('tr_text') == 'Volume', 'the window is m1plus_volume_page, titled Volume')
    num, info, lab, s, dec, add = (t.find(n) for n in ('pod_volnum', 'pod_volinfo', 'vol_label', 'vol_slider', 'btn_dec', 'btn_add'))
    expect(all(w is not None for w in (num, info, lab, s, dec, add)), 'the number, the line and stock\'s four widgets are there')
    expect(lab.get('visible') == 'false' and lab.get('sensitive') == 'false', 'stock\'s vol_label is hidden and insensitive (its refresh writes "VOL: 42" into it)')
    expect(s.type == 'slider' and s.get('max') == '100' and s.get('step') == '1' and s.get('slide_with_bar') == 'true' and s.get('visible') == 'false' and s.get('sensitive') != 'false' and s.get('style:normal:icon') is None
           and s.get('style:normal:bg_image') is None and s.get('style:normal:fg_image') is None, 'vol_slider is a stock slider 0 .. 100 that draws nothing (invisible, still sensitive: the touch and the drag stay stock\'s)')
    expect(s.x == 22 and s.x + s.w == 298 and s.h == 52 and s.y + s.h == CARD_H - 12, f'the slider spans the card\'s inner width 22 .. 298, is 52 px high and ends 12 px above the {CARD_H} px card\'s bottom (the side padding)')
    bar = t.find('pod_volbar')
    expect(bar is not None and (bar.x, bar.y, bar.w, bar.h) == (s.x, s.y, s.w, s.h) and bar.get('sensitive') == 'false' and bar.get('style:normal:bg_color') == '#00000000' and t.find('pod_volume').children.index(bar) > t.find('pod_volume').children.index(s),
           'pod_volbar is an insensitive transparent view exactly over the slider, after it (painted over it)')
    miss = touch_misses(page(('home_page',)), os.path.join(WORK, UI), ('vol_slider', 'btn_dec', 'btn_add'))
    expect(not miss, f'the touch reaches the slider and both buttons through the bar ({miss})')
    expect(num.type == 'label' and num.get('sensitive') == 'false' and num.get('style:normal:font_size') == '60' and num.get('style:normal:font_name') == 'lyrics' and num.get('style:normal:text_align_h') == 'left' and num.x == 22,
           'the number is a 60 px label in the bold face at the left, insensitive')
    expect(info.type == 'label' and info.get('sensitive') == 'false' and info.get('style:normal:text_color') == '#C8C8C8' and info.y >= num.y + num.h - 10 and info.y + info.h <= s.y, 'the grey line (the glass\'s lighter grey) is under the number (tucked under the digits\' ink, in the box\'s empty bottom) and above the bar')
    expect(dec.type == add.type == 'button' and dec.get('text') == '−' and add.get('text') == '+' and dec.w >= 44 and add.w >= 44 and dec.h >= 44 and dec.x + dec.w <= add.x and num.x + num.w <= dec.x and add.x + add.w <= 310,
           'the round - and + buttons are touch-sized and sit at the right of the number\'s row')
    for b, dn in ((dec, 'pod_vsdisc_dec'), (add, 'pod_vsdisc_add')):
        d = t.find(dn)
        expect(d is not None and d.w == d.h == 36 and d.get('sensitive') == 'false' and 2 * d.x + d.w == 2 * b.x + b.w and 2 * d.y + d.h == 2 * b.y + b.h, f'{dn} is the faint disc centred under its button')
    expect(add.x + (add.w + 36) // 2 == 298, 'the + disc ends at the card\'s inner edge, 298')
    card = t.find('pod_volume')
    expect(card.h == CARD_H + 10 and [c.get('style:normal:bg_image') for c in card.children[:4]] == ['pod_cdg_volcard', 'pod_cdg_mid', 'pod_cdg_bot', 'pod_cdg_mid'] and all(c.get('sensitive') == 'false' for c in card.children[:4]),
           'the card is one glass picture of the whole card (pod_volcard0; the other three views, names kept, hidden), insensitive and drawn before the controls; the item is the card and a 10 px gap')
    shown = [(c.y, c.h, c.get('style:normal:bg_image_draw_type'), c.get('visible')) for c in card.children[:4]]
    expect(shown[0] == (0, CARD_H, 'default', None) and all(v == 'false' for *_, v in shown[1:]) and asset_image('pod_cdg_volcard').size == (320, CARD_H),
           f'one layer over the whole card: the picture VOLUME_CARD_H high at its size, the spares hidden (settings piece_tests checks every pixel) ({shown})')
    end = t.find('pod_end')
    expect(end is not None and end.y >= card.y + card.h, 'the list ends under the second card')
    for loc in pod_i18n.LOCALES:
        expect(all(pod_i18n.TEXT[k][pod_i18n.table_for(loc)] for k in ('Headphones', 'Line Out', 'USB DAC', 'Max', 'Bluetooth', 'Volume')), f'the page\'s texts have a translation in {loc}')


def pointer(m, kind, x, y):
    e = m.alloc(0x40); m.u.mem_write(e, bytes(0x40)); m.setword(e, kind); m.setword(e + O['PE_X'], x); m.setword(e + O['PE_Y'], y)
    return m.dispatch(m.win, kind, e)


def drawer_tests(ctx):
    """The page as a drawer: it drops from the top, has no navbar, shows the grabber, and goes back up on a swipe up or a tap below the panel."""
    expect = ctx.expect
    pull = 'top_to_bottom(duration=250,easing=cubic_out)'
    DOWN, MOVE, UP = O['EVT_POINTER_DOWN_BEFORE'], O['EVT_POINTER_MOVE_BEFORE'], O['EVT_POINTER_UP_BEFORE']
    m = page()
    expect(m.props.get((m.win, 'open_anim_hint')) != 'slide_left(duration=250,easing=cubic_out)', 'the drawer does not slide in from the right')
    nav, lst = m.widgets['navigationbar_view'], m.widgets['pod_listview']
    expect(('widget_set_visible', nav, 0) in [c[:3] for c in m.seen('widget_set_visible')] and ('widget_set_sensitive', nav, 0) in [c[:3] for c in m.seen('widget_set_sensitive')], 'the navbar (Back, title) is hidden and insensitive')
    expect(any(c[1] == lst and c[3] == 0 for c in m.seen('widget_move')), 'the list moves up to the window\'s top')
    import pod_pages, pod_settings as ST
    rows_end = ST.layout(pod_pages.VOLUME_PAGE.layout)[1] - ST.END_H   # the Volume card and the five rows (Gain, Max Volume, Channel Balance, Equalizer, Volume & Sound)
    cut = [c[3] for c in m.seen('widget_resize') if c[1] == lst]
    list_h = cut[-1] if cut else 450
    expect(O['VD_GRAB_Y'] >= min(rows_end, list_h) + 4 and O['VD_GRAB_Y'] + O['VD_GRAB_H'] <= 450 - 2 and O['VD_PANEL_H'] <= O['VD_GRAB_Y'],
           f'the grabber sits under the rows, never over them, at the window\'s foot (rows end {rows_end}, list {list_h}, grabber y {O["VD_GRAB_Y"]})')
    expect(rows_end <= list_h, f'the card and all five rows show without a scroll (rows end {rows_end}, list {list_h})')
    built = awtk_ui.parse(open(os.path.join(WORK, 'rootfs', 'release/assets/default/raw/ui', ASSET + '.bin'), 'rb').read())
    def touched(n, ox=0, oy=0):   # every widget a touch can reach (shown and sensitive, as are its parents) in the built page, with its place in the window
        for c in n.children:
            if c.get('sensitive') == 'false' or c.get('visible') == 'false': continue
            x, y = ox + (c.x or 0), oy + (c.y or 0)
            yield c, x, y; yield from touched(c, x, y)
    lst_y = built.find('pod_listview').y   # (the drawer moves the list to the window's top: everything in it up by its asset y)
    inlist = {id(c) for c, _, _ in touched(built.find('pod_listview'))}
    over = [(c.name, y - lst_y, c.h) for c, x, y in touched(built) if id(c) in inlist and c.type not in ('scroll_bar_m', 'scroll_view') and y - lst_y + (c.h or 0) > O['VD_PANEL_H']]
    expect(not over and rows_end <= O['VD_PANEL_H'], f'the tap-to-close area (window y {O["VD_PANEL_H"]} on, the grabber and the space round it) covers no row or button of the built page ({over}, rows end {rows_end})')
    expect(all((m.win, k) in m.bindings for k in (DOWN, MOVE, UP, O['EVT_AFTER_PAINT'])), 'the window takes the touch first and paints the grabber after its children')
    pointer(m, DOWN, 160, 200); r = pointer(m, UP, 162, 203)
    expect(r != RET_STOP_ and NAME in m.names_(), 'a tap on the panel is the panel\'s (the drawer stays)')
    pointer(m, DOWN, 160, O['VD_PANEL_H'] + 8); r = pointer(m, UP, 158, O['VD_PANEL_H'] + 12)
    expect(r == RET_STOP_ and NAME not in m.names_() and m.props.get((m.win, 'close_anim_hint')) == pull, 'a tap on the grabber\'s strip closes it upward')
    m = page()
    pointer(m, DOWN, 150, 300)
    expect(pointer(m, MOVE, 152, 290) != RET_STOP_, 'a short move is still the panel\'s')
    expect(pointer(m, MOVE, 155, 240) == RET_STOP_, 'a swipe up takes the moves (the bar under the finger stops following)')
    expect(pointer(m, UP, 156, 200) == RET_STOP_ and NAME not in m.names_() and m.props.get((m.win, 'close_anim_hint')) == pull, 'and its release closes the drawer upward')
    m = page()
    pointer(m, DOWN, 100, 300); pointer(m, UP, 200, 280)
    expect(NAME in m.names_(), 'a sideways drag (the bar) does not close it')
    BY = pod.DATA['BEFORE_PRESS_Y'][0]
    m = page(); m.setword(BY, 472)
    pointer(m, DOWN, 160, 472)
    expect(m.word(BY) == 0, 'a press on the drawer (its grabber is in stock\'s bottom 30 px) clears the Home swipe\'s press y: a push-up from the grabber never goes Home')



class GVM(VM):
    """VM with the status bar and stock's picture of the page beneath (window_manager_snap_prev_window): a 320 x 480 bitmap of snap_fmt (BGRA8888, the player's), white left of x 160, black right of it."""
    snap_fmt = None

    def push(self, name, opener=None):
        w = super().push(name, opener)
        self.types[w] = 'window'; self.props[(w, 'y')] = 30 if self.sysbar else 0; self.props[(w, 'w')] = 320
        return w

    def _hook(self, u, address, size, _):
        if self.handlers.get(address) == 'window_manager_snap_prev_window':
            a1, a2 = u.reg_read(UC_MIPS_REG_A1), u.reg_read(UC_MIPS_REG_A2)
            self.calls.append(('snap', self.name_of(a1)))
            pool = self.free_blocks.setdefault(320 * 480 * 4, [])   # (bitmap_destroy gives the pixels back to the pool, as for bitmap_create_ex)
            data = pool.pop() if pool else self.malloc(320 * 480 * 4)
            self.u.mem_write(data, (b'\xff\xff\xff\xff' * 160 + b'\x00\x00\x00\xff' * 160) * 480)
            self.setword(a2, 320); self.setword(a2 + 4, 480); self.setword(a2 + 0x14, data)
            self.u.mem_write(a2 + O['BITMAP_FORMAT'], struct.pack('<H', 3 if self.snap_fmt is None else self.snap_fmt))   # (3, BGRA8888: the player's, the format stock's snapshot takes from lcd_get_desired_bitmap_format, the screen's bpp32 BGRA)
            self.bitmaps[a2] = (data, 320, 480)
            u.reg_write(UC_MIPS_REG_V0, 0); u.reg_write(UC_MIPS_REG_PC, u.reg_read(UC_MIPS_REG_RA)); return
        super()._hook(u, address, size, _)


def glass_tests(ctx):
    """The drawer on glass: the page beneath blurred under the panel, the content sliding in and out over it, the drag up that follows the finger; no glass, the drawer as before."""
    expect = ctx.expect
    DOWN, MOVE, UP = O['EVT_POINTER_DOWN_BEFORE'], O['EVT_POINTER_MOVE_BEFORE'], O['EVT_POINTER_UP_BEFORE']
    T, WY = O['VD_TRAVEL'], 30
    def opened(**kw):
        m = GVM(**kw); m.with_sysbar(); m.tap(); return m
    def frames(m, ms=400, step=16):   # the slide's frame timer, with a paint before each frame (the slide starts with the frame that shows it)
        fn = next((f for f, _ in reversed(m.timers) if f == PSYMS['vd_frame']), None)
        for _ in range(ms // step):
            if fn is None or NAME not in m.names_(): break
            gpaint(m); m.clock += step
            if m.call(fn, a0=0, count=4000000) == O['RET_REMOVE']: break
    def gpaint(m):   # the window's EVT_BEFORE_PAINT: [(which bitmap, src, dst)], the alphas set
        cv, ev = m.alloc(0x100), m.alloc(0x40); m.u.mem_write(cv, bytes(0x100)); m.u.mem_write(cv + O['CANVAS_ALPHA'], b'\xff')
        m.setword(ev + O['EVENT_PAINT_CANVAS'], cv); m.blits.clear(); m.calls = []
        for fn, c in m.bindings.get((m.win, O['EVT_BEFORE_PAINT']), []): m.call(fn, a0=c, a1=ev, count=4000000)
        return list(m.blits), [c[2] for c in m.calls if c[0] == 'canvas_set_global_alpha']
    def ys(m): return [c[3] for c in m.calls if c[0] == 'widget_move' and c[1] == m.widgets['pod_listview']]
    def lst_y(m): return struct.unpack('<i', struct.pack('<I', m.props.get((m.widgets['pod_listview'], 'y'), 0) & 0xffffffff))[0]
    m = opened()
    styles = {(n, v) for w, n, v in getattr(m, 'styled', []) if w == m.win}
    expect(('snap', 'home_page') in m.calls and {('normal:bg_color', 0), ('focused:bg_color', 0), ('disable:bg_color', 0)} <= styles and m.props.get((m.win, 'open_anim_hint')) == '',
           f'the page beneath is pictured as the drawer opens; the window\'s own colour is clear in every state and stock\'s slide is off ({sorted(styles)}, {m.props.get((m.win, "open_anim_hint"))!r})')
    expect(lst_y(m) == -T and any(f == PSYMS['vd_frame'] and ms == O['VD_FRAME_MS'] for f, ms in m.timers), f'the content starts out of view, above ({lst_y(m)}), and slides in on a frame timer')
    b, a = gpaint(m)
    expect(len(b) == 1 and b[0][1] == (0, WY, 320, 450) and b[0][2] == (0, 0, 320, 450) and not a, f'the first frame: only the sharp page beneath, under the window ({b}, {a})')
    sharp = b[0][0]
    stock = stock_demo_bytes()
    expect(word_of(stock, 0x4759a8) == 0x2602ffc4 and word_of(stock, 0x475a08) == 0x2602003c and O['VD_STEP'] == 0x3c and O['VD_FRAME_MS'] == 10,
           'the slide is the Control Center\'s: stock\'s slide timer moves the panel 60 px a tick of its 10 ms timer (addiu v0, s0, -/+0x3c), and so does the drawer')
    steps = []
    for _ in range(4): m.clock += 10; m.call(PSYMS['vd_frame'], a0=0, count=4000000); steps.append(lst_y(m))
    mid = lst_y(m); b, a = gpaint(m)
    gb = b[1][0] if len(b) == 2 else 0
    expect(steps == [-T + 60, -T + 120, -T + 180, -T + 240] and len(b) == 2 and b[0][0] == sharp and gb != sharp and len(a) == 2 and a[0] == (T + mid) * 255 // T and a[1] == 255,
           f'an even speed, 60 px a tick ({steps}); the glass over the sharp page at alpha {a} with the content ({b}, {sharp})')
    frames(m)
    b, a = gpaint(m)
    expect(lst_y(m) == 0 and len(b) == 1 and b[0][0] == gb and not a and O['VD_FRAME_MS'] <= 16, f'in place: the glass alone, opaque ({lst_y(m)}, {b}, {a})')
    gdata = m.bitmaps[gb][0] if gb in m.bitmaps else 0   # the glass's darkness: the white half of the page under the texts' rows is at most VG_VMAX from the tint (black)
    top = max(m.u.mem_read(gdata + (y * 320 + 20) * 4, 1)[0] for y in range(WY, WY + O['VD_PANEL_H'], 7)) if gdata else -1
    expect(O['VG_VMAX'] - 8 <= top <= O['VG_VMAX'] + 8, f'the glass: a white page dims to {top} (VG_VMAX {O["VG_VMAX"]}): the greys over the glass card keep their contrast')
    m3 = opened()
    for _ in range(60): m3.clock += 16; m3.call(PSYMS['vd_frame'], a0=0, count=4000000)
    expect(lst_y(m3) == 0, f'no frame shown (a window over it): the slide still starts after VD_SHOW_WAIT_MS and ends ({lst_y(m3)})')
    # a press while it slides is nobody's
    m2 = opened()
    expect(pointer(m2, DOWN, 160, 200) == RET_STOP_ and pointer(m2, UP, 160, 200) == RET_STOP_ and NAME in m2.names_(), 'a press while the content slides is swallowed (no row, no close)')
    # a drag up follows the finger; a short slow one goes back
    pointer(m, DOWN, 160, 330); m.clock += 200
    expect(pointer(m, MOVE, 160, 310) != RET_STOP_ and lst_y(m) == 0, 'a short move is the panel\'s: nothing moves')
    m.clock += 200; n0 = m.destroyed; m.calls = []; pointer(m, MOVE, 160, 300); snaps = [c for c in m.calls if c[0] == 'snap']
    expect(('widget_dispatch_event_to_target_recursive', m.win, O['EVT_POINTER_ABORT']) in m.calls, 'the claim cancels the press under the finger (no row left pressed if the drawer comes back)')
    expect(snaps == [('snap', 'home_page')] and m.destroyed - n0 == 1, f'the claim takes the page beneath again (as it is now: no jump as it shows), the old picture freed ({snaps}, {m.destroyed - n0})')
    m.clock += 200; r = pointer(m, MOVE, 161, 280)
    expect(r == RET_STOP_ and lst_y(m) == -20, f'past the claim the content follows the finger from where it was taken ({lst_y(m)})')
    m.clock += 300; r = pointer(m, UP, 161, 280)
    expect(r == RET_STOP_ and NAME in m.names_(), 'a short slow release keeps the drawer')
    frames(m)
    expect(lst_y(m) == 0 and NAME in m.names_(), f'and eases it back in place ({lst_y(m)})')
    # far enough: out and closed with no second slide
    pointer(m, DOWN, 160, 330); m.clock += 300
    for y in (300, 250, 200, 180): pointer(m, MOVE, 160, y); m.clock += 300
    expect(lst_y(m) == -120, f'dragged up 120 px ({lst_y(m)})')
    pointer(m, UP, 160, 180)
    expect(NAME in m.names_(), 'the release starts the slide out (the window stays until it is out of view)')
    frames(m)
    expect(NAME not in m.names_() and m.props.get((m.win, 'close_anim_hint')) == '', f'then the window closes with no slide of its own ({m.names_()}, {m.props.get((m.win, "close_anim_hint"))!r})')
    # a flick: short and fast
    m = opened(); frames(m)
    pointer(m, DOWN, 160, 330); m.clock += 10; pointer(m, MOVE, 160, 300); m.clock += 10; pointer(m, MOVE, 160, 280); m.clock += 10; pointer(m, MOVE, 160, 262); pointer(m, UP, 160, 262)
    frames(m)
    expect(NAME not in m.names_(), f'a flick up of {O["VD_FLICK_PX"]} px or more closes it')
    # the tap below the rows: the content slides out over the glass, then the window closes
    m = opened(); frames(m)
    pointer(m, DOWN, 160, WY + O['VD_PANEL_H'] + 4); m.calls = []; pointer(m, UP, 160, WY + O['VD_PANEL_H'] + 6)
    expect(NAME in m.names_() and m.props.get((m.win, 'close_anim_hint')) is None and ('snap', 'home_page') in m.calls, 'a tap on the grabber\'s strip takes the page beneath again and starts the slide out')
    frames(m)
    expect(NAME not in m.names_() and m.props.get((m.win, 'close_anim_hint')) == '', 'and closes the window at its end')
    expect(O['VD_GRAB_Y'] - O['VD_PANEL_H'] >= 40 and O['VD_GRAB_Y'] == 442 - 7 and O['VD_GRAB_Y'] + O['VD_GRAB_H'] <= 450 - 8, f'the grabber 7 px (1 mm) higher than before, the strip above it ({O["VD_GRAB_Y"] - O["VD_PANEL_H"]} px) part of the tap')
    # a press on the volume bar is the bar's, however far it moves up
    m = opened(); frames(m)
    s = m.widgets['vol_slider']; m.setword(s + O['W_PARENT'], m.win); m.setword(s + 4, 98); m.setword(s + 0xc, 52)
    pointer(m, DOWN, 100, WY + 120)
    rs = [pointer(m, MOVE, 100, WY + 120 - d) for d in (20, 40, 80)] + [pointer(m, UP, 100, WY + 40)]
    expect(RET_STOP_ not in rs and lst_y(m) == 0 and NAME in m.names_(), f'a press on the volume bar: never a drawer drag ({rs})')
    # back in front: the same page beneath keeps the glass; restacked over another page makes it again
    m = opened(); frames(m); m.calls = []; m.dispatch(m.win, EVT_FG)
    expect(not [c for c in m.calls if c[0] == 'snap'], 'back in front over the same page: no new picture')
    m.push('m1plus_display_page'); ent = next(e for e in m.stack if e[1] == m.win); m.stack.remove(ent); m.stack.append(ent); m.sync()
    n0 = m.destroyed; m.calls = []; m.dispatch(m.win, EVT_FG)
    expect(('snap', 'm1plus_display_page') in m.calls and m.destroyed - n0 == 2, f'restacked over another page: that page pictured, the old picture and glass freed ({m.destroyed - n0})')
    n0 = m.destroyed; m.dying.append(m.win); m.stack.remove(ent); m.sync(); m.settle()
    expect(m.destroyed - n0 >= 3, f'the window\'s destroy frees the picture, the glass and the grabber ({m.destroyed - n0})')
    # Light Mode switched by the clock while the drawer is open: the next paint asks for the glass again, made from a timer in the new tint
    m = GVM(); m.fs['/mnt/data/m1plus/appearance-background'] = b'3\n'; m.wall = 1800000000 - 9 * 3600; m.with_sysbar(); m.tap(); frames(m)
    gpaint(m); expect(not [c for c in m.calls if c[0] == 'timer_add' and c[1] == PSYMS['vd_retake_tick']], 'Light Auto at night: the glass is in the tint it was made in (nothing to make again)')
    m.wall = 1800000000; m.call(PSYMS['pal_refresh'], count=40000000)   # (pal_tick's look at the clock; its repaint is the paint below)
    gpaint(m); armed = [c for c in m.calls if c[0] == 'timer_add' and c[1] == PSYMS['vd_retake_tick']]
    m.calls = []; r = m.call(PSYMS['vd_retake_tick'], a0=0, count=40000000)
    expect(armed and ('snap', 'home_page') in m.calls and r == O['RET_REMOVE'], f'the clock turns Light on: the next paint arms the remake (never inside the paint), which pictures the page again ({armed}, {r})')
    gpaint(m); expect(not [c for c in m.calls if c[0] == 'timer_add' and c[1] == PSYMS['vd_retake_tick']], 'then the glass is in the new tint: no remake again')
    # no glass: the drawer as before
    for what, kw in (('a format the blur does not take', dict(fmt=2)), ('no memory for the glass', dict(nomem=True))):
        m = GVM(); m.with_sysbar(); m.snap_fmt = kw.get('fmt')
        if kw.get('nomem'): m.bitmap_ok = False
        m.tap()
        styles = [(n, v) for w, n, v in getattr(m, 'styled', []) if w == m.win]
        expect(not styles and m.props.get((m.win, 'open_anim_hint')) == 'top_to_bottom(duration=250,easing=cubic_out)' and lst_y(m) == 0 and not gpaint(m)[0],
               f'{what}: the black page, stock\'s slide, nothing painted under it ({styles})')
        pointer(m, DOWN, 160, WY + O['VD_PANEL_H'] + 4); pointer(m, UP, 160, WY + O['VD_PANEL_H'] + 6)
        expect(NAME not in m.names_() and m.props.get((m.win, 'close_anim_hint')) == 'top_to_bottom(duration=250,easing=cubic_out)', f'{what}: the tap closes it with stock\'s slide up')


def open_tests(ctx):
    """The tap's hook: open, restack, leave alone, or stock's own call."""
    expect = ctx.expect
    m = VM(('home_page', 'playing_page'))
    m.setword(SHOWPAGE, 1)   # (a strip opened earlier left 1)
    m.tap()
    expect(m.seen('window_open') == [('window_open', ASSET)] and not m.seen('nav_ctx') and m.names_() == ['home_page', 'playing_page', NAME], f'the tap opens our page over the others and does not call stock ({m.calls[:4]}, {m.names_()})')
    expect(m.word(SHOWPAGE) == 2 and m.txt('vol_label') == ['VOL: 20'] and m.slider_sets() == [20.0], f'volume_showpage is 2 and stock\'s refresh sets the slider from the volume ({m.word(SHOWPAGE)}, {m.slider_sets()})')
    expect(m.txt('pod_volnum') == ['20'] and m.txt('pod_volinfo') == [m.tr('Headphones')], f'the number is 20 and the line names the output ({m.txt("pod_volnum")}, {m.txt("pod_volinfo")})')
    b, w, s = m.bindings, m.win, m.widgets['vol_slider']
    ours = {fn for fn, _ in b[(w, EVT_KEY)]}
    stock_fns = set(STOCK.values())
    expect(len(b[(w, EVT_KEY)]) == 1 and not ours & stock_fns and [fn for fn, _ in b[(s, EVT_CHANGING)]][1] == STOCK['VOLP_SLIDER'] and [fn for fn, _ in b[(m.widgets['btn_add'], EVT_CLICK_)]][1] == STOCK['VOLP_ADD']
           and [fn for fn, _ in b[(m.widgets['btn_dec'], EVT_CLICK_)]][1] == STOCK['VOLP_DEC'] and all(len(b[(x, e)]) == 2 and b[(x, e)][0][0] not in stock_fns and all(c == w for _, c in b[(x, e)]) for x, e in ((s, EVT_CHANGING), (m.widgets['btn_add'], EVT_CLICK_), (m.widgets['btn_dec'], EVT_CLICK_))),
           'stock\'s slider, + and - handlers are bound after ours (ours run after them) with the window as context; the key event is bound to our wrapper, not stock\'s')
    drawer = {O['EVT_POINTER_DOWN_BEFORE'], O['EVT_POINTER_MOVE_BEFORE'], O['EVT_POINTER_UP_BEFORE'], O['EVT_POINTER_ABORT'], O['EVT_AFTER_PAINT']}
    expect(all(e in (EVT_KEY, EVT_FG, EVT_CHANGING, EVT_CLICK_, 0x10c, 0x0c) or (e in drawer and all(fn == PSYMS['vd_touch'] or fn == PSYMS['vd_paint'] for fn, _ in b[(x, e)])) or x != w for (x, e) in b)
           and not any(fn in (0x47e534, 0x47e7c4, 0x47e7fc, TIMER_CB) for hs in b.values() for fn, _ in hs),
           'the dialog\'s timer, to-background / to-foreground and pointer-up handlers are never bound (the window\'s pointer and paint handlers are the drawer\'s)')
    expect(m.idle(), 'no auto-close timer exists after the open')
    # a tap with our page in front: nothing
    m.tap()
    expect(not m.seen('window_open', 'switch_to', 'nav_ctx', 'window_close') and m.names_() == ['home_page', 'playing_page', NAME], f'a tap while our page is in front changes nothing ({m.calls})')
    # in the stack under the player: restacked, the player stays, the foreground refresh runs
    m = page(('home_page',)); m.push('playing_page'); m.setword(SHOWPAGE, 1)
    m.tap()
    expect(m.seen('switch_to') == [('switch_to', 'playing_page', NAME)] and not m.seen('window_open', 'nav_ctx', 'window_close') and m.names_() == ['home_page', 'playing_page', NAME], f'with the player on top the page is restacked, not opened again ({m.calls[:3]})')
    expect(m.word(SHOWPAGE) == 2 and m.slider_sets() == [20.0], 'the restacked page refreshes as it comes to the front (volume_showpage back to 2)')
    # a sub-page above it is closed first
    m = page(('home_page',)); m.push('m1plus_psvolume_page', NAME)
    m.tap()
    expect(m.closed == ['m1plus_psvolume_page'] and m.names_() == ['home_page', NAME] and not m.seen('window_open', 'nav_ctx'), f'a page opened from ours is closed and ours comes to the front ({m.closed}, {m.names_()})')
    # Settings pages the Control Center opened over it are not its sub-pages: they stay, and Back from Volume returns to them
    m = page(('home_page',)); m.push('m1plus_playset_page'); m.push('m1plus_psvolume_page')
    m.tap()
    expect(not m.closed and m.names_() == ['home_page', 'm1plus_playset_page', 'm1plus_psvolume_page', NAME] and m.seen('switch_to') and not m.seen('window_open'), f'Volume under Playback > Volume & Sound: restacked, nothing closed ({m.closed}, {m.names_()})')
    m = page(('home_page',)); m.push('m1plus_psgain_page', NAME); m.push('m1plus_playset_page'); m.push('m1plus_psvolume_page')
    m.tap()
    expect(m.closed == ['m1plus_psgain_page'] and m.names_() == ['home_page', 'm1plus_playset_page', 'm1plus_psvolume_page', NAME], f'its own Gain picker is closed, the Playback pages above stay ({m.closed}, {m.names_()})')
    # our open fails: stock's call, same arguments
    m = VM(('home_page',), open_fail=True)
    m.tap()
    expect(m.seen('nav_ctx') == [('nav_ctx', 'dialog/volume_dialog', 2)] and m.names_() == ['home_page'], f'when our page will not open stock\'s dialog call is made with its own arguments ({m.calls})')
    # Tap for Volume off: the tap does nothing, except over stock's own strip
    for stack, nav in ((('home_page',), 0), (('home_page', 'playing_page'), 0), (('home_page', 'volume_dialog'), 1)):
        m = VM(stack); m.fs['/mnt/data/m1plus/volume-tap'] = b'0\n'
        m.tap()
        expect(not m.seen('window_open', 'switch_to', 'window_close') and len(m.seen('nav_ctx')) == nav and m.names_() == list(stack), f'with Tap for Volume off the tap opens nothing over {stack}, stock only for its own strip ({m.calls})')
    # the VU Meter or Vinyl page in front: the tap opens nothing (their top strip holds their own keys); behind another page, the tap opens ours
    for sym, fg in (('vu', 52), ('vn', 72)):
        m = VM(('home_page', 'playing_page'))
        m.setword(PSYMS[sym], 0x1000); m.setword(PSYMS[sym] + fg, 1)
        m.tap()
        expect(not m.seen('window_open', 'switch_to', 'nav_ctx', 'window_close') and m.names_() == ['home_page', 'playing_page'], f'with the {sym} page in front the tap opens nothing ({m.calls})')
        m.setword(PSYMS[sym] + fg, 0)
        m.tap()
        expect(m.seen('window_open') == [('window_open', ASSET)] and m.names_() == ['home_page', 'playing_page', NAME], f'with the {sym} page behind another the tap opens ours ({m.calls})')
    for val in (b'1\n', b'2\n', b'x\n'):
        m = VM(('home_page',)); m.fs['/mnt/data/m1plus/volume-tap'] = val; m.tap()
        expect(m.names_() == ['home_page', NAME], f'with the file {val!r} the page opens: only 0 turns it off')
    # stock's strip in front: stock
    m = VM(('home_page', 'volume_dialog'))
    m.tap()
    expect(m.seen('nav_ctx') == [('nav_ctx', 'dialog/volume_dialog', 2)] and not m.seen('window_open'), 'with stock\'s own volume dialog in front the call is stock\'s')


def change_tests(ctx):
    """Stock's handlers on the page: steps, the caps, the saves, and no timer left behind."""
    expect = ctx.expect
    m = page(volume=20, maxv=100)
    # the premise: stock's handler alone leaves an auto-close timer that closes the window
    n = VM(('home_page',)); n.tap(); n.call(STOCK['VOLP_ADD'], a0=n.win, count=3000000); n.calls = n.calls
    expect(len(n.active) == 1 and n.advance(3500) and n.closed == [NAME], 'without our handler, stock\'s + leaves a 3 s timer that closes the window (the premise)')
    act(m, 'add')
    loud = PS.loud_calls(m)
    expect(m.words()[0] == 21 and [c[:2] for c in loud if c[0] != 'reset_poweroptions_timer'] == [('set_devicevolume', 21), ('write_int_config', 21)], f'+ steps the volume by 1: stored, set on the device, saved ({loud})')
    expect(m.txt('pod_volnum') == ['21'] and m.slider_sets() == [21.0, 21.0] and m.idle(), f'the number says 21 and the slider follows ({m.txt("pod_volnum")}, {m.slider_sets()}); the timer is stopped, timer_idex is -1')
    expect(not m.advance() and not m.closed and NAME in m.names_(), 'the page is still open after the 3 s the timer would have run')
    act(m, 'dec'); act(m, 'dec')
    expect(m.words()[0] == 19 and m.txt('pod_volnum') == ['19'] and m.idle() and not m.advance(), 'two - steps: 19, still open, no timer')
    # the caps
    m = page(volume=80, maxv=80)
    act(m, 'add')
    expect(m.words()[0] == 80 and m.txt('pod_volnum') in ([], ['80']) and m.idle() and not stores(m) and not m.advance(), '+ refuses at Max Volume: nothing stored, saved or set')
    m = page(volume=100, maxv=100); act(m, 'add')
    expect(m.words()[0] == 100 and not stores(m) and m.idle(), '+ refuses at 100')
    m = page(volume=0, maxv=100); act(m, 'dec')
    expect(m.words()[0] == 0 and not stores(m) and m.idle(), '- refuses at 0')
    # the slider
    m = page(volume=20, maxv=80)
    act(m, 'slider', 55)
    expect(m.words()[0] == 55 and ('set_devicevolume', 55) in [c[:2] for c in PS.loud_calls(m)] and ('write_int_config', 55, 'PLAYSET', 'VOLUME') in [c[:4] for c in PS.loud_calls(m)] and m.txt('pod_volnum') == ['55'] and m.idle() and not m.advance() and not m.closed,
           f'a slider change stores, sets and saves the volume, the number follows, no timer, the page stays ({PS.loud_calls(m)})')
    act(m, 'slider', 95)
    expect(m.words()[0] == 80 and m.seen('slider_internal') == [('slider_internal', m.widgets['vol_slider'], 80.0)] and m.txt('pod_volnum')[-1] == '80' and m.idle(), f'a drag past Max Volume is pulled back to it ({m.words()}, {m.seen("slider_internal")})')
    # the volume keys
    m = page(volume=30, maxv=100)
    r = act(m, 'up')
    expect(r == RET_STOP_ and m.words()[0] == 31 and m.txt('pod_volnum') == ['31'] and m.idle() and not m.advance() and not m.closed, f'volume up steps by 1 and is taken (RET_STOP); the number follows, no timer ({r}, {m.words()})')
    r = act(m, 'down')
    expect(r == RET_STOP_ and m.words()[0] == 30 and m.idle() and not m.advance() and not m.closed, 'volume down steps back')
    m.setword(pod.DATA['ROTATEMODE'][0], 1); act(m, 'up')
    expect(m.words()[0] == 29 and m.idle(), 'Screen Rotation swaps the keys as stock\'s handler does')
    m.setword(pod.DATA['ROTATEMODE'][0], 0)
    e = m.alloc(0x30); m.u.mem_write(e, bytes(0x30)); m.setword(e + 0x18, 0x30)
    r = m.dispatch(m.win, EVT_KEY, e)
    expect(r == 0 and m.words()[0] == 29 and not m.seen('write_int_config'), 'any other key is left alone')
    m = page(volume=30, maxv=31); act(m, 'up'); act(m, 'up')
    expect(m.words()[0] == 31 and m.idle(), 'the keys stop at Max Volume too')
    # Bluetooth: the Bluetooth word, no Max Volume
    m = page(volume=20, maxv=40, headset=2)
    m.setword(BTVOL, 70); m.dispatch(m.win, EVT_FG)
    act(m, 'add'); act(m, 'up')
    expect(m.words() == (20, 72, 40) and m.txt('pod_volnum')[-1] == '72' and ('write_int_config', 72, 'PLAYSET', 'BTVOLUME') in [c[:4] for c in PS.loud_calls(m)] and m.idle(), f'on Bluetooth the buttons and keys move btsource_volume, past Max Volume ({m.words()})')
    # a strip left volume_showpage at 1: every handler of ours sets it back
    m = page(volume=20); m.setword(SHOWPAGE, 1); act(m, 'add')
    expect(m.word(SHOWPAGE) == 2 and m.slider_sets()[-1] == 21.0 and m.idle(), 'a change with volume_showpage at 1 refreshes the page\'s widgets: the word is 2 after it')


def text_tests(ctx):
    """The number and the grey line."""
    expect = ctx.expect
    for kw, want in ((dict(maxv=100), '{o}'), (dict(maxv=80), '{o} · {mx} 80'), (dict(maxv=0), '{o} · {mx} 0'), (dict(maxv=80, lineout=1), 'Line Out')):
        m = page(**kw)
        o = m.tr('Headphones') if 'lineout' not in kw else m.tr('Line Out')
        text = (want.format(o=o, mx=m.tr('Max')) if '{' in want else m.tr(want))
        if 'lineout' in kw: text += ' · %s 80' % m.tr('Max')
        expect(m.txt('pod_volinfo') == [text.encode('utf-8').decode('latin-1')], f'{kw}: the line says {text!r} ({m.txt("pod_volinfo")})')
    m = page(maxv=80, way=2)
    expect(m.txt('pod_volinfo') == [(m.tr('USB DAC') + ' · ' + m.tr('Max') + ' 80').encode('utf-8').decode('latin-1')], 'a USB DAC is named, with Max Volume')
    m = VM(('home_page',), maxv=80, headset=2, volume=20); m.setword(BTVOL, 45); m.tap()
    expect(m.txt('pod_volinfo') == [m.tr('Bluetooth')] and m.txt('pod_volnum') == ['45'], 'Bluetooth: its name alone (stock does not enforce Max Volume there), the Bluetooth volume as the number')
    m = page(maxv=80); m.setword(MAXV, 100); m.dispatch(m.win, EVT_FG)
    expect(m.txt('pod_volinfo') == [m.tr('Headphones')], 'the line follows the words each time the page comes to the front')


def kind(m, b):
    """Which of the bar's four images a blitted bitmap is, by its pixels (the payload's copies: m1_asset_rgba)."""
    data, w, h = m.bitmaps[b]
    px = bytes(m.u.mem_read(data, w * h * 4))
    if (w, h) == (O['VB_W'], O['VB_H']):
        c = (h // 2 * w + w // 2) * 4
        return 'fill' if px[c:c + 3] == b'\xff\xff\xff' else 'track'
    i = next(i for i in range(w * h) if px[i * 4 + 3] > 200)
    return 'ink' if px[i * 4] < 64 else 'glyph'


def paint(m, canvas=True):
    """pod_volbar's EVT_BEFORE_PAINT: ([(image, source rect, destination rect)], [fills (colour, x, y, w, h)])."""
    cv, ev = m.alloc(0x100), m.alloc(0x40)
    m.setword(ev + O['EVENT_PAINT_CANVAS'], cv)
    m.blits.clear(); m.fills.clear()
    m.dispatch(m.widgets['pod_volbar'], O['EVT_BEFORE_PAINT'], ev if canvas else 0)
    return [(kind(m, b), s, d) for b, s, d in m.blits], list(m.fills)


def inval(m): return [c for c in m.calls if c[0] == 'widget_invalidate_force' and c[1] == m.widgets['pod_volbar']]


def bar_tests(ctx):
    """The capsule bar: the baked art, its paint (fill edge, Max tick, split glyph) and the repaints."""
    expect = ctx.expect
    A = art()
    W_, H_, IC, CX, TW, TI, TC = (O[k] for k in ('VB_W', 'VB_H', 'VB_ICON', 'VB_ICON_CX', 'VB_TICK_W', 'VB_TICK_INSET', 'VB_TICK'))
    import mod_icons
    px = lambda n, x, y: tuple(A[n][2][(y * A[n][0] + x) * 4:(y * A[n][0] + x) * 4 + 4])
    expect((W_, H_, IC, CX, TW, TI, TC) == (mod_icons.VOLBAR_W, mod_icons.VOLBAR_H, 24, 26, 2, 12, 0xff6e6a6a) and (A['pod_vol_track'][:2], A['pod_vol_fill'][:2], A['pod_vol_ink'][:2], A['pod_ci_volume'][:2]) == ((276, 52), (276, 52), (24, 24), (24, 24)),
           'the payload\'s constants are the art\'s: a 276 x 52 capsule, 24 px glyphs centred 26 px in, a 2 px tick inset 12, #6A6A6E')
    expect(px('pod_vol_track', 138, 26) == (0x3A, 0x3A, 0x3C, 255) and px('pod_vol_fill', 138, 26) == (255, 255, 255, 255) and px('pod_vol_track', 40, 3)[:3] == (0x3A, 0x3A, 0x3C), 'the track is #3A3A3C and the fill white')
    corners = [px(n, x, y)[3] for n in ('pod_vol_track', 'pod_vol_fill') for x in (0, 275) for y in (0, 51)]
    ends = [px(n, x, 26)[3] for n in ('pod_vol_track', 'pod_vol_fill') for x in (0, 275)]
    expect(corners == [0] * 8 and all(a >= 200 for a in ends) and all(px(n, x, y)[3] == 255 for n in ('pod_vol_track', 'pod_vol_fill') for x in (26, 138, 249) for y in (0, 51)),
           'both ends are half circles: the corners are clear, the middle of each end and the straight top and bottom are solid')
    expect(all(px('pod_vol_track', 13, 6)[3] == 255 and px('pod_vol_track', 262, 6)[3] == 255 and px('pod_vol_track', 3, 5)[3] == 0 and px('pod_vol_track', 272, 5)[3] == 0 for _ in (0,)), 'the ends have radius 26 (inside the arc at (13, 6), outside at (3, 5))')
    asym = max(abs(px('pod_vol_track', x, y)[3] - px('pod_vol_track', 275 - x, y)[3]) for x in range(60) for y in range(52))
    expect(asym <= 1 and all(px('pod_vol_track', x, y)[3] == px('pod_vol_fill', x, y)[3] for x in range(0, 276, 5) for y in range(52)), f'the two ends are mirror images ({asym}) and the track and the fill have one outline')
    ink, gl = A['pod_vol_ink'], A['pod_ci_volume']
    expect(all(ink[2][i + 3] == gl[2][i + 3] and (ink[2][i:i + 3] == b'\0\0\0' or ink[2][i + 3] == 0) for i in range(0, 24 * 24 * 4, 4)) and any(gl[2][i] == 255 and gl[2][i + 3] > 200 for i in range(0, 24 * 24 * 4, 4)),
           'the dark glyph is the white one in black, the same shape')
    # the paint
    m = page(volume=42, maxv=80)
    expect(len(m.bitmaps) == 4 and [u for u in m.loads if u in A] == ['pod_vol_track', 'pod_vol_fill', 'pod_vol_ink', 'pod_ci_volume'], f'the page decodes the four images once as it opens ({m.loads})')
    bl, fl = paint(m)
    expect(bl == [('track', (0, 0, 276, 52), (0, 0, 276, 52)), ('fill', (0, 0, 115, 52), (0, 0, 115, 52)), ('ink', (0, 0, 24, 24), (14, 14, 24, 24))] and fl == [(TC, 219, 12, 2, 28)],
           f'42 with Max 80: the track, the fill cut at 42 % of 276 = 115 px, the tick at 80 % (x 219, y 12 .. 40), the whole glyph dark over the fill ({bl}, {fl})')
    m = page(volume=6, maxv=80)
    bl, fl = paint(m)
    expect(bl == [('track', (0, 0, 276, 52), (0, 0, 276, 52)), ('fill', (0, 0, 16, 52), (0, 0, 16, 52)), ('ink', (0, 0, 2, 24), (14, 14, 2, 24)), ('glyph', (2, 0, 22, 24), (16, 14, 22, 24))] and len(fl) == 1,
           f'6: a 16 px sliver of fill, the glyph split at its edge: 2 px dark, 22 px white ({bl})')
    for v, n_fill, glyph in ((0, None, (0, 24)), (5, 13, (0, 24)), (100, 276, None)):
        m = page(volume=v, maxv=100)
        bl, fl = paint(m)
        got = {k: (s, d) for k, s, d in bl}
        expect([k for k, _, _ in bl][:1] == ['track'] and (('fill' in got) == bool(n_fill)) and (not n_fill or got['fill'][0][2] == n_fill) and (('glyph' in got) == (glyph is not None)) and (glyph is None or got['glyph'][0] == (0, 0, 24, 24))
               and (glyph is not None or got['ink'][0] == (0, 0, 24, 24)) and ('ink' not in got or v == 100) and not fl, f'{v} with no Max: fill {n_fill}, glyph all {"white" if glyph else "dark"}, no tick ({bl}, {fl})')
    for mx, tx in ((50, 137), (80, 219)):
        m = page(volume=10, maxv=mx)
        _, fl = paint(m)
        expect(fl == [(TC, tx, 12, 2, 28)], f'Max {mx}: the full tick at x {tx} ({fl})')
    for mx in range(100):   # the tick never leaves the capsule outline, at either end
        m = page(volume=10, maxv=mx)
        _, fl = paint(m)
        ok = len(fl) <= 1
        for c, x, y, w, h in fl:
            ok = ok and w == 2 and 0 <= x and x + w <= W_ and all(px('pod_vol_track', xx, yy)[3] >= 200 for xx in (x, x + 1) for yy in (y, y + h - 1)) and y >= 0 and y + h <= H_ and y + h // 2 == H_ // 2
        expect(ok, f'Max {mx}: the tick {fl} lies inside the capsule')
    m = page(volume=10, maxv=0); _, fl = paint(m)
    expect(fl == [] or fl[0][4] < 28, 'Max 0: the tick is shortened to the capsule\'s end')
    m = VM(('home_page',), maxv=80, headset=2, volume=20); m.setword(BTVOL, 64); m.tap()
    bl, fl = paint(m)
    expect(not fl and [d for k, _, d in bl if k == 'fill'] == [(0, 0, 176, 52)], f'Bluetooth: the Bluetooth volume 64 sets the fill (176 px) and there is no tick even with Max 80 ({bl}, {fl})')
    expect(paint(page(volume=42), canvas=False) == ([], []), 'an event without a canvas paints nothing')
    # the repaints: every refresh invalidates the bar, and the next paint reads the new word
    m = page(volume=20, maxv=100)
    expect(inval(m), 'the page invalidates the bar as it opens')
    for what, want in (('add', 21), ('dec', 20), ('up', 21), ('down', 20)):
        act(m, what)
        iv = len(inval(m)); bl, _ = paint(m)
        expect(iv >= 1 and [d for k, _, d in bl if k == 'fill'] == [(0, 0, want * 276 // 100, 52)], f'{what}: the bar is invalidated and the next paint is at {want}')
    act(m, 'slider', 55)
    bl, _ = paint(m)
    expect(m.words()[0] == 55 and [d for k, _, d in bl if k == 'fill'] == [(0, 0, 151, 52)], 'a drag: the bar follows the volume (55 -> 151 px)')
    m.setword(VOLUME, 30); m.calls = []; m.dispatch(m.win, EVT_FG)
    iv = len(inval(m)); bl, _ = paint(m)
    expect(iv >= 1 and [d for k, _, d in bl if k == 'fill'] == [(0, 0, 82, 52)], 'coming back to the front (a picker or Volume & Sound changed the volume) invalidates the bar')
    m = page(volume=80, maxv=80); act(m, 'add')
    expect(inval(m), 'a refused step still refreshes (and repaints) the bar')
    # the images go with the window; no art (a failed decode) leaves the bar unpainted, not broken
    m = page(volume=42)
    fn, c = m.bindings[(m.win, 0x0c)][-1]
    m.calls = []; m.call(fn, a0=c, a1=0, count=1000000)
    expect(len([x for x in m.calls if x[0] == 'bitmap_destroy']) == 4 and paint(m)[0] == [], 'the window\'s destroy frees the four bitmaps; nothing is painted after')
    m = VM(('home_page',)); m.load_image = 1; m.tap()
    expect(paint(m) == ([], []) and not m.bitmaps, 'with no decodable art nothing is painted and nothing leaks')


def row_tests(ctx):
    """The second card: Max Volume, Channel Balance, Volume & Sound and Output open their pages once, with their values."""
    expect = ctx.expect
    t = awtk_ui.parse(open(os.path.join(WORK, UI), 'rb').read())
    card, rows = t.find('pod_volume'), [t.find(f'pod_row{i}') for i in range(4)]
    expect(all(r is not None and r.type == 'list_item' for r in rows) and t.find('pod_row4') is None, 'four rows, pod_row0 .. pod_row3 (no Gain, no Equalizer)')
    labs = [next(c for c in r.children if c.name == f'pod_label{i}') for i, r in enumerate(rows)]
    expect([l.get('tr_text') for l in labs] == ['Max Volume', 'Channel Balance', 'Volume & Sound', 'Output'] and [r.h for r in rows] == [52] * 4 and rows[0].y == card.y + card.h == CARD_H + 10 + card.y and all(rows[i].y == rows[i - 1].y + 52 for i in range(1, 4)),
           'Max Volume, Channel Balance, Volume & Sound, Output, 52 px each, in one card 10 px under the volume card')
    expect(rows[3].y + 52 == O['VD_PANEL_H'] and O['VD_LIST_H'] == O['VD_PANEL_H'] + 10, f'the last row ends where the closing taps start (VD_PANEL_H {O["VD_PANEL_H"]}), the list 10 px under it')
    imgs = [next(c for c in r.children if c.type == 'image' and (c.get('image') or '').startswith('pod_ci_')).get('image') for r in rows]
    def glyphs(asset):
        ps = awtk_ui.parse(open(os.path.join(WORK, UI.replace('m1plus_volume', asset)), 'rb').read())
        return {next(c for c in r.children if c.name.startswith('pod_label')).get('tr_text'): next(c for c in r.children if c.type == 'image' and (c.get('image') or '').startswith('pod_ci_')).get('image') for r in ps.walk() if r.type == 'list_item' and any(c.type == 'image' and (c.get('image') or '').startswith('pod_ci_') for c in r.children)}
    psimg, pbimg = glyphs('m1plus_psvolume'), glyphs('m1plus_playset')
    expect(imgs == ['pod_ci_gauge', psimg['Channel Balance'], 'pod_ci_volume_2', pbimg['Output']] and [r.get('style:normal:bg_image') for r in rows] == ['pod_cdg_top'] + ['pod_cdg_mid'] * 2 + ['pod_cdg_bot'],
           f'the glyphs are the Settings rows\' (Max Volume a gauge, Channel Balance as on Volume & Sound, Volume & Sound a speaker, Output as on Playback Settings) ({imgs}); glass pieces: a top, two mid and a bottom')
    expect(all(t.find(f'pod_value{i}') is not None for i in (0, 1, 3)) and t.find('pod_value2') is None, 'Max Volume, Channel Balance and Output show a value, Volume & Sound none')
    hairs = [c for r in rows[:3] for c in r.children if c.name == 'pod_hair']
    chev = [c for r in rows for c in r.children if c.name == 'pod_chevron']
    expect(len(hairs) == 3 and all(h.get('style:normal:bg_color') == '#FFFFFF1A' for h in hairs) and len(chev) == 4 and all(c.get('image') == 'pod_chev_g' for c in chev)
           and all(t.find(f'pod_value{i}').get('style:normal:text_color') == '#C8C8C8' for i in (0, 1, 3)), 'on glass: white hairlines, the lighter chevron and grey')
    # the values
    m = page(); m.setword(MAXV, 80); m.calls = []; m.dispatch(m.win, EVT_FG)
    expect(m.txt('pod_value0')[-1:] == ['80'] and m.txt('pod_value1') and m.txt('pod_value3')[-1:] == [m.tr('Headphones')], f'back in front: Max Volume 80, the balance, Output Headphones ({m.txt("pod_value0")}, {m.txt("pod_value1")}, {m.txt("pod_value3")})')
    expect(not [c for c in m.calls if c[0] in ('widget_set_opacity', 'widget_set_sensitive') and c[1] == m.widgets['pod_row0']], 'the Max Volume row is never dimmed (no Line Out rule)')
    m.setword(HEADSET, 2); m.calls = []; m.dispatch(m.win, EVT_FG)
    expect(m.txt('pod_value3')[-1:] == [m.tr('Bluetooth')], f'Bluetooth: the Output row says so ({m.txt("pod_value3")})')
    # each row opens its page once
    for k, asset in enumerate(('m1plus_psmaxvol', 'm1plus_psbal', 'm1plus_psvolume', 'm1plus_psoutput')):
        win = PAGES_OF[asset]
        m = page(('home_page',)); m.calls = []; m.dispatch(m.widgets[f'pod_row{k}'], EVT_CLICK_)
        expect(m.seen('window_open') == [('window_open', asset)] and m.names_() == ['home_page', NAME, win], f'row {k} opens {asset} over the page ({m.seen("window_open")}, {m.names_()})')
        # in the stack under our page: the target is restacked, no second window; our page (the route the user came by) is not closed
        m = page(('home_page', win)); m.calls = []
        m.dispatch(m.widgets[f'pod_row{k}'], EVT_CLICK_)
        expect(not m.seen('window_open', 'window_close') and m.names_() == ['home_page', NAME, win], f'row {k} with {asset} already in the stack: it is restacked in front of our page, never opened twice, nothing closed ({m.calls[:5]}, {m.names_()})')
        # its own sub-page directly above it is closed, our page stays
        m = VM(('home_page', win)); m.push('m1plus_psvolume_page' if k != 2 else 'm1plus_psgain_page', win); m.tap(); m.calls = []
        m.dispatch(m.widgets[f'pod_row{k}'], EVT_CLICK_)
        expect(m.closed and NAME not in m.closed and m.names_().count(win) == 1 and m.names_()[-1] == win and NAME in m.names_(), f'row {k}: a sub-page left above {asset} is closed, our page is not ({m.closed}, {m.names_()})')
        # under the player (a window that leaves settings): the target is brought to the front, the player and our page stay below it
        m = page(('home_page', win, 'playing_page')); m.calls = []
        m.dispatch(m.widgets[f'pod_row{k}'], EVT_CLICK_)
        expect(not m.seen('window_open') and m.names_().count(win) == 1 and m.names_()[-1] == win and 'playing_page' in m.names_(), f'row {k} with {asset} under the player: restacked, no second window ({m.names_()})')


    # the Settings route (Playback > Volume & Sound > Gain, Max Volume, Equalizer, Volume & Sound) shares the one window
    import pod_pages
    for act_, idx, asset in ((pod_pages.ACT_GAIN, pod_pages.PSGAIN_PAGE_INDEX, 'm1plus_psgain'), (pod_pages.ACT_MAXVOL, pod_pages.PSMAXVOL_PAGE_INDEX, 'm1plus_psmaxvol'), (pod_pages.ACT_BALANCE, pod_pages.PSBAL_PAGE_INDEX, 'm1plus_psbal'), (pod_pages.ACT_PEQ, pod_pages.PEQ_PAGE_INDEX, 'm1plus_peq'), (pod_pages.ACT_PAGE, pod_pages.PSVOLUME_PAGE_INDEX, 'm1plus_psvolume'), (pod_pages.ACT_PAGE, pod_pages.PSOUTPUT_PAGE_INDEX, 'm1plus_psoutput')):
        win = PAGES_OF[asset]
        def settings_row(m):
            row = m.alloc(12); m.setword(row, m.cstr('pod_row0')); m.setword(row + 4, act_); m.setword(row + 8, idx)
            m.calls = []; m.call(PSYMS['on_row'], a0=row, count=6000000)
        # (the page opened from the Volume page, then Control Center > Playback (> Volume & Sound) over it)
        m = VM(('home_page', NAME, win, 'm1plus_playset_page') + (('m1plus_psvolume_page',) if asset != 'm1plus_psvolume' else ()))
        before = m.names_()
        settings_row(m)
        expect(not m.seen('window_open', 'window_close') and m.names_().count(win) == 1 and m.names_()[-1] == win and sorted(m.names_()) == sorted(before), f'Settings route, {asset} already open under the Volume page: restacked, no second window, nothing closed ({m.calls[:4]}, {before} -> {m.names_()})')
        m = VM(('home_page', 'm1plus_playset_page')); settings_row(m)
        expect(m.seen('window_open') == [('window_open', asset)] and m.names_() == ['home_page', 'm1plus_playset_page', win], f'Settings route, {asset} not open: opened ({m.calls[:3]})')
        m = VM(('home_page', win)); settings_row(m)
        expect(not m.seen('window_open') and m.names_() == ['home_page', win], f'Settings route, {asset} already in front: left alone ({m.calls[:3]})')


def route_tests(ctx):
    """Back navigation across the routes to the shared pages: a window is closed only when the route that is reopening its page opened it (docs/modules/pulldown.md, opener tracking)."""
    expect = ctx.expect
    PEQ = 'm1plus_peq_page'
    # Volume (status bar tap), then Equalizer from its Control Center tile, then the status bar tap again: Equalizer is not Volume's sub-page, Back returns to it
    m = page(('home_page',)); m.tile_eq()
    expect(m.names_() == ['home_page', NAME, PEQ], f'the Equalizer tile opens the page over Volume ({m.names_()})')
    m.tap()
    expect(not m.closed and m.names_() == ['home_page', PEQ, NAME], f'Volume > EQ tile > status bar tap: Volume is restacked and the Equalizer stays under it ({m.closed}, {m.names_()})')
    # the reverse: Equalizer open, status bar tap opens Volume, the Equalizer tile again: Volume is not the Equalizer's sub-page
    m = VM(('home_page', PEQ)); m.tap(); m.tile_eq()
    expect(not m.closed and m.names_() == ['home_page', NAME, PEQ], f'EQ > status bar tap > EQ tile: the Equalizer is restacked and Volume stays under it ({m.closed}, {m.names_()})')
    # a row's page is Volume's sub-page: the status bar tap closes it, even with other windows above it
    m = page(('home_page',)); m.calls = []; m.dispatch(m.widgets['pod_row0'], EVT_CLICK_)
    m.push('m1plus_playset_page'); m.tap()
    expect(m.closed == ['m1plus_psmaxvol_page'] and m.names_() == ['home_page', 'm1plus_playset_page', NAME], f'Volume > Max Volume row > Playback over it > status bar tap: only Max Volume (opened by Volume) is closed ({m.closed}, {m.names_()})')
    # the Settings tile (pd_open_own, which closes what is above its page) keeps a Volume page the status bar opened over it, and closes what Settings opened
    m = VM(('home_page', 'm1plus_settings_page')); m.push('m1plus_display_page', 'm1plus_settings_page'); m.tap(); m.tile_eq(9)
    expect(m.closed == ['m1plus_display_page'] and m.names_() == ['home_page', NAME, 'm1plus_settings_page'], f'Settings > Display > status bar Volume > Settings tile: Display (Settings\' own) is closed, Volume stays ({m.closed}, {m.names_()})')
    # Volume's Output row, the player over it, then Settings > Playback > Output: the one Output window comes to the front, Volume stays
    m = page(('home_page',)); m.dispatch(m.widgets['pod_row3'], EVT_CLICK_); m.push('playing_page')
    row = m.alloc(12); m.setword(row, m.cstr('pod_row0')); m.setword(row + 4, pod_pages.ACT_PAGE); m.setword(row + 8, pod_pages.PSOUTPUT_PAGE_INDEX); m.closed = []
    m.call(PSYMS['on_row'], a0=row, count=6000000)
    expect(not m.closed and m.names_() == ['home_page', NAME, 'playing_page', 'm1plus_psoutput_page'], f'Volume > Output row > player > Settings\' Output row: one Output window, in front, nothing closed ({m.closed}, {m.names_()})')
    # the Playback tile over Volume, through the real routes (pd_open_settings, then the Volume & Sound row): neither Settings page is Volume's
    m = page(('home_page',)); m.call(PSYMS['pd_open_settings'], a0=m.cstr('playset/playset_page'), count=6000000)
    row = m.alloc(12); m.setword(row, m.cstr('pod_row0')); m.setword(row + 4, pod_pages.ACT_PAGE); m.setword(row + 8, pod_pages.PSVOLUME_PAGE_INDEX)
    m.call(PSYMS['on_row'], a0=row, count=6000000)
    expect(m.names_() == ['home_page', NAME, 'm1plus_playset_page', 'm1plus_psvolume_page'], f'the Playback tile, then Volume & Sound, over Volume ({m.names_()})')
    m.tap()
    expect(not m.closed and m.names_() == ['home_page', 'm1plus_playset_page', 'm1plus_psvolume_page', NAME], f'Volume > Playback tile > Volume & Sound > status bar tap: both Settings pages stay ({m.closed}, {m.names_()})')
    # Equalizer > Presets > Get from AutoEq (its own window_open), then the Equalizer tile: AutoEq goes with Presets
    m = VM(('home_page',)); m.tile_eq(); m.push('m1plus_peqlib_page', PEQ)
    m.call(PSYMS['autoeq_open'], count=400000000)
    expect(m.names_() == ['home_page', PEQ, 'm1plus_peqlib_page', 'm1plus_autoeq_page'], f'AutoEq opens over Presets ({m.names_()})')
    m.push('playing_page'); m.closed = []; m.tile_eq()
    expect(m.closed == ['m1plus_autoeq_page', 'm1plus_peqlib_page'] and m.names_() == ['home_page', 'playing_page', PEQ], f'Equalizer > Presets > AutoEq > player > tile: Presets and AutoEq are closed ({m.closed}, {m.names_()})')
    # the Settings and Sleep Timer tiles over Volume: a tile's page is not the sub-page of the window that happened to be in front
    for tile, own in ((9, 'm1plus_settings_page'), (8, 'm1plus_sleeptimer_page')):
        m = page(('home_page',)); m.tile_eq(tile)
        expect(m.names_() == ['home_page', NAME, own], f'the tile opens {own} over Volume ({m.names_()})')
        m.tap()
        expect(not m.closed and m.names_() == ['home_page', own, NAME], f'Volume > {own} tile > status bar tap: Volume is restacked and the page stays under it ({m.closed}, {m.names_()})')




# ---- the Key HUD (patch/volume.c vol_key_open, payload hook 46)

HUD_NAME, STOCK_STRIP = 'pod_volhud', 'dialog/volume_dialog'


def hud(m):
    """The HUD view the payload made on the window (the last 'pod_volhud'), or None; its label child."""
    v = m.widgets.get(HUD_NAME)
    return v


def hud_alive(m):
    return [w for kids in m.children.values() for w in kids if w == m.widgets.get(HUD_NAME)]


def key_event(m, key):
    e = m.alloc(0x30); m.u.mem_write(e, bytes(0x30)); m.setword(e + O['EV_KEY'], key)
    return e


def press(m, key=KEY_UP_, ctx=1, event=None):
    """on_wm_keyup_fun's call, now vol_key_open(event, 1). Calls of the whole press; the answer."""
    m.calls = []
    e = key_event(m, key) if event is None else event
    ret = m.call(PSYMS['vol_key_open'], a0=e, a1=ctx, count=6000000)
    return ret


def hmachine(stack=('home_page',), bar=True, **kw):
    """A machine for the strip: no Volume page widgets (nothing but the strip's own exists under the window to find); with the status bar (bar) or without (a full-screen window)."""
    m = VM(stack, page_widgets=False, **kw)
    return m.with_sysbar() if bar else m


def hud_kind(m, b):
    """Which glyph a blitted bitmap is: the dark ink or the white glyph (the first opaque pixel)."""
    data, w, h = m.bitmaps[b]
    px = bytes(m.u.mem_read(data, w * h * 4))
    i = next(i for i in range(w * h) if px[i * 4 + 3] > 200)
    return 'ink' if px[i * 4] < 64 else 'glyph'


def hud_paint(m, canvas=True):
    cv, ev = m.alloc(0x100), m.alloc(0x40)
    m.setword(ev + O['EVENT_PAINT_CANVAS'], cv)
    m.blits.clear(); m.fills.clear()
    m.dispatch(hud(m), O['EVT_BEFORE_PAINT'], ev if canvas else 0)
    return [(hud_kind(m, b), s_, d) for b, s_, d in m.blits], list(m.fills)


def hud_label(m):
    """The number's label: the view's child."""
    return next((c for c in m.children.get(hud(m), []) if m.types.get(c) == 'label'), None)


def hud_text(m):
    lab = hud_label(m)
    return [c[2] for c in m.calls if c[0] == 'widget_set_text_utf8' and c[1] == lab]


def hud_pin_tests(ctx):
    """The site: stock's strip call with its three loads of a0, and what the build made of it."""
    expect = ctx.expect
    stock, built = stock_demo_bytes(), built_demo_bytes()
    site, nops = pod.VOLKEY_SITE, pod.VOLKEY_NOPS
    expect(site == 0x4cdee0 and nops == (0x4cdebc, 0x4cded4, 0x4cdee4) and word_of(stock, site) == 0x04111066 and all(word_of(stock, a) == w for a, w in ((0x4cdebc, 0x8f848020), (0x4cded4, 0x8f848020), (0x4cdee4, 0x2484df08), (0x4cded8, 0x24050001))),
           'stock opens the strip with `bal navigator_to_with_context` at 0x4cdee0, a1 = 1 at 0x4cded8, a0 = the string loaded at 0x4cdebc / 0x4cded4 and in the delay slot 0x4cdee4')
    bw = word_of(built, site)
    expect(bw >> 26 == 3 and (bw & 0x3ffffff) << 2 == PSYMS['vol_key_open'] and all(word_of(built, a) == 0 for a in nops) and word_of(built, 0x4cded8) == 0x24050001 and word_of(built, 0x4cdeec) == 0x8fbc0010,
           'the build made it `jal vol_key_open` with the three loads of a0 nopped; a1 = 1 and the gp reload are stock\'s')
    expect(MANIFEST['hook_volume_key'] == {'addr': site, 'target': PSYMS['vol_key_open']}, 'the manifest records the hook')
    patched = {site, *nops}
    expect(all(word_of(stock, a) == w for a, w, _ in pod.VOLKEY_PINS) and all(word_of(built, a) == w for a, w, _ in pod.VOLKEY_PINS if a not in patched), 'every pinned word is stock\'s, in the stock image and the build (the patched ones apart)')
    expect(stock[pod.fileoff(stock, 0x74df08):pod.fileoff(stock, 0x74df08) + 21] == b'dialog/volume_dialog\0' and O['VOLKEY_NAME'] == 0x74df08, 'the fallback\'s string is stock\'s "dialog/volume_dialog"')
    # a0 is the event on every path to the call: the only branches into the loads are these two (a scan of the function), and nothing between sets a0
    from capstone import Cs, CS_ARCH_MIPS, CS_MODE_MIPS32, CS_MODE_LITTLE_ENDIAN
    md = Cs(CS_ARCH_MIPS, CS_MODE_MIPS32 + CS_MODE_LITTLE_ENDIAN); md.detail = False
    lo, hi = 0x4cdc4c, 0x4cdc4c + 0x3f0
    ins = list(md.disasm(stock[pod.fileoff(stock, lo):pod.fileoff(stock, hi)], lo))
    into = [i.address for i in ins if i.mnemonic in ('b', 'beq', 'bne', 'beqz', 'bnez', 'bal', 'bgez', 'blez', 'bgtz', 'bltz') and int(i.op_str.split(',')[-1].strip(), 0) in (0x4cded4, 0x4cded8, 0x4cdedc, site, 0x4cdee4)]
    expect(into == [0x4cdeac, 0x4cdeb8], f'only 0x4cdeac and 0x4cdeb8 branch to the loads of a0 and the call ({[hex(a) for a in into]})')
    between = [i for i in ins if 0x4cde8c <= i.address < site and i.address not in nops and i.op_str.split(',')[0].strip() == '$a0']
    expect(not between, 'nothing from the key test (0x4cde8c) to the call writes a0 but the nopped loads')
    expect(all(i.mnemonic == 'nop' for i in md.disasm(built[pod.fileoff(built, 0x4cdee4):pod.fileoff(built, 0x4cdee4) + 4], 0x4cdee4)), 'the delay slot is a nop')


def hud_art_tests(ctx):
    """The strip's constants are stock's volume_dialog strip (its first 30 rows) and its two images' colours."""
    expect = ctx.expect
    from PIL import Image
    raw = os.path.join(paths.find_stock(paths.ZIP), 'rootfs', 'release/assets/default/raw')
    root = awtk_ui.parse(open(os.path.join(raw, 'ui/dialog/volume_dialog.bin'), 'rb').read())
    def find(w, name):
        if w.name == name: return w
        return next((r for c in w.children for r in [find(c, name)] if r), None)
    page, icon, bar, num = (find(root, n) for n in ('view_page1', 'img_vol', 'progressbar_vol', 'label_vol'))
    expect((root.w, page.h) == (O['VH_W'], O['VH_H']) == (320, 30) and page.get('self_layout') == 'default(x=0,y=0,w=100%,h=30)' and page.get('style:normal:bg_color') == '#000000' and O['VH_BG'] == 0xff000000, 'the strip is stock\'s view_page1: 320 x 30, black')
    expect(icon.x == O['VH_ICON_X'] == 10 and (bar.x, bar.y, bar.h) == (O['VH_BAR_X'], O['VH_BAR_Y'], O['VH_BAR_H']) == (40, 11, 8) and bar.w - 10 == O['VH_BAR_W'] == 230, 'the speaker at x 10 and the bar at (40, 11), 8 tall, as stock lays them out; 10 px shorter than stock\'s 240 so a 100 fits after it')
    expect(num.get('style:normal:font_size') == str(O['VH_NUM_PX']) == '20' and num.get('style:normal:text_color') == '#FFFFFF' and O['VH_NUM'] == 0xffffffff and num.x + num.w > O['VH_NUM_R'] == 314,
           'the number is stock\'s 20 px white, right aligned 6 px short of the edge (stock\'s box starts at 290 and a 100 would overflow it)')
    rgba = lambda n: Image.open(os.path.join(raw, 'images/xx', n + '.png')).convert('RGBA').getpixel((100, 4))
    word = lambda c: c[0] | c[1] << 8 | c[2] << 16 | c[3] << 24
    expect(word(rgba('volume_bg')) == O['VH_TRACK'] and word(rgba('volume_fg')) == O['VH_ORANGE'], f'the track and the orange are stock\'s volume_bg / volume_fg ({rgba("volume_bg")}, {rgba("volume_fg")})')
    expect(O['VH_MS'] == 1500 and O['VH_TICK_OUT'] == 2, 'the strip stays 1.5 s; the Max tick stands 2 px past the bar')


def hud_press_tests(ctx):
    """A volume key: stock's step through the HUD view, stock's timer stopped, ours started; a second press reuses the view; the timer ends it."""
    expect = ctx.expect
    m = hmachine(('home_page', 'playing_page'), volume=30, maxv=100)
    win, sb = m.stack[-1][1], m.sysbar
    expect(press(m, KEY_UP_) is not None and not m.seen('nav_ctx'), f'vol+ does not open stock\'s dialog ({m.calls[:4]})')
    v = hud(m)
    kids = m.children.get(sb, [])
    expect(m.words()[0] == 31 and [c[:2] for c in stores(m)] == [('set_devicevolume', 31), ('write_int_config', 31)], f'it steps by one with stock\'s code on the first press: saved and set ({stores(m)})')
    expect(v and kids == [v] and m.parent.get(v) == sb and not m.children.get(win) and len([c for c in m.calls if c[0] == 'view_create']) == 1 and m.props.get((v, 'sensitive')) == 0, f'one view on the status bar window, insensitive; nothing on the page ({kids})')
    expect((m.props[(v, 'x')], m.props[(v, 'y')], m.props[(v, 'w')], m.props[(v, 'h')]) == (0, 0, 320, 30), f'over the whole bar, 320 x 30 ({[m.props[(v, k)] for k in "xywh"]})')
    adds = [c for c in m.calls if c[0] == 'add_timer' and c[2] != PSYMS['vh_anim']]
    expect([c[1] for c in adds] == [v, v] and [c[3] for c in adds] == [3000, 1500] and adds[0][2] == TIMER_CB and len(m.active) == 1 and list(m.active.values())[0][2] == 1500, f'stock\'s 3 s timer was added to the view and stopped, ours (1.5 s) is the only one left ({adds}, {m.active})')
    expect(m.props.get((v, 'timer_idex')) == 0xffffffff and len(m.removed) == 1 and m.removed[0][0] == v, f'stock\'s stop removed its timer and left timer_idex at -1 ({m.removed})')
    lab = hud_label(m)
    expect(hud_text(m) == ['31'] and lab and m.props[(lab, 'h')] == 30 and m.props[(lab, 'x')] + m.props[(lab, 'w')] == O['VH_NUM_R'] + 1 and m.props.get((lab, 'sensitive')) == 0, f'the number 31 in a label ending at x 314 ({hud_text(m)})')
    styles = [(n, val) for w, n, val in m.styled if w == lab]
    expect(all(n in [f'{st}:{p}' for st in ('normal', 'disable', 'focused') for p in ('font_size', 'text_color')] for n, _ in styles) and {val for n, val in styles if n.endswith('font_size')} == {20} and {val for n, val in styles if n.endswith('text_color')} == {0xffffffff} and len(styles) == 6,
           f'20 px, white, in the normal, disable and focused styles ({styles})')
    expect(not [c for c in m.calls if c[0] in ('slider_set_value', 'widget_set_enable')], 'stock\'s refresh found no widget of the dialog in the view')
    expect(any(c[0] == 'widget_invalidate_force' and c[1] == v for c in m.calls), 'the HUD is invalidated')
    first_id = next(iter(m.active))
    press(m, KEY_UP_)
    expect(len([c for c in m.calls if c[0] == 'view_create']) == 0 and m.words()[0] == 32 and hud_text(m) == ['32'], f'a second press reuses the view and steps again ({m.words()}, {hud_text(m)})')
    expect(first_id not in m.active and len(m.active) == 1 and list(m.active.values())[0][2:] == (1500,) and any(r[1] == first_id for r in m.removed), f'our timer was removed and added again ({m.active}, {m.removed})')
    press(m, KEY_DOWN_)
    expect(m.words()[0] == 31 and hud_text(m) == ['31'] and len(m.active) == 1, 'vol- steps down')
    expect(not m.advance(1400) and hud_alive(m), 'nothing happens before 1.5 s')
    expect(m.advance(1500) and not m.active and not m.seen('window_close'), 'our timer ends at 1.5 s and closes nothing')
    expect(('widget_set_visible', v, 0) in m.calls and not [c for c in m.calls if c[0] in ('widget_destroy', 'destroy_async')] and hud_alive(m) and len(m.bitmaps) == 2, 'the tick only hides the view: not destroyed, label and images kept')
    expect(not m.dying, 'nothing is destroyed')
    press(m, KEY_UP_)
    expect(hud(m) == v and not [c for c in m.calls if c[0] in ('view_create', 'widget_destroy')] and ('widget_set_visible', v, 1) in m.calls and m.words()[0] == 32 and hud_text(m) == ['32'] and len(m.active) == 1 and len(m.bitmaps) == 2,
           'the next press on the same window shows the same view again and steps; one timer')
    # ROTATEMODE: the event already carries the swapped key; the hook never swaps again, nor writes the event
    m = hmachine(volume=30, maxv=100); m.setword(pod.DATA['ROTATEMODE'][0], 1)
    e = key_event(m, KEY_DOWN_)   # (on_wm_keyup_fun's swap has turned a vol+ into this)
    press(m, event=e)
    expect(m.words()[0] == 29 and m.word(e + O['EV_KEY']) == KEY_DOWN_, 'the swapped key is taken as it comes; the event is not written')
    # the Max Volume cap and the ends: stock's refusals, the HUD still shows
    for kw, key, want in ((dict(volume=80, maxv=80), KEY_UP_, 80), (dict(volume=100, maxv=100), KEY_UP_, 100), (dict(volume=0, maxv=100), KEY_DOWN_, 0)):
        m = hmachine(**kw); press(m, key)
        expect(m.words()[0] == want and not stores(m) and hud_text(m) == [str(want)] and len(m.active) == 1, f'{kw}: the step is refused, nothing saved, the HUD shows {want}')
    # Bluetooth: the Bluetooth word, no Max Volume
    m = hmachine(volume=20, maxv=40, headset=2); m.setword(BTVOL, 70); press(m, KEY_UP_)
    expect(m.words() == (20, 71, 40) and hud_text(m) == ['71'] and ('write_int_config', 71, 'PLAYSET', 'BTVOLUME') in [c[:4] for c in PS.loud_calls(m)], f'on Bluetooth btsource_volume steps and shows ({m.words()})')
    # a full-screen top window (it starts above the bar's bottom, or there is no bar): the strip is its own child at the same screen place
    m = hmachine(bar=False); w = m.stack[-1][1]; m.setword(w + O['W_X'], 0)
    press(m)
    expect(m.parent.get(hud(m)) == w and (m.props[(hud(m), 'x')], m.props[(hud(m), 'y')]) == (0, 0), f'no bar: on the window at (0, 0) ({m.parent.get(hud(m))})')
    m = hmachine(); w = m.stack[-1][1]; m.setword(w + O['W_Y'], 0); press(m)
    expect(m.parent.get(hud(m)) == w and m.props[(hud(m), 'y')] == 0, 'a window at y 0 covers the bar: the strip goes on the window')
    m = hmachine(bar=False); w = m.stack[-1][1]; m.setword(w + O['W_Y'], 10); press(m)
    expect(m.props[(hud(m), 'y')] == 0xfffffff6 or m.props[(hud(m), 'y')] == -10, f'its own position is subtracted ({m.props[(hud(m), "y")]})')
    # a page whose widgets carry stock's names (Max Volume, Boot Volume) is not touched by the step
    m = hmachine(('home_page', 'm1plus_psmaxvol_page'), volume=30, maxv=100)
    pw = m.stack[-1][1]
    for n in ('label_vol', 'vol_slider', 'vol_label'): m.lookups[(pw, n)] = m.widget(n)
    m.setword(SHOWPAGE, 1); press(m); m.setword(SHOWPAGE, 2); press(m)
    expect(m.words()[0] == 32 and not [c for c in m.calls if c[0] in ('slider_set_value', 'widget_set_text_utf8') and c[1] in (m.widgets['label_vol'], m.widgets['vol_slider'], m.widgets['vol_label'])],
           'with a Max Volume page under it the step writes nothing into the page\'s own label or slider: stock\'s refresh runs on the view')
    # another page in front: the same strip on the bar, not made again
    m = hmachine(('home_page',), volume=30, maxv=100); press(m); v = hud(m)
    m.push('playing_page'); press(m)
    expect(hud(m) == v and not [c for c in m.calls if c[0] in ('view_create', 'widget_destroy')] and len(m.bitmaps) == 2 and m.words()[0] == 32, 'a press over another page reuses the strip on the bar')
    # a full-screen window in front: the old strip is destroyed at once and a new one is made on that window
    w = m.push('screensaver_page'); m.setword(w + O['W_Y'], 0); old_bm = set(m.bitmaps)
    press(m); v2 = hud(m)
    expect(v2 != v and ('widget_destroy', v) in m.calls and m.parent[v2] == w and len(m.active) == 1 and any(r[0] == v for r in m.removed) and not old_bm & set(m.bitmaps) and len(m.bitmaps) == 2 and m.words()[0] == 33,
           f'on another host the old view is destroyed synchronously (timer removed, images freed) and a new one is made there ({m.calls[:3]})')
    m.settle()
    expect(len(m.bitmaps) == 2 and hud_alive(m) and m.children.get(m.sysbar, []) == [], 'the old view is gone from the bar; the new view and its two bitmaps remain')
    # the window goes first: its destroy takes the view; the images are freed, the timer removed
    m = hmachine(volume=30); press(m); v = hud(m)
    m.dying.append(v); m.removed.clear(); m.settle()
    expect(not m.bitmaps and any(r[0] == v for r in m.removed) and not hud_alive(m), 'the view\'s own EVT_DESTROY (its window closed) frees the images and removes the timer')
    m.active.clear(); press(m)
    expect(hud_alive(m) and len(m.bitmaps) == 2, 'and the next press makes a new one')


def hud_fallback_tests(ctx):
    """Stock's strip, no step, no view."""
    expect = ctx.expect
    cases = [
        ('a dialog on top', hmachine(('home_page', 'dropdown_dialog'), volume=30), KEY_UP_),
        ('stock\'s own dialog on top', hmachine(('home_page', 'volume_dialog'), volume=30), KEY_UP_),
        ('another key', hmachine(volume=30), 0x30),
        ('no window', hmachine((), volume=30), KEY_UP_),
        ('no volume key (the play key)', hmachine(volume=30), 0xd5),
    ]
    for why, m, key in cases:
        press(m, key)
        expect(m.seen('nav_ctx') == [('nav_ctx', STOCK_STRIP, 1)] and m.words()[0] == 30 and not stores(m) and not m.seen('view_create') and not m.active and not m.bitmaps and not [c for c in m.calls if c[0] == 'view_create'],
               f'{why}: stock\'s call with its own arguments, no step, no view ({m.calls[:4]})')
    m = hmachine(volume=30); press(m, event=0)
    expect(m.seen('nav_ctx') == [('nav_ctx', STOCK_STRIP, 1)], 'no event: stock\'s call')
    # an asset that will not decode, a label that will not be made, a view that will not be made: stock, nothing left behind, no step
    def refused(m, why):
        nav = m.seen('nav_ctx') == [('nav_ctx', STOCK_STRIP, 1)] and m.words()[0] == 30 and not stores(m) and not m.active
        m.settle()   # (the view's destroy: AWTK runs its EVT_DESTROY handler, which frees what was made)
        expect(nav and not m.bitmaps and not hud_alive(m), f'{why}: stock\'s call, no step, the view and the images are gone ({len(m.bitmaps)} bitmaps)')
    m = hmachine(volume=30); m.images.pop('pod_ci_volume'); press(m); refused(m, 'a missing image')
    m = hmachine(volume=30); m.create_fail = {'label_create'}; press(m); refused(m, 'no label')
    m = hmachine(volume=30); m.create_fail = {'view_create'}; press(m)
    expect(m.seen('nav_ctx') == [('nav_ctx', STOCK_STRIP, 1)] and m.words()[0] == 30 and not m.bitmaps, 'no view: stock\'s call')
    m = hmachine(volume=30); m.widget_on_fail = {O['EVT_DESTROY']}; press(m); refused(m, 'a refused destroy listener')
    m = hmachine(volume=30); m.widget_on_fail = {O['EVT_BEFORE_PAINT']}; press(m); refused(m, 'a refused paint listener')
    # a timer that will not start: the step is made, the view is hidden (nothing would hide it)
    m = hmachine(volume=30, timer_fail=True); press(m); m.settle()
    expect(m.words()[0] == 31 and not m.seen('nav_ctx') and ('widget_set_visible', hud(m), 0) in m.calls and not m.active, 'no timer: the volume still stepped and the HUD is hidden again, not destroyed')
    # the kill switch: the strip lives on the status bar of every screen, so the key goes to stock's dialog (docs/modules/safety.md)
    m = hmachine(volume=30); m.fs['/mnt/mmc/m1plus-off'] = b''; press(m)
    expect(m.seen('nav_ctx') == [('nav_ctx', STOCK_STRIP, 1)] and not hud_alive(m), 'the kill switch: stock\'s call, no strip')


def hud_motion_tests(ctx):
    """The strip slides down when it shows and up when it hides; the fill glides to each new level (vh_anim, one frame timer while either moves)."""
    expect = ctx.expect
    SL, GL, FM = O['VH_SLIDE_MS'], O['VH_GLIDE_MS'], O['M1_FADE_MS']
    s32 = lambda v: v - (1 << 32) if v >= 1 << 31 else v
    def frames(m): return [k for k, t in m.active.items() if t[1] == PSYMS['vh_anim']]
    def frame(m, ms):
        """ms pass, then the frame timer runs once: its answer (1 RET_REMOVE, 0 RET_REPEAT ...)."""
        m.clock += ms
        k = frames(m)[0]; w, cb, _ = m.active[k]
        m.setword(m.timer_info + 0x24, w); r = m.call(cb, a0=m.timer_info, count=2000000)
        if r == RET_REMOVE_: m.active.pop(k, None)
        return r
    y = lambda m: s32(m.props[(hud(m), 'y')])
    m = hmachine(volume=41, maxv=100); m.anim = True
    press(m, KEY_UP_)
    expect(len(frames(m)) == 1 and m.active[frames(m)[0]][2] == FM and y(m) == -30, f'the first press: the strip starts just above the screen, one frame timer of {FM} ms ({y(m)}, {frames(m)})')
    frame(m, SL // 2)
    expect(-30 < y(m) < 0, f'half way it is on its way down ({y(m)})')
    r = frame(m, SL)
    expect(y(m) == 0 and r == RET_REMOVE_ and not frames(m), f'at {SL} ms it is in place and the frame timer ends ({y(m)}, {r})')
    _, fl = hud_paint(m)
    expect(fl[2][3] == 42 * 230 // 100, f'the first press shows the level at once, no glide ({fl[2]})')
    # a press while it shows: the fill glides from the last level
    m.calls = []
    for _ in range(10): press(m, KEY_UP_)   # 52
    _, fl = hud_paint(m)
    expect(frames(m) and fl[2][3] < 52 * 230 // 100 and fl[2][3] >= 42 * 230 // 100, f'the next presses glide the fill from where it was ({fl[2]})')
    m.clock += GL; _, fl = hud_paint(m)
    expect(fl[2][3] == 52 * 230 // 100, f'after {GL} ms the fill is at the level ({fl[2]})')
    frame(m, 0)
    expect(not frames(m), 'and the frame timer ends')
    # the hide timer: it slides up, then is hidden at its resting place
    hide = next(k for k, t in m.active.items() if t[2] == 1500)
    w, cb, _ = m.active.pop(hide); m.setword(m.timer_info + 0x24, w); m.call(cb, a0=m.timer_info, count=2000000)
    expect(frames(m) and ('widget_set_visible', hud(m), 0) not in m.calls, 'the hide timer starts the slide up; still shown')
    frame(m, SL // 2); mid = y(m)
    r = frame(m, SL)
    expect(-30 < mid < 0 and r == RET_REMOVE_ and ('widget_set_visible', hud(m), 0) in m.calls and y(m) == 0, f'it slides up and is hidden back at its place ({mid}, {y(m)})')
    # a press while it slides up: it comes back down from where it is
    press(m, KEY_UP_); frame(m, SL); hide = next(k for k, t in m.active.items() if t[2] == 1500)
    w, cb, _ = m.active.pop(hide); m.setword(m.timer_info + 0x24, w); m.call(cb, a0=m.timer_info, count=2000000)
    frame(m, SL // 2); mid = y(m)
    press(m, KEY_DOWN_)
    frame(m, 1); start = y(m); frame(m, SL)
    expect(-30 < mid < 0 and mid <= start <= 0 and y(m) == 0 and ('widget_set_visible', hud(m), 0) not in [c for c in m.calls], f'a press mid-slide turns it back down from {mid} ({start} -> {y(m)})')
    # no frame timer: at once (the other sections run so)
    m = hmachine(volume=41, maxv=100); press(m, KEY_UP_)
    expect(y(m) == 0 and not frames(m), 'without a frame timer it is in place at once')


def hud_paint_tests(ctx):
    """The paint: the black strip, the speaker, the track, the fill cut at the value in orange (Neutral) or the accent, the Max tick."""
    expect = ctx.expect
    BG, TR, OR, TC = O['VH_BG'], O['VH_TRACK'], O['VH_ORANGE'], O['VB_TICK']
    m = hmachine(volume=41, maxv=100); press(m, KEY_UP_)   # the step makes it 42
    bl, fl = hud_paint(m)
    expect(bl == [('glyph', (0, 0, 24, 24), (10, 3, 24, 24))] and fl == [(BG, 0, 0, 320, 30), (TR, 40, 11, 230, 8), (OR, 40, 11, 96, 8)],
           f'42: black over the bar, the white speaker at (10, 3), the grey track and the orange fill cut at 42 % of 230 = 96 px; Max 100: no tick ({bl}, {fl})')
    m = hmachine(volume=41, maxv=80); press(m, KEY_UP_)
    _, fl = hud_paint(m)
    expect(fl[3:] == [(TC, 40 + 183, 9, 2, 12)], f'Max 80: the tick at 80 % of 230 (x 183 in the bar), 2 px past its top and bottom, after the fill ({fl})')
    m = hmachine(volume=5, maxv=0); press(m, KEY_DOWN_)
    _, fl = hud_paint(m)
    expect(fl[-1] == (TC, 40, 9, 2, 12), f'Max 0: the tick is kept inside the bar ({fl})')
    m = hmachine(volume=19, maxv=80, headset=2); m.setword(BTVOL, 63); press(m, KEY_UP_); txt = hud_text(m)
    _, fl = hud_paint(m)
    expect(fl == [(BG, 0, 0, 320, 30), (TR, 40, 11, 230, 8), (OR, 40, 11, 147, 8)] and txt == ['64'], f'Bluetooth: the Bluetooth volume (64 % = 147 px), no tick ({fl})')
    m = hmachine(volume=1, maxv=100); press(m, KEY_DOWN_)   # 0
    bl, fl = hud_paint(m)
    expect([k for k, _, _ in bl] == ['glyph'] and fl == [(BG, 0, 0, 320, 30), (TR, 40, 11, 230, 8)], f'0: no fill ({fl})')
    m = hmachine(volume=99, maxv=100); press(m, KEY_UP_)   # 100
    _, fl = hud_paint(m)
    expect(fl[-1] == (OR, 40, 11, 230, 8), f'100: the fill is whole ({fl})')
    # an accent: the fill is the accent's colour
    m = hmachine(volume=41, maxv=100); m.fs['/mnt/data/m1plus/appearance-accent'] = b'3\n'; press(m, KEY_UP_)
    _, fl = hud_paint(m)
    want = m.call(PSYMS['pal_fill'])
    expect(fl[2][0] == want and want != OR and fl[2][1:] == (40, 11, 96, 8), f'Green: the fill is the accent ({fl[2][0]:#x}, pal_fill {want:#x})')
    m = hmachine(volume=42, maxv=100); press(m)
    expect(hud_paint(m, canvas=False) == ([], []), 'an event without a canvas paints nothing')
    # a destroyed view (its host closed) paints nothing: its images are freed
    m = hmachine(volume=42, maxv=100); press(m); v = hud(m); m.dying.append(v); m.settle()
    cv, ev = m.alloc(0x100), m.alloc(0x40); m.setword(ev + O['EVENT_PAINT_CANVAS'], cv); m.blits.clear(); m.fills.clear()
    m.dispatch(v, O['EVT_BEFORE_PAINT'], ev)
    expect(not m.blits and not m.fills, 'a view whose host went paints nothing')


SECTIONS = [hud_motion_tests, pin_tests, page_tests, drawer_tests, glass_tests, open_tests, change_tests, text_tests, bar_tests, row_tests, route_tests, hud_pin_tests, hud_art_tests, hud_press_tests, hud_fallback_tests, hud_paint_tests]
