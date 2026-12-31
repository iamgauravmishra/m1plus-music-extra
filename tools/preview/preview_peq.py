#!/usr/bin/env python3
"""out/preview/peq.png: Settings (its EQ row showing the preset that plays), the Equalizer page (patch/peq_ui.c, docs/modules/peq.md "Equalizer page": the switch, the curve that plays,
Presets and Edit 10-Band EQ; a preset playing, and Rock with the switch off: the curve dimmed), its Presets page with presets on the card and one playing (All Presets with its count under them), the empty
state (10-Band EQ checked, the hint), and the All Presets page (the search field, Get from AutoEq and New Preset, the files A-Z under letter headers, the rail). Drawn from a finished tree's own ui files, strings and font. Approximate (PIL, not AWTK).

Usage: uv run python -I tools/preview/preview_peq.py WORKDIR [OUT.png]     (en_US; default out/preview/peq.png)
"""
import os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from PIL import Image, ImageDraw
import awtk_ui, build, peq_graph as G, preview_icons as PI, preview_settings as PS, pod_pages as P

RAW = os.path.join('rootfs', 'release', 'assets', 'default', 'raw')
PRESETS = ['AKG K371.txt', 'Sennheiser HD 600.txt', 'Sony WH-1000XM4 (ANC on).txt', 'Moondrop Blessing 2.txt']
# The All Presets page's files: (name, grey line, stamped by AutoEq), in any order (peqlib_page sorts them as patch/peqlib.c does)
LIB = [('Moondrop Blessing 2', 'Rtings · In-ear', True), ('Sennheiser HD 600', 'oratory1990 · Over-ear', True), ('Sony WH-1000XM4 (ANC on)', 'oratory1990 · Over-ear', True),
       ('AKG K371', 'On card', False), ('Audeze LCD-X', 'oratory1990 · Over-ear', True), ('My Own Curve', 'On card', False), ('64 Audio U12t', 'crinacle · In-ear', True),
       ('Sennheiser IE 600', 'crinacle · In-ear', True)]
HD600 = [(1, 1, 105, 5.5, 0.7), (1, 0, 2000, -3.1, 1.41), (1, 2, 10000, 2.0, 0.7), (1, 0, 140, -1.5, 0.5)]   # an AutoEq file's bands (test/pod/peq.py AUTOEQ_BANDS)
LB_FIRST = 3   # patch/peqlib.c: slot s is row LB_FIRST + s (0 the search field, 1 Get from AutoEq, 2 New Preset)


ROCK = [(1, 0, f, g, 1.41) for f, g in zip((31, 63, 125, 250, 500, 1000, 2000, 4000, 8000, 16000), (-2, 0, 2, 4, -2, -2, 0, 0, 4, 4))]   # the 10-Band EQ's Rock: ten peaks, Q 1.41 (patch/peq.c peq_tenband)


def front_page(s, bands, playing, on, curve='Rock'):
    """The Equalizer page as patch/peq_ui.c peq_opened leaves it: the switch, what plays on the Presets row, the curve's name on Edit 10-Band EQ, and the graph card's bitmap from the model (tools/peq_graph.py;
    dimmed to EQF_OFF_OP with the switch off), its scale and frequency labels over it."""
    root = awtk_ui.parse(open(os.path.join(s.tree, RAW, 'ui', P.PEQ_PAGE.key + '.bin'), 'rb').read())
    db, rng = G.curve(bands)
    root.find('pod_gr_top').set('text', f'+{rng}'); root.find('pod_gr_bot').set('text', f'{G.MINUS}{rng}')
    st = {'switches': {'pod_switch0': on}, 'values': {f'pod_value{P.PEQ_N + 2}': playing, f'pod_value{P.PEQ_N}': curve}}
    g = root.find('pod_graph')
    labels = g.children; g.children = []   # (drawn over the bitmap below, with the view's opacity)
    im = PS.draw_page(s, P.PEQ_PAGE.key, state=st, root=root).convert('RGBA')
    g.children = labels
    sv = root.find('pod_scrollview')
    gy = PS.NAV + sum(c.h for c in sv.children[:sv.children.index(g)] if c.get('visible') != 'false')   # (the layouter stacks the visible items under the navbar)
    px = Image.new('RGBA', (G.W, G.H))
    k = 255 if on else 110   # patch/peq_ui.c EQF_OFF_OP
    px.putdata([(v, v, b, a * k // 255) for row in G.render(db, rng) for a, v, b in row])
    im.alpha_composite(px, (G.CARD_X, gy))
    for t in g.children:
        s.text(im, t.x + (t.w if t.get('style:normal:text_align_h') == 'right' else t.w / 2 if t.get('style:normal:text_align_h') == 'center' else 0), gy + t.y + t.h / 2, s.shown(t),
               int(PS.style(t, 'font_size')), tuple(c * k // 255 for c in PS.rgb(PS.style(t, 'text_color'))), {'right': 'r', 'center': 'm'}.get(t.get('style:normal:text_align_h'), 'l'))
    return im.convert('RGB')


def peq_page(s, presets, playing, on, total=None, curve='Rock'):
    """The Presets page as patch/peq_ui.c peqpick_opened leaves it: the asset's tree with the preset rows the card has shown and named, each shown row of the picker card on the piece
    pod_settings.peq_pieces(n) says (the last one without its hairline), the check on the row that plays (1 10-Band EQ with its grey curve name, 2.. the presets) and the hint when there is none."""
    root = awtk_ui.parse(open(os.path.join(s.tree, RAW, 'ui', P.PEQPICK_PAGE.key + '.bin'), 'rb').read())
    n = len(presets)
    for i in range(1, 2 + n):
        row = root.find(f'pod_row{i}')
        if i >= 2:
            row.set('visible', 'true'); root.find(f'pod_label{i}').set('text', presets[i - 2][:-4])   # shown without the .txt
        piece = PS.ST.peq_pieces(n)[i - 1]
        for st in ('normal', 'over', 'focused', 'disable'): row.set(f'style:{st}:bg_image', f'pod_cd_{piece}')
        row.set('style:pressed:bg_image', f'pod_cd_{piece}_down')
        if piece in ('single', 'bot'): row.children = [c for c in row.children if c.name != 'pod_hair']
    if not n: root.find('pod_note0').set('visible', 'true'); root.find('pod_gap0').set('visible', 'false')   # (the hint is the space before All Presets' card)
    count = f'pod_value{P.PEQ_N + 1}'   # the All Presets row's grey count: every .txt file on the card
    st = {'shown': {f'pod_check{playing}'}, 'values': {count: str(n if total is None else total), 'pod_value1': curve}}
    return PS.draw_page(s, P.PEQPICK_PAGE.key, state=st, root=root).convert('RGB')


def peqlib_page(s, files, full=True):
    """The All Presets page as patch/peqlib.c leaves it: the search field, the Get from AutoEq / New Preset card, then every file in name order, a letter header where a letter
    starts ("#" first), each letter's rows one card of narrow pieces (single / top / mid / bot) with a hairline under every row but the last, its grey line, and the A-Z rail at the right
    (drawn on the screen-sized panel; full: the whole column, no rail)."""
    import preview_songs as SG
    root = awtk_ui.parse(open(os.path.join(s.tree, RAW, 'ui', P.PEQLIB_PAGE.key + '.bin'), 'rb').read())
    files = sorted(files, key=lambda f: (f[0][:1].isalpha(), f[0].lower()))
    letter = lambda n: n[0].upper() if n[:1].isalpha() else '#'
    letters = [letter(f[0]) for f in files]
    for k, (name, sub, _) in enumerate(files):
        i = LB_FIRST + k
        if k == 0 or letters[k - 1] != letters[k]:
            root.find(f'pod_sec{k}').set('visible', 'true'); root.find(f'pod_sec{k}_t').set('text', letters[k])
        row = root.find(f'pod_row{i}')
        row.set('visible', 'true'); root.find(f'pod_label{i}').set('text', name); root.find(f'pod_sub{i}').set('text', sub)
        first, last = k == 0 or letters[k - 1] != letters[k], k == len(files) - 1 or letters[k + 1] != letters[k]
        piece = 'single' if first and last else 'top' if first else 'bot' if last else 'mid'
        for st in ('normal', 'over', 'focused', 'disable'): row.set(f'style:{st}:bg_image', f'pod_cdn_{piece}')
        row.set('style:pressed:bg_image', f'pod_cdn_{piece}_down')
        if last: row.children = [c for c in row.children if c.name != 'pod_hair']
    im = PS.draw_page(s, P.PEQLIB_PAGE.key, state={}, root=root, full=full).convert('RGBA')
    if not full: SG.rail(s, im, list(dict.fromkeys(letters)))
    return im.convert('RGB')


def main():
    if len(sys.argv) < 2: sys.exit(__doc__)
    work = sys.argv[1]
    out_path = sys.argv[2] if len(sys.argv) > 2 else os.path.join(build.ROOT, 'out', 'preview', 'peq.png')
    s = PI.Side(work, True, 'en_US'); s.mark = lambda *a: None
    eq = next(i for i, r in enumerate(P.SETTINGS_PAGE.rows) if r.action == P.ACT_PEQ)
    st = {'values': dict(PS.STATE['m1plus_settings']['values'], **{f'pod_value{eq}': PRESETS[1][:-4]})}
    panels = [('Settings: Equalizer shows the preset that plays', PS.draw_page(s, 'm1plus_settings', full=True, state=st).convert('RGB')),
              ('Equalizer: a preset playing', front_page(s, HD600, PRESETS[1][:-4], True)),
              ('Equalizer: Rock, the switch off', front_page(s, ROCK, 'Rock', False)),
              ('Presets: a preset playing', peq_page(s, PRESETS, 3, True)),
              ('Presets: none on the card', peq_page(s, [], 1, False)),
              ('All Presets: A-Z with the rail', peqlib_page(s, LIB, full=False)),
              ('All Presets: the whole column', peqlib_page(s, LIB))]
    pad = 12
    wid = sum(im.width for _, im in panels) + pad * (len(panels) + 1)
    hei = max(im.height for _, im in panels) + 44 + pad
    out = Image.new('RGB', (wid, hei), (0x2A,) * 3); d = ImageDraw.Draw(out)
    x = pad
    for title, im in panels:
        d.text((x, 24), title, fill=(0xAA,) * 3, font=PI.ANN); out.paste(im, (x, 44)); x += im.width + pad
    os.makedirs(os.path.dirname(out_path), exist_ok=True)
    out.save(out_path, optimize=True); print('wrote', out_path, out.size)


if __name__ == '__main__':
    main()
