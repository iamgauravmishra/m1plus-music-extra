# Signal Path

**Sources:** `patch/signalpath.c`, `tools/pod_pages.py`, `tools/pod_ui.py`, `patch/playmore.c`,
`patch/bigcover.c`.

Signal Path opens from Now Playing's Display Mode sheet or the Idle Display picker. The page shows
the current track and cover, local file or network source, the player's reported format, selected
EQ and Crossfeed settings, output, playback state, Mono and Crossfade settings. Missing format
information is shown as Unknown. The settings are user selections, not proof that a DSP stage is
active for the current format or that the output is bit-perfect.

A point moves along the vertical accent-coloured rail while playing. The page tint follows the
accent. When the VU lamp option is enabled, the page borrows the VU meter's read-only level tap
and lamp behaviour, including the quiet charging fallback. When the screen turns off while Signal
Path is in front, it keeps the lamp running under the lock screen without drawing; on waking while
covered, normal backgrounding, or closing, it releases the lamp. The point stops while paused and the
timer stops when the page is in the background. The circular back area
closes the page; an idle-opened page also closes on a tap. A failed open leaves the caller in place
or falls back to the stock cover page. The existing VU tap reads PCM levels without altering samples;
this page does not alter decoder, DAC or power settings.
