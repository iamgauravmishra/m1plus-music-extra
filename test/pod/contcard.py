"""The Continue card on Home (patch/contcard.c, docs/modules/contcard.md) and its list of the spoken items last started (patch/pcmodel.c pr_*, .m1plus/podcasts/recent): pc_note writes it at a spoken
track change; Home looks the item up on its timer (nothing read before the first frame, a bounded read, no folder listing), shows the card with the kind, the book or show, the time left with
the part or episode and the progress bar for the part-played item played most recently (either kind), and nothing when there is none, the switch is off or the kill switch is there; a cached
card serves the next Home at once; a tap on the card opens the book or the show, the play disc resumes the item through the pages' own play calls."""
import importlib.util, os, sys
from harness import *   # noqa: F401,F403  (test/patch.py initialises the harness before loading a module)

HERE = os.path.dirname(os.path.abspath(__file__))


def sibling(name):
    mod = sys.modules.get(f'podtest_{name}')
    if mod is None:
        spec = importlib.util.spec_from_file_location(f'podtest_{name}', os.path.join(HERE, name + '.py'))
        mod = importlib.util.module_from_spec(spec)
        sys.modules[f'podtest_{name}'] = mod
        spec.loader.exec_module(mod)
    return mod


PCP, BKM = sibling('podcasts'), sibling('bkmodel')
import pod_ui   # noqa: E402

P = pod_pages
BR, PR = BKM.ROOT_DIR, PCP.ROOT
RING, RECENT = PCP.RING, PCP.STATE + '/recent'
CONT = '/mnt/data/m1plus/home-continue'
BOOK = f'{BR}/Alpha/Part 2.mp3'
EP = f'{PR}/Alpha Show/ep1.mp3'
pc_hash = PCP.pc_hash
HEAD = 'M1PLUS-RECENT 1\n'
TRAPS = ('books_goto', 'podcasts_goto')


def recent(*items):
    """The file: (path, title, album) lines, the most recently started first."""
    return HEAD + ''.join(f'{p}\t{t}\t{a}\n' for p, t, a in items)


BOTH = recent((BOOK, 'Part 2', 'Alpha'), (EP, 'Episode One', 'Alpha Show'))


def machine(ring=None, rec=None, files=None, traps=TRAPS):
    """A card with the book Alpha (three parts, a cover) and the show Alpha Show (two episodes), the ring and the recent file as given; the Home section registered; books_goto and podcasts_goto
    trapped (recorded, not run)."""
    m = BKM.BM(); m.clock = 5000
    for i in (1, 2, 3): m.put(f'{BR}/Alpha/Part {i}.mp3')
    m.put(f'{BR}/Alpha/cover.jpg', PCP.jpeg(64, 64))
    m.images[f'file://{BR}/Alpha/cover.jpg'] = (64, 64, bytes((200, 40, 40, 255)) * 64 * 64)
    m.put(f'{PR}/Alpha Show/ep1.mp3', b'', 1000); m.put(f'{PR}/Alpha Show/ep2.mp3', b'', 2000)
    m.images['p_default'] = (16, 16, bytes((90, 90, 90, 255)) * 256)
    m.load_image = 0
    if ring is not None: m.fs[RING] = BKM.ring_file(ring)
    if rec is not None: m.fs[RECENT] = rec.encode()
    for k, v in (files or {}).items(): m.fs[k] = v
    for n in pod_ui.CN_NAMES: m.widget(n)
    m.props[(m.widgets['pod_cont'], 'visible')] = m.props[(m.widgets['pod_cont'], 'sensitive')] = 0
    m.widgets['pod_scrollview'] = m.alloc(0x100); m.u.mem_write(m.widgets['pod_scrollview'], bytes(0x100))
    for i in range(len(P.MENU.rows)): m.widget(f'pod_row{i}')
    hook, at = m._hook, {PSYMS[n]: n for n in traps}
    def trap(u, a, s, d):
        if a not in at: return hook(u, a, s, d)
        m.calls.append((at[a], m.read_cstr(u.reg_read(UC_MIPS_REG_A0))) + ((u.reg_read(UC_MIPS_REG_A1),) if at[a] == 'podcasts_goto' else ()))
        u.reg_write(UC_MIPS_REG_V0, 0); u.reg_write(UC_MIPS_REG_PC, u.reg_read(UC_MIPS_REG_RA))
    m._hook = trap
    for a, n in at.items(): m.handlers[a] = n
    m.win = m.alloc(0x80)
    return m


def start(m):
    m.calls = []
    m.call(PSYMS['contcard_start'], a0=m.win, count=40000000)
    return m


def home(ring=None, rec=None, **kw): return start(machine(ring, rec, **kw))


def tick(m): m.calls = []; return m.call(PSYMS['cn_tick'], a0=0, count=200000000)


def fg(m):
    fn, c = m.bound[(m.win, O['EVT_WINDOW_TO_FG'])]; m.calls = []
    m.call(fn, a0=c, a1=0, count=40000000)


def up(m): return all(m.props.get((m.widgets['pod_cont'], k), 1) == 1 for k in ('visible', 'sensitive'))
def hidden(m): return all(m.props.get((m.widgets['pod_cont'], k), 1) == 0 for k in ('visible', 'sensitive'))
def armed(m): return ('timer_add', PSYMS['cn_tick'], O['CN_MS']) in m.calls
def opened(m, path): return [c for c in m.calls if c[0] == 'open' and c[1] == path]


def paint(m):
    ev = m.alloc(0x40); m.u.mem_write(ev, bytes(0x40)); m.setword(ev + O['EVENT_PAINT_CANVAS'], m.alloc(0x80))
    fn, cx = m.bound[(m.widgets['pod_cn_card'], O['EVT_AFTER_PAINT'])]
    m.blits, m.texts, m.fills = [], [], []
    m.call(fn, a0=cx, a1=ev, count=40000000)
    return [t for t, _ in m.texts], list(m.blits), list(m.fills)


def fits(got, want):
    """A drawn line is the text, or the text cut with an ellipsis (the harness' font is 8 px a char)."""
    return got == want or (got.endswith('…') and want.startswith(got[:-1]))


def card_px(m):
    """The card bitmap's pixels (BHC_W x CN_H)."""
    b = next(b for b, (_, w, h) in m.bitmaps.items() if (w, h) == (O['BHC_W'], O['CN_H']))
    data, w, h = m.bitmaps[b]
    return struct.unpack(f'<{w * h}I', bytes(m.u.mem_read(data, w * h * 4)))


def ring_book_first(book=(600, 1800, 0), ep=(300, 3000, 0)):
    """The book's part 2 the most recently played, then the episode."""
    return [(pc_hash(BOOK),) + book, (pc_hash(EP),) + ep]


def ring_ep_first(book=(600, 1800, 0), ep=(300, 3000, 0)):
    return [(pc_hash(EP),) + ep, (pc_hash(BOOK),) + book]


def send(m, name, evt, x, y):
    e = m.alloc(0x40); m.u.mem_write(e, bytes(0x40)); m.setword(e + O['PE_X'], x); m.setword(e + O['PE_Y'], y)
    fn, cx = m.bound[(m.widgets[name], O[evt])]
    m.call(fn, a0=cx, a1=e, count=200000000)


def record_tests(ctx):
    """pc_note keeps the spoken items last started: a spoken track change puts its path (with the record's title and album) first and writes the file; the same item again, or music, writes nothing;
    at most PC_RECENT_MAX are kept; a card that is not there keeps the list in memory."""
    expect = ctx.expect
    m = PCP.PM()
    rec = m.record(path=EP, title='Episode One', album='Alpha Show', name='ep1.mp3'); m.play([rec], 0); m.pt = (100, 3000, 1)
    m.note(rec)
    expect(m.fs.get(RECENT) == recent((EP, 'Episode One', 'Alpha Show')).encode() and ('rename', RECENT + '.tmp', RECENT) in m.calls,
           f'a spoken track starts: its path, title and album first in the file, written atomically ({m.fs.get(RECENT)!r})')
    m.calls = []; m.pt = (101, 3000, 1); m.note(rec)
    expect(not [c for c in m.calls if c[0] == 'open' and RECENT in str(c[1])], 'the same track: nothing written again')
    music = m.record(path='/mnt/mmc/Music/a.flac'); m.play([music], 0); m.calls = []; m.note(music)
    expect(not [c for c in m.calls if c[0] == 'open' and RECENT in str(c[1])], 'music: the list is left alone')
    b = m.record(path=BOOK, title='Part 2', album='Alpha', name='Part 2.mp3'); m.play([b], 0); m.note(b)
    m.play([rec], 0); m.note(rec)
    expect(m.fs[RECENT] == recent((EP, 'Episode One', 'Alpha Show'), (BOOK, 'Part 2', 'Alpha')).encode(), f'an item started again moves first, no copy ({m.fs[RECENT]!r})')
    for i in range(10):
        r = m.record(path=f'{PR}/Show/e{i}.mp3', title=f'E{i}\tx', album='S'); m.play([r], 0); m.note(r)
    lines = m.fs[RECENT].decode().split('\n')[1:-1]
    expect(len(lines) == O['PC_RECENT_MAX'] == 8 and lines[0] == f'{PR}/Show/e9.mp3\tE9 x\tS' and lines[-1].startswith(f'{PR}/Show/e2.mp3'),
           f'at most 8, the oldest dropped; a tab in a title becomes a space ({lines[0]!r} .. {lines[-1][:40]!r})')
    m2 = PCP.PM(); m2.card_mounted = False
    r = m2.record(path=EP, title='T', album='A'); m2.play([r], 0); m2.note(r)
    expect(RECENT not in m2.fs, 'no card mounted: nothing written')
    m3 = PCP.PM(); m3.fs[RECENT] = recent((BOOK, 'Part 2', 'Alpha')).encode()
    r = m3.record(path=EP, title='T', album='A'); m3.play([r], 0); m3.note(r)
    expect(m3.fs[RECENT] == recent((EP, 'T', 'A'), (BOOK, 'Part 2', 'Alpha')).encode(), 'the file on the card is read first and kept')


def load_tests(ctx):
    expect = ctx.expect
    m = home(ring_book_first(), BOTH)
    expect(hidden(m) and armed(m) and not opened(m, RECENT) and not opened(m, RING), 'Home opens: hidden, the timer armed, nothing read before the first frame')
    expect(tick(m) == O['RET_REMOVE'] and up(m), 'the tick: the card shows')
    reads = [c for c in m.calls if c[0] == 'open']
    dirs = [c[1] for c in m.calls if c[0] == 'opendir']
    card = [c[1] for c in reads if c[1].startswith('/mnt/mmc/')]
    expect(len(opened(m, RECENT)) == 1 and len(opened(m, RING)) == 1 and len(card) == 2 and dirs == [BR, f'{BR}/Alpha'],
           f'a bounded read: the recent file and the ring once each, only the books folder and the book\'s own listed for its cover, no library scan ({card}, {dirs})')
    texts, blits, _ = paint(m)
    expect(len(texts) == 3 and fits(texts[0], 'Continue · Audiobook') and texts[1] == 'Alpha' and fits(texts[2], '20m left · Part 2'),
           f'the kind, the book, the time left and the part ({texts})')
    expect(any(b[2] == (O['CN_PAD'], O['CN_PAD'], O['CN_ART'], O['CN_ART']) for b in blits), f'the cover at CN_PAD, CN_PAD ({[b[2] for b in blits]})')
    px, w = card_px(m), O['BHC_W']
    played = O['CN_TEXT_W'] * 600 // 1800
    at = lambda x: px[O['CN_BAR_Y'] * w + O['CN_TEXT_X'] + x]
    expect(at(0) == at(played - 1) == 0xffffffff and at(played) == at(O['CN_TEXT_W'] - 1) == O['CN_TRACK_RGB'] and px[(O['CN_BAR_Y'] - 1) * w + O['CN_TEXT_X']] != 0xffffffff,
           f'the bar: a third played, white under Neutral, the rest the track ({played} px)')
    # the next Home: the cache, at once, nothing read
    m2 = start(m)
    onc = lambda m: [c[1] for c in m.calls if c[0] in ('open', 'opendir') and c[1].startswith('/mnt/mmc/')]
    expect(up(m2) and not onc(m2), f'the next Home with nothing changed: the card at once (it joins the cascade), nothing read from the card ({onc(m2)})')
    tick(m2)
    expect(onc(m2) == [BR, f'{BR}/Alpha'], f'its tick makes the cover again and reads nothing else ({onc(m2)})')
    # the podcast played more recently
    m = home(ring_ep_first(), BOTH); tick(m)
    texts, _, _ = paint(m)
    expect(up(m) and fits(texts[0], 'Continue · Podcast') and texts[1] == 'Alpha Show' and fits(texts[2], '45m left · Episode One'),
           f'the ring says the episode was played last, the list says the book was started last: the episode, the most recently played ({texts})')
    # the record's own words missing: the folder and the file name
    m = home(ring_ep_first(), recent((EP, '', ''))); tick(m)
    expect(paint(m)[0][1:] == ['Alpha Show', '45m left · ep1'], f'no title or album kept: the show folder and the file name ({paint(m)[0]})')
    # what is no card
    for what, ring, rec, files, present in (
            ('no file', ring_book_first(), None, None, ()),
            ('both finished', ring_book_first((0, 1800, 1), (0, 3000, 1)), BOTH, None, ()),
            ('nothing in the ring', [], BOTH, None, ()),
            ('the switch off', ring_book_first(), BOTH, {CONT: b'0\n'}, ()),
            ('the kill switch', ring_book_first(), BOTH, None, ('/mnt/mmc/m1plus-off',)),
            ('a damaged file', ring_book_first(), 'M1PLUS-OTHER 1\n' + BOTH, None, ())):
        m = machine(ring, rec, files=files); m.present.update(present); start(m); tick(m)
        expect(hidden(m), f'{what}: no card')
    m = home(ring_book_first(), None); tick(m)
    expect(not opened(m, RING), 'no recent file: the ring is not even loaded')
    m = home(ring_book_first((0, 1800, 1)), BOTH); tick(m)
    expect(up(m) and fits(paint(m)[0][0], 'Continue · Podcast'), 'the book part finished: the episode in progress instead')
    m = machine(ring_book_first(), BOTH); del m.fs[BOOK]; start(m); tick(m)
    expect(up(m) and fits(paint(m)[0][0], 'Continue · Podcast'), 'the book part gone from the card: the episode instead')
    m = home(ring_book_first(), BOTH, files={CONT: b'0\n'})
    expect(hidden(m) and not armed(m), 'the switch off: no timer, nothing read')
    # back in front: a place moved, looked up again
    m = home(ring_book_first(), BOTH); tick(m)
    m.call(PSYMS['pc_mark'], a0=pc_hash(BOOK), a1=1, count=30000000)
    fg(m)
    expect(up(m) and armed(m), 'back in front after the book part was marked played: the cached card stays, the timer looks again')
    tick(m)
    expect(up(m) and fits(paint(m)[0][0], 'Continue · Podcast'), 'and the episode replaces it')
    m.call(PSYMS['pc_mark'], a0=pc_hash(EP), a1=1, count=30000000); fg(m); tick(m)
    expect(hidden(m), 'nothing left in progress: the card goes')


def touch_tests(ctx):
    expect = ctx.expect
    cy = O['CN_H'] // 2
    m = home(ring_book_first(), BOTH); tick(m)
    m.calls = []; send(m, 'pod_cn_card', 'EVT_POINTER_DOWN', 100, cy); send(m, 'pod_cn_card', 'EVT_POINTER_UP', 101, cy)
    expect(('books_goto', BOOK) in m.calls, f'a tap on the card: the book\'s page ({[c for c in m.calls if c[0] in TRAPS]})')
    m.calls = []; send(m, 'pod_cn_card', 'EVT_POINTER_DOWN', 100, cy); send(m, 'pod_cn_card', 'EVT_POINTER_UP', 100, cy + 60)
    expect(not [c for c in m.calls if c[0] in TRAPS], 'a drag (the list\'s scroll) opens nothing')
    m = home(ring_ep_first(), BOTH); tick(m)
    m.calls = []; send(m, 'pod_cn_card', 'EVT_POINTER_DOWN', 100, cy); send(m, 'pod_cn_card', 'EVT_POINTER_UP', 100, cy)
    expect(('podcasts_goto', EP, 0) in m.calls, 'a tap on the card of an episode: its show\'s page')
    # the play disc: the pages' own play calls, from the saved place
    m = home(ring_book_first(), BOTH); tick(m)
    m.calls = []; fn, cx = m.bound[(m.widgets['pod_cn_play'], O['EVT_CLICK'])]; m.call(fn, a0=cx, a1=0, count=400000000)
    q, idx = m.played
    paths = [m.read_cstr(m.word(r + O['REC_PATH'])) for r in q]
    expect([c for c in m.calls if c[0] == 'navigator_to_with_context'][0][1:3] == ('playing_page', 0) and idx == 0 and paths == [BOOK, f'{BR}/Alpha/Part 3.mp3']
           and m.state(pc_hash(BOOK)) == (1, 600, 1800),
           f'the disc of a book part: books_play_path, the part and the rest of its book, its place kept for pc_note\'s jump ({paths}, {m.state(pc_hash(BOOK))})')
    m = home(ring_ep_first(), BOTH); tick(m)
    m.calls = []; fn, cx = m.bound[(m.widgets['pod_cn_play'], O['EVT_CLICK'])]; m.call(fn, a0=cx, a1=0, count=400000000)
    q, idx = m.played
    expect(m.read_cstr(m.word(q[idx] + O['REC_PATH'])) == EP and m.state(pc_hash(EP)) == (1, 300, 3000),
           'the disc of an episode: podcasts_play_path, the show\'s episodes with this one to start, its place kept')
    m = home(ring_book_first(), BOTH); tick(m); del m.fs[BOOK]
    m.calls = []; m.played = None; fn, cx = m.bound[(m.widgets['pod_cn_play'], O['EVT_CLICK'])]; m.call(fn, a0=cx, a1=0, count=400000000)
    expect(m.played is None and "Can't play" in toasts(m), f'the file gone since: nothing plays, a toast ({toasts(m)})')


def grow_tests(ctx):
    """The tap with the grow (patch/cardgrow.c): the drawn cover's square grows in the cover's tone, the book's or the show's page opens at its end; a card mostly out of the window opens at once."""
    expect = ctx.expect
    cy = O['CN_H'] // 2
    m = home(ring_book_first(), BOTH); tick(m); tick(m)
    card = m.widgets['pod_cn_card']
    win, wm = m.alloc(0x80), m.alloc(0x80)   # a Home window under the window manager: the grow's source
    m.u.mem_write(win, bytes(0x80)); m.u.mem_write(wm, bytes(0x80))
    for off, v in ((8, 320), (0xc, 480), (0x44, wm)): m.setword(win + off, v)
    for off, v in ((0, 10), (4, 100), (8, 300), (0xc, O['CN_H']), (0x44, win)): m.setword(card + off, v)
    grows = lambda: [v for v in m.wtimers.values() if v[1] == PSYMS['cg_on_tick']]
    m.grow, m.clock = True, 100000
    m.calls = []; send(m, 'pod_cn_card', 'EVT_POINTER_DOWN', 100, cy); send(m, 'pod_cn_card', 'EVT_POINTER_UP', 101, cy)
    expect(len(grows()) == 1 and not [c for c in m.calls if c[0] in TRAPS], f'a tap: the cover grows first, the page not open yet ({grows()})')
    m.calls = []
    m.run_wtimers(O['CG_OPEN_MS'] + 3 * O['M1_FADE_MS'], PSYMS['cg_on_tick'])
    expect(('books_goto', BOOK) in m.calls and not grows(), f'at its end the book\'s page ({[c for c in m.calls if c[0] in TRAPS]})')
    m.setword(card + 4, 480 - 10)   # the card scrolled almost out of the window: the slide
    m.calls = []; send(m, 'pod_cn_card', 'EVT_POINTER_DOWN', 100, cy); send(m, 'pod_cn_card', 'EVT_POINTER_UP', 101, cy)
    expect(not grows() and ('books_goto', BOOK) in m.calls, 'the card out of the window: the page at once')


SECTIONS = [record_tests, load_tests, touch_tests, grow_tests]
