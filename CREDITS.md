# Credits and third-party notices

This firmware is a modified edition of [imfing/m1plus-music](https://github.com/imfing/m1plus-music)
(MIT) by Xin ([@imfing](https://github.com/imfing)), who wrote most of the code here. The full git
history is kept, with each commit's author. This edition's additions are by
[@iamgauravmishra](https://github.com/iamgauravmishra), under the same [MIT license](LICENSE). If
M1+ Music is useful to you, you can support imfing on [Ko-fi](https://ko-fi.com/imfing).

Each borrowed piece is also credited in its source file header and module doc.

Features from M1+ Music releases after 1.13.0, ported to this edition's screens (MIT, imfing):
Swipe Up for Home (97e39839), Shift double-tap caps lock (94ac182d), the scan dialog's two-line
folder (526b22ae), the Shanling Home recovery steps (2015e946), NetEase and Kugou covers and lyrics
(2c95e288), the podcast shows' order (f231447c), word-by-word lyrics (fac5e7d6) and the Equalizer page's curve
first, with the presets one page in (daad1283, without Bass and Treble).

## Code

| Project | What is used here | License and copyright |
|---|---|---|
| [q2-pod](https://github.com/DiamondBond/q2-pod) by Diamond Bond | Parametric EQ engine and APO parser, Cover Flow design and cache design, radio playlist and CSV parsers, time zone table and UTC clock, Light mode and accents, MP4 chapter walk, the card program hand-over, the charge limit idea, several payload hooks and more | MIT, Copyright (c) 2026 Diamond Bond |
| [libbs2b](https://bs2b.sourceforge.net) 3.1.0 by Boris Mikhaylov | Crossfeed filters and level arithmetic | MIT, Copyright (c) 2005 Boris Mikhaylov |
| [shivaluma/shanling-m1plus-navidrome](https://github.com/shivaluma/shanling-m1plus-navidrome) | Early Navidrome work; the play queue layout was cross-checked against it | MIT, Copyright 2026 shivaluma and contributors |

q2-pod was MIT-licensed up to version 1.7.1 and is GPL-3.0-only from 1.7.2 on. The parts used here
come from its MIT versions.

## Ideas and references (written afresh here, no code copied)

- Rockbox PictureFlow: the Cover Flow depth look, through q2-pod.
- q2-pod's cover reader (`cc_read`): a glyph's alpha read as its coverage, the idea behind
  `cc_decode` box 3 for Light Mode's baked glyphs.
- [q2-podcasts](https://github.com/m-d-e-v/q2-podcasts) (MIT): the podcast download policy.
- [Project Nayuki QR Code generator](https://www.nayuki.io/page/qr-code-generator-library) (MIT): the
  QR code steps and mask penalty.
- Mark Adler's puff.c (zlib license): the shape of the PNG inflate.
- Android's OverScroller (AOSP, Apache-2.0): the fling formula.
- [keremersu35/ipod-player](https://github.com/keremersu35/ipod-player) (iPlayr, MIT, Kerem Ersu):
  the iPod look's values, metrics and timings.
- M1+ Music 1.14 (MIT, imfing): the look of its motion, redrawn for this edition's screens: the
  top banner, the sliding mini player title, the "..." card, Select mode's rows and bar, the song
  sheet, the playing bars, the Search chip bar, the Now Playing blurred background, the album and Now Playing cover flights, the Queue sheet, the parallax page push, the bending A-Z letters, the row swipe and pull for Search, and the Control Center's blurred backdrop (its blur recipe and strength), and the cover shrinking beside the title on the way to the lyrics.
- [amll-dev/applemusic-like-lyrics](https://github.com/amll-dev/applemusic-like-lyrics): the lyrics
  motion.

## Data

- [AutoEq](https://github.com/jaakkopasanen/AutoEq) by Jaakko Pasanen (MIT): headphone presets,
  downloaded on request and not bundled.
- CA certificates from Mozilla, as published by [curl.se](https://curl.se/docs/caextract.html)
  (MPL-2.0): `assets/cacert.pem`.

## Fonts and icons

- Inter (SIL OFL 1.1): [assets/fonts/OFL-Inter.txt](assets/fonts/OFL-Inter.txt).
- Source Han Sans (SIL OFL 1.1): [assets/fonts/OFL-SourceHanSans.txt](assets/fonts/OFL-SourceHanSans.txt).
- Jost, for the VU meter (SIL OFL 1.1): [assets/vu/OFL-Jost.txt](assets/vu/OFL-Jost.txt).
- Source Sans, in the PDF user guide only (SIL OFL 1.1):
  [adobe-fonts/source-sans](https://github.com/adobe-fonts/source-sans).
- Lucide (ISC; its Feather-derived icons MIT): [assets/icons/lucide/LICENSE](assets/icons/lucide/LICENSE).
- Tabler Icons (MIT, Copyright (c) 2020-2026 Paweł Kuna): [assets/icons/tabler/LICENSE](assets/icons/tabler/LICENSE).
- The radio glyph, redrawn from [IconPark](https://github.com/bytedance/IconPark) "radio"
  (Copyright ByteDance, [Apache-2.0](https://www.apache.org/licenses/LICENSE-2.0)).
- [Simple Icons](https://simpleicons.org) (CC0-1.0): the Last.fm and DLNA marks.
- The MusicBrainz icon (2016, MetaBrainz Foundation; public domain on Wikimedia Commons), for
  ListenBrainz.

## Shanling firmware

The stock firmware belongs to Shanling. It is not in this repository and is not covered by the MIT
license. The released `update.bin` contains Shanling's firmware with this project's changes. This is
an unofficial project, not affiliated with Shanling. Product and service names are trademarks of
their owners.

## MIT license text

The MIT-licensed code above is used under these notices:

    Copyright (c) 2026 Diamond Bond
    Copyright (c) 2005 Boris Mikhaylov
    Copyright 2026 shivaluma and contributors

    Permission is hereby granted, free of charge, to any person obtaining a copy
    of this software and associated documentation files (the "Software"), to deal
    in the Software without restriction, including without limitation the rights
    to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
    copies of the Software, and to permit persons to whom the Software is
    furnished to do so, subject to the following conditions:

    The above copyright notice and this permission notice shall be included in all
    copies or substantial portions of the Software.

    THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
    IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
    FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
    AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
    LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
    OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
    SOFTWARE.
