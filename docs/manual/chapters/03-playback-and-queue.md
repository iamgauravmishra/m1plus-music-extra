# Now Playing & Queue

The moment you tap a song, Now Playing puts cover art, lyrics, technical file details, volume and your Up Next queue a swipe or tap away.

## Now Playing at a glance

Open **Now Playing** by tapping the mini player's cover on Home, or tapping the waveform Now Playing button in any page's top-right bar. The background softly tints to match the album cover.

<!-- callouts: now-playing | Tap top bar to go back @ 176,43 | Swipe for lyrics & details -> #lyrics-track-details-and-cover-lookup @ 292,180 | Favourite & more options -> #track-album-and-playlist-action-menus @ 290,357 | Progress bar (drag to scrub) @ 30,392 | Shuffle -> #playback-transitions-continue-playing-and-sleep-timer @ 32,462,b | Previous @ 95,466,b | Play / Pause @ 160,466,b | Next @ 225,466,b | Queue -> #queue @ 288,462,b -->

- **Transport & Cover Shrink:** Tap the centre button to pause or resume, and the side buttons to skip tracks. By default the artwork shrinks gently while paused and springs back on resume (**Settings → Now Playing → Cover Shrink**).
- **Precision scrubbing:** Drag along the progress bar to seek; the bar thickens under your finger and the timestamps update live so you know exactly where you will land.
- **Quick return:** Tap the bar at the top of Now Playing to return to the previous page (a one-time tip highlights this on first use).
- **Center Info:** Between the elapsed and remaining times, show the page dots (default), **Track Position** (such as `5/10`, hidden for single-track queues) or **Audio Quality** (such as `FLAC 16/44.1` or `MP3 320 kbps`, with Hi-Res and DSD highlighted in gold). Configure this in **Settings → Now Playing → Center Info**; page dots still appear briefly after each swipe.
- **More options (`…`):** Open playback options, **Look up album**, **Look up artist** (opens the server's album/artist for Subsonic streams), **Display Mode** (see [Display Modes & Pod](06-display-modes-and-pod.md)) and **More** (**Sleep Timer** and **Cover & Lyrics**).

## Lyrics, track details and cover lookup

Swipe left across the album cover to open **Lyrics** (or episode/book notes for podcasts and audiobooks), and swipe left again to open **Track Details**.

<!-- shots: lyrics, np-details, cover-lookup:Cover & Lyrics Lookup | From left: Synchronized lyrics, scrollable Track Details, and online Cover & Lyrics lookup. -->

- **Synced & plain lyrics:** Lyrics come from a `.lrc` file beside the track or, when there is none, from the lyrics saved in the track's own tags (MP3, FLAC and M4A files); a `.lrc` file always wins. Timed lyrics scroll automatically in time with the music, highlighting the active line; files that time every word are shown the same way. Lyrics without timestamps (a plain-text `.lrc` or untimed tag lyrics) display from the top as a scrollable page. Tap the expand button at the bottom right of the lyrics view for full-screen lyrics; tap anywhere to return.
- **Find Lyrics:** When a song has no lyrics and Wi-Fi is connected, an underlined **Find Lyrics** appears under "No lyrics". Tap it to open **Cover & Lyrics** on its Lyrics tab.
- **Lyrics Text Size:** Choose **Small**, **Medium** or **Large** (default) under **Settings → Now Playing → Lyrics Text Size**.
- **Track Details:** Displays format, sample rate, bit depth, bitrate, duration, file size and full path on the card. Drag to scroll; the page resets to the top the next time you open it.
- **Online Cover & Lyrics lookup:** With Wi-Fi connected, open **Now Playing → … → More → Cover & Lyrics** to search for album artwork (iTunes, [Deezer](https://www.deezer.com), [NetEase Cloud Music](https://music.163.com) and [Kugou](https://www.kugou.com)) and synchronized or plain lyrics ([LRCLIB](https://lrclib.net), or NetEase Cloud Music and Kugou when it has none that fit). Tap a cover to apply it everywhere for that album; tap **Save Lyrics** (or **Replace Lyrics**) to write `<song>.lrc` next to the audio file and show it immediately. (Not offered for podcasts or audiobooks.)

## Volume and output controls

M1+ Music gives you both a dedicated **Volume** page and a non-intrusive hardware-key bar:

<!-- shots: volume-page:Volume Page & Shortcuts | Tap the status bar from any screen to open Volume with Max Volume, Equalizer and Volume & Sound shortcuts. -->

- **Volume page:** Tap the status bar at the top of any page to open **Volume**. Use **−** and **+**, drag the slider, or press the hardware volume keys. It slides down from the top and follows your finger; swipe it up to close it. A small mark on the slider shows your **Max Volume** limit. Rows underneath jump straight to **Max Volume**, **Channel Balance**, **Volume & Sound** and **Output** (which shows where the sound goes). If you trigger it accidentally, turn off **Tap for Volume** in **Settings → Buttons & Power**.
- **Volume strip:** Pressing the hardware volume keys changes the volume immediately and shows the stock volume strip over the status bar for about 1.5 seconds: a speaker, a thin bar in your accent colour (orange with Neutral) and the volume number. It never pauses or freezes the page below, which keeps taking touches.
- **Bluetooth Sync Volume:** With a Bluetooth headset that reports its volume, the keys and slider control the headset's own volume directly (**Settings → Bluetooth → Sync Volume**, on by default).

## Queue

Tap the **Queue** button at the bottom right of Now Playing to open the Queue as a sheet over Now Playing (pull it down by its grabber, or tap the grabber, to close it): **Up Next** below the playing track (what plays next, even with Shuffle on) and **History** above it (what you already heard).

<!-- shots: queue, queue-history:History (pull down) | From left: Up Next below the playing track, and History revealed by pulling the page down. -->

- **Queue a song, album, playlist or folder:** Open **…** (or touch and hold an item) and choose **Play Next** (plays right after the current song) or **Play After** (appends to the end of the queue). Play Next and Play After are hidden while a folder, stream or Internet Radio is playing.
- **Edit Up Next:** Tap **…** on any upcoming row to move it to **Play Next**, **Play After**, or **Remove** it from the queue (this never deletes the file). Tap **Clear** to remove all songs after the current track; playback then stops after it, even with **Continue Playing** on.
- **History:** For local music queues (albums, playlists, Songs, Daily Mix), pull the Queue page down above the playing track to reveal **History**—the songs you already heard, newest closest to the playing track. Tap any history track to play it now (Up Next continues after it), or tap **Clear** on the History header to empty it. (Podcasts, audiobooks and server streams are not kept in History.)
- **Podcasts and audiobooks:** The queue can be cleared and edited here too; playback stops at the end unless **Repeat All** is on (see [Podcasts & Audiobooks](08-podcasts-and-audiobooks.md)).
- **When an album ends:** With **Continue Playing** off, Now Playing shows a card when an album plays to its end: **Play Again**, **More by** the artist (that artist's other album nearest in year, with its cover), or **Something Similar** (about 25 songs of the same genre, then of nearby years; songs you often skip come up less). A row with nothing to offer is left out. If Cassette, Vinyl, VU Meter or Lyrics Mode is open, it closes back to Now Playing and the card shows there. Tap above the card to close it. It does not show with Repeat on, after a Sleep Timer stop, or with the screen off.
- **Previous Queue:** Started an album by mistake? On Now Playing, open **…**, then **More → Previous Queue**: the queue you were listening to plays again from the same song and second (local songs and Navidrome). Tap it again to swap back.

- **Playing a folder:** Pulling the page down shows the folder's earlier tracks instead of History, and your position (such as `5 of 17`) appears next to **Queue**. Row actions and Clear are unavailable during folder playback or DLNA.
- **Missing files:** If a queued song's file is no longer on the card, the player briefly shows **"File not found"** and skips to the next song. Playback stops only if the same track fails twice in a row (Repeat Track), every track in a short queue fails, or 20 tracks fail in a row. When you start a queue, **Play** begins at the first song whose file is present and **Shuffle** picks another song; a missing song you tap yourself is not replaced.

## Playback transitions, Continue Playing and Sleep Timer

Configure how tracks transition and how playback behaves in **Settings → Playback → Playback Settings**:

| Setting | What it does |
|---|---|
| **Play Mode** | Cycle **List Play**, **Repeat Track**, **Shuffle** or **Repeat All**. On the Queue page, Shuffle and Repeat are two separate buttons; with Shuffle and Repeat Track both on, the song repeats and the mode shows as Repeat Track. A **Shuffle** button on an album, playlist, artist or folder always shuffles songs and keeps Repeat All if it is on. |
| **Continue Playing** | Turn on **Next Albums** to continue seamlessly into the next album in the current sort order after an album started from Albums, Artists or Cover Flow (inactive during Repeat, Shuffle, Songs or Search; a brief gap separates albums). |
| **Gapless** | Plays consecutive tracks without silence between them. |
| **Crossfade** | Overlaps the end of one track with the start of the next (1–12 s, default 5 s). **Keep Albums Gapless** (on by default) keeps same-album tracks gapless while crossfading album changes, playlists and shuffle. Not applied to DSD, CUE, podcasts or audiobooks. When consecutive tracks differ in sample rate, the output holds its rate and resamples seamlessly; Track Details displays both rates (e.g. `44.1 → 96 kHz`). |
| **Folder Skip** | Automatically advances to the next folder when the current folder finishes. |
| **Resume** | Choose **Off**, **Track** or **Location** to pick where playback resumes after a restart. A Subsonic queue comes back too, stopped on its song. |
| **Shuffle (Extras)** | Open **Extras → Shuffle** to shuffle **Songs**, **Albums** or **Folders**. |
| **Sleep Timer** | Open **Now Playing → … → More → Sleep Timer** (or the Control Center tile) to shut down automatically after 15 minutes to 2 hours, or choose **End of Track** or **End of Album** to pause the music when the playing track or album ends. **Time Left** shows remaining hours and minutes, or the end you chose. |

## Track, album and playlist action menus

| Action | Where to find it |
|---|---|
| **Pin Song / Add to Playlist / Favorite / Get Info / Play Next / Play After** | Tap **…** or touch and hold any song row on an album or Songs list. In a playlist, **Remove from Playlist** appears last in red. |
| **Play / Shuffle / Pin Album / Add to Playlist / Play Next / Play After** | Touch and hold an album on Albums, Recently Added, Recently Played or Home pins (on the album page itself, **…** offers the same options plus **Select**). |
| **Play / Shuffle / Pin Playlist / Add to Playlist / Play Next / Play After** | Touch and hold a playlist on Playlists or Home pins. |
| **Search result actions** | Touch and hold any song, album, playlist or artist in Library Search. |
