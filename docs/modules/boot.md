# Boot logo, quotes, settings slides

**Sources:** `tools/mod_boot.py`, `tools/boot_logo.py`, `assets/boot-logo.svg`, `patch/power.c`,
`assets/S11logo_display_shell`.

## Logo

`/etc/init.d/S11logo_display_shell` runs `display_logo` on `images/xx/logo180.jpg` when
`/mnt/data/config.ini` has `ROTATEMODE=1`, else on `logo.jpg`. These are the only splash images.
`display_logo` draws 1:1, so a replacement must be a 320x480 baseline JPEG (`logo180` is `logo`
turned 180 degrees).

`assets/boot-logo.svg` is Shanling's mark on black, all outlines (no fonts, no gradients):
- the swirl S emblem of the stock default album cover (`images/xx/defaultcover.png`, 66 px),
  traced to a 140 px outline, over the SHANLING wordmark traced from the stock `logo.jpg`;
- a waveform under it: 40 rounded bars, 4 px wide every 7.4 px, in orange `#FF6A1A`, taller and
  more opaque towards the middle (the heights are fixed in the SVG);
- "Crafted with" in Inter Medium 12 px (`assets/fonts/Inter-m1plus.ttf` outlines) and a drawn red
  heart at the bottom (the panel has no emoji font).

`tools/boot_logo.py` (`brew install librsvg`) renders it into the committed `assets/boot-logo.jpg`
and `boot-logo180.jpg` (about 17 KB each); `tools/mod_overlays.py --generate` redraws the
power-off splash from the same raster. The manual's cover keeps the earlier **M1+** wordmark in
`assets/manual-mark.svg`.
`mod_boot.py` checks both stock files by SHA-256 and each new file's frame header, and keeps
mode 755.

## Card logo

The stock splash script, pinned by SHA-256, is replaced by `assets/S11logo_display_shell` (stock
mode and mtime). It works like q2-pod's card logo, but in shell only, with no payload code.

- **Display:** `/mnt/data/m1plus/boot-logo.jpg`, or `boot-logo180.jpg` under `ROTATEMODE=1`, when
  present, else the built-in file. There is one `display_logo` call.
- **Import** (in the background, beside the display): waits up to 60 s for `/mnt/mmc` in
  `/proc/mounts`, since the card mounts after the splash. `/tmp/mmc_add` is no sign:
  `add_removesd.sh` touches it even when the mount fails, as for the whole-disk `mmcblk4` event
  early in boot (exFAT "failed to read boot sector"). Then it follows `/boot-logo.jpg` on the card:
  - **Changed** (its md5 differs from `boot-logo.md5`): `jpeg_size` reads the width and height
    from the JPEG's frame header (SOF0-15, after any APP segments) with `od`, before anything is
    decoded. The stock `ffmpeg`, at `nice 19`, scales the card file to 320x480 with no aspect kept,
    with the decoder bound `-max_pixels 8388608`: ffmpeg follows a later frame header, which
    `jpeg_size` never reads. It then turns that small copy with `hflip,vflip`, so the source is
    decoded once. Both go through
    `.tmp` files and `mv`; the md5 is written only once both are installed, then `sync` runs.
  - **Unchanged:** nothing runs.
  - **Missing** from a mounted card: the three files are deleted.
  - **No card:** nothing changes.
- **Limits:**
  - Files over 2 MB are ignored, with no md5.
  - **Refused**, with the md5 kept so the file is not looked at again: no JPEG frame header (a PNG,
    say), over 4096 px a side, or over 8 megapixels. ffmpeg decodes the whole frame before scaling,
    about 2 bytes a pixel (a 10000x10000 JPEG of 1.6 MB needs about 190 MB), and the player has
    128 MiB.
  - **A failed conversion** (ffmpeg, a frame over `-max_pixels`, a full `/mnt/data`, `mv`) keeps
    the old logo and writes no md5, so the next boot tries again; the decoder refuses an oversized
    frame before taking its memory.
  - ffmpeg's mjpeg output is an 8-bit, three-component baseline JPEG, as `display_logo` needs. A
    JPEG's EXIF orientation is not applied.
- A new file shows from the second power-on: the first imports it.
- The power-off page shows the imported logo too (payload hook 48, `patch/power.c`
  `pwr_shutdown_image`): poweroff_page_init's lookup of `img_shutdown` (`0x540cf4`) decodes
  `boot-logo.jpg` once and sets it on the widget when it is 320x480. No file, a failed decode or
  another size keeps the built-in picture ([overlays](overlays.md)). Under `ROTATEMODE=1` AWTK
  turns the page, so the upright copy serves both. Every power-off (the key, the pull-down, idle
  and low battery) opens this page.

## Quotes

The stock font gives the curly quotes the CJK em advance, so "Paul's" shows a wide gap. The step
can map them to the straight glyphs, but it accepts a non-stock font only if every curly quote is
already mapped and narrower than half an em. With Inter the quotes are proper, so the release
keeps them curly.

## Slides

Every settings window in `ui/systemset/` gets `open_anim_hint` and `close_anim_hint` =
`slide_left(duration=250,easing=cubic_out)` (an ease out, the curve of the stock lock screen's 200 ms close hint): a page
slides in from the right and back out. `fwupdate_page` and `fwdownload_page` stay stock, the way
back to a known build. There is no switch; a stuck page needs a code change in
`mod_boot.apply_anim`.

## Slide safety rule

A close animation keeps the window in the stack, visible, until it ends in the main loop (200 ms).
Code that pops windows in a loop and expects the stack to change synchronously
(`while (top != X) navigator_back();`) would spin and the watchdog would reboot. The only such
loops are Album detail "play from here" and the jump list. Both stop at the first `playing_page` or
`home_page`, and they open only from library pages, the Now Playing "more" dialog, the Home
dispatcher and search, never from settings code (a static reachability search over stock `demo`).
So the slides stay on all settings windows; new code must not add such a loop reachable from them.

Behaviour differences without hanging: the folder-scan dialog on the specified-folder page opens
about 200 ms late after Back, two closes or opens within one slide share a pending slot, and the
pull-down to settings slides in while the finger is down.

## M1+ page slides

Our pages slide like the settings windows, with the page beneath drifting left a third as far
(the parallax push, after M1+ Music 1.14, MIT, imfing): `M1_PUSH` while `patch/pagepush.c`'s
animator is registered, else `M1_SLIDE` (the settings windows' own hint). No `m1plus_*` asset
carries a hint (`TEST=shared` checks the assets). `patch/common.c` sets it at the moment of use:

- `m1_slide_in(win)` right after a page's `window_open` (the pod pages in `open_page`, but not the
  Home instance of the menu; the library, Cover Flow, Navidrome, Podcasts, Radio, Wi-Fi and
  Bluetooth pages). Cover Flow's Back slides out with `m1_back()`. The iPod fades instead
  (`M1_FADE_WIN`): `m1_fade_in` after its open, `m1_back_fade()` for MENU on its main menu.
  The window manager builds the open animation in its idle open, after the call.
- `m1_back()` instead of `navigator_back()` in `m1_on_back` and the pages' own Back handlers: it
  sets `close_anim_hint` on the top main window, then goes back; a Back that started no slide and
  left the window open clears the hint again. Songs over Cover Flow's artist page first closes that
  page under it (`window_close`, no animation), then slides out. Folders leaves its list as it is
  and clears the stock state in its destroy handler, after the slide (which paints the page).
- Both need a window of ours (`m1plus_` name) and no slide running (`WM_ANIMATOR` 0), so a second
  operation never takes the manager's one pending slot.
- Pages over the player drop down out of view instead (`M1_DROP`, `bottom_to_top`, which a close
  plays backwards): `m1_back_down()` from the VU, Tape and Vinyl close keys, `m1_close_down(win)`
  from Signal Path's back area (an idle display still closes at once). Now Playing is stock's:
  `m1_drop_hint(win)` from our click handler on its grabber, which runs before stock's
  `on_back_onclick` (navigator_back), sets the hint on any window and a 0 ms widget timer takes it
  away again on the next tick, closed or not.
- The Volume drawer drops from the top (`M1_PULL`, `top_to_bottom`): `m1_pull_in(win)` as it opens,
  `m1_close_up(win)` on its swipe up or a tap below it ([volume](volume.md)).
- The player pages rise from the bottom when they open (`m1_rise_in(win)`, the `M1_DROP` open hint
  on any window while no slide runs): stock's Now Playing from its init hook (stock calls
  `playing_page_init` right after `window_open_and_close`, `0x4d0460`, before the idle open), and
  Radio Now Playing after its `window_open`; Radio Now Playing's Back drops it (`m1_back_down`).
  Only the open hint is set, so no stock close of them animates. The More sheet's Display Mode rows
  (Cassette, Vinyl, VU Meter, Signal Path, Lyrics) give the page they opened the rise too
  (`pm_rise`, the top main window), before the sheet closes in the same turn, so the idle open
  finds the page on top of Now Playing; a VU page brought back to the front does not rise.

The push (`patch/pagepush.c`, no hook): `pp_boot` (from `home_boot`, not with the kill switch)
registers the window animator `m1_push` with stock's factory (`window_animator_factory_register`).
Its creator makes stock's `slide_left` (the same timing, the same page coming in, the same end) and
gives it a copy of slide_left's vtable whose `draw_prev` draws the page beneath as stock's overlap
draw does (its picture onto the lcd), `percent x w / PP_PAR_DIV` (3) to the left. The percent rises
0 .. 1 on an open and falls 1 .. 0 on a close, so the page beneath is in place whenever the page is
out of view. Our code runs only in slides whose hint names `m1_push`, our pages' own; the settings
windows keep stock's slide (their hint is in their assets), and so does a slide_left of another
vtable. Pinned: `PAGEPUSH_PINS` (the factory, the create, the vtable, the animator's fields).

Why it is safe: a hint set this way lives only on a window that is opening or that our Back is
closing. A stock pop loop starts from a tap, and the window manager drops input while a window
slides (`ignore_user_input`, set with the animator at `0x6957fc`..`0x69580c`), so no loop meets a
running slide, and the hint never stays on a window a loop pops later. An open hint does not make a
close animation (the close reads `close_anim_hint`, then the generic `anim_hint`).

## Theme at boot

A pinned clamp makes `config_init` read any non-zero `[SYSSET] THEME` as 0, so the `default` theme
always loads and the System page has no Theme row ([theme](theme.md) "theme1 is off"). No payload
code or kill switch is involved.
