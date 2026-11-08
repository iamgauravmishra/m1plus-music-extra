# Sample Rate RGB

Extras > Settings > System > **Sample Rate RGB** opens a settings page with a master
switch, a Volume Warning switch, Playback Effect and Colour Theme pickers. The master
switch defaults on and disables all effects and reminders together. Effect, theme and
warning choices are stored atomically as an effect code (`0`–`9`, `A`–`E`), theme
digit, warning digit and a newline in
`/mnt/data/m1plus/rgb-options`. Invalid or missing options default to Breathing,
Original Mixed and an enabled volume warning. Turning the master off restores stock colours.

Effects are Stable, Breathing (four-second cycle), Candle / Fire (irregular warm palette),
Color Wave (twelve-second spectrum cycle), Strobe (150 ms on/off), and Flash / Pulse
(400 ms on in a 1200 ms cycle). Stable, Breathing, Strobe and Flash / Pulse use the
sample-rate theme. The picker groups those four under **Sample-rate colours** and
Candle / Fire and Color Wave under **Independent colours**, preserving saved effect IDs.
Candle and Color Wave temporarily override its colours. Peak
brightness follows volume. A single 50 ms timer renders only changed RGB levels through
bounded open/write/close operations on the stock LED attribute. It never launches a shell.
The timer stops after playback ends, disable, kill switch, expired pause fade, or a
three-second watchdog without a stock status refresh. Stable mode stops its timer when
there is no transient alert or fade.

The effect picker also offers these animations using the same timer and alert priorities.

| Group | Effect | Timing |
|---|---|---|
| Sample-rate colours | Heartbeat | Two shaped brightness pulses per 1.6 seconds |
| Sample-rate colours | Lighthouse Sweep | Six-second buildup, peak and long fade |
| Independent colours | Harmonic Interference | Seven-second hue sine and three-second brightness sine, repeating together at 21 seconds |
| Independent colours | Golden Ratio Walk | Golden-angle hue targets with eight-second smooth transitions |
| Independent colours | Mosaic Shift | Five-second palette hold, one-second transition |
| Independent colours | Forest Canopy | Green/olive with slow warm sunlight and brightness cycles |
| Independent colours | Space Nebula | Five cosmic palette transitions, one minute per transition |
| Independent colours | Ember Cool-Down | Ninety-second cooling cycle, with a soft two-second restart |
| Independent colours | Focus Fade | Twenty-five minutes from cool white to amber, then holds amber |

The animation clock pauses for normal playback pause and transient alerts. Stop resets
it; selecting an effect explicitly also restarts its clock. USB DAC host silence is
still treated as active while the driver reports a rate. The effects use bounded
integer interpolation and small fixed tables. Physical colour steps remain limited
by the lamp's 17 levels per channel. New effect codes extend existing saved IDs,
so the original six selections continue to load.

Themes are Original Mixed, Ember to Gold, Arctic, Aurora, Pastel, Cyberpunk,
Deep Canopy, Sunset Horizon, Deep Space and Monochrome Ice. The last five come from
`assets/sample_rate_color_profiles.csv`. Each channel is used exactly as supplied,
without normalizing the total. Several new mixes exceed a combined 100% and can
appear brighter at the same volume, while each channel stays within the volume-scaled
hardware limit. Their fixed RGB
ratio tables live in `tl_palettes` in `patch/tracklamp.c`. DSD512 is the final named
DSD row. The table below is Original Mixed.

While a track is playing, RGB channels mix according to its format:

| Format | Red | Green | Blue |
|---|---:|---:|---:|
| PCM through 44.1 kHz | 65% | 10% | 25% |
| PCM through 48 kHz | 50% | 10% | 40% |
| PCM through 88.2 kHz | 30% | 10% | 60% |
| PCM through 96 kHz | 10% | 20% | 70% |
| PCM through 176.4 kHz; DSD64 | 10% | 35% | 55% |
| PCM through 192 kHz | 10% | 50% | 40% |
| PCM through 352.8 kHz; DSD128 | 10% | 65% | 25% |
| PCM through 384 kHz | 15% | 75% | 10% |
| PCM above 384 kHz and below 1411.2 kHz; DSD256 | 10% | 80% | 10% |
| PCM at 1411.2 kHz and above; DSD512 and above | 0% | 100% | 0% |

PCM rules depend on sample rate alone, including lossy sources. Each row applies above
the previous threshold. Native DSD rates are divided by 16 to select the corresponding
DoP-carrier colour. Rates below 44.1 kHz use the first row.
USB DAC input reads `/sys/class/uac2/uac2_samprate` while stock's USB link state is 2
and USB mode is 1. Known native DSD rates are normalized
there too. Missing or zero USB rates restore the stock lamp. PCM/DoP carrier rates
otherwise use the same lookup. Hardware validation of this USB input path is pending.
Volume scales the mixed output without changing its target channel ratios: zero turns the lamp
off, each five volume steps add one intensity level, and level 17 is reached at volume 85.
The stock lamp state has 17 levels per channel, so ratios are rounded to those levels,
especially when dim. The configured maximum-volume setting does not change the 0–85 scale.

The status callback reads Shanling's volume value but never writes it. Brightness updates on the stock playback-status refresh.

With Sample Rate RGB enabled, a volume crossing from 75 or below to above 75
temporarily overrides the lamp with three full-intensity yellow flashes,
150 ms on / 150 ms off, taking priority over the battery reminder. Playback colours
resume afterward. Returning to 75 or below cancels the sequence and
rearms the reminder. The first refresh establishes the baseline, so starting
already above 75 does not trigger it. The reminder covers normal playback,
USB output and USB DAC input using the player's volume value. It cannot track
volume changes made solely on an external DAC or computer. Physical flash timing
and visibility require device testing. Level 75 is a user-selected reminder
threshold, not a measurement of headphone sound pressure.

Battery capacity comes from the gauge's capacity attribute. A crossing through 20%,
10% or 5% gives two amber flashes (200 ms on/off). Each threshold rearms only after
capacity rises three points above it. The initial reading establishes a baseline.
Charging and full states suppress the reminder. No individual battery setting is added.

Normal playback and USB audio output fade to 20% brightness over 500 ms when paused,
hold dim for two seconds, then turn off and stop the timer. USB DAC input has no pause
fade because host pause is not reliably exposed. A paused DAC host may leave a reported
rate and an active effect. Download, sync, connection-loss and USB-entry alerts are excluded.

The switch is stored atomically in `/mnt/data/m1plus/rgb-indicator`: `0` is off and any other valid or legacy value is on. Missing or invalid settings default to on. A saved `2` from an older Visualizer build is treated as on and now selects Sample Rate RGB; there is no Visualizer mode or worker.

`tracklamp.c` replaces the existing `mclGetPlayStatus` call at `0x4ce968` in
`on_wm_idle_status`, calling stock once and returning its result unchanged. Normal
playback reads the queue record and MCL's metadata snapshot for sample rate and DSD
identification. USB DAC input uses a bounded rate-attribute read. The controller writes
the same packed RGB values as `config_atmosphere_light` directly to
`/sys/class/led_ktd2026/led_config_rgb` and updates the transient state in stock's
red/blue/green byte order. Failed writes leave the previous state for retry.

The feature reads no PCM samples and changes no decoder, DAC, volume or playback
controls. Hardware testing must verify effect timing, driver responsiveness, screen-off
behaviour, USB rate reporting and standby transitions. Tests in `test/pod/tracklamp.py`
cover rate classification, settings, effects, thresholds, alert timing and pause fading.
