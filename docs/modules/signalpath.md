# Signal Path

**Sources:** `patch/signalpath.c`, `tools/pod_ui.py` (`build_signalpath_page`), `tools/pod_pages.py`
(`SIGNAL_PAGE`), `patch/playmore.c`, `patch/bigcover.c`, `tools/preview/preview_signalpath.py`.

A read-only page over Now Playing that traces the playing track from its source to the output and
says whether the samples reach the output untouched. It opens from the Display Mode page of Now
Playing's More sheet (`pod_signal`, the last row) and as an Idle Display choice (`5\n`,
[bigcover](bigcover.md)).

## Look

320 x 480, fullscreen. Every surface is a neutral (the page black, the card `#1C1C1E`, the discs
`#2C2C2E`), so the Background setting washes it like any other page, and the glyphs take the accent
like every card glyph ([accent](accent.md)). The verdict colours only ring the discs and colour the
verdict text, so an accent and a verdict colour never fill the same shape:

- The back glyph and the title, then the cover (48 px, radius 8, `mb_art`), title and artist.
- The **verdict card**: a 42 px disc with a 2 px ring and a glyph, the verdict in its colour and a reason line.
  - **Bit-Perfect** (green `#30D158`, check): "Untouched from file to DAC" (or "to USB DAC").
  - **Not Bit-Perfect** (amber `#FF9F0A`, sliders): "Changed by EQ, Crossfeed" or "Re-encoded by Bluetooth".
  - **Checking** / **Waiting** (white, info, no ring): a new track before the player reports it, or nothing playing.
- Four **stages** on a rail, each a 36 px disc with a glyph and a ring (green: untouched, amber:
  changes the samples, none: unknown), the stage name, a value and a detail line:
  - **Source**: Local file (microSD card, or Downloaded from Navidrome under `SBA_MUSIC_DIR`),
    Navidrome or Network stream (Streamed over Wi-Fi).
  - **Decode**: `FLAC · 24-bit · 96 kHz` and Lossless, `MP3 · 44.1 kHz` and `Lossy · 320 kbps`,
    `DSD64 · 2.8 MHz` and `1-bit · DSF`.
  - **Processing**: None (Samples pass untouched) or the list of settings that change the samples.
  - **Output**: Headphones (Volume set in the DAC, the gain), Line Out, USB Audio (fixed or
    variable volume) or Bluetooth (Re-encoded for the wireless link).
- An accent pulse travels down the rail while playing: three legs of `SP_SEG_TICKS` 50 ms ticks, one
  stage to the next, eased (smoothstep) so it slows into each disc; the play state sits at the foot.
- A new verdict (Checking to Bit-Perfect, say) fades in: the ring, glyph, verdict and reason take
  `m1_card_in`; the first one the page shows does not.
- Every text is a translation key (`TR`, [i18n](i18n.md)); brand and format names (Navidrome,
  Bluetooth, EQ, FLAC, kHz) stay as they are, and "Changed by %s" takes the list with `wk_subst`.

## The verdict

`sp_changes` lists what changes the samples: EQ (`EQ_FLAG`), Mono and Crossfeed
([stereo](stereo.md)), ReplayGain (`ps_replaygain`), Crossfade ([crossfade](crossfade.md)), DSD to
PCM (a DSD track with DSD Output D2P on the jacks, `ps_dsd`), USB variable volume (`ps_usbvol`
with the USB output) and a Line Out Level below Full (`lo_trim_vol`, named with its level, e.g.
"Line Out −6 dB"; the Output stage then reads "Fixed level, lowered in the DAC", [lineout](lineout.md#line-out-level)). Bluetooth output also turns the verdict. Any one of them gives Not Bit-Perfect.
The PCM-only settings count for every format, so the page never claims Bit-Perfect while one is on,
even where the player skips it (EQ on a DSD track, Flat EQ with Auto preamp).

The format comes from the player's own report (`mclGetInfo`, the extension first), trusted 600 ms
after a track change and once the position is above zero. The output is `mclGetOutputWay` (0 the
jacks, with `peqout_current` telling Line Out apart; 1 Bluetooth; 2 USB).

## Lifecycle

- `signalpath_open` / `signalpath_open_idle` need Now Playing (`np_window`) and every widget; a
  missing widget, a refused timer or no Now Playing closes what was opened and returns -1, so the
  caller stays (the More sheet) or falls back to stock's cover page (Idle Display).
- A 50 ms timer moves the pulse and refreshes everything once a second. It closes the page when Now
  Playing is gone.
- With LED VU on, the page borrows the VU lamp's level tap (`vu_lamp_open` / `vu_lamp_tick` /
  `vu_lamp_close`, [vu](vu.md)). When the screen goes dark with the page in front
  (`signalpath_on_dark`, from `bp_light_off`) and Follow Screen is off (`tl_vu_dark`), the lamp keeps running at the VU page's
  dark pace (`tl_vu_fast`: 50 ms for a flashing style or a reminder, else `VU_LED_DARK_MS`) with nothing drawn; waking while covered, going to the background or closing releases it.
- Taps: the top 52 px closes the page; a page the idle timer opened closes on any tap.
- Nothing here writes a setting or touches the audio path.
