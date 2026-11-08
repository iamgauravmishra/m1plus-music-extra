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
  <b><a href="#-rgb-lighting">RGB lighting</a></b> ·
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

## 🌈 RGB lighting

**🎨 10 colour themes · ✨ 15 effects · 🎧 Normal playback · 🔗 USB audio output · 💻 USB DAC input**

![Real-device RGB settings, playback effects, DSD playback and colour themes](docs/screenshots/rgb-device-showcase.jpg)

Frames from @iamgauravmishra's device recording. The footage shows an earlier
menu layout with the original five themes and six effects. The current selections
are detailed below. Photographs retain the recorded lamp colours, with cropping
and resizing for presentation. Camera exposure affects their appearance.

<details>
<summary>🎬 Watch the lamp and effect controls in action</summary>

![Twelve-second real-device RGB demonstration](docs/screenshots/rgb-device-demo.gif)

A silent excerpt from the same recording, showing effect selection and the lamp
changing colour. The animation is compressed for the README.

[Watch or download the silent MP4](docs/media/rgb-demo.mp4).

</details>

[📷 Open the full device gallery](docs/rgb-gallery.md) for individual screenshots,
captions and recording details.

> 🎵 **Sample rate** → 🎨 **Colour theme** → 💡 **Playback effect** → 🌗 **Volume-scaled lamp output**

### 🎛️ Controls

Open **Extras → Settings → System → Sample Rate RGB**, between Display and Appearance.

| Control | Behaviour |
|---|---|
| 💡 Sample Rate RGB | Master on/off switch. Off disables every added effect and reminder and restores the saved stock lamp setting. |
| 🔊 Volume Warning | Separate preference for the three-flash yellow reminder when device volume crosses above 75. The master switch also governs this reminder. |
| ✨ Playback Effect | Two groups distinguish effects that retain the selected sample-rate colour from animations that supply their own colours. |
| 🎨 Colour Theme | Ten saved sample-rate palettes. Breathing and Original Mixed are the defaults. |

Choices are saved atomically. Saved effect IDs retain their existing meanings. The new pages use upstream's settings-card layout and icon system. The added labels currently use English fallback text in all locales.

### 🎨 Ten sample-rate themes

| Theme | Visual character |
|---|---|
| 🟥 🟪 🟦 🟩 **Original Mixed** | Rose/magenta through violet, blue and green. DSD512 targets pure green. |
| 🟥 🟧 🟨 **Ember to Gold** | Warm red-orange through gold. |
| 🟦 🟦 ⬜ **Arctic** | Blue-led mixes moving towards cool, pale tones. |
| 🟥 🟪 🟦 🟩 **Aurora** | Red-violet through blue into green. |
| 🟪 🟦 🟩 **Pastel** | Softer multi-channel mixes. |
| 🟥 🟧 🟩 🟦 **Cyberpunk** | Strong warm mixes progressing towards cyan. |
| 🟩 🟨 🟪 🟦 **Deep Canopy** | Green/olive mixes progressing towards violet-blue. |
| 🟥 🟧 🟨 🟩 **Sunset Horizon** | Red through amber into yellow-green. |
| 🟪 🟥 🟦 🟩 **Deep Space** | Magenta/warm mixes progressing towards cyan. |
| ⬜ 🟦 🟦 **Monochrome Ice** | Near-white mixes becoming increasingly blue/cyan. |

Emoji trails are illustrative. The exact channel targets are in the expandable tables below and in `assets/sample_rate_color_profiles.csv`. These are per-channel percentages, so some supplied profiles total above 100%. Each channel remains within its own hardware limit. Physical colours depend on the lamp, and its 17 levels per channel quantize the requested ratios, especially at low volume.

<details>
<summary>🎨 Original Mixed — exact RGB targets</summary>

| PCM rate / DoP carrier | DSD mapping | 🔴 Red | 🟢 Green | 🔵 Blue |
|---|---|---:|---:|---:|
| 44.1 kHz | — | 65% | 10% | 25% |
| 48 kHz | — | 50% | 10% | 40% |
| 88.2 kHz | — | 30% | 10% | 60% |
| 96 kHz | — | 10% | 20% | 70% |
| 176.4 kHz | DSD64 | 10% | 35% | 55% |
| 192 kHz | — | 10% | 50% | 40% |
| 352.8 kHz | DSD128 | 10% | 65% | 25% |
| 384 kHz | — | 15% | 75% | 10% |
| 705.6 kHz | DSD256 | 10% | 80% | 10% |
| 1,411.2 kHz | DSD512 | 0% | 100% | 0% |

</details>

<details>
<summary>🎨 Ember to Gold — exact RGB targets</summary>

| PCM rate / DoP carrier | DSD mapping | 🔴 Red | 🟢 Green | 🔵 Blue |
|---|---|---:|---:|---:|
| 44.1 kHz | — | 90% | 5% | 5% |
| 48 kHz | — | 85% | 10% | 5% |
| 88.2 kHz | — | 80% | 15% | 5% |
| 96 kHz | — | 75% | 20% | 5% |
| 176.4 kHz | DSD64 | 70% | 25% | 5% |
| 192 kHz | — | 65% | 30% | 5% |
| 352.8 kHz | DSD128 | 60% | 35% | 5% |
| 384 kHz | — | 55% | 40% | 5% |
| 705.6 kHz | DSD256 | 50% | 45% | 5% |
| 1,411.2 kHz | DSD512 | 45% | 45% | 10% |

</details>

<details>
<summary>🎨 Arctic — exact RGB targets</summary>

| PCM rate / DoP carrier | DSD mapping | 🔴 Red | 🟢 Green | 🔵 Blue |
|---|---|---:|---:|---:|
| 44.1 kHz | — | 5% | 5% | 90% |
| 48 kHz | — | 5% | 10% | 85% |
| 88.2 kHz | — | 5% | 20% | 75% |
| 96 kHz | — | 5% | 30% | 65% |
| 176.4 kHz | DSD64 | 5% | 40% | 55% |
| 192 kHz | — | 10% | 40% | 50% |
| 352.8 kHz | DSD128 | 15% | 40% | 45% |
| 384 kHz | — | 20% | 40% | 40% |
| 705.6 kHz | DSD256 | 25% | 35% | 40% |
| 1,411.2 kHz | DSD512 | 30% | 35% | 35% |

</details>

<details>
<summary>🎨 Aurora — exact RGB targets</summary>

| PCM rate / DoP carrier | DSD mapping | 🔴 Red | 🟢 Green | 🔵 Blue |
|---|---|---:|---:|---:|
| 44.1 kHz | — | 70% | 5% | 25% |
| 48 kHz | — | 55% | 5% | 40% |
| 88.2 kHz | — | 40% | 5% | 55% |
| 96 kHz | — | 25% | 5% | 70% |
| 176.4 kHz | DSD64 | 10% | 15% | 75% |
| 192 kHz | — | 5% | 30% | 65% |
| 352.8 kHz | DSD128 | 5% | 50% | 45% |
| 384 kHz | — | 5% | 65% | 30% |
| 705.6 kHz | DSD256 | 5% | 75% | 20% |
| 1,411.2 kHz | DSD512 | 5% | 85% | 10% |

</details>

<details>
<summary>🎨 Pastel — exact RGB targets</summary>

| PCM rate / DoP carrier | DSD mapping | 🔴 Red | 🟢 Green | 🔵 Blue |
|---|---|---:|---:|---:|
| 44.1 kHz | — | 55% | 20% | 25% |
| 48 kHz | — | 45% | 20% | 35% |
| 88.2 kHz | — | 35% | 20% | 45% |
| 96 kHz | — | 25% | 25% | 50% |
| 176.4 kHz | DSD64 | 20% | 35% | 45% |
| 192 kHz | — | 20% | 45% | 35% |
| 352.8 kHz | DSD128 | 25% | 50% | 25% |
| 384 kHz | — | 30% | 50% | 20% |
| 705.6 kHz | DSD256 | 35% | 45% | 20% |
| 1,411.2 kHz | DSD512 | 40% | 40% | 20% |

</details>

<details>
<summary>🎨 Cyberpunk — exact RGB targets</summary>

| PCM rate / DoP carrier | DSD mapping | 🔴 Red | 🟢 Green | 🔵 Blue |
|---|---|---:|---:|---:|
| 44.1 kHz | — | 60% | 10% | 30% |
| 48 kHz | — | 70% | 10% | 20% |
| 88.2 kHz | — | 80% | 15% | 5% |
| 96 kHz | — | 85% | 20% | 5% |
| 176.4 kHz | DSD64 | 90% | 30% | 10% |
| 192 kHz | — | 75% | 40% | 15% |
| 352.8 kHz | DSD128 | 60% | 50% | 20% |
| 384 kHz | — | 45% | 60% | 35% |
| 705.6 kHz | DSD256 | 25% | 75% | 60% |
| 1,411.2 kHz | DSD512 | 0% | 90% | 100% |

</details>

<details>
<summary>🎨 Deep Canopy — exact RGB targets</summary>

| PCM rate / DoP carrier | DSD mapping | 🔴 Red | 🟢 Green | 🔵 Blue |
|---|---|---:|---:|---:|
| 44.1 kHz | — | 15% | 60% | 25% |
| 48 kHz | — | 20% | 65% | 15% |
| 88.2 kHz | — | 25% | 70% | 5% |
| 96 kHz | — | 30% | 60% | 10% |
| 176.4 kHz | DSD64 | 35% | 50% | 15% |
| 192 kHz | — | 40% | 40% | 30% |
| 352.8 kHz | DSD128 | 45% | 35% | 40% |
| 384 kHz | — | 50% | 30% | 55% |
| 705.6 kHz | DSD256 | 40% | 35% | 75% |
| 1,411.2 kHz | DSD512 | 30% | 40% | 90% |

</details>

<details>
<summary>🎨 Sunset Horizon — exact RGB targets</summary>

| PCM rate / DoP carrier | DSD mapping | 🔴 Red | 🟢 Green | 🔵 Blue |
|---|---|---:|---:|---:|
| 44.1 kHz | — | 90% | 10% | 0% |
| 48 kHz | — | 85% | 15% | 0% |
| 88.2 kHz | — | 80% | 20% | 0% |
| 96 kHz | — | 75% | 25% | 0% |
| 176.4 kHz | DSD64 | 70% | 30% | 0% |
| 192 kHz | — | 65% | 35% | 0% |
| 352.8 kHz | DSD128 | 60% | 40% | 0% |
| 384 kHz | — | 55% | 45% | 0% |
| 705.6 kHz | DSD256 | 50% | 50% | 0% |
| 1,411.2 kHz | DSD512 | 45% | 55% | 0% |

</details>

<details>
<summary>🎨 Deep Space — exact RGB targets</summary>

| PCM rate / DoP carrier | DSD mapping | 🔴 Red | 🟢 Green | 🔵 Blue |
|---|---|---:|---:|---:|
| 44.1 kHz | — | 50% | 10% | 70% |
| 48 kHz | — | 60% | 10% | 60% |
| 88.2 kHz | — | 70% | 10% | 50% |
| 96 kHz | — | 80% | 15% | 40% |
| 176.4 kHz | DSD64 | 90% | 20% | 30% |
| 192 kHz | — | 75% | 30% | 35% |
| 352.8 kHz | DSD128 | 60% | 40% | 40% |
| 384 kHz | — | 45% | 50% | 50% |
| 705.6 kHz | DSD256 | 30% | 60% | 65% |
| 1,411.2 kHz | DSD512 | 15% | 75% | 80% |

</details>

<details>
<summary>🎨 Monochrome Ice — exact RGB targets</summary>

| PCM rate / DoP carrier | DSD mapping | 🔴 Red | 🟢 Green | 🔵 Blue |
|---|---|---:|---:|---:|
| 44.1 kHz | — | 90% | 90% | 90% |
| 48 kHz | — | 85% | 88% | 92% |
| 88.2 kHz | — | 80% | 85% | 95% |
| 96 kHz | — | 70% | 80% | 98% |
| 176.4 kHz | DSD64 | 60% | 75% | 100% |
| 192 kHz | — | 50% | 70% | 95% |
| 352.8 kHz | DSD128 | 40% | 65% | 90% |
| 384 kHz | — | 30% | 60% | 85% |
| 705.6 kHz | DSD256 | 20% | 55% | 80% |
| 1,411.2 kHz | DSD512 | 10% | 50% | 75% |

</details>


PCM classification uses sample rate alone. Native DSD is divided by 16 to select the equivalent DoP-carrier row. Named DSD mappings cover DSD64 through DSD512. PCM below 44.1 kHz uses the first row. Between listed rates, lookup uses the next applicable threshold, with the 705.6 kHz palette covering rates above 384 kHz and below 1,411.2 kHz.

### ✨ Effects using sample-rate colours

These six choices preserve the selected theme's rate-dependent colour.

| Effect | Visual rhythm | Timing |
|---|---|---|
| 💡 **Stable** | `● ● ● ●` | Steady format colour. |
| 🌬️ **Breathing** | `· ○ ● ○ ·` | Smooth four-second brightness cycle. Default. |
| ⚡ **Strobe** | `● · ● · ●` | 150 ms on / 150 ms off. |
| 💥 **Flash / Pulse** | `● · · ● · ·` | 400 ms on in a 1,200 ms cycle. |
| 💓 **Heartbeat** | `● ○ · · ● ○` | Two shaped brightness pulses per 1.6 seconds. |
| 🗼 **Lighthouse Sweep** | `· ○ ● ◦ · ·` | Six-second buildup, peak and fade. |

### 🌌 Effects with independent colours

These nine choices supply their own palettes while selected. Their colours take precedence over the sample-rate theme.

| Effect | Palette / movement | Timing |
|---|---|---|
| 🕯️ **Candle / Fire** | 🟥 🟧 🟨 Irregular warm-colour and brightness changes. | Bounded randomized flicker. |
| 🌈 **Color Wave** | 🟥 🟧 🟨 🟩 🟦 🟪 Smooth spectrum cycle. | Twelve seconds. |
| 🌀 **Harmonic Interference** | Hue drift combined with a separate brightness wave. | Seven-second hue and three-second brightness cycles, jointly repeating at 21 seconds. |
| 🧭 **Golden Ratio Walk** | Golden-angle hue targets with smooth transitions. | Eight-second transitions. |
| 🧩 **Mosaic Shift** | Hold a palette colour, then crossfade. | Five-second hold and one-second transition. |
| 🌳 **Forest Canopy** | 🟩 🟨 Green/olive tones with warm sunlight shifts. | Slow colour and brightness cycles. |
| 🌌 **Space Nebula** | 🟪 🟦 Cosmic purple, magenta, blue and pink. | One minute per palette transition. |
| 🔥 **Ember Cool-Down** | ⬜ 🟨 🟧 🟥 🟪 Cooling glow. | Ninety-second cycle with a soft two-second restart. |
| 📖 **Focus Fade** | ⬜ → 🟨 Cool white gradually warms to amber. | Twenty-five minutes, then holds amber. |

Animations are time-driven. They perform no spectrum, amplitude or PCM-sample analysis. Their clock pauses during normal playback pause and transient reminders. Stop or explicit effect selection resets it.

### 🌗 Brightness, pause and reminders

- **Volume scaling** uses one intensity step for device-volume levels 1–5, the second for 6–10, and so on. Volume zero targets off. Levels 81–85 reach intensity 17, and higher values stay at that ceiling regardless of the configured maximum-volume cap. The selected RGB ratios are scaled per channel, with hardware rounding.
- **Pause fade** applies to normal playback and USB audio output. It fades to 20% over 500 ms, holds dim for two seconds, then targets off. USB DAC input omits pause fade because reliable computer-pause detection is unavailable.
- **Yellow volume reminder** triggers on a crossing from 75 or below to above 75, with three 150 ms on / 150 ms off flashes. Returning to 75 or below cancels/rearms it. The first reading establishes the baseline. The reminder uses a user-selected volume threshold.
- **Amber battery reminder** gives two brief flashes when capacity crosses 20%, 10% or 5%. Each threshold rearms only after capacity rises three percentage points above it. Initial readings establish the baseline, and charging/full states suppress it. Volume reminders take priority.

### 🔌 Playback modes

| Mode | Rate source | Pause behaviour |
|---|---|---|
| 🎧 Normal playback | Stock queue record and `mclGetInfo` metadata. | Pause fade. |
| 🔗 USB audio output to an external DAC | The normal playback metadata path. | Pause fade. |
| 💻 USB DAC input from a computer | Bounded read of `/sys/class/uac2/uac2_samprate` while the stock USB state indicates DAC input. | Driver-reported rate remains authoritative, without host-pause inference. |

Missing/zero USB input rate restores stock lamp behaviour. Internet Radio also falls back to stock lighting. External DAC/computer-only volume changes are outside the device-volume scale.

The controller reads metadata, volume and device status and writes the LED driver.
It does not process audio samples. Normal, USB audio and USB DAC lighting in
development build `V2.1zSWOGAAAP` was reported tested by the maintainer.
See [technical behaviour and limits](docs/modules/format-lamp.md).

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

## License

[MIT](LICENSE). Shanling firmware is not included. Font and icon licenses accompany their assets.

## Acknowledgements

Navidrome/Subsonic additions and Sample Rate RGB are designed and contributed by **@iamgauravmishra**.

This repository is based on [imfing/m1plus-music](https://github.com/imfing/m1plus-music) by imfing and its contributors. It retains the upstream project and adds Navidrome/Subsonic integration; upstream features such as Tidal remain included. See the upstream repository for its original project history and credits.

The Navidrome queue ABI was cross-checked against
[shivaluma/shanling-m1plus-navidrome](https://github.com/shivaluma/shanling-m1plus-navidrome)
(MIT, copyright 2026 shivaluma and contributors). Shanling supplies the official
V2.1 firmware foundation. This is an unofficial community modification.

Inspired by Diamond Bond's [q2-pod](https://github.com/DiamondBond/q2-pod) for the Shanling Q2.
The radio placeholder glyph derives from [IconPark](https://github.com/bytedance/IconPark) `radio` (Apache-2.0).
