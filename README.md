<p align="center">
  <img src="docs/m1plus-music.jpg" alt="M1+ Music on the Shanling M1 Plus, showing iPod mode, Now Playing and Vinyl Mode" width="100%">
</p>

<p align="center">
  A modern music-player interface for the <b>Shanling M1 Plus</b>.<br>
  Built on official V2.1 firmware, with Navidrome/Subsonic support.
</p>

<p align="center">
  <b><a href="https://github.com/iamgauravmishra/m1plus-music-navidrome/releases/latest">Download</a></b> ·
  <b><a href="#install-and-update">Install</a></b> ·
  <b><a href="docs/guide.md">User guide</a></b> ·
  <b><a href="#screenshots">Screenshots</a></b> ·
  <b><a href="#documentation">Development</a></b>
</p>

This project builds on [imfing/m1plus-music 1.3.1](https://github.com/imfing/m1plus-music), retaining its player features and adding Navidrome/Subsonic support and Sample Rate RGB. See [Acknowledgements](#acknowledgements) for credit.

## Features

- **Browse:** Cover Flow, album grids/lists, Artists, an A–Z Songs list and Playlists.
- **Search:** find music and podcasts with an on-screen QWERTY keyboard.
- **Home:** Daily Mix, Recently Played and a floating mini player.
- **Now Playing:** cover-colour backgrounds, rounded artwork and remaining time.
- **Podcasts:** local episodes, top shows and episodes for your region, directory search, feed subscriptions and episode downloads.
- **Extras:** album/folder shuffle, internet radio, a virtual iPod, Cassette Mode, Vinyl Mode and an online cover and lyrics lookup.
- **Navidrome:** keep server credentials on the SD card, sync a paged library index, browse and search tracks, and stream supported audio over Wi-Fi without requesting transcoding. Download songs to SD with progress and safe conditional resume. Shared album artwork, server status, and a Songs/DSD Downloads grid or list are included.
- **Navidrome in Libraries:** merge server tracks into Songs, Albums, Artists, Album Artists, Genres and Composers; include them in global search and the virtual iPod/Cover Flow. Stream-only tracks carry a small green source dot. Local matches and downloaded files remain local entries. Mixed queues follow the current view's order.
- **🌈 Sample Rate RGB:** a dedicated settings page with ten colour themes and fifteen effects for normal playback, USB audio output and USB DAC input. Sample-rate colours, independent ambient palettes, pause fading, volume warnings and battery reminders share one lighting controller. See [RGB lighting](#-rgb-lighting).
- **Appearance:** an accent colour, a translucent lock screen, minimal theme, Lucide icons and Inter + Source Han Sans fonts.
- **Equalizer:** a 10-band EQ editor, AutoEq headphone corrections downloaded over Wi-Fi, parametric presets from the card and a separate EQ for headphones, line out and USB DACs.
- **Wi-Fi:** a new Wi-Fi page with WPA3 and Enhanced Open, and a redesigned Wi-Fi Transfer page to browse, upload, download and organise the card from a browser.
- **Settings:** choose menu items, pull-down tiles, startup behaviour, Cover Flow orientation.
- **Languages:** the added UI follows the player's language setting, with 13 translations.

Stock settings and Tidal remain accessible. See the [user guide](docs/guide.md) for controls and options.
The 1.3.1 update also includes the upstream Settings, lyrics and Equalizer fixes, a Hi-Res alphabet rail, Search navigation and stream-format display fixes, and download and mixed-queue reliability improvements.

## Screenshots

**Library:** Cover Flow, albums and playlists.

![Cover Flow, the album grid and playlist mosaics](docs/screenshots/library.jpg)

**Playback:** Now Playing, synced lyrics and album details.

![Now Playing, synced lyrics and an album's track list](docs/screenshots/playback.jpg)

**Extras:** iPod mode, Vinyl Mode and podcasts.

![The touch-wheel iPod interface, a cover-tinted record and the podcast library](docs/screenshots/extras.jpg)

**Home, settings and search:** Daily Mix, grouped settings and QWERTY search.

![Daily Mix on Home, the Settings page and music search with the QWERTY keyboard](docs/screenshots/settings-and-search.jpg)

## Install and update

Download `update.bin` and `SHA256SUMS` from the [latest release](https://github.com/iamgauravmishra/m1plus-music-navidrome/releases/latest).
Verify the checksum, then install `update.bin` from the TF card using the player's System Update menu. Read the [release notes](docs/releases/1.3.1.md) and [installation guide](docs/install.md) first.
The built-in Software Update can fetch public release assets. TF-card installation is available from the release downloads.
The update changes the app payload and UI assets through the existing kernel/rootfs update path; it does not patch the bootloader or recovery. Keep a stock restore package available and do not interrupt an update.

This is unofficial third-party firmware. Install it at your own risk. Back up your card and keep the player charged during updates. I am not responsible for damage caused by installing or using this firmware.

## Documentation

Start with [installation](docs/install.md), then the [user guide](docs/guide.md).
For building or contributing, see the [development workflow](docs/workflow.md).
The [documentation index](docs/README.md) lists technical references.

## 🌈 RGB lighting

Open **Extras → Settings → System → Sample Rate RGB**. The master switch controls
all lighting effects and reminders. Breathing is the default effect. The separate
Volume Warning switch enables three yellow flashes when player volume crosses above 75.

| 🎨 Sample-rate themes | |
|---|---|
| Original five | Original Mixed · Ember to Gold · Arctic · Aurora · Pastel |
| Added profiles | Cyberpunk · Deep Canopy · Sunset Horizon · Deep Space · Monochrome Ice |

The [colour profile table](assets/sample_rate_color_profiles.csv) contains the exact
red/green/blue levels for PCM and corresponding DSD/DoP rates through DSD512.
PCM selection follows sample rate. Identified native DSD uses its corresponding
DoP carrier rate. The new profiles preserve each supplied channel value, including
mixes whose combined levels exceed 100%, so perceived brightness varies by theme.

| ✨ Effect group | Available effects |
|---|---|
| Sample-rate colours | Stable · Breathing · Strobe · Flash / Pulse · Heartbeat · Lighthouse Sweep |
| Independent colours | Candle / Fire · Color Wave · Harmonic Interference · Golden Ratio Walk · Mosaic Shift · Forest Canopy · Space Nebula · Ember Cool-Down · Focus Fade |

- **🔆 Volume brightness** rises one intensity level per five volume steps, reaching
  level 17 at volume 85. Volume zero turns playback effects off. Alerts use fixed brightness.
- **💛 Volume reminder** flashes three times, 150 ms on and 150 ms off. The first
  reading establishes a baseline. Lowering volume to 75 or below rearms it. Level 75
  is a reminder threshold, not a measured headphone sound-pressure limit.
- **🔋 Battery reminders** give two amber flashes on crossings through 20%, 10% and
  5%, with hysteresis and charging-state suppression.
- **⏸ Pause fade** dims normal playback and USB audio output over 500 ms, holds dim
  for two seconds, then turns off. USB DAC host pause is not reliably exposed, so its
  animation can continue while the computer is silent.
- **⏳ Focus Fade** takes 25 minutes from cool white to amber and holds the final
  colour. Pausing or a temporary alert suspends its clock. Stop or reselection resets it.

The controller reads metadata, volume and device status and writes the LED driver.
It does not process audio samples. The hardware has 17 levels per channel, so fine
colour changes become discrete steps, especially at low volume. Normal, USB audio
and USB DAC lighting in development build `V2.1zSWOGAAAP` was reported tested by the
maintainer. See [technical behaviour and limits](docs/modules/format-lamp.md).

## License

[MIT](LICENSE). Shanling firmware is not included. Font and icon licenses accompany their assets.

## Acknowledgements

This repository is based on [imfing/m1plus-music](https://github.com/imfing/m1plus-music) by imfing and its contributors. It retains the upstream project and adds Navidrome/Subsonic integration; upstream features such as Tidal remain included. See the upstream repository for its original project history and credits.

The Navidrome queue ABI was cross-checked against
[shivaluma/shanling-m1plus-navidrome](https://github.com/shivaluma/shanling-m1plus-navidrome)
(MIT, copyright 2026 shivaluma and contributors). Shanling supplies the official
V2.1 firmware foundation. This is an unofficial community modification.

Inspired by Diamond Bond's [q2-pod](https://github.com/DiamondBond/q2-pod) for the Shanling Q2.
The radio placeholder glyph derives from [IconPark](https://github.com/bytedance/IconPark) `radio` (Apache-2.0).
