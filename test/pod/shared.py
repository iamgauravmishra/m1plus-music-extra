"""Payload pieces shared by several pages: pod_open_player (Now Playing opens the way a stock album row's tap opens it; patch/songops.c), the tone cache
(patch/common.c), and Cover Flow's first-album / last-album memory."""
import os, struct
from harness import *   # noqa: F401,F403  (test/patch.py initialises the harness before loading a module)


class StackMachine(StockEventMachine):
    """Play / Shuffle into Now Playing against a window stack. demo's own window_manager_get_top_window runs for real on
    a window manager struct laid out in emulated memory (children darray @0x58, a window's name @0x10 and flags @0x24, bit 4 =
    visible); navigator_back, window_close, navigator_window_is_exist and the navigator's open are the model: a window is
    removed at once, except one whose name is in anim (a close animation: it stays in the list, visible, until finish(), as
    window_close's pending close does, docs/modules/boot.md)."""
    MOCK = ('window_manager', 'navigator_window_is_exist', 'navigator_back', 'window_close', 'navigator_to_with_context')

    def __init__(self, stack, anim=(), songer=1, tracks=4, cls=0xff10):
        super().__init__()
        self.handlers.pop(pod.FUNCTIONS['window_manager_get_top_window'][2], None)   # stock's own
        self.wmw = self.alloc(0x100); self.u.mem_write(self.wmw, bytes(0x100))
        vt = self.alloc(0x40); self.u.mem_write(vt, bytes(0x40)); self.setword(self.wmw + 0x88, vt)   # the manager's own function table (no get_top_window slot: the default scan of the children runs)
        self.stack, self.anim, self.backs, self.closed, self.opened = [], set(anim), 0, [], []
        for name in stack: self.push(name)
        recs = [self.record(album='A', artist='B', title=f'T{i}', name=f'{i}.flac', path=f'/mnt/mmc/m/{i}.flac', rid=100 + i) for i in range(tracks)]
        for r in recs: self.present.add(self.read_cstr(self.word(r + O['REC_PATH'])))
        self.setword(pod.DATA['PDEQ_SHOWLIST'][0], self.new_deque(recs))
        self.setword(pod.DATA['G_CLASS_TYPE'][0], cls)
        self.u.mem_write(pod.DATA['SONGER_FLAG'][0], bytes([songer]))
        self.stock_songlist = True

    def push(self, name):
        w = self.alloc(0x40); self.u.mem_write(w, bytes(0x40))
        self.setword(w + O['WIDGET_NAME'], self.cstr(name)); self.u.mem_write(w + 0x24, struct.pack('<H', 0xd))
        self.stack.append((name, w)); self.sync()

    def sync(self):
        if self.stack: self.kids(self.wmw, [w for _, w in self.stack])
        else: self.setword(self.wmw + 0x58, 0)

    def names_(self): return [n for n, _ in self.stack]

    def top(self): return self.stack[-1] if self.stack else None

    def close(self, entry):
        self.closed.append(entry[0])
        if entry[0] not in self.anim: self.stack.remove(entry); self.sync()

    def finish(self):
        self.stack = [e for e in self.stack if e[0] not in self.anim or e[0] not in self.closed]; self.sync()

    def _hook(self, u, address, size, _):
        name = self.handlers.get(address)
        if name not in self.MOCK: return super()._hook(u, address, size, _)
        a0 = u.reg_read(UC_MIPS_REG_A0)
        ret = 0
        if name == 'window_manager': ret = self.wmw
        elif name == 'navigator_window_is_exist': ret = int(self.read_cstr(a0) in self.names_())
        elif name == 'navigator_back':
            self.backs += 1
            if self.top(): self.close(self.top())
        elif name == 'window_close':
            ent = [e for e in self.stack if e[1] == a0]
            if ent: self.close(ent[0])
        else:   # the navigator opens a page: a new window on top; the harness records the queue and index
            page = self.read_cstr(a0)
            self.opened.append(page)
            super()._hook(u, address, size, _)
            self.push(page)
            return
        u.reg_write(UC_MIPS_REG_V0, ret); u.reg_write(UC_MIPS_REG_PC, u.reg_read(UC_MIPS_REG_RA))


def stack_tests(expect):
    """The stock "play from here" loop (row handler @0x52724c, loop @0x5274b4) against the window stack, with our pages."""
    play = lambda m: m.call(PSYMS['pod_open_player'], a0=m.word(pod.DATA['PDEQ_SHOWLIST'][0]), a1=0, a2=O['CLASS_ALBUM_TRACKS'], count=60000000)
    pages = ['home_page', 'm1plus_menu', 'playing_page', 'm1plus_cover', 'albuminfo_page']
    mm = StackMachine(pages)
    expect(mm.call(pod.FUNCTIONS['window_manager_get_top_window'][2], a0=mm.wmw, count=100000) == mm.top()[1],
           'the model runs demo\'s own window_manager_get_top_window: it finds the topmost visible window')
    for label in ('Now Playing',):
        m = StackMachine(pages); play(m)
        expect(m.names_() == ['home_page', 'm1plus_menu', 'playing_page'] and m.backs == 2 and m.closed.count('playing_page') == 1
               and m.opened == ['playing_page'] and m.played and len(m.played[0]) == 4,
               f'{label} with a Now Playing under the pages: the pages above it are popped, the old Now Playing closed, a new one opened over the menu ({m.names_()}, {m.backs} back)')
        expect(m.top()[0] == 'playing_page' and 'start_player' not in m.names(), f'{label}: the player is started by the new Now Playing\'s init, not here')
        m = StackMachine(['home_page', 'm1plus_menu', 'm1plus_albums', 'albuminfo_page']); play(m)
        expect(m.names_() == ['home_page', 'm1plus_menu', 'm1plus_albums', 'albuminfo_page', 'playing_page'] and m.backs == 0 and not m.closed,
               f'{label} with no Now Playing in the stack: nothing is popped, the page opens over the album page ({m.names_()})')
        m = StackMachine(pages, songer=0); play(m)
        expect(m.names_() == pages + ['playing_page'] and m.backs == 0,
               f'{label} with songerinfoflag clear: the stock handler does not pop either, the page opens over the old one ({m.names_()})')
        m = StackMachine(['playing_page', 'home_page', 'm1plus_menu', 'albuminfo_page']); play(m)
        expect(m.names_() == ['playing_page', 'home_page', 'playing_page'] and m.backs == 2,
               f'{label}: the pop stops at home_page ({m.names_()})')
    # a page with a close animation would never leave: stock's loop would spin; ours stops at POP_MAX and opens anyway
    m = StackMachine(['home_page', 'playing_page', 'slide_page', 'albuminfo_page'], anim={'slide_page'}); play(m)
    expect(m.backs == O['POP_MAX'] and m.names_()[-1] == 'playing_page' and 'slide_page' in m.names_(),
           f'a page still on screen after navigator_back (a close animation) cannot spin the loop: {m.backs} calls, then it opens ({m.names_()})')
    # none of the library or pod pages has a close animation (only the settings windows slide): every stock navigator_back above is synchronous
    import awtk_ui
    raw = os.path.join(WORK, 'rootfs', 'release/assets/default/raw/ui')
    bad = []
    for f in sorted(os.listdir(raw)):
        if f.endswith('.bin'):
            root = awtk_ui.parse(open(os.path.join(raw, f), 'rb').read())
            if any('anim' in k for k, _ in root.props): bad.append(f)
    expect(len(os.listdir(raw)) > 20 and bad == ['kb_default_t9ext.bin', 'screensaver_page.bin'],
           f'no library, Cover Flow, menu or Now Playing page has an open/close animation; only the keyboard and the lock screen (neither in the pop path) slide ({bad})')


def tone_cache_tests(expect):
    """The tone cache (patch/common.c): lookups, the least recently used entry goes first, bounds."""
    m = Machine()
    out = m.alloc(4)
    get = lambda k: (m.call(PSYMS['m1_tone_get'], a0=k, a1=out, count=100000), m.word(out))[0] and m.word(out)
    put = lambda k, t: m.call(PSYMS['m1_tone_put'], a0=k, a1=t, count=100000)
    n = O['TONE_CACHE_N']
    expect(n == 64 and get(5) == 0, 'the cache holds 64 tones; empty at start')
    for k in range(1, n + 1): put(k, 0xff000000 | k)
    expect(all(get(k) == 0xff000000 | k for k in range(1, n + 1)), 'every one of 64 keys is found')
    put(n + 1, 0xff0000aa)
    expect(not get(1) and get(2) and get(n + 1) == 0xff0000aa, 'the 65th evicts the least recently used (key 1)')
    put(n + 2, 0xff0000bb)
    expect(not get(3) and get(2) == 0xff000002, 'a looked-up entry (key 2) is younger: the next eviction takes key 3')
    put(2, 0xff0000cc)
    expect(get(2) == 0xff0000cc and get(4) == 0xff000004, 'the same key again replaces in place, evicting nothing')
    put(0, 0xff0000dd)
    expect(not get(0) and get(4), 'key 0 is never stored or found')
    expect(sum(1 for k in range(0, 200) if get(k)) == n, 'never more than 64 entries')
    expect(len(range(n)) * 12 <= 768, 'a tone entry is 12 bytes: 768 bytes of .scratch')


def cover_flow_tests(expect):
    # the artist's Cover Flow starts on its first album; the main one keeps its last album
    m = artists_machine(); m.load_image = 0; m.stock_songlist = True
    m.call(PSYMS['artists_open'], count=5000000)
    artists_tap(m, 0)
    expect(shelf_value(m) == 0,
           "the artist's Cover Flow starts on its first (leftmost) album, not the stock slide_menu's item 1")
    expect(('widget_set_text_utf8', m.widgets['label_album'], 'Bitches Brew') in m.calls
           and ('widget_set_text_utf8', m.widgets['label_artist'], 'Miles Davis') in m.calls, 'and its captions are set')
    m.tap(O['CF_CX'], count=60000000)
    expect(('navigator_to_with_context', 'albuminfo_page', O['CLASS_ARTIST_ALBUMS'], 0) in m.calls,
           "a tap on that album opens the stock album page with the artist page's class")
    # one album: the captions are there as soon as the page opens
    m = artists_machine(); m.call(PSYMS['artists_open'], count=5000000)
    artists_tap(m, 1)
    expect(('widget_set_text_utf8', m.widgets['label_album'], 'Pastel Blues') in m.calls
           and ('widget_set_text_utf8', m.widgets['label_artist'], 'Nina Simone') in m.calls and shelf_value(m) == 0,
           'an artist with one album shows its captions on open')
    for last in (0, 2):
        m = cover_machine(albums=3)
        key = fnv(fnv(O['FNV_SEED'], f'Artist {last}'), f'Album {last}') or 1
        m.fs['/mnt/mmc/.m1plus/coverflow-position'] = b'%08x\n' % key
        m.call(PSYMS['coverflow_open'], count=5000000)
        expect(shelf_value(m) == last
               and ('widget_set_text_utf8', m.widgets['label_album'], f'Album {last}') in m.calls,
               f'the main Cover Flow reopens on its last album ({last})')
    m = cover_machine(albums=1); m.call(PSYMS['coverflow_open'], count=5000000)
    expect(('widget_set_text_utf8', m.widgets['label_album'], 'Album 0') in m.calls, 'a library with one album shows its captions on open')
    tree = awtk_ui.parse(open(os.path.join(WORK, 'rootfs', 'release/assets/default/raw/ui/m1plus_cover.bin'), 'rb').read())
    expect('view_tracks' not in [x.name for x in tree.walk()], 'the Cover Flow asset has no track list view any more')



def slide_tests(expect):
    """The page slides (patch/common.c m1_slide_in / m1_back, docs/modules/boot.md "M1+ page slides"): the hint is set just in time, on our windows only, and never while a window slides."""
    slide = 'slide_left(duration=250,easing=cubic_out)'
    m = Machine()
    for f in ('m1_back', 'm1_slide_in'): m.handlers.pop(PSYMS[f])   # the real ones (the harness makes them plain for the other tests)
    m.u.mem_write(m.wm + O['WM_ANIMATOR'], bytes(4))

    def win(name):
        w = m.alloc(0x40); m.u.mem_write(w, bytes(0x40)); m.setword(w + O['WIDGET_NAME'], m.cstr(name)); return w
    page, stock = win('m1plus_songs'), win('albuminfo_page')
    m.top_main, m.calls = page, []; m.call(PSYMS['m1_back'], count=200000)
    expect(m.props.get((page, 'close_anim_hint')) == slide and m.names()[-1] == 'navigator_back', 'Back on a page of ours: the close slide is set on it, then navigator_back')
    m.children[m.wm] = [page]; m.call(PSYMS['m1_back'], count=200000)
    expect(m.props.get((page, 'close_anim_hint')) == '', 'a Back that started no slide and left the window open takes the hint away again (no later close of it slides)')
    m.children[m.wm] = []
    m.top_main, m.calls = stock, []; m.call(PSYMS['m1_back'], count=200000)
    expect((stock, 'close_anim_hint') not in m.props and 'navigator_back' in m.names(), 'Back over a stock window: no hint, a plain navigator_back')
    other = win('m1plus_queue'); m.top_main = other
    m.setword(m.wm + O['WM_ANIMATOR'], 0x1234); m.calls = []; m.call(PSYMS['m1_back'], count=200000)
    expect((other, 'close_anim_hint') not in m.props and 'navigator_back' in m.names(), 'a window already sliding: Back closes without a second animation')
    m.call(PSYMS['m1_slide_in'], a0=other, count=200000)
    expect((other, 'open_anim_hint') not in m.props, 'nor does an open slide while another runs')
    m.setword(m.wm + O['WM_ANIMATOR'], 0)
    m.call(PSYMS['m1_slide_in'], a0=other, count=200000); m.call(PSYMS['m1_slide_in'], a0=stock, count=200000); m.call(PSYMS['m1_slide_in'], a0=0, count=200000)
    expect(m.props.get((other, 'open_anim_hint')) == slide and (stock, 'open_anim_hint') not in m.props and (other, 'close_anim_hint') not in m.props,
           'an opened page of ours slides in; a stock window, a failed open (NULL) and the close hint are left alone')
    # the drop (M1_DROP): a page over the player closes downwards, by navigator_back or by window_close, under the same rules
    drop = 'bottom_to_top(duration=250,easing=cubic_out)'
    for f in ('m1_back_down', 'm1_close_down', 'm1_drop_hint'): m.handlers.pop(PSYMS[f])
    vu = win('m1plus_vu'); m.top_main, m.calls = vu, []; m.call(PSYMS['m1_back_down'], count=200000)
    expect(m.props.get((vu, 'close_anim_hint')) == drop and m.names()[-1] == 'navigator_back', 'the VU page\'s close: the drop is set on it, then navigator_back')
    sp = win('m1plus_signalpath'); m.calls = []; m.call(PSYMS['m1_close_down'], a0=sp, count=200000)
    expect(m.props.get((sp, 'close_anim_hint')) == drop and ('window_close', sp) in m.calls, 'Signal Path\'s close: the drop is set on the page it closes, then window_close')
    m.children[m.wm] = [sp]; m.call(PSYMS['m1_close_down'], a0=sp, count=200000)
    expect(m.props.get((sp, 'close_anim_hint')) == '', 'a close that started no slide and left the page open takes the hint away again')
    m.children[m.wm] = []
    np_ = win('playing_page'); m.calls = []; m.call(PSYMS['m1_drop_hint'], a0=np_, count=200000)
    tid = next((t for t, (w, _, ms) in m.wtimers.items() if w == np_ and ms == 0), None)
    expect(m.props.get((np_, 'close_anim_hint')) == drop and tid, 'Now Playing\'s grabber: the drop is set on the stock page, with a timer of its own')
    info = m.alloc(0x50); m.u.mem_write(info, bytes(0x50)); m.setword(info + O['TIMER_CTX'], np_)
    expect(m.call(m.wtimers[tid][1], a0=info, count=200000) == O['RET_REMOVE'] and m.props.get((np_, 'close_anim_hint')) == '', 'one tick later the hint is gone again (a press that closed nothing leaves none behind)')
    m.handlers.pop(PSYMS['m1_rise_in'])
    np3, rn = win('playing_page'), win('m1plus_radionp')
    for w in (np3, rn, 0): m.call(PSYMS['m1_rise_in'], a0=w, count=200000)
    expect(m.props.get((np3, 'open_anim_hint')) == drop and m.props.get((rn, 'open_anim_hint')) == drop and (np3, 'close_anim_hint') not in m.props,
           'a player page that opens rises from the bottom (stock\'s Now Playing too; the open of the drop); a failed open (NULL) is left alone')
    m.setword(m.wm + O['WM_ANIMATOR'], 0x1234); np4 = win('playing_page'); m.call(PSYMS['m1_rise_in'], a0=np4, count=200000)
    expect((np4, 'open_anim_hint') not in m.props, 'no rise while another window slides')
    m.setword(m.wm + O['WM_ANIMATOR'], 0x1234); np2 = win('playing_page'); m.call(PSYMS['m1_drop_hint'], a0=np2, count=200000)
    expect((np2, 'close_anim_hint') not in m.props, 'no drop while another window slides')
    m.setword(m.wm + O['WM_ANIMATOR'], 0)
    import mod_boot
    expect(mod_boot.ANIM == slide and f'#define M1_SLIDE "{slide}"' in open(os.path.join(ROOT, 'patch', 'offsets.inc')).read(), 'the slide is the settings windows\' one (tools/mod_boot.py ANIM)')


def card_fade_tests(expect):
    """A card fades in (patch/common.c m1_card_in): from 0, eased out over M1_FADE_IN_MS by the clock while it rises M1_RISE_PX into place, on a widget timer of its own;
    m1_card_out makes it insensitive at once, fades it out over M1_FADE_OUT_MS and hides it; no timer shows or hides it at once."""
    m = Machine(); m.clock = 1000; m.handlers.pop(PSYMS['m1_card_out'])
    card = m.alloc(0x40); m.u.mem_write(card, bytes(0x40)); m.props[(card, 'y')] = 100; m.props[(card, 'x')] = 10; m.props[(card, 'visible')] = 1
    m.call(PSYMS['m1_card_in'], a0=card, count=200000)
    tid = next((t for t, (w, _, ms) in m.wtimers.items() if w == card and ms == O['M1_FADE_MS']), None)
    expect(m.props.get((card, 'opacity')) == 0 and tid and O['M1_FADE_MS'] <= 17, 'shown clear, with a timer of its own at 60 a second')
    info = m.alloc(0x50); m.u.mem_write(info, bytes(0x50)); m.setword(info + O['TIMER_CTX'], card)
    tick = lambda: m.call(m.wtimers[tid][1], a0=info, count=200000)
    seen, ys, ret = [], [], 0
    for k in range(1, 20):
        m.clock = 1000 + 16 * k; ret = tick(); seen.append(m.props[(card, 'opacity')]); ys.append(m.props[(card, 'y')])
        if ret == O['RET_REMOVE']: break
    expect(seen[-1] == 255 and ret == O['RET_REMOVE'] and seen == sorted(seen) and seen[0] > 255 // 8 and len(seen) <= O['M1_FADE_IN_MS'] // 16 + 2,
           f'it eases to full opacity by the clock (fast first), then the timer ends ({seen})')
    expect(ys[0] > 100 and ys[0] <= 100 + O['M1_RISE_PX'] and ys[-1] == 100 and ys == sorted(ys, reverse=True), f'and rises into place ({ys})')
    # fade out: insensitive at once, hidden at the end, its opacity back to full
    m.calls = []; m.clock = 5000; m.call(PSYMS['m1_card_out'], a0=card, count=200000)
    tid = next((t for t, (w, _, ms) in m.wtimers.items() if w == card and ms == O['M1_FADE_MS']), None)
    expect(m.props.get((card, 'sensitive')) == 0 and m.props.get((card, 'visible')) == 1 and tid, 'a card that goes is insensitive at once and still shown')
    outs = []
    for k in range(1, 20):
        m.clock = 5000 + 16 * k; ret = tick(); outs.append(m.props[(card, 'opacity')])
        if ret == O['RET_REMOVE']: break
    expect(ret == O['RET_REMOVE'] and m.props.get((card, 'visible')) == 0 and outs[-1] == 255 and outs[:-1] == sorted(outs[:-1], reverse=True) and len(outs) <= O['M1_FADE_OUT_MS'] // 16 + 2,
           f'it fades out, then is hidden at full opacity ({outs})')
    # shown again while it fades out: it stays
    m.props[(card, 'visible')] = 1; m.clock = 9000; m.call(PSYMS['m1_card_out'], a0=card, count=200000)
    tid = next((t for t, (w, _, ms) in m.wtimers.items() if w == card and ms == O['M1_FADE_MS']), None)
    m.props[(card, 'sensitive')] = 1; m.clock = 9016; ret = tick()
    expect(ret == O['RET_REMOVE'] and m.props.get((card, 'visible')) == 1 and m.props[(card, 'opacity')] == 255, 'a card shown again while it fades out stays, at full opacity')
    m = Machine(); m.wtimer_fail = True; m.props[(card, 'visible')] = 1; m.handlers.pop(PSYMS['m1_card_out'])
    m.call(PSYMS['m1_card_in'], a0=card, count=200000)
    expect(m.props.get((card, 'opacity')) == 255, 'no timer: the card is shown at once, as before')
    m.call(PSYMS['m1_card_out'], a0=card, count=200000)
    expect(m.props.get((card, 'visible')) == 0, 'and hidden at once')

def soft_fade_tests(expect):
    """A piece of chrome fades (patch/common.c m1_soft): shown from clear to full over M1_SOFT_IN_MS, hidden over M1_SOFT_OUT_MS then hidden at full opacity; a call that changes
    nothing makes no timer; its state is the widget's own props; no timer: at once."""
    m = Machine(); m.clock = 1000
    w = m.alloc(0x40); m.u.mem_write(w, bytes(0x40)); m.props[(w, 'visible')] = 0
    soft = lambda on: m.call(PSYMS['m1_soft'], a0=w, a1=on, count=200000)
    soft(1)
    tid = next((t for t, (x, _, ms) in m.wtimers.items() if x == w and ms == O['M1_FADE_MS']), None)
    expect(m.props.get((w, 'visible')) == 1 and m.props.get((w, 'opacity')) == 0 and tid, 'shown clear, with a timer of its own')
    n = len(m.wtimers); m.clock = 1008; soft(1)
    expect(len(m.wtimers) == n, 'shown again while it fades in: nothing new')
    info = m.alloc(0x50); m.u.mem_write(info, bytes(0x50)); m.setword(info + O['TIMER_CTX'], w)
    def run(t0):
        seen, ret = [], 0
        for k in range(1, 30):
            m.clock = t0 + 16 * k; ret = m.call(m.wtimers[tid][1], a0=info, count=200000); seen.append(m.props[(w, 'opacity')])
            if ret == O['RET_REMOVE']: break
        return seen, ret
    seen, ret = run(1000)
    expect(ret == O['RET_REMOVE'] and seen[-1] == 255 and seen == sorted(seen) and len(seen) <= O['M1_SOFT_IN_MS'] // 16 + 2 and m.props[(w, 'visible')] == 1, f'it eases in to full, then the timer ends ({seen})')
    n = len(m.wtimers); soft(1)
    expect(len(m.wtimers) == n, 'shown when it is: no timer')
    m.clock = 5000; soft(0)
    tid = max(t for t, (x, _, ms) in m.wtimers.items() if x == w)
    m.props[(w, 'visible')] = 1   # (the harness counts a fade out as hidden from its start; the device keeps it shown until the end)
    outs, ret = run(5000)
    expect(ret == O['RET_REMOVE'] and m.props[(w, 'visible')] == 0 and outs[-1] == 255 and outs[:-1] == sorted(outs[:-1], reverse=True) and len(outs) <= O['M1_SOFT_OUT_MS'] // 16 + 2,
           f'hidden: it fades out, then is hidden at full opacity ({outs})')
    n = len(m.wtimers); soft(0)
    expect(len(m.wtimers) == n and m.props[(w, 'visible')] == 0, 'hidden when it is: nothing')
    m = Machine(); m.wtimer_fail = True; m.props[(w, 'visible')] = 0
    m.call(PSYMS['m1_soft'], a0=w, a1=1, count=200000)
    expect(m.props.get((w, 'visible')) == 1 and m.props.get((w, 'opacity')) == 255, 'no timer: shown at once')
    m.call(PSYMS['m1_soft'], a0=w, a1=0, count=200000)
    expect(m.props.get((w, 'visible')) == 0, 'and hidden at once')

def press_fade_tests(expect):
    """A pressed row that was let go fades out (patch/grid.c grid_press_fade / grid_press_a): full while pressed, then from 255 down to 0 over GRID_PRESS_MS, ease-out, on its window
    only, with a widget timer on that window repainting it; no window or no timer: no fade."""
    m = Machine(); m.handlers.pop(PSYMS['grid_press_fade'])
    win, other, sv = m.alloc(0x40), m.alloc(0x40), m.alloc(0x40)
    m.page_window, m.clock = win, 1000
    a = lambda w, press, row: m.call(PSYMS['grid_press_a'], a0=w, a1=press, a2=row, count=200000)
    expect(a(win, 3, 3) == 255 and a(win, 3, 4) == 0, 'the pressed row is full; another row has none')
    m.call(PSYMS['grid_press_fade'], a0=sv, a1=3, count=200000)
    tid = next((t for t, (w, _, ms) in m.wtimers.items() if w == win and ms == O['GRID_FADE_TICK']), None)
    seen = []
    for dt in (0, 30, 75, 120, O['GRID_PRESS_MS']):
        m.clock = 1000 + dt; seen.append(a(win, 0, 3))
    expect(tid and seen[0] >= 250 and seen[-1] == 0 and seen == sorted(seen, reverse=True), f'let go: the row fades out on a timer of its window ({seen})')
    m.clock = 1050
    expect(a(other, 0, 3) == 0 and a(win, 0, 4) == 0, 'only that row, only on that window')
    info = m.alloc(0x50); m.u.mem_write(info, bytes(0x50)); m.setword(info + O['TIMER_CTX'], win)
    expect(m.call(m.wtimers[tid][1], a0=info, count=200000) == O['RET_REPEAT'], 'the timer repaints while the fade runs')
    m.clock = 1001 + O['GRID_PRESS_MS'] + O['GRID_FADE_TICK']
    expect(m.call(m.wtimers[tid][1], a0=info, count=200000) == O['RET_REMOVE'], 'and ends after it')
    m = Machine(); m.handlers.pop(PSYMS['grid_press_fade']); m.page_window, m.clock, m.wtimer_fail = win, 1000, True
    m.call(PSYMS['grid_press_fade'], a0=sv, a1=3, count=200000)
    expect(m.call(PSYMS['grid_press_a'], a0=win, a1=0, a2=3, count=200000) == 0, 'no timer: the row goes at once, as before')
    # a row pressed fades in over GRID_PRESS_IN_MS, ease-out, on a timer of its window
    m = Machine(); m.handlers.pop(PSYMS['grid_press_in']); m.page_window, m.clock = win, 2000
    a = lambda w, press, row: m.call(PSYMS['grid_press_a'], a0=w, a1=press, a2=row, count=200000)
    m.call(PSYMS['grid_press_in'], a0=sv, a1=5, count=200000)
    tid = next((t for t, (w, _, ms) in m.wtimers.items() if w == win and ms == O['GRID_FADE_TICK']), None)
    seen = []
    for dt in (0, 20, 40, 60, O['GRID_PRESS_IN_MS']):
        m.clock = 2000 + dt; seen.append(a(win, 5, 5))
    expect(tid and seen[0] <= 10 and seen[-1] == 255 and seen == sorted(seen) and seen[1] > 255 // 4, f'pressed: the row fades in quickly, eased out ({seen})')
    expect(a(win, 6, 6) == 255 and a(other, 5, 5) == 255, 'another row or window: full at once')
    # the loaders' "moving" check (patch/grid.c grid_moving) also holds while a window slides, fades or drops: no cover decode costs it frames
    mv = Machine(); svm = mv.alloc(0x200); mv.u.mem_write(svm, bytes(0x200))
    still = mv.call(PSYMS['grid_moving'], a0=svm, count=200000)
    mv.u.mem_write(mv.wm + O['WM_ANIMATOR'], bytes(4)); mv.setword(mv.wm + O['WM_ANIMATOR'], 0x1234)
    expect(still == 0 and mv.call(PSYMS['grid_moving'], a0=svm, count=200000) == 1, 'a window sliding counts as moving (the cover loaders wait)')
    # a quick tap: let go while still fading in, the fade out starts from that fill (no flash to full)
    m.handlers.pop(PSYMS['grid_press_fade'], None)
    m.clock = 3000; m.call(PSYMS['grid_press_in'], a0=sv, a1=7, count=200000)
    m.clock = 3020; was = a(win, 7, 7)
    m.call(PSYMS['grid_press_fade'], a0=sv, a1=7, count=200000)
    out = [a(win, 0, 7)]
    m.clock = 3060; out.append(a(win, 0, 7))
    expect(0 < was < 255 and abs(was - out[0]) < 20 and out[1] < out[0], f'a quick tap fades out from where it was ({was} -> {out})')
    m = Machine(); m.handlers.pop(PSYMS['grid_press_in']); m.page_window, m.clock, m.wtimer_fail = win, 2000, True
    m.call(PSYMS['grid_press_in'], a0=sv, a1=5, count=200000)
    expect(m.call(PSYMS['grid_press_a'], a0=win, a1=5, a2=5, count=200000) == 255, 'no timer: the row is full at once')


def grid_fade_tests(expect):
    """A grid cover fades in over its placeholder (patch/grid.c grid_arrived / grid_cover_alpha): from 0 when it arrives to 255 after GRID_FADE_MS, ease-out, while a repaint timer
    runs; paint starts no timer."""
    m = Machine(); m.handlers.pop(PSYMS['grid_cover_alpha']); m.handlers.pop(PSYMS['grid_arrived'])
    g, t = m.alloc(0x400), m.alloc(0x400); m.u.mem_write(g, bytes(0x400)); m.u.mem_write(t, bytes(0x400))
    F, seen = O['GRID_FADE_MS'], []
    m.clock = 5000; expect(m.call(PSYMS['grid_cover_alpha'], a0=t, count=200000) == 255, 'a tile with no arrival time is opaque')
    m.clock = 1000; m.call(PSYMS['grid_arrived'], a0=g, a1=t, count=200000); adds = [c for c in m.calls if c[0] == 'timer_add']
    m.call(PSYMS['grid_arrived'], a0=g, a1=t, count=200000); adds += [c for c in m.calls if c[0] == 'timer_add']
    expect(len(adds) == 1 and adds[0][2] == O['GRID_FADE_TICK'] and 1001 in struct.unpack('<256I', bytes(m.u.mem_read(t, 0x400))),
           f'an arrival keeps its time (time_now_ms | 1) and starts the one repaint timer ({adds})')
    for dt in (0, F // 2, F - 1, F, F + 500):
        m.clock = 1001 + dt; m.calls = []; seen.append(m.call(PSYMS['grid_cover_alpha'], a0=t, count=200000))
        expect(not [c for c in m.calls if c[0] == 'timer_add'], 'paint starts no timer')
    left = F // 2
    expect(seen == [0, 255 - left * left * 255 // (F * F), 255 - 255 // (F * F), 255, 255], f'0 on arrival, eased, 255 from GRID_FADE_MS on ({seen})')
    m = Machine(); m.handlers.pop(PSYMS['grid_arrived']); m.timer_fail = True
    g, t = m.alloc(0x400), m.alloc(0x400); m.u.mem_write(g, bytes(0x400)); m.u.mem_write(t, bytes(0x400)); m.clock = 5000
    m.call(PSYMS['grid_arrived'], a0=g, a1=t, count=200000)
    expect(not any(struct.unpack('<256I', bytes(m.u.mem_read(t, 0x400)))), 'no timer (no repaint): no arrival time, the cover is opaque at once')
    # a page's rows after a wait: the same curve on the rows' paint, the canvas' own alpha kept
    m = Machine(); m.handlers.pop(PSYMS['grid_reveal'])
    g, cv = m.alloc(0x400), m.alloc(0x40); m.u.mem_write(g, bytes(0x400)); m.u.mem_write(cv, bytes(0x40)); m.u.mem_write(cv + O['CANVAS_ALPHA'], bytes([200]))
    m.clock = 3000; expect(m.call(PSYMS['grid_reveal_begin'], a0=cv, a1=g, count=200000) == 256 and 'canvas_set_global_alpha' not in m.names(), 'no reveal: the paint is left alone')
    m.call(PSYMS['grid_reveal'], a0=g, count=200000)
    m.clock = 3001 + F // 2; m.calls = []; saved = m.call(PSYMS['grid_reveal_begin'], a0=cv, a1=g, count=200000)
    a = 255 - left * left * 255 // (F * F)
    expect(saved == 200 and m.calls[-1] == ('canvas_set_global_alpha', cv, 200 * a // 255), f'half way: the rows at the canvas alpha times the fade ({m.calls[-1:]})')
    m.calls = []; m.call(PSYMS['grid_reveal_end'], a0=cv, a1=saved, count=200000)
    expect(m.calls == [('canvas_set_global_alpha', cv, 200)], 'then the canvas alpha is put back')
    # the fade's repaint: only the fading covers painted since the last tick (grid_t: side at +12; tile: bmp +12, art +16)
    m = Machine(); m.handlers.pop(PSYMS['grid_cover_alpha']); m.handlers.pop(PSYMS['grid_arrived'])
    g, t, cv, tm = m.alloc(0x400), m.alloc(0x400), m.alloc(0x40), m.alloc(0x40)
    for b in (g, t, cv, tm): m.u.mem_write(b, bytes(0x40 if b in (cv, tm) else 0x400))
    m.u.mem_write(g, struct.pack('<I', m.window)); m.u.mem_write(g + 12, struct.pack('<i', 40))
    m.u.mem_write(t + 12, struct.pack('<II', m.alloc(0x10), 1)); m.u.mem_write(tm + O['TIMER_CTX'], struct.pack('<I', g))
    m.u.mem_write(cv, struct.pack('<ii', 10, 20)); m.u.mem_write(cv + O['CANVAS_ALPHA'], bytes([255]))
    m.clock = 1000; m.call(PSYMS['grid_arrived'], a0=g, a1=t, count=200000)
    m.clock = 1000 + F // 2; m.u.mem_write(STACK + 16, struct.pack('<ii', 6, 0)); m.call(PSYMS['grid_blit'], a0=cv, a1=g, a2=t, a3=5, count=200000)   # (y and view_h on the stack)
    m.inval = []; m.call(PSYMS['grid_fade_tick'], a0=tm, count=200000)
    expect(m.inval == [(m.window, (15, 26, 40, 40))], f'a tick repaints only the fading cover\'s square, in the window\'s coordinates ({m.inval})')
    m.inval = []; m.call(PSYMS['grid_fade_tick'], a0=tm, count=200000)
    expect(m.inval == [], f'no paint since: nothing to repaint ({m.inval})')


def wait_line_tests(expect):
    """A source page's wait (patch/libsrc.c ls_wait_line): the spinner and "Loading…" centred as one group on the hint's row; no measure, the spinner alone."""
    m = Machine()
    st, sp = m.alloc(0x80), m.alloc(0x80); m.u.mem_write(st, bytes(0x80)); m.u.mem_write(sp, bytes(0x80)); m.setword(st + O['W_Y'], 200)
    expect(m.call(PSYMS['ls_wait_line'], a0=st, a1=sp, count=2000000) == 0 and 'widget_move' not in m.names(), 'no width: 0, nothing moved (the page keeps the spinner alone)')
    m.text_w = 70; m.calls = []
    r = m.call(PSYMS['ls_wait_line'], a0=st, a1=sp, count=2000000)
    x = (320 - (14 + 8 + 70)) // 2
    expect(r == 1 and ('widget_move', sp, x, 200 + 8) in m.calls and ('widget_move', st, x + 14 + 8 + 35 - 150, 200) in m.calls,
           f'the spinner at the group\'s left, the label shifted so its centred text follows it ({[c for c in m.calls if c[0] == "widget_move"]})')
    expect(m.call(PSYMS['ls_wait_line'], a0=0, a1=sp, count=2000000) == 0, 'no hint label: 0')


def run(ctx):
    stack_tests(ctx.expect)
    slide_tests(ctx.expect)
    card_fade_tests(ctx.expect)
    soft_fade_tests(ctx.expect)
    grid_fade_tests(ctx.expect)
    press_fade_tests(ctx.expect)
    wait_line_tests(ctx.expect)
    tone_cache_tests(ctx.expect)
    cover_flow_tests(ctx.expect)
