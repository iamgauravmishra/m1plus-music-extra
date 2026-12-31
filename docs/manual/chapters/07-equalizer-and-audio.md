# Equalizer & Audio

Shape the sound with a 10-band graphic EQ, full parametric presets, built-in [AutoEq](https://autoeq.app) downloads and independent EQ profiles remembered per output.

## Equalizer overview

Open **Settings → Playback → Equalizer** (or use the Equalizer shortcut in Control Center or on the Volume page).

- **Per-output memory:** **Headphones**, **Line Out** and **USB DAC** each remember their own EQ state (on/off and chosen preset) and switch automatically when you plug or unplug outputs. The grey subtitle under the switch names the output currently being configured.
- **Bit-perfect bypass:** When the EQ switch is off, audio passes untouched. When on, **EQ** appears next to the volume in the status bar. EQ works at every PCM sample rate on every output; DSD plays without EQ.

<!-- shots: eq-page, eq-10band, eq-autoeq:AutoEq Preset Download | From left: Equalizer hub with per-output profile, 10-Band EQ editor, and downloading a headphone curve from AutoEq. -->

## 10-Band EQ

1. Connect the output you want to tune and open **Settings → Playback → Equalizer**.
2. Turn the EQ switch on, open **Presets** and select **10-Band EQ**, then go back and open **Edit 10-Band EQ** (or tap the curve).
3. Drag vertically anywhere inside a band's column to adjust it from **−12 dB to +12 dB** in 0.5 dB steps; the response curve and audio update live.

- **Curve:** Choose **Flat**, a genre curve or **Custom** (adjusting any slider on a genre curve copies it into Custom).
- **Preamp:** Leave on **Auto** (automatically attenuates by the largest boost to prevent clipping) or set a fixed cut.
- **Reset:** Returns all bands to Flat.
- **Save as Preset:** Saves your current 10-band curve as a preset file in `EQ/` on the card.
- **Distortion warning:** With a fixed preamp that cuts less than your boosts need, the line under the graph says **Boosts can distort**; tap it to set a safe cut (a preset's page shows it under its bands).
- **Compare:** Press and hold the graph to hear the music flat at the same level; let go to hear your EQ again. It also works on the graph of a preset page while that preset plays.

## Parametric presets and AutoEq

M1+ Music supports full parametric EQ (PEQ) presets in [Equalizer APO](https://sourceforge.net/projects/equalizerapo/) / AutoEq format.

### Download headphone corrections from AutoEq

1. Connect to Wi-Fi and open **Settings → Playback → Equalizer → Presets → All Presets → Get from AutoEq**.
2. Search the AutoEq database by headphone or IEM model name.
3. Tap a result to save its correction to the card, then tap it again to activate it.

### Inspect, edit and import presets

Your saved presets appear under **AutoEq** and **On Card**:

- Open any preset to view its frequency-response curve and individual filter bands.
- Tap a band to edit its **type** (peak or shelf), **frequency**, **gain** or **Q** using the on-screen number keypad.
- Leaving with unsaved edits prompts you to **Save**, **Save As New…** or **Don't Save**. Choose **Delete Preset** to remove the file.
- **Import your own files:** Copy Equalizer APO `.txt` files into the `EQ/` folder on the microSD card (up to **64 files** of up to **64 bands** each, supporting `Preamp`, `Channel` and `Filter` lines with peak and shelf filters).

## Sound and output settings

Open **Settings → Playback → Playback Settings** for **Volume & Sound** and **Output** controls:

| Setting | What it does |
|---|---|
| **Gain** | Switch **Low** or **High** gain (unavailable on Line Out: the row reads **Off (Line Out)**). |
| **Line Out** | The first row of **Output**: turns Line Out on or off, in step with the pull-down's Output tile and with the same volume question. See [Line Out and its protection](07-equalizer-and-audio.md#line-out-and-its-protection). |
| **Line Out Level** | Under **Line Out** on the **Output** page (dimmed while Line Out is off), or hold the Output tile. Choose **Full**, **−3 dB**, **−6 dB** or **−10 dB** to lower the fixed Line Out level, for an amplifier that distorts at full level (handy if you keep High gain on the amp). It applies every time Line Out is on; headphones, Bluetooth and USB are not affected. Below **Full** playback is not bit-perfect. |
| **Max Volume** | Cap volume from 0 to 100. Hardware keys stop at this limit, and a higher current volume is lowered immediately. |
| **Default Volume** | Set the startup volume, or turn on **Volume Memory** to restore your last level instead. |
| **ReplayGain** | Apply loudness normalization by **Off**, **Track** or **Album**. |
| **Channel Balance** | Shift left/right stereo balance (not applied to Line Out or USB audio). |
| **Mono Audio** | Mix both stereo channels equally on every output, even with EQ off. |
| **Crossfeed** | Choose **Off**, **Low**, **Medium** or **High** to blend a subtle amount of each channel into the opposite ear for a natural speaker-like stage (for headphones and Bluetooth; not applied to Line Out, USB DAC or DSD). |
| **Digital Filter** | Choose the DAC's reconstruction filter. |
| **DSD Output Mode** | Choose **D2P**, **DoP** or **Native**. On a USB DAC, changing this restarts the track at the current position. |
| **USB Mode & USB Volume** | Configure USB DAC/storage mode and choose **Fixed** or **Variable** USB volume. |
| **Digital Output** | Configure S/PDIF / coaxial digital output options. |

## Line Out and its protection

**Line Out** sends a fixed, full-strength signal to both jacks for an external amplifier. It is far too loud for earphones or headphones, so the player guards it.

<!-- shots: lineout-output:Output page, lineout-warning:Very loud warning | Line Out and Line Out Level on the Output page, and the warning that opens when a plug changes. -->

- **Turn it on:** **Settings → Playback → Playback Settings → Output → Line Out**, or the **Output** tile in the pull-down. Both ask the same volume question first, and an amber **LO** shows in the status bar while it is on.
- **What turns it off:** while Line Out is on, plugging anything into or out of either jack (3.5 mm or 4.4 mm), turning the player on, or waking it from sleep turns Line Out off at once. The music pauses and the volume is set to at most 20 at headphone level.
- **The warning:** a full-screen red **Very loud** page then asks what is connected.
  - Tap **Use Headphones** to keep Line Out off.
  - For an amplifier, hold the round **Line Out** button for **3 seconds** until its ring fills. Letting go early or sliding off cancels. With both jacks empty it does nothing and says **Plug in the amplifier first**.
- If the power is cut before you answer, the warning comes back at the next start.

> **Note:** The player can't tell an amplifier from earphones: both are just a plug in the jack. Check what is plugged in before you hold the button. If music is already playing at Line Out level when a plug goes in, a very short loud moment is still possible, so pause first or turn Line Out off before plugging in earphones. This protection has been tested in the emulator, not yet on a player.
