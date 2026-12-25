# Display

**Sources:** `patch/display.c`, `patch/tracklamp.c`, `patch/tracklamp.h`, `tools/pod_pages.py`
(`DISPLAY_PAGE`), `LOCKSCREEN_PINS`.Part of [settings](settings.md).

Settings > Display (`m1plus_display`) replaces stock's Display list and its four pages with one
cards page: the brightness slider; **Screen Timeout** and **Lock Screen** (a link to
[lockscreen](lockscreen.md)); **Screen Rotation**; and **LED Light**. No row opens a stock page.
Every state is stock's own and nothing of ours is saved, except the Dynamic LED setting. The
persisted values are in [persisted choices](persisted.md). Stock's pages stay under All
System Settings and show the same state.

Each row repeats what stock's page handlers do, in the same order (value stored, then saved, then
the dependent call). `test/pod/display.py` runs stock's handlers in the emulator on the same state
and compares the stored value and the calls with ours.

## Brightness

A card with the pull-down's control (the pull-down's own card is laid out by the same code, `pod_ui.bright_control`; [pulldown](pulldown.md)): the small sun, a 200 x 50 slider (the pull-down's track and
fill, so the fill takes the accent, under our own white capsule thumb `pod_sl_thumb`) and the large
sun. The slider is named `slider_brightness` (range 0 .. 100) and a hidden `label_brightness` sits
beside it, because the code behind it is stock's: `disp_opened` calls stock's refresh and binds
stock's two handlers (value changing, value changed) to the slider. The payload repeats none of it.
The refresh runs again each time the page returns to the front, so the slider follows the
pull-down's.

## LED Light and Follow Screen

**LED Light** offers Off, Red, Green, Blue, Follow Accent, Follow Cover and Dynamic (the picker `m1plus_ledlight`).
Each choice has a 20 px swatch where a row's glyph goes (`mod_icons.LED_SWATCHES`, centred on x 34; the
label and hairline start at x 58): Off a grey ring, the three colours, Follow Accent a disc the accent tints
(`pod_ic_ledacc`, white under Neutral), Follow Cover a small cover picture, Dynamic a hue wheel.
Off, Green and Blue are stock's lamp mode `[SYSSET] ATMOSPHERELEDMODE`: 0 off, 1 green, 2 blue. Stock
labels mode 1 orange, but the lamp is green, so the picker says Green. Those rows call what stock's
handlers call: store the mode, `write_int_config`, `reset_atmosphereled_rgb`. Blue from off is one
step here (stock: the switch, then the colour). Red, Follow Accent and Follow Cover are ours (`led-custom`:
`1` Red, `2` Follow Accent, `3` Follow Cover), drawn by the Sample Rate timer (below) with stock's mode at 0.

**Follow Accent** shows the saved accent ([accent](accent.md)) in the lamp's own colour for it, set by
eye on the device (`tl_accent_led`, each channel 0 .. 100), not computed from the screen colour: this
lamp's blue is its strongest channel and equal red and green already look yellow. Neutral is white
(17, 17, 9) of 18 levels, Red (17, 0, 0), Orange (17, 3, 0), Yellow the volume reminder's (17, 17, 0).
A retired accent shows as its twin.

**Follow Cover** shows the playing album's cover colour (`tl_cover`). The colour is the album's tone, the
one Now Playing and the album page tint with (`m1_tone`, from the tone cache). When the cache does not
have it, the album's cached Cover Flow file is reduced to one pixel once per album (`cc_decode`) and
the tone is stored for those pages. `tl_cover_led` turns the tone into the lamp's colour:
- back to full brightness with 120 % of the cover's saturation (`TL_COVER_SAT`: an average is muddier
  than the cover looks);
- into the lamp's light by about x^2.3 (`tl_lin`), the curve the accent colours above were set to;
- blue down to 55 % as the colour nears white (`TL_WHITE_BLUE`), so a grey or black cover is
  Neutral's white.

With no track, no album tag or no cached cover yet, it shows the accent's colour. A tone found later
(Now Playing opened) takes over on the next poll. A new colour takes over in 800 ms, eased
(`TL_COVER_FADE_MS`), at the lit pace. The first colour, and one after the lamp was let go, shows at
once. Like Red and Follow Accent it stays on while paused or stopped.

Choosing Red, Follow Accent, Follow Cover or Dynamic draws the lamp in the same call (`tl_now`): stock's mode reset
has just darkened it, and waiting for the timer's next poll showed as a blink. Choosing Dynamic or a
Theme with nothing playing shows the theme for 1 s (`TL_PREVIEW_MS`, as a 44.1 kHz track would), then
the lamp is stock's again.

**Volume Brightness** and **Lighting Reminders** act only on our lamps (Red, Follow Accent, Follow Cover, Dynamic),
so they are dimmed and take no tap while Off, Green or Blue is chosen. One note under them covers both;
**VU Light** and its style have a one-line note of their own.

**Follow Screen** is stock's switch `[SYSSET] LEDFOLLOWSCREEN`, in a card of its own under the
choices with the note "The light is off while the screen is off". It stays usable while the lamp is
off (stock hides it then).

## Screen Timeout

Stock's backlight time: a value row and the picker `m1plus_lighttime` with stock's five choices
(Never, 15 seconds, 30 seconds, 1 minute, 5 minutes in stock's order, written out and translated
like the Sleep Timer's; the row shows them short, 15 sec to 5 min, to fit beside its label;
`[SYSSET] LIGHTTIME`). Choosing one stores the word, saves it and
resets the screen's countdown from it, as stock's page does.

## Screen Rotation

A switch row in a card of its own, with the note "Turns the screen upside down"; on = 180 degrees.
It is stock's `[SYSSET] ROTATEMODE` (0 or 1), the same choice as stock's rotation page. The label is
our short key `Screen Rotation` (stock's Spanish text does not fit the switch row).

- A toggle repeats stock's four steps in order: store the word, save it, call
  `tk_set_lcd_orientation(0 or 0xb4)`, set the byte `scr_rotateflag`. Boot applies the word, and the
  boot logo follows it too ([boot](boot.md)).
- The rotation is global: pages keep their 320 x 480 coordinates, so our pages need no layout of
  their own. Cover Flow's volume buttons swap with the word, as stock's key handler does.
- `scr_rotateflag` is read by a dozen stock dialogs, which move themselves once. Our switch sets it
  as stock does and nothing of ours reads it.

## Sample Rate

The last LED Light choice, shown as **Dynamic** (its Ambient themes do not show the rate). The lamp
shows the playing track's sample rate as a colour. It began as a pull request by Gaurav Mishra (PR #5).
- Choosing it saves the setting and sets stock's lamp mode to 0, so stock lights nothing of its
  own. It opens no page. Choosing Off, Green or Blue saves `0`, lets the lamp go and then does what
  the stock choice does.
- A tap on Dynamic (also when it is already chosen) opens the Theme picker `m1plus_rgbtheme`: check rows in two cards, Ambient above Sample Rate, each
  with its one-line note (`pod_pages.RGB_NOTES`, the table below; each fits 241 px at 16 px in every
  language) and a static 76 x 8 picture of the theme on the title line at x 188 (`pod_rgbstrip<n>`,
  `mod_icons.rgb_strip`).
- Tube Glow and Polyrhythm are no longer offered (near twins): a saved one reads as Candle or
  Sawtooth (`tl_theme_twin`, `pod_pages.RGB_RETIRED`) and the picker refuses them; the saved numbers
  stay.
- The setting file is `led-dynamic` ([settings](settings.md)): `0` or missing is off, `1` .. `15` is
  on with that theme.
- **Opt-in:** with the setting off the feature costs one compare of a cached int on the hook's
  path: no file, no timer, no lamp write.
- **Hook:** payload hook 31 ([payload](payload.md)) wraps the idle handler's play-status call and
  returns its result unchanged. With the setting on, it starts the module's timer if it is not
  running. All other work is the timer's.
- **Kill switch:** the card's kill switch makes the lamp stock's again.

The timer polls every 250 ms (`TL_POLL_MS`) and draws every 20 ms (`TL_LIT_MS`, 50 frames a second) while a
theme other than Reference plays or during the pause fade, or every 50 ms (`TL_FAST_MS`) when the screen is dark (Follow Screen off).
**Eye-shaped fades** (`tl_eye`): below half brightness (`TL_EYE_KNEE`) a theme's brightness is bent upward, up to 2.5 times as
steep at the very bottom (`TL_EYE` 150 %), joining the straight line at the knee. A fade then passes the dim levels, where each of the
18 steps is a visible jump, quickly; 0, the knee and everything above it (Candle's flicker, full colours) are unchanged. Gentle Breathe's
low point is 26 % instead of 15 %, the pause fade ends at 31 % instead of a fifth. Volume Brightness scales the result as before. While the lamp is stock's (nothing plays, the radio, a dark
screen with Follow Screen on), and while Red, Follow Accent or Follow Cover holds a steady colour with the screen dark and nothing playing, it polls every second (`TL_IDLE_MS`); the hook swaps in a 250 ms timer as
soon as a track starts or the screen comes on. What it shows, in order: the radio and a dark screen with Follow Screen on (stock's lamp),
USB DAC mode (the host's rate), else the player's rate. A DSD stream counts as its rate divided by
16, so DSD64 shows as 176.4 kHz.

**The lamp.** A channel has 18 levels (the level stock uses for its red). The lamp file is written
only when a level differs from stock's lamp state, in the format stock uses, so a fast timer does
not mean many writes. If stock changes the lamp under a playing track, the next tick writes the
theme's frame again.

**Letting go.** The lamp is stock's again when playback stops (after a short grace, so the gap
between tracks does not blink), 2.5 s after a pause (the frame fades first), with the kill switch,
with the radio, with a dark screen while Follow Screen is on, and when another LED Light choice is
made. The lamp then shows stock's mode-Off rule: red while external power is there and the battery
is not full, dark otherwise. While a track plays the theme wins over stock's red charging light.

**Themes** (default Reference):

| Card | Theme | Note |
|---|---|---|
| Sample Rate | Reference | Red, blue, green as the rate rises |
| | Gentle Breathe | Rate colors, gently breathing |
| | Heartbeat | Rate colors, warm double pulse |
| | Lighthouse | Rate colors, slow beacon sweep |
| Ambient | Candle | Warm candlelight for every file |
| | Ocean Wave | A smooth full-spectrum color cycle |
| | Forest | Green canopy, warm dappled light |
| | Nebula | Ultra-slow purple, blue and pink drift |
| | Focus | Cool daylight drifting to amber |
| | Ember Fade | White-hot to ember red, then violet |
| | Sawtooth | Violet ramp and sudden blackout |
| | Glitch | Neon glow with brief white flashes |
| | Pendulum | Red to white in shortening bounces |

The four Sample Rate themes share one palette (`tl_palette`), so a colour means the same rate in
each; they differ only in movement. It has ten colours, one per rate band (44.1, 48, 88.2, 96, 176.4,
192, 352.8, 384 kHz, up to 1411.199 kHz, above), from red-pink at 44.1 kHz through blue at 96 kHz to
green at the highest rates. A theme's clock stands still while paused.

**Motion.** Every theme is timed by its own clock in ms, never by counting frames, so the lit 50 and dark 20 frames a second look
alike. Candle aims at a new brightness every 40 to 110 ms within its mode (calm, gust, ember, recovery) and moves to it at the mode's
speed (24, 45 or 14 points a second); its green follows the flame, so it is redder as it dims. Ember Fade's five 22.5 s fades loop
from the violet back to white-hot, under a slow uneven glow of two swells (7 and 11.3 s, 80 to 100 %). Forest adds a sun fleck in about
half of its 4 s slots: a 1.2 to 2 s soft, warm brightening. Pendulum's four swings lose height (100, 80, 64, 51 %). In VU Light,
Percussive's flash dies away on a curve over 200 ms, Peak Flash melts back to purple over 100 ms after its hold, Firefly's glimmer glows up
in 80 ms and fades over half a second, Heartbeat Accent's two beats rise quickly and fall slowly, and Shimmer wobbles softly instead of
blinking (`tl_bell`, `tl_swell`).

## Limits

- The landscape Cover Flow and Cassette frames turn inside the page's portrait bitmap and map touch
  by hand. Nothing there reads the rotation word, so their frame and touch mapping under 180 degrees are
  unchecked.
