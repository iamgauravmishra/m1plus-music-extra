#!/usr/bin/env python3
"""The README's screenshot strips (docs/screenshots/*.jpg, 1280 x 640, three screens each in a dark bezel on white, as the upstream strips): drawn from a built
tree by the manual's shot painters (tools/preview/manual_shots_*.py, the sample library of manual_sample.py) and a few page painters for screens the
manual has no shot of (Signal Path, the VU faces, All Presets, the LED theme and VU Light style pages, the Line Out warning).

  uv run python -I tools/preview/readme_shots.py --build latest [--out docs/screenshots] [STRIP ...]
"""
import argparse, os, sys
from pathlib import Path
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE); sys.path.insert(0, os.path.dirname(HERE))
from PIL import Image, ImageDraw
import preview_manual as PM
import workflow

W, H, BEZEL, R = 320, 480, 8, 14
SHEET_W, SHEET_H, GAP = 1280, 640, 32
ROOT = Path(HERE).parents[1]


def signal_path(k=0):
    def shot(c):
        import preview_signalpath as SP
        page = SP.Page(c.work)
        return c.bar(page.render(SP.SAMPLES[k][1]).resize((W, H), Image.LANCZOS).crop((0, 0, W, H - 30)))
    return shot


def vu_face(face):
    def shot(c):
        import vu_art, manual_shots_modes as MS
        f = dict(MS._track_fmt(playing=True, vu=(-2.4, 1.3), peak=(False, True)), face=face)
        im = vu_art.compose(f, vu_art.images()); vu_art.text(c.s, im, f)
        return im.convert('RGB')
    return shot


def all_presets(c):
    import preview_peq as PQ
    files = [('AKG K371', 'Over-ear · Harman', 0), ('Beyerdynamic DT 770', 'Over-ear', 0), ('HiFiMAN Sundara', 'Over-ear', 0), ('Moondrop Blessing 2', 'In-ear', 0),
             ('Sennheiser HD 600', 'Over-ear', 0), ('Sennheiser HD 650', 'Over-ear', 0), ('Sony WH-1000XM4', 'Over-ear · Bluetooth', 0), ('Truthear Zero', 'In-ear', 0)]
    return c.bar(PQ.peqlib_page(c.s, files, full=False))


def page(key, scroll=0, **kw):
    """A cards page of the tree; scroll: px of its content scrolled up under the navbar's place (the list's own scroll)."""
    def shot(c):
        import preview_settings as PS
        im = PS.draw_page(c.s, key, full=bool(scroll), **kw)
        if scroll:   # (the full page's red screen-bottom mark at y 450 painted over with the row above it; the glass navbar, 50 px, stays at the top)
            if im.height > 450: im.paste(im.crop((0, 449, W, 450)), (0, 450))
            head = im.crop((0, 0, W, 50)); im = im.crop((0, scroll, W, scroll + 450)); im.paste(head, (0, 0), head)
        return c.bar(im.crop((0, 0, W, 450)))
    return shot


EXTRA = {'signal-path': signal_path(0), 'signal-path-eq': signal_path(1), 'signal-path-bt': signal_path(2), 'vu-cream': vu_face('cream'), 'vu-olive': vu_face('olive'), 'vu-glass': vu_face('glass'),
         'all-presets': all_presets, 'rgb-themes': page('m1plus_rgbtheme'), 'vu-light-styles': page('m1plus_vulightstyle'),
         'sleep-ends': page('m1plus_sleeptimer', scroll=200), 'saved-views': page('m1plus_savedviews'), 'general': page('m1plus_general'),
         'cf-settings': page('m1plus_cfset'), 'keys-power': page('m1plus_keyspower'), 'idle-view': page('m1plus_idleview'),
         'battery': page('m1plus_battery', state={'values': {'pod_value1': '80%', 'pod_value2': 'On'}, 'switches': {'pod_switch0': True, 'pod_switch3': True}})}   # Battery Saver on

def continue_card(c):
    import preview, preview_contcard as CC, preview_dailymix as PD
    s = PD.side(c.work)
    bar = ('Blue in Green (Remastered, Mono Version)', 'Miles Davis', (70, 110, 190))
    im = preview.minibar_page(s, *bar, shelf=(preview.SHELF_ALBUMS,), daily=PD.section_image(s, PD.PALETTES[0][1]), cont=CC.section_image(s, *CC.SAMPLES[0]),
                                  scroll=(len(preview.P.DEFAULT_MENU) + 1) * CC.U.ROW_H - 60)   # scrolled to the rows' foot: the card above the mini player
    return c.bar(im)


def empty_state(k):
    def shot(c):
        import preview_empty as PE
        return c.bar(PE.Page(c.work, 'en_US').panel(PE.PANELS[k], 'neutral').crop((0, PE.BAR, W, H)))
    return shot


def undo_toast(c):
    import preview_undotoast as UT, preview_dailymix as PD
    s = PD.side(c.work)
    return c.bar(UT.toast(s, '90s FLAC', UT.O['UT_MS'] * 3 // 4, UT.NEUTRAL).crop((0, 30, W, H)))


EXTRA.update({'continue-card': continue_card, 'empty-playlists': empty_state(1), 'undo-toast': undo_toast})


def lineout_warning(c):
    """The red warning patch/loguard.c paints, its ring a third filled (tools/preview/preview_lowarn.py)."""
    import preview_lowarn as LW
    return c.bar(LW.page(c.s, fill=0.4).crop((0, LW.BAR, W, LW.BAR + 450)))


EXTRA.update({'lineout-warning': lineout_warning, 'lineout-output': page('m1plus_psoutput'), 'lineout-level': page('m1plus_pslolevel')})

# strip -> the three screens, left to right
STRIPS = {
    'home': ('your-months', 'your-months-year', 'daily-mix'),
    'sound': ('signal-path', 'vu-meter', 'vu-cream'),
    'vu-faces': ('vu-olive', 'vu-glass', 'vu-light-styles'),
    'equalizer': ('eq-page', 'eq-10band', 'all-presets'),
    'lighting': ('led-settings', 'rgb-themes', 'accent-picker'),
    'verdicts': ('signal-path-eq', 'signal-path-bt', 'idle-view'),
    'everyday': ('sleep-ends', 'saved-views', 'keys-power'),
    'settings': ('settings', 'general', 'cf-settings'),
    'battery': ('battery', 'battery-history', 'battery-activity'),
    'touches': ('continue-card', 'empty-playlists', 'undo-toast'),
    'lineout': ('lineout-warning', 'lineout-output', 'lineout-level'),
}


def framed(screen):
    """The screen in a dark bezel with round corners, on white."""
    screen = screen.convert('RGB').crop((0, 0, W, H))
    k = 4
    fw, fh = W + 2 * BEZEL, H + 2 * BEZEL
    mask = Image.new('L', (fw * k, fh * k), 0)
    ImageDraw.Draw(mask).rounded_rectangle((0, 0, fw * k - 1, fh * k - 1), radius=R * k, fill=255)
    mask = mask.resize((fw, fh), Image.LANCZOS)
    frame = Image.new('RGB', (fw, fh), (0x2B, 0x2B, 0x2D))
    frame.paste(screen, (BEZEL, BEZEL))
    out = Image.new('RGB', (fw, fh), (255, 255, 255))
    out.paste(frame, (0, 0), mask)
    return out


def strip(screens):
    sheet = Image.new('RGB', (SHEET_W, SHEET_H), (255, 255, 255))
    fw = W + 2 * BEZEL
    x = (SHEET_W - 3 * fw - 2 * GAP) // 2
    for im in screens:
        f = framed(im)
        sheet.paste(f, (x, (SHEET_H - f.height) // 2)); x += fw + GAP
    return sheet


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--build', default='latest'); ap.add_argument('--out', default=str(ROOT / 'docs' / 'screenshots')); ap.add_argument('strips', nargs='*')
    a = ap.parse_args()
    work = str(workflow.build_dir(a.build) / 'tree')
    workflow.validate_tree(work, current=False)
    shots, ctx = {**PM.registry(), **EXTRA}, PM.Ctx(work)
    out = Path(a.out); out.mkdir(parents=True, exist_ok=True)
    for name in a.strips or STRIPS:
        screens = [PM.finish(shots[n](ctx)) for n in STRIPS[name]]
        strip(screens).save(out / f'{name}.jpg', quality=90, optimize=True, progressive=True)
        print('wrote', out / f'{name}.jpg')


if __name__ == '__main__':
    main()
