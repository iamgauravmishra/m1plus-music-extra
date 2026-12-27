# Persisted choices

**Sources:** `patch/home.c` (`set_read`, `home_write_atomic`), `patch/setfiles.c`,
`patch/settingsbackup.c`, `tools/pod_pages.py` (`SETTING_FILES`). Part of [settings](settings.md).

Every choice the payload saves, where it lives and what its values mean.

## Rules and files

- Switches and pickers save before they update their image or check; a failed save changes neither the
  file nor the displayed state. Reading settings never writes them.
- One reader serves every one-character file below: `set_read(path, default)` (`patch/home.c`) returns the
  character of a file that is exactly `x` or `x\n`, and the default for a missing file, an empty one or
  anything longer. The values in the table are those characters. `home-menu`, `pulldown-tiles`,
  `search-history` and the boot guard's `m1plus-start` have their own parsers.
- Feature settings live in `/mnt/data/m1plus/` (`SET_DIR`). `home_write_atomic` makes the folder when a
  write finds it missing and fsyncs it after the rename.
- The boot guard's files stay directly in `/mnt/data/` (`m1plus-start`, `m1plus-run`, `m1plus-bad`,
  `m1plus-off`; [home guard](home-guard.md)), so the guard's crash path never depends on the folder.

**Our files under `/mnt/data/m1plus/`**, by file name. Every one is listed on Settings Files.

| File | Setting | Values / default |
|---|---|---|
| `albums-sort` | Albums order | one character: `0` Title, `1` Artist, `2` Recently Added, `3` Year, or `a` .. `d` for the same order reversed; missing/other Artist, not reversed ([albums](albums.md#album-order-and-initial-selection)) |
| `albums-cols` | Albums grid size | `3` or `4` covers a row; missing/other 2 ([albums](albums.md)) |
| `albums-view` | Albums view | `0` list; missing/other grid |
| `appearance-accent` | Accent | 0 Neutral (default) .. 13; retired 10, 12, 13 read as their twins; missing/other Neutral ([accent](accent.md)) |
| `appearance-background` | Background | `0` Black (default), `1` Tinted; missing/other Black ([accent](accent.md)) |
| `appearance-headers` | Section Headers | `0` off; missing/other on (the default); the section letters and pinned header of the A-Z lists, the rows close up when off |
| `appearance-index-rail` | Index Rail | `0` off; missing/other on (the default) ([artists](artists.md)) |
| `artists-rebuild` | Rebuild Artist Photos request | exists while requested; written as `1\n`; removed by Home's pass ([homecover](homecover.md#rebuild-covers), [artists](artists.md)) |
| `artists-sort`, `genres-sort`, `composers-sort` | Artists / Genres / Composers order | one character per page: `a` Name Z-A; missing/other Name A-Z ([artists](artists.md)) |
| `battery-charge-limit` | Charge Limit | `0` 80 %, `1` 85 %, `2` 90 %, `3` 95 %; missing/other 100 %, no limit (the default) ([charging](charging.md)) |
| `battery-history` | Battery History | `1` on; missing/other off (the default); the data file `battery-history.bin` (820 bytes) is deleted when it goes off ([batthist](batthist.md)) |
| `battery-percentage` | Battery Percentage | `1` on; missing/other off (the default) ([battery](battery.md)) |
| `battery-saver` | Battery Saver | `1` on; missing/other off (the default) ([battery](battery.md#battery-saver)) |
| `battery-saver-auto` | Battery Saver's Auto Turn-On | `0` never, `1` 10 %, `3` 30 %; missing/other 20 % (the default) ([battery](battery.md#auto-turn-on)) |
| `bluetooth-sync-volume` | Bluetooth > Sync Volume | `0` off; missing/other on (the default) ([btsync](btsync.md)) |
| `cassette-theme` | Cassette Theme | `0` Normal, `1` Chrome, `2` Metal, `3` Auto (by the track's quality); missing/other Auto (the default) ([tape](tape.md)) |
| `covers-rebuild` | Rebuild Covers request | exists while requested; written as `1\n`; removed when Home's cover build completes ([homecover](homecover.md#rebuild-covers)) |
| `coverflow-landscape` | Cover Flow Landscape | `1` landscape; missing/other portrait ([coverflow](coverflow.md)) |
| `coverflow-volume-keys` | Cover Flow Volume Buttons | `1` the volume buttons step Cover Flow; missing/other off (the default) ([coverflow](coverflow.md) "Volume buttons") |
| `coverflow-start` | Cover Flow Start At | `1` the last position, `2` the first album; missing/other the playing album (the default) ([coverflow](coverflow.md) "Shelf") |
| `coverflow-slider` | Cover Flow Slider | `0` no row of ticks on the main page; missing/other shown (the default) ([coverflow](coverflow.md) "Scrubber") |
| `folders-sort` | Folders order | `0` Name, `1` Date Modified, `2` Type, or `a` `b` `c` for the same order reversed; missing/other Name A-Z; one order for every level ([folders](folders.md)) |
| `home-daily-mix` | Daily Mix | `0` off; missing/other on ([dailymix](dailymix.md)) |
| `home-sections` | Home sections order | letters `c` `d` `a` `y` `r` `l` in order, the rest follow; default `cdayrl` ([menu](menu.md) "Sections page") |
| `home-your-months` | Home Screen > Sections > Your Months | `0` off; missing/other on ([Your Months](months.md)) |
| `home-continue` | Home Screen > Sections > Continue Listening | `0` off; missing/other on (the Home [Continue card](contcard.md)) |
| `home-album-of-day` | Home Screen > Sections > Album of the Day | `0` off; missing/other on ([Album of the Day](aotd.md)) |
| `home-continue-playing` | Home Screen > Sections > Continue Albums | `0` off; missing/other on ([Continue albums and playlists](contplaces.md)) |
| `home-made-for-you` | Home Screen > Sections > Your Mixes | `0` off; missing/other on ([Your Mixes](mixrow.md)) |
| `home-listening-stats` | Home Screen > Sections > Listening Stats | `0` off; missing/other on (the Listening Stats card, [Listening Stats](listens.md#home-card)) |
| `home-menu` | Main Menu / Extras | item ids in order, optional `-` then the hidden ids; invalid = defaults ([menu](menu.md)) |
| `buttons-swap` | Swap Prev / Next | `1` on; missing/other off (the default) ([keyspower](keyspower.md) "Swap Prev / Next") |
| `buttons-seek` | Hold to Seek | `0` off; missing/other on (the default) ([keyspower](keyspower.md) "Hold to Seek") |
| `buttons-pocket-favorite` | Pocket Favorite | `1` on; missing/other off ([keyspower](keyspower.md)) |
| `list-scroll-original` | Original Scrolling (Developer) | `0` off: lists glide on after a swipe; missing/other on, stock's fling (the default) ([gestures](gestures.md#the-glide)) |
| `double-tap-wake` | Tap to Wake (Double Tap) | `1` software double-tap while screen is off; missing/other off (stock `DOUBLEWAKE` controls Single Tap) ([keyspower](keyspower.md)) |
| `volume-tap` | Tap for Volume | `0` off; missing/other on ([volume](volume.md) "Entry") |
| `listening-history` | Listening Stats | `0` off; missing/other on (read with `scrobbling` by the first poll) ([Listening Stats](listens.md)) |
| `home-recent-albums` | Recent Albums | `0` off; missing/other on |
| `keyboard-pinyin` | Chinese (Pinyin) keyboard | `1` on; missing/other off ([keyboard](keyboard.md)) |
| `keyboard-french` | French (AZERTY) keyboard | `1` on; missing/other off ([keyboard](keyboard.md)) |
| `keyboard-english` | English keyboard | `0` off; missing/other on ([keyboard](keyboard.md)) |
| `keyboard-last` | The layer the language key last chose | `0` English, `1` Chinese, `2` French; missing/other: the first keyboard on ([keyboard](keyboard.md)) |
| `library-genre-split` | Split Genres | The same format as `library-artist-split`; `1` is on with the semicolon alone ([artists](artists.md) "Split Genres") |
| `library-artist-split` | Split Artists | `0` or missing: off (the default); `1`: on with the default separators (`;` `/` `&` `feat.`); `m<n>`: on with that `M1_SPLIT_*` mask (bit k = the page's k-th separator; `m0` splits nothing); `o<n>`: off, keeping the mask for the next on; anything else off ([artists](artists.md) "Split index") |
| `lockscreen-layout` | Lock Screen > Player Style | `1` Mini Player; missing/other Large Cover (the default); applies the next time the lock screen opens ([lockscreen](lockscreen.md)) |
| `nowplaying-idle` | Idle Display | `1` Cassette, `2` Vinyl, `3` Lyrics; missing/other Album Cover (Off is stock's Cover mode byte) ([bigcover](bigcover.md) "Idle view") |
| `nowplaying-position` | Center Info | `1` Track Position, `2` Audio Quality; missing/other Off (the default) ([nowplaying](nowplaying.md) "Center info") |
| `nowplaying-shrink` | Cover Shrink | `0` off (the cover stays full size); missing/other on (the default) ([nowplaying](nowplaying.md) "Paused cover") |
| `nowplaying-awake` | Keep Screen On | `1` on (keeps the screen on while playing in a display mode); missing/other off (the default) ([bigcover](bigcover.md#keep-screen-on)) |
| `nowplaying-tip` | (none: Now Playing's close tip) | one digit: missing/`0` the tip is still to come, anything else shown ([nowplaying](nowplaying.md) "Close tip") |
| `nowplaying-lyrics-size` | Lyrics Text Size | `0` Small (22 px), `1` Medium (26), `2` Large (30); missing/other Large (the default) ([lyrics](lyrics.md) "Text size") |
| `playback-eq` | Equalizer curve | the `M1PEQ03` record ([peq](peq.md)); missing/invalid: 10-Band EQ, Flat, Auto. The switch is stock's `[PLAYSET] EQFLAG`. Per output ([peq](peq.md#per-output-eq-patchpeqoutc)): `playback-eq-headphones`, `-lineout`, `-usb` (the same record) and `playback-eq-output` (the owner and each output's switch) |
| `eq-recent` | Equalizer page's recent presets | the preset file names used last, one a line, the latest first (at most 8 kept, the page shows the first four still on the card); missing: no history ([peq](peq.md#equalizer-page-patchpeq_uic)) |
| `playback-lineout-level` | Playback Settings > Output > Line Out Level | `0` Full .. `3` −10 dB; missing/other Full ([lineout](lineout.md#line-out-level)) |
| `playback-lineout-guard` | (none: the Line Out warning) | `1` the warning is owed (a plug change, boot or wake turned Line Out off and nobody answered yet), `0` or missing answered ([lineout](lineout.md#line-out-guard)) |
| `playback-mono` | Playback Settings > Mono Audio | `1` on; missing/other off ([stereo](stereo.md)) |
| `playback-crossfeed` | Playback Settings > Crossfeed | `0` Off .. `3` High; missing/other off (the user's level; the player reads `playback-stereo`, the effective record, which is derived and not listed) |
| `playback-crossfade` | Playback Settings > Crossfade | one character: `a`..`l` on with 1..12 s, `A`..`L` off with the duration kept; missing/other off, 5 s ([crossfade](crossfade.md)) |
| `playback-crossfade-auto` | Crossfade > Keep Albums Gapless | `0` Always; missing/other `1` Keep Albums Gapless (default) ([crossfade](crossfade.md)) |
| `playback-next-album` | Continue Playing | `1` Next Albums; missing/other Off (the default); `2` reserved for Auto Mix ([nextalbum](nextalbum.md)) |
| `playback-shuffle` | Shuffle (the payload's flag; stock's mode is never 2) | `1` songs, `2` albums; missing/other off ([shuffle](shuffle.md)) |
| `playlists-sort` | Playlists order | `0` Title, `1` Date Added, `2` Last Played, `3` Updated, or `a`..`d` reversed; missing/other Title A-Z ([playlists](playlists.md)) |
| `playlists-meta` | Playlists' added, updated and played times | text, one line per playlist (id, three times, name); shown present or missing; never written over when unreadable ([playlists](playlists.md) "Order") |
| `playlists-view` | Playlists view | `0` list; missing/other grid |
| `pod-appearance` | Pod Appearance | `1` Dark; missing/other Light |
| `podcast-online-search` | Podcast Discover | `0` off; missing/other on (the default); gates Discover and the search level ([podcasts](podcasts.md)) |
| `podcast-delete-played` | Auto-Delete Played | `1` on; missing/other off (the default); a downloaded episode heard to its end goes at the next track change ([podcasts](podcasts.md)) |
| `podcast-directory` | Podcast Directory | `1` Podcast Index; missing/other Apple Podcasts (the default); where the search and the id lookup go ([podcasts](podcasts.md) "Podcast Directory") |
| `podcast-region` | Podcast Region | the storefront's two capital letters and a line feed (one of the 34 in `tools/pcregion.py`); missing/other Automatic ([podcasts](podcasts.md) "Region") |
| `pulldown-labels` | Control Labels | `0` hides the Control Center tile captions; missing/other shown (the default) ([pulldown](pulldown.md)) |
| `pulldown-tiles` | Control Center | tile ids `0`-`9`, `a` and `b` in order (at most eight), optional `-` then the hidden ids; invalid = the eight stock tiles in stock order ([pulldown](pulldown.md)) |
| `radio-recent` | Recent radio stations | an `.m3u` of up to 10 stations, newest first ([radio](radio.md)) |
| `radio-view` | Radio station lists view | `1` grid; missing/other list ([radio](radio.md)) |
| `recently-added-view` | Recently Added view | `1` albums grid; missing/other songs ([recent-albums](recent-albums.md)) |
| `scrobble-server` | Server Songs | `0` off; missing/other on (the default; read by the poll at the first server song) ([Scrobbling](scrobble.md#settings)) |
| `scrobble-auto` | Auto Upload | `1` on; missing/other off (the default; read once, by the first status bar tick) ([Scrobbling](scrobble.md#automatic-upload)) |
| `scrobbling` | Scrobbling | `1` on; missing/other off (the default; read once by the first poll) ([Scrobbling](scrobble.md)) |
| `search-history` | Recent searches | up to 5 UTF-8 lines, newest first; malformed = none ([search](search.md)) |
| `songs-sort-rev` | Songs direction | `a` Title / File Name / Format run Z-A; missing/other A-Z; ignored for Recently Added, whose direction is the stock `sort_flag` 3 / 4 ([songs](songs.md)) |
| `vinyl-base` | Vinyl Base | `1` Snow; missing/other Graphite ([vinyl](vinyl.md)) |
| `vinyl-record` | Vinyl Record | `1` Cover; missing/other Black ([vinyl](vinyl.md)) |
| `wifi-networks` | Saved Wi-Fi networks stock cannot read | `network={}` blocks (WPA3, Enhanced Open, Enterprise) the Wi-Fi page writes; `wifi_connect.sh` adds them to the newer supplicant's copy; holds passwords; deleting it (or Reset All Settings) forgets only those networks ([wifi](wifi.md)) |

A leftover `album-order` file (`0` Title, else Artist) is moved into `albums-sort` once, when that file is
missing, and then deleted (`cc_sort_mode` runs `sort_migrate` in `patch/covercache.c`; [albums](albums.md)); Reset All Settings removes a leftover.

**Stock state we read and write** (no file of ours): stock's `[SYSSET]` words and bytes, read when the
page opens and written the way stock's handlers write them.

| Setting | Stock key | Values |
|---|---|---|
| Lock Screen > Enable | `[SYSSET] SCREENSAVER` (the byte `screensaver_mode`) | 1 on (stock's default), 0 never shows the lock screen; the same switch as stock's Lock Screen page ([lockscreen](lockscreen.md)) |
| Lock Screen > Wallpaper | `[SYSSET] SCREENSAVERPATH` (the global `screensaver_picture`) | `screensaver_default` or the path of one of the up to five 320 x 480 pictures in `/mnt/mmc/lockscreenimage`; the same choice as stock's Lock Screen page ([lockscreen](lockscreen.md) "Wallpaper picker") |
| Lock Screen > Show Time | `[SYSSET] SSAVERTIMESHOW` (the byte `screensaver_timeshow`) | 1 shows the clock and date (stock's default), 0 hides them ([lockscreen](lockscreen.md)) |
| Display > brightness slider | `[SYSSET] LIGHTNESS` (the word `lightness`) | 0 .. 100, written by stock's own slider handlers ([display](display.md)) |
| Display > Screen Timeout | `[SYSSET] LIGHTTIME` (the word `backlighttime_mode`) | 0 never, 1 15 s, 2 30 s, 3 1 min, 4 5 min ([display](display.md)) |
| Display > LED Light | `[SYSSET] ATMOSPHERELEDMODE` (the byte `atmosphereled_mode`) | 0 off, 1 green, 2 blue ([display](display.md)) |
| Display > LED Light > Dynamic, and its theme | `/mnt/data/m1plus/led-dynamic` | `0` or missing: off; `1` .. `15`: on (stock's lamp mode is then 0) with that theme; retired 11, 13 read as their twins ([display](display.md) "Sample Rate") |
| VU Meter: face, orientation, drag pointer | `/mnt/data/m1plus/vu-view` | `'0'` + face (0 .. 3), + 4 landscape, + 8 drag pointer off; missing: Blue, portrait, on ([vu](vu.md)) |
| Display > LED Light > Follow Screen | `[SYSSET] LEDFOLLOWSCREEN` (the byte `ledfollowscreen_flag`) | 1 on, 0 off ([display](display.md)) |
| Display > Screen Rotation | `[SYSSET] ROTATEMODE` (the word `rotate_mode`) | 0 = 0 degrees, 1 = 180 degrees ([display](display.md) "Screen Rotation") |
| Buttons & Power > Car Mode | `[SYSSET] CARMODE` (the byte `car_mode`) | 1 on, 0 off ([keyspower](keyspower.md) "Car Mode") |
