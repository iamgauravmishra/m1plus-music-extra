# UI rules

**Sources:** `tools/pod_roles.py` (colour and size roles), `tools/awtk_text.py` (text model),
`tools/pod_ui.py`, `tools/mod_polish.py`, `patch/common.c`. **Tests:** `test/pod/` (hit tests in
`test/pod/harness.py`, widths in `test/pod/i18n.py`).

## Widgets and layout

- **Preserve names.** Restyle, move or hide named widgets; never rename or delete.
  `widget_lookup(win, name, TRUE)` is recursive, so reparenting is safe.
- **Hit testing ignores `visible`.** Hide = `visible=false` + `sensitive=false`; decorative overlays
  `sensitive=false`. AWTK takes the first child (from the top) that is enabled, sensitive and
  contains the point. Tools model it (`check_touch` in `mod_lockscreen.py` / `mod_nowplaying.py`:
  every control's centre reaches it, at least 44 px each way); `test/pod/` runs demo's own hit test
  on the built page trees.
- **A button inside an insensitive parent never gets its touch.** Keyboard field `kb_field` is
  sensitive for its clear button; a page puts its eye button after the field, so over it. Page
  tests ask the hit test, on the page as the payload left it (`touch_misses` in
  `test/pod/harness.py`); paint order proves nothing.
- **Trailing controls of a card are one column; a control with nothing to do is hidden.** Clear
  disc and eye glyph share a centre (x 287); the eye shows only while typed text is behind dots.
- **Normal windows 450 px tall** (under the 30 px `system_bar`); only fullscreen (`screensaver_page`)
  480. Lists use stock structure `list_view` > `scroll_view` + `scroll_bar_m` with stock `list_item`
  rows: an `hscroll_label` themed `srlabel_leftwhite21_style` and the `right_arrow` image, a 13 px
  widget at x 285 (ink = shared chevron, x 288..298). Text ends at 278, hairline at 310. Bare
  `list_item`s fall to the light default theme (white on white).
- **Window theme first.** A widget's style resolves in its window's theme (`styles/<window
  name>.bin`, or its `theme` property) before `styles/default.bin`. Page-local styles change one
  page only.
- **No animation hint in an asset a "play from here" loop can pop:** library pages, album detail,
  jump list, Now Playing, M1+ Music pages. Our pages slide only through `m1_slide_in` / `m1_back`,
  set just in time ([boot](boot.md#m1-page-slides)).
- **Cards and sheets fade in:** after showing one, call `m1_card_in` (patch/common.c; `m1_sheet_rows`,
  the row menu and the "..." card do): from 0, eased out over `M1_FADE_IN_MS` (160 ms) while it rises
  `M1_RISE_PX` (8 px) into place, on the card's own widget timer at 60 a second. A card that goes
  calls `m1_card_out` (the row menu, the sort card): insensitive at once, faded out over
  `M1_FADE_OUT_MS` (100 ms), then hidden; the sheets of Audiobooks, Radio, Radio Now Playing,
  Podcasts and the PEQ band keyboard go this way too. A card destroyed mid-fade frees its
  `m1_fades` slot at once (`m1_card_gone`, its `EVT_DESTROY`), so a new card at the same address
  fades in.
- **A swapped glyph cross-fades** (`m1_glyph_watch`, patch/common.c): a button whose glyph stock
  swaps by its style (Now Playing's play / pause and play mode) fades the new glyph in over
  `M1_SOFT_IN_MS`, from a style-name hash its paint keeps (`m1_gw_*` props); nothing else of the
  button changes.
- **Progress fills glide** (`m1_glide_w`): a fill that grows eases to its new width over
  `M1_GLIDE_MS` (400 ms) instead of jumping at each poll (the Home cover build's pill, the podcast
  download and the updater's popups); a shrink, a hidden fill or a dark screen is set at once.
- **Covers have a faint inside edge** (`m1_cover_edge`, patch/common.c): 1 px of white at 20 %
  alpha (`M1_EDGE_A`) just inside every cover, following its corner radius (the 1 px ring inside the
  arc, by coverage), so a dark cover keeps its shape on black and on a tint. It is blended into the
  pixels once when the tile is made (`grid_round` before the corners are cut, `mb_art_end`, Cover
  Flow's textures), never at paint time. Now Playing's large cover and the lock screen's have none.
- **Covers and late rows fade in** (patch/grid.c, `GRID_FADE_MS`): a cover a loader makes calls
  `grid_arrived` and paints over the placeholder at `grid_cover_alpha`; a source page's rows that came
  after its spinner (`ls_spin` returns 1 as it stops) call `grid_reveal` and paint between
  `grid_reveal_begin` / `grid_reveal_end`. One repaint timer a grid; paint starts none. The timer
  repaints only the squares of the covers that painted mid-fade since its last tick (`grid_dirty`, the
  canvas offset makes them screen coordinates); the arrival itself is painted by the page's loader,
  which redraws its view. A reveal repaints the whole window. A view
  switch (Grid / List, a new order, Recently Added's Songs / Albums) and another level of the same
  window (Podcasts, Radio, Folders, Navidrome folders, Audiobooks) call `grid_reveal` too.
- **A pressed row fades in** (`GRID_PRESS_IN_MS` 80, `grid_press_in`, its own widget timer) **and eases back** (`GRID_PRESS_MS` 150): `grid_set_press` hands the row let go to
  `grid_press_fade` (one row on the screen, a widget timer on its window); the row's `LIST_PRESS`
  fill goes through `GRID_PRESS_FILL` (the canvas alpha, so the accent hook still sees the colour).
- **A removed row closes up** (`patch/grid.c` `grid_close_*`): the page keeps the row's tile
  (`grid_close_take`, before the edit), makes its edit and reads its list again as before, then
  `grid_close_start`: the kept row fades in its old place (`GRID_CLOSE_FADE_MS` 140) while the rows
  after it stay a row lower, then they come up (`GRID_CLOSE_MS` 200, eased out). One widget timer
  on the content view. A press lands the rows at once and goes through; a reload, another level,
  the page's destroy, a dark screen or a refused timer end it (`grid_close_stop`: the rows in
  their places, the tile freed). Used by Queue's Remove, a playlist's Remove from Playlist, the
  Podcasts Downloads lists and Unsupported Files; select-mode deletes stay instant.
- **Play / Shuffle pills:** always the full width (`AL_PLAY_*` / `AL_SHUFFLE_*`, 145 each), in
  the assets themselves, so nothing resizes them after the page is up (no narrow first frame). A page with pills and an A-Z rail sets
  `az_t.rail_top` to the pills' row, so the rail is centred below it and never covers Shuffle.
- **A-Z rail:** only on a list taller than the screen (`az_rail_on`: content over `GRID_VIEW_H`); a
  list that fits has nothing to jump to and keeps the rows' full width.
- **Leading pictures** start at x 10 (`LIST_ART_X`), the section letters' x; a list of names alone
  puts its letters at the names' x (`az_t.hdr_x`).
- **Naming:** user sees "M1+ Music"; internal names (`m1plus-*` files, `m1plus_*.bin`, widget and C
  identifiers) are `m1plus`.
- Rebuilt rootfs must not exceed stock (`fwtool` enforces); one change per package where possible.
- **The Pod is its own view:** every Pod row opens a Pod level, never one of our full pages. A
  function without a Pod-designed level is left out of the Pod ([ipod](ipod.md)).

## Text width

`demo` links AWTK statically with stb_truetype; no FreeType. `canvas_draw_text` draws glyph by glyph,
`x += advance + 1`; `canvas_measure_text` adds the same.

- **Width = truncated glyph advance + 1 px per glyph.** Scale = `font_size / (hhea ascender -
  descender)`, each advance truncated. Stock font (256 units/em, ascender 230, descender -69): size
  18 draws an em at 15.4 px.
- No hinting, kerning, OpenType features or per-glyph fallback (one font file covers every script).
  Composite glyphs only with plain offsets.
- `canvas_measure_text` counts a glyph the font lacks as 4 px. Only `glyf` outlines; cmap format 4
  is looked up by binary search trusting `searchRange` / `entrySelector` / `rangeShift`
  (`mod_boot.stb_lookup` is a line-for-line port, used by font checks).
- `hscroll_label` clips to its box inset by `margin_left` / `margin_right` (default 2).
- Use `StbText` (`tools/awtk_text.py`): `StbText(ttf, px).layout(text)` returns each glyph's pen and
  AWTK's width. `awtk_width`, `fit_size`, `worst_case_text` size the lock clock and date. Always
  measure the font of the tree being built. `tools/stb_raster.py` rasterises the same way for
  previews.

## Text and colour roles

Role names live in `tools/pod_roles.py`; page constants take them.

| Role | Value |
|---|---|
| ink (`INK_RGB`) | `#FFFFFF` |
| rest surface (`SURFACE_RGB`: Settings cards, cache pill, fields, flat pills, dialog buttons, EQ cards) | `#1C1C1E` |
| raised surface (`RAISED_RGB`) | `#2C2C2E` |
| line (`LINE_RGB`) | `#333333` |
| thumbnail placeholder (`THUMB_RGB`: grids, cover flow, a logo-less station) | `#2B2B2B` |
| secondary text (`SUB_RGB`, `HINT_RGB`: sub lines, footers, values, keys, credits, hints) | `#AAAAAA` |
| album page meta line (15 px; least that passes 4.5:1 scan on a pressed row) | `#9C9C9C` |
| field placeholder (`PLACEHOLDER_RGB`) | `#8E8E93` |
| list chevron (`CHEV_RGB`) | `#8A8A8A` |
| a row that cannot be chosen (`DIM_RGB`: title and sub line) | `#7A7A7A` |
| a row's "..." and the muted partner / pressed glyph grey | `#8C8C8C` |
| the one red (`RED_RGB`: a row that deletes or loses data: label and glyph, with or without a confirm) | `#FF6B6B` |

- **Pressed surfaces `#333333`** (list rows on black, keys, queue drawer's bottom button); a row
  on a `SURFACE_RGB` card (Settings, Wi-Fi, Bluetooth) presses to `RAISED_RGB`. Stored as role colour
  `#333334` so the accent can map it ([accent](accent.md)). `#3A3A3A` = edge colour (hairline
  borders, index letter); `#555555` = pressed disc and inactive dot.
- **Toggles:** on = light grey pill with black glyph/knob; off = dark grey with white or grey
  glyph/knob. Read by brightness and knob side, not hue ([theme](theme.md) "Switches").
- **Album page track rows:** number and title use the list title size (`LIST_TITLE_PX` 21).

## Headings

- **Group caption** names a group of rows (Settings, Wi-Fi, Search, Extras pages): 18 px `SUB_RGB` in a
  40 px strip, label 22 px high 14 px down it, text left of the rows' glyph ink (x 24 on a card
  page, 18 on Extras) (`pod_roles.CAPTION_*`).
- **Content section title** heads the content (Songs' A-Z letters, Podcasts sections, Recently
  Played and Made for You shelves): 20 px `INK_RGB` (`pod_roles.SECTION_PX`).
- Never mix: a new heading takes one of the two.

## Empty and loading states

A page with no rows shows one grey line (`HINT_RGB`: 20 px, 18 px when it wraps) or its loading
spinner, centred across the page and in the room between the kept header and the window bottom:

- navbar's bottom when content is hidden (library pages, Radio captions, Podcasts with no shows:
  `room_y` in `tools/pod_ui.py`, window y 250);
- large title's bottom on a source page that keeps the title (`ls_room`, `patch/libsrc.c`);
- header's bottom on a Podcasts level (`pg_paint_hint`, [podcasts](podcasts.md)).

Where the mod owns the empty page (the library's Songs, Albums and Artists; a source's lists;
Playlists; Podcasts with no shows) the line is an **empty-state block** instead, in the same room: a
48 px outline glyph (`pod_ic_es_*`, `mod_icons.EMPTY_ICONS`: the accent tints it, Neutral
`#EEEEEC`), 14 px gap, a 20 px white title (28 high), 4 px gap, a 15 px grey line within 264 px
(20 px a line, three at most: the block is as high as the lines the text takes, `ls_es_lines`),
20 px gap and, only where a real next step exists, a 220 x 40 pill in the accent (`#EBEBEC`, the
fill role; pressed `#BDBDBD`; dark 18 px label). One asset helper (`pod_ui.empty_block`:
`es_icon`, `es_title`, `es_text`, `es_pill`) and one payload helper (`ls_es_bind`, `ls_es_show`,
`ls_es_state` in `patch/libsrc.c`) stack the parts a state has and centre them as a whole (`ES_*`
in `offsets.inc`). A source's no Wi-Fi and failed states are the shared **No Wi-Fi** and **Can't
Connect** blocks (`ls_es_state`, no pill). Loading keeps the spinner and its line.
`tools/preview/preview_empty.py` draws them.

A page that paints its own content draws the same block with `grid_es_paint` (`patch/grid.c`, no
widgets): Audiobooks' Library, the Podcasts levels (`pg_es`), LibriVox's No Wi-Fi and No Results
(`bf_es`) and AutoEq's failure and No Results with the keyboard down (`ae_es`, Try Again as the
`#1C1C1E` pill). The glyph is decoded when its block first paints. Previews use
`preview_podcasts_revamp.es_block`.

Exceptions: keyboard pages (Search, AutoEq) centre the line between field and keyboard while the
keyboard is up. The Queue keeps its grey line: it sits under the playing song's header. A status
belonging to a row stays in the row (Navidrome status line and Sync Now, Wi-Fi rows, login page's
Connecting line).

## Bottom sheets and segmented control

- **Bottom sheets** (track rows' menu, Podcasts and Radio sheets, Now Playing's More sheet): 50 px
  rows, 24 px glyph at x 14, 18 px label from x 48, scrim `PL_DIM`. The Albums "..." sort card
  (50 px rows) and Playlists menu (20 px glyphs) are floating cards, not sheets.
- **Scrims** (`modal_scrim`, any page-window dim) are shown and hidden with `m1_scrim`, never
  `m1_show`: it fades them, and the status bar is a window of its own above the page and dims with it
  ([accent](accent.md) "Background").
- **Item sheets** (an item's actions: the row menu's forms, [rowmenu](rowmenu.md)) are in groups, top to
  bottom, each only when the item has it: Play, Shuffle | Pin, Add to Playlist (or Download), Favorite,
  Get Info | Play Next, Play After | Select | the destructive row. One `#FFFFFF22` hairline between two
  groups, none inside a group. A destructive row (Remove from Playlist / Queue, Delete Book, Remove
  from My Stations) has the red label `RED_RGB` and a red glyph (`pod_ic_*_red`, in `ACCENT_GLYPH_NOT`).
  A long press or a row's "..." opens a bottom sheet; a navbar "..." opens a floating card under the
  button (the view-sort card's look, the popup form; Select first, as on the view-sort cards) unless its rows
  do not fit there.

## Segmented control

One painter, `m1_segmented` (`patch/common.c`; constants `SEG_*`, model `tools/pod_show.py
segmented`): fully rounded `#1C1C1E` track; selected segment a fully rounded muted `#636366` thumb
floating 3 px inside; every label white; short `#3A3A3C` hairline (half track high) between
two unselected segments, none beside the thumb. Neutral (no accent). First user: Podcasts Discover
level's Shows | Episodes ([podcasts](podcasts.md)).

## Confirm dialog

Yes/no questions use the stock confirm dialog: [overlays](overlays.md) "Confirm dialog".

**Undo toast instead of a delete confirm** (`patch/undotoast.c`, `ut_offer`). A delete of one item whose
data can stay on disk until later asks nothing: the item leaves its list at once (the shared close-up where
the list is painted) and a card at the bottom of the window reads "Deleted “name”" with **Undo** in the accent
over a thin accent bar that shrinks over 4 s (`UT_*` in `patch/offsets.inc`; preview
`tools/preview/preview_undotoast.py`).

- The real delete is the page's commit, run once, when the toast ends without Undo: after `UT_MS`, at once
  when the window is no longer the top main window (another page in front), the screen goes dark, another
  toast is offered, the window closes (`m1_close_as` calls `ut_closing`; the view's `EVT_DESTROY` too) or the
  power-off page opens (`pwr_shutdown_image` calls `ut_flush`). Undo calls the page's undo and nothing is
  deleted.
- The page passes a key (at most `UT_KEY` bytes) that names the item by a stable identity, never a row index;
  the helper keeps a copy. The commit uses only the key, never the page's widgets or state.
- One toast at a time; one view per window (the last child, hidden between toasts) and one widget timer
  (`UT_FRAME_MS`) while it shows. A failed commit with the page in front toasts "Storage unavailable".
- The kill switch (or a toast that cannot be made) gives the old confirm and an immediate delete.
- **Known gap:** if the player loses power while a toast is up, nothing is deleted; the item is back on
  the next visit.
- Used by: Unsupported Files' rows ([settings](settings.md)) and Delete View
  ([saved views](libraryviews.md)). Confirms stay where the delete cannot wait or is not one item: every
  select-mode delete (playlists, songs, folders, stations, podcasts), Delete Book and Unsubscribe (their
  files and other screens read them at once), Delete Preset and Delete Band (the playing EQ follows at
  once), Settings Files' settings file (its setting reads it), the "Delete all" and "Clear" actions, and
  stock's own dialogs.

## Polish decisions

Navbar title facts: [navbar](navbar.md). Consistency-audit decisions (do not re-litigate):

- **Applied:** secondary text grey `#AAAAAA` everywhere (Home artist line, Now Playing times, artist
  and album lines, `bigcover_page` artist line); `#8C8C8C` stays the muted partner grey. Pressed surfaces `#333333`.
- **Rejected:** lock screen's `#DDDDDD` artist line (sits on a wallpaper); queue's stock muted rows
  (derived from stock style).
- **Rejected:** merging disc greys `#777777` / `#555555` / `#666666` / `#444444` (disc, pressed disc,
  unlit glyph, disabled tile: one job each).
- **Rejected:** unifying glyph stroke scaling (Home discs 3.2 px, 40 px discs 2.2 px, tiles 2.3 px,
  status 1.5 px). Strokes are 2 px on the icon sets' 24 grid scaled to glyph size, so weight ratio
  is equal.
- **Rejected:** unifying the font size ladder (22/20 titles, 21 rows, 18 second lines, 16 captions,
  15/16 meta), row heights (52, 60/64, 56, 50, 44) and margins 12 vs 16 (code-built geometry or
  stock dialogs; changing one moves hit targets).

## Possible improvements

- A page tint that arrives after the page opened (album, playlist and book pages) eases in from
  black instead of appearing at once.
- A cover still loading shows its album's cached tone (`m1_tone_get`) instead of the grey
  placeholder, so its fade starts from a near colour.
- Lists filled after the page opened (search results, late loads) fade their rows in as the grid's
  late rows do.
- Empty blocks (`grid_es_paint`) fade in on first show.
- Status-bar marks (Battery Saver leaf, Wi-Fi, Bluetooth, battery) cross-fade when they change.
