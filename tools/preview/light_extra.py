"""The Light Mode survey's extra shots (tools/preview/preview_light.py): the pages and states the manual's shots do not show, drawn by the look previews' own painters
with made-up names. Each function takes the survey's context (preview_manual.Ctx) and returns the 320 x 480 screen.

What they add: the album page and its "..." menu, Now Playing's More sheet, Get Info, the confirm and message dialogs and the banners, the Undo toast, the keyboard's pages and the
Wi-Fi password entry (typed, shown, wrong), the empty states, Home's pins with no-cover tiles, a pressed row and switches off on a cards page, and Now Playing over white, black,
yellow and missing covers.
"""
import sys
from PIL import Image, ImageDraw

H = 480


def _PL():
    """The survey's own module (run as a script it is __main__: a second import would have a state of its own)."""
    m = sys.modules.get('__main__')
    if hasattr(m, 'lit') and hasattr(m, 'raw'): return m
    import preview_light
    return preview_light


class _Same:
    """The identity palette preview_settings.draw_page takes for a pressed row: the survey maps every colour and image itself."""
    def ink(self, c): return c
    def image(self, side, name): return side.img(name)
    base = (0, 0, 0)


def _full(c, im):
    im = im.convert('RGBA')
    return c.bar(im if im.height >= H else im.crop((0, 0, 320, min(450, im.height))))


def album_page(c):
    import preview_abtitle as AT, preview_icons as PI, mod_nowplaying as MN
    O = PI.offsets()
    cover = (200, 110, 60)
    rgb = tuple(round(v / .3) for v in MN.NP_NEUTRAL) if _PL().lit() else cover   # the page's tone: the cover's, or in Light the neutral one (pal_tone); abtitle fills 0.3 of it
    im = AT.page(c.s, 'Paper Rooms', 'Ada Vale', '2019 · 9 songs', ['Harbor Lights', 'Velvet Fields', 'Cedar Tides', 'Silver Letters', 'Quiet Signals'], True, rgb)
    with _PL().raw(): im.alpha_composite(PI.rounded(PI.sample_cover(cover, O['AH_ART']), O['AH_CORNER']), (O['AH_ART_X'], O['AH_ART_Y']))
    return c.bar(im)


def album_menu(c):
    import preview_rowmenu as R, mod_nowplaying as MN
    if _PL().lit(): R.TONE = MN.NP_NEUTRAL   # the album page in Light: the neutral tone (pal_tone)
    R.TRACKS[:] = ['Harbor Lights', 'Paper Rooms', 'Velvet Fields', 'Cedar Tides', 'Silver Letters', 'Quiet Signals', 'Copper Gardens', 'Willow Roads', 'Glass Mornings']
    return c.bar(R.album(c.s, scroll=300, menu=True))


def song_sheet(c):
    import preview_playmore as PM
    _cov = PM.sample_cover
    def cover(*a, **k):   # a cover is drawn as it is (art never changes)
        with _PL().raw(): return _cov(*a, **k)
    PM.sample_cover = cover
    try: return _full(c, PM.panel(c.work, 'en_US', PM.PAGE1, cover=True))
    finally: PM.sample_cover = _cov


def song_info(c):
    import preview_songinfo as SI
    label, s, off = SI.SAMPLES[0]
    s = dict(s, title='Harbor Lights', artist='Ada Vale', album='Paper Rooms', pairs=[(k, v.replace('Miles Davis', 'Ada Vale').replace('Kind of Blue', 'Paper Rooms').replace('Blue in Green', 'Harbor Lights'))
                                                                                     for k, v in s['pairs']])
    return _full(c, SI.Page(c.work, 'en_US').panel(s, off))


def _dialogs(c):
    import preview_overlays as OV
    return OV.dialogs(c.work)


def confirm_dialog(c): return c.bar(_dialogs(c)[0])
def message_dialog(c): return c.bar(_dialogs(c)[1])
def banner(c): return c.bar(_dialogs(c)[2].crop((0, 0, 320, 450)))   # (the banner rests under the status bar: its page is the window's)
def banner_two_lines(c): return c.bar(_dialogs(c)[3].crop((0, 0, 320, 450)))


def undo_toast(c):
    import preview_undotoast as UT, preview_dailymix as PD
    return c.bar(UT.toast(PD.side(c.work), 'Harbor Lights', UT.O['UT_MS'] * 3 // 5, UT.NEUTRAL))


def _kb(c):
    import preview_keyboard as K
    return K, K.Page(c.s)


def keyboard_letters(c):
    K, pg = _kb(c)
    return c.bar(K.screen(c.s, pg, 'harbor', 'abc', title='Search', hint='Songs, albums, artists'))


def keyboard_symbols(c):
    K, pg = _kb(c)
    return c.bar(K.screen(c.s, pg, 'harbor', '#+=', title='Search', hint='Songs, albums, artists'))


def keyboard_numbers(c):
    K, pg = _kb(c)
    return c.bar(K.screen(c.s, pg, 'harbor', '123', title='Search', hint='Songs, albums, artists'))


def keyboard_key_held(c):
    K, pg = _kb(c)
    return c.bar(K.screen(c.s, pg, 'harb', 'abc', held='o', title='Search', hint='Songs, albums, artists'))


def wifi_password(c):
    K, pg = _kb(c)
    return c.bar(K.password_page(c.s, pg, 'lantern8'))


def wifi_password_shown(c):
    K, pg = _kb(c)
    return c.bar(K.password_page(c.s, pg, 'lantern8', shown=True))


def wifi_password_wrong(c):
    K, pg = _kb(c)
    return c.bar(K.password_page(c.s, pg, '', error=True))


def _empty(c, i, lib=False):
    import preview_empty as E
    spec = (E.LIBRARY if lib else E.PANELS)[i]
    return _full(c, E.Page(c.work, 'en_US').panel(spec, 'neutral'))


def empty_downloads(c): return _empty(c, 0)
def empty_playlists(c): return _empty(c, 1)
def empty_songs(c): return _empty(c, 0, True)


def pins_no_cover(c):
    import preview_pins as PP, preview_dailymix as PD
    s = PD.side(c.work)
    items = [('Harbor Lights', (200, 120, 50)), ('Paper Rooms', (40, 90, 160)), ('A show', None, 'ph'), ('A folder', None, 'none'),
             ('Quiet Signals', [(200, 60, 60), (60, 160, 90), (50, 80, 190), (220, 200, 60)], 'mosaic'), ('Cedar Tides', (90, 60, 140))]
    im = PP.home(s, items, PD.section_image(s, PD.PALETTES[0][1]))
    return c.bar(im.crop((0, 10, 320, 450)))


def settings_pressed(c):
    import preview_settings as PS
    return c.bar(PS.draw_page(c.s, 'm1plus_settings', pal=_Same(), pressed='Bluetooth'))


def _np_cover(c, cover):
    import manual_shots_home as MH
    p, root = MH._np(c)
    p.cover_img = cover
    return c.bar(p.render(root, 0).crop((0, 30, 320, 480)))


def _solid(rgb, mark=None):
    im = Image.new('RGBA', (300, 300), rgb + (255,))
    if mark: ImageDraw.Draw(im).ellipse((90, 90, 210, 210), outline=mark, width=10)
    return im


def np_white_cover(c):
    with _PL().raw(): im = _solid((250, 250, 250), (200, 60, 40))
    return _np_cover(c, im)


def np_black_cover(c):
    with _PL().raw(): im = _solid((4, 4, 4), (230, 230, 230))
    return _np_cover(c, im)


def np_yellow_cover(c):
    with _PL().raw(): im = _solid((245, 205, 40), (40, 40, 40))
    return _np_cover(c, im)


def np_no_cover(c):
    import manual_shots_home as MH
    p, root = MH._np(c)
    p.cover_img = c.s.img('p_default').convert('RGBA')   # no picture: the player draws its no-cover disc (p_default) as the cover
    return c.bar(p.render(root, 0).crop((0, 30, 320, 480)))


SHOTS = {'album-page': album_page, 'album-menu': album_menu, 'song-sheet': song_sheet, 'song-info': song_info,
         'confirm-dialog': confirm_dialog, 'message-dialog': message_dialog, 'banner': banner, 'banner-two-lines': banner_two_lines, 'undo-toast': undo_toast,
         'keyboard-letters': keyboard_letters, 'keyboard-symbols': keyboard_symbols, 'keyboard-numbers': keyboard_numbers, 'keyboard-key-held': keyboard_key_held,
         'wifi-password': wifi_password, 'wifi-password-shown': wifi_password_shown, 'wifi-password-wrong': wifi_password_wrong,
         'empty-downloads': empty_downloads, 'empty-playlists': empty_playlists, 'empty-songs': empty_songs, 'pins-no-cover': pins_no_cover,
         'settings-pressed': settings_pressed, 'np-white-cover': np_white_cover, 'np-black-cover': np_black_cover, 'np-yellow-cover': np_yellow_cover,
         'np-no-cover': np_no_cover}
