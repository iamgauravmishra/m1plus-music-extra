"""Taps as a finger makes them (docs/modules/gestures.md): a press that wobbles 0..12 px, short presses of 30..60 ms, a tap right after a drag, after a
glide and during one, two quick taps, a tap on the edge between two rows. Demo's own stock list_item, scroll_view and pointer dispatch run under Unicorn
(test/pod/scroll.py's machine) with the payload's list hook and without it (the stock app): a tap acts exactly once, on the row under the finger, and
each answer is the stock app's unless the hook's own rule (a touch on a gliding list stops it and presses nothing) says otherwise."""
from harness import *   # noqa: F401,F403  (test/patch.py initialises the harness before loading a module)

SC = sibling('scroll')
ROW_H = SC.ROW_H


def lists_tests(ctx):
    expect = ctx.expect
    for hooked in (False, True):
        who = 'the hook' if hooked else 'stock'
        # the wobble: one sample off the press by w px (down, up, sideways), the release back near the press; 30, 45 and 60 ms presses
        got = {}
        for w in range(13):
            for ms in (30, 45, 60):
                for dx, dy in ((0, w), (0, -w), (w, 0)):
                    m = SC.SM(hooked); m.build()
                    got[(w, ms, dx, dy)] = m.play([('d', 100, 200, 0), ('m', 100 + dx, 200 + dy, ms // 2), ('u', 100 + dx // 2, 200 + dy // 2, ms - ms // 2)])
        row1 = lambda m: m.rows[200 // ROW_H]
        ok = [k for k, v in got.items() if len(v) == 1]
        none = [k for k, v in got.items() if not v]
        more = [k for k, v in got.items() if len(v) > 1]
        expect(not more, f'{who}: no wobble clicks twice ({more[:4]})')
        vert = sorted(set(k[0] for k in ok if not k[2])); side = sorted(set(k[0] for k in ok if k[2]))
        expect(vert == list(range(O['SC_DRAG_PX'])) and not [k for k in none if not k[0] >= O['SC_DRAG_PX']],
               f'{who}: a press that wobbles up or down under SC_DRAG_PX (10) px clicks its row once, 10 px or more is the list\'s drag ({vert})')
        expect(side == list(range(1, 13)), f'{who}: sideways on a vertical list, 12 px still clicks ({side})')
        # a tap on the row under the finger, at a row's very edge: that row, once
        for y in (ROW_H * 3 - 1, ROW_H * 3, ROW_H * 3 + 1):
            m = SC.SM(hooked); m.build()
            c = m.play([('d', 100, y, 0), ('u', 100, y, 40)])
            expect(c == [m.rows[y // ROW_H]], f'{who}: a tap at y {y}: the row under it, once ({len(c)})')
        # two quick taps 120 ms apart: two clicks
        m = SC.SM(hooked); m.build()
        c = m.play([('d', 100, 200, 0), ('u', 100, 200, 40), ('d', 100, 200, 80), ('u', 100, 200, 40)])
        expect(c == [row1(m)] * 2, f'{who}: two quick taps, two clicks ({len(c)})')
        # a tap right after a slow drag (no fling): it clicks
        m = SC.SM(hooked); m.build()
        m.play([('d', 100, 300, 0)] + [('m', 100, 300 - 4 * i, 40) for i in range(1, 15)] + [('u', 100, 244, 80)])
        moving = m.flings()
        c = m.play([('d', 100, 200, 30), ('u', 100, 200, 40)])
        expect(not moving and len(c) == 1, f'{who}: a tap 30 ms after a slow drag ended clicks ({moving}, {len(c)})')

    # the glide (the hook): a tap while it runs stops the list and presses nothing (as Android and iOS); once it has stood still, a tap clicks
    m = SC.SM(True); m.build(virt=200 * ROW_H)
    m.play(SC.swipe(1500, 100, 6))
    g = m.gliding()
    c = m.play([('d', 100, 200, 16), ('u', 100, 200, 40)])
    expect(g and not c and not m.gliding(), f'a tap on a gliding list stops it, no click ({g}, {len(c)})')
    m = SC.SM(True); m.build(virt=200 * ROW_H)
    m.play(SC.swipe(1500, 100, 6)); m.glide(8000)
    c = m.play([('d', 100, 200, 16), ('u', 100, 200, 40)])
    expect(not m.gliding() and len(c) == 1, f'the glide over: the next tap clicks ({len(c)})')


SECTIONS = [lists_tests]
