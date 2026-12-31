# The Line Out pill, Line Out Level, the Line Out guard, the EQ mark, the sync icon and the sleep icon

**Sources:** `patch/lineout.c`, `patch/lineout.h`, `tools/statusbar.py`, `LINEOUT_PINS` in `tools/pod_pins.py`; hook 20 in [payload](payload.md).
**Behaviour.** While Line Out is on (stock's byte `0xa0a1c7`), the status bar shows an amber pill with a black "LO" in place of stock's white "LO" text, and the same in the
pull-down's own bar copy. Always on: no setting. Everything else is stock: the volume glyph beside it, the volume number in PO mode, the pull-down's Output tile, and the "Line Out sets max volume" confirm.

**Stock.** `show_sysbar_face` (`0x546748`, the status bar's 1 s timer) and `dropdown_showface` (`0x47624c`, the pull-down's `view_sysbar`, its own timer) each show `label_volume` (`widget_set_visible(s7, 1)`,
`0x546990` / `0x475ee8`), then fill a buffer with `strcpy("LO")` (`0x546b7c` / `0x4760d4`, when the byte is set) or `sprintf("%d", volume)`, and join at one call, `widget_set_text_utf8(label_volume, buffer)`
(`0x546b90` / `0x4760e8`). These are the only two "LO" sites.

**The hook.** Both `jalr` words become `jal lo_set_text` (`move a0, s7` stays in the delay slot, `a1` is the buffer). `lo_set_text` runs stock's function first, then finds the pill `pod_lo` among `label_volume`'s siblings
(`widget_lookup(parent, "pod_lo", 0)`, parent at `widget_t + 0x44`). If the text is exactly `LO` and `/mnt/mmc/m1plus-off` is absent, it hides the label and shows the pill (`visible` and `sensitive` both, as hidden widgets must be insensitive);
otherwise it shows the label and hides the pill. It runs in both timers right where stock sets the text and after stock's own show of the label in the same call, so there is no lag and no frame with both or neither (the UI thread paints between timer calls). With the kill
switch present, or no `pod_lo` in the bar (an asset from another build), stock's text stays. On the real bar (type `system_bar`, not the pull-down's copy) the same call runs `pal_bar_follow` and `m1_bar_scrim_tick` ([accent](accent.md#background)). Cost: one `access` and one lookup in a small group per tick per bar, a few hundred instructions; no allocation, state or thread. Not on the boot path (`tools/reach.py`:
the same page-init dispatcher as the battery hook). Each site is pinned with its neighbours and the Line Out byte test (`LINEOUT_PINS` in `tools/pod_pins.py`); a mismatch fails the build.

**The pill.** `pod_lo` is an `image` (30 px wide like `label_volume`, the 26 x 16 picture centred by `draw_type` center; hidden and insensitive in the file) right after `label_volume` in `view_bar_left`, added by `tools/statusbar.py` so the real bar and
`dropdown_dialog.bin` are identical (`test/pod/assets.py` compares them). The group's layouter skips an invisible child, so the pill takes the label's place at the same width and the digital-out glyph does not move. Image `pod_bar_lo` (`tools/status_art.py` `lo_pill`, committed PNG): a 14 px amber `#FFD60A` fully rounded pill (the other status glyphs' height) centred in the 26 x 16 canvas, black "LO" in Inter Bold with 9 px capitals, 8x supersampled. It is not the signal-path amber `#FF9F0A`; the accent never tints it
(not in `ACCENT_*` or the glyph prefixes) and Light Mode's flip leaves it (it has colour). `tools/preview/preview.py` writes `lineout.png` (bar off, bar on, the pull-down's bar on).

**Limits.** The pill is an asset swap, so the pull-down's bar shows it up to a second after Line Out changes, as stock's text did.

## Line Out Level

**Sources:** `patch/lineout.c` (`lo_level`, `lo_level_set`, `lo_trim_vol`, `lo_gain_on`), `patch/lineout.h`, `patch/btsync.c` `btsync_dispatch`, `LOLEVEL_PINS` in `tools/pod_pins.py`; hooks 47 and 53 in [payload](payload.md).

**Behaviour.** Settings > Playback > Output > **Line Out Level**, the row under the Line Out switch (dimmed and inert while Line Out is off), or a long press on the pull-down's Output tile (the same picker, [pulldown](pulldown.md)): **Full** (the default, stock's level), **−3 dB**, **−6 dB** or **−10 dB**. The choice is kept in
`/mnt/data/m1plus/playback-lineout-level` (`0` .. `3`, read once, never Shanling's `config.ini`), listed on Settings Files. It acts only while stock's Line Out byte is set and `mclGetOutputWay()` is 0 (the jacks):
headphones, Bluetooth and USB audio are untouched, and the volume keys stay locked as stock has them on Line Out. A missing, unreadable or invalid file reads as Full; with `/mnt/mmc/m1plus-off` present
stock's full level stands whatever the file says. Like the other audio choices it is not in Settings Backup ([settings](settings.md)).

**The levels.** Stock's Line Out sends DAC volume step 100 (`mclSetVol(100, 100)`); the codec driver turns a step into the ES9069Q volume register through its `volume_map` (0.5 dB a register step) and Line Out
forces Gain High, which adds no offset. The trims send steps 90, 84 and 76, registers 6, 12 and 20: exactly −3.0, −6.0 and −10.0 dB. The trim is the DAC's own digital volume, so below Full playback is
not bit-perfect; Signal Path says so (Processing names "Line Out −6 dB", Output reads "Fixed level, lowered in the DAC"). At Full the page is as before.

**Where it applies.** Every level change goes through stock's `set_devicevolume` (`0x4d75f0`, hook 47): boot (`config_init`), wake, a jack change, the pull-down's Line Out switch and our setter. Its Line Out
branch is `mclSetVol(100, 100)` then a tail call of `notifyVolume`. `btsync_dispatch` calls `lo_volume_call` first: it ends a running rise whatever the call, and with Line Out on the jacks (the kill switch
absent) sends the trim step itself (so stock's 100 is never sent) or starts the rise; at Full with no rise, and on every other output, the call is stock's. The only other `mclSetVol` caller (`0x5d7048`,
the play-start helper) runs only for model 8; the M1 Plus is model 15. The DAC driver keeps the step across power-up (`dac_pwr` re-applies it) and a gain change only re-applies it. Stock writes the
Line Out byte only in `config_init` and the Output tile, both on the UI thread, where the rise's timer runs too.

**The rise.** Line Out turned on in the Output tile, or its level raised while it plays (Full included), climbs to its step over `LO_RAMP_MS` (300) on one main-loop timer: every `LO_RAMP_TICK_MS` (30)
one `mclSetVol` where the step moved, at most 11 (each a synchronous ioctl to the codec driver, `0xc0044d00`; no queue). A level lowered is sent at once. Each tick first checks that Line Out still
applies with the same step (the byte, `mclGetOutputWay() == 0`, the kill switch) and otherwise ends without writing; any `set_devicevolume` (leaving Line Out, a jack change, wake, Bluetooth, USB) ends the
rise before it does anything else, so no step is written after it. A tick that finds the clock past the rise (standby, a busy main loop) or a refused timer sends the step at once; the last write is the
step itself (Full: 100, bit-perfect again). A restore call with Line Out already on (a jack change seen by stock) sends the step at once; boot and wake never find it on: the guard turns it off first.

**No louder moment.** Turning Line Out on runs `mclSetGainMode(1, 0)` (Gain High) before the byte is set and `set_devicevolume` is called. Hook 53 (`0x474fb0`, `lo_gain_on`) first sends where the rise
starts, the volume as it was but at most the level's step, at the old gain, so the gain change lands on it; the `set_devicevolume` that follows rises from there (`lor.arm`). With the volume at or above
the step there is no rise: the step at once. Stock skips that call when `headset_output` is 2, so hook 53 arms only on the jacks. At boot `config_init` sets the gain while the DAC still holds the step
saved before power-off.

**Cost.** Three loads in hook 47 on every volume call while Line Out is off and no rise runs; with Line Out on, one `access` of the kill switch (and one per tick of a rise). The file is read once. No
thread, no allocation; one main-loop timer for 300 ms after a switch or a raise.

**Limits.** Each trim and the unchanged headphone, Bluetooth and USB levels are confirmed in the emulator against stock's code; the rise's feel, the analogue level at the jack and the absence of a click are for the player to confirm.

## Line Out guard

**Sources:** `patch/loguard.c`, `patch/loguard.h`, `patch/btsync.c` `btsync_dispatch` (first line), `LOGUARD_PINS` in `tools/pod_pins.py`; hooks 47, 56 and 57 in [payload](payload.md); `test/pod/loguard.py`, `tools/preview/preview_lowarn.py`.

**Behaviour.** While Line Out is on (or its warning is owed), each of these turns it off before anything can play at Line Out's level: a plug going in or out of either jack (3.5 mm `PB09`, 4.4 mm `PB08`),
powering on, and waking from sleep. The order: the sound muted (a jack change with the jacks the output), playback paused (when it was playing, with stock's three notices, as stock's own unplug
pauses), Line Out off as the Output tile turns it off (stock's stored gain mode back, the byte cleared, `[SYSSET] OUTPUTWAY` 0), the volume at most `LG_SAFE_VOL` (20, saved as `[PLAYSET] VOLUME` when lowered),
stock's `set_devicevolume`, then stock's own jack check (it switches the output at the headphone level) and the sound back on. With Bluetooth or USB audio the output the stream is not muted or paused; Line
Out still goes off. Nothing brings Line Out back but its warning's hold, the Output tile or the Settings switch: the play key, a headset's or Bluetooth control, DLNA, AirPlay and Resume all play at the headphone level.

**The warning.** Then a full-screen red page (`m1plus_lowarn_page`, no navbar; one view painted in code) opens over whatever is in front, the screen lit first if it was dark: "Very loud", "Can damage your
hearing" in a dark band, "Never use with earphones. Is an amplifier connected?", a white **Use Headphones** button and a round **Line Out** button with a 72-dot ring. Use Headphones closes it (Line Out
stays off). Holding the round button `LG_HOLD_MS` (3 s) fills the ring and turns Line Out on as the tile does (hook 53's body, the byte, the saved OUTPUTWAY, `set_devicevolume`: the chosen level, its rise),
paused: music playing when the hold ends (Play or Resume while the page was up) is paused first, as the trip pauses (`lg_pause_playing`). Letting go early, sliding more than `LG_HOLD_HIT` from its centre, a pointer abort or the plug coming out cancels. With both jacks empty the button is dark, the caption says "Plug in the
amplifier first" and a hold does nothing (the pins are read every 300 ms while the page is up). Back or Home closes it as Use Headphones does. Play works at the headphone level while it is up.
The page opens through `pd_open_page` (rooted) at the next idle pass, at most every 500 ms while a dialog is in front, and is raised again for `LG_RAISE_MS` (10 s) if something covers it; after that the
warning stays owed until the next boot. At boot it waits `LG_SHOW_DELAY_MS` (1.5 s) after the first idle pass.

**Owed across a power cut.** `/mnt/data/m1plus/playback-lineout-guard` holds `1` from the trip until the page is answered or closed (then `0`); listed on Settings Files. At boot, hook 47's call from
`config_init` (return address `0x4e6f54`) with the byte set from `config.ini` trips the guard there, so `config_init`'s own call already sends the headphone volume and its second `mclSetGainMode(1)` (it
reads the byte again right after) is skipped; with the byte clear and the file at `1` the warning opens again. A player updated with Line Out on gets the warning at its first boot.

**Seeing a plug.** Stock's `check_headset_status` (the idle pass) reads `PB08` and switches to 4.4 mm on a change; only while 4.4 mm is empty does it read `PB09`, so stock never notices the 3.5 mm jack while
4.4 mm is in. Hook 56 reads both pins itself while the byte is set and compares them with the last pass (the first pass with the byte set compares with stock's remembered readings, `0xa0a124` and `0xa0a128`,
so a plug changed just before Line Out went on is seen). After a trip the byte is clear, so a bouncing contact meets headphones as stock handles them. Pin values other than the last ones trip, read errors included.
Wake: hook 57 runs right after `toolsIntoStandby` returns, before `into_standby` lights the screen and restarts the player; a plug changed while asleep is then stock's first check, already at headphone level.

**Settings.** Settings > Playback > Playback Settings > Output starts with a **Line Out** switch (in step with the tile: the byte), **Line Out Level** under it and the note "Applies to both jacks. Unplug
headphones first.". Turning the switch on asks the tile's own question (`msg_lowarn`, kind 1, through `pod_confirm_dialog`) and nothing more; off is the tile's off, the volume kept. Volume & Sound's Gain row
reads "Off (Line Out)" and is dimmed while Line Out is on.

**Kill switch.** With `/mnt/mmc/m1plus-off` present nothing of the guard runs (stock's Line Out, no warning).

**Cost.** Hook 56 with Line Out off: one byte load and stock's call. With it on: one `access`, two pin reads (sysfs, as stock's own) per idle pass. Hook 57: one byte load after wake. No thread, no
allocation; the page's two widget timers live with its view.

**Limits.** Confirmed in the emulator only (stock's own `check_headset_status`, `set_hs_po_output` and `set_hs_bal_output` run there). The idle pass is the earliest stock sees a plug, so a very short
moment at Line Out's level is possible if music is playing when a plug goes in, before that pass. The player cannot tell an amplifier from earphones: both are a plug in the jack.

## EQ mark

**Behaviour.** While the Equalizer switch is on (stock's `equalizer_flag`, the byte the [Equalizer page](peq.md) and the per-output EQ keep), the status bar shows a white "EQ" after the volume number (or the Line Out pill), and the
pull-down's bar copy shows it too. It follows the switch, not the sound: DSD plays without the EQ and the mark stays. No setting. Stock's M1 Plus bar has no EQ widget.

**Implementation.** No new hook: `lo_set_text` calls `lo_eq` after `peqout_sync` (which can turn the switch for a new output). It looks up `pod_eq` among `label_volume`'s siblings and sets it visible and sensitive together when the byte is
set, the kill switch is absent and stock's digital-out glyph `img_digital` is hidden; only on a change. A bar without `pod_eq` is left as it is. Cost per tick per bar: one or two lookups in the small group. Stock hides `img_digital` later in the same tick, so on the timer path the mark follows it one tick late; the pull-down's init calls `lo_bar_refresh` after stock's init, so its bar copy shows the mark in the first frame (not with the kill switch).
The widget is added by `tools/statusbar.py` `apply` to both copies: a `label` with the text `EQ` in `label_volume`'s white at 16 px, the volume number's size (19 px wide, the text's width), hidden and insensitive, right after `pod_lo` in `view_bar_left`.

**Placement.** Left group: play state, volume glyph, volume number, the mark end at x 100, clear of the 12 h clock's ink at 116 (`test/pod/lineout.py`). With the digital-out glyph as well the group would end at 126, over the clock,
so the mark gives way to the glyph. Stock sets the glyph later in the same tick, so the mark follows it one tick late.

`tools/preview/preview.py` writes `eqmark.png` (off, on, on with Line Out, the pull-down's bar).

**Limits.** The mark is the default white: the Accent does not tint it.

## Sync icon

**Behaviour.** While the shared cover worker runs a set with work left (a cover build, Rebuild Covers or a track-duration pass, whichever page owns it: Home, Albums, Songs, Cover Flow, an album page), the status bar shows a static white sync glyph
(two arrows round a circle, `tools/status_art.py` `sync`, 14 px tall, at the right of a 16 x 18 canvas), and the pull-down's bar copy shows it too. It is the same glyph colour as the other white status icons (not Accent-tinted; Light Mode flips it with them). Hidden otherwise, and while the bar has no room for it beside the other marks ("Room" under the Sleep Timer icon). No setting.

**Implementation.** No new hook: `lo_set_text` (hook 20, both bars' 1 s timers) first looks up `pod_sync` in the bar (`widget_lookup(bar, "pod_sync", 1)`, the bar is `label_volume`'s parent's parent, `LO_W_PARENT` twice) and sets it visible and sensitive together when
`cc_build_active()` (`patch/covercache.c`: `running`, not `cancelled`, `done < total`, a cache or duration set rather than the Pod cover pane's key-0 file job; volatile reads, no lock, no file) is true and the kill switch is absent, hidden and insensitive otherwise.
It sets only on a change (`widget_get_visible` differs), so a steady state costs no relayout. A bar without `pod_sync` (an older asset) is left as it is. Cost per tick per bar: one extra lookup and a handful of loads. Not on the boot path.
The widget is added by `tools/statusbar.py` `apply` to both copies (`test/pod/assets.py` compares them): an `image` (`pod_bar_sync`, 16 px wide, `draw_type center`, hidden and insensitive) in `view_bar_right` right after `img_btclass`. Image `pod_bar_sync` (`tools/mod_icons.py` `SYNC_BAR`, committed PNG).

**Placement.** Right group, between the Bluetooth glyph and Wi-Fi (the layouter skips it while hidden, so nothing moves otherwise). Left of the Bluetooth glyph itself is not possible: the stock `img_btclass` box is 47 px wide with its glyph at the right
end (ink x 35..47), so the slot left of the box lies over the clock text. Shown, the icon moves Bluetooth's glyph 22 px left: with Bluetooth and Wi-Fi lit the ink starts clear of the 12 h and 24 h clock (`test/pod/lineout.py`).

**Priority.** The worker runs at nice 10, see [cover cache](covercache.md).

## Sleep Timer icon

**Behaviour.** While a [Sleep Timer](sleeptimer.md) is running (stock's `sleepflag` non-zero and `sleep_time > 0`, whether set on our Sleep Timer page or stock's Power page), the status bar shows a static white solid crescent (`tools/status_art.py` `moon`, 14 px tall, at the right of a 17 x 16 canvas), and the pull-down's bar copy shows it too. Neutral white like the other status glyphs (not Accent-tinted; Light Mode flips it with them). Hidden otherwise and with `/mnt/mmc/m1plus-off`. No setting.

**Implementation.** No new hook: `lo_set_text` (hook 20, both bars' 1 s timers) calls `lo_sleep`, which looks up `pod_sleep` in the bar (`widget_lookup(bar, "pod_sleep", 1)`) and sets it visible and sensitive together only on a change (`widget_get_visible` differs), so a steady state costs no relayout. `lo_bar_refresh` also calls `lo_sleep` at the pull-down's init so its bar copy shows the moon on the first frame (not with the kill switch). A bar without `pod_sleep` (an older asset) is left as it is.
The widget is added by `tools/statusbar.py` `apply` to both bar copies (`test/pod/assets.py` compares them): an `image` (`pod_bar_sleep`, 17 px wide, `draw_type center`, hidden and insensitive) in `view_bar_right` right after `pod_sync`. Image `pod_bar_sleep` (`tools/mod_icons.py` `SLEEP_BAR`, committed PNG).

**Placement.** Right group, beside `pod_sync`, between the Bluetooth glyph and Wi-Fi (the layouter skips it while hidden, so nothing moves otherwise). Not left of Bluetooth: stock's 47 px `img_btclass` box also holds the codec badges (`bar_ldac`, `bar_aac`, `bar_sbc`, ink up to 38 px), so the slot left of it lies over the clock.

**Room.** The clock is centred on the bar, so the right group has limited room, and five marks yield in rank order (`lo_fits`): each shows only if the group's visible ink, the mark included, spans at most the room beside the marks ranked above it. Bluetooth and Wi-Fi never yield; then SyncLink (beside those two), the Screenshot camera (beside SyncLink too), the sync icon (beside the camera too), the moon (beside the sync icon too), the Battery Saver leaf (beside all of them, [battery](battery.md#the-status-bar-leaf)), so the leaf yields first. The room is `BAR_ROOM_12H` (77 px: the group's right end at x 277 less the widest 12 h clock ink end at x 197 and 3 px) or, with stock's 24-Hour Time byte (`TIME_24H`) set, `BAR_ROOM_24H` (92 px, ink end x 182). Each visible peer counts its box and a 3 px gap (`SLEEP_GAP`, `tools/statusbar.py` `RGAP`); the Bluetooth box counts only its image's ink (`widget_get_prop_str(bt, "image")`: glyph 10, AAC 31, SBC 28, aptX 32, LDAC 38, aptX HD 44 px; an unknown image its whole box). SyncLink is stock's: hook 40 (`lo_link_show`, both face ticks' `widget_set_visible(img_synclink, 1)`, which come after the Bluetooth image is set) hides it only when Bluetooth, Wi-Fi and SyncLink would reach the clock, which is aptX HD + Wi-Fi + SyncLink under a 12 h clock (82 px); Wi-Fi's state there is the previous tick's. The camera is shown by `patch/shot.c` (`lo_shot_fits` at the countdown's start) and hidden by the bar tick (`lo_shot`) if the room goes; the sync icon and the moon are set each tick. So with the AAC tag and Wi-Fi the moon shows, and with the camera too it stays hidden; with aptX HD and Wi-Fi the camera hides under a 12 h clock. The Battery Percentage takes no room: its number is in the battery ([battery](battery.md)). Stock sets the Bluetooth image and SyncLink on the same tick, after hook 20, so our marks follow a change there one tick late.

`tools/preview/preview.py` writes `sleepbar.png` (off, on, on with EQ and Line Out, the pull-down's bar).

