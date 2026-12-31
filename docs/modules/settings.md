# Settings and launcher

**Sources:** `patch/m1plus.c`, `patch/home.c`, `patch/setfiles.c`, `patch/keyspower.c`,
`patch/datetime.c`, `patch/playset.c`, `patch/battery.c`, `patch/pcregion.c`, `tools/pod_settings.py`,
`tools/pod_ui.py`, `tools/pod_pages.py`. User instructions are in
the [settings guide](../settings-guide.md).

Settings is main-menu item 18 (`j`), hidden by default. The Extras navbar always reaches it and it cannot
be turned off. It is an iOS-style page of grouped cards. This doc owns the page tree, the card layout and the
stock pages we open (the settings-file table is in [persisted](persisted.md)); a page with its own doc is a pointer row.

## Page tree

| Group | Row | Opens | Doc |
|---|---|---|---|
| top | Wi-Fi | our Wi-Fi page | [wifi](wifi.md) |
| | Bluetooth | our Bluetooth page | [bluetooth](bluetooth.md) |
| | Network Services | AirPlay and DLNA switches, SyncLink, Wi-Fi Transfer; stock's page stays under All System Settings | [wifi-transfer](wifi-transfer.md) |
| | Home Screen | Main Menu / Sections / Extras, Regenerate Daily Mix, Forget Skips | [dailymix](dailymix.md), [menu](menu.md) |
| | Library | [Update Library](libupdate.md), Split Artists, Split Genres, List Navigation, Folders, Cover Flow, Listening Stats, Podcasts, Scrobbling | [albums](albums.md), [podcasts](podcasts.md), [scrobble](scrobble.md) |
| | Now Playing | Display Mode (Keep Screen On, Cassette Theme, Vinyl Record / Base), Idle Display, Lyrics Text Size, Cover Shrink, Center Info | [tape](tape.md), [bigcover](bigcover.md) |
| **Playback** | Equalizer | our Equalizer page | [peq](peq.md) |
| | Playback Settings | our hub `m1plus_playset` (modes) with sub-pages `m1plus_psvolume` (Volume & Sound) and `m1plus_psoutput` (Output) | [playset](playset.md), [crossfade](crossfade.md), [nextalbum](nextalbum.md) |
| (card) | General | About, Software Update; Date & Time, Keyboards, Language | [General](#general) |
| | Display | our page | [display](display.md) |
| | Buttons & Power | our page | [keyspower](keyspower.md) |
| | Appearance | Background, Accent, Control Center, Control Labels | [accent](accent.md), [pulldown](pulldown.md) |
| | Battery | Battery Percentage, Charge Limit, Battery History, Battery Saver, Auto Turn-On | [battery](battery.md), [charging](charging.md) |
| General | Software Update | our page `m1plus_update` (link row, glyph `download`) | [update](update.md) |
| | Date & Time | Set Automatically, Time Zone (43 zones), Date and Time, 24-Hour Time | [datetime](datetime.md) |
| | Keyboards | three switch rows | [Keyboards](#keyboards) |
| | Language | value row (the language's own name), our picker | [language](language.md) |
| | About | our page | [About](#about) |
| (last card) | All System Settings | stock's list (its Theme row is removed), the fallback to every stock page, incl. Firmware Update, Regulatory, Format Storage and Reset | [theme](theme.md) |
| **Developer** | Startup | Boot to M1+ Music, Open Shanling Home | [home guard](home-guard.md) |
| | Tools | Screenshot, Cache, Settings Files, Card Script | [screenshot](screenshot.md), [Cache](#cache), [Settings Files](#settings-files), [Card Script](cardrun.md#developer-page) |
| | Lists | Original Scrolling | [gestures](gestures.md#the-glide) |
| | Reset | Reset All Settings | [Reset All Settings](#reset-all-settings) |

## Cards

The design is `tools/preview/preview_settings.py` (it draws the built tree's own assets). The numbers are
in `tools/pod_settings.py`, shared by `tools/pod_ui.py build_cards_page`, the preview and the tests. A
page is a `Page(layout=[Row, Hdr, Note, GAP ...])` in `tools/pod_pages.py` of kind `cards`.

- The list is the stock `list_view` > `scroll_view` (310 wide) + `scroll_bar_m`; rows are stock
  `list_item`s.
- **The layouter stacks the children.** Stock's `list_view` layouter ignores a child's `y`: it puts every
  visible child at the running y in child order and sums the heights into `virtual_h`. So a page is only a
  column of full-width items in display order: a 10 px spacer (`pod_top`), the rows, headers
  (`pod_sec<n>`, 40), notes (`pod_note<n>`, 34), gaps (`pod_gap<n>`, 20) and a 10 px spacer (`pod_end`).
  Nothing relies on an asset's own x, y or width.
- **A card is drawn by its rows.** Each row's background is a picture piece, `pod_cd_single`, `_top`,
  `_mid` or `_bot` (320 x 52): the card (x 10..310, `#1C1C1E`, radius 12 on the corners the piece has) is
  baked in and the rest is transparent. `pod_cd_<piece>_down` is the pressed grey `#2C2C2E`. A piece
  depends only on the rows around it in the layout, so a hidden neighbour never breaks a card.
- Row children are row-relative: glyph at x 22, label at 58 (24 without glyph), a `#333333` hairline from
  the label to x 310 on every row but a card's last.
- **Right side, by ink:**

  | Kind | Look |
  |---|---|
  | link | chevron `pod_chev` (10 x 16, `#8A8A8A`) at x 288, label ending at 278 |
  | value | grey `#AAAAAA` 18 px text 8 px left of the chevron; the payload sizes it (at most 140 px) and gives the label the rest; a label keeps its whole text and a long value takes the ellipsis, down to 64 px (`value_fit`); a value that changed since the row last showed it (a hash of the key or text, prop `m1_vh`) comes up from part-clear (`value_shown`, `m1_soft_from`); the first fill is at once |
  | switch | stock `sset_on` / `sset_off` image, set by `m1_switch`; a tap glides it (below) |
  | picker row | no glyph; a check on the chosen row |
  | action | nothing (Update Library, Regenerate Daily Mix, Rebuild rows, Open Shanling Home, Screenshot) |

  `pod_pages.row_kind` says which a row is.
- **Headers and notes.** Headers are `#AAAAAA` 18 px, notes 15 px. Their grey label box starts at x 21 and
  the text ink at x 24, flush with the row glyphs' ink. The Now Playing navbar button is `ah_nav_np`; the
  navbar fade stays hidden because the first card sits 10 px under the bar.
- **Hidden** is `visible=false` and `sensitive=false` (the layouter then skips the item). Headers, notes,
  spacers, glyphs and accessories are never sensitive.
- **Wrapping notes.** A `Note` with `lines > 1`, a centred note or a `Hero` description is a plain label
  and wraps only after `label_set_line_wrap`. `tools/pod.py` writes `Page.wrap_notes()` as the page's
  `wrap_notes` field and `open_page` turns the wrap on, so no page or note number is hardcoded. Five layout
  items serve the Wi-Fi Transfer page ([wifi-transfer](wifi-transfer.md)): `Hero(glyph, title, text)` (a
  rounded tile with a white glyph, a 22 px title and a wrapping 14 px grey description, all centred),
  `QrCard(hero)` (a hidden view as high as the hero, placed at its y and adding no height: the payload shows
  one of the two), `BigCard()` (one tall card with a large centred label the payload fills),
  `Note(center=True)` (a centred wrapping footer at the note size) and `QrPill(text)` (a small flat pill the
  payload sizes to its label).

## Switch glide

Every on/off switch image goes through `m1_switch(img, on, tap)` (`patch/common.c`): the settings rows'
`pod_switch` table (`on_switch` taps, `page_refresh` at once), the Equalizer page's switch
(`pq_marks`), Bluetooth and Sync Volume (`bp_layout`), Wi-Fi and a network's Auto-Join (`wp_layout`,
`wi_layout`). The final image is set at once and the setting is written and applied as before; only
the look moves.

- **A tap that flips it** glides for `M1_SW_MS` (180 ms, eased out): the switch's own
  `EVT_AFTER_PAINT` draws a frame over the new image with the knob between its ends and the track and
  knob colours between the two images'. After the last frame the image alone shows, so a still frame
  is always the stock image. A tap mid-glide reverses from where the knob is.
- **Frames come from the images as decoded** (tinted by the accent, untouched under Neutral or
  flipped under Light): the pill's alpha, the knob's cover at its off end and each image's track and
  knob colours (`M1_SW_*` geometry, `tools/mod_theme.py` `TOGGLE_*`). Where the knob is lighter than
  its track in one image and darker in the other (Neutral), it takes whichever image's colour stands
  further off the track, so it never fades into it. Nothing outside the switch is painted.
- **At once instead:** a change that is not a tap on that switch (the page opening or back in front,
  a file read, a preset turning the Equalizer on, Bluetooth or Wi-Fi changing by itself), a dark
  screen, the kill switch, images that do not decode as expected, or a refused timer. A refresh that
  shows the same state leaves a running glide alone.
- **One widget timer** (`M1_FADE_MS`) on the switch and the paint handler, both the widget's, so a page
  that closes mid-glide takes them with it. State is in the widget's props (`m1_sw`, `m1_sw_t`,
  `m1_sw_f`, `m1_sw_h`); one shared 57 x 28 frame bitmap is kept for the next glide.
- Bluetooth's and Wi-Fi's switches glide only when the stock state changes within the tap; a change
  that lands later shows at once.

## Page notes

- **Home Screen.** Main Menu, Sections (the five sections, on or off, in order) and Extras links (Edit-mode pages,
  [menu](menu.md)), then **Regenerate Daily Mix** in a card of its own: it requests a new seed (toast "New mix when
  Home opens"). The row and its note are hidden (`regen_show`) while no mix can be made: Daily Mix off, or a library
  under `MIX_MIN_LIB`; `page_refresh` follows Daily Mix when the page is back in front. **Forget Skips** comes
  before it ([skips](skips.md)).
- **Battery.** First row **Battery Percentage** (switch, off by default, `battpct_toggle`), note "The exact
  charge beside the battery icon". The status bar reads the payload's cached flag ([battery](battery.md)).
  Then Charge Limit ([charging](charging.md)).
  Then **Battery History**, a value row (On or Off; `ACT_BHPAGE`) opening its page: the switch (`ACT_BATTHIST`,
  `bh_toggle`), its note and, while on, the card and charts ([batthist](batthist.md) "History page").
  Last, a card of **Battery Saver** (switch) and **Auto Turn-On** (a value row: Off, 10%, 20% or 30%), with
  Battery Saver's note ([battery](battery.md#battery-saver)).
- **Library.**
  - Update Library (a link row: [libupdate](libupdate.md)).
  - **Tags:** one card of two value rows, **Split Artists** and **Split Genres** (On / Off), each opening
    its page (below).
  - **List Navigation:** **Index Rail** and **Section Headers** switches, note "Songs, Artists, Albums and
    Radio lists" ([songs](songs.md), [artists](artists.md)).
  - **Cover Flow** (link row) opens `m1plus_cfset`: Landscape, **Start At** (picker `m1plus_cfstart`;
    `coverflow_start`), **Slider** (`coverflow_bar`) and **Volume Buttons** (`coverflow_volkeys`) with its note.
  - Last card: **Podcasts** (link row, no value) and **Scrobbling** (value row On / Off, opens
    [scrobble](scrobble.md#settings)).
  - The album order is set on the Albums and Cover Flow "..." cards ([albums](albums.md)).
- **Library > Podcasts** (`m1plus_podcastsettings`): Podcast Discover switch (on by default; off hides the
  Discover row and the search level) and Auto-Delete Played switch (off by default; note "Removes a
  downloaded episode after it has finished.") in the first card, Podcast Directory (Apple Podcasts or Podcast Index) and Podcast
  Region (Automatic and 34 storefronts; serves Discover's charts, which are always Apple's, and the Apple
  search, not Podcast Index) with the note
  "Search words go to the chosen directory." Directory and Region are dimmed and take no tap while Discover
  is off. Details: [podcasts](podcasts.md#settings-rows).
- **Library > Split Artists** (`m1plus_artistsplit`, ACT 172..): the **Split Artists** switch (off by
  default), a **Separators** header and ten switch rows `;` `/` `&` `,` `feat.` `vs.` `x` `+` `with` `and`
  (ACT 174 + k for `M1_SPLIT_*` bit k; labels are the separators, untranslated; default on for `;` `/`
  `&` `feat.`), and a wrapping note ("A track tagged A & B or A feat. B appears under each name in
  Artists. Names in artist-exceptions.txt on the card are never split."). While the switch is off the ten
  rows are dimmed and insensitive. A toggle saves first and changes only when the save worked (the file keeps
  the mask while off: `library-artist-split` below). Artists, Search and Now Playing read the setting when they open,
  so an already open Artists page keeps its rows. Rules: [artists](artists.md).
- **Library > Split Genres** (`m1plus_genresplit`, ACT 197..): the same page for the
  Genres list: the **Split Genres** switch (ACT 198, off by default), **Separators** and five switch rows
  `;` `/` `&` `,` `+` (ACT 199 + k for bit k: 0-3 and 7; **default on for `;` alone**), and the note "A track tagged Rock; Pop appears under each
  name in Genres. Names in genre-exceptions.txt on the card are never split." Dimming, saving and the
  mask kept when off are as for Split Artists. Rules: [artists](artists.md#split-genres).
- **Library > Scrobbling** and its ListenBrainz and Last.fm pages: [scrobble](scrobble.md#settings).
  The account pages are read-only; the accounts live in the card's `scrobble.ini`, not the settings folder.
- **Now Playing.** In order: **Display Mode**, its own subpage (`m1plus_dispmode`) with **Keep Screen On**,
  then under the Cassette Mode header **Theme** (Normal / Chrome / Metal / Auto, picker with the note
  "Applies the next time Cassette Mode opens"; [tape](tape.md)) and under the Vinyl Mode header **Record**
  and **Base**; **Idle Display** (Off, Album Cover, Cassette, Vinyl, Lyrics, VU Meter, Signal Path; note "Shown after
  10 seconds on Now Playing."; [bigcover](bigcover.md)); **Lyrics Text Size** (Small / Medium / Large;
  [lyrics](lyrics.md)); the **Cover Shrink** switch (on by default; note "Shrinks the cover while
  paused."); and last **Center Info** (Off / Track Position / Audio Quality, picker with the note "For
  example 5/10, or FLAC 24/96."; row note "Shown between the elapsed and remaining times.";
  [nowplaying](nowplaying.md)).
- **Display, Buttons & Power, Sleep Timer, Language, Equalizer.** Own docs: [display](display.md),
  [keyspower](keyspower.md), [sleeptimer](sleeptimer.md), [language](language.md), [peq](peq.md). Each reads
  stock's state when it opens and each time it is back in front; nothing of ours is saved. The Sleep Timer
  page is not a Settings row: Now Playing's More sheet and the Control Center tile open it.

## Persisted choices

The saved files, their paths and values are in [persisted choices](persisted.md).

## Files on the card

Everything the payload keeps on the SD card (`grep -rnE 'CARD_DIR|"/mnt/mmc/' patch/*.h patch/*.c`).
`/mnt/mmc/.m1plus/` is `CARD_DIR`; writers make it only while the card is mounted. Reset All Settings
touches none of these.

| Path | Owner | Doc |
|---|---|---|
| `.m1plus/covers/` | Home's cover cache (`r<key>-168.jpg`, empty no-art markers) | [homecover](homecover.md) |
| `.m1plus/cache-stamp` | cover cache stamp (patch/homecover.c) | [homecover](homecover.md) |
| `.m1plus/scrobble-uploads` | one line for each upload that sent a request, about 8 KB kept (patch/scrobup.c) | [scrobble](scrobble.md#upload-record) |
| `.m1plus/artists/` | artist photo cache (`a<key>-44.jpg`, `-168.jpg`, `.pick`) | [artists](artists.md) |
| `.m1plus/durations` | measured track durations (patch/durations.c) | [album-page](album-page.md#album-length) |
| `.m1plus/recently-played` | Home's Recently Played albums (patch/recent.c) | [recent](recent.md) |
| `.m1plus/home-pins` | the Home pins of the first page (patch/pins.c) | [pins](pins.md) |
| `.m1plus/home-pins-2` | the Home pins after the first page | [pins](pins.md) |
| `.m1plus/coverflow-position` | the Cover Flow position (patch/coverflow.c) | [coverflow](coverflow.md) |
| `.m1plus/daily-mix/` | Daily Mix tracks and art | [dailymix](dailymix.md) |
| `.m1plus/podcasts/` | `resume`, `speed`, `order`, `search/` (thumbnails) | [podcasts](podcasts.md) |
| `.m1plus/audiobooks/search/` | LibriVox scratch: thumbnails `p<i>` / `s<i>`, `preview.jpg\|png`, `files.json` while it is scanned | [audiobooks](audiobooks.md) |
| `Audiobooks/<book>/.librivox` | a downloaded LibriVox book's manifest (the parts still to fetch); the parts and `cover.jpg` sit beside it | [audiobooks](audiobooks.md) |
| `.m1plus/art/` | Find Cover & Lyrics scratch (thumbnails `a<n>`, the larger picture, lyrics `l<n>.txt`) | [onlineart](onlineart.md) |
| `.m1plus/autoeq/` | AutoEq download list and presets | [peq](peq.md) |
| `.m1plus/subsonic/`, `subsonic.conf` | Subsonic / Navidrome cache and the one-line server file | [subsonic](subsonic.md) |
| `.m1plus/navidrome.index`, `navidrome-view`, `navidrome-art` | Navidrome index, view and art | [subsonic](subsonic.md) |
| `m1plus-off` | kill switch on the card (`KILL_SD`, patch/home.h) | [home guard](home-guard.md) |
| `m1plus-noblur` | mini player bar's backdrop blur off | [minibar](minibar.md) |
| `m1plus-log`, `m1plus.log` | opt-in log: the empty marker, then the log it appends to | [home guard](home-guard.md) |
| `m1plus-update-url` | the update channel's URL (`UP_CHAN_FILE`, patch/upver.h) | [update](update.md) |
| `.scrobbler.log`, `.scrobbler.log.sent`, `.scrobbler.log.rejected` | the listens that wait for an upload, those a service took and those every service refused (patch/scrobble.c, patch/scrobup.c) | [scrobble](scrobble.md) |
| `scrobble.ini` | the ListenBrainz and Last.fm accounts, written by the user; the device writes only the ListenBrainz `USER=` line (patch/scrobup.c) | [scrobble](scrobble.md#upload) |
| `Radio/` | `favourites.m3u` (the Stations list) and the user's `.m3u` / `.pls` | [radio](radio.md) |
| `Subsonic/` | downloaded Subsonic files | [subsonic](subsonic.md) |
| `EQ/` | the APO / AutoEQ presets the Equalizer page lists (`PEQ_DIR`) | [peq](peq.md) |
| the Podcasts folder | episode folders (its name as the card spells it, patch/podcasts.h) | [podcasts](podcasts.md) |
| `screenshots/` | screenshots (`shot-NNNN.bmp`) | [screenshot](screenshot.md) |
| `lockscreenimage/` | the lock screen pictures (up to five) | [lockscreen](lockscreen.md) |
| `boot-logo.jpg` | the boot logo, imported at boot into `/mnt/data/m1plus/boot-logo*.jpg` | [boot](boot.md#card-logo) |

## Cache

Settings > Developer > Tools > **Cache** opens `m1plus_cache`, a read-only cards page of the About kind
with the cover, artist photo and track duration counts and the Clear Cover Cache and Clear Track
Durations rows ([homecover](homecover.md#cache-page)).

## Rebuild rows

**Rebuild Covers** and **Rebuild Artist Photos** are action rows of the Cache page's Rebuild group. Each asks in the stock confirm
dialog ([overlays](overlays.md)); only Yes writes its request file (`covers-rebuild` or `artists-rebuild`)
with `home_write_atomic` and shows a toast. Home's background pass does the rest
([homecover](homecover.md#rebuild-covers), [artists](artists.md)). The two requests are independent.

## Stock pages and state

Every stock row is `ACT_STOCK` (`pod_pages.STOCK_PAGES`): `m1_open_stock(name, window)` is stock's plain
`navigator_to(name)` with no context, unless a window of the page is still in the stack, which is then
brought to the front. Back is `navigator_back` and returns to our page. `tools/pod.py` `SETTINGS_PINS`
pins each call site; `STOCKROWS_PINS` in `tools/pod_pins.py` pins the direct rows.

- **Restack.** The Now Playing button restacks the player over a page and leaves it in the stack, so a
  plain `navigator_to` afterwards would stack a second window. Stock's restack sends `EVT_WINDOW_TO_BG` to
  the window it leaves and `EVT_WINDOW_TO_FG` to the restacked one; only a new open runs the page's init.
  A page that is restacked names its window (the third field of `STOCK_PAGES`); the two pages with no
  window events do (USB Mode, SyncLink).
- **Wi-Fi and Bluetooth are opened afresh, never restacked.** Their inits start the scan and the list
  timer, and their to-background handlers stop them, so a restacked page would find nothing new.
  Our own pages for both do the same work ([wifi](wifi.md), [bluetooth](bluetooth.md)).
- There is no Play Mode row on our page; the mode is reached from Now Playing, the More sheet, the Queue
  header and All Playback Settings.
- The stock Settings init sets `syssetinto_flag` (and `playsetinto_flag` for Playback Settings), which the
  pull-down reads. Our Playback Settings page never sets its flag; the payload sets and derives both for
  the pull-down ([pulldown](pulldown.md#settings-tiles-and-the-window-stack)), so a sub-page opened from
  our page needs nothing set first.
- Values come from the words the stock UI reads: Wi-Fi `wififlag`, Bluetooth `bluetoothflag`, EQ
  `equalizer_flag` or the preset's tr key. They are stock tr keys, so they follow Language. Nothing here
  toggles Wi-Fi or Bluetooth (`wifi_switch` sleeps on the UI thread): the rows are links.

| Row | Opens |
|---|---|
| Wi-Fi | [our page](wifi.md); `systemset/wifi_page` where ours will not open or with the kill switch (hub row: hook 21) |
| Bluetooth | [our page](bluetooth.md); `systemset/bluetooth_page` likewise (hub row: hook 32) |
| Display | `m1plus_display` ([display](display.md)); stock's page stays under All System Settings |
| Lock Screen | `m1plus_lockscreen` ([lockscreen](lockscreen.md)); `systemset/screensaver_page` with the kill switch or where ours will not open (hook: [payload](payload.md)). Its last row opens our `m1plus_lockinfo` instructions page |
| Language | our picker; stock's `language_page` shows the same word |
| Firmware Update | not linked: stock's TF-card update page stays under All System Settings (our online update is General > Software Update) |
| Power | not linked: the Sleep Timer page is ours ([sleeptimer](sleeptimer.md)); stock's shows the same state |
| Equalizer | our [Equalizer](peq.md); stock's Playback Settings EQ row opens our 10-Band editor |

## General

Settings > General (`m1plus_general`) groups **About** and **Software Update**, **Date & Time** and
**Language** (its note: the interface stays in English, the choice sets the Chinese and Japanese
forms, [fonts](fonts.md) "Regional forms"), then **Back Up Settings** and **Restore Settings**. **All System
Settings** (stock's whole list, the fallback to every stock page) is on the Settings root, in the last
card above Developer. Firmware Update, Regulatory, Format Storage and Reset are reachable only through it
(rarely used; Software Update sits next to About).

**Back Up Settings** replaces `.m1plus/settings-backup` on a mounted SD card after confirmation.
`M1SB8`: `M1SB4`'s 42 records (appearance, library views, visual preferences, LED Light: four files,
then stock's lamp byte; the Home sections' order as an index of the 150 orders; Listening Stats card,
Auto-Delete Played, the VU view), then 25 one-character records (Cover Flow volume keys, Idle Display,
Keep Screen On, Your Months, Continue, the three keyboards, Podcast Discover and Directory, Battery
Percentage, Next Albums, Mono, Crossfeed, Crossfade and its Auto, Scrobbling, Auto Upload, Server
Songs, Listening Stats, the radio view, Double Tap to Wake, Original Scrolling, Swipe Up for Home, the podcast shows' order), then 10 text records (`backup_texts`:
a two-byte length and the file's bytes): Main Menu, Control Center tiles, Podcast Region, Split
Artists and Genres, the EQ record, its three output slots and the output file, then the Home pins'
two files (each up to its own size, `PIN_FILE_MAX` and `PIN_FILE2_MAX`; `CARD_DIR` synced after a
restore). Each text is checked by its own reader (`menu_file_ok`, `pulldown_file_ok`,
`pcregion_file_ok`, `m1_split_file_ok`, `peq_state_load_from`, `peqout_file_ok`, `pins_file_ok`) when saved (one that fails is not saved) and again when
restored: written beside the file (`.bk`), checked there, renamed over it, else left out.
Unreadable: saved as "keep", left alone. **Restore Settings** checks each one-character entry
against an allowlist and asks; an absent preference restores its default; a failure rolls back
the texts, then the rest; then restart. Left out: credentials and Wi-Fi networks, histories and
caches, charging, Battery Saver, Line Out Level and Bluetooth Sync Volume. Records are only
appended; `M1SB7` (1.29.0 to 1.30.0), `M1SB6` (1.28.0), `M1SB4` (1.27.0) and `M1SB3` (1.19.0) still load (temporary), each leaving the records it predates as they are; older backups are refused. The three sets in memory take about 220 KB.

- **USB Mode and SyncLink** are direct rows on other pages: USB Mode above USB Volume on
  Playback Settings, SyncLink the first row of Network Services'
  second card ([wifi-transfer](wifi-transfer.md)).
- **Labels:** USB Mode and SyncLink use stock's words.
- **Rows** are `ACT_STOCK` (a plain `navigator_to`, nothing saved):

  | Row | Opens |
  |---|---|
  | USB Mode | `systemset/usbset_page` (USB Storage / DAC / Audio) |
  | SyncLink | `systemset/synclink_page` |

## About

Settings > General > About (`m1plus_about`) is our cards page of the stock About page's seven values, plus
the build tag. Stock's page stays under All System Settings.

- Rows are `ACT_INFO`: a label and a grey 16 px value at the right (`value_fit`, at most 190 px), no
  chevron, no glyph, insensitive. Read-only, on the UI thread when the page opens and when it is back in
  front. No hook, no query, no write.
- No live row: Software Update is on General ([update](update.md)).
- Sections: **M1+ Music** (the build tag) and **Firmware**; **Device**: Model, Serial Number, Wi-Fi MAC,
  IP Address; **Storage**: Capacity, Available. An empty value reads "-". Library counts are not shown
  (they would need a query).
- Sources, read the way stock's widget walk reads them:

  | Row | Source |
  |---|---|
  | Model, Firmware | stock's literals (Firmware is never patched; only the updater's compare is repointed, [version](version.md)) |
  | Capacity, Available | `getDiskMemoryInfo("/mnt/mmc", ...)` (a `statfs`, in G), shown as `N.NN GB` made with integers |
  | Wi-Fi MAC, Serial Number | the strings `wifi_mac`, `product_sncode` |
  | IP Address | `networkGetIPAddr` while `networkGetConnectStatus()` is above 0, else empty |

  The build tag, the labels and the headers are the only things not from stock (13 languages). The sources
  are pinned in `SETTINGS_PINS`.

## Keyboards

Settings > General > Keyboards lists the keyboards the on-screen keyboard offers ([keyboard](keyboard.md))
as three switch rows, as on iOS: **English** (`ACT_KB_EN`, `keyboard-english`, on by default),
**French (AZERTY)** (`ACT_KB_FR`, `keyboard-french`) and **Chinese (Pinyin)** (`ACT_KB_ZH`,
`keyboard-pinyin`), both off by default. Each is saved atomically and read each time the keyboard
opens. Any of them can be turned off except the last one on: that row is dimmed to 60 % and takes no
tap (`kb_only_on`, refreshed after every toggle; `kb_toggle` refuses it too). With two or more on the
keyboard has a language key (and with Chinese a pinyin layer); turning one off also forgets it as the
saved layer (`keyboard-last`).

## Settings Files

Settings > Developer > Tools > **Settings Files** opens `m1plus_files`: the payload's own files as raw
values. Labels are the file names (identifiers, untranslated). Everything is read once by `setfiles_open`
as the page opens; a refresh on coming back reads nothing, and there is no timer.

- **Card 1:** the guard files in `/mnt/data` (`m1plus-start` its character; `m1plus-run`, `m1plus-bad`,
  `m1plus-off` present or missing).
- **Card 2:** `m1plus/` (present or missing), then one row per file in it. A one-character setting shows
  its character (`other` for anything longer, `empty`); `home-menu` and `pulldown-tiles` their first 12
  characters; `playback-eq` (binary) and `playlists-meta` (text) present or missing; `search-history` its line count; the two rebuild
  requests present or missing; an absent file reads `missing`.
- **Delete.** Only setting-file rows are tappable (`ACT_SFDEL`), and only while their file is there. A tap
  asks "Delete this settings file?"; Yes calls `setfiles_delete`, which unlinks that one file, reads that
  row again and toasts "Settings file deleted" ("Storage unavailable" if it is still there). The guard
  files and the folder rows stay information rows and `setfiles_delete` refuses them. A value the running
  player holds keeps until it is read again or the device restarts.
- Reset All Settings does not touch the card's `scrobble.ini`.

**Unsupported Files** is the last card: a count row (a chevron and a tap only while the count is not zero)
and **Delete Unsupported Files**. The retired files are old settings files nothing reads any more: the
fixed table `sf_retired` in `patch/setfiles.c` (mirrored as `RETIRED_FILES` in `tools/pod_pages.py`), each
name with its `.tmp` sibling. A renamed setting gets its old name added to that table, not a migration.
The table is checked with `access()` once as the page opens and the count is kept in memory; a delete
checks again. The tap opens a plain list (`covlist_open(2)`), one row per file that is there, with its
folder under it; a tap takes its row away at once (the shared close-up; the last one leaves the empty-state block, "No Unsupported Files"
under the navbar with no pill) and shows the Undo toast ([UI rules](ui-rules.md) "Confirm dialog"); the file is unlinked when the toast
ends without Undo, by its entry number in the fixed table. Under the kill switch the tap asks "Delete this
unsupported file?" and deletes at once, as before. Delete Unsupported Files asks "Delete all
unsupported files?", unlinks every entry and toasts "Unsupported files deleted" (or "Storage unavailable"
when one remains); with none it toasts "No unsupported files" and asks nothing.

### Reset All Settings

Settings > Developer > Reset > **Reset All Settings** asks "Reset all settings to their defaults?" in the
confirm dialog. Yes calls `setfiles_reset_all`: it unlinks every entry of `/mnt/data/m1plus/` (unknown
names and `.tmp` leftovers too; no recursion; the folder stays; at most 256 entries), then every retired
entry. The toast is "Settings reset. Restart to apply.", or "Storage unavailable" when an entry remains,
the folder cannot be opened, or a re-read still finds an entry.

Kept: the guard files in `/mnt/data`, and everything under `/mnt/mmc` (cover cache, durations, Cover Flow
position), which have their own clear rows. Nothing reboots or re-applies live: values the running player
holds keep until the device restarts.
