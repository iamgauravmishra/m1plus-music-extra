# Album End card

**Sources:** `patch/albumend.c`, `patch/albumend.h` (prefix `ae_`, state `aend`, `aes`); the
call in `np_album_end` (`patch/nowplaying.c`); the end page of the More sheet in `patch/playmore.c`
(`PM_ENDHD` .. `PM_SIMILAR`, `pm_end_texts`) and `tools/mod_lists.py` (`edit_playmore`);
`st_end_recent` in `patch/sleeptimer.c`; constants `AEND_*`, `AE_SIM_*`, `NP_AE_WAIT_MS`,
`PM_PAGE_END_N`, `PM_END_TEXT` in `offsets.inc`; tests in `test/pod/albumend.py`.

When an album plays to its last second and the player stops, Now Playing's More sheet opens on its
**Album End** page instead of leaving silence.

## When

`ae_watch` runs on Now Playing's lit tick while the page is in front (`np.fg` and `m1_is_top`),
or while one of the display pages opened over it is (Cassette `m1plus_tape`, Vinyl
`m1plus_vinyl` / `m1plus_vinyl_white`, VU Meter `m1plus_vu`, Lyrics Mode `m1plus_idlelyrics`). While the player plays it notes the row, its seconds left and the time. It answers 1
once when all hold:

- the player has stopped on the row it last saw playing, with at most `AEND_SLACK` (3) seconds
  left, at most `AEND_LOOK_MS` (4 s) after that look (so a stop that happened while another page
  was in front shows nothing when Now Playing comes back);
- that row is the queue's last, the queue has 2 .. `AEND_MAX` (200) rows, and every row is a local
  song (not a podcast, an audiobook or a stream) of one album (`cc_album_key`, a non-empty album
  tag);
- Continue Playing is Off (with Next Albums the next album plays, [nextalbum](nextalbum.md));
- Shuffle is off and stock's mode is 0 (Repeat wins: with Repeat stock does not stop);
- no End of Track / End of Album is armed and none ended the music in the last 10 s
  (`st_end_recent`, [sleeptimer](sleeptimer.md));
- no kill switch.

The screen-off case needs no test: the lit tick does not run with the screen dark.

Then Now Playing taps its own `btn_more` (`np_click`), and the sheet's init takes the ask with
`ae_take` (once, whatever happens next). Over a display page none of those pages carries a sheet:
the page closes as its own Back does (`navigator_back`) and the sheet opens once Now Playing is in
front again, within `NP_AE_WAIT_MS` (3 s; later the ask is dropped).

## The page

Two to four rows (`pm_list`), 50 px each, on `pc_sheet2` .. `pc_sheet4`, shown with the other
pages' machinery (`pm.page` 3, set 5):

| row | widget | what it does |
|---|---|---|
| caption | `pod_endhd` | "%s has ended" with the album tag, grey `#AAAAAA`, no hairline, insensitive |
| Play Again | `pod_again` (`pod_ic_play`) | closes the sheet, `start_playqueue(0)` |
| More by %s | `pod_moreby` | the artist tag, and under it (`pod_moreby_sub`, 14 px grey) the other album and its year; its cached cover (`pod_moreby_cover`, 34 px) replaces the glyph; closes the sheet and plays that album from its first song (`ae_moreby_play`, through `ae_album_play`, which [Continue albums and playlists](contplaces.md) also plays from a song and second) |
| Something Similar | `pod_similar` (`pod_ci_audio_lines`) | closes the sheet and plays the songs in order (`ae_similar_play`, the Daily Mix's `dailymix_play_paths`) |

`ae_prep` (from `pm_end_texts`, when the sheet opens) reads both, through stock's song query and
row callback (`toolsQueryDbTable` into the tools deque, so the Library filter applies and
`*pdeq_showlist`, which the page under Now Playing draws from, is not touched):

- **More by:** one row: a local song of the same artist (`songer`, NOCASE) from another album with
  a tag, the nearest year first (any of them when the ended album has none). Its album name, year
  (`REC_YEAR`, 1000 .. 2999) and `cc_album_key`; the cover is the cache file of
  `cc_album_rep_key`. The play: `getMusicByAlbum` (disc, then track), the rows of that key that are
  on the card, as the queue (`loadSongList`, `pod_open_player`, in order).
- **Something Similar:** at most `AE_SIM_POOL` (60) random songs of the ended album's genre (the
  `style` of its first song), never of the album itself; then, while fewer than `MIX_SONGS` (25),
  songs of years within `AE_SIM_YEARS` (8) of another genre. Of each pool, first each song with its
  skip weight's chance (`sk_weight`, [skips](skips.md)), then the rest. CUE tracks are left out.

A row with nothing is left out: More by without another album of the artist (or without an artist
tag), Something Similar with fewer than `AE_SIM_MIN` (10) songs. A caption or label that cannot be
set leaves the stock rows (`pm_start`'s fallback). Opened from More, the sheet is page 1 as before.

## Limits

- Only on Now Playing and its display pages: an album that ends under another page shows nothing.
- The queries run on the UI thread when the sheet opens (stock's query path and its result deque
  are one global; every caller is on the UI thread). Each is bounded by its `limit`, but SQLite
  still reads the matching rows of a large library to order them at random.
- More by matches the artist tag, so a collaboration's other albums are not found.
