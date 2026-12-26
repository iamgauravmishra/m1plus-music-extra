# Your Mixes

**Sources:** `patch/mixrow.c`, `patch/dailymix.c` (`dailymix_open_mix`, the page for another
mix), `patch/menu.c` (`menu_mixes`, the Sections page), `patch/home.c` (`mixrow_start`),
`tools/pod_ui.py` (`mixrow()`), `tools/pod_pages.py` (`SECTIONS_ROWS`), `tools/mod_icons.py`
(`pod_ic_mixes`), constants `MX_*` in `offsets.inc`, texts in `pod_i18n.py`. Preview:
`tools/preview/preview_mixrow.py`.

A section of Home's list, by default right under [Daily Mix](dailymix.md): under the heading
"Your Mixes", a row of up to `MX_MAX` (5) mix cards made from the library on the player, no
network. A tap on a card grows the Daily Mix page for that mix.

No stock hook and no boot work: the row runs on Home's window events, its own events and one
one-shot timer. Nothing in the audio path changes; a mix plays through the Daily Mix page.

## The mixes

`MX_FIRST_MS` (7 s) after Home opens, in steps `MX_STEP_MS` (60 ms) apart: each reads the next
`MX_CHUNK` (500) rows of a table by `id` (`where id>last ... order by id limit 500`, a seek on the
primary key), so a step costs the same on any library. None runs while a finger is on the row or
the list moves (`grid_moving`: dragged, a fling or a glide, a window sliding). Each goes through
`toolsQueryDbTable` with the module's own row callback, which reads the column values only: no
stock list is touched. Queries on `songtable` pass the Library filter ([podcasts](podcasts.md),
`pq_filter`: no podcasts, no books); a podcast or book path from `oftenplay` is dropped by the
callback (`pc_spoken_path`).

Three passes, a chunk a step:

1. `oftenplay`: the Forgotten Favorites.
2. `songtable`: the songs of each decade (1900 to 2090) and each genre (`MX_GTAB`, 64, tags told
   apart, ASCII case folded; a later new tag is not counted), then the top decade and the top
   `MX_GENRES` genres (the first counted wins a tie).
3. `songtable`: each row's path, decade, genre and whether it is in neither play list, offered to
   Never Played, the decade's and the genres' mixes.

A mix keeps `MIX_SONGS` (25) of the songs offered to it, each as likely (a reservoir: the k-th
replaces a kept one at random with chance 25 / k, `xorshift32` seeded by the clock), then shuffled.
A row with the same path as the row before (a CUE image's tracks) is offered once. The
subqueries over the play lists skip a row with no path (`fileurl is not null`: `NOT IN` over a NULL
matches nothing). The cards appear when the last pass ends: at 20,000 songs about 80 steps, 5 s;
the heaviest step is about 50,000 SQLite steps (the Never Played test builds its index of
`oftenplay` each chunk), where one query over the whole library was up to a million.

| card | songs | line |
|---|---|---|
| Forgotten Favorites | `oftenplay` rows with `track` + 1 (the plays) at least `MX_FORGOT_PLAYS` (3), not among the last `MX_RECENT` (100) of `recentplay` | Not heard lately |
| Never Played | `songtable` rows in neither `oftenplay` nor `recentplay` | Still unheard |
| the decade, e.g. "1990s" | the decade (1900 to 2099) with the most songs by `year` | Your decade mix |
| a genre, by its tag | the `MX_GENRES` (2) `style` tags with the most songs, ASCII case folded | Your genre mix |

A mix of fewer than `MX_MIN` (10) songs has no card; a genre name of `MX_NAME` (64) bytes or more
is left out. A failed query ends its pass (the mixes of that pass are made from the rows read). The mixes are made once a
Home window and again when Home comes back to the front on another day; they are kept in memory
only, with no card file.

## Look

- **Section:** `pod_mixes`, `MX_SEC_H` (186) px, clear. The heading "Your Mixes" (`pod_mx_head`,
  the Recently Played shelf's label) in the first `MX_TOP` (44) px, then the row view `pod_mx_row`
  (`SH_W` x `MX_H`) the payload paints in its `EVT_AFTER_PAINT`.
- **Cards:** `MX_W` x `MX_H` (140 x 132), `MX_STEP` (150) apart from `MX_X` (12, the other Home cards' left edge): two in view. Each is a
  bitmap made on its first paint (and a pressed one, `MX_PRESS` of 256 towards black): the mix's two
  tones corner to corner, the lower half darkened towards its foot, `BHC_R` corners. In Light Mode
  the card is paled (the text turns dark there).
- **Text** from `MX_TEXT_X`, `MX_TEXT_W` (120) wide: the name (`pod_mx_title`, 18 px) ending at
  `MX_TITLE_Y`, and its line (`pod_mx_sub`, 13 px) at `MX_SUB_Y`. A text too wide breaks at its last
  space that leaves a first line that fits; the name's first line goes `MX_TITLE_H` up, the line's
  second `MX_SUB_H` down. The rest is cut with an ellipsis.

## Touch

A swipe sideways (`MX_DRAG_PX`, more across than down) moves the row and holds the list still
(`m1_lift_sv`); on release it eases (`MX_SETTLE_MS`) to the next card past `MX_SNAP_PX`, else the
nearest. A press shows the pressed card; a release near it calls `dailymix_open_mix`: the card
grows (`cg_grow`, [Daily Mix](dailymix.md#opening-from-the-card)) into the Daily Mix page with the
mix's name as the title, its line in the Updated line's place, no description, art from its tones
and a seed from its name. Play, Shuffle, the rows and the Add disc work as on the Daily Mix
("<name> YYYY-MM-DD" for the playlist). The page keeps its own copy of the paths.

## Setting

The **Your Mixes** row of **Settings > Home Screen > Sections** ([menu](menu.md) "Sections page",
glyph `pod_ic_mixes`, `mixrow_toggle`), on by default, saved in
`/mnt/data/m1plus/home-made-for-you` (`MIXES_FILE`). Off, the section is hidden and insensitive
(`menu_mixes`) and no query runs. Not in Back Up Settings; a restored Sections order puts it back
right after Daily Mix.

## Limits

- The column names of `oftenplay` and `recentplay` (`fileurl`, `track`, `id`) are taken to be
  `songtable`'s, as `myfav`'s are; a table without them makes no Forgotten Favorites or Never Played
  card.
- "Not heard lately" means not among the last 100 plays: the stock tables keep no play dates.
- Genres are the raw `style` tags (the [Artists](artists.md) page's genre split does not apply).
- The steps run on the UI thread (stock's query call shares its result list and closes the shared
  database handle on an error, so it is not called from a worker); a chunk bounds each step.
- A library changed while the mixes are made (Update Library) is read as the `id`s stand then.
- When Home goes to the back mid-swipe or mid-settle, the row is put at its card at once.
