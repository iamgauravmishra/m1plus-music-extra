<p align="center">
  <img src="docs/screenshots/home.jpg" alt="Your Months postcards and the Daily Mix page on the Shanling M1 Plus" width="100%">
</p>

<h1 align="center">M1+ Music Navidrome</h1>

<p align="center">
  A refined edition of <a href="https://github.com/imfing/m1plus-music">M1+ Music</a> for the <b>Shanling M1 Plus</b>.<br>
  Built on official V2.3 firmware, with bit-perfect audio left exactly as Shanling made it.
</p>

<p align="center">
  <b><a href="https://github.com/iamgauravmishra/m1plus-music-updates/releases/latest">Download</a></b> ·
  <b><a href="#install-and-update">Install</a></b> ·
  <b><a href="#whats-different-from-m1-music">What's different</a></b> ·
  <b><a href="https://github.com/iamgauravmishra/m1plus-music-updates/releases/latest/download/M1Plus-Music-User-Guide.pdf">PDF guide</a></b>
</p>

M1+ Music turns the M1 Plus into a modern player: Cover Flow, a Home screen, Navidrome streaming,
podcasts, audiobooks, radio, an equalizer and much more. This edition is based on M1+ Music
**1.13.0**, keeps everything from it, and adds more than 20 releases of its own: new Home
sections, a Signal Path page, four VU Meter faces, a bigger equalizer, a much richer LED light,
smoother motion everywhere, and a long list of fixes.

M1+ Music has since released 1.14.1, which moves its screens to a new engine (LVGL). That release
is not included here: this edition keeps the 1.13.0 screens, and features from later releases are
brought over one at a time and credited to imfing.

## What's different from M1+ Music

Compared with M1+ Music 1.13.0. Every item below is new or changed in this edition.

| Area | Added in this edition |
|---|---|
| [Home](#home) | Continue cards, Album of the Day, Your Mixes, up to 18 pins, Your Months postcards, covers that grow into their pages |
| [Sound and meters](#sound-and-meters) | Signal Path with a Bit-Perfect verdict, four VU Meter faces, peak hold, DR from tags |
| [Line Out](#line-out) | A Line Out switch in Settings, Line Out Level, protection when a plug changes, a red Very loud warning |
| [Equalizer](#equalizer) | 10-Band picker with recent presets, All Presets with search, Preamp, a level-matched compare, a clipping warning |
| [Lighting](#lighting) | Follow Cover, Follow Accent, 13 Dynamic themes (6 before), 17 VU Light styles, lighting reminders |
| [Motion and gestures](#motion-and-gestures) | Sheets with a grabber, covers that fly into their pages, a glass Control Center and Volume panel, row swipes, levels that slide in, a Back that follows your finger, key effects, a tonearm you drag to seek |
| [Playback and library](#playback-and-library) | A blurred cover behind Now Playing, words swept in time, NetEase and Kugou lyrics, Previous Queue, an album-end card, Radio Station Info, learning from skips, Sleep Timer End of Track / Album |
| [Navidrome](#navidrome) | The next songs fetched ahead, Instant Mix and Shuffle All, Download All, lyrics for streams, smooth streams |
| [Settings](#settings) | Light Mode (Light and Automatic backgrounds), Battery Saver, Settings Backup, grouped Settings, four more accent colours |
| [Fixes](#fixes) | Stuck messages and scan window, a silent Crossfade case, Now Playing title, and more |

The screenshots below are drawn from the firmware's own page layouts with sample albums.

### Home

![Your Months on its newest postcards and on the month a year ago, and the Daily Mix page](docs/screenshots/home.jpg)

- **Your Months:** a new Home section under Daily Mix. It shows a stack of tilted postcards, one for
  each of the last 12 months, each with the album you listened to longest that month. The month a
  year ago is tagged "a year ago". Swipe through the months, and tap the middle postcard to play its album.
- **Home cascade:** when Home opens, its rows and tiles rise into place one after another, and the
  mini player fades in last. Taps work from the first frame.
- **Daily Mix grows into its page:** tap the Made for You card and it grows into the Daily Mix
  page. Back shrinks the page into the card again. An album tile in the Albums grid opens and
  closes the same way.
- **Continue card:** the audiobook or podcast episode you were in, with its time left and a play
  button, under the menu rows. Tap the card to open the book or show.
- **Continue albums and playlists:** the albums and playlists you left part-way, to pick up where you
  stopped.
- **Album of the Day:** one album from your library each day, to play with one tap.
- **Your Mixes:** up to five mixes from the library on the player: Forgotten Favorites, Never Played, your top decade and genres.
- **Up to 18 Home pins**, on pages of six that you swipe through.
- **Covers grow open** into their pages from Cover Flow, Home's shelf, Playlists, Podcasts and
  Audiobooks; Back shrinks them again.
- **Sections:** Continue Listening, Continue Albums, Album of the Day, Your Mixes, Daily Mix, Your Months, Recently Played and Listening Stats can each be
  turned off or reordered in **Settings → Home Screen → Sections**.

### Sound and meters

![Signal Path showing Bit-Perfect, the Blue VU Meter and the Cream VU Meter](docs/screenshots/sound.jpg)

![The Field Olive and Black Glass VU Meter faces, and the VU Light style list](docs/screenshots/vu-faces.jpg)

![Signal Path with EQ and Crossfeed on, and over Bluetooth, and the Idle Display choices](docs/screenshots/verdicts.jpg)

- **Signal Path:** a page that follows the music from the file to the DAC (source, decode,
  processing, output) and gives a verdict: **Bit-Perfect**, or what changes the sound (EQ,
  Crossfeed, Bluetooth and so on). Open it from Now Playing → … → Display Mode, or use it as the
  Idle Display.
- **Every verdict explained:** Signal Path says which step changes the sound. Navidrome streams, EQ,
  Crossfeed, Line Out and Bluetooth each get their own line, so you can see at a glance why a
  track is not bit-perfect.
- **Idle Display:** Now Playing can switch to Signal Path or the VU Meter after 10 seconds, as well as
  to the cover, Cassette, Vinyl or Lyrics.
- **VU Meter:** four faces (Blue, Cream, Field Olive, Black Glass), a peak-hold pointer you can
  drag, a landscape view, and needles that rest at the start of the scale. The page remembers its
  look across restarts.
- **DR:** VU Meter Mode shows each song's DR value from its tags, as foobar2000's DR Meter writes
  them. Nothing is measured on the player.
- **Bit-perfect by default:** the player, Bluetooth and ALSA binaries are only changed for the
  opt-in features (EQ, Mono / Crossfeed, Crossfade, the read-only VU level tap). With those off,
  playback is untouched.

### Line Out

![The red Very loud warning, the Output page with the Line Out switch, and Line Out Level](docs/screenshots/lineout.jpg)

- **Line Out switch:** at the top of **Settings → Playback Settings → Output**, in step with the
  pull-down's Output tile and with the same volume question. It applies to both jacks.
- **Line Out Level:** Full, −3, −6 or −10 dB, under the switch (dimmed while Line Out is off) or with
  a long press on the Output tile. It rises over 300 ms when it goes on or up. Below Full the DAC's
  own volume is used, so playback is not bit-perfect.
- **Protection:** while Line Out is on, a plug going in or out of either jack (3.5 mm or 4.4 mm),
  turning the player on or waking it turns Line Out off, pauses the music and sets the volume to at
  most 20 at headphone level.
- **Very loud warning:** a full-screen red page then asks what is connected. **Use Headphones**
  keeps Line Out off; holding the round **Line Out** button for 3 seconds, while its ring fills,
  turns it back on. Letting go early cancels, and with both jacks empty it asks you to plug in the
  amplifier first. If the power is cut before you answer, the warning comes back at the next start.
- While Line Out is on, Volume & Sound's **Gain** row reads Off (Line Out).
- **Limits:** the player can't tell an amplifier from earphones. If music is already playing at Line
  Out level when a plug goes in, a very short loud moment is still possible. Tested in the emulator,
  not yet on a player.

### Equalizer

![The Equalizer picker, the 10-Band editor and All Presets](docs/screenshots/equalizer.jpg)

- The **Equalizer** page lists the 10-Band EQ and your four most recent presets, one tap each.
- **All Presets:** every preset on the card in one A–Z list, with search, an A–Z rail,
  **Get from AutoEq** and **New Preset** (empty, or a copy of the 10-Band EQ).
- **Preset pages:** Use This Preset, an editable Preamp, Add Band and Delete Band.
- **10-Band EQ:** drags move a band from where it is; tap a band for − / + buttons, and the volume
  keys move the picked band.
- The **Volume** panel adds Gain and Channel Balance rows.
- **Compare:** hold the EQ graph to hear the music flat at the same loudness, so a boost doesn't win just by being louder.
- **Clipping warning:** a preset whose boosts the preamp doesn't cut enough says so.

### Lighting

![LED Light modes including Follow Cover, the Dynamic themes and the accent colours](docs/screenshots/lighting.jpg)

- **LED Light modes:** Off, Red, Green, Blue, **Follow Accent** (the lamp takes your accent colour,
  tuned by eye), **Follow Cover** (the lamp glows the playing album's cover colour) and **Dynamic**.
- **13 Dynamic themes:** sample-rate colours (Reference, Gentle Breathe, Heartbeat, Lighthouse) and
  ambient themes such as Candle, Ocean Wave, Forest, Nebula, Focus, Ember Fade, Sawtooth, Glitch
  and Pendulum. They move at 50 frames a second with eye-shaped fades.
- **VU Light:** the lamp follows the music's level in 17 styles, from Classic Zones to Peak Lamp,
  on the VU Meter and Signal Path pages, even with the screen locked.
- **Volume Brightness** and optional **Lighting Reminders** (high volume, low battery).

### Motion and gestures

![The Continue card on Home, an empty Playlists page and the Undo toast](docs/screenshots/touches.jpg)

- **Now Playing gestures:** swipe down on the cover page, or drag the grabber, to close Now Playing;
  the page follows your finger. Double-tap the left or right half of the cover for the previous or
  next song (or 15 seconds back and 30 forward in a podcast or audiobook).
- **Gliding switches and reorders:** switches slide their knob, and rows glide into place when you
  reorder a playlist, stations, Home pins, the Main Menu, Home Sections or the Control Center.
- **Rows close up:** a removed Queue, playlist or podcast row fades and the rows below close up.
- **The EQ curve morphs** between presets on the 10-Band editor.
- **Key effects:** a press of Previous, Play / Pause or Next slides a small tab out of the screen's
  edge beside that key with its symbol, and each step of the volume wheel rolls a column of notches
  at the other edge.
- **From M1+ Music 1.14** (its motion, redrawn for these screens): messages drop in as a banner from
  the top; the mini player's title and artist slide with a track change; the "..." card grows out of
  its button and back into it; Select mode's rows slide and its bar rises; holding a song slides up a
  sheet with the song on top; an album's cover flies into its header and the page rises in; Now
  Playing opens from the mini player's cover; our pages open and close with a parallax push; the A–Z
  letters bend under your finger; a list pulled past its end follows the finger a third as far; the
  cover shrinks beside the title as the lyrics come in.
- **Sheets with a grabber:** the song sheet, the Queue (now a sheet over Now Playing) and the
  Control Center close with a pull down or a tap on the grabber.
- **Row swipes:** swipe a song row right for Play Next or left for Favorite. Pull Albums or Artists
  down to open Search.
- **Glass:** the Control Center and the Volume panel sit on a blurred picture of the page beneath.
  Off tiles are translucent discs.
- **Left-edge Back:** swipe right from the left edge of the screen to go back, on any page with a
  Back button. The page follows your finger.
- **Lists scroll as on the stock player** by default. For a phone-like glide, turn off **Settings →
  Developer → Original Scrolling**: a slight scroll stops where you leave it, and a swipe glides on,
  farther and longer the faster it was.
- **Levels slide:** Radio, Podcasts, Audiobooks and Folders bring the next level in from the right,
  and Back slides it out.
- **Covers grow open** from Album of the Day, Home pins (albums, playlists, artists and shows), the
  Continue card and Search's albums.
- **Vinyl tonearm:** drag the arm across the record to seek, with a time pill by its head.
- **Fades:** messages and confirms fade in with their dim, the status bar's colour eases between
  pages, and a late cover colour fades in.
- **Volume drawer:** tap the status bar's volume for a Volume panel that slides down from the top
  and follows your finger, with an Output row. Swipe it up to close it; a press on it never goes Home.
- **Harder swipe to Home:** the swipe up from the bottom edge needs a little more travel, so it no
  longer fires by accident.
- **Softer motion:** ease-out page slides, cards and menus that fade and rise, cover and list fades,
  Now Playing cross-fades, sheets that fade out, progress bars that glide, 20 fps spinners and
  60 fps motion in the iPod theme.

### Playback and library

![Sleep Timer End of Track and End of Album, Saved Views and Pocket Favorite](docs/screenshots/everyday.jpg)

- **Playing bars** over the playing song's cover in Songs, playlists, Search, Daily Mix, Radio and
  Podcasts. The Queue and an artist's page take a soft wash of the cover's or photo's colour; an
  artist with no photo shows their initials.
- **Previous Queue:** started something by mistake? Now Playing's More sheet brings back the queue
  you replaced, at the same song and second.
- **Album end card:** when an album ends in Now Playing, Play Again, More by the artist, Something
  Similar or Shuffle Songs instead of silence.
- **Learns from skips:** songs you skip early come up less in Daily Mix and Shuffle; **Settings →
  Home Screen → Forget Skips** clears it.
- **Sleep Timer:** End of Track and End of Album pause the music when the track or album ends. The
  Sleep Timer is on the first page of the … sheet.
- **Pocket Favorite:** hold Play with the screen off to favourite the playing song.
- **Saved Views:** up to seven named filters (genre, decade, format, listening history) under
  Extras → Collections, and tag-based contributor browsing.
- **Waveform seek:** an optional waveform in Now Playing, prepared on a computer.
- **Playing row:** the playing song's row shows thin equalizer bars that step on the beat.
- **Now Playing background:** the blurred cover fills the page, behind the status bar too.
- **Lyrics:** word-timed lines are swept word by word, and Find Cover & Lyrics also searches NetEase
  and Kugou, best fits first.
- **Cassette:** a Cover theme prints a tape for the album.
- **Next and Previous:** a tap 250 ms after the last one counts (stock waited a second and dropped
  quick taps).
- **Podcasts:** sort shows by latest episode, title or last refresh.
- **Equalizer page:** the curve that plays first, the presets one page in.
- **Search:** the filter chips sit in one rounded bar.
- **Listening Stats:** hold a ranking row for Play, Go to Album and Go to Artist.
- **Folders:** an album grid and track numbers. Play counts are kept.
- **Playlists:** an A–Z rail on the local and Navidrome Playlists lists.
- **Radio:** hold any station for **Station Info**; a station with no logo gets a tile in a colour
  picked by its name, with its initials; a removed station fades and the rest close up. Radio Now
  Playing closes with a swipe down that follows your finger.

### Navidrome

- **Fetch ahead:** while a server queue plays, the next two songs are copied to the card, so a short
  Wi-Fi drop between songs doesn't stop the music. A stream that loses its connection keeps its place.
- **Download All** for a server playlist or Favorites, and Instant Mix for an artist.
- While a server stream or the radio plays, the library fill and downloads pause, so streams stay
  smooth.
- Lyrics are saved as `.lrc` beside downloaded songs, and streamed songs show the server's lyrics
  too.
- **Instant Mix** in a song's … menu plays songs like it; **Shuffle All** plays 500 random songs
  from the whole library.
- The server sees what is playing (Now Playing on Navidrome). Scrobbles wait and retry when a
  service is busy, and archived scrobbles can be re-sent.
- Navidrome Songs keep loading in the background (up to 20,000), and playlists, albums and
  Favorites open up to 5,000 songs.
- A **Server Songs** switch under Scrobbling, against double scrobbles when Navidrome scrobbles
  too. The server queue is kept over a power-off, and an automatic scrobble upload tries again when
  Wi-Fi comes back.

### Settings

![Grouped Settings, Back Up and Restore Settings, and the Cover Flow page](docs/screenshots/settings.jpg)

- **Light Mode:** Settings → Appearance → Background now offers **Light** and **Automatic** beside
  Black and Tinted. Light turns the pages light with dark text; accent colours are deepened so they
  stay easy to read. Automatic is light from 07:00 to 19:00 by the player's clock. Black stays the
  default. Album art, covers and photos never change, and the lock screen, the full-screen cover,
  Pod, Cassette, Vinyl, the VU Meter and the Line Out warning stay dark on purpose.
- **Battery Saver:** one switch in Settings → Battery and the Control Center, and it can turn itself
  on at a low battery. It dims the screen,
  turns it off after 30 seconds, pauses background downloads and scrobble uploads, and slows the
  Vinyl, Cassette and VU Meter pages; turning it off puts your own choices back.

![Battery Saver in Settings → Battery, beside M1+ Music's Battery History](docs/screenshots/battery.jpg)

- **Back Up Settings / Restore Settings** to the SD card: appearance, library views, LED Light, the
  Home sections, playback, keyboards, podcasts, the EQ and more. Older backups still restore.
- **Grouped Settings:** connections, Home Screen, Library and Now Playing up top, then Playback;
  a Cover Flow page under Library (Landscape, Start At, the Slider, volume buttons that move
  between albums), and Buttons, Screen and Power on one page.
- **Accents:** Blue, Pink, Yellow and Mint join the M1+ Music colours, plus a pure Red and a deeper
  Orange.
- **Swipe Up for Home**, on by default, in Buttons & Power. Double-tap Shift on the keyboard to lock
  capitals. A note under Language says the interface stays in English.
- **Waveform boot logo:** Shanling's mark over 40 orange waveform bars, with "Crafted with" and a
  heart. Your own `boot-logo.jpg` on the card still replaces it.

### Smaller touches

- Empty Downloaded, Playlists and Podcasts pages say what goes there, with a button to start.
- Deleting an Unsupported Files row or a Saved View shows an Undo toast instead of a confirm.
- A leaf in the status bar while Battery Saver is on; Control Center tiles show a press.
- The loading spinner waits a moment before it shows, so quick pages never flash it.
- Songs reopens instantly; full-width Play and Shuffle buttons appear from the first frame.
- The A–Z rail shows only on lists longer than the screen.
- The Control Center's EQ tile lights up while the EQ is on.
- The VU Meter's status line shows the playing format.
- Selection ticks, page titles, the A–Z bubble and cover reveals fade in.
- The lock screen has a soft shade under the clock; playlist and audiobook pages take their cover's
  colours; started audiobooks show a thin progress bar; AirPlay and Bluetooth pages have larger
  pictures; short messages use a compact card.
- The volume keys show stock's volume strip as a live view in your accent.

### Fixes

- Your Months shows the right postcard when the date changes at midnight.
- The Now Playing background uses full colour (no banding), and the mini player's blur works on the
  player's screen.
- Download All and the Cassette tape change run in short steps, so the screen stays smooth.
- The Line Out warning's hold pauses music that plays when it ends, before Line Out goes on.
- A second tap while a Daily Mix or Your Mixes card grows no longer opens a page under it.
- In Cover Flow a small sideways wobble counts as a tap.
- The Update Library scan window shows the folder in two lines.
- An album tile in the Albums grid grows in its cover's colour on its first open too.
- A short message such as "Network Disconnected" no longer stays on screen for good when the
  Control Center opens over it.
- The Update Library scan window closes when the scan ends, even with the Control Center open.
- Now Playing catches up when the song changed while another screen was in front.
- Playback no longer goes silent after a second Crossfade join with Gapless off.
- Single-line and wrapped lyrics share the left edge; slider thumbs reach the ends of their tracks.
- Battery Percentage digits stay readable after unplugging.
- Word-timed lyrics files show clean lines, and streamed lyrics are asked for again after a failed
  request.
- A mix that answers after you started another queue or station no longer replaces it.
- Podcast feed and episode dates after January 2038 read right.
- With 24-Hour Time off, the Scrobbling note and the Vinyl, Cassette and VU lines follow it.
- A sideways swipe on Home's rows no longer moves the page up or down.
- Clean-ups from the static analyzer, with no change in behaviour.

The full history is in the [release notes](https://github.com/iamgauravmishra/m1plus-music-updates/releases).

## Everything from M1+ Music

All of M1+ Music 1.13.0 is included:

- **Browse:** Cover Flow, album grids and lists, artist photos, A–Z indexes, playlists and folders.
- **Home:** pinned albums, playlists, songs and artists, Daily Mix, Recently Played, Listening Stats and a floating mini player.
- **Now Playing:** cover-colour backgrounds, three lyrics sizes, an idle display, Continue Playing, and Cassette, Vinyl and Lyrics Mode.
- **Extras:** album and folder shuffle, a virtual iPod, and online cover and lyrics lookup.
- **Podcasts, audiobooks and radio:** feeds and downloads, LibriVox, and internet radio with a station browser.
- **Scrobbling:** ListenBrainz and Last.fm, logged offline on the card.
- **Subsonic:** browse, search, stream and download from Navidrome, Gonic or Airsonic.
- **Equalizer:** 10-band editor, AutoEq downloads and a separate EQ per output.
- **Wi-Fi and Bluetooth:** WPA3, Enhanced Open and a browser page to manage the card.

![Cover Flow, the album grid and playlist mosaics](docs/screenshots/library.jpg)

![Now Playing, synced lyrics and an album's track list](docs/screenshots/playback.jpg)

![The touch-wheel iPod interface, a cover-tinted record and the podcast library](docs/screenshots/extras.jpg)

**One difference:** this edition's interface is in English, with an English QWERTY keyboard.
Song titles, artists and lyrics in other scripts still display with the stock multilingual font.

## Install and update

Download `update.bin` and `SHA256SUMS` from the [latest release](https://github.com/iamgauravmishra/m1plus-music-updates/releases/latest).
Verify the checksum, then install `update.bin` from the TF card using the player's System Update menu.
Once installed, later releases can be installed over Wi-Fi from **Settings → General → Software Update**.
Follow the [installation guide](docs/install.md) for preparation, updates and restoring stock.

Every release is checked before it is published: only the kernel and the root filesystem are
updated, the kernel is Shanling's stock one, and the root filesystem fits the stock partition.

**Flashing risk:** Custom firmware can fail or render a device unusable. Charge the player, verify the
checksum, and keep the official firmware available for recovery. You install it at your own risk;
the contributors are not responsible for damage or data loss.

## Documentation

Start with [installation](docs/install.md) and the [user guide](docs/guide.md), also a
[PDF with screenshots](https://github.com/iamgauravmishra/m1plus-music-updates/releases/latest/download/M1Plus-Music-User-Guide.pdf) attached to each release. For building or
contributing, see the [development workflow](docs/workflow.md) and the
[documentation index](docs/README.md).

## Support

Found a problem with this edition? [Open an issue](https://github.com/iamgauravmishra/m1plus-music-extra/issues)
and say what you did, what happened and which version is installed (**Settings → General → About**).

M1+ Music is the work of **@imfing**. If it is useful to you, you can support its development on [Ko-fi](https://ko-fi.com/imfing).

## License

[MIT](LICENSE). Shanling firmware is not included. Font and icon licenses accompany their assets.
Third-party code, fonts, icons and data are listed in [CREDITS.md](CREDITS.md).

## Acknowledgements

This project builds on [imfing/m1plus-music](https://github.com/imfing/m1plus-music) by **@imfing**.
This edition is maintained by **@iamgauravmishra**.

Inspired by Diamond Bond's [q2-pod](https://github.com/DiamondBond/q2-pod) for the Shanling Q2, which
also supplied the parametric EQ design, the UTC RTC fix and the charge-limit idea. Other borrowed
code and artwork is credited in its source file and module doc, and all of it is listed in
[CREDITS.md](CREDITS.md).
