# Volume page

**Sources:** `patch/volume.c`, `tools/pod_pages.py` (`VOLUME_PAGE`, `VolumeCard`), `tools/pod_ui.py`
(`cards_volume`), `tools/pod_settings.py` (`VOLUME_*`), `tools/mod_icons.py` (`VOLBAR_*`,
`vol_capsule`, `vol_ink`), `tools/pod_pins.py` (`VOLUME_PINS`, `VOLKEY_PINS`), `tools/pod.py` (hooks 33 and 46); stock
`dialog_volume_dialog_init` (`0x47ee7c`) and its handlers `0x47e0c4` .. `0x47ed90`, `on_wm_tsup_fun`
(`0x4cdb7c`). **Tests:** `test/pod/volume.py`.

Our own page (`m1plus_volume`, window `m1plus_volume_page`, title Volume) replaces stock's full-page
volume screen (`dialog/volume_dialog`) when the status bar is tapped. Stock's volume logic is not
repeated: the page holds stock's widgets by stock's names and binds stock's own handlers to them with
the window as context, as the [Max Volume page](playset.md#loudness-pages) does. Stock's dialog stays
the fallback. The hardware volume keys show a live copy of stock's strip ([Key HUD](#key-hud)), not stock's modal dialog.

## Page

- **Drawer**: the page opens as a drawer under the status bar. `vd_start` hides the navbar
  (`navigationbar_view`, names kept, insensitive), moves `pod_listview` to y 0 and cuts it at
  `VD_LIST_H` (388: the card and the four rows end at 378, so all of it shows), and paints the grabber
  (`drop_grabber`, 36 x 5, the pull-down's) centred at y `VD_GRAB_Y` (435, 1 mm above where it was) in
  the window's `EVT_AFTER_PAINT`.
- **Glass**: as it opens, `vd_glass_make` takes stock's picture of the page beneath
  (`window_manager_snap_prev_window`, the whole screen, as a slide takes it; only while our window is
  the top one, nothing slides and no dialog highlighter is up) and makes the glass from a copy
  (`patch/ccfrost.c` `gl_copy`, `gl_frost`: the Control Center's blur, keeping at most `VG_KMAX` / 256
  of its distance from the tint and less over a bright page, so the brightest point under the rows
  stays within `VG_VMAX` of the tint: the greys keep 4.5:1 over the glass card). The window's own colour is then clear in every state and its
  `EVT_BEFORE_PAINT` (`vd_paint_bg`) draws the sharp picture and the glass over it at the content's
  alpha (`gl_draw`). The page is drawn for the glass (`tools/pod_ui.py` `glass_page`): the card
  pieces `pod_cdg_*` (the first card one picture of all of it, `pod_cdg_volcard`: one layer, no seam; white at 0x1C, pressed 0x38: over black they are the `#1C1C1C` card; the
  accent tints a pressed one as a glyph, Light Mode flips them as the other pieces), the greys
  `#C8C8C8`, white hairlines at 0x1A and the lighter chevron `pod_chev_g`. Back in front
  (`EVT_WINDOW_TO_FG`) with another page beneath or another tint, the glass is made again, at once or
  every `VD_RETAKE_MS` while anything slides (the glass before it shown meanwhile). A paint in another
  tint than the glass's (Light Auto switched by the clock while the drawer is open) does the same.
- **Motion on glass**: stock's slide is off (`open_anim_hint` ""): the content (the list and the
  grabber) slides in from `VD_TRAVEL` above as the Control Center's panel does: `VD_STEP` (60) px a
  tick of a `VD_FRAME_MS` (10 ms) timer, an even speed (stock's slide timer `0x47596c`), moving from
  the first frame shown (or after `VD_SHOW_WAIT_MS`), the glass's alpha with it.
  The window's `EVT_POINTER_*_BEFORE` handler (`vd_touch`) takes a swipe up of `VD_SWIPE_PX` at least
  twice as tall as wide (from that move the moves are the drawer's, so the bar under the finger
  stops, and the press under the finger is cancelled, `vd_cancel_press`, so no row stays pressed);
  from there the content follows the finger. A release `VD_CLOSE_PX` or more up, or
  `VD_FLICK_PX` up at `VD_FLICK_V` px/s or faster, slides it on out the same way, then the window closes with no slide
  (`m1_close_still`); a shorter one slides it back. A tap at or below `VD_PANEL_H` (under the last row: the grabber and the space
  round it) slides it out the same way. As the content starts to leave (a drag's claim, a tap's
  close) the sharp picture is taken again (`vd_sharp_again`, the glass kept), so the page beneath shows
  as it is now (a playing page's progress) and the close has no jump. A press while the content
  slides is swallowed; a press on the volume bar is never a drawer drag.
- **No glass** (no picture, no memory, a format the blur does not take, a slide on the way): the
  page's black, `M1_PULL` from `open_page` (`m1_pull_in`), and a swipe up or the tap below closes it
  with the same hint played back (`m1_close_up`); the panel does not follow the finger.
- **Volume card** (card pieces stacked, 150 px with 12 px padding at the sides and under the bar, and a 10 px gap under it in the same list
  item): the number `pod_volnum` (60 px, the bold face) at the left of the first row with the round
  minus and plus buttons (`btn_dec`, `btn_add`) at the right; under it the grey line `pod_volinfo`,
  "Headphones", "Line Out", "USB DAC" or "Bluetooth", plus " · Max 80" while Max Volume is below 100
  and the output is not Bluetooth (stock does not enforce Max Volume there); below that the bar.
  Stock's `vol_label` is hidden and insensitive: stock's refresh writes "VOL: 42" into it.
- **Bar** (x 22 .. 298, 52 px high, y 98): stock's `vol_slider` (0 .. 100) is invisible and keeps the
  touch and the drag (hit testing ignores `visible`; `dragger_size` 2, so the finger and the fill's
  edge agree). Over it `pod_volbar`, an insensitive transparent view, is painted in its own
  `EVT_BEFORE_PAINT` (`vp_paint`) from baked images, decoded once as the page opens
  (`m1_asset_rgba`) and freed on `EVT_DESTROY`:
  - `pod_vol_track` and `pod_vol_fill`: 276 x 52 capsules (both ends half circles, radius 26), the
    track `#3A3A3C`, the fill white. The fill is blitted from x 0 up to `value * 276 / 100`, so its
    edge is a straight vertical cut clipped by the capsule outline (at low values only a sliver of
    the left cap). No thumb.
  - **Max tick**: a 2 px line `#6A6A6E`, 12 px short of the top and bottom, at `max_volume * 276 /
    100` (centred, kept inside the bar), shortened in the capsule's end caps to the chord at its
    column less 1 px (`vp_chord`; none if nothing fits), so it never leaves the outline; only while Max Volume is below 100 and the output is not
    Bluetooth, as the "Max" text.
  - **Speaker glyph**: `pod_ci_volume` (white) and its black twin `pod_vol_ink`, 24 px, centred 26
    px from the bar's left end, split at the fill's edge: dark over the fill, white over the track.
  - The value is `volume`, or `btsource_volume` on Bluetooth. Every refresh invalidates the bar.
  - A failed decode leaves the bar unpainted (nothing leaks).
- **Second card** (10 px under the first): the generic Settings rows Max Volume (value: the number;
  opens the Max Volume slider page), Channel Balance (value: the balance; opens its slider page),
  Volume & Sound (no value) and Output (value: Headphones, Line Out, USB DAC or Bluetooth, `vol_out_key`;
  opens Settings > Playback Settings > Output, `pod_open_psoutput`). Their values refresh on `EVT_WINDOW_TO_FG`
  (`page_refresh`). A tap runs `volpage_go` (from `on_row`, `patch/m1plus.c`), which opens the
  target through `pd_open_page` (`patch/pulldown.c`): in front, left alone; in the stack, the windows
  it opened are closed and it is restacked; else it is opened. A page of ours keeps one window.
  The Settings rows for Gain, Max Volume, Channel Balance, Equalizer, Volume & Sound and Output (`open_shared`, `patch/m1plus.c`), the
  Control Center Equalizer tile and the status bar tap take the same helper, so a picker opened
  from any route is never doubled. What a page "opened" is recorded, not inferred from the stack
  (opener table, [pulldown](pulldown.md)): a window above or below it that another route opened is
  never closed, so Back returns to where the user came from.
- **Entry:** a tap on the top 42 px of any page (stock's window-manager pointer-up handler, x 80 ..
  269) calls `vol_tap_open` (hook 33, tap only, never reads the kill switch). Our page in front: left
  alone; in the stack: the windows it opened (its Max Volume / Channel Balance / Volume & Sound / Output pages and their
  pickers) are closed and it is restacked, whatever else is above it; else opened (rooted: no
  opener). Stock's
  `navigator_to_with_context` runs when ours will not open, and when stock's own volume dialog is the
  window in front (its strip keeps stock's behaviour). The Tap for Volume switch (Settings > Buttons &
  Power, `volume-tap`, default on, read at each tap) off makes the tap do nothing, unless stock's
  strip is in front. The tap also does nothing while the VU Meter or Vinyl page is in front
  (`vupage_front`, `vinyl_front`): their top strip holds their own keys ([vu](vu.md), [vinyl](vinyl.md)).
- **Keys:** the hardware volume keys keep working on the page: a wrapper on the window's
  `EVT_KEY_UP` runs stock's key handler (`RET_STOP` when it stepped).
- **Refresh:** `volume_showpage` is set to 2, then stock's refresh (`0x47e0c4`) runs, then our number,
  line and bar are written from the same words: on open, after every change, on `EVT_WINDOW_TO_FG`.

## Key HUD

A volume key steps the volume at once and shows stock's strip redrawn as a live view over the status
bar, instead of stock's modal dialog (its asset has `highlight="default(alpha=0)"`, so AWTK paints a snapshot of the screen
under it: Now Playing's progress, lyrics and the clock freeze, and the dialog grabs input for its
3 s). Hook 46 (`vol_key_open`, `VOLKEY_SITE` `0x4cdee0`, [addresses](addresses.md)) replaces the
`navigator_to_with_context("dialog/volume_dialog", 1)` call of `on_wm_keyup_fun`; the three loads of
a0 before it (`0x4cdebc`, `0x4cded4`, delay slot `0x4cdee4`) are nops, so the hook gets the key event
and 1. The key's backlight / key-lock gates and the `ROTATEMODE` swap of the key have already run;
the hook reads the key at event + `0x18` and never writes the event. A key press, never the boot path.
With `/mnt/mmc/m1plus-off` present it makes stock's call at once: no strip, no step of ours.

- **When:** the key is `0xdc` / `0xdd`, a top main window exists, the window in front is that window
  (a dialog or popup in front would hold the strip under its snapshot) and it is not stock's
  `volume_dialog`, and the strip can be made. Anything else, or any failure, is stock's call with the
  pinned string `0x74df08` and ctx 1, decided before the step so a fallback never steps. Our Volume
  page and Cover Flow (Volume Buttons on) stop their keys first, so no strip shows there.
- **10-Band pick:** while the 10-Band editor is in front with a band picked, the hook asks
  `tenband_volkey` first: the key steps that band 0.5 dB and nothing else happens (no volume step,
  no strip; [peq](peq.md)).
- **Strip:** `pod_volhud`, a `VH_W` x `VH_H` (320 x 30) insensitive view at screen (0, 0), exactly
  over the status bar: the last child of the `system_bar` window (`m1_status_bar`), or of the top
  main window when that window starts above the bar's bottom (full screen; its own x / y are
  subtracted). It is stock's strip as the dialog's first 30 rows lay it out, painted in its own
  `EVT_BEFORE_PAINT` (`vh_paint`): a `VH_BG` (black) fill, the page's speaker glyph (`pod_ci_volume`, or
  the dark `pod_vol_ink` in Light Mode) at x 10, a square-ended bar 230 x 8 at (40, 11) (stock's is
  240 wide; 10 px shorter so a 100 fits after it) with the
  track `#333333` (stock's `volume_bg`) and the fill up to `value * 230 / 100` in the accent
  (`pal_fill`), or stock's orange `#FE7E40` (`volume_fg`) under Neutral. The Max tick (`VB_TICK`, 2 px,
  2 px past the bar's top and bottom) shows at Max Volume below 100, not on Bluetooth. The number is a
  20 px white label child, as wide as its text and right aligned to x 314 (`VH_NUM_R`). The value is
  `volume`, or `btsource_volume` on Bluetooth. The fills go through `ui_ink` and the label's colour
  through the style hook, so Light Mode flips the strip as it flips the bar. The page under it keeps
  painting and taking touches.
- **A press:** the view is made (or reused when it is on the same host; on another host it is
  let go and made there; a reused view is restacked last, over any child made since, the bar's own
  icons included), then stock's step runs with the view as its window (`VOLP_ADD` /
  `VOLP_DEC`: Max Volume, Bluetooth, `set_devicevolume`, save, refresh, reset), then stock's stop
  `VOLP_STOP` removes the 3 s timer they add. The view as the window is deliberate: stock's refresh
  looks up the dialog's widget names (`label_vol`, `vol_slider`, ...) in it and finds none, whereas
  the Max Volume and Boot Volume pages carry those names. `volume_showpage` is not written. Then the
  number is set, the view invalidated and our 1500 ms timer restarted (`widget_remove_timer` + `widget_add_timer`).
- **End:** the timer's callback slides the view out (Motion), then hides it; the view, its label and
  the two bitmaps stay until their host goes. The next press on the same
  host shows the same view again. On another host the old view is destroyed at once
  (`widget_destroy` from the window manager's key handler, never from its own callbacks) and a
  new one is made there. The view's `EVT_DESTROY` (`vh_gone`, also called just before that destroy)
  frees the bitmaps and removes the timer. A timer that will not start hides the view at once.
- **Motion** (`vh_anim`, one widget timer of the view at `M1_FADE_MS`, eased out): the strip slides
  down from just above the screen when it shows (`VH_SLIDE_MS` 140) and back up when the 1500 ms
  timer ends, then hides and returns to its resting y. A press while it slides out turns it back
  from where it is. Each step glides the fill from its drawn width to the new one (`VH_GLIDE_MS`
  120, `vh_fw`). A frame timer that will not start: the strip is in place, or hidden, at once.
- **Limits:** no touch handling (the view is insensitive), no global paint hook and no
  main-loop work. With the screen off the step and the strip still run; the timer cleans up.
- **Under a dim:** the bar's sheet dim (`bar_scrim_paint`, patch/common.c) leaves out the strip's
  rectangle while it shows or slides on that bar (`vol_hud_rect`), so a key pressed while a sheet
  dims the page shows the whole strip.
- **Wheel notches:** after each step the hook calls `kr_wheel`, which rolls the notches at the
  screen's right edge level with the wheel one notch ([keyripple](keyripple.md)).

## Interfaces

Stock state read or written only by stock's handlers: `volume` `0x98119c`, `btsource_volume`
`0x981198` (used instead of `volume` while `headset_output == 2`), `max_volume` `0x981194`,
`headset_output` `0xa0a130`, `dacoff_time` `0x98116c`; saves `PLAYSET VOLUME` / `BTVOLUME`. The
page's only own write is `volume_showpage` `0x980e20`. The bar's constants are `VB_*` in
`patch/offsets.inc` (checked against `tools/mod_icons.py`); the second card's rows are
`POD_PAGES[POD_VOLUME_PAGE].rows` (Max Volume, Channel Balance, Volume & Sound, Output). The drawer's
constants are `VD_*` and `VG_*` in `patch/offsets.inc`; the glass is `patch/ccfrost.c` `gl_*`.

## Constraints

- Stock widget names are kept; hidden widgets are insensitive (the slider is invisible but must stay
  sensitive).
- No volume arithmetic, clamp, save or `set_devicevolume` call of ours.
- Page-owned paint only: no global paint hook, no main-loop or timer work. Round shapes come from
  baked images (a small or translucent `round_radius` view renders square on the device).
- Every stock handler ends in `0x47e88c`, which adds the dialog's 3 s auto-close timer to the window
  (callback `0x47e090` closes it). Ours is bound to the same events first, so it runs after stock's,
  and calls stock's stop `0x47e458` (then refreshes); the key wrapper does the same itself. If our
  handler cannot be bound, stock's is not bound. The dialog's `0x12c` / `0x12d` / pointer-up handlers
  (`0x47e534`, `0x47e7c4`, `0x47e7fc`) are never bound.
- The page is a normal window, not modal: the hook returns at once.
- Stock's refresh branches on `volume_showpage` (1 = the key strip's widgets): it must be 2 before
  every refresh.
- The page refreshes only on its own changes and on `EVT_WINDOW_TO_FG`; a volume change made under
  it (Bluetooth remote volume, SyncLink) shows on the next refresh. Any timer would have to be
  page-owned and stopped on `EVT_WINDOW_TO_BG` / destroy.
- The tap hook also fires on our page's own top strip (x 80 .. 269): left alone. The navbar's Back
  (0 .. 80) and Now Playing (260 ..) overlap 260 .. 269.

## Stock facts

**Openers of `dialog/volume_dialog`** (name string `0x74df08`; window name `0x74df20`). The status
bar tap is hook 33 ([addresses](addresses.md)): `on_wm_tsup_fun` `0x4cdb7c` (`widget_on(wm, 0x103)`
from `home_page_init`, every page, not boot-reachable) calls `navigator_to_with_context(name, 2)`
`0x4d207c`, which opens the dialog modally; ours is a plain `window_open`. Gates: `standby_mode`
`0xa0a100` != 2, `boot_guidestep` `0xa0b470` <= 0, `carmode_startflag` `0xa0a0fc` != 2, event x in
80 .. 269, event y and `pressdown_y` `0xa0a150` < 42; after it `reset_poweroptions_timer(1,1,1)`
and `dacoff_time` cleared. The volume keys (`0xdc` / `0xdd`, `on_wm_keyup_fun` `0x4cdc4c`, site
`0x4cdee0`, hook 46) open it with ctx 1: stock never steps the volume there, the dialog does when it
receives the key (the first press only shows the strip). `0x4cdfa0` and `0x4e7e28` close it when it is the top window.

**The dialog** (320 x 42 root; init `0x47ee7c` stores `ctx` in `volume_showpage`: 1 = the 30 px
strip `view_page1`, 2 = the full page `view_page2`): `btn_return`, `label_title`, `vol_label`
(24 px, "VOL: 100"), `slider vol_slider`, `btn_dec`, `btn_add`. Handlers: `btn_return` click
`0x47e56c`, `btn_add` `0x47ea94`, `btn_dec` `0x47ebe0`, `vol_slider` EVT_VALUE_CHANGING (`0x11d`)
`0x47ec18`; the window's KEY_UP `0x47ed90`, POINTER_UP `0x47e7fc`, TO_BG `0x47e534`, TO_FG
`0x47e7c4`. `slider_set_value` fires `0x11b` then `0x11c`, never `0x11d`, so the refresh does not
re-enter the slider handler.

**Stepping:** inc `0x47e968` / dec `0x47eacc` step by 1 (guards `volume < 100` and `< max_volume`,
`volume > 0`; on Bluetooth `btsource_volume`, no Max Volume), call `set_devicevolume`, save
`VOLUME` / `BTVOLUME`, refresh, `0x47e88c`, `reset_poweroptions_timer`. The slider handler pulls the
slider back to `max_volume` when above it (off Bluetooth). The key handler swaps `0xdc` / `0xdd`
under `ROTATEMODE` `0xa0a1bc` == 1, passes the gate (`backlight_status` `0x981170` != 0,
`keylock_flag` `0xa0a1c0` == 0 or `keylock_mode` `0x981178` == 2) and returns `RET_STOP`. The
refresh `0x47e0c4` writes `vol_label` and the slider on the page branch, every lookup null-checked.
Back stops the timer and closes. The value is the volume itself (0 .. 100); the Max Volume cap is
in the handlers, so the bar may show a value above the tick for an instant while dragging. Nothing
is saved on close.

**Output and value texts** (our existing code): `peqout_current()` (`patch/peqout.c`) names the
output (`mclGetOutputWay() == 2` USB DAC; way 0 with `LINEOUT_FLAG` `0xa0a1c7` Line Out; else
Headphones); Bluetooth is `headset_output == 2` (`vol_out_key`, the line and the Output row's value);
pages `m1plus_psmaxvol`, `m1plus_psbal`, `m1plus_psvolume`, `m1plus_psoutput`.
