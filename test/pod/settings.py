"""Settings (patch/m1plus.c, tools/pod_pages.py cards pages, tools/pod_settings.py): the built assets against the shared layout model, the deep links into the stock pages, the values read from
the stock state, and the page's refresh. The Library, Now Playing, Home Screen, Developer and Keyboards pages' own behaviour is in test/pod/menu.py, tape.py,
recent.py, home.py and keyboard.py."""
import os, struct
from harness import *   # noqa: F401,F403  (test/patch.py initialises the harness before loading a module)
import mod_icons, pod_ui, pod_settings as ST

pulldown = sibling('pulldown')
UI = os.path.join(WORK, 'rootfs', 'release', 'assets', 'default', 'raw', 'ui')


def page_tree(page): return awtk_ui.parse(open(os.path.join(UI, page.key + '.bin'), 'rb').read())


class SL(pulldown.SM):
    """A cards page as real widget structs (window > list_view > scroll_view > the asset's children, flags from the asset) under demo's own layouter (window_manager_check_and_layout:
    children_layouter_list_view stacks the visible children in child order, ignoring their y), as test/pod/recent.py does for the menu. hide: names of children that start hidden (and
    insensitive: what the payload does with widget_set_visible / widget_set_sensitive)."""

    def __init__(self, page, hide=(), show_all=False):
        super().__init__(True)
        self.page = page
        self.tree = awtk_ui.parse(open(os.path.join(UI, page.key + '.bin'), 'rb').read())
        a_sv = self.tree.find('pod_scrollview')
        self.root = self.win = self.widget(LI_VT, 0, 0, 320, 450)
        self.lv = self.widget(LV_VT, 0, 50, 320, 400, self.root)
        self.sv = sv = self.widget(SV_VT, 0, 0, a_sv.w, 400, self.lv)
        self.zv = self.alloc(0x80); self.u.mem_write(self.zv, bytes(0x80))
        self.kid = {}
        for c in a_sv.children:
            w = self.widget(LI_VT if c.type == 'list_item' else self.zv, 7, 0, c.w, c.h, sv, emitter=True)   # (x and y start wrong: only the layouter can put them right)
            flags = F_ENABLE | (F_VISIBLE if c.get('visible') != 'false' else 0) | (F_SENSITIVE if c.get('sensitive') != 'false' else 0)
            if show_all and c.get('visible') == 'false': flags |= F_VISIBLE | (F_SENSITIVE if c.type == 'list_item' else 0)   # the Equalizer page's rows the payload shows
            if c.name in hide: flags = F_ENABLE
            self.u.mem_write(w + 0x24, struct.pack('<H', flags))
            self.kid[c.name] = w
        self.kids(self.root, [self.lv]); self.kids(self.lv, [sv]); self.kids(sv, [self.kid[c.name] for c in a_sv.children])
        for off, v in ((0x78, a_sv.w), (0x7c, 0), (0xec, 0x615650), (0xf0, pulldown.LV_HOOK), (0xf4, pulldown.PAINT_HOOK)): self.setword(sv + off, v)
        self.u.mem_write(sv + 0x90, bytes([0, 1, 0]))
        speed = self.word(0x75e544); self.setword(sv + 0x88, speed); self.setword(sv + 0x8c, speed)
        for off, v in ((0x7c, 52), (0x84, sv)): self.setword(self.lv + off, v)
        lay = self.alloc(0x1c); self.u.mem_write(lay, bytes(0x1c)); self.setword(lay + 0xc, pulldown.LAYOUTER_VT); self.u.mem_write(lay + 0x1a, bytes([4]))
        self.setword(sv + 0x64, lay)
        self.props[(sv, 'h')] = 400
        self.wm = self.widget(LI_VT, 0, 0, 320, 480); self.kids(self.wm, [self.root])
        self.window = self.root
        self.mark(); self.relayout()

    def box(self, name):
        a = self.kid[name]
        return self.s32(a), self.s32(a + 4), self.s32(a + 8), self.s32(a + 0xc)


def layout_tests(ctx):
    """Every cards page under demo's own layouter, plus the asset against the model."""
    expect, P = ctx.expect, pod_pages
    pages = [p for p in P.PAGES if p.kind == 'cards']   # (the Equalizer page and its Presets page, cards pages whose rows keep fixed numbers: test/pod/peq.py asset_tests)
    expect([p.key for p in pages] == ['m1plus_settings', 'm1plus_library', 'm1plus_homeset', 'm1plus_developer', 'm1plus_npset', 'm1plus_keyboards', 'm1plus_tapetheme', 'm1plus_about', 'm1plus_vinylrec', 'm1plus_vinyltheme', 'm1plus_cache', 'm1plus_files', 'm1plus_background', 'm1plus_accent', 'm1plus_appearance', 'm1plus_podcastregion', 'm1plus_battery', 'm1plus_chargelimit', 'm1plus_batthist', 'm1plus_idleview', 'm1plus_lockscreen', 'm1plus_lockstyle', 'm1plus_nextalbum', 'm1plus_display', 'm1plus_lighttime', 'm1plus_ledlight', 'm1plus_keyspower', 'm1plus_keylock', 'm1plus_shutdown', 'm1plus_listenbrainz', 'm1plus_lastfm', 'm1plus_scrobbling', 'm1plus_playset', 'm1plus_psmode', 'm1plus_psmem', 'm1plus_psgain', 'm1plus_psrg', 'm1plus_psfilter', 'm1plus_psdsd', 'm1plus_psusb', 'm1plus_psmaxvol', 'm1plus_psbootvol', 'm1plus_psbal', 'm1plus_lyrsize', 'm1plus_podcastsettings', 'm1plus_podcastdirectory', 'm1plus_rgbtheme', 'm1plus_artistsplit', 'm1plus_psxfeed', 'm1plus_language', 'm1plus_datetime', 'm1plus_timezone', 'm1plus_dtdate', 'm1plus_dttime', 'm1plus_dtyear', 'm1plus_dtmonth', 'm1plus_dtday', 'm1plus_dthour', 'm1plus_dtminute', 'm1plus_sleeptimer', 'm1plus_general', 'm1plus_netservice', 'm1plus_wifitransfer', 'm1plus_btcodec', 'm1plus_psvolume', 'm1plus_psoutput', 'm1plus_volume', 'm1plus_libupdate', 'm1plus_genresplit', 'm1plus_cardrun', 'm1plus_psxfade', 'm1plus_plcover', 'm1plus_cfstart', 'm1plus_tapwake', 'm1plus_dispmode', 'm1plus_npcentre', 'm1plus_vulightstyle', 'm1plus_savedviews', 'm1plus_cfset', 'm1plus_listens', 'm1plus_lsrank', 'm1plus_pslolevel', 'm1plus_saverauto', 'm1plus_lowarn'],
           'the one place that lists every cards page, in order: Settings, Library, Home Screen, Developer, Now Playing, Keyboards, the three pickers, About, Cache, Settings Files, the Background picker, the Accent picker, Appearance and the Podcast Region picker, Equalizer, Battery, the Charge Limit picker, the Idle Display picker, the Lock Screen page, the Player Style picker, the Continue Playing picker, the Display page and its Screen Timeout and LED Light pickers, the Buttons & Power page and its Button Lock and Auto-Shutdown pickers, the ListenBrainz, Last.fm and Scrobbling pages, and the Playback Settings page, its seven pickers and the three loudness pages, then the Lyrics Text Size picker, then the Podcasts page and the Podcast Directory picker, then the Theme picker and the Crossfeed picker, then the Language picker, then the Date & Time pages and their pickers, then the Sleep Timer page the General page, then the Network Services and Wi-Fi Transfer pages, then the Audio Codec picker, the two Playback Settings sub-pages, the Volume page, the Update Library page, Split Genres, the Card Script page, then the Cover Flow page of Library, then the Listening Stats page and its Most Played ranking, then the Line Out Level picker, then Battery Saver\'s Auto Turn-On picker, then the Line Out warning (no rows: painted in code)')
    expect(mod_icons.CARD_PIECE == {'ROW_W': ST.ROW_W, 'ROW_H': ST.ROW_H, 'CARD_X': ST.CM, 'CARD_W': ST.CARD_W, 'CARD_R': ST.CARD_R, 'FILL': (0x1C, 0x1C, 0x1E), 'LIT': (0x2C, 0x2C, 0x2E)}
           and ST.CARD_RGB == '#1C1C1E' and ST.PRESSED_RGB == '#2C2C2E', 'the pieces\' geometry in tools/mod_icons.py is the layout model\'s')
    expect(mod_icons.CARD_TALL == ST.LIB_ROW_H == 60 and ST.piece_images('top', tall=True) == ('pod_cdl_top', 'pod_cdl_top_down') and ST.piece_images('mid') == ('pod_cd_mid', 'pod_cd_mid_down')
           and mod_icons.CARD_TALL_IMAGES == [f'pod_cdl_{p}{d}' for p in mod_icons.CARD_PIECES for d in ('', '_down')] and ST.row_h(P.PEQLIB_ROW) == 60 and ST.row_h(P.PEQ_PRESET) == ST.ROW_H and ST.item_h(P.PEQLIB_ROW) == 60,
           'the Presets page\'s rows are 60 px with the tall pod_cdl_* pieces; every other row 52')
    for page in pages:
        prows = [x for x in page.layout if isinstance(x, P.Row)]
        t = page_tree(page)
        lv = next(w for w in t.walk() if w.type == 'list_view')
        sv = lv.children[0]
        placed, end = ST.layout(page.layout)
        kinds = ST.pieces(page.layout)
        expect((lv.x, lv.y, lv.w, lv.h) == (0, 50, 320, 400) and sv.w == 310 and sv.name == 'pod_scrollview' and any(c.name == 'scroll_bar_m' for c in lv.children),
               f'{page.key}: the stock list (50 .. 450, scroll_view 310 wide and its scroll bar)')
        expect(not [c for c in sv.children if c.name.startswith('pod_card')] and all(c.w == ST.LIST_W for c in sv.children), f'{page.key}: no card views: the scroll_view holds only the items of the column')
        # the asset's own order, names and heights are the model's column
        names = []
        n_h = n_n = n_g = n_r = n_b = n_hi = 0
        for it, y in placed:
            if it == ST.TOP: names.append(('pod_top', y, ST.CM))
            elif it == ST.END: names.append(('pod_end', y, ST.END_H))
            elif it is P.GAP: names.append((f'pod_gap{n_g}', y, ST.GAP_H)); n_g += 1
            elif isinstance(it, P.Hdr): names.append((f'pod_sec{n_h}', y, ST.HDR_H)); n_h += 1
            elif isinstance(it, P.Note): names.append((f'pod_note{n_n}', y, ST.item_h(it))); n_n += 1
            elif isinstance(it, P.Hero): names.append(('pod_hero', y, ST.hero_h(it))); n_n += 1   # (its description is numbered as a note)
            elif isinstance(it, P.BigCard): names.append((f'pod_big{n_b}', y, ST.BIG_H)); n_b += 1
            elif isinstance(it, P.QrCard): names.append(('pod_qr', y, ST.item_h(it)))   # in its Hero's place (the same y): the payload shows one of the two
            elif isinstance(it, P.QrPill): names.append(('pod_qrpill', y, ST.PILL_ITEM_H))
            elif isinstance(it, P.Brightness): names.append(('pod_bright', y, ST.ROW_H))   # the Display page's brightness card: a row's height
            elif isinstance(it, P.VolCard): names.append(('pod_vsval' if it.part == 'value' else 'pod_vsctl', y, ST.ROW_H))   # the loudness pages' cards: a row's height
            elif isinstance(it, P.XfadeCard): names.append(('pod_xfcard', y, ST.XFADE_H))   # the Crossfade page's duration card and the gap under it
            elif isinstance(it, P.CoverCard): names.append(('pod_cover', y, ST.COVER_ITEM_H))   # the Cover page's thumbnail card
            elif isinstance(it, P.VolumeCard): names.append(('pod_volume', y, ST.VOLUME_ITEM_H))   # the Volume page's card: three rows high and the gap under it
            elif isinstance(it, (P.HistChart, P.HistSummary)): names.append((f'pod_hist{n_hi}', y, ST.item_h(it))); n_hi += 1   # Battery History's Since Last Charge card and charts
            elif isinstance(it, P.BigTitle): names.append(('pod_title', y, ST.TITLE_ITEM_H))   # a large title in place of the top spacer (Listening Stats)
            elif isinstance(it, P.LsHead): names.append(('pod_lshead', y, ST.LS_HEAD_H))   # Listening Stats' head, chart and Most Played rows
            elif isinstance(it, P.LsChart): names.append(('pod_lschart', y, ST.LS_CHART_H))
            elif isinstance(it, P.LsRow): names.append((f'pod_lsrow{it.kind}', y, ST.LS_ROW_H))
            elif isinstance(it, P.LkHead): names.append(('pod_lkhead', y, ST.LK_HEAD_H))   # its ranking page's head and rows
            elif isinstance(it, P.LkList): names.append(('pod_lklist', y, ST.LK_ROW_H))
            else: names.append((f'pod_row{n_r}', y, ST.row_h(it))); n_r += 1
        expect([(c.name, c.y, c.h) for c in sv.children] == names, f'{page.key}: the scroll_view\'s children are the model\'s column in display order, each as high as the model says (asset y = the stacked y)')
        # demo's own layouter on the structs
        swap = [n for n in names if n[0] == 'pod_qr']   # (a QR code and its Hero are never shown together: the column is checked with the Hero, then with the code in its place)
        if swap:
            hero = next(n for n in names if n[0] == 'pod_hero')
            mq = SL(page, hide=('pod_hero',), show_all=True)
            expect(mq.box('pod_qr')[1:4:2] == (hero[1], hero[2]) and swap[0][1:] == hero[1:] and mq.vh() == end, f'{page.key}: with the code shown and the hero hidden, demo\'s layouter puts the code at the hero\'s y, as high, and nothing else moves')
            names = [n for n in names if n[0] != 'pod_qr']
        m = SL(page, hide=tuple(n[0] for n in swap), show_all=True)
        got =[(n, ) + m.box(n) for n, _, _ in names]
        expect(all((x, y, h) == (0, ey, eh) for (n, x, y, w, h), (_, ey, eh) in zip(got, names)), f'{page.key}: demo\'s layouter puts every child at x 0 and the model\'s y with its own height ({[(g[0], g[2]) for g, (_, ey, _) in zip(got, names) if g[2] != ey][:3]})')
        widths = {w for _, _, _, w, _ in got}
        expect(widths <= {ST.ROW_W, ST.LIST_W}, f'{page.key}: every child gets the list width ({sorted(widths)}), which the 320 px pieces cover')
        expect(m.vh() == end and m.vh() == sum(h for _, _, h in names), f'{page.key}: virtual_h {m.vh()} is the model\'s end {end}')
        # the rows, their pieces, glyphs, accessories, hairlines; the headers and notes
        rows = [c for c in sv.children if c.type == 'list_item']
        expect(len(rows) == len(prows) and [c.name for c in rows] == [f'pod_row{i}' for i in range(len(rows))], f'{page.key}: one list_item per row, pod_row0 ..')
        glass = page is P.VOLUME_PAGE   # (the Volume page is drawn for its glass: tools/pod_ui.py glass_page)
        for n, it in enumerate(prows):
            r, kind = rows[n], P.row_kind(it)
            last = kinds[n] in ('single', 'bot')
            swatch = it.action in (P.ACT_ACCENTSET, P.ACT_LEDSET)   # the Accent and LED Light pickers' rows: a round swatch where a glyph goes (pod_swatch)
            has_icon = swatch or (kind not in ('check', 'info', 'preset', 'theme', 'delete', 'plain') and it.action not in (P.ACT_CCLIST, P.ACT_SFOLD, P.ACT_REGION, P.ACT_PCDIR, P.ACT_RGBROW, P.ACT_LEDFOLLOW, P.ACT_RGBVOLUME, P.ACT_RGBREMINDERS, P.ACT_RGBVU, *P.ASSEP_ACTIONS, *P.GSSEP_ACTIONS, *P.NOGLYPH_ACTIONS, P.ACT_PEQ_PRESETS, P.ACT_PEQ_TENBAND, P.ACT_PEQ_PICKS))
            lab = next(c for c in r.children if c.name == f'pod_label{n}')
            lx, lw = ST.label_box(kind, has_icon)
            if kind == 'theme': lw = pod_ui.RGB_STRIP_X - pod_ui.RGB_STRIP_GAP - lx   # the LED Themes page: the title ends before the theme's strip
            if it.action == P.ACT_PEQ_PICK and it.label: lw = ST.curve_box()[0] - ST.VALUE_LABEL_GAP - lx   # the 10-Band EQ row's grey curve name
            normal, down = ST.piece_images(kinds[n], ST.row_h(it) != ST.ROW_H)
            if glass: normal, down = (i.replace('pod_cd_', 'pod_cdg_') for i in (normal, down))
            expect((r.x, r.h) == (0, ST.row_h(it)) and r.get('style') == 'list_item_style' and (lab.x, lab.w) == (lx, lw) and lab.get('style') == 'srlabel_leftwhite21_style'
                   and r.get('style:normal:bg_image') == normal and r.get('style:pressed:bg_image') == down and r.get('style:normal:bg_image_draw_type') == 'default'
                   and r.get('style:normal:bg_color') == '#00000000', f'{page.key}:{it.label}: the {kinds[n]} piece of its card (lit when pressed), the label box from x {lx} to {lx + lw}')
            ic = [c for c in r.children if c.name in ('pod_icon', 'pod_swatch')]
            expect(bool(ic) == has_icon and (not ic or ((ic[0].x, ic[0].y, ic[0].w, ic[0].h) == (ST.ICON_X, ST.ICON_Y, 24, 24) and ic[0].get('sensitive') == 'false'
                                                         and ic[0].name == ('pod_swatch' if swatch else 'pod_icon')
                                                         and ic[0].get('image') == ((mod_icons.LED_SWATCHES[it.arg] if it.action == P.ACT_LEDSET else f'pod_sw{it.arg}') if swatch else mod_icons.card_name(mod_icons.CARD_GLYPHS[it.label])))), f'{page.key}:{it.label}: the 20 px glyph (or the swatch) in its 24 px image, or none on a picker row')
            hair = [c for c in r.children if c.name == 'pod_hair']
            expect(bool(hair) == (not last) and (not hair or ((hair[0].x, hair[0].y, hair[0].w, hair[0].h) == (lx, ST.row_h(it) - 1, ST.CM + ST.CARD_W - lx, 1) and hair[0].get('sensitive') == 'false'
                                                              and hair[0].get('style:normal:bg_color') == (pod_ui.GLASS_LINE if glass else ST.CARD_HAIR_RGB))), f'{page.key}:{it.label}: a hairline from the label to the card\'s edge, none on the last row')
            chev = [c for c in r.children if c.name == 'pod_chevron']
            expect(bool(chev) == (kind in ('link', 'value')) and (not chev or (chev[0].x, chev[0].y, chev[0].w, chev[0].h) == ST.accessory('chevron')), f'{page.key}:{it.label}: the chevron on links and values')
            sw = [c for c in r.children if c.name == f'pod_switch{n}']
            expect(bool(sw) == (kind == 'switch') and (not sw or (sw[0].x, sw[0].y, sw[0].w, sw[0].h) == ST.accessory('switch') and sw[0].get('sensitive') == 'false'), f'{page.key}:{it.label}: the stock switch on switches')
            ck = [c for c in r.children if c.name == f'pod_check{n}']
            expect(bool(ck) == (kind in ('check', 'preset', 'theme')) and (not ck or ((ck[0].x, ck[0].y, ck[0].w, ck[0].h) == ST.accessory('check' if kind in ('check', 'theme') else 'preset_check') and ck[0].get('visible') == 'false' and ck[0].get('sensitive') == 'false')),
                   f'{page.key}:{it.label}: a hidden insensitive check on picker rows (a preset row\'s left of its chevron)')
            vl = [c for c in r.children if c.name == f'pod_value{n}']
            pick = it.action == P.ACT_PEQ_PICK and bool(it.label)   # the Equalizer page's 10-Band EQ row: a curve name before the check
            expect(bool(vl) == (kind in ('value', 'info') or pick) and (not vl or ((vl[0].x, vl[0].w) == (ST.info_box() if kind == 'info' else ST.curve_box() if pick else ST.value_box()) and vl[0].get('sensitive') == 'false' and vl[0].get('style:normal:text_color') == (pod_ui.GLASS_SUB_RGB if glass else ST.GREY)
                                                                 and vl[0].get('style:normal:text_align_h') == 'right')), f'{page.key}:{it.label}: a grey right aligned insensitive value on value and info rows')
            expect(kind != 'info' or ((r.get('sensitive') == 'false') == (it.action != P.ACT_SFDEL) and not chev), f'{page.key}:{it.label}: an info row takes no touch (a Settings Files row is sensitive at build, the payload sets it per file) and has no chevron')
        # a card's pieces: a run of rows is top, mid.., bot; a lone row is single
        expect(all(k in ('single', 'top', 'mid', 'bot') for k in kinds) and all((kinds[i] in ('top', 'mid')) == (kinds[i + 1] in ('mid', 'bot')) for i in range(len(kinds) - 1)),
               f'{page.key}: the pieces make whole cards ({kinds})')
        for item in ('pod_sec', 'pod_note'):
            for v in [c for c in sv.children if c.name.startswith(item)]:
                lab = v.children[0]
                if lab.get('style:normal:text_align_h') == 'center': continue   # a centred note (Note.center): test/pod/netservice.py checks the Wi-Fi Transfer page's
                expect(v.type == 'view' and v.get('sensitive') == 'false' and len(v.children) == 1 and lab.name == v.name + '_t' and lab.x == ST.HDR_X + (lab.type == 'label') * 2 == 21 + (lab.type == 'label') * 2 and ST.HDR_X + ST.HDR_INK == ST.ICON_X + (ST.ICON_PX - ST.GLYPH_PX) // 2 and lab.w == ST.HDR_W - (lab.type == 'label') * 4
                       and lab.get('sensitive') == 'false' and lab.get('style:normal:text_color') == ST.GREY and lab.get('style:normal:text_align_h') == 'left'
                       and int(lab.get('style:normal:font_size')) == (ST.HDR_PX if item == 'pod_sec' else ST.NOTE_PX),
                       f'{page.key}:{v.name}: an insensitive item holding a grey label box at x {ST.HDR_X}, its text ink (+{ST.HDR_INK}) where the row glyphs\' ink starts (x {ST.ICON_X + (ST.ICON_PX - ST.GLYPH_PX) // 2})')
        for v in [c for c in sv.children if c.name.startswith(('pod_top', 'pod_end', 'pod_gap'))]:
            expect(v.get('sensitive') == 'false' and not v.children, f'{page.key}:{v.name}: an insensitive empty spacer')
        fade = [c for c in t.children if c.name == pod_ui.NB_FADE_NAME]
        expect(len(fade) == 1 and fade[0].get('visible') == 'false', f'{page.key}: the navbar fade stays hidden (the first card is 10 px under the bar)')
        nb = next(w for w in t.walk() if w.name == 'btn_backtoplayer')
        expect(nb.get('style:normal:icon') == 'ah_nav_np', f'{page.key}: Now Playing is the round glass (ah_nav_np), not the capsule\'s cap')
        # taps, by demo's own hit test on the laid out page: the middle of a visible row reaches the row, a header, a note, a gap, the spacers reach nothing actionable
        path = os.path.join(UI, page.key + '.bin')
        node_tree = asset_tree(path)
        for n, (x_, y_, w_, h_) in ((n, m.box(n)) for n, _, _ in names):
            nd = node(node_tree, n); nd.x, nd.y, nd.w, nd.h = x_, y_, w_, h_
            if page.kind == 'peq' and n.startswith('pod_row'): nd.flags |= F_VISIBLE | F_SENSITIVE   # the rows the payload shows (the asset starts them hidden)
            if n.startswith('pod_row') and getattr(prows[int(n[7:])], 'start_hidden', 0): nd.flags |= F_VISIBLE | F_SENSITIVE   # a row shown by its switch (Crossfade's Keep Albums Gapless: patch/xfadeset.c)
        mm = Machine()
        for n, y, h in names:
            if y + h > 400: continue   # (below the list's window)
            for x in (30, 160, 290):
                got_path = stock_target(mm, node_tree, x, 50 + y + h // 2)
                if n.startswith('pod_row') and (P.row_kind(prows[int(n[7:])]) != 'info' or page.rows[int(n[7:])].action == P.ACT_SFDEL):
                    expect(n in got_path and not any(c.startswith(('pod_value', 'pod_switch', 'pod_chevron', 'pod_icon', 'pod_check', 'pod_hair')) for c in got_path), f'{page.key}: a tap at x {x} on {n} reaches its list_item ({got_path})')
                elif n == 'pod_bright':   # the Display page's brightness card: the slider takes the touch over its own width; the card (a sensitive view, or stock's hit test would not look into it) has nothing bound
                    expect(got_path[-1] == ('slider_brightness' if x == 160 else 'pod_bright') and not any(c.startswith('pod_row') for c in got_path), f'{page.key}: a tap at x {x} on {n} reaches the slider only over the slider ({got_path})')
                elif n == 'pod_qrpill':   # the Wi-Fi Transfer page's pill: the button over its own width, the item (sensitive, so the button is reached) beside it with nothing bound
                    expect(got_path[-1] == ('pod_qrbtn' if x == 160 else n) and not any(c.startswith('pod_row') for c in got_path), f'{page.key}: a tap at x {x} on {n} reaches the pill only over the pill ({got_path})')
                elif n in ('pod_lshead', 'pod_lschart', 'pod_lsrow0', 'pod_lsrow1', 'pod_lsrow2', 'pod_lkhead', 'pod_lklist'):   # Listening Stats' head, chart and Most Played rows, its ranking page's head and rows: sensitive views the payload takes the touch of (their texts are insensitive labels)
                    expect(got_path[-1] == n and not any(c.startswith('pod_row') for c in got_path), f'{page.key}: a tap at x {x} on {n} reaches the view only ({got_path})')
                elif n == 'pod_cover':   # the Cover page's card: a sensitive view the payload takes the touch of (its names are insensitive labels)
                    expect(got_path[-1] == n and not any(c.startswith('pod_row') for c in got_path), f'{page.key}: a tap at x {x} on {n} reaches the card only ({got_path})')
                elif n == 'pod_volume':   # the Volume page's card: its middle (between the buttons' row and the bar) is the card itself, nothing bound to it
                    expect(got_path[-1] == n and not any(c.startswith('pod_row') for c in got_path), f'{page.key}: a tap at x {x} in the middle of {n} reaches the card only ({got_path})')
                elif n in ('pod_vsval', 'pod_vsctl'):   # the loudness pages' cards: the value card takes the touch itself (its label is insensitive); in the control card the two buttons and the slider take it over their own width
                    sl = next(c.name for c in t.find('pod_vsctl').children if c.type == 'slider')
                    want = n if n == 'pod_vsval' else {30: 'btn_dec', 160: sl, 290: 'btn_add'}[x]
                    expect(got_path[-1] == want and not any(c.startswith('pod_row') for c in got_path), f'{page.key}: a tap at x {x} on {n} reaches {want} ({got_path})')
                else:
                    expect(not any(c.startswith('pod_row') for c in got_path) and got_path[-1] in ('pod_scrollview', 'pod_listview', page.name), f'{page.key}: a tap at x {x} on {n} reaches nothing actionable ({got_path})')
    # the Home Screen page with Daily Mix off: the regen row and its note are hidden (the payload's visible + sensitive), the layouter skips them and nothing else moves
    page = P.HOMESET_PAGE
    regen_i = next(i for i, r in enumerate(page.rows) if r.action == P.ACT_REGEN)
    regen_row, regen_note = f'pod_row{regen_i}', f'pod_note{sum(isinstance(it, P.Note) for it in page.layout) - 1}'
    expect(regen_i == len(page.rows) - 1 and isinstance(page.layout[-1], P.Note) and page.layout[-1].text == 'A new mix the next time Home opens' and page.layout[-2].label == 'Regenerate Daily Mix'
           and page.layout[-3].text == 'Skipped songs back to normal' and regen_note == 'pod_note4', 'Regenerate Daily Mix and its note end the Home Screen page, after Forget Skips and its note (pod_note4, the name the payload hides)')
    full, hid = SL(page),SL(page, hide=(regen_row, regen_note))
    placed, end = ST.layout(page.layout)
    expect(ST.pieces(page.layout)[regen_i] == 'single', 'Regenerate Daily Mix is a card of its own: a single piece, correct whatever its neighbours do')
    keep = [n for n in full.kid if n not in (regen_row, regen_note, 'pod_end')]
    gone = ST.ROW_H + ST.NOTE_H
    expect(keep and all(hid.box(n) == full.box(n) for n in keep) and hid.box('pod_end')[1] == full.box('pod_end')[1] - gone and full.vh() == end and hid.vh() == end - gone,
           'Daily Mix off: the layouter skips the regen row and its note, everything above stays where it was and virtual_h shrinks by their heights (no gap at the end)')
    # and the page opens that way by itself: the payload hides them when no mix can be made, and nothing else
    sm = settings_page_machine(P.HOMESET_PAGE, daily=b'0\n')
    vis = lambda n, f: [c[2] for c in sm.calls if c[0] == f and c[1] == sm.widgets[n]][-1:]
    expect(vis(regen_row, 'widget_set_visible') == [0] and vis(regen_note, 'widget_set_visible') == [0] and vis(regen_row, 'widget_set_sensitive') == [0]
           and not [c for c in sm.calls if c[0] in ('widget_set_visible', 'widget_set_sensitive') and c[1] not in (sm.widgets[regen_row], sm.widgets[regen_note])],
           'with Daily Mix off the page opens with the row and its note hidden and insensitive, and no other widget touched')


def settings_page_machine(page, daily=None, cls=None):
    P = pod_pages
    m = (cls or Machine)()
    m.widgets = {n: 0x30000000 + 0x100 * i for i, n in enumerate(['btn_return', 'btn_backtoplayer'] + [f'pod_note{i}' for i in range(5)] + [f'pod_row{i}' for i in range(len(page.rows))] + [f'pod_switch{i}' for i in range(len(page.rows))] + [f'pod_value{i}' for i in range(len(page.rows))])}
    if daily is not None: m.fs['/mnt/data/m1plus/home-daily-mix'] = daily
    parent = P.PLAYSET_PAGE if page in (P.PSVOLUME_PAGE, P.PSOUTPUT_PAGE) else P.SETTINGS_PAGE   # (the row that opens the page: on Playback Settings' hub for its two sub-pages)
    m.call(PSYMS['on_row'], a0=PSYMS['pod_rows_%d' % P.PAGES.index(parent)] + 12 * next(i for i, r in enumerate(parent.rows) if r.action == P.ACT_PAGE and r.arg == P.PAGES.index(page)), count=3000000)
    return m


def about_tests(ctx):
    """Settings > General > About: our own page, the stock About page's values read the stock way, laid out in sections; the stock page is no longer linked."""
    expect, P = ctx.expect, pod_pages
    A = P.ABOUT_PAGE
    S = P.GENERAL_PAGE
    ab_i = next(i for i, r in enumerate(S.rows) if r.label == 'About')
    expect((S.rows[ab_i].action, S.rows[ab_i].arg) == (P.ACT_PAGE, P.ABOUT_PAGE_INDEX) and A.title == 'About' and A.key == 'm1plus_about' and all(P.row_kind(r) == 'info' for r in A.rows) and [r.label for r in A.rows][:2] == ['M1+ Music', 'Firmware'] and 'Software Update' not in [r.label for r in A.rows]
           and not any(n == 'systemset/about_page' for n, *_ in P.STOCK_PAGES), 'Settings > General > About opens our own page of information rows; the stock About page is not linked')
    sections = [x.text if isinstance(x, P.Hdr) else x.label if isinstance(x, P.Row) else None for x in A.layout]
    expect(sections == ['M1+ Music', 'Firmware', 'Device', 'Model', 'Serial Number', 'Wi-Fi MAC', 'IP Address', 'Storage', 'Capacity', 'Available'], f'the sections: build and firmware, Device, Storage ({sections})')
    names = {r.label: i for i, r in enumerate(A.rows)}

    def open_about(sn=b'', mac=b'', card=False, disk=(0.0, 0.0), net=0, ip=b''):
        m = Machine()
        m.widgets = {n: 0x30000000 + 0x100 * i for i, n in enumerate(['btn_return', 'btn_backtoplayer'] + [f'pod_row{i}' for i in range(len(S.rows))]
                                                                       + [f'pod_value{i}' for i in range(len(A.rows))] + [f'pod_label{i}' for i in range(len(A.rows))])}
        m.u.mem_write(pod.DATA['PRODUCT_SN'][0], sn.ljust(16, b'\0')); m.u.mem_write(pod.DATA['WIFI_MAC'][0], mac.ljust(32, b'\0'))
        m.disk, m.net, m.ip = disk, net, ip
        if card: m.present.add('/tmp/mmc_add')
        m.call(PSYMS['on_row'], a0=PSYMS[f'pod_rows_{P.GENERAL_PAGE_INDEX}'] + 12 * ab_i, count=4000000)
        return m

    utf8 = lambda t: t.encode('latin-1').decode('utf-8')

    def text(m, label):
        t = [c[2] for c in m.calls if c[0] == 'widget_set_text_utf8' and c[1] == m.widgets[f'pod_value{names[label]}']]
        return utf8(t[-1]) if t else None

    m = open_about(b'SN12345678', b'98:b3:ec:00:11:22', True, (119.25, 100.5), 1, b'192.168.1.20')
    got = {k: text(m, k) for k in ('M1+ Music', 'Firmware', 'Model', 'Serial Number', 'Wi-Fi MAC', 'IP Address', 'Capacity', 'Available')}
    import build
    expect(('window_open', A.key) in m.calls and got == {'M1+ Music': build.about(build.TAG), 'Firmware': build.STOCK_VERSION, 'Model': 'Shanling M1 Plus', 'Serial Number': 'SN12345678', 'Wi-Fi MAC': '98:b3:ec:00:11:22',
                                                          'IP Address': '192.168.1.20', 'Capacity': '119.25 GB', 'Available': '100.50 GB'}, f'every value is the stock source\'s ({got})')
    expect(('getDiskMemoryInfo', '/mnt/mmc') in m.calls and ('networkGetIPAddr', 0) in m.calls, 'the card numbers come from getDiskMemoryInfo(/mnt/mmc), the IP from networkGetIPAddr(0, buf)')
    m = open_about()
    expect(not any(c[0] == 'getDiskMemoryInfo' for c in m.calls) and text(m, 'Capacity') == '0.00 GB' and text(m, 'Available') == '0.00 GB' and ('networkGetIPAddr', 0) not in m.calls
           and [text(m, k) for k in ('Serial Number', 'Wi-Fi MAC', 'IP Address')] == ['-', '-', '-'], 'no card (no /tmp/mmc_add) reads 0.00 GB without a statfs, as stock; no connection reads no IP; empty values read -')
    expect(not any(c[0] in ('navigator_to', 'window_open', 'write_int_config', 'open', 'write') for c in m.calls if c != ('window_open', A.key))
           and not [c for c in m.calls if c[0] == 'widget_on' and c[1] in {m.widgets[f'pod_value{i}'] for i in range(len(A.rows))}], 'opening the page only reads')
    # the page's rows are not bound: a tap on one does nothing (the rows are insensitive in the asset too)
    expect(not [k for k in m.bound if k[0] in {m.widgets.get(f'pod_row{i}') for i in range(len(A.rows))}], 'no information row of the page is bound')
    tree = page_tree(A)
    expect(all(tree.find(f'pod_row{i}').get('sensitive') == 'false' for i in range(len(A.rows))), 'every information row is insensitive: not tappable')
    rows_with_value_fit = [c for c in m.calls if c[0] == 'widget_resize' and c[1] == m.widgets[f'pod_label{names["Wi-Fi MAC"]}']]
    expect(rows_with_value_fit, 'the value takes the room its text needs and the row\'s label gets the rest (value_fit)')


def settings_machine(language=None, widths=None, **state):
    """The Settings page opened from the menu's row; state: flag bytes / words written into demo's data before it opens."""
    state = {'WIFI_FLAG': 0, 'BT_FLAG': 0, 'EQ_FLAG': 0, **state}   # (demo's data starts with Wi-Fi on)
    P = pod_pages
    S = P.SETTINGS_PAGE
    m = Machine()
    names = ['btn_return', 'btn_backtoplayer'] + [f'pod_row{i}' for i in range(len(S.rows))] + [f'pod_value{i}' for i, r in enumerate(S.rows) if P.row_kind(r) == 'value']
    names += [f'pod_label{i}' for i in range(len(S.rows))] + [f'pod_switch{i}' for i, r in enumerate(S.rows) if P.row_kind(r) == 'switch']
    m.widgets = {n: 0x30000000 + 0x100 * i for i, n in enumerate(names)}
    if state.pop('shuffle', False): m.fs['/mnt/data/m1plus/playback-shuffle'] = b'1\n'   # Shuffle on (the payload's flag; stock's mode stays 0, 1 or 3)
    for key, v in [(k, v) for k, v in state.items() if k != 'mode']:
        addr = pod.DATA[key][0]
        if key == 'EQ_MODE': m.setword(addr, v)
        else: m.u.mem_write(addr, bytes([v]))
    if 'mode' in state: m.mode = state['mode']
    if language: m.set_language(language)
    if widths: m.has_text, m.text_w = True, {m.widgets[n]: w for n, w in widths.items()}   # (each named widget's text is that many px wide: patch/m1plus.c value_fit)
    m.call(PSYMS['on_row'], a0=PSYMS['pod_rows_0'] + 12 * next(i for i, r in enumerate(P.MENU.rows) if r.action == P.ACT_PAGE and r.arg == P.SETTINGS_PAGE_INDEX), count=3000000)
    return m


def stock_tests(ctx):
    expect, P = ctx.expect, pod_pages
    S = P.SETTINGS_PAGE
    rows = {r.label: i for i, r in enumerate(S.rows)}
    m = settings_machine()
    expect(('window_open', S.key) in m.calls, 'the menu row opens the Settings page')
    # the deep links: a plain navigator_to of the stock page's name (the names stock's own lists call it with: tools/pod.py SETTINGS_PINS)
    want = {'Wi-Fi': 'systemset/wifi_page', 'Bluetooth': 'systemset/bluetooth_page'}
    expect({P.STOCK_PAGES[S.rows[rows[k]].arg][0] for k in want} == set(want.values()),
           'the stock pages the rows open are the ones stock\'s Settings list and Wi-Fi hub open')
    for label, name in want.items():
        m = settings_machine()
        m.click(f'pod_row{rows[label]}')
        opened = [c[1] for c in m.calls if c[0] == 'window_open']
        expect([c for c in m.calls if c[0] == 'navigator_to'] == [('navigator_to', name)] and 'navigator_to_with_context' not in m.names() and opened == (['m1plus_wifi'] if label == 'Wi-Fi' else ['m1plus_bluetooth']),
               f'{label}: our page opens first and (here, an asset without its widgets) hands over to one plain navigator_to("{name}"), no context')
    # (the Home dispatcher's ids 16 and 17 are bound to the two rows: tests/pod/menu.py checks the table)
    expect(len(P.STOCK_PAGES) == 4 and all(r.action == P.ACT_STOCK for r in S.rows if r.label in want) and [r.label for r in S.rows if r.action == P.ACT_STOCK] == list(want),
           'four stock pages; Settings opens two of them by ACT_STOCK rows (Display is our own page, display/settings_tests; Lock Screen > Custom Wallpaper too, lockscreen/setting_tests), the direct rows two (above)')
    expect(not [r for r in P.DEVELOPER_PAGE.rows if r.action in (P.ACT_STOCK, P.ACT_HOME)], 'no Developer row is a stock page or opens stock\'s list (All System Settings is on the Settings root)')
    # The direct rows: each page by the plain navigator_to name read from the stock image at the string stock's own list or hub passes (STOCKROWS_PINS), no context
    G = P.GENERAL_PAGE
    gi = {r.label: i for i, r in enumerate(G.rows)}
    # (USB Mode and SyncLink are General's former rows: now on Playback Settings > Output and Network Services; Back returns to the page the row is on)
    homes = {'USB Mode': P.PSOUTPUT_PAGE, 'SyncLink': P.NETSERVICE_PAGE}
    for label, at in (('USB Mode', 0x74e400), ('SyncLink', 0x74d268)):
        H = homes[label]
        hi = [r.label for r in H.rows].index(label)
        m = settings_page_machine(H); m.calls = []
        m.click(f'pod_row{hi}')
        name = P.STOCK_PAGES[H.rows[hi].arg][0]
        expect(label not in gi and H.rows[hi].action == P.ACT_STOCK and name == m.read_cstr(at) and [c for c in m.calls if c[0] == 'navigator_to'] == [('navigator_to', name)] and 'navigator_to_with_context' not in m.names(),
               f'{H.title} > {label}: one plain navigator_to("{name}"), the string stock\'s own caller loads, no context; no row on General')
    m = settings_machine()
    m.click(f'pod_row{rows["Equalizer"]}')
    expect(('window_open', P.PEQ_PAGE.key) in m.calls and 'navigator_to' not in m.names(), 'Equalizer opens our Equalizer page (ACT_PEQ), not stock\'s')
    # the values: the stock state, by the stock keys
    def value(m, label):
        keys = [c[2] for c in m.calls if c[0] == 'widget_set_tr_text' and c[1] == m.widgets[f'pod_value{rows[label]}']]
        return keys[-1] if keys else None
    m = settings_machine()
    expect([value(m, k) for k in ('Wi-Fi', 'Bluetooth', 'Equalizer')] == ['Off', 'Off', 'Off'], f'nothing on: Off, Off, EQ Off ({[value(m, k) for k in ("Wi-Fi", "Bluetooth", "Equalizer")]})')
    m = settings_machine(WIFI_FLAG=1, BT_FLAG=1, mode=3, EQ_FLAG=1, EQ_MODE=4)
    expect([value(m, k) for k in ('Wi-Fi', 'Bluetooth', 'Equalizer')] == ['On', 'On', 'Flat'], 'Wi-Fi and Bluetooth on, the 10-Band EQ on (no record: its curve, Flat)')
    expect(not any(c[0] in ('write_int_config', 'mclSetPlayMode', 'write') or (c[0] == 'open' and c[2] != 0) for c in settings_machine().calls), 'opening the page reads state and writes nothing (the Light Mode value reads its file)')
    # a value that changed since the page showed it comes up softly (patch/m1plus.c value_shown, m1_soft_from); the first fill and an unchanged refresh are at once
    m = settings_machine()
    wv, ev = m.widgets[f'pod_value{rows["Wi-Fi"]}'], m.widgets[f'pod_value{rows["Equalizer"]}']
    fades = lambda: [c[1] for c in m.calls if c[0] == 'widget_set_opacity' and c[2] == O['M1_SOFT_CHANGE_A']]
    expect(not fades(), 'the first fill: no fade')
    m.call(PSYMS['pod_page_refresh'], a0=P.PAGES.index(P.SETTINGS_PAGE), count=4000000)
    expect(not fades(), 'a refresh with nothing changed: no fade')
    m.u.mem_write(pod.DATA['WIFI_FLAG'][0], b'\x01')
    m.call(PSYMS['pod_page_refresh'], a0=P.PAGES.index(P.SETTINGS_PAGE), count=4000000)
    expect(fades() == [wv] and value(m, 'Wi-Fi') == 'On' and ev not in fades(), f'Wi-Fi turned on: only its value fades up from part-clear ({fades()})')
    # the value takes the room its text needs: the box is moved and resized, and the label gets the rest (patch/m1plus.c value_fit)
    m = settings_machine()
    vi = rows['Equalizer']
    expect(any(c[0] == 'widget_resize' and c[1] == m.widgets[f'pod_label{vi}'] for c in m.calls) and any(c[0] == 'widget_move' and c[1] == m.widgets[f'pod_value{vi}'] for c in m.calls), 'value_fit moves the value box and resizes the row\'s label')
    # a long value (a preset's file name) takes the ellipsis, not the label: the label keeps its whole text, the value keeps at least VALUE_KEEP
    import pod_settings as ST
    right = ST.value_box()[0] + ST.VALUE_W
    for lw, vw, want in ((115, 200, right - ST.VALUE_LABEL_GAP - ST.TEXT_X - 117), (40, 200, ST.VALUE_MAX), (78, 30, 36), (230, 200, ST.VALUE_KEEP)):   # (Italian's Equalizzatore at 21 px; English's EQ-short label; a short value; a label too long to keep whole)
        m = settings_machine(widths={f'pod_label{vi}': lw, f'pod_value{vi}': vw})
        got = [c[2] for c in m.calls if c[0] == 'widget_resize' and c[1] == m.widgets[f'pod_value{vi}']]
        expect(got == [want], f'a {lw} px label and a {vw} px value: the value box is {want} px ({got})')

    # coming back to the page (a stock page may have changed the state) shows it again
    m = settings_machine()
    fg = [(k, v) for k, v in m.bound.items() if k[1] == O['EVT_WINDOW_TO_FG']]
    expect(len(fg) == 1, 'the page binds its foreground event')
    m.u.mem_write(pod.DATA['WIFI_FLAG'][0], b'\x01')
    (w, ev), (fn, ctx_) = fg[0]
    m.calls = []; m.call(fn, a0=ctx_, a1=0, count=3000000)
    expect(value(m, 'Wi-Fi') == 'On', 'back in front: Wi-Fi On, read again')


def general_tests(ctx):
    """Settings > General: About and Software Update, Date & Time and Language, and backup actions."""
    expect, P = ctx.expect, pod_pages
    S, G = P.SETTINGS_PAGE, P.GENERAL_PAGE
    lay = [x.label if isinstance(x, P.Row) else x for x in S.layout]
    gi = lay.index('General')
    expect(lay[gi - 1] is P.GAP and lay[gi + 1:gi + 5] == ['Display', 'Appearance', 'Buttons & Power', 'Battery'] and lay[gi + 5] is P.GAP and lay[-2:] == ['All System Settings', 'Developer'] and lay[-3] is P.GAP and not any(isinstance(x, P.Hdr) and x.text == 'System' for x in S.layout),
           'Settings: a card of General, Display, Appearance, Buttons & Power, Battery (no System header), then a card of All System Settings and Developer')
    r = S.rows[[x.label for x in S.rows].index('General')]
    expect((r.action, r.arg, P.row_kind(r)) == (P.ACT_PAGE, P.GENERAL_PAGE_INDEX, 'link') and P.PAGES[113] is G
           and (G.key, G.title) == ('m1plus_general', 'General'), 'the General row is a link to m1plus_general, its place in the page order')
    expect([(x.label, x.action, x.arg) for x in G.rows] == [('About', P.ACT_PAGE, P.ABOUT_PAGE_INDEX), ('Software Update', P.ACT_UPDATE, 0), ('Date & Time', P.ACT_PAGE, P.DATETIME_PAGE_INDEX),
                                                              ('Language', P.ACT_LANG, P.LANGUAGE_PAGE_INDEX), ('Back Up Settings', P.ACT_SETTINGS_BACKUP, 0),
                                                              ('Restore Settings', P.ACT_SETTINGS_BACKUP, 1)]
           and [P.row_kind(x) for x in G.rows] == ['link', 'link', 'link', 'value', 'action', 'action'] and G.layout[2] is P.GAP and isinstance(G.layout[5], P.Note) and G.layout[6] is P.GAP
           and not any(x.label in ('USB Mode', 'SyncLink', 'Firmware Update', 'Regulatory', 'Format Storage', 'Reset', 'All System Settings') for x in G.rows),
           'the General page puts the backup and restore actions in a separate card; stock settings remain on the Settings root')
    m = settings_page_machine(G)
    expect(('window_open', G.key) in m.calls, 'the Settings row opens the General page')
    vals = [c[2] for c in m.calls if c[0] == 'widget_set_tr_text' and c[1] == m.widgets['pod_value3']]
    expect(vals, 'the Language value is filled on the General page')


def backup_tests(ctx):
    """The real General rows back up validated preferences and restore only the allowlist."""
    expect = ctx.expect
    m = settings_page_machine(pod_pages.GENERAL_PAGE)
    backup = '/mnt/mmc/.m1plus/settings-backup'
    prefix = '/mnt/data/m1plus/'
    background, accent, albums = [prefix + n for n in ('appearance-background', 'appearance-accent', 'albums-view')]
    mono, password = prefix + 'playback-mono', '/mnt/mmc/.m1plus/subsonic.ini'
    m.fs.update({background: b'1\n', accent: b'12\n', mono: b'1\n', password: b'private'})
    m.click('pod_row4')
    expect(backup not in m.fs and any(c[0] == 'confirm' for c in m.calls), 'declining backup writes nothing')
    m.confirm_yes = True
    m.click('pod_row4')
    saved = m.fs.get(backup, b'')
    expect(saved.startswith(b'M1SB8') and ('rename', backup + '.tmp', backup) in m.calls
           and toasts(m) == ['Settings backup saved to the card'], 'backup commits atomically through the General row')
    m.fs.update({background: b'0\n', accent: b'2\n', albums: b'0\n', mono: b'0\n', password: b'new password'})
    m.fs[backup] = saved[:-1]
    m.click('pod_row5')
    expect(m.fs[background] == b'0\n' and toasts(m) == ["Can't read the settings backup"], 'truncated backup leaves settings alone')
    m.fs[backup] = saved
    m.on_confirm = lambda machine: machine.fs.update({backup: saved[:-1]})
    m.click('pod_row5')
    expect(m.fs[background] == b'0\n' and toasts(m) == ["Can't read the settings backup"], 'backup replaced during confirmation is revalidated')
    m.on_confirm = None
    m.fs[backup] = saved
    m.fail.add(('write', accent + '.tmp'))
    m.click('pod_row5')
    expect(m.fs[background] == b'0\n' and m.fs[accent] == b'2\n'
           and toasts(m) == ['Restore failed. Previous settings kept.'], 'a failed restore rolls back earlier successful replacements')
    m.fail.clear()
    m.click('pod_row5')
    expect(m.fs[background] == b'1\n' and m.fs[accent] == b'12\n' and albums not in m.fs
           and m.fs[mono] == b'1\n' and m.fs[password] == b'new password'
           and toasts(m) == ['Settings restored. Restart to apply.'], 'restores values and defaults (Mono Audio since format 5) while preserving credentials')
    m.card_mounted = False
    m.click('pod_row4')
    expect(toasts(m) == ['Storage unavailable'] and not any(c[0] in ('write', 'rename') for c in m.calls),
           'an unmounted SD card cannot receive a backup on internal flash')


class LampMachine(Machine):
    """Stock's lamp refresh (reset_atmosphereled_rgb) returns at once; the call is logged with the mode byte as it is then."""

    def _hook(self, u, address, size, _):
        if self.handlers.get(address) != 'reset_atmosphereled_rgb': return super()._hook(u, address, size, _)
        self.calls.append(('reset_atmosphereled_rgb', self.u.mem_read(pod.DATA['LED_MODE'][0], 1)[0]))
        u.reg_write(UC_MIPS_REG_V0, 0); u.reg_write(UC_MIPS_REG_PC, u.reg_read(UC_MIPS_REG_RA))


def backup_led_tests(ctx):
    """Format 2 adds LED Light (the files and stock's lamp byte), format 3 the Home sections' order, the Listening Stats card and Auto-Delete Played,
    format 4 the VU view; an unreadable setting is skipped, and format 3, 2 and 1 backups still restore."""
    expect = ctx.expect
    m = settings_page_machine(pod_pages.GENERAL_PAGE, cls=LampMachine)
    m.confirm_yes = True
    backup, prefix = '/mnt/mmc/.m1plus/settings-backup', '/mnt/data/m1plus/'
    background = prefix + 'appearance-background'
    dyn, custom, opts, vu = [prefix + n for n in ('led-dynamic', 'led-custom', 'led-dynamic-options', 'led-vu-style')]
    order, stats, pcdel, view = [prefix + n for n in ('home-sections', 'home-listening-stats', 'podcast-delete-played', 'vu-view')]
    lamp = pod.DATA['LED_MODE'][0]
    m.fs.update({background: b'1\n', dyn: b'4\n', opts: b'10\n', vu: b'12\n', order: b'rld\n', stats: b'0\n', view: b'=\n'})
    m.u.mem_write(lamp, b'\x00')
    m.click('pod_row4')
    saved = m.fs.get(backup, b'')
    body = saved[5:5 + 42]   # (format 4's records; format 5's follow)
    expect(saved.startswith(b'M1SB8') and len(saved) > 5 + 42 + 4 and toasts(m) == ['Settings backup saved to the card']
           and list(body[33:38]) == [4, 255, 0b101, 12, ord('0')],
           'format 2 saves the theme, no custom mode, the options (an old two-digit record reads VU Light on), the VU style and the lamp byte')
    expect(list(body[38:41]) == [3, ord('0'), 255], 'format 3 saves the sections\' order by its index, the Listening Stats card and an absent Auto-Delete Played')
    expect(body[41] == ord('='), 'format 4 saves the VU view (Cream, landscape, the drag pointer off)')
    m.fs.update({dyn: b'0\n', custom: b'2\n', opts: b'000\n', vu: b'3\n', order: b'drl\n', stats: b'1\n', pcdel: b'1\n', view: b'0\n'})
    m.u.mem_write(lamp, b'\x01')
    m.click('pod_row5')
    expect(m.fs[dyn] == b'4\n' and custom not in m.fs and m.fs[opts] == b'101\n' and m.fs[vu] == b'12\n'
           and m.u.mem_read(lamp, 1)[0] == 0 and any(c[0] == 'write_int_config' for c in m.calls)
           and toasts(m) == ['Settings restored. Restart to apply.'], 'restore puts back every LED Light file and stock\'s lamp mode')
    expect(m.fs[order] == b'rld\n' and m.fs[stats] == b'0\n' and pcdel not in m.fs and m.fs[view] == b'=\n', 'restore puts back the VU view and writes the sections\' order text and removes an Auto-Delete Played the backup did not have')
    m.fs[order] = b'rldacy\n'   # Album of the Day (a) is newer than the table of orders: the five older sections' order is kept, and restored whole
    m.click('pod_row4')
    idx = m.fs.get(backup, b'')[5 + 38]
    m.fs[order] = b'drl\n'
    m.click('pod_row5')
    expect(m.fs[order] == b'rldcy\n' and toasts(m) == ['Settings restored. Restart to apply.'],
           f'a six-letter order is backed up as the order of the five older sections ({idx}) and restored with all five letters (Album of the Day then takes its default place) ({m.fs[order]!r})')
    m.fs[order] = b'rrl\n'
    m.click('pod_row4')
    expect(m.fs.get(backup, b'')[5 + 38] == 254 and toasts(m) == ['Backup saved. Some settings could not be read and were skipped.'],
           'an order that is not one of the six is skipped')
    m.fs[order] = b'rld\n'
    m.fs[background] = b'9\n'
    m.click('pod_row4')
    skipped = m.fs.get(backup, b'')
    expect(skipped[5] == 254 and toasts(m) == ['Backup saved. Some settings could not be read and were skipped.'],
           'an unreadable setting is skipped, not a failed backup')
    m.fs[background] = b'2\n'
    m.click('pod_row5')
    expect(m.fs[background] == b'2\n' and toasts(m) == ['Settings restored. Restart to apply.'], 'a skipped setting is left as it is on restore')
    def sign(data):
        h = 2166136261
        for c in data: h = ((h ^ c) * 16777619) & 0xffffffff
        return data + struct.pack('<I', h)
    m.fs[backup] = sign(b'M1SB3' + bytes([ord('1')]) + body[1:41])
    m.fs.update({background: b'0\n', view: b'2\n'})
    m.click('pod_row5')
    expect(m.fs[background] == b'1\n' and m.fs[view] == b'2\n' and toasts(m) == ['Settings restored. Restart to apply.'], 'a format 3 (1.19.0) backup still restores and leaves the VU view alone')
    for old, n in ((b'M1SB2', 38), (b'M1SB1', 33)):
        m.fs[backup] = sign(old + bytes([ord('1')]) + body[1:n])
        m.fs.update({background: b'0\n'})
        m.click('pod_row5')
        expect(m.fs[background] == b'0\n' and toasts(m) == ["Can't read the settings backup"], f'a {old.decode()} backup (before 1.19.0) is refused and changes nothing')
    m.fs[backup] = sign(b'M1SB3' + body[:38] + bytes([150, ord('0'), 255]))
    m.click('pod_row5')
    expect(toasts(m) == ["Can't read the settings backup"], 'a format 3 backup with an order index past the 150 (six of three letters, 24 of four, 120 of five) is refused')
    m.fs[backup] = sign(b'M1SB4' + body[:41] + b'@')
    m.click('pod_row5')
    expect(toasts(m) == ["Can't read the settings backup"], 'a format 4 backup with a VU view past the sixteen is refused')
    m.fs[backup] = sign(b'M1SB4' + bytes([ord('1')]) + body[1:42])
    m.fs.update({background: b'0\n', view: b'2\n'})
    m.click('pod_row5')
    expect(m.fs[background] == b'1\n' and m.fs[view] == b'=\n' and toasts(m) == ['Settings restored. Restart to apply.'], 'a format 4 (1.27.0) backup still restores')


def backup_v5_tests(ctx):
    """Format 5: format 4's records, then the one-character switches and pickers added (Playback, Scrobbling, Keyboards ...), then the text records (Main Menu, Control Center tiles,
    Podcast Region, the two split settings, the EQ records): each text saved and restored only when its own reader takes it; what stays out (charging, Battery Saver, Line Out Level,
    Bluetooth, Wi-Fi networks) stays as it is."""
    expect = ctx.expect
    m = settings_page_machine(pod_pages.GENERAL_PAGE)
    m.confirm_yes = True
    backup, d = '/mnt/mmc/.m1plus/settings-backup', '/mnt/data/m1plus/'
    ins = {'playback-crossfade': b'g\n', 'playback-crossfeed': b'2\n', 'keyboard-french': b'1\n', 'nowplaying-idle': b'4\n', 'scrobble-server': b'0\n', 'double-tap-wake': b'1\n', 'list-scroll-original': b'0\n', 'home-swipe': b'0\n', 'podcasts-sort': b'b\n',
           'home-menu': b'0123-45\n', 'pulldown-tiles': b'0123\n', 'podcast-region': b'GB\n', 'library-artist-split': b'm37\n', 'library-genre-split': b'1\n'}
    keep_out = {'battery-saver': b'1\n', 'battery-charge-limit': b'1\n', 'playback-line-out-level': b'2\n', 'bluetooth-sync-volume': b'1\n'}
    for k, v in {**ins, **keep_out}.items(): m.fs[d + k] = v
    m.click('pod_row4')
    saved = m.fs.get(backup, b'')
    expect(saved.startswith(b'M1SB8') and toasts(m) in (['Settings backup saved to the card'], ['Backup saved. Some settings could not be read and were skipped.']), f'saved ({toasts(m)})')
    for k, v in ins.items(): expect(v.rstrip(b'\n') in saved[5:], f'{k} is in the backup')
    for k in ins: m.fs[d + k] = b'0\n' if k != 'home-menu' else b'01\n'
    for k in ('pulldown-tiles', 'podcast-region'): m.fs.pop(d + k)
    m.fs[d + 'battery-saver'] = b'0\n'
    m.click('pod_row5')
    got = {k: m.fs.get(d + k) for k in ins}
    expect(got == ins and toasts(m) == ['Settings restored. Restart to apply.'], f'every one of them restored ({got})')
    expect(m.fs[d + 'battery-saver'] == b'0\n', 'Battery Saver is not part of the backup')
    # a format 6 (1.28.0) backup: format 7 without Original Scrolling's record; it restores the rest and leaves that setting as it is
    def sign6(data):
        h = 2166136261
        for c in data: h = ((h ^ c) * 16777619) & 0xffffffff
        return data + struct.pack('<I', h)
    m.click('pod_row4'); saved8 = m.fs[backup]
    m.fs[backup] = sign6(b'M1SB6' + saved8[5:5 + 64] + saved8[5 + 67:-4])
    m.fs[d + 'list-scroll-original'] = b'1\n'; m.fs[d + 'double-tap-wake'] = b'0\n'; m.fs[d + 'home-swipe'] = b'1\n'
    m.click('pod_row5')
    expect(m.fs[d + 'double-tap-wake'] == b'1\n' and m.fs[d + 'list-scroll-original'] == b'1\n' and m.fs[d + 'home-swipe'] == b'1\n' and toasts(m) == ['Settings restored. Restart to apply.'],
           f'a format 6 (1.28.0) backup still restores, Original Scrolling and Swipe Up for Home left as they are ({toasts(m)})')
    # a format 7 (1.29.0 to 1.30.0) backup: format 8 without Swipe Up for Home's record
    m.fs[backup] = sign6(b'M1SB7' + saved8[5:5 + 65] + saved8[5 + 67:-4])
    m.fs[d + 'list-scroll-original'] = b'1\n'; m.fs[d + 'double-tap-wake'] = b'0\n'; m.fs[d + 'home-swipe'] = b'1\n'; m.fs[d + 'podcasts-sort'] = b'a\n'
    m.click('pod_row5')
    expect(m.fs[d + 'double-tap-wake'] == b'1\n' and m.fs[d + 'list-scroll-original'] == b'0\n' and m.fs[d + 'home-swipe'] == b'1\n' and m.fs[d + 'podcasts-sort'] == b'a\n' and toasts(m) == ['Settings restored. Restart to apply.'],
           f'a format 7 (1.30.0) backup still restores, Swipe Up for Home and the podcast order left as they are ({toasts(m)})')
    m.fs[d + 'list-scroll-original'] = b'0\n'; m.fs[d + 'home-swipe'] = b'0\n'
    # a text its reader would not take: not saved; one changed in the backup to something its reader would not take: left out on restore, the rest restored
    m.fs[d + 'podcast-region'] = b'XYZ\n'
    m.click('pod_row4')
    expect(toasts(m) == ['Backup saved. Some settings could not be read and were skipped.'] and b'XYZ' not in m.fs[backup], 'a region that is not one: skipped')
    m.fs[d + 'podcast-region'] = b'GB\n'; m.click('pod_row4'); saved = m.fs[backup]
    body = saved[:-4].replace(b'GB\n', b'G!\n')
    h = 2166136261
    for c in body: h = ((h ^ c) * 16777619) & 0xffffffff
    m.fs[backup] = body + struct.pack('<I', h)
    m.fs[d + 'podcast-region'] = b'FR\n'; m.fs[d + 'playback-crossfade'] = b'a\n'
    m.click('pod_row5')
    expect(m.fs[d + 'podcast-region'] == b'FR\n' and m.fs[d + 'playback-crossfade'] == b'g\n' and toasts(m) == ['Settings restored. Restart to apply.'] and d + 'podcast-region.bk' not in m.fs,
           'a text that fails its check on restore is left as it is, the rest restored')
    m.fs[backup] = saved[:-1]
    m.click('pod_row5')
    expect(toasts(m) == ["Can't read the settings backup"], 'a cut format 5 backup is refused')
    # the EQ records: saved whole and restored when they read as one
    m = settings_page_machine(pod_pages.GENERAL_PAGE); m.confirm_yes = True
    m.fs[d + 'playback-eq-lineout'] = b'not an eq'
    m.click('pod_row4')
    expect(toasts(m) == ['Backup saved. Some settings could not be read and were skipped.'], 'an EQ record that does not read is skipped')
    # made while Battery Saver is on by itself: Screen Timeout and Follow Screen are stock's and not in the backup; nothing of the saver is saved or restored
    m = settings_page_machine(pod_pages.GENERAL_PAGE); m.confirm_yes = True
    m.fs['/sys/class/power_supply/battery/capacity'] = b'15\n'
    for _ in range(2 * O['SV_LOOK_TICKS']): m.call(PSYMS['saver_auto_tick'], a0=0, a1=-1, count=4000000)
    on = m.call(PSYMS['saver_setting'], count=200000)
    m.click('pod_row4'); saved = m.fs.get(backup, b'')
    m.click('pod_row5')
    expect(on == 1 and saved.startswith(b'M1SB8') and not any(k in m.fs for k in (d + 'battery-saver', d + 'battery-saver-auto')) and toasts(m)[-1] == 'Settings restored. Restart to apply.',
           'a backup made with the saver on by itself: the saver\'s files are neither saved nor written back')



def backup_v6_tests(ctx):
    """Format 6: format 5's records, then the Home pins' two files (patch/pins.c), each saved and restored when its own reader (pins_file_ok) takes it; a format 5 backup still restores and leaves the pins."""
    import pod_pins_home as H
    expect = ctx.expect
    backup, p1, p2 = '/mnt/mmc/.m1plus/settings-backup', '/mnt/mmc/.m1plus/home-pins', '/mnt/mmc/.m1plus/home-pins-2'
    pins = [('a', H.identity(f'Album {i}'), (1000 + i, 0, 0, 0), f'Album {i}', f'/mnt/mmc/A/{i}/1.flac') for i in range(9)]
    f1, f2 = H.dump_two(pins)
    m = settings_page_machine(pod_pages.GENERAL_PAGE); m.confirm_yes = True
    m.fs[p1], m.fs[p2] = f1, f2
    m.click('pod_row4')
    saved = m.fs.get(backup, b'')
    expect(saved.startswith(b'M1SB8') and f1 in saved and f2 in saved, 'both pins files are in the backup')
    m.fs[p1] = H.dump(pins[:2]); m.fs.pop(p2)
    m.click('pod_row5')
    expect(m.fs.get(p1) == f1 and m.fs.get(p2) == f2 and toasts(m)[-1] == 'Settings restored. Restart to apply.' and p1 + '.bk' not in m.fs, 'restored: both files as they were saved')
    # a damaged second file is not saved (the backup keeps none of it) and is left as it is by a restore
    m.fs[p2] = b'junk'
    m.click('pod_row4')
    expect(toasts(m)[-1] == 'Backup saved. Some settings could not be read and were skipped.' and b'junk' not in m.fs[backup], 'a second file its reader does not take: skipped')
    # a format 5 backup (a test build's: the ten text records, no pins) is not one of the formats read: refused, nothing changed
    m = settings_page_machine(pod_pages.GENERAL_PAGE); m.confirm_yes = True
    m.fs['/mnt/data/m1plus/podcast-region'] = b'GB\n'
    m.click('pod_row4')
    six = m.fs[backup]
    body = six[:-4]
    # drop the last two text records (both missing here: 2 bytes each)
    expect(body[-4:] == b'\xfe\xff\xfe\xff', f'(no pins: two missing records at the end, {body[-4:]!r})')
    five = b'M1SB5' + body[5:-4]
    h = 2166136261
    for c in five: h = ((h ^ c) * 16777619) & 0xffffffff
    m.fs[backup] = five + struct.pack('<I', h)
    m.fs['/mnt/data/m1plus/podcast-region'] = b'FR\n'; m.fs[p1] = f1
    m.click('pod_row5')
    expect(m.fs['/mnt/data/m1plus/podcast-region'] == b'FR\n' and m.fs[p1] == f1 and toasts(m)[-1] != 'Settings restored. Restart to apply.', f'a format 5 backup is refused; nothing is restored ({toasts(m)[-1:]})')


def switch_glide_tests(ctx):
    """A tapped switch glides (patch/common.c m1_switch): the new image is set at once and the setting written as before; then for M1_SW_MS the switch's after-paint draws frames with the
    knob between its two ends and the colours between the images', and the last paint is the image alone. Opening or refreshing the page sets it at once; a dark screen, the kill switch,
    images that do not decode or a refused timer: at once. The timer is the switch widget's own, so it goes with the page."""
    import mod_theme
    expect, P = ctx.expect, pod_pages
    page, r_i = P.PSVOLUME_PAGE, next(i for i, r in enumerate(P.PSVOLUME_PAGE.rows) if r.action == P.ACT_MONO)
    sw, tick = f'pod_switch{r_i}', PSYMS['m1_sw_tick']

    def open_page(lit=True, kill=False, images=True):
        m = settings_page_machine(page)
        if images: switch_glide_ready(m)
        m.canvas = 0x22220000
        if kill: m.fs['/mnt/mmc/m1plus-off'] = b''
        m.screen(lit)
        return m

    def images(m): return [c[2] for c in m.calls if c[0] == 'image_base_set_image' and c[1] == m.widgets[sw]]

    def timers(m): return [v for v in m.wtimers.values() if v[1] == tick]

    def frame(m):
        """One after-paint of the switch: the knob's centre on the middle row (None: nothing drawn) and the frame's track colour."""
        fn, ctx_ = m.bound[(m.widgets[sw], O['EVT_AFTER_PAINT'])]
        m.blits = []
        m.call(fn, a0=ctx_, a1=m.paint_event(), count=4000000)
        if not m.blits: return None
        b, src, dst = m.blits[-1]
        data, w, h = m.bitmaps[b]
        row = [struct.unpack('<I', m.u.mem_read(data + (O['M1_SW_MID'] * w + x) * 4, 4))[0] for x in range(w)]
        track = row[O['M1_SW_PILL_X'] + 1]
        diff = [x for x in range(w) if row[x] >> 24 == 255 and sum(abs((row[x] >> s & 255) - (track >> s & 255)) for s in (0, 8, 16)) > 60]
        return (sum(diff) / len(diff) if diff else None, track & 0xffffff, src == dst == (0, 0, w, h))

    off_c = O['M1_SW_PILL_X'] + O['M1_SW_INSET'] + O['M1_SW_KNOB'] / 2 - 0.5
    on_c = off_c + O['M1_SW_TRAVEL']
    m = open_page()
    expect(images(m) == ['sset_off'] and not timers(m) and (m.widgets[sw], O['EVT_AFTER_PAINT']) not in m.bound, 'opening the page sets the switch at once: no glide, no handler')
    m.click(f'pod_row{r_i}')
    expect(images(m) == ['sset_on'] and m.call(PSYMS['stereo_mono'], count=2000000) == 1, 'a tap: the setting is applied and the final image set at once, as before')
    expect(len(timers(m)) == 1 and timers(m)[0][0] == m.widgets[sw] and timers(m)[0][2] == O['M1_FADE_MS'] and (m.widgets[sw], O['EVT_AFTER_PAINT']) in m.bound,
           'and one frame timer on the switch widget itself (it goes with the page), the switch\'s after-paint on')
    got, t = [], 0
    while timers(m) and t < 400:
        m.run_wtimers(O['M1_FADE_MS'], tick); t += O['M1_FADE_MS']
        got.append(frame(m))
    mid = [f for f in got if f]
    xs = [f[0] for f in mid]
    expect(len(mid) >= 6 and all(f[2] for f in mid) and all(x is not None and off_c - 1 < x < on_c + 1 for x in xs) and any(off_c + 4 < x < on_c - 4 for x in xs)
           and xs == sorted(xs) and xs[-1] > on_c - 3,
           f'the frames: the knob slides from the off end to the on end, eased, always between them ({[round(x, 1) for x in xs]}; ends {off_c}, {on_c})')
    on_track, off_track = mod_theme.TOGGLE_COLOURS[True][0], mod_theme.TOGGLE_COLOURS[False][0]
    tr = [tuple(f[1] >> s & 255 for s in (0, 8, 16)) for f in mid]
    expect(tr[0] != tuple(on_track) and all(off_track[0] <= c[0] <= on_track[0] for c in tr) and tr[-1][0] > (off_track[0] + on_track[0]) // 2,
           f'and the track colour moves from the off image\'s to the on image\'s ({tr[0]} .. {tr[-1]})')
    expect(got[-1] is None and not timers(m) and m.props.get((m.widgets[sw], 'm1_sw_t')) == 0 and t <= O['M1_SW_MS'] + 2 * O['M1_FADE_MS'],
           f'after M1_SW_MS ({t} ms) the timer is gone and the last paint is the sset_on image alone')
    m.click(f'pod_row{r_i}')
    expect(images(m) == ['sset_off'] and len(timers(m)) == 1, 'a tap back glides the other way')
    m.run_wtimers(3 * O['M1_FADE_MS'], tick)
    a = frame(m)[0]
    m.click(f'pod_row{r_i}')
    shown = images(m)
    m.run_wtimers(O['M1_FADE_MS'], tick)
    b = frame(m)
    expect(len(timers(m)) == 1 and shown == ['sset_on'] and b and b[0] is not None and b[0] < on_c - 4 and abs(b[0] - a) < 8,
           f'a tap mid-glide reverses from where the knob is, on the same timer ({a:.1f} then {b[0] if b else None})')
    m.call(PSYMS['pod_page_refresh'], a0=P.PAGES.index(page), count=4000000)
    expect(len(timers(m)) == 1 and m.props.get((m.widgets[sw], 'm1_sw_t')), 'the page\'s refresh showing the same state leaves the glide running')
    for what, kw, setup in (('a dark screen', dict(lit=False), None), ('the kill switch', dict(kill=True), None), ('images that do not decode', dict(images=False), None),
                            ('a refused timer', {}, 'wtimer_fail')):
        m = open_page(**kw)
        if setup: setattr(m, setup, True)
        m.click(f'pod_row{r_i}')
        shown = images(m)
        drawn = (m.widgets[sw], O['EVT_AFTER_PAINT']) in m.bound and frame(m)
        expect(shown == ['sset_on'] and not timers(m) and not drawn, f'{what}: the final image at once, no timer, nothing drawn over it')


def piece_tests(ctx):
    """Every glass card (pod_cdg_* pieces, white at a low alpha: two layers add up into a lighter band, none leaves a hole) on any cards page, the items stacked as demo's layouter
    stacks them: each pixel inside a card's outline less its rounded corners is painted by exactly one piece, every pixel of the column by one at most. The pieces are drawn at their size
    from their view's left and top (bg_image_draw_type default; scale: to the view) and not cut at the view's edges (the strictest reading)."""
    from PIL import Image
    expect, R, X0, X1 = ctx.expect, ST.CARD_R, ST.CM, ST.CM + ST.CARD_W
    def same(p):   # the same card outline: the pressed one's faint edge pixels only where the normal one's coverage rounded to 0
        a, b = asset_image(f'pod_cdg_{p}').getchannel('A'), asset_image(f'pod_cdg_{p}_down').getchannel('A')
        return all(not u or v for u, v in zip(a.tobytes(), b.tobytes())) and all(u or v <= 1 for u, v in zip(a.tobytes(), b.tobytes()))
    expect(all(same(p) for p in mod_icons.CARD_PIECES), 'a pressed glass piece has its normal one\'s outline (a pressed row stays one layer, in its place)')
    for page in [p for p in pod_pages.PAGES if p.kind == 'cards']:
        sv = next(w for w in page_tree(page).walk() if w.type == 'list_view').children[0]
        items, y, h_all = [], 0, 0
        for it in sv.children:
            if it.get('visible') == 'false': continue
            items.append((it, y)); y += it.h
        h_all = y
        layers = []
        def walk(c, x, y):   # (a row's piece is its own background; the Volume card's are views in it)
            if c.get('visible') == 'false': return
            n = str(c.get('style:normal:bg_image') or '')
            if n.startswith('pod_cdg'): layers.append((n, x, y, c.w, c.h, c.get('style:normal:bg_image_draw_type')))
            for k in c.children: walk(k, x + k.x, y + k.y)
        for it, iy in items: walk(it, 0, iy)
        if not layers: continue
        count = [[0] * 320 for _ in range(h_all + 60)]
        for n, x, y, w, h, draw in layers:
            im = asset_image(n)
            if draw == 'scale': im = im.resize((w, h), Image.BILINEAR)
            al = im.getchannel('A').load()
            for j in range(im.height):
                for i in range(im.width):
                    if al[i, j] and 0 <= x + i < 320: count[y + j][x + i] += 1
        over = [(x, y) for y in range(len(count)) for x in range(320) if count[y][x] > 1]
        rows = [y for y in range(len(count)) if count[y][160]]
        spans, holes = [], []
        for y in rows:
            if spans and spans[-1][1] == y: spans[-1][1] = y + 1
            else: spans.append([y, y + 1])
        for t, b in spans:
            for y in range(t, b):
                lo, hi = (X0 + R, X1 - R) if y < t + R or y >= b - R else (X0, X1)
                holes += [(x, y) for x in range(lo, hi) if count[y][x] != 1]
        expect(not over and not holes and len(spans) == (2 if page.key == 'm1plus_volume' else len(spans)), f'{page.key}: every glass card one layer: no overlap ({over[:4]}...{len(over)}), no hole ({holes[:4]}...{len(holes)}), cards at rows {spans}')


SECTIONS = [layout_tests, piece_tests, stock_tests, about_tests, general_tests, backup_tests, backup_led_tests, backup_v5_tests, backup_v6_tests, switch_glide_tests]
