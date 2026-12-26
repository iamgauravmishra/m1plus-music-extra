# Album of the Day

**Sources:** `patch/aotd.c`, `patch/menu.c` (`menu_aotd`, the Sections page), `patch/home.c`
(`aotd_start`), `patch/settingsbackup.c` (the Sections order), `tools/pod_ui.py` (`aotd()`),
`tools/pod_pages.py` (`SECTIONS_ROWS`), `tools/mod_icons.py` (`pod_ic_aotd`), constants `AD_*` in
`offsets.inc`, texts in `pod_i18n.py`. Preview: `tools/preview/preview_aotd.py`.

A section of Home's list, by default right under Daily Mix: one album of the library a day, as a
card with its cover, the album and the artist on a wash of the cover's tone. A tap on
the card opens the album's page.

No stock hook and no boot work. Home's window events, the card's own events and one one-shot
timer drive it. Nothing in the audio path changes.

## Look

- **Section:** `pod_aotd`, `AD_SEC_H` (198) px, clear. The heading "Album of the Day"
  (`pod_ad_head`, the Recently Played shelf's label) in the first `AD_TOP` (44) px.
- **Card:** `pod_ad_card`, `AD_W` x `AD_H` (296 x 146) at (`AD_X`, `AD_TOP`), baked once per change
  into an RGBA bitmap with `BHC_R` corners: the cover's tone (its brightest channel darkened to
  `AD_TONE_MAX`, 120) washed into `#1C1C1E` along a 120 degree line; without a tone the settings
  card's grey (`tb_cpx(28, ..)`). Pressed: `AD_PRESS` lighter.
- **Cover:** `AD_ART` (122) px at `AD_PAD` (12), `AD_ART_R` corners, decoded once through the grid
  module from the cover cache; the grid's placeholder without one.
- **Text** at `AD_TEXT_X`, `AD_TEXT_W` wide, each line cut with an ellipsis: the album
  (`pod_ad_title`, 18 px white), the artist (`pod_ad_artist`, 14 px `#DDDDDD`).

## The pick

- **File:** `.m1plus/album-of-day` on the card (`AD_FILE`): the header `M1PLUS-AOTD 1`, a line
  `day key ckey tone` (hex: the local day since 1970, the album's `cc_album_key`, the key its
  cover is under, the tone with bit 24 set when there is one), a line `album<TAB>artist<TAB>path`,
  then the keys of the last `AD_HIST` (90) picks, the newest first. Written with `m1_card_write`
  (atomic) only when a pick is made; read once a boot. A file over `AD_FILE_MAX` (4096) bytes, with
  another header or any malformed line is ignored, history included.
- **When:** Home in front, the switch on, the clock set (2020 or later) and the file's day not
  today. The pick waits until Home has been open `AD_PICK_MS` (6 s, past the boot guard's 5 s);
  the file is read and the card shown on the first tick, `AD_MS` (150 ms) after Home opens. Without
  a clock the last pick stays. A pick costs one copy of the stock album list (`cc_albums`), once a
  day.
- **Which:** the day mixed (`ad_mix`, multiplies and shifts) gives a start row of the album list;
  from there the first album (not the Unknown row, with a name) whose key is not among the last
  picks, at most half the albums held back so a small library still turns; else the first album
  from the start row. Its cover key is `cc_cover_key`'s; its tone the album page's tone cache, else
  one 1 x 1 decode of the cover.
- The kill switch, no albums, a failed copy or no memory: no pick (what was shown stays). No card
  mounted: the pick holds for this boot and nothing is written.

## Touch

A press bakes the pressed wash; a release near the press (`m1_tap_near`) opens the album
(`cc_find_album` by name, then `cc_open_album`, the Albums row); "Not found" when the library has
no album of that name any more. The cover's square grows into the album page's colour first
(`cg_grow`, `albums_grow_rgb`; [dailymix](dailymix.md#opening-from-the-card)) and the page opens at
its end (`ad_grow_open`); a cover showing less than `CG_MIN_H` of itself opens the page at once
with the slide. A drag is the list's.

## Setting

The **Album of the Day** row of **Settings > Home Screen > Sections** ([menu](menu.md) "Sections
page", glyph `pod_ic_aotd`, `aotd_toggle`), on by default, saved in
`/mnt/data/m1plus/home-album-of-day` (`AOTD_FILE`: `0` off, anything else or no file on). Off, the
section is hidden and insensitive (`menu_aotd`) and nothing is read. It is not listed on Settings
Files and not in Back Up Settings. The Sections order is backed up as the order of the five older
sections (`backup_orders`); restored, Album of the Day goes back to its default place, right after
Daily Mix.

## Limits

- No year line: the stock album list's records carry no year, and reading one would take a song
  query.

- The pick is by album name and artist as the library lists them; an album split over two artist
  spellings is two albums.
- A day starts at local midnight; with Home left open across it, the new album comes the next time
  Home is opened or comes back to the front.
