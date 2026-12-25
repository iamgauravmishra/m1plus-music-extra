# Album End card

**Sources:** `patch/albumend.c`, `patch/albumend.h` (prefix `ae_`, state `aend`); the call in
`np_work_lit` (`patch/nowplaying.c`); the end page of the More sheet in `patch/playmore.c`
(`PM_ENDHD` .. `PM_ENDSHUF`, `pm_end_texts`) and `tools/mod_lists.py` (`edit_playmore`);
`st_end_recent` in `patch/sleeptimer.c`; constants `AEND_*`, `PM_PAGE_END_N`, `PM_END_TEXT` in
`offsets.inc`; tests in `test/pod/albumend.py`.

When an album plays to its last second and the player stops, Now Playing's More sheet opens on its
**Album End** page instead of leaving silence.

## When

`ae_watch` runs on Now Playing's lit tick, only while the page is in front (`np.fg` and
`m1_is_top`). While the player plays it notes the row, its seconds left and the time. It answers 1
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
`ae_take` (once, whatever happens next).

## The page

Four rows, 200 px, `pc_sheet4`, shown with the other pages' machinery (`pm.page` 3, set 5):

| row | widget | what it does |
|---|---|---|
| caption | `pod_endhd` | "%s has ended" with the album tag, grey `#AAAAAA`, no hairline, insensitive |
| Play Again | `pod_again` (`pod_ic_play`) | closes the sheet, `start_playqueue(0)` |
| More by %s | `pod_moreby` (`pod_ic_artists`) | the artist tag ("Go to Artist" without one); Look up artist's handler, `pm_go_artist` |
| Shuffle Songs | `pod_endshuf` (`pod_ic_shuffle`) | closes the sheet, `shuffle_play(0)`: the library, as the Shuffle page's row |

A caption or label that cannot be set leaves the stock rows (`pm_start`'s fallback). Opened from
More, the sheet is page 1 as before.

## Limits

- Only on Now Playing: an album that ends under another page shows nothing.
- More by opens the artist's page; it does not pick and play one of the artist's albums.
- Shuffle Songs is the whole library, not songs like the album.
