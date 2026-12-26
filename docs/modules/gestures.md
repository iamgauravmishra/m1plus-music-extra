# Gestures

**Sources:** `patch/scroll.c`, `patch/edgeback.c`, `tools/pod.py` (`patch_scroll`, the Home swipe
edits), `SCROLL_PINS` and `HOMESWIPE_EDITS` / `HOMESWIPE_PINS` in `tools/pod_pins.py`.

Three gestures reach every page: the swipe up to Home (stock's, retuned), the left-edge Back (ours)
and the list drags (stock's lists, two holes closed).
Now Playing adds its own: a drag down on the cover page or the grabber closes it, and a double tap on
the cover is Previous or Next ([nowplaying](nowplaying.md) "Close drag", "Double tap"). Radio's Now
Playing closes on a swipe down, without the following ([radio](radio.md) "Radio Now Playing").

## Swipe up to Home

Stock binds three handlers on the window manager (`home_page_init`), so they run before any window's:

- `on_wm_before_tsdown_fun` (`0x4cd8a8`) stores every press's y in `beforechild_pressdown_y`
  (`0xa0a148`, `BEFORE_PRESS_Y`).
- While that is 460 or more (the screen's bottom 20 px), `on_wm_before_tsmove_fun` (`0x4cd880`)
  answers `RET_STOP` to every move, so no child sees one.
- `on_wm_before_tsup_fun` (`0x4cd8fc`) goes Home (`navigator_back_to_home`) for a release more than
  100 px above such a press, and clears the word.

Stock's zone was 30 px (450) and its travel 50 px: a brush of the bottom edge went Home. The three
`slti` immediates are changed in place (`HOMESWIPE_EDITS`: 450 to 460 twice, -50 to -100), each
pinned with its neighbouring words (`HOMESWIPE_PINS`); `demo_diff` allows exactly these words.

A press that is not a Home swipe clears the word on its own DOWN, so its moves come and its release
does not go Home (as stock does after going Home, @`0x4cd970`): Cover Flow's scrubber
([coverflow](coverflow.md) "Scrubber"), the keyboard's Space after a long hold
([keyboard](keyboard.md)), and any press on the Volume drawer ([volume](volume.md)), whose grabber
sits in the zone, so a push up there closes the drawer only.

## Left-edge Back

A press within 24 px of the screen's left edge (`EB_EDGE_PX`) that moves to the right is the page's
Back (`patch/edgeback.c`).

- **Bound once** on the window manager by `eb_boot` (from `home_boot`, as Hold to Seek's keys,
  [keyspower](keyspower.md)): `EVT_POINTER_MOVE_BEFORE`, `_UP_BEFORE`, `EVT_POINTER_ABORT`, then
  `_DOWN_BEFORE`, so a refused bind leaves no half gesture. No hook. A window it follows gets an after-paint and a
  destroy listener once; the ease is a widget timer on it.
- **Which presses.** Below the status bar and above the Home zone (`EB_TOP_PX` 30 ..
  `EB_BOTTOM_PX` 460), on the top main window with nothing over it and no slide running (a page's or a level's, `grid_level_sliding`). That
  window's `btn_return` must be enabled and shown and sensitive up to the window. The Home menu
  hides its navbar, and stock's Home grid has no `btn_return`, so Home has no edge Back. Any other
  press costs two compares.
- **The claim.** The moves are the page's until the finger is `EB_CLAIM_PX` (14) right and at least
  twice as far right as up or down. Then the press is cancelled under the finger as a scroll_view
  cancels one: `EVT_POINTER_ABORT` down the window's target chain, as the Volume drawer does. That
  means no click, no scroll and nothing left grabbed, and the moves and the release are ours
  (`RET_STOP`). A move left, or one 14 px up or down before the claim, gives the press back to the
  page for good.
- **The page follows the finger** from the claim (no jump): the window's children move right
  (at most `EB_KIDS`) and the strip they leave shows the page beneath, the picture every slide
  takes of it (`window_manager_snap_prev_window`, as Now Playing's close drag), painted after the
  window's children. The picture is held only during the gesture (one screen, 600 KB). No picture
  or too many children: the page stays put, as before.
- **The release.** A claimed release `EB_BACK_PX` (56) or more to the right, and no further up or
  down than right, sends `btn_return` the click AWTK's button sends (`EVT_CLICK`, the button as
  target). The page's own Back runs: its saves, its select mode, its slide. While it follows, the
  page first eases on to the right edge (`EB_ON_MS`), where the picture covers the window, and
  then closes **with no slide**: the slide out's preparation can lay the windows out again
  (`window_animator_prepare` > `window_manager_check_and_layout`), which puts the moved children
  back, so its picture of the page would show it a second time. Only for that click and that
  window: its `close_anim_hint` is `""` while the click runs, and `eb_closing(win)` answers 1 then,
  so `m1_close_as` (our pages' slides, fades and drops) and `cg_back` (the shrink into a card) set
  none of their own. A Back that leaves the page open (select mode, a level up, a confirm) gets its
  own hint back (at most `EB_HINT` bytes) and eases back. A shorter release eases it back (`EB_HOME_MS`) and does
  nothing else; a press while it eases waits. A release after another page came to the front does
  nothing either.
- **A drag cut off.** An abort that reaches the window manager (the screen going off,
  [keyspower](keyspower.md) hook 44) puts a following page back in its place at once. A move while
  another window is on top (a dialog, a page) ends the drag: the move is the window's, and the page
  eases back.
- **What keeps a press for the page.** A control under the finger that drags sideways, found at the
  claim on the window manager's target chain (`W_GRAB` before `W_TARGET`, as AWTK follows it):
  - a horizontal `slider`;
  - a `slide_view` past its first page (Now Playing's pages: on the first page the edge swipe is
    Back);
  - a `scroll_view` that slides sideways and is scrolled right.

  A page's own surface says so with `eb_cancel` from its press: Cover Flow's shelf and scrubber,
  and the 10-Band sliders. Now Playing's seek bar starts at x 28, outside the strip.
- **Kill switch.** Read once, at the bind: with `/mnt/mmc/m1plus-off` nothing is bound.

## List drags

A swipe on a list must never play the song under the finger, and a touch on a list that is still
coasting must stop it and press nothing. The fix is one data word in AWTK's input path, not a code
hook: nothing of the stock text is overwritten, and it runs only for touches inside a `scroll_view`.
That covers every stock list (`list_view > scroll_view > list_item`: Songs, the queue, Folders,
Artists, our menu and settings lists) and the Albums grid / list. Cover Flow has its own touch layer.
Our lyrics page has no slidable axis, so this does nothing there; its own listeners handle it
([lyrics](lyrics.md)).

### The stock paths

- Pointer events go to the window, which dispatches to each widget: an optional
  before-children slot (zero in stock), then the **children first**, then the widget's own handler.
- **A `list_item`** on DOWN becomes pressed, grabs its parent (every later event of the gesture
  reaches this row) and arms a 30 ms timer for the pressed look. On MOVE of 11 px or more it
  cancels. On UP it dispatches a click if it is still pressed, with no position check. The abort
  event (`EVT_POINTER_DOWN_ABORT`) clears the press, so the following UP is no click.
- **A `scroll_view`** tracks pressed, dragged, the press position and the running scroll animator
  `wa`. On MOVE it decides by the slidable axes only (10 px or more, always true for
  `snap_to_page`): it then sends the abort to the children, marks dragged and returns without
  scrolling; later MOVEs scroll from the press, so the list jumps the 10 px of the claim, but not
  while `wa` is set. On UP it decides the fling: a fixed 200 ms animator, and none when the press
  lasted 200 ms or more. **The abort is never sent from UP**, and the UP reaches the scroll_view after its rows.

### Holes in stock

1. The row cancels only on a MOVE of 11 px or more, the scroll_view on 10 px or more. A gesture
   without such a MOVE (sparse samples in a quick flick: DOWN, one MOVE of 5 to 9 px, UP 60 px away;
   or DOWN and UP only) reaches the row's UP still pressed, so the row **clicks** (a song starts)
   while the scroll_view flings.
2. Nothing in DOWN looks at `wa`: a touch on a coasting list presses the row under the finger and
   the tap clicks it. The drag that follows does not move the list until the animation ends.

### The fix

The scroll_view vtable's before-children slot (zero in stock) is set to `m1plus_scroll_event`
(`demo_diff` allows exactly this word). It sees the event before the children:

- **DOWN on a coasting list** (a live animator on this scroll_view, not `snap_to_page`, or the
  glide below): destroy the animator or end the glide, run the stock end handler (clears `wa`, sends the end events), let the scroll_view take
  its own press and return stop. The rows never see this DOWN; a drag scrolls from the touch and a
  tap is no click.
- **UP after a late drag** (pressed, not dragged, released at least 10 px from the press along a
  slidable axis): send the same abort the stock MOVE path sends, before the rows see the UP. The row
  drops its press and the release is no click; the fling is unchanged.
- **A lifted Home pin or playlist row** (`m1_lift_sv` is this scroll_view, set by [pins](pins.md) and by Edit mode's reorder, [select mode](selmode.md) "Reorder": playlists and My Stations): the `yslidable` byte is
  cleared before anything else, on every event, so the list neither slides with the drag nor sends
  the late-drag abort at the drop. One load and one compare for every other list. The sideways rows
  on Home (Your Mixes, Continue, Your Months, the pins' pages) set it too once a swipe is theirs.
  The list's pressed and dragged bytes are cleared with it, so its UP or abort only ungrabs: the row
  gives `yslidable` back in its own UP handler, before the list's, and the list would otherwise
  take that release as its own (stock's fling, the glide's lift point).
- MOVE, key and wheel events: three compares and out. Only slidable axes count, so a horizontal drag
  in a vertical list (a slider in a settings row) is not aborted.

### The glide

Settings > Developer > Lists > **Original Scrolling** (`list-scroll-original`, `scroll_orig_setting` /
`scroll_orig_toggle`) chooses it. On (no file, the default): every list keeps stock's fling and none
of what follows runs (no samples, the press time and position left to stock, no timer); the fix
above (a touch stops a coasting list, a swipe clicks nothing) stays. The list also gets 1.27.0's
touch times: `sc_stamp` sets each DOWN, MOVE and UP's time to `time_now_ms` before the rows and
stock's handler see it, as stock's `emitter_dispatch` stamped it when the main loop got to the
event (the touch thread's stamp, below, is for the glide, Cover Flow and the close drags). Samples
a busy frame held back share one time again, so stock's velocity, press time and 200 ms test read
what they read in 1.27.0. Off: the glide. The file is
read at the first touch and the switch sets the state at once (turning it on stops a running glide
where it is), with no restart.

The UP's fling call (`scroll_view_scroll_to(sv, x, y, 200)` at `FLING_SITE`, payload hook 55) is
`sc_fling`. While the finger is on a vertical list (y-only, not `snap_to_page`) the hook keeps the
last `SC_GLIDE_SAMPLES` samples (the press, the moves, the release: screen y and touch time),
stores each MOVE's time as the press time (so stock's 200 ms test reads "the finger was still
moving at the release", not "the press was short") and, once the list claims the drag, sets the
press position to where the claim happened: the list follows the finger with no jump.

- **The touch time.** Stock stamps a pointer event in `emitter_dispatch` when its time is 0, which
  for the panel's samples means when the main loop gets to them: a frame that held samples back
  (a cover decode, a heavy paint) gave them all one time. Hook 45 (`kp_ts_dispatch`,
  [keyspower](keyspower.md)) now stamps each sample with `time_now_ms` on the input thread as the
  panel gives it; the glide, Cover Flow's shelf and Now Playing's close drag read that time.
- **The speed** is the slope of the least-squares line through the samples of the last
  `SC_GLIDE_WIN_MS` (60 ms) up to the release, so one sample early or late moves it little;
  capped at `SC_GLIDE_MAX_PPS`. When the samples of the last `SC_GLIDE_TAIL_MS` give under 3/4 of
  it (a finger slowing before it lifts), that speed. A finger that stood `SC_GLIDE_STAND_MS` (50 ms)
  or more before it lifted gives no glide. A release at the last move's place within
  `SC_GLIDE_LIFT_MS` is the panel repeating that move as the finger lifts: the window ends at that
  move. Samples read in a burst share a time: each counts `SC_GLIDE_DT_MS` after the one before.
  With no other sample in the window, the last step counts when it moved `SC_DRAG_PX` (moves a full
  queue dropped).
- **The lift point.** Stock's UP keeps the offset of the last MOVE; the hook first moves the list
  by the release's own step, so it ends where the finger lifted, glide or not. A list pulled past
  an end keeps its pull, which stock springs back.
- **Stock's test.** Under `SC_GLIDE_MIN_PPS` (200 px/s), a whole drag under `SC_GLIDE_SHORT_PX`
  (24 px) slower than `SC_GLIDE_SHORT_PPS` (500 px/s, a nudge), or a release `SC_FLING_MS` or more
  after the last move (stock's no-fling case, pinned), it calls stock with the offset at the lift
  point. Stock's own target
  is not used: its velocity reads 0 for a flick whose only move claimed the drag, or whose samples
  share a time, and the list would not move at all.
- **The glide.** Android's fling law (`sc_fling_law`, after OverScroller's
  `getSplineFlingDistance` / `getSplineFlingDuration`, AOSP, Apache 2.0; our own code): with
  `l = ln(0.35 v / C)`, `C = SC_FLING_C` (1002 px/s², the panel's 206 dpi) and `R = ln 0.78 / ln 0.9`,
  the list goes `C exp(R / (R − 1) l)` px in `exp(l / (R − 1))` s. Distance and time both grow
  with the speed: 300 px/s goes 20 px in 0.19 s, 800 px/s 110 px in 0.39 s, 1500 px/s 326 px
  (5 rows of 64) in 0.62 s, `SC_GLIDE_MAX_PPS` (3200 px/s, one swipe's cap) 1216 px (19 rows) in
  1.09 s. One widget timer (`SC_GLIDE_FRAME_MS`) moves the list along `d (1 − (1 − t / T)^K)`,
  `K = 1 / 0.35` (a 65-entry table, interpolated; no `pow` in the frame), clamped to the list's
  ends: it leaves at exactly the finger's speed, eases into its end with no overshoot and stands
  still at `T`. Its speed, for the quick swipes and `m1_glide_fast`, is the curve's slope.
- **Quick swipes add up.** A press on a gliding list stops it and keeps its speed then. A swipe the
  same way released within `SC_GLIDE_STACK_MS` of that press, when it and the stopped glide were
  each at least `SC_GLIDE_STACK_MIN_PPS`, adds it, up to `SC_GLIDE_STACK_PPS` (5000 px/s); a slower swipe, a swipe the other
  way, a tap or a later swipe starts from the finger's speed alone. A jump
  meanwhile (`m1_scroll_stop`, the A-Z rail's) drops it, and a list whose sliding is held (a lifted
  row, `m1_lift_sv`) flings nothing.

- It stops where it is when the offset is not the one it set (another writer: a jump, a reload),
  when a stock animation starts or the list is pressed, and at its `T`. Its end runs
  stock's end handler, as a fling's end does.
- `m1_glide_fast` tells `grid_moving` ([albums](albums.md)) that covers wait while the list is faster than
  `SC_GLIDE_DECODE_PPS`. `m1_scroll_stop` stops either kind of coast, for the pages that change a
  list in place (the Albums and Stations mode switches, Songs, the A-Z rail, Playlists' reloads).
- A sideways list, a page-snapping one, no timer or the kill switch: stock's call, unchanged.

### Safety

- The pinned words (`SCROLL_PINS`, and `FLING_PINS` for the glide: the call, its arguments, the
  press-time accesses and the callees' prologues) must all match or the build refuses, and the slot must be zero.
- The hook runs on the UI thread in the input path, and the glide in its own widget timer on the
  list (removed with it). No allocation, no log, no syscall on the hot path.
- The kill switch (`home_off()`, both files) is read once, at the first press, and the hook and the
  glide are then a no-op for the session. Creating the file
  mid-session takes effect at the next start.

### Limits

- Any scroll animation counts as a coast: a touch within the 200 ms of a programmatic scroll (a list
  scrolled to the playing song) stops it and is not a tap; tap again.
- A swipe starting on a button inside a row (the Main Menu's up arrow) is aborted like any swipe. A
  plain tap on that button still clicks it.
- The abort threshold is the stock 10 px. Scrolling on the first MOVE (the other half of the "not
  following" feeling) is a separate change.
