# Key ripples

**Sources:** `patch/keyripple.c`, the side keys' handler in `patch/keyspower.c`
(`kp_seek_key_down` / `kp_seek_key_up`), the volume strip's hook in `patch/volume.c`
(`vol_key_open`), the `KR_*` constants in `patch/offsets.inc`.

A press of a side key (previous, play / pause, next) sends a soft ring in from the screen's edge
level with that key; a step of the volume wheel sends one from the other edge, drifting the way the
wheel turned. Both are in the accent (`pal_fill`; Neutral's is the light fill). No setting, no hook
of its own.

## When

- Only while the screen is lit, and never under `/mnt/mmc/m1plus-off` or the bad-boot note
  (`home_off`).
- Only over the top main window when it is also the top window, and not while a window slides
  (`m1_sliding`): a dialog or popup in front holds the page under its snapshot.
- Side keys: at each key's first `EVT_KEY_DOWN` (the window manager's `EVT_KEY_DOWN_BEFORE`, bound by
  `kp_seek_boot`), not its repeats (`kp_rip_held`, cleared at its key up). The key does its job as
  before; the ripple only draws.
- Wheel: after each step of the volume strip ([volume](volume.md) "Key HUD"), so not when stock's
  dialog takes the key.

## Look

- A ring of `KR_RING` px grows from the edge to `KR_R` (56 px) over `KR_MS` (520 ms), eased out, its
  disc filled at a quarter of the ring's alpha; both fade from `KR_ALPHA` (150) to 0 as it grows. A
  On the Tinted background (its dark neutrals hold 12 % of the accent, [accent](accent.md)) the
  colour goes `KR_TINT_LIFT` (45 %) of the way to white and starts from `KR_TINT_ALPHA` (220), so
  the ring stands off a page of its own hue. A
  wheel ring's centre moves `KR_DRIFT` (24 px) up for volume up, down for down.
- Drawn as bands `KR_STEP` (2) px tall, two `canvas_fill_rect` a band (the disc, the ring).
- Up to `KR_N` (3) rings per edge at once; a fourth press reuses the oldest.

## Where

The screen y of each key's centre and of the wheel's, portrait: `KR_Y_PREV` 75, `KR_Y_PLAY` 171,
`KR_Y_NEXT` 245, set from measurements on a player (the 3.2 inch 320 x 480 panel is about 7.1 px
a mm), and `KR_Y_WHEEL` 61, the one point both wheel rings start from (4 mm above the key level
measured for the wheel, so neither ring reads as starting lower). With Swap Prev / Next on, the physical key is found from the mapping in
use (`kp_key_swapped`). Under Screen Rotation (`ROTATEMODE` 1) the keys and the wheel are on the
other edges, upside down: x and y are mirrored and the drift turns.

## How

- One view per edge (`pod_kripple0` the keys', `pod_kripple1` the wheel's), made on the window at
  the first ring: `KR_W` wide at the edge, as tall as its rings can reach (the keys' from the
  highest key to the lowest, a radius past each; the wheel's a radius and a drift past it), so a
  frame repaints that band of the page and no more. The last child of the window (restacked over a
  child made since), insensitive (touches go to the page under it), painted in its own
  `EVT_BEFORE_PAINT` (`kr_paint`).
- One frame timer a view (`kr_anim`, `M1_FADE_MS`) while a ring runs; when the last ends the view is
  hidden. No timer: no ring (the view stays hidden).
- The views go with their window (`EVT_DESTROY`, `kr_gone`). A press over another window destroys
  the old view first (from the key handler, never its own callbacks) and makes one there.

## Limits

- No ring while a dialog, popup or slide is in front, or with the screen dark.
- The page tests stub `kr_key` and `kr_wheel` (`test/pod/harness.py`); `test/pod/keyripple.py` runs
  the real ones.
