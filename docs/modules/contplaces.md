# Continue albums and playlists

**Sources:** `patch/contplaces.c`, `patch/shuffle.c` (`sh_load_playlist` calls `cpl_capture` and
`cpl_flush`), `patch/plmeta.c` (`plm_played` calls `cpl_playlist_played`), `patch/albumend.c`
(`ae_album_play`), `patch/prevq.c` (`pq_resume_at`), `patch/menu.c` (`menu_contp`, the Sections
page), `patch/home.c` (`contplaces_start`), `tools/pod_ui.py` (`contp()`), `tools/pod_pages.py`
(`SECTIONS_ROWS`), `tools/mod_icons.py` (`pod_ic_contp`), constants `CP_*` in `offsets.inc`, texts
in `pod_i18n.py`. Preview: `tools/preview/preview_contplaces.py`.

A section of Home's list, by default right under the [Continue card](contcard.md): under the
heading "Continue", a row of cards for the last `CP_MAX` (5) albums and playlists left part-way,
the newest first. A tap on a card plays it again from the song and second it was left at.

No new stock hook and no boot work: the keeping rides on the existing `mclLoadPlayList` hook
beside [Previous Queue](prevq.md); the row runs on Home's window events, its own events and one
one-shot timer. Nothing in the audio path changes.

## What is kept

- **When:** a new queue loads (`sh_load_playlist`). Under the payload lock `cpl_capture` copies
  only the playing song's fields into memory; `cpl_flush`, once the lock is let go, reads the file,
  changes it and writes it.
- **A playlist:** the last play the payload saw was a playlist (`plm_played` from the Playlists rows,
  a pinned playlist, its Songs page) and no queue has loaded since (`pod_play_serial` unchanged).
  The place keeps the playlist's stock id and name.
- **An album:** otherwise, a queue of 2 to `CP_ALBUM_MAX` (400) local songs (not podcasts or books,
  no stream) whose cover keys (`cc_album_key`) are all one, with an album tag.
- **Not kept:** the first song left before `CP_EARLY_S` (20 s); an album at its last song stopped
  or with under `CP_END_S` (30 s) to go (it ended); a server queue, the radio, a stream, a mix or any
  other queue; anything under the kill switch.
- **Order:** the place left goes first; the same album or playlist further down goes. The queue
  about to load drops its own album's place (an album played again is not left), and a playlist
  played drops its own.
- **File:** `.m1plus/continue-places` on the card (`CPL_FILE`): the header `M1CP1`, then a line a
  place, the newest first: `kind`, playlist id, cover key (hex), row, rows, second, length, CUE
  start, album or playlist, song, path, tab-separated. Written with `m1_card_write` (atomic: a
  temporary file, then a rename), one thread at a time: any thread may load a queue (the boot
  resume, DLNA), so the places have a writer's flag (`cpl_take`), never waited for. A load while
  another thread holds it keeps no place; a Home tick that finds it held reads the file on a later
  tick. A file
  over `CP_FILE_MAX` (4096) bytes, with another header, more than `CP_MAX` lines or any line of
  another shape is no places.

## Look

- **Section:** `pod_contp`, `CP_SEC_H` (128) px, clear. The heading "Continue" (`pod_cp_head`, the
  Recently Played shelf's label) in the first `CP_TOP` (44) px, then the row view `pod_cp_row`
  (`SH_W` x `CP_H`) the payload paints in its `EVT_AFTER_PAINT`.
- **Cards:** one place is `CP_W` x `CP_H` (296 x 76) from `CP_X` (12), as wide as the other Home
  cards. Two or more are `CP_W_N` (276) wide, `CP_GAP` (8) apart, so the next card shows at the
  right edge; the last rests with its right edge at 308, in line with the other cards. The width
  follows the count at once (`cpl_w`); swipe, snap, tap and the press use it. One baked bitmap (and a pressed one, `CP_PRESS` lighter) with `BHC_R` corners
  in the settings card's grey and the white play disc (`CP_DISC_R` 16, a dark glyph) `CP_DISC_DX`
  before the card's right edge, baked again when the width changes.
- **Cover:** `CP_ART` (52) px at `CP_PAD`, `CP_ART_R` corners, from the cover cache through the
  grid module, one a tick; a grey square until made.
- **Text** from `CP_TEXT_X` to `CP_TEXT_END` before the card's right edge, cut with an ellipsis: the album or playlist
  (`pod_cp_title`, 16 px white), the song and its second ("Song · 1:05", `pod_cp_sub`, 13 px grey).
- **Progress:** `CP_BAR_H` (3) px at `CP_BAR_Y`, to `CP_PAD` before the card's right edge: the track `#3A3A3C`, the part played
  (row and second over the rows) `#FF6B6B`.

## Touch

A swipe sideways (`CP_DRAG_PX`, more across than down) moves the row and holds the list still
(`m1_lift_sv`, the Your Months pattern); on release it eases (`CP_SETTLE_MS`) to the next card past
`CP_SNAP_PX`, else the nearest. A press shows the pressed card; a release near it plays the place:

- **Album:** `ae_album_play` ([album end](albumend.md)): `getMusicByAlbum` (disc, then track), the
  rows of that cover key on the card, from the song by path and CUE start.
- **Playlist:** the Playlists list must still have that id and name; its Songs list
  (`loadLocalClassList`), `so_play` with the play mode as it is, then `plm_played`.
- The song starts at its second (`pq_resume_at`, applied by `pq_start` in `mclStartPlayer`'s hook).
  A song gone: the first, from its start. Then the place goes. Not in the library: "Not found",
  the card stays.

## Setting

The **Continue Albums** row of **Settings > Home Screen > Sections** ([menu](menu.md) "Sections
page", glyph `pod_ic_contp`, `contplaces_toggle`), on by default, saved in
`/mnt/data/m1plus/home-continue-playing` (`CONTP_FILE`). Off, the section is hidden and insensitive
(`menu_contp`); places are still kept. Not listed on Settings Files and not in Back Up Settings; a
restored Sections order puts it back right after the Continue card.

## Limits

- A playlist is told apart only by the last play the payload saw; one started where `plm_played` is not
  called is kept as an album when it is one, else not.
- An album split over two cover keys (two artist spellings) is not one album.
- Under Shuffle the row is the shuffled queue's; the bar shows that row, the play is in album order.
- Home shows changes the next time it opens or comes back to the front.
