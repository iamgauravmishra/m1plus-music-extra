# Your Months

**Sources:** `patch/months.c`, `patch/menu.c` (`menu_months`, the Sections page), `patch/home.c`
(`months_start`), `tools/pod_ui.py` (`months()`), `tools/pod_pages.py` (`SECTIONS_ROWS`),
`tools/mod_icons.py` (`pod_ic_months`), constants `YM_*` in `offsets.inc`, texts in `pod_i18n.py`.

A section of Home's list, by default right under the Daily Mix card: a stack of tilted postcards,
one for each past month, each showing the album heard longest that month. A swipe sideways moves
through the months; a tap on the middle postcard plays its album.

No stock hook and no boot work. Home's window events, the section's own events and two timers
(the data timer and the section's widget timer) drive it.

## Look

- **Heading:** "Your Months" (`pod_ym_head`, the Recently Played shelf's label) above the stack. The section is `YM_SEC_H` (292) px with a clear background.
- **Postcard:** a `YM_PAPER_W` x `YM_PAPER_H` (168 x 208) paper (`YM_PAPER_RGB`), the cover a
  `YM_ART` (148) px square `YM_PAD` (10) px in, the month ("November 2026", the Listening Stats
  month keys, 18 px, `pod_ym_month`) at `YM_MONTH_Y` and the album (12 px grey, `pod_ym_album`) at
  `YM_ALBUM_Y`, each cut with an ellipsis to the paper's room. A month exactly twelve back carries
  an "a year ago" capsule (`pod_ym_tag`, `YM_TAG_RGB`) on its cover's top left corner, `YM_TAG_INSET` in.
- **Tilt:** each postcard turns by its place in `ym_tilt` (-2.5 to +2 degrees, a six-step cycle).
  `ym_flat` makes the flat paper (heap, freed after the turn): the cover, then the month, the
  album and the tag drawn in with the labels' fonts (`font_get_glyph` alpha in `YM_MONTH_RGB`,
  `YM_ALBUM_INK`, the paper colour on the tag; the fonts and sizes come from the first paint's
  styles, so nothing is turned before it). `ym_turn` then renders it once into a `YM_BMP_W` x
  `YM_BMP_H` (184 x 224) RGBA bitmap: the pixel centres turned back into the paper, sampled
  bilinearly, a pixel's width of smooth edge, so the lines tilt with the postcard. A postcard not
  turned yet, or turned without a font, paints as a level paper with its lines level at their
  turned anchors.
- **Stack:** the middle postcard at `YM_CX`, the others `YM_STEP` (148) px apart, so the
  neighbours peek in at the sides; the far ones are painted first, so the middle one is on top.
  Dots (`YM_DOT`, `m1_capsule`) at `YM_DOT_Y` under the stack, the current one `YM_DOT_ON`.
- **The ring:** only the middle postcard and `YM_RING` (2) on each side are kept as bitmaps,
  turned one per section tick (`ym_build_one`), the nearest first, never while a finger is on
  the stack or it is settling; the ones past the ring are freed.

## Data

- **Postcards:** the past months, newest first, up to `YM_MONTHS` (12) back; this month is left
  out, and so is a month with no album heard. Each is the month's top album by seconds heard
  (`ls_stats_load(LSS_MONTH, …)`, `top[LSS_ALBUM][0]`: name, artist, and a path from
  `ls_stats_path`). The walk stops at a month with nothing before it (`LSS_EARLIER`).
- **Worker:** `ym_work` runs on a thread of the section's own, never on the UI thread. The data
  timer (`YM_MS`, 100 ms) starts it, so Home's open never waits, and takes the result when done.
  The job is shared (two references, the last frees it): a worker that outlives Home frees its own
  and touches no widget. It reads no clock: the day (`ls_stats_today`) is read on the UI thread
  when the job starts (`localtime`'s buffer is shared), so a load across midnight keeps one month.
- **Cache:** the postcards are kept in memory across Home windows (`ym_cache`, keyed by this
  month). Home's start and each return to the front show the cache at once and load again only
  in a new month. A failed load (no card, the kill switch, no memory) hides the section until the
  next return to the front.
- **Covers:** from the cover cache (`cc_key_of`, then `cc_album_rep_key`; `cc_decode` at
  `YM_ART`), read when the postcard is turned; without one the square stays dark.

## Shown

When Settings > Home Screen > Sections > Your Months is on and there is at least one postcard
(less than a month of history shows none). Otherwise hidden and insensitive (`menu_months`, the
shelf's `mn_section`), so it takes no height.

## Touch

- **Swipe:** a drag past `YM_DRAG_PX` (8, under the list's 10 px drag threshold) that is more
  sideways than up or down moves the stack with the finger (a third of it past the ends). From
  then the list does not slide until the release (`ym_lock`: its `yslidable` off, kept off by
  `m1_lift_sv` as a Home pin's lift does), so the page stays still. On release it settles (`YM_SETTLE_MS`, cubic ease
  out) to the next or previous postcard when it moved more than `YM_SNAP_PX` (30), else to the
  nearest. A drag up or down is the list's: it aborts the section's pointer and the stack settles
  where it was. A press on the stack cancels the Left-edge Back.
- **Tap:** (`m1_tap_near`) on a side postcard brings it to the middle; on the middle one at rest
  plays its album from the start (`pins_album_act`, `RMA_PLAY`).

## Setting

The **Your Months** row of **Settings > Home Screen > Sections** ([menu](menu.md) "Sections
page", glyph `pod_ic_months`, `months_toggle`), on by default, saved in
`/mnt/data/m1plus/home-your-months` (`MONTHS_FILE`: `0` off, anything else or no file on). It is not
listed on Settings Files and not in Back Up Settings; the Sections order is.

## Limits

- The postcards change only in a new month; a listen of an earlier month added later (a
  scrobble import) shows on the next Home in a new month.
- The ring costs about 160 KB per postcard (five at most).
