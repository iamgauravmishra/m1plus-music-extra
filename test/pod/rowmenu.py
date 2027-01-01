"""The track rows' "..." menu (patch/rowmenu.c, patch/songs.c, patch/albumpage.c, docs/modules/rowmenu.md): the asset (the scrim and the five-row glass card, last in both pages), the
grey "..." painted at the right end of the rows (the rail's side of the Songs page, the text width it takes), the taps (a tap on it opens the menu; a drag, a press that leaves it, a row
tap elsewhere, select mode and a page without the widgets do not), the bottom sheet (the asset's place for every row, every language fits, closed by the scrim), the three rows
(Play Next / Play After through upnext_add with a one-row deque holding the tapped row, Add to Playlist through the page's one-row selection and picker) and the toast of every status.
The compiled payload runs under Unicorn; upnext_add and picker_open are trapped (their own tests are test/pod/upnext.py and test/pod/picker.py)."""
import io, os, struct
from harness import *   # noqa: F401,F403  (test/patch.py initialises the harness before loading a module)

HERE = os.path.dirname(os.path.abspath(__file__))


SG, AB = sibling('songs'), sibling('albumpage')

ROW, MORE_W, DOTS = O['LIST_ROW_H'], O['RM_MORE_W'], O['RM_DOTS_PX']
RIGHT, RIGHT_RAIL, INK_X, INK_GAP, LONG_MS = O['RM_MORE_RIGHT'], O['RM_MORE_RIGHT_RAIL'], O['RM_INK_X'], O['RM_INK_GAP'], O['RM_LONG_MS']
PLROW = O['PM_ROW_H']
CARD_H = 6 * PLROW
ASSET_ROWS = O['RM_ROWS']                              # the asset's seven rows (Remove from Playlist last), 350 px from window y 100; the payload sizes the card to the rows a row has
ASSET_H = ASSET_ROWS * PLROW
CARD_Y = 450 - CARD_H                                   # the sheet sits on the window's foot (window y 150..450; a row without Pin Song: five rows, 200..450)
LABEL_W = 320 - pod_ui.RM_TEXT_X - pod_ui.RM_TEXT_R    # 250: Now Playing's More sheet's label box (48..298)
PLACED = [(0, 150), (320, 300)]   # the card at the foot, six rows high (what rm_layout does for a song of the card)
TRACK6 = {'rm_item5': 0, 'rm_item2': 50, 'rm_item3': 100, 'rm_item4': 150, 'rm_hair0': 200, 'rm_item0': 200, 'rm_item1': 250}   # a song of the card: Pin Song, Add to Playlist, Favorite, Get Info | Play Next, Play After
EN = ('Play Next', 'Play After', 'Add to Playlist', 'Favorite', 'Get Info', 'Pin Song', 'Remove from Playlist')
WIDGETS = ('rm_scrim', 'rm_card', 'rm_item0', 'rm_item1', 'rm_item2', 'rm_item3', 'rm_item4', 'rm_item5', 'rm_item6', 'rm_label0', 'rm_label1', 'rm_label2', 'rm_label3', 'rm_label4', 'rm_label5', 'rm_label6', 'rm_icon0', 'rm_icon1', 'rm_icon2', 'rm_icon3', 'rm_icon4', 'rm_icon5', 'rm_icon6', 'rm_hair0', 'rm_hair1')
SEL_VEC = pod.DATA['SEL_VEC'][0]
UI_SONGS = os.path.join(WORK, 'rootfs', 'release/assets/default/raw/ui/m1plus_songs.bin') if WORK else None
UI_ALBUM = os.path.join(WORK, 'rootfs', 'release/assets/default/raw/ui/m1plus_album.bin') if WORK else None
ADDED, STARTED, EMPTY, STREAM, FOLDER, PODCAST, MISSING, FULL, MEMORY, DLNA = 1, 2, -1, -2, -3, -4, -5, -6, -7, -8
TOASTS = {STREAM: 'Not available while streaming', FOLDER: 'Not available for folder playback', PODCAST: 'Not available for podcasts', MISSING: 'Storage unavailable', FULL: 'Queue is full',
          MEMORY: 'Not enough memory', DLNA: 'Not available while DLNA is on', EMPTY: 'Adding Failed'}


class Trap:
    """upnext_add (the rows deque as it is at the call, `after`, the status the test wants) and picker_open (class, count, the marks) answered by the test; each recorded in calls and
    in up_calls / pk_calls."""
    up_ret, pk_ret = ADDED, -1

    def trap_setup(self):
        self.up_calls, self.pk_calls, self.si_calls = [], [], []
        self.handlers[PSYMS['songinfo_open']] = 'songinfo_open'
        self.up_ret, self.pk_ret = ADDED, -1
        self.handlers[PSYMS['upnext_add']] = 'upnext_add'
        self.handlers[PSYMS['picker_open']] = 'picker_open'
        self.strings['msg_addfailed'] = 'Adding Failed'

    def _hook(self, u, address, size, _):
        name = self.handlers.get(address)
        if name not in ('upnext_add', 'picker_open', 'songinfo_open'): return super()._hook(u, address, size, _)
        a0, a1, a2 = (u.reg_read(r) for r in (UC_MIPS_REG_A0, UC_MIPS_REG_A1, UC_MIPS_REG_A2))
        if name == 'songinfo_open':
            self.si_calls.append(a0); self.calls.append(('songinfo_open', a0)); ret = 0
        elif name == 'upnext_add':
            rows = list(self.deques.get(a0, []))
            self.up_calls.append((rows, a1)); self.calls.append(('upnext_add', a1, len(rows))); ret = self.up_ret
        else:
            self.pk_calls.append((a0, a1, bytes(self.u.mem_read(a2, (a1 + 7) // 8)))); self.calls.append(('picker_open', a0, a1)); ret = self.pk_ret
        u.reg_write(UC_MIPS_REG_V0, ret & 0xffffffff); u.reg_write(UC_MIPS_REG_PC, u.reg_read(UC_MIPS_REG_RA))


def dots_pixels():
    """The asset's rm_dots as the harness' decoder gives it: opaque pixels, the red channel the coverage (cc_decode flattens the image over black)."""
    return b''.join(struct.pack('<4B', 255, 255, 255, c) for y in range(DOTS) for x in range(DOTS) for c in [(x * 11 + y * 7) % 250 + 3])


def with_menu(m, cls, texts=EN, head=False):
    """The machine gets the asset's widgets of the menu and the "..." image; cls is Trap's class on top of the machine's own. head: the track sheet's head too (rm_head and its labels)."""
    m.__class__ = type('RM' + type(m).__name__, (Trap, type(m)), {})
    m.trap_setup()
    for n in WIDGETS + (('rm_head', 'rm_htitle', 'rm_hsub') if head else ()): Machine.widget(m, n)
    m.images['rm_dots'] = (DOTS, DOTS, dots_pixels())
    for i, t in enumerate(texts): m.wtext[m.widgets[f'rm_label{i}']] = t.encode('utf-8').decode('latin-1')
    return m


# ---- the Songs page
LETTERS = ['Alpha', 'Bravo', 'Charlie', 'Delta', 'Echo', 'Foxtrot', 'Golf', 'Hotel', 'India', 'Juliet']


def songs(menu=True, plain=False, titles=LETTERS, head=False):
    """The Songs page (the library in title order: sections, the A-Z rail) or, plain, the Favourites list (no sections, no rail), with the menu's widgets."""
    m = SG.list_machine(titles, O['CLASS_FAV']) if plain else SG.songs_machine(titles)
    m.images['drop_grabber'] = (O['VD_GRAB_W'], O['VD_GRAB_H'], b'\xff' * (4 * O['VD_GRAB_W'] * O['VD_GRAB_H']))   # (Control Center's grabber, as the built tree has it)
    if menu: with_menu(m, 0, head=head)
    if plain: m.call(PSYMS['songs_open_list'], a0=O['HOME_FAV'], count=900000000)
    else: SG.open_page(m)
    SG.settle(m)
    m.calls = []
    return m


def lay_of(m, plain, n=len(LETTERS)):
    return SG.Layout(SG.letters_of(LETTERS[:n]) if not plain else ['A'] * n, sections=not plain)


def dot_blits(blits): return [b for b in blits if b[2][2:] == (DOTS, DOTS) and b[1] == (0, b[1][1], DOTS, b[1][3])]
def titles_of(texts, names=LETTERS): return {t: r for t, r in texts if t in names}
def toasts_in(calls): return [c[1] for c in calls if c[0] == 'toast']


def where(m, moved):
    """The y each widget but the card was moved to (by name), and the card's own moves."""
    names = {v: k for k, v in m.widgets.items()}
    card = m.widgets['rm_card']
    return {names[c[1]]: c[3] for c in moved if c[0] == 'widget_move' and c[1] != card}, [c[2:] for c in moved if c[1] == card]


def card_of(m):
    """The menu's widgets the payload moved or resized (none: the asset places the sheet), and whether the card is shown."""
    ours = {m.widgets[n] for n in m.widgets if n.startswith('rm_')}
    return [c for c in m.calls if c[0] in ('widget_move', 'widget_resize') and c[1] in ours], vis(m, 'rm_card')


def asset_tests(ctx):
    """1. The asset of both pages: the scrim and the card last, the card a bottom sheet in Now Playing's More sheet's glass, the three rows (24 px glyph at x 14, label from x 48, a hairline
    above every row but the first), hidden and insensitive; the images; white labels keep 7:1 on the glass and the grey "..." 3:1 on black; the Developer test rows are gone."""
    expect = ctx.expect
    import mod_icons
    for ui_path, name in ((UI_SONGS, 'Songs'), (UI_ALBUM, 'album')):
        tree = awtk_ui.parse(open(ui_path, 'rb').read())
        kids = [c.name for c in tree.children]
        scrim, card = tree.find('rm_scrim'), tree.find('rm_card')
        items = [tree.find(f'rm_item{i}') for i in range(ASSET_ROWS)]
        labels = [tree.find(f'rm_label{i}') for i in range(ASSET_ROWS)]
        icons = [tree.find(f'rm_icon{i}') for i in range(ASSET_ROWS)]
        expect(kids[-2:] == ['rm_scrim', 'rm_card'] and tree.children[-2] is scrim and tree.children[-1] is card, f'{name}: the menu\'s scrim and card are the window\'s last children (above the list, the bars and the navbar)')
        expect(scrim.type == 'button' and (scrim.x, scrim.y, scrim.w, scrim.h) == (0, 0, 320, 450) and all(scrim.get(f'style:{st}:bg_color') == pod_ui.PL_DIM == '#00000082' for st in pod_ui.STATES),
               f'{name}: the scrim is the full window\'s #00000082 dim, a button (a tap closes the menu)')
        expect((card.x, card.y, card.w, card.h) == (0, 450 - ASSET_H, 320, ASSET_H) == (0, 100, 320, 350)
               and all(card.get(f'style:{st}:bg_image') == 'pc_sheet7' and card.get(f'style:{st}:bg_image_draw_type') == 'default' and card.get(f'style:{st}:bg_color') == '#00000000'
                       and card.get(f'style:{st}:round_radius') is None for st in pod_ui.STATES),
               f'{name}: the card is a 320 x 350 bottom sheet (seven 50 px rows: the payload makes it as high as the rows a row has) on the window\'s foot, the glass drawn 1:1 over no fill')
        expect(all(w.get('visible') == 'false' and w.get('sensitive') == 'false' for w in (scrim, card)), f'{name}: the scrim and the card start hidden and insensitive')
        expect([(i.type, i.x, i.y, i.h, i.w) for i in items] == [('button', 0, k * PLROW, PLROW, 320) for k in range(ASSET_ROWS)]
               and all(i.get(f'style:{st}:bg_color') == ('#FFFFFD10' if st == 'pressed' else '#00000000') and i.get(f'style:{st}:text_color') == '#FFFFFF' for i in items for st in pod_ui.STATES)
               and all(i.get(f'style:{st}:border') == 'none' and i.get(f'style:{st}:border_width') == '0' for i in items for st in pod_ui.STATES)
               and [c.name for c in card.children][-3:] == ['rm_hair0', 'rm_hair1', 'rm_head'] and len(card.children) == ASSET_ROWS + 3
               and all((h.type, h.x, h.y, h.w, h.h) == ('view', 0, 0, 320, 1) and h.get('visible') == 'false' and h.get('sensitive') == 'false'
                       and all(h.get(f'style:{st}:bg_color') == '#FFFFFF22' for st in pod_ui.STATES) for h in (tree.find('rm_hair0'), tree.find('rm_hair1'))),
               f'{name}: seven transparent full-width 50 px rows without a border, pressed 6 % white; two hidden insensitive 320 x 1 hairlines (13 % white), then the head, last in the card, placed by the payload')
        head = tree.find('rm_head'); hl = [c for c in head.children]
        expect((head.type, head.x, head.y, head.w, head.h) == ('view', 0, 0, 320, PLROW) and head.get('visible') == 'false' and head.get('sensitive') == 'false'
               and all(head.get(f'style:{st}:border') == 'bottom' and head.get(f'style:{st}:border_color') == '#FFFFFF22' for st in pod_ui.STATES)
               and [(c.name, c.type, c.x, c.y, c.get('style:normal:font_size')) for c in hl] == [('rm_htitle', 'hscroll_label', O['RM_HEAD_TX'], O['RM_HEAD_TITLE_Y'], '17'),
                                                                                                ('rm_hsub', 'hscroll_label', O['RM_HEAD_TX'], O['RM_HEAD_SUB_Y'], '15')]
               and all(c.get('sensitive') == 'false' and c.get('ellipses') == 'true' for c in hl),
               f'{name}: the head, one row high, hidden and insensitive, a hairline under it, the 17 px title and 15 px artist from x {O["RM_HEAD_TX"]} (the card paints the cover)')
        expect([ic.get('image') for ic in icons] == ['rm_ic_next', 'rm_ic_after', 'rm_ic_add', 'rm_ic_fav', 'rm_ic_info', 'rm_ic_pin', 'pod_ic_remove_red'] == [n for n, _ in mod_icons.RM_MENU_ICONS + (mod_icons.RM_REMOVE,)] and mod_icons.RM_FAV_ON == ('rm_ic_unfav', 'star')
               and mod_icons.RM_REMOVE == ('pod_ic_remove_red', 'list-x')
               and [g for _, g in mod_icons.RM_MENU_ICONS] == ['list-start', 'list-end', 'list-plus', 'star', 'info', 'pin']
               and all((ic.x, ic.y, ic.w, ic.h) == (14, 13, 24, 24) and ic.get('sensitive') == 'false' for ic in icons),
               f'{name}: Lucide list-start, list-end, list-plus, star, info, pin and list-x, 24 px at x 14 (the More sheet\'s own rows, pod_tape_icon)')
        expect(all(lb.x == 48 and lb.w == LABEL_W == 250 and lb.get('sensitive') == 'false' and lb.get('style:normal:font_size') == '18'
                   and lb.get('style:normal:text_color') == ('#FF6B6B' if k == 6 else '#FFFFFF') for k, lb in enumerate(labels)) and [pod_i18n.shown_english(lb) for lb in labels] == list(EN),
               f'{name}: the labels start at x 48, 18 px white: Play Next, Play After, Add to Playlist, Favorite, Get Info, Pin Song, and Remove from Playlist in red #FF6B6B')
    # the images: the glass is the generator's, five rows high; the glyphs and the dots are in the tree
    xx = os.path.join(WORK, 'rootfs', 'release/assets/default/raw/images/xx')
    w, h, r = mod_icons.GLASS_ROWMENU
    raw_ = open(os.path.join(xx, 'pc_sheet7.png'), 'rb').read()
    gen = mod_icons.glass_image(w, h, r, fill=mod_icons.GLASS_SHEET_FILL, top_only=True)
    expect(raw_ == open(os.path.join(mod_icons.PNG, 'pc_sheet7.png'), 'rb').read() and same_pixels(raw_, gen) and (w, h, r) == (320, ASSET_H, 18) and r == mod_icons.GLASS_SHEET[2],
           'pc_sheet7.png is the generator\'s: 320 x 350 (the asset\'s sheet height), Now Playing\'s sheet: 18 px top corners only, the sheet\'s fill')
    expect(all(open(os.path.join(xx, n + '.png'), 'rb').read() == open(os.path.join(mod_icons.PNG, n + '.png'), 'rb').read() for n, _ in mod_icons.RM_MENU_ICONS + (mod_icons.RM_FAV_ON, mod_icons.RM_DOTS)),
           'the six glyphs, the filled star and rm_dots are the committed PNGs')
    expect(mod_icons.RM_DOTS == ('rm_dots', 'ellipsis') and mod_icons.RM_DOTS_PX == DOTS == 24 and O['RM_DOTS_RGB'] == 0x8c8c8c,
           'the "..." is the Lucide ellipsis at 24 px in #8C8C8C')
    from PIL import Image
    g = Image.open(io.BytesIO(raw_)).convert('RGBA')
    press, worst = 0x10 / 255, 99
    for level in (0, 125):   # over black, and over white under the 130/255 dim
        for pressed in (False, True):
            for k in range(ASSET_ROWS):
                for y in range(k * PLROW + (PLROW - 22) // 2, k * PLROW + (PLROW + 22) // 2):
                    p = g.getpixel((w // 2, y)); al = p[3] / 255
                    c = [al * p[i] + (1 - al) * level for i in range(3)]
                    if pressed: c = [press * 255 + (1 - press) * v for v in c]
                    worst = min(worst, contrast((255, 255, 255), c))
    expect(worst >= 7, f'white labels on the glass: worst {worst:.1f}:1 over black and over white under the dim, at rest and pressed (floor 7:1)')
    grey = contrast((0x8c, 0x8c, 0x8c), (0, 0, 0))
    expect(grey >= 3, f'the grey "..." on the black page: {grey:.1f}:1 (floor 3:1), no accent colour')
    # the two temporary Developer rows (Settings > Developer > Test: Play Next / Play After) and their log are gone
    expect(not hasattr(pod_pages, 'ACT_UPNEXT_NEXT') and not hasattr(pod_pages, 'ACT_UPNEXT_AFTER') and 'upnext_test' not in PSYMS
           and not any(r.label.startswith('Test:') for r in pod_pages.HOMESET_PAGE.rows + pod_pages.DEVELOPER_PAGE.rows if hasattr(r, 'label'))
           and not any(k.startswith('Test: Play') or k == 'Up Next Test' for k in pod_i18n.TEXT) and 'ACT_UPNEXT_NEXT' not in O,
           'the Developer test rows, their action ids, their text and upnext_test are gone')
    src = '\n'.join(open(os.path.join(ROOT, 'patch', f), encoding='utf-8').read() for f in os.listdir(os.path.join(ROOT, 'patch')) if f.endswith(('.c', '.h', '.inc')))
    expect('queue-probe' not in src and 'upnext_test' not in src, 'no source mentions the probe log or the test entry')
    # every text of the menu exists in the 13 languages (the build adds them to the tables; the i18n tests check the rest)
    keys = list(EN) + ['Undo Favorite', 'Added to Favorites', 'Removed from Favorites', 'Playing Next', 'Added to Queue'] + [TOASTS[k] for k in (STREAM, FOLDER, PODCAST, MISSING, FULL, MEMORY, DLNA)]
    expect(all(k in pod_i18n.TEXT and set(pod_i18n.TEXT[k]) == set(pod_i18n.LOCALES) for k in keys) and 'msg_addfailed' in pod_i18n.STOCK, 'the menu\'s labels, confirmations and refusals have a translation in all 13 languages')


def paint_tests(ctx):
    """2. The "..." on the rows: where it is painted (the Songs page with and without the rail, the album page), the text width it takes, none in select mode, with a page
    without the widgets."""
    expect = ctx.expect
    tx = O['LIST_TEXT_X']
    for plain, right, what in ((False, RIGHT_RAIL, 'beside the A-Z rail'), (True, RIGHT, 'at the right edge (no rail)')):
        dx = right - DOTS if not plain else right - MORE_W + (MORE_W - DOTS) // 2   # flush right beside the rail, centred in the zone otherwise
        m = songs(plain=plain)
        lay = lay_of(m, plain)
        blits, texts, styles, fills = SG.paint(m)
        dots = dot_blits(blits)
        zone = right - MORE_W
        shown = sorted(b[2][1] for b in dots)
        want = sorted(lay.row_y(i) + (ROW - 1 - DOTS) // 2 for i in range(len(LETTERS)) if lay.row_y(i) + ROW <= SG.VIEW_H)
        expect(shown == want and all(b[2][0] == dx for b in dots) and all(b[0] == dots[0][0] for b in dots) and len(want) >= 3,
               f'{what}: every row in view has its "..." at x {dx} (a {MORE_W} px zone ending at {right}; {"flush with its right edge" if not plain else "centred"}), centred above the hairline ({shown} vs {want})')
        t = titles_of(texts)
        room = dx + INK_X - INK_GAP - tx   # the text ends INK_GAP before the glyph's ink
        expect(t and all(r[2] == room for r in t.values()) and room == (195 if plain else 179) and INK_X == 3 and INK_GAP == 10,
               f'{what}: the titles are {room} px wide ({sorted({r[2] for r in t.values()})}), cut {INK_GAP} px before the "..."\'s ink')
        dst = dots[0][2]
        expect(dst[0] == dx and dst[0] >= zone and dst[0] + DOTS <= right and dst[0] + INK_X - (tx + room) == INK_GAP, f'{what}: the text ends {INK_GAP} px before the dots\' ink, the dots are inside the zone')
        # the bitmap: the image's coverage as the alpha, #8C8C8C
        data, bw, bh = m.bitmaps[dots[0][0]]
        px = struct.unpack(f'<{DOTS * DOTS}I', bytes(m.u.mem_read(data, DOTS * DOTS * 4)))
        cov = [c for y in range(DOTS) for x in range(DOTS) for c in [(x * 11 + y * 7) % 250 + 3]]
        expect((bw, bh) == (DOTS, DOTS) and all(p == c << 24 | 0x8c8c8c for p, c in zip(px, cov)), 'the "..." bitmap: #8C8C8C with the image\'s coverage as its alpha')
        # select mode: no "...", the text back to x 296
        SG.pick(m, 'select')
        blits, texts, styles, fills = SG.paint(m)
        t = titles_of(texts)
        expect(not dot_blits(blits) and t and all(r[2] == (O["LIST_HAIR_END"] if plain else SG.TEXT_END) - tx - O["SG_SEL_COL"] for r in t.values()), f'select mode: no "..." and the text ends at the hairline end (284 with the rail) ({sorted({r[2] for r in t.values()})})')
        SG.click(m, 'btn_return')
        blits, texts, styles, fills = SG.paint(m)
        t = titles_of(texts)
        expect(dot_blits(blits) and all(r[2] == room for r in t.values()), f'{what}: leaving select mode brings the "..." and the narrower text back')
    # the order of the library changes the rail: a sort that has no sections takes the "..." to the edge and the text wider
    m = songs()
    m.call(PSYMS['sg_on_item'], a0=1, a1=0, count=900000000)
    blits, texts, styles, fills = SG.settle(m)
    t = titles_of(texts)
    expect(dot_blits(blits) and all(b[2][0] == RIGHT - MORE_W + (MORE_W - DOTS) // 2 for b in dot_blits(blits)) and all(r[2] == 195 for r in t.values()),
           f'another sort order (a plain list, no rail): the "..." at the right edge, titles 195 px ({sorted({r[2] for r in t.values()})})')
    # missing widgets: no "...", the old widths, and a tap there plays
    for what, kw in (('the asset has no menu', dict(menu=False)),):
        m = songs(**kw)
        lay = lay_of(m, False)
        blits, texts, styles, fills = SG.paint(m)
        t = titles_of(texts)
        expect(not dot_blits(blits) and t and all(r[2] == SG.TEXT_END - tx for r in t.values()), f'{what}: no "...", the text ends at the hairline\'s end (284 with the rail)')
        calls = SG.tap(m, 252, lay.row_y(2) + 30)
        expect(any(c[0] == 'navigator_to_with_context' and c[1] == 'playing_page' for c in calls) and vis(m, 'vs_card') == (0, 0), f'{what}: a tap where the "..." would be plays the song')
    # the album page
    for kw, what in ((dict(), 'the album page'),):
        m = AB.album_machine()
        with_menu(m, 0)
        r, calls = AB.open_album(m)
        AB.scroll_to(m, 300)
        blits, texts, fills = AB.paint(m)
        ty = {t: rect for (t, rect), st in texts if st == 'label_row_title'}
        names = [t for t in ty if t in AB.NAMES]
        nr = len(names)
        dots = dot_blits(blits)
        ys = sorted(b[2][1] for b in dots)
        want = [AB.row_y(i) - 300 + (O['AB_ROW_H'] - 1 - DOTS) // 2 for i in range(8)]
        expect(nr == 8 and ys == want and all(b[2][0] == RIGHT - MORE_W + (MORE_W - DOTS) // 2 for b in dots),
               f'{what}: a "..." at x {RIGHT - MORE_W + (MORE_W - DOTS) // 2} on every track ({ys})')
        expect(all(ty[t][2] == 269 - (12 + O['ROW_NUM_W'] + O['AB_NUM_GAP']) for t in names), f'{what}: the titles end {INK_GAP} px before the dots\' ink (x 269): {sorted({ty[t][2] for t in names})}')
        AB.enter_select(m)
        blits, texts, fills = AB.paint(m)
        ty = {t: rect for (t, rect), st in texts if st == 'label_row_title' and t in AB.NAMES}
        expect(not dot_blits(blits) and ty and all(rect[2] == 298 - (12 + O['ROW_NUM_W'] + O['AB_NUM_GAP'] + O['SG_SEL_COL']) for rect in ty.values()), 'album select mode: no "...", the titles end at 298')


def touch_tests(ctx):
    """3. Taps: the "..." opens the menu on the right row; a tap elsewhere in the row plays; a drag, a press that leaves the zone or that moves, and select mode do not open it."""
    expect = ctx.expect
    for plain, zx, other, what in ((False, 252, 120, 'Songs (rail)'), (True, 288, 120, 'a list (no rail)')):
        m = songs(plain=plain)
        lay = lay_of(m, plain)
        i = 2
        y = lay.row_y(i) + 30
        calls = SG.tap(m, zx, y)
        mv, shown = card_of(m)
        expect(shown == (1, 1) and vis(m, 'rm_scrim') == (1, 1) and mv is not None and not any(c[0] == 'navigator_to_with_context' and c[1] == 'playing_page' for c in calls)
               and not any(c[0] == 'loadSongList' for c in calls), f'{what}: a tap on the "..." opens the menu (scrim and card shown) and plays nothing ({mv})')
        SG.click(m, 'rm_scrim')
        expect(vis(m, 'rm_card') == (0, 0) and vis(m, 'rm_scrim') == (0, 0), f'{what}: the scrim closes the menu')
        calls = SG.tap(m, other, y)
        expect(any(c[0] == 'navigator_to_with_context' and c[1] == 'playing_page' for c in calls) and vis(m, 'rm_card') == (0, 0), f'{what}: a tap elsewhere on the row still plays the song')
        z0 = (RIGHT_RAIL if not plain else RIGHT) - MORE_W
        calls = SG.tap(m, z0 - 1, y)
        expect(any(c[0] == 'navigator_to_with_context' and c[1] == 'playing_page' for c in calls) and vis(m, 'rm_card') == (0, 0), f'{what}: one pixel left of the zone (x {z0 - 1}) plays')
        calls = SG.tap(m, z0, y)
        expect(vis(m, 'rm_card') == (1, 1), f'{what}: the zone\'s first pixel (x {z0}) opens the menu')
        SG.click(m, 'rm_scrim')
        # a drag: moved past the threshold, then released in the zone; an abort (the scroll_view took the drag) then a release
        SG.touch(m, 'down', zx, SG.SCREEN_Y0 + y, 'sg_on_down')
        SG.touch(m, 'up', zx, SG.SCREEN_Y0 + y + 14, 'sg_on_up', 1080)
        expect(vis(m, 'rm_card') == (0, 0) and not any(c[0] == 'navigator_to_with_context' for c in m.calls), f'{what}: a press that moves (14 px) opens nothing and plays nothing')
        SG.touch(m, 'down', zx, SG.SCREEN_Y0 + y, 'sg_on_down')
        SG.touch(m, 'abort', zx, SG.SCREEN_Y0 + y, 'sg_on_abort')
        SG.touch(m, 'up', zx, SG.SCREEN_Y0 + y, 'sg_on_up', 1080)
        expect(vis(m, 'rm_card') == (0, 0) and not any(c[0] == 'navigator_to_with_context' for c in m.calls), f'{what}: a drag the scroll_view took (abort) then a release opens nothing')
        SG.touch(m, 'down', z0 + 3, SG.SCREEN_Y0 + y, 'sg_on_down')
        SG.touch(m, 'up', z0 - 2, SG.SCREEN_Y0 + y, 'sg_on_up', 1080)
        expect(vis(m, 'rm_card') == (0, 0) and not any(c[0] == 'navigator_to_with_context' for c in m.calls), f'{what}: a press that began on the "..." and ended off it (5 px) does nothing')
        SG.touch(m, 'down', z0 - 2, SG.SCREEN_Y0 + y, 'sg_on_down')
        SG.touch(m, 'up', z0 + 3, SG.SCREEN_Y0 + y, 'sg_on_up', 1080)
        expect(vis(m, 'rm_card') == (0, 0), f'{what}: one that began off the zone is a row tap (it plays; it never opens the menu)')
        # the header and the air below the last row are not rows
        calls = SG.tap(m, zx, 60)
        expect(vis(m, 'rm_card') == (0, 0), f'{what}: the title block has no "..."')
        # select mode: the tap marks the row
        SG.pick(m, 'select')
        calls = SG.tap(m, zx, y)
        expect(vis(m, 'rm_card') == (0, 0) and ('widget_set_text_utf8', m.widgets['label_title'], '1 Selected') in calls, f'{what}: in select mode a tap in that place marks the row (1 Selected), no menu')
    # an A-Z section header or the pinned header never opens it
    m = songs()
    lay = lay_of(m, False)
    SG.tap(m, 252, lay.hdr_y(1) + 14)
    expect(vis(m, 'rm_card') == (0, 0), 'a section header opens nothing')
    # the album page
    m = AB.album_machine()
    with_menu(m, 0)
    AB.open_album(m)
    AB.scroll_to(m, 300)
    AB.paint(m)
    y = AB.row_y(2) - 300 + 30
    calls = AB.tap(m, 288, y)
    expect(vis(m, 'rm_card') == (1, 1) and not any(c[0] == 'navigator_to_with_context' and c[1] == 'playing_page' for c in calls), 'album page: a tap on the "..." opens the menu and plays nothing')
    SG.click(m, 'rm_scrim')
    calls = AB.tap(m, 150, y)
    expect(any(c[0] == 'navigator_to_with_context' and c[1] == 'playing_page' for c in calls) and vis(m, 'rm_card') == (0, 0), 'album page: a tap elsewhere plays the track')
    AB.touch(m, 'down', 288, y, 'ab_on_down'); AB.touch(m, 'up', 288, y + 14, 'ab_on_up', 1080)
    expect(vis(m, 'rm_card') == (0, 0), 'album page: a drag opens nothing')
    AB.touch(m, 'down', 288, y, 'ab_on_down'); AB.touch(m, 'abort', 288, y, 'ab_on_abort'); AB.touch(m, 'up', 288, y, 'ab_on_up', 1080)
    expect(vis(m, 'rm_card') == (0, 0), 'album page: an abort then a release opens nothing')
    AB.enter_select(m)
    AB.tap(m, 288, y)
    expect(vis(m, 'rm_card') == (0, 0), 'album page: select mode, no menu')


def hold_tests(ctx):
    """3b. The long press (patch/rowmenu.c rowmenu_hold_*): a press held RM_LONG_MS on a row, not moved SC_DRAG_PX, opens the menu while the finger is down; the release then does nothing; a drag, an
    abort, select mode, a header or the air below do not."""
    expect = ctx.expect
    timers = lambda m: [c for c in m.calls if c[0] == 'timer_add' and c[1] == PSYMS['rm_on_hold']]
    for plain, zx, what in ((False, 252, 'Songs (rail)'), (True, 288, 'a list (no rail)')):
        for x, where in ((100, 'on the text'), (zx, 'on the "..."')):
            m = songs(plain=plain)
            lay = lay_of(m, plain)
            y = lay.row_y(3) + 30
            SG.touch(m, 'down', x, SG.SCREEN_Y0 + y, 'sg_on_down')
            expect(len(timers(m)) == 1 and timers(m)[0][2] == LONG_MS and vis(m, 'rm_card') == (0, 0), f'{what}: a press {where} arms one {LONG_MS} ms timer; nothing is open yet')
            m.call(PSYMS['rm_on_hold'], count=900000000)
            expect(vis(m, 'rm_card') == (1, 1) and vis(m, 'rm_scrim') == (1, 1),
                   f'{what}: held {where}, the menu opens while the finger is down')
            m.calls.clear()
            SG.touch(m, 'up', x, SG.SCREEN_Y0 + y, 'sg_on_up', 1600)
            expect(vis(m, 'rm_card') == (1, 1) and not any(c[0] in ('navigator_to_with_context', 'loadSongList') for c in m.calls), f'{what}: the release afterwards plays nothing and leaves the menu open')
            SG.click(m, 'rm_item0')
            expect(len(m.up_calls) == 1 and len(m.up_calls[0][0]) == 1 and m.up_calls[0][1] == 0, f'{what}: Play Next then queues the held row')
    # the held row is the one pressed
    m = songs(plain=True)
    lay = lay_of(m, True)
    SG.touch(m, 'down', 100, SG.SCREEN_Y0 + lay.row_y(5) + 30, 'sg_on_down'); m.call(PSYMS['rm_on_hold'], count=900000000)
    SG.touch(m, 'up', 100, SG.SCREEN_Y0 + lay.row_y(5) + 30, 'sg_on_up', 1600)
    SG.click(m, 'rm_item0')
    expect(len(m.up_calls) == 1 and m.read_cstr(m.word(m.up_calls[0][0][0] + O['REC_TITLE'])) == LETTERS[5], 'the menu is for the row that was pressed')
    # a drag before the time cancels: a move of 10 px, an abort, a plain release
    for how in ('move', 'abort', 'up'):
        m = songs()
        lay = lay_of(m, False)
        y = SG.SCREEN_Y0 + lay.row_y(3) + 30
        SG.touch(m, 'down', 100, y, 'sg_on_down'); m.calls.clear()
        if how == 'move': SG.touch(m, 'move', 100, y + 10, 'sg_on_move', 1200)
        elif how == 'abort': m.call(PSYMS['sg_on_abort'], count=900000000)
        else: SG.touch(m, 'up', 100, y, 'sg_on_up', 1300)
        expect(any(c[0] == 'timer_remove' for c in m.calls), f'{how}: the hold timer is removed')
    m = songs()
    lay = lay_of(m, False)
    y = SG.SCREEN_Y0 + lay.row_y(3) + 30
    SG.touch(m, 'down', 100, y, 'sg_on_down'); m.calls.clear(); SG.touch(m, 'move', 104, y + 5, 'sg_on_move', 1200)
    expect(not any(c[0] == 'timer_remove' for c in m.calls), 'a move under SC_DRAG_PX keeps the hold')
    SG.touch(m, 'up', 100, y, 'sg_on_up', 1600)
    # select mode, headers, the air below: no timer
    m = songs()
    lay = lay_of(m, False)
    SG.pick(m, 'select'); m.calls.clear()
    SG.touch(m, 'down', 100, SG.SCREEN_Y0 + lay.row_y(3) + 30, 'sg_on_down')
    expect(not timers(m), 'select mode: a press arms no hold (a tap still marks)')
    SG.touch(m, 'up', 100, SG.SCREEN_Y0 + lay.row_y(3) + 30, 'sg_on_up', 1080)
    expect(('widget_set_text_utf8', m.widgets['label_title'], '1 Selected') in m.calls, 'select mode: the tap marks the row')
    m = songs()
    lay = lay_of(m, False)
    m.calls.clear()
    SG.touch(m, 'down', 100, SG.SCREEN_Y0 + lay.hdr_y(1) + 14, 'sg_on_down')
    SG.touch(m, 'down', 100, SG.SCREEN_Y0 + 60, 'sg_on_down')
    expect(not timers(m), 'a section header and the title block arm no hold')
    # the album page
    m = AB.album_machine()
    with_menu(m, 0)
    AB.open_album(m)
    AB.scroll_to(m, 300)
    AB.paint(m)
    y = AB.row_y(2) - 300 + 30
    m.calls.clear()
    AB.touch(m, 'down', 150, y, 'ab_on_down')
    expect(len(timers(m)) == 1 and vis(m, 'rm_card') == (0, 0), 'album page: a press arms the hold')
    m.call(PSYMS['rm_on_hold'], count=900000000)
    expect(vis(m, 'rm_card') == (1, 1), 'album page: held, the menu opens while the finger is down')
    m.calls.clear()
    AB.touch(m, 'up', 150, y, 'ab_on_up', 1600)
    expect(vis(m, 'rm_card') == (1, 1) and not any(c[0] == 'navigator_to_with_context' for c in m.calls), 'album page: the release plays nothing')
    SG.click(m, 'rm_scrim')
    AB.touch(m, 'down', 150, y, 'ab_on_down'); m.calls.clear()
    AB.touch(m, 'move', 150, y + 12, 'ab_on_move', 1200)
    expect(any(c[0] == 'timer_remove' for c in m.calls), 'album page: a drag stops the hold')
    AB.touch(m, 'up', 150, y + 12, 'ab_on_up', 1300)
    AB.enter_select(m); m.calls.clear()
    AB.touch(m, 'down', 150, y, 'ab_on_down')
    expect(not timers(m), 'album page: select mode arms no hold')


def menu_tests(ctx):
    """4. The sheet: shown in the asset's place for any row, every language fits, the scrim; the five rows and every status."""
    expect = ctx.expect
    # the sheet: a song of the card has six rows (Pin Song), the card placed at the foot at that height
    m = songs(plain=True)
    lay = lay_of(m, True)
    for i in range(6):
        SG.tap(m, 288, lay.row_y(i) + 30)
        moved, shown = card_of(m)
        ys, cd = where(m, moved)
        expect(cd == PLACED and ys == TRACK6 and shown == (1, 1) and vis(m, 'rm_scrim') == (1, 1) and vis(m, 'rm_hair0')[0] == 1 and vis(m, 'rm_hair1')[0] == 0 and not any(c[0] == 'widget_set_sensitive' and c[1] == m.widgets['rm_hair0'] for c in m.calls),
               f'Songs row {i}: the sheet and the scrim show, six rows in two groups (a hairline between them, never made sensitive), the card placed six rows high ({moved})')
        SG.click(m, 'rm_scrim')
        m.calls = []
    for off, row in ((300, 1), (0, 0), (384, 0)):
        m = AB.album_machine()
        with_menu(m, 0)
        AB.open_album(m)
        AB.scroll_to(m, off)
        AB.paint(m)
        ry = AB.row_y(row) - off
        AB.tap(m, 288, max(ry + 30, 10))   # (a row half under the navbar is tapped where it shows)
        moved, shown = card_of(m)
        ys, cd = where(m, moved)
        expect(cd == PLACED and ys == TRACK6 and shown == (1, 1), f'album page, row {row} at window y {ry}: the sheet shows, the card placed six rows high, the rows grouped ({moved})')
        m.calls = []
    # every language's labels fit the 250 px box (the row's label is cut with an ellipsis otherwise)
    import awtk_strings
    from awtk_text import Ttf, StbText
    raw = os.path.join(WORK, 'rootfs', 'release', 'assets', 'default', 'raw')
    font = Ttf(os.path.join(raw, 'fonts', 'default.ttf'))
    widest = max((StbText(font, pod_ui.RM_LABEL_PX).layout(dict(awtk_strings.load(os.path.join(raw, 'strings', loc + '.bin')))[k])[1], loc, k)
                 for loc in pod_i18n.LOCALES for k in EN + ('Undo Favorite',))
    expect(widest[0] <= LABEL_W, f'the longest label ({widest[1]} {widest[2]!r}, {widest[0]:.0f} px) fits the {LABEL_W} px box')

    # the rows
    for page in ('songs', 'album'):
        for after, row_item in ((0, 'rm_item0'), (1, 'rm_item1')):
            for status in (ADDED, STARTED, EMPTY, STREAM, FOLDER, PODCAST, MISSING, FULL, MEMORY, DLNA):
                if page == 'songs':
                    m = songs(plain=True); rows_ = m.songs; y = SG.TOP + 3 * ROW + 30; x = 288
                    row = 3
                else:
                    m = AB.album_machine(); with_menu(m, 0); AB.open_album(m); AB.scroll_to(m, 300); AB.paint(m); rows_ = m.songs; row = 2
                    y = AB.row_y(row) - 300 + 30; x = 288
                m.up_ret = status; m.calls = []
                card_in = status == MISSING and bool(after)   # a missing file with the card in (/tmp/mmc_add) reads "File not found" (patch/songops.c so_missing); the card out, "Storage unavailable"
                (m.present.add if card_in else m.present.discard)('/tmp/mmc_add')
                (SG if page == 'songs' else AB).tap(m, x, y)
                m.calls = []
                m.click(row_item)
                calls = list(m.calls)
                names = [c[0] for c in calls]
                what = f'{page}, {"Play After" if after else "Play Next"}, status {status}'
                ok_rows = m.up_calls and m.up_calls[-1][1] == after and m.up_calls[-1][0] == [rows_[row]]
                expect(len(m.up_calls) == 1 and ok_rows, f'{what}: upnext_add({after}) with a one-row deque holding the tapped row ({m.up_calls})')
                ti = [i for i, n in enumerate(names) if n == 'toast']
                order = names.index('upnext_add') < names.index('deque_destroy') < max(i for i, c in enumerate(calls) if c[0] == 'widget_set_visible' and c[1] == m.widgets['rm_card'] and c[2] == 0)
                want = ('Added to Queue' if after else 'Playing Next') if status == ADDED else None if status == STARTED else 'File not found' if card_in else TOASTS[status]
                expect(order and names.count('deque_destroy') == 1 and vis(m, 'rm_card') == (0, 0) and vis(m, 'rm_scrim') == (0, 0)
                       and bool(ti and ti[0] > names.index('deque_destroy')) == (want is not None), f'{what}: the deque is destroyed and the menu closed, then the toast')
                expect(toasts_in(calls) == ([want] if want else []), f'{what}: the toast is {want!r} ({toasts_in(calls)})')
                expect(not any(c[0] == 'navigator_to_with_context' and c[1] == 'playing_page' for c in calls) and not any(c[0] in ('loadSongList', 'window_open') for c in calls),
                       f'{what}: nothing else opens (a started queue plays, the page stays)')
        # Add to Playlist: the page's one-row selection and picker
        for pk in (1, -1):
            if page == 'songs':
                m = songs(plain=True); row = 3; y = SG.TOP + row * ROW + 30; cls, count = O['CLASS_FAV'], len(LETTERS); T = SG
            else:
                m = AB.album_machine(); with_menu(m, 0); AB.open_album(m); AB.scroll_to(m, 300); AB.paint(m); row = 2; y = AB.row_y(row) - 300 + 30; T = AB
                cls, count = m.word(pod.DATA['G_CLASS_TYPE'][0]), 8
            m.pk_ret = pk
            T.tap(m, 288, y)
            m.calls = []
            m.click('rm_item2')
            calls = list(m.calls)
            marks = bytes(1 << (row & 7) if i == row >> 3 else 0 for i in range((count + 7) // 8))
            what = f'{page}, Add to Playlist (the picker {"opens" if pk > 0 else "cannot open"})'
            expect(m.pk_calls and m.pk_calls[-1] == (cls, count, marks) and vis(m, 'rm_card') == (0, 0) and vis(m, 'rm_scrim') == (0, 0) and not toasts_in(calls),
                   f'{what}: the picker gets the list\'s class {cls:#x}, {count} songs and the one mark ({m.pk_calls[-1] if m.pk_calls else None}); the menu is closed')
            expect(not m.up_calls and not any(c[0] == 'upnext_add' for c in calls), f'{what}: upnext_add is not called')
            if pk > 0:
                expect(not any(c[0] in ('select_recordinit', 'set_selectindex') for c in calls) and not any(c[0] == 'navigator_to_with_context' and c[1] == 'playlist_page' for c in calls),
                       f'{what}: our picker, not the stock one')
            else:
                expect([c[1] for c in calls if c[0] == 'set_selectindex'] == [row] and ('select_recordinit', count) in calls
                       and ('navigator_to_with_context', 'playlist_page', O['PICKER_ADD'] | cls) in calls,
                       f'{what}: the stock picker gets the stock selection vector with that row alone ({[c for c in calls if c[0] in ("set_selectindex", "select_recordinit")]})')
            # the next Add carries only its own row (the page keeps no mark behind)
            if page == 'songs':
                m.pk_ret = 1; SG.click(m, 'rm_scrim') if vis(m, 'rm_scrim')[0] else None
                SG.tap(m, 288, SG.TOP + 5 * ROW + 30); m.click('rm_item2')
                want_marks = bytes(1 << (5 & 7) if i == 5 >> 3 else 0 for i in range((count + 7) // 8))
                expect(m.pk_calls[-1][2] == want_marks, f'{what}: a second Add carries only its own row ({m.pk_calls[-1][2].hex()})')
    # the menu closes when the list is read again (its row is an index of the old one) and with the window; a second tap on the scrim does nothing
    m = songs(plain=True)
    SG.tap(m, 288, SG.TOP + 30)
    m.calls = []
    m.call(PSYMS['sg_on_fg'], a0=0, a1=0, count=900000000)
    SG.click(m, 'rm_scrim')
    expect(vis(m, 'rm_card') == (0, 0) and names_count(m, 'deque_destroy') <= 1, 'the scrim closes the menu once')
    SG.tap(m, 288, SG.TOP + 30)
    m.calls = []
    m.call(PSYMS['sg_on_bg'], a0=0, a1=0, count=900000000)
    expect(vis(m, 'rm_card') == (0, 0) and ('deque_destroy',) in m.calls, 'the window going behind another closes the menu and drops the row\'s copy')
    SG.tap(m, 288, SG.TOP + 30)
    m.calls = []
    m.call(PSYMS['sg_on_destroy'], count=4000000)
    expect(('deque_destroy',) in m.calls, 'closing the page with the menu open frees the row\'s copy')
    expect(len(m.bitmaps) == 0, f'and every bitmap, the "..." included ({len(m.bitmaps)} left)')


def names_count(m, name): return sum(1 for c in m.calls if c[0] == name)


def row_machine(page):
    """(machine, page module, row, y): a page with the menu's widgets and a row in view (the Favourites-class list, or the album page scrolled)."""
    if page == 'songs':
        m = songs(plain=True); row = 3; y = SG.TOP + row * ROW + 30; T = SG
    else:
        m = AB.album_machine(); with_menu(m, 0); AB.open_album(m); AB.scroll_to(m, 300); AB.paint(m); row = 2; y = AB.row_y(row) - 300 + 30; T = AB
    return m, T, row, y


def fav_info_tests(ctx):
    """5. Favorite (a toggle on stock's myfav: the label and the star follow the row's state at every open, the call is checkFavExist then addMyFav / deleteMusicFromFav on the row's copy, the toast
    confirms) and Get Info (songinfo_open on the row's record, then the copy goes), on both pages."""
    expect = ctx.expect
    for page in ('songs', 'album'):
        m, T, row, y = row_machine(page)
        lab, ic = m.widgets['rm_label3'], m.widgets['rm_icon3']
        rec = m.songs[row]
        key = (m.read_cstr(m.word(rec + O['REC_NAME'])), m.read_cstr(m.word(rec + O['REC_PATH'])))
        other = m.songs[row + 1]
        okey = (m.read_cstr(m.word(other + O['REC_NAME'])), m.read_cstr(m.word(other + O['REC_PATH'])))
        expect(key != okey and key[1], f'{page}: the test rows differ ({key}, {okey})')
        T.tap(m, 288, y)
        expect(m.wtext[lab] == 'Favorite' and m.props.get((ic, 'image')) == 'rm_ic_fav' and ('checkFavExist',) + key in m.calls and vis(m, 'rm_card') == (1, 1),
               f'{page}: a track that is not a favourite: the row reads "Favorite" with the outline star (one checkFavExist on the row)')
        m.calls = []
        m.click('rm_item3')
        calls = list(m.calls)
        names = [c[0] for c in calls]
        expect(m.fav_rows == [key + (m.read_cstr(m.word(rec + O['REC_TITLE'])),)] and names.count('addMyFav') == 1 and 'deleteMusicFromFav' not in names and toasts_in(calls) == ['Added to Favorites'],
               f'{page}: Favorite adds the row to myfav (addMyFav) and toasts "Added to Favorites" ({m.fav_rows}, {toasts_in(calls)})')
        expect(vis(m, 'rm_card') == (0, 0) and vis(m, 'rm_scrim') == (0, 0) and names.count('deque_destroy') == 1 and not m.up_calls and not m.pk_calls and not m.si_calls
               and not any(c[0] == 'window_open' or c[:2] == ('navigator_to_with_context', 'playing_page') for c in calls), f'{page}: the menu is closed and its copy freed; nothing else opens')
        T.tap(m, 288, y)
        expect(m.wtext[lab] == 'Undo Favorite' and m.props.get((ic, 'image')) == 'rm_ic_unfav', f'{page}: the same row now reads "Undo Favorite" with the filled star')
        m.calls = []
        m.click('rm_item3')
        calls = list(m.calls)
        expect(m.fav_rows == [] and [c[0] for c in calls].count('deleteMusicFromFav') == 1 and 'addMyFav' not in [c[0] for c in calls] and toasts_in(calls) == ['Removed from Favorites'],
               f'{page}: Undo Favorite removes it (deleteMusicFromFav) and toasts "Removed from Favorites" ({m.fav_rows}, {toasts_in(calls)})')
        m.fav_rows.append(okey + ('x',))
        T.tap(m, 288, y)
        expect(m.wtext[lab] == 'Favorite' and m.props.get((ic, 'image')) == 'rm_ic_fav', f'{page}: another track being a favourite does not change this row (the key is the row\'s own)')
        SG.click(m, 'rm_scrim')
        # a tap that changes nothing (the call failed) says so
        m2, T2, row2, y2 = row_machine(page)
        T2.tap(m2, 288, y2)
        orig = m2.__class__
        class Stuck(orig):
            def _hook(self, u, address, size, _):
                if self.handlers.get(address) == 'addMyFav':
                    self.calls.append(('addMyFav',)); u.reg_write(UC_MIPS_REG_V0, 0); u.reg_write(UC_MIPS_REG_PC, u.reg_read(UC_MIPS_REG_RA)); return
                return super()._hook(u, address, size, _)
        m2.__class__ = Stuck
        m2.calls = []
        m2.click('rm_item3')
        expect(toasts_in(m2.calls) == ['Adding Failed'] and m2.fav_rows == [] and vis(m2, 'rm_card') == (0, 0), f'{page}: an add that stores nothing toasts "Adding Failed" ({toasts_in(m2.calls)})')
        # Get Info
        m, T, row, y = row_machine(page)
        rec = m.songs[row]
        T.tap(m, 288, y)
        m.calls = []
        m.click('rm_item4')
        calls = list(m.calls)
        names = [c[0] for c in calls]
        expect(m.si_calls == [rec], f'{page}: Get Info calls songinfo_open once, on the row\'s record ({m.si_calls})')
        expect(names.index('songinfo_open') < names.index('deque_destroy') and names.count('deque_destroy') == 1 and vis(m, 'rm_card') == (0, 0) and vis(m, 'rm_scrim') == (0, 0)
               and not toasts_in(calls) and not m.up_calls and not m.pk_calls and 'addMyFav' not in names, f'{page}: the menu closes, the page opens on the row\'s copy, then the copy is freed; no toast')


LS_DL_NONE, LS_DL_WAIT, LS_DL_ACTIVE, LS_DL_DONE, LS_DL_FAILED = range(5)
ACT_DOWNLOAD, ACT_DELETE_DL, ACT_FAVORITE, ACT_CANCEL_DL, ACT_UNFAVORITE = 1, 2, 3, 4, 5
LS_SONGS_PAGE, LS_FAVORITES = 2, 4


class Src:
    """One page over a fake library source with the menu's widgets, the same way for the album page and the Songs page: rec(i), row state, act answers, what the source was asked."""
    def __init__(self, page, caps=7):
        self.page = page
        if page == 'album':
            self.m = m = AB.fake_machine(n=6)
            with_menu(m, 0)
            m.call(PSYMS['album_open_src'], a0=m.src, a1=AB.ALBUMS, a2=m.fake_row, count=900000000)
            self.T, self.recs = AB, m.fake_tracks
            AB.scroll_to(m, 300); AB.paint(m)
        else:
            m = SG.list_machine(['Stock'])
            with_menu(m, 0)
            self.recs = SG.src_records(m, ['Alpha', 'Bravo', 'Charlie', 'Delta', 'Echo', 'Foxtrot'])
            src = SG.fake_source(m, {LS_FAVORITES: self.recs}, caps=caps)
            m.top_main = m.window
            m.call(PSYMS['songs_open_src'], a0=src, a1=LS_FAVORITES, a2=m.cstr('Favorites'), count=900000000)
            SG.settle(m)
            m.top_main = 0   # (no top window: the confirm dialog's scrim needs a mapped one)
            self.m, self.T = m, SG
        self.m.calls = []

    def y(self, i): return (AB.row_y(i) - 300 if self.page == 'album' else SG.TOP + i * ROW) + 30

    def state(self, i, dl=0, pct=0, dsd=0, fav=0, offline=0):
        (self.m.row_of if self.page == 'album' else self.m.fake['rows'])[self.recs[i]] = (dl, pct, dsd, fav, offline)

    def acts(self): return self.m.acts if self.page == 'album' else self.m.fake['acts']
    def acts_dd(self): return self.m.acts_dd if self.page == 'album' else self.m.fake['acts_dd']   # deques destroyed before each act
    def queued(self): return self.m.queued if self.page == 'album' else self.m.fake['queued']

    def set(self, **kw):
        for k, v in kw.items():
            if self.page == 'album': setattr(self.m, k, v)
            else: self.m.fake[k] = v

    def open(self, i):
        self.m.calls = []
        self.T.tap(self.m, 288, self.y(i))
        return vis(self.m, 'rm_card') == (1, 1)

    def words(self):
        m = self.m
        return [m.wtext[m.widgets[f'rm_label{k}']] for k in range(5)], m.props.get((m.widgets['rm_icon2'], 'image')), m.props.get((m.widgets['rm_icon3'], 'image'))


def source_tests(ctx):
    """6. A source's row sheet (ND-14), on the album page and the Songs page: the third row is Download / Cancel Download / Remove Download by the row's state, Favorite / Undo Favorite from the
    source's flag, Play Next / Play After hand the source's queue record (a stream address, never nd://) to upnext_add, an undownloaded DSD row asks "Download to Play?" instead, Download / Cancel /
    Remove / Favorite go through src->act, Get Info opens the page for the row; the stock sheet still reads Add to Playlist."""
    expect = ctx.expect
    for page in ('album', 'songs'):
        # the words and glyphs by state
        want = [(dict(), 'Download', 'rm_ic_dl', 'Favorite', 'rm_ic_fav'), (dict(dl=LS_DL_FAILED), 'Download', 'rm_ic_dl', 'Favorite', 'rm_ic_fav'),
                (dict(dl=LS_DL_WAIT), 'Cancel Download', 'rm_ic_cxdl', 'Favorite', 'rm_ic_fav'), (dict(dl=LS_DL_ACTIVE, pct=42), 'Cancel Download', 'rm_ic_cxdl', 'Favorite', 'rm_ic_fav'),
                (dict(dl=LS_DL_DONE, fav=1), 'Remove Download', 'pc_ic_trash', 'Undo Favorite', 'rm_ic_unfav'), (dict(fav=1), 'Download', 'rm_ic_dl', 'Undo Favorite', 'rm_ic_unfav')]
        for st, third, icon, fav, favicon in want:
            S = Src(page)
            S.state(2, **st)
            ok = S.open(2)
            labels, i2, i3 = S.words()
            expect(ok and labels == ['Play Next', 'Play After', third, fav, 'Get Info'] and i2 == icon and i3 == favicon and 'checkFavExist' not in S.m.names(),
                   f'{page} {st}: the sheet reads {labels}, third glyph {i2}, star {i3}, no stock favourite call')
        # Download / Cancel / Remove through src->act
        for st, item, what, name in ((dict(), 'rm_item2', ACT_DOWNLOAD, 'Download'), (dict(dl=LS_DL_ACTIVE), 'rm_item2', ACT_CANCEL_DL, 'Cancel Download'), (dict(dl=LS_DL_WAIT), 'rm_item2', ACT_CANCEL_DL, 'Cancel Download'),
                                     (dict(dl=LS_DL_DONE), 'rm_item2', ACT_DELETE_DL, 'Remove Download')):
            S = Src(page)
            S.state(2, **st); S.open(2); S.m.calls = []
            S.m.click(item)
            expect(S.acts() == [(S.recs[2], what)] and vis(S.m, 'rm_card') == (0, 0) and not S.m.up_calls and not S.m.pk_calls and not toasts_in(S.m.calls) and not S.queued(),
                   f'{page}, {name}: src->act({what}) on the row, the menu closes, no queue and no picker ({S.acts()})')
        # Favorite
        for fav, act_ret, toast in ((0, 0, 'Added to Favorites'), (1, 0, 'Removed from Favorites'), (0, -1, None)):
            S = Src(page)
            S.set(act_ret=act_ret); S.state(3, fav=fav); S.open(3); S.m.calls = []
            S.m.click('rm_item3')
            names = [c[0] for c in S.m.calls]
            expect(S.acts() == [(S.recs[3], ACT_UNFAVORITE if fav else ACT_FAVORITE)] and toasts_in(S.m.calls) == ([toast] if toast else []) and not {'addMyFav', 'deleteMusicFromFav'} & set(names) and vis(S.m, 'rm_card') == (0, 0),
                   f'{page}, Favorite (star {fav}, act {act_ret}): src->act(LS_ACT_FAVORITE, or LS_ACT_UNFAVORITE when the sheet showed Undo Favorite), toast {toast!r}, no stock myfav call ({S.acts()}, {toasts_in(S.m.calls)})')
            expect(S.acts_dd() == [0] and [c[0] for c in S.m.calls].count('deque_destroy') == 1,
                   f'{page}, Favorite: the record is freed after src->act has read it, not before ({S.acts_dd()}, {[c[0] for c in S.m.calls].count("deque_destroy")} destroyed)')
        # Play Next / Play After: the source's queue record through upnext_add
        for after, item, ok_toast in ((0, 'rm_item0', 'Playing Next'), (1, 'rm_item1', 'Added to Queue')):
            S = Src(page)
            S.open(1); S.m.calls = []
            S.m.click(item)
            m = S.m
            rows = m.up_calls[-1][0] if m.up_calls else []
            paths = [m.read_cstr(m.word(r + O['REC_PATH'])) for r in rows]
            names = [c[0] for c in m.calls]
            expect(S.queued() == [S.recs[1]] and len(m.up_calls) == 1 and m.up_calls[0][1] == after and len(paths) == 1 and paths[0].startswith('http://') and 'nd://' not in paths[0]
                   and toasts_in(m.calls) == [ok_toast] and vis(m, 'rm_card') == (0, 0) and names.count('deque_destroy') == 2 and not [c for c in m.calls if c[0] == 'confirm'],
                   f'{page}, {"Play After" if after else "Play Next"}: the source\'s queue record ({paths}) goes to upnext_add({after}), toast {ok_toast!r}, both deques freed')
            S = Src(page)
            S.set(queue_none=True); S.open(1); S.m.calls = []
            S.m.click(item)
            expect(S.queued() == [S.recs[1]] and not S.m.up_calls and not toasts_in(S.m.calls) and vis(S.m, 'rm_card') == (0, 0), f'{page}, {after}: a source that cannot queue the row (it says why itself): nothing added, no second toast')
        S = Src(page)
        S.m.up_ret = STREAM
        S.open(1); S.m.calls = []; S.m.click('rm_item0')
        expect(toasts_in(S.m.calls) == ['Not available while streaming'], f'{page}: upnext_add\'s refusal is toasted as for a local row ({toasts_in(S.m.calls)})')
        # DSD: not downloaded asks to download (no queue record); downloaded queues
        for item in ('rm_item0', 'rm_item1'):
            S = Src(page)
            S.state(2, dsd=1); S.set(act_ret=0); S.m.confirm_yes = False
            S.open(2); S.m.calls = []; S.m.top_main = 0   # (no top window: the confirm dialog's scrim needs a mapped one)
            S.m.click(item)
            ask = [c for c in S.m.calls if c[0] == 'confirm']
            title = 'Charlie' if page == 'songs' else 'Remote 2'
            expect(len(ask) == 1 and ask[0][1] == f'Download to Play?\nDSD tracks play from the card. {title}, ? MB.' and not S.queued() and not S.m.up_calls and not S.acts() and vis(S.m, 'rm_card') == (0, 0),
                   f'{page}, {item}: an undownloaded DSD row asks "Download to Play?" (Cancel: nothing), no queue record ({[a[1:] for a in ask]})')
            S = Src(page)
            S.state(2, dsd=1); S.set(act_ret=0); S.m.confirm_yes = True
            S.open(2); S.m.calls = []; S.m.top_main = 0
            S.m.click(item)
            expect(S.acts() == [(S.recs[2], ACT_DOWNLOAD)] and not S.m.up_calls and not S.queued(), f'{page}, {item}: Download in the confirm queues the file through src->act ({S.acts()})')
            S = Src(page)
            S.state(2, dsd=1, dl=LS_DL_DONE)
            S.open(2); S.m.calls = []
            S.m.click(item)
            expect(S.queued() == [S.recs[2]] and len(S.m.up_calls) == 1 and not [c for c in S.m.calls if c[0] == 'confirm'], f'{page}, {item}: a DSD file on the card queues like any other row')
        # Get Info
        S = Src(page)
        S.open(4); S.m.calls = []
        S.m.click('rm_item4')
        expect(S.m.si_calls == [S.recs[4]] and vis(S.m, 'rm_card') == (0, 0) and not S.acts() and not toasts_in(S.m.calls), f'{page}: Get Info opens the page on the row ({S.m.si_calls})')
        # a row that is not a track has no sheet on the Songs page
    # a download's progress moves the source gen: the sheet stays open, the rows redraw, the list is read once the sheet has closed
    for page in ('album', 'songs'):
        S = Src(page)
        S.state(2, dl=LS_DL_ACTIVE, pct=10)
        S.open(2)
        on_gen = PSYMS['ab_on_gen'] if page == 'album' else PSYMS['sg_on_gen']
        reads = lambda: sum(1 for c in S.m.calls if c[0] == 'fake_ap_list') if page == 'album' else len(S.m.fake['asked'])
        n0 = reads()
        if page == 'songs': S.m.top_main = S.m.window   # (the page is on top: sg_on_gen reads only then)
        if page == 'album': S.m.gen += 1
        else: S.m.fake['gen'] += 1
        S.m.calls = []
        S.m.call(on_gen, count=900000000)
        expect(vis(S.m, 'rm_card') == (1, 1) and reads() == (n0 if page == 'songs' else 0) and 'timer_add' in S.m.names(),
               f'{page}: gen moved while the sheet is open: the sheet stays and the list is not read ({vis(S.m, "rm_card")}, {reads()})')
        S.m.click('rm_scrim')
        S.m.calls = []
        S.m.call(on_gen, count=900000000)
        expect(vis(S.m, 'rm_card') == (0, 0) and reads() == (n0 + 1 if page == 'songs' else 1), f'{page}: once the sheet has closed the list is read again ({reads()})')
    # the stock sheet reads Add to Playlist again (a source's words are set at every open)
    m, T, row, y = row_machine('album')
    T.tap(m, 288, y)
    expect(m.wtext[m.widgets['rm_label2']] == 'Add to Playlist' and m.props.get((m.widgets['rm_icon2'], 'image')) == 'rm_ic_add', 'the stock sheet: the third row is Add to Playlist with its own glyph')


def queue_tests(ctx):
    """6. The Queue page's sheet (tools/pod_ui.py row_menu(queue=True), patch/rowmenu.c rowmenu_bind_queue): the same card and rows with three of them (Play Next, Play After, Remove from Queue) on
    the three-row glass, last in the window; the new glyph is the generator's and an accent glyph; the new label fits every language."""
    expect = ctx.expect
    import mod_icons, palette
    tree = awtk_ui.parse(open(os.path.join(WORK, 'rootfs', 'release/assets/default/raw/ui/m1plus_queue.bin'), 'rb').read())
    scrim, card = tree.find('rm_scrim'), tree.find('rm_card')
    items = [tree.find(f'rm_item{i}') for i in range(3)]
    labels = [tree.find(f'rm_label{i}') for i in range(3)]
    icons = [tree.find(f'rm_icon{i}') for i in range(3)]
    expect([c.name for c in tree.children][-2:] == ['rm_scrim', 'rm_card'] and tree.find('rm_item3') is None and tree.find('rm_item4') is None, 'the Queue page: the scrim and the card are last (over the glass Back) and hold three rows only')
    expect((card.x, card.y, card.w, card.h) == (0, 450 - 3 * PLROW, 320, 3 * PLROW) == (0, 300, 320, 150) and all(card.get(f'style:{st}:bg_image') == 'pc_sheet3' for st in pod_ui.STATES)
           and card.get('visible') == 'false' and card.get('sensitive') == 'false' and scrim.get('visible') == 'false' and scrim.get('sensitive') == 'false',
           'the card is the 320 x 150 bottom sheet on the three-row glass, hidden and insensitive with the scrim')
    expect([(i.x, i.y, i.w, i.h) for i in items] == [(0, k * PLROW, 320, PLROW) for k in range(3)]
           and all(i.get(f'style:{st}:border') == 'none' for i in items for st in pod_ui.STATES)
           and [c.name for c in card.children][-2:] == ['rm_hair0', 'rm_hair1'] and tree.find('rm_hair0').get('visible') == 'false' and tree.find('rm_hair0').get('sensitive') == 'false',
           'three full-width 50 px rows without borders, the card\'s hairlines last (the payload puts one above Remove from Queue)')
    expect([lb.get('style:normal:text_color') for lb in labels] == ['#FFFFFF', '#FFFFFF', '#FF6B6B'], 'Remove from Queue is red (#FF6B6B), the other two white')
    expect([ic.get('image') for ic in icons] == ['rm_ic_next', 'rm_ic_after', 'pod_ic_remove_red'] and mod_icons.RM_REMOVE == ('pod_ic_remove_red', 'list-x') and [pod_i18n.shown_english(lb) for lb in labels] == ['Play Next', 'Play After', 'Remove from Queue'],
           'Play Next and Play After keep their words and glyphs; the third row is Remove from Queue with the Lucide list-x')
    xx = os.path.join(WORK, 'rootfs', 'release/assets/default/raw/images/xx')
    expect(open(os.path.join(xx, 'pod_ic_remove_red.png'), 'rb').read() == open(os.path.join(mod_icons.PNG, 'pod_ic_remove_red.png'), 'rb').read()
           and same_pixels(open(os.path.join(xx, 'pc_sheet3.png'), 'rb').read(), mod_icons.glass_image(320, 150, 18, fill=mod_icons.GLASS_SHEET_FILL, top_only=True)),
           'pod_ic_remove_red.png is the committed PNG and pc_sheet3.png the generator\'s three-row glass')
    expect(palette.ACCENT_GLYPH[3] == 'rm_ic_' and palette.accent_kind('pod_ic_remove_red') is None, 'the destructive glyph is red: no accent tints it (like pod_ic_trash_red, palette.ACCENT_GLYPH_NOT)')
    import awtk_strings
    from awtk_text import Ttf, StbText
    raw = os.path.join(WORK, 'rootfs', 'release', 'assets', 'default', 'raw')
    font = Ttf(os.path.join(raw, 'fonts', 'default.ttf'))
    widest = max((StbText(font, pod_ui.RM_LABEL_PX).layout(dict(awtk_strings.load(os.path.join(raw, 'strings', loc + '.bin')))['Remove from Queue'])[1], loc) for loc in pod_i18n.LOCALES)
    expect(widest[0] <= LABEL_W and set(pod_i18n.TEXT['Remove from Queue']) == set(pod_i18n.LOCALES) and all(pod_i18n.TEXT['Remove from Queue'][lc] for lc in pod_i18n.LOCALES),
           f'"Remove from Queue" is translated in all 13 languages and the longest ({widest[1]}, {widest[0]:.0f} px) fits the {LABEL_W} px box')


def pin_row_tests(ctx):
    """7. The sixth row, Pin Song / Unpin Song (docs/modules/pins.md): a song of the card has it (six rows, the card placed six rows high, the label and glyph by the pin's state in the pins file); a tap pins
    (the file gets the song's line) or unpins, and closes the sheet; a source's row has five (the sixth hidden and insensitive, the glass five rows high: pc_sheet5)."""
    expect = ctx.expect
    import pod_pins_home as H
    PINS = '/mnt/mmc/.m1plus/home-pins'
    m = songs(plain=True)
    lay = lay_of(m, True)
    SG.tap(m, 288, lay.row_y(2) + 30)
    card = m.widgets['rm_card']
    expect(vis(m, 'rm_card') == (1, 1) and vis(m, 'rm_item5') == (1, 1) and m.wtext[m.widgets['rm_label5']] == 'Pin Song' and m.props.get((m.widgets['rm_icon5'], 'image')) == 'rm_ic_pin'
           and m.props.get((card, 'style:normal:bg_image')) == 'pc_sheet6', 'a song of the card: the sixth row shows Pin Song with the pin glyph on the six-row glass')
    SG.click(m, 'rm_item5')
    got = H.parse(m.fs.get(PINS, b''))
    expect(vis(m, 'rm_card') == (0, 0) and len(got) == 1 and got[0][0] == 's' and got[0][1] == H.song_id(got[0][4]) and got[0][4].startswith('/') and got[0][3] and got[0][2][0] and not any(got[0][2][1:]),
           f'Pin Song writes the song\'s line (kind s, key the FNV of its path, one cover key, its title) and closes the sheet ({got})')
    SG.tap(m, 288, lay.row_y(2) + 30)
    expect(m.wtext[m.widgets['rm_label5']] == 'Unpin Song' and m.props.get((m.widgets['rm_icon5'], 'image')) == 'rm_ic_unpin', 'the pinned song reads Unpin Song with the pin-off glyph')
    SG.click(m, 'rm_item5')
    expect(H.parse(m.fs.get(PINS, b'')) == [] and vis(m, 'rm_card') == (0, 0), 'Unpin Song removes the line and closes the sheet')
    # a source's row: five rows
    for page in ('album', 'songs'):
        S = Src(page)
        ok = S.open(2)
        mm = S.m
        expect(ok and vis(mm, 'rm_item5') == (0, 0) and mm.props.get((mm.widgets['rm_card'], 'style:normal:bg_image')) == 'pc_sheet5'
               and [c[2:] for c in mm.calls if c[0] in ('widget_move', 'widget_resize') and c[1] == mm.widgets['rm_card']] == [(0, 200), (320, 250)],
               f'{page}: a source\'s row has five rows (the sixth hidden and insensitive, the card five rows high on pc_sheet5)')
        ys, cd = where(mm, [c for c in mm.calls if c[0] in ('widget_move', 'widget_resize')])
        expect(ys == {'rm_item2': 0, 'rm_item3': 50, 'rm_item4': 100, 'rm_hair0': 150, 'rm_item0': 150, 'rm_item1': 200} and vis(mm, 'rm_hair0')[0] == 1 and vis(mm, 'rm_hair1')[0] == 0,
               f'{page}: a source\'s row: Download, Favorite, Get Info | Play Next, Play After, one hairline at 150 ({ys})')


def mix_row_tests(ctx):
    """8. Instant Mix (docs/modules/subsonic.md): a source with LS_CAP_MIX has it in the sixth row's place, heading the first group (the shuffle glyph, six rows); a tap closes the sheet and
    hands the row to src->act(LS_ACT_MIX); a source without the cap has five rows."""
    expect = ctx.expect
    S = Src('songs', caps=7 | 8)
    ok = S.open(2)
    mm = S.m
    expect(ok and vis(mm, 'rm_item5') == (1, 1) and mm.wtext[mm.widgets['rm_label5']] == 'Instant Mix' and mm.props.get((mm.widgets['rm_icon5'], 'image')) == 'rm_ic_pshuffle'
           and mm.props.get((mm.widgets['rm_card'], 'style:normal:bg_image')) == 'pc_sheet6', 'a source with the mix: the sixth row reads Instant Mix with the shuffle glyph, six rows high')
    ys, cd = where(mm, [c for c in mm.calls if c[0] in ('widget_move', 'widget_resize')])
    expect(ys == TRACK6, f'Instant Mix, Download, Favorite, Get Info | Play Next, Play After ({ys})')
    mm.calls = []
    SG.click(mm, 'rm_item5')
    expect(vis(mm, 'rm_card') == (0, 0) and len(S.acts()) == 1 and S.acts()[0][1] == 8 and not S.queued(), f'a tap: the sheet closes, src->act(LS_ACT_MIX) on the row ({S.acts()})')
    S = Src('songs')
    expect(S.open(2) and vis(S.m, 'rm_item5') == (0, 0), 'a source without the cap: five rows')


def star_tests(ctx):
    """The favourite's star follows Favorite / Undo Favorite from the row sheet at once (patch/favset.c, patch/rowmenu.c rm_favorite): the row shows the star and a title cut FS_STAR_ROOM earlier when the sheet
    has closed, and loses both after Undo Favorite, on both pages, without leaving the page and with one query per change."""
    import mod_icons
    expect = ctx.expect
    FS, ROOM = O['FS_STAR'], O['FS_STAR_ROOM']
    cov = mod_icons.songs_images()['sg_star'].getchannel('A').tobytes()
    star_image = (FS, FS, b''.join(struct.pack('<4B', 255, 255, 255, c) for c in cov))
    nq = lambda m: len(m.__dict__.get('fav_queries', []))
    def songs_state(m, title):
        blits, texts, styles, fills = SG.paint(m)
        rc = [r for (t, r), s in zip(texts, styles) if t == title and r[3] == O['LIST_TITLE_H']][0]
        return rc[2], [b for b in blits if tuple(b[2][2:]) == (FS, FS) and rc[1] <= b[2][1] < rc[1] + rc[3]]
    def album_state(m, title):
        blits, texts, fills = AB.paint(m)
        rc = [r for (t, r), s in texts if t == title and s == 'label_row_title'][0]
        return rc[2], [b for b in blits if tuple(b[2][2:]) == (FS, FS) and rc[1] <= b[2][1] < rc[1] + rc[3]]
    for page in ('songs', 'album'):
        if page == 'songs':   # Recently Played: the plain list of the Songs page (the Favorites list shows no star)
            m = SG.list_machine(LETTERS, O['CLASS_RECENT']); with_menu(m, 0)
            m.call(PSYMS['songs_open_list'], a0=O['HOME_RECENT'], count=900000000); SG.settle(m)
            row, T, state, title = 3, SG, songs_state, LETTERS[3]
            y = SG.TOP + row * ROW + 30
        else:
            m, T, row, y = row_machine('album')
            state, title = album_state, AB.NAMES[2]
            AB.scroll_to(m, 300)
        m.images['sg_star'] = star_image
        base, stars = state(m, title)
        expect(not stars and nq(m) == 1, f'{page}: the row is not a favourite: no star ({len(stars)}), the set was read once ({nq(m)})')
        T.tap(m, 288, y)
        m.calls = []
        m.click('rm_item3')
        expect([c[0] for c in m.calls].count('addMyFav') == 1 and vis(m, 'rm_card') == (0, 0), f'{page}: Favorite adds the row and the sheet closes')
        w, stars = state(m, title)
        expect(len(stars) == 1 and w == base - ROOM and nq(m) == 2, f'{page}: the row has the star and a title box {ROOM} px narrower without leaving the page ({len(stars)} star, {w} vs {base}, {nq(m)} queries)')
        T.tap(m, 288, y)
        m.click('rm_item3')
        w, stars = state(m, title)
        expect(not stars and w == base and nq(m) == 3, f'{page}: Undo Favorite takes both away again ({len(stars)} stars, {w} vs {base}, {nq(m)} queries)')
        w2, stars2 = state(m, title)
        expect(nq(m) == 3, f'{page}: painting again reads nothing')


def head_tests(ctx):
    """9. The track sheet's head (patch/rowmenu.c rm_head_set / rm_on_paint): one row over the rows with the song's title, artist and cover, the glass one row higher; the bottom sheets
    slide up from the window's foot and back down (rm_slide_tick)."""
    expect = ctx.expect
    m = songs(plain=True, head=True)
    lay = lay_of(m, True)
    card = m.widgets['rm_card']
    SG.tap(m, 288, lay.row_y(2) + 30)
    ys, cd = where(m, [c for c in m.calls if c[0] in ('widget_move', 'widget_resize')])
    expect(vis(m, 'rm_head')[0] == 1 and vis(m, 'rm_head')[1] == 0 and m.wtext[m.widgets['rm_htitle']] == LETTERS[2]
           and m.props.get((card, 'style:normal:bg_image')) == 'pc_sheet7' and ys.get('rm_item5') == PLROW,
           f'the head shows (insensitive) with the song\'s title, the rows one row lower, the glass of the rows and the head ({ys}, {m.props.get((card, "style:normal:bg_image"))})')
    fn, ctx_ = m.bound[(card, O['EVT_AFTER_PAINT'])]
    m.blits.clear(); m.call(fn, a0=ctx_, a1=m.paint_event(), count=4000000)
    art = [b for b in m.blits if b[2] == (O['RM_HEAD_ART_X'], (PLROW - O['RM_HEAD_ART']) // 2, O['RM_HEAD_ART'], O['RM_HEAD_ART'])]
    expect(len(art) == 1, f'the card paints the cover, {O["RM_HEAD_ART"]} px at x {O["RM_HEAD_ART_X"]}, centred in the head ({m.blits})')
    SG.click(m, 'rm_scrim')
    expect(vis(m, 'rm_card') == (0, 0), 'closed (dark: at once)')
    # the slide, lit and with the motion on
    m.motion = True; m.screen(1)
    SG.tap(m, 288, lay.row_y(2) + 30)
    rest = 450 - 7 * PLROW
    y0 = m.props.get((card, 'y'))
    tick = PSYMS['rm_slide_tick']
    m.run_wtimers(48, tick); y1 = m.props.get((card, 'y'))
    m.run_wtimers(400, tick); y2 = m.props.get((card, 'y'))
    expect(y0 == rest + 7 * PLROW and rest < y1 < y0 and y2 == rest and vis(m, 'rm_card') == (1, 1), f'the sheet slides up from under the foot to its place ({y0}, {y1}, {y2})')
    SG.click(m, 'rm_scrim')
    expect(vis(m, 'rm_card') == (1, 0), 'closing: insensitive at once, still shown')
    m.run_wtimers(400, tick)
    expect(vis(m, 'rm_card') == (0, 0) and m.props.get((card, 'y')) == rest and not any(v[1] == tick for v in m.wtimers.values()), 'then it slides down, hides, and rests at its place again')
    # the grabber on the card's top (Control Center's), and the pull-down: the card follows the finger; past a third or a flick closes it, less springs back
    SG.tap(m, 288, lay.row_y(2) + 30); m.run_wtimers(400, tick)
    fn, ctx_ = m.bound[(card, O['EVT_AFTER_PAINT'])]
    m.blits.clear(); m.call(fn, a0=ctx_, a1=m.paint_event(), count=4000000)
    w = m.props.get((card, 'w'), O['PM_DIALOG_W'])
    expect([b for b in m.blits if b[2] == ((w - O['VD_GRAB_W']) // 2, O['RM_GRAB_Y'], O['VD_GRAB_W'], O['VD_GRAB_H'])], f'the grabber: centred on the card\'s top, {O["VD_GRAB_W"]} x {O["VD_GRAB_H"]} at y {O["RM_GRAB_Y"]} ({m.blits})')
    def pe(kind, x, y):
        e = m.alloc(0x40); m.u.mem_write(e, bytes(0x40)); m.setword(e, O[kind]); m.setword(e + O['PE_X'], x); m.setword(e + O['PE_Y'], y)
        f, c = m.bound[(card, O[kind])]
        return m.call(f, a0=c, a1=e, count=4000000)
    H = 7 * PLROW; Y = 30 + rest + 80
    pe('EVT_POINTER_DOWN_BEFORE', 160, Y)
    expect(pe('EVT_POINTER_MOVE_BEFORE', 162, Y + 5) == O['RET_OK'] and m.props.get((card, 'y')) == rest, 'a press that has moved 5 px: still the row\'s')
    m.clock += 50; m.calls = []
    r = pe('EVT_POINTER_MOVE_BEFORE', 163, Y + 40)
    aborts = [c for c in m.calls if c[0] == 'widget_dispatch_event_to_target_recursive' and c[2] == O['EVT_POINTER_ABORT']]
    expect(r == O['RET_STOP'] and aborts and m.props.get((card, 'y')) == rest + 40 - O['NPI_TAP_PX'], f'40 px down: claimed, the row\'s press cancelled, the card follows the finger ({m.props.get((card, "y"))})')
    m.clock += 400; pe('EVT_POINTER_MOVE_BEFORE', 163, Y + 50); m.clock += 300
    pe('EVT_POINTER_UP_BEFORE', 163, Y + 50); y1 = m.props.get((card, 'y'))
    m.run_wtimers(400, tick)
    expect(y1 == rest + 40 and m.props.get((card, 'y')) == rest and vis(m, 'rm_card') == (1, 1), f'a slow release short of a third: it springs back up from there ({y1} to {m.props.get((card, "y"))})')
    pe('EVT_POINTER_DOWN_BEFORE', 160, Y); pe('EVT_POINTER_MOVE_BEFORE', 160, Y + 20); m.clock += 400
    pe('EVT_POINTER_MOVE_BEFORE', 160, Y + 20 + H // 3 + 20); m.clock += 300; pe('EVT_POINTER_UP_BEFORE', 160, Y + 20 + H // 3 + 20); y2 = m.props.get((card, 'y'))
    m.run_wtimers(400, tick)
    expect(y2 > rest + H // 3 and vis(m, 'rm_card') == (0, 0) and m.props.get((card, 'y')) == rest, f'past a third: it closes, going on down from there ({y2}), and rests at its place again')
    SG.tap(m, 288, lay.row_y(2) + 30); m.run_wtimers(400, tick)
    pe('EVT_POINTER_DOWN_BEFORE', 160, Y); m.clock += 20; pe('EVT_POINTER_MOVE_BEFORE', 160, Y + 15); m.clock += 40; pe('EVT_POINTER_UP_BEFORE', 160, Y + 50)
    m.run_wtimers(400, tick)
    expect(vis(m, 'rm_card') == (0, 0), 'a quick flick down (50 px in 60 ms): it closes')
    SG.tap(m, 288, lay.row_y(2) + 30); m.run_wtimers(400, tick)
    pe('EVT_POINTER_DOWN_BEFORE', 160, Y); pe('EVT_POINTER_MOVE_BEFORE', 160, Y - 20)
    expect(pe('EVT_POINTER_MOVE_BEFORE', 160, Y + 60) == O['RET_OK'] and m.props.get((card, 'y')) == rest, 'a press that went up first stays the rows\' (no pull)')
    pe('EVT_POINTER_UP_BEFORE', 160, Y + 60)
    # a tap on the head sheet's grabber closes it (the window 30 px down the screen, under the status bar); a tap on the head beside it, or a press that moved, does not
    m.props[(m.window, 'y')] = 30
    top = 30 + rest
    for name, (x, y), shut in (('on the pill', (160, top + 4), True), ('at the band\'s corner', (112, top + 22), True), ('on the head\'s cover', (30, top + 20), False),
                               ('under the band (the title)', (160, top + 26), False)):
        if vis(m, 'rm_card') != (1, 1): SG.tap(m, 288, lay.row_y(2) + 30); m.run_wtimers(400, tick)
        pe('EVT_POINTER_DOWN_BEFORE', x, y); r = pe('EVT_POINTER_UP_BEFORE', x + 2, y + 1); m.run_wtimers(400, tick)
        expect((r == O['RET_STOP'] and vis(m, 'rm_card') == (0, 0)) if shut else (r == O['RET_OK'] and vis(m, 'rm_card') == (1, 1)),
               f'a tap {name}: ' + ('the sheet slides down' if shut else 'the sheet stays') + f' ({r}, {vis(m, "rm_card")})')
    if vis(m, 'rm_card') != (1, 1): SG.tap(m, 288, lay.row_y(2) + 30); m.run_wtimers(400, tick)
    pe('EVT_POINTER_DOWN_BEFORE', 160, top + 4); pe('EVT_POINTER_MOVE_BEFORE', 175, top + 4); r = pe('EVT_POINTER_UP_BEFORE', 175, top + 4)
    expect(r == O['RET_OK'] and vis(m, 'rm_card') == (1, 1), 'a press on the grabber that moved sideways: no close')
    # the grabber clear of the head's text: its rows end above the title's box top plus the room the 17 px face leaves over its tallest ink (an accented capital: 2 px under the box top)
    expect(O['RM_GRAB_Y'] + O['VD_GRAB_H'] < O['RM_HEAD_TITLE_Y'] and O['RM_HEAD_TITLE_Y'] + 22 <= O['RM_HEAD_SUB_Y'] + 1 and O['RM_HEAD_SUB_Y'] + 19 <= PLROW,
           'the grabber (rows 2 .. 6) ends above the head\'s title box; the title and artist boxes fit the head row')


def swipe_tests(ctx):
    """14. Row swipe (patch/songs.c sg_sw_*, patch/rowmenu.c rowmenu_swipe): right Play Next, left Favorite / Undo Favorite; the band, its label, the row moved; the list held still while claimed;
    a short swipe, a vertical start, the left edge, the "..." zone, select mode and an abort do nothing; the row eases back."""
    expect = ctx.expect
    CLAIM, ACT, MAX, BACK = O['SG_SW_CLAIM_PX'], O['SG_SW_ACT_PX'], O['SG_SW_MAX_PX'], O['SG_SW_BACK_MS']
    NEXT, FAV = O['SG_SW_NEXT_RGB'], O['SG_SW_FAV_RGB']
    slide = lambda m: m.props.get((m.sv, 'yslidable'))
    lifted = lambda m: m.word(PSYMS['m1_lift_sv'])
    sw = lambda m: len([f for f in frame(m)[0] if f[0] in (NEXT, FAV)])   # a band painted: the row is moved

    def frame(m):
        """(fills, [(text, rect, style, canvas x)]) of one paint."""
        drawn = []
        m.on_text = lambda t: drawn.append(m.word(m.canvas + O['CANVAS_OX']))
        _, texts, styles, fills = SG.paint(m)
        m.on_text = None
        return fills, [(t, r, st, ox) for (t, r), st, ox in zip(texts, styles, drawn)]

    def press(m, x, y): SG.touch(m, 'down', x, SG.SCREEN_Y0 + y, 'sg_on_down')
    def move(m, x, y, t=1040): SG.touch(m, 'move', x, SG.SCREEN_Y0 + y, 'sg_on_move', t)
    def release(m, x, y): SG.touch(m, 'up', x, SG.SCREEN_Y0 + y, 'sg_on_up', 1100)
    def ease(m, ms=BACK + 40):
        e = m.alloc(0x60); m.u.mem_write(e, bytes(0x60)); m.setword(e + O['TIMER_CTX'], m.window)
        for _ in range(ms // 16):
            m.clock += 16
            if m.call(PSYMS['sg_sw_tick'], a0=e, count=40000000) == O['RET_REMOVE']: return True
        return False

    m = songs()
    lay = lay_of(m, False)
    i = 2; y = lay.row_y(i) + 30; ry = lay.row_y(i)
    title = LETTERS[i]
    calm, _ = frame(m)
    _, base = frame(m)
    ox0 = next(ox for t, _, _, ox in base if t == title)
    press(m, 150, y); move(m, 150 + CLAIM - 1, y)
    expect(slide(m) != 0 and lifted(m) != m.sv, f'{CLAIM - 1} px sideways: not claimed, the list scrolls as ever')
    move(m, 150 + 60, y)
    fills, texts = frame(m)
    band = [f for f in fills if f[0] == NEXT]
    lab = [(t, r, st) for t, r, st, _ in texts if t == 'Playing Next' or t == 'Play Next']
    row_ox = next(ox for t, _, _, ox in texts if t == title)
    expect(slide(m) == 0 and lifted(m) == m.sv, 'claimed: yslidable off and the scroll hook\'s list set (the list stays still)')
    expect(band and band[0][1:4] == (0, ry, 60) and row_ox - ox0 == 60, f'60 px right: the green band fills x 0..60 of the row, the row is drawn 60 px right ({band}, {row_ox - ox0})')
    expect(lab and lab[0][0] == 'Play Next' and lab[0][2] == 'label_row_sub' and lab[0][1][0] + lab[0][1][2] - 1 <= 60 - O['SG_SW_LABEL_X'], f'its label "Play Next" is grey and comes in with the row\'s edge ({lab})')
    move(m, 150 + MAX + 50, y)
    fills, texts = frame(m)
    lab = [(t, r, st) for t, r, st, _ in texts if t == 'Play Next']
    expect([f for f in fills if f[0] == NEXT][0][3] == MAX and lab[0][2] == 'label_row_title' and lab[0][1][0] == O['SG_SW_LABEL_X'], f'past {ACT} px the label is white, at x {O["SG_SW_LABEL_X"]}; the row stops at {MAX} px ({lab})')
    m.calls = []
    release(m, 150 + MAX + 50, y)
    calls = list(m.calls)
    expect(len(m.up_calls) == 1 and m.up_calls[0][1] == 0 and len(m.up_calls[0][0]) == 1 and toasts_in(calls) == ['Playing Next'] and vis(m, 'rm_card') == (0, 0)
           and not any(c[:2] == ('navigator_to_with_context', 'playing_page') for c in calls), f'the release: Play Next of the row (upnext_add, one row, after 0), "Playing Next"; no sheet, nothing plays ({m.up_calls}, {toasts_in(calls)})')
    expect(slide(m) != 0 and lifted(m) != m.sv, 'the list scrolls again')
    expect(ease(m) and sw(m) == 0, 'the row eases back and the timer goes')
    fills, texts = frame(m)
    expect(not [f for f in fills if f[0] in (NEXT, FAV)] and next(ox for t, _, _, ox in texts if t == title) == ox0, 'eased back: no band, the row in its place')
    # a short swipe: nothing
    m.up_calls.clear(); m.calls = []
    press(m, 150, y); move(m, 150 + ACT - 1, y); release(m, 150 + ACT - 1, y)
    expect(not m.up_calls and not toasts_in(m.calls) and not any(c[0] == 'navigator_to_with_context' for c in m.calls), f'{ACT - 1} px: nothing is done, nothing plays')
    ease(m)
    # left: Favorite, then Undo Favorite
    m.calls = []
    press(m, 200, y); move(m, 200 - 140, y)
    fills, texts = frame(m)
    band = [f for f in fills if f[0] == FAV]
    lab = [(t, r, st) for t, r, st, _ in texts if t in ('Favorite', 'Undo Favorite')]
    end = O['SG_RAIL_X'] - O['SG_SW_LABEL_X']
    expect(band and band[0][1:4] == (320 - 140, ry, 140) and lab and lab[0][0] == 'Favorite' and lab[0][2] == 'label_row_title' and lab[0][1][0] + lab[0][1][2] - 1 == end,
           f'140 px left: the red band on the right, "Favorite" white, ending left of the rail ({band}, {lab})')
    release(m, 200 - 140, y)
    expect(m.fav_rows and m.fav_rows[0][2] == title and toasts_in(m.calls) == ['Added to Favorites'], f'the release adds the row to the favourites ({m.fav_rows}, {toasts_in(m.calls)})')
    ease(m); m.calls = []
    press(m, 200, y); move(m, 200 - 120, y)
    _, texts = frame(m)
    expect([t for t, _, _, _ in texts if t in ('Favorite', 'Undo Favorite')] == ['Undo Favorite'], 'the same row now reads "Undo Favorite"')
    release(m, 200 - 120, y)
    expect(not m.fav_rows and toasts_in(m.calls) == ['Removed from Favorites'], f'and the release removes it ({toasts_in(m.calls)})')
    ease(m)
    # what never claims
    def unclaimed(what, x0, path, setup=None):
        mm = songs()
        if setup: setup(mm)
        mm.calls = []
        press(mm, x0, y)
        for dx, dy in path: move(mm, x0 + dx, y + dy)
        claimed = slide(mm) == 0 or sw(mm) != 0
        release(mm, x0 + path[-1][0], y + path[-1][1])
        expect(not claimed and not mm.up_calls and not mm.fav_rows, f'{what}: no swipe')
        return mm
    unclaimed('up or down first (then sideways)', 150, [(0, CLAIM), (120, CLAIM)])
    unclaimed('a diagonal (as far down as sideways)', 150, [(30, 20), (120, 70)])
    unclaimed('a press at the left edge (the edge Back\'s)', O['EB_EDGE_PX'] - 1, [(120, 0)])
    unclaimed('a press on the "..."', 252, [(-120, 0)])
    unclaimed('select mode', 150, [(120, 0)], lambda mm: SG.pick(mm, 'select'))
    # an abort: no act, the list scrolls again
    m = songs(); m.calls = []
    press(m, 150, y); move(m, 150 + 120, y)
    SG.touch(m, 'abort', 150 + 120, SG.SCREEN_Y0 + y, 'sg_on_abort')
    expect(not m.up_calls and slide(m) != 0 and lifted(m) != m.sv and ease(m) and sw(m) == 0, 'an abort: nothing is done, the list scrolls again, the row eases back')
    # the Favourites list (no rail): the label ends SG_SW_LABEL_X from the right edge
    m = songs(plain=True)
    y2 = SG.TOP + 3 * ROW + 30
    press(m, 200, y2); move(m, 200 - 130, y2)
    _, texts = frame(m)
    lab = [(t, r) for t, r, _, _ in texts if t in ('Favorite', 'Undo Favorite')]
    expect(lab and lab[0][1][0] + lab[0][1][2] - 1 == 320 - O['SG_SW_LABEL_X'], f'no rail: the label ends {O["SG_SW_LABEL_X"]} px from the right edge ({lab})')
    SG.touch(m, 'abort', 70, SG.SCREEN_Y0 + y2, 'sg_on_abort')


SECTIONS = [asset_tests, paint_tests, touch_tests, hold_tests, menu_tests, fav_info_tests, source_tests, queue_tests, pin_row_tests, mix_row_tests, star_tests, head_tests, swipe_tests]
