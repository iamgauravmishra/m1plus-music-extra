# Key effects

**Sources:** `patch/keyripple.c`, the side keys' handler in `patch/keyspower.c`
(`kp_seek_key_down` / `kp_seek_key_up`), the volume strip's hook in `patch/volume.c`
(`vol_key_open`), the `KR_*` constants in `patch/offsets.inc`.

A press of a side key (previous, play / pause, next) slides a small dark tab out of the screen's
edge level with that key, showing what the press does (the Symbol tab). Each step of the volume
wheel rolls a column of notches at the other edge by one notch. No setting, no hook of its own.

## When

- Only while the screen is lit, and never under `/mnt/mmc/m1plus-off` or the bad-boot note
  (`home_off`).
- Only over the top main window when it is also the top window, and not while a window slides
  (`m1_sliding`): a dialog or popup in front holds the page under its snapshot. Not on a page
  drawn turned a quarter (`tape_window`, `vupage_landscape`, `cf_landscape`: the cassette, the VU
  page's landscape view, Cover Flow in landscape), which is held sideways: an upright symbol would
  show on its side.
- An effect already out paints nothing while another window is in front of its own (`kr_paint`):
  stock paints the page beneath a new window into the picture it keeps of it
  (`window_manager_default_snap_prev_window` @0x694e4c, the new window already the top one: a
  dialog's highlighter, an open slide, the Volume drawer's glass), and an effect caught there would
  stand frozen until the window goes. It runs on and shows again for what is left once its window
  is in front.
- Side keys: at each key's first `EVT_KEY_DOWN` (the window manager's `EVT_KEY_DOWN_BEFORE`, bound by
  `kp_seek_boot`), not its repeats (`kp_rip_held`, cleared at its key up). The key does its job as
  before; the tab only draws.
- Wheel: after each step of the volume strip ([volume](volume.md) "Key HUD"), so not when stock's
  dialog takes the key. The strip at the top stays.

## Symbol tab

- `KR_TAB_W` x `KR_TAB_H` (52 x 46) at the edge, `#2C2C32` at `KR_TAB_A` (245), its outer end
  round (`KR_TAB_R` 23; `KR_TAB_HID` more px of it under the edge, so its inner end rounds off
  there too). An accent bar (`pal_fill`; Neutral's is the light fill) `KR_BAR_W` x `KR_BAR_H`
  (9 x 28), `KR_BAR_HID` px of it under the edge, and the white symbol centred `KR_SYM_X` (29) px
  from the edge.
- Out `KR_TAB_SLIDE` px over `KR_TAB_IN_MS` (110 ms, eased out), held to `KR_TAB_HOLD_MS` (470),
  back in by `KR_TAB_MS` (620).
- The symbol is what the press does: Previous or Next (two triangles), and for play / pause the
  player's state at the press (`mclGetPlayStatus`: pause bars while playing, else a play
  triangle). Symbols stay upright and point the screen's way.
- One tab: the same key while it shows keeps it out and changes its symbol in place (pressed while
  going back in, it goes on out from where it is, then holds again); another key moves it there
  (its old spot repainted first) and it comes out from the edge.

## Wheel notches

- Bars `KR_NOTCH_T` (3) px thick, `KR_NOTCH_GAP` (13) px apart, `KR_NOTCH_SIDE` (4) a side of the
  wheel's level; each `KR_NOTCH_MIN` + `KR_NOTCH_ADD` x cos(distance) px long (24 in the middle),
  the notch nearest the middle in the accent, the others white at `KR_NOTCH_A` (191) fading
  outward. Both go through `ui_ink`: on Light Mode's paper the ink is black and Neutral's accent
  dark, as the grid's accent dot.
- One step rolls the column one notch (up the screen for volume up), eased toward it
  (`KR_NOTCH_TAU` 45 ms), never more than `KR_NOTCH_STEP` (3/8 of a notch) in a frame, so a late
  frame cannot read as a roll the other way.
- In over `KR_NOTCH_IN_MS` (110) from a turn's first step, held `KR_NOTCH_HOLD_MS` (420) after
  the last step, out over `KR_NOTCH_OUT_MS` (200).

## Where

The screen y of each key's centre and of the wheel's, portrait: `KR_Y_PREV` 75, `KR_Y_PLAY` 171,
`KR_Y_NEXT` 245, set from measurements on a player (the 3.2 inch 320 x 480 panel is about 7.1 px
a mm), and `KR_Y_WHEEL` 61. With Swap Prev / Next on, the physical key is found from the mapping
in use (`kp_key_swapped`); the symbol is the key's code, with stock's Screen Rotation swap applied
as `on_wm_keyup_fun` does. Under Screen Rotation (`ROTATEMODE` 1) the keys and the wheel are on
the other edges, upside down: places are mirrored, and the column's roll turns with them.

## How

- One view per edge (`pod_kripple0` the tab's, `pod_kripple1` the notches'), made on the window at
  the first press, only as big as its effect (the tab's 52 x 46, moved to the key; the notches'
  `KR_NOTCH_W` x `KR_NOTCH_H` at the wheel), so a frame repaints that spot of the page and no more.
  The last child of the window (restacked over a child made since), insensitive (touches go to the
  page under it), painted in its own `EVT_BEFORE_PAINT` (`kr_paint`).
- Shapes are rows of `canvas_fill_rect`, each with a partly covered pixel at its ends
  (`kr_span`), cut to the view.
- One frame timer a view (`kr_anim`, `M1_FADE_MS`) while its effect runs; at its end the view is
  hidden. No timer: nothing (the view stays hidden).
- The views go with their window (`EVT_DESTROY`, `kr_gone`). A press over another window destroys
  the old view first (from the key handler, never its own callbacks) and makes one there.

## Limits

- Nothing while a dialog, popup or slide is in front, on a landscape page, or with the screen dark.
- The notches never paint above screen y `VH_H` (30), where the volume strip shows at each step: on
  a window under the status bar the strip is the bar's, over them; on a page from the screen's top
  it is the page's own child, and the notches would draw over its number.
- The page tests stub `kr_key` and `kr_wheel` (`test/pod/harness.py`); `test/pod/keyripple.py` runs
  the real ones.
