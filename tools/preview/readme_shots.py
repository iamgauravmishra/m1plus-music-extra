#!/usr/bin/env python3
"""The README's screenshot strips (docs/screenshots/*.jpg, 1280 x 640, three screens each in a dark bezel on white, as the upstream strips): drawn from a built
tree by the manual's shot painters (tools/preview/manual_shots_*.py, the sample library of manual_sample.py) and a few page painters for screens the
manual has no shot of (Signal Path, the VU faces, All Presets, the LED theme and VU Light style pages).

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


def signal_path(c):
    import preview_signalpath as SP
    page = SP.Page(c.work)
    return c.bar(page.render(SP.SAMPLES[0][1]).resize((W, H), Image.LANCZOS).crop((0, 0, W, H - 30)))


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


def page(key, **kw):
    def shot(c):
        import preview_settings as PS
        return c.bar(PS.draw_page(c.s, key, **kw).crop((0, 0, W, 450)))
    return shot


EXTRA = {'signal-path': signal_path, 'vu-cream': vu_face('cream'), 'vu-olive': vu_face('olive'), 'vu-glass': vu_face('glass'),
         'all-presets': all_presets, 'rgb-themes': page('m1plus_rgbtheme'), 'vu-light-styles': page('m1plus_vulightstyle')}

# strip -> the three screens, left to right
STRIPS = {
    'home': ('your-months', 'your-months-year', 'daily-mix'),
    'sound': ('signal-path', 'vu-meter', 'vu-cream'),
    'vu-faces': ('vu-olive', 'vu-glass', 'vu-light-styles'),
    'equalizer': ('eq-page', 'eq-10band', 'all-presets'),
    'lighting': ('led-settings', 'rgb-themes', 'accent-picker'),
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
