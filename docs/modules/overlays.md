# Overlay screens

**Sources:** `tools/mod_overlays.py`, `tools/mod_overlays_pins.txt`, `assets/overlays/`,
`tools/coex.py`, `tools/pod_i18n.py` (`COEX_TEXT`), `patch/m1plus.c` (`pod_confirm_dialog`).
Two stock-looking screens restyled with assets only (no new or renamed widget): the message and
confirm dialogs and the power-off splash. The step runs after `mod_polish` in `tools/build.py`. It
copies PNGs committed in `assets/overlays/` (`mod_overlays.py --generate` redraws them), refuses any
file that is not the pinned stock one (SHA-256, `--pins`) and keeps the file mode and pixel sizes.
The Update Library spinner, the charging bolt and the USB / Wi-Fi / Bluetooth mode pages are drawn by
`tools/mod_icons.py` ([icons](icons.md)), not here.

## Message and confirm dialogs

`msginfo_bg` and `confirminfo_bg` are 260 x 180 glass cards (`mod_icons.glass_image`, the More
sheet's pane at alpha 0.94, the page dimmed behind). The confirm card also has a 13 % white
horizontal divider at y 130.

- The stock buttons were opaque black over the image. The buttons of `confirminfo_dialog` and
  `rippercompleted_dialog` get a transparent `bg_color` in the non-pressed states and pressed corner
  radii 11. The vertical divider is `btn_cancel`'s right border, because the ripper dialog has no
  second button. Widget names and rectangles are unchanged and the contrast scan passes.
- The card is translucent, so a dialog opened over the More sheet would show it through. The sheet
  closes first ([playmore](playmore.md)).
- **Message padding.** The stock confirm dialog creates its kind-5 message in code, with a style
  nothing else uses (`label_centerwhite20_style`). `edit_confirm_label` gives that style 12 px
  `margin_left` / `margin_right`. Every kind-5 confirm gets it: ours and stock's Bluetooth / Wi-Fi
  switch-on questions. The label is 80 px high (three lines of 20 px); `test/pod/i18n.py` wraps every
  such message in 13 languages at 236 px. 12 px is the largest margin that keeps every message at
  three lines (20 px pushed the Wi-Fi question to four in twelve languages).
- **Dimming.** Stock's confirm does not visibly dim the page below, although its highlighter is set
  to alpha 130 (`CONFIRM_DIM` = `PL_DIM`). `pod_confirm_dialog` puts a full-window `#00000082` view
  as the top main window's last child, insensitive, before opening the dialog, and destroys it when
  the call returns. `m1_bar_scrim` dims the status bar with it. The view fades in from clear
  (`m1_soft_renew`), and a 0 ms timer added before the dialog opens fires in the dialog's own loop
  before its first paint: when the window on top is the `confirminfo_dialog` it fades in as a card
  (`m1_card_in`: opacity and a small rise; its buttons take taps from the first frame). The status
  bar's part of the dim is at once. It uses only pinned stock functions. If the page closed meanwhile, or the view
  fails, the dialog opens without a scrim. Stock's own confirms (Bluetooth / Wi-Fi, stock delete
  questions) do not go through the wrapper.
- **Other message-like dialogs.** `cardupdate_dialog`, `formatcard_dialog` and `dialog_autoshutdown`
  were black with a grey `#666666` border; they get the same card (`CARD_DIALOGS`).
  `btscan_dialog` is left. `test/pod/overlays.py` compares the resolved card styles.
- The Software Update page clears its block around stock's install confirmation, because the page's
  pills stood out behind the translucent card ([update](update.md)).
- **Power-off splash** (`ui/poweroff_page.bin` `img_shutdown`, 320 x 480; the page is stock): the
  boot splash raster (`assets/boot-logo.svg`, [boot](boot.md)); an imported card logo replaces it
  at run time ([boot](boot.md) "Card logo").

## Message toast close

The message toast (`dialog/msginfo_dialog`: "Network Disconnected", "File not found" and ours)
is modal and closes on a one-shot widget timer. Stock's callback (`0x478a68`) calls
`dialog_quit(toast)` once and ends the timer. `dialog_quit` quits the innermost main loop, so
with a modal dialog opened over the toast before it ran out (the Control Center, for
one) it quits that dialog's loop instead, and the toast stayed on screen until a restart.

Hook 51 (`MSGINFO_SITE`, `MSGINFO_PINS`) replaces the timer's `widget_add_timer` call in
`dialog_msginfo_dialog_init` with `m1_msginfo_timer` (`patch/common.c`), which starts the toast's
way in before its first paint (a compact one drops in as a banner, below; stock's box fades in as a
card, `m1_card_in`) and adds `m1_msginfo_tick` instead of stock's callback with the same interval. Each tick walks the window
manager's windows from the top down to the toast (`m1_dialog_waits`, shared with the
[scan dialog](libupdate.md#scan-dialog-close)). A dialog above it (`widget_is_dialog`), or a
toast whose `stage` isn't 3 (opened), makes it wait for the next interval. Otherwise it calls
`dialog_quit(toast, 0)` and ends the timer; a banner first goes back up, and its own tick quits it. A plain window above the toast does not hold it, because
only dialogs run their own loop. The timer belongs to the toast, so it ends when the toast is
destroyed. `test/pod/overlays.py` runs stock's callback as the reproducer and ours over the same
window stacks.

## Compact message

A toast of stock's one- or two-line kind is a banner at the top instead of the 260 x 180 box
(`m1_msginfo_compact`, called from hook 51's `m1_msginfo_timer` before the close timer is added).
Stock's init makes one 260 x 20 `hscroll_label` at y 80 for the one-line kinds (long text still
scrolls) and two at y 66 and 96 for kind 2 (`MSG_*` in `patch/offsets.inc`).

- One line: 260 x 44 (`pod_msg_card1`), the line 12 px from the top. Two lines: 260 x 66
  (`pod_msg_card2`), the lines at 12 and 34. Both centred across the screen and resting `MSG_BN_Y`
  (8) px from its top, over the status bar; the dialog's `self_layout` is rewritten too, so a later
  layout keeps the size and place.
- The cards are pills of the message card's glass (`GLASS_MSG_FILL`, alpha 0.94, radius 22,
  `tools/mod_icons.py`).
- Motion (upstream M1+ Music 1.14's toast, `patch/lvgl/lvcore.c` `toast_step`, MIT, imfing):
  `m1_banner_tick`, one widget timer of `M1_FADE_MS` on the toast. In: from `MSG_BN_HIDE` px above
  the screen to its place over `MSG_BN_IN_MS` (180, cubic ease out), the opacity with it. Out, at
  the close: back up over `MSG_BN_OUT_MS` (160, ease in) as it fades, then `dialog_quit` once
  `m1_dialog_waits` lets it; a dialog over it then (the Control Center) ends the frame timer and the
  close is asked again every `MSG_BN_WAIT_MS` (500). Without a timer the banner is in place at once and the close quits
  at once.
- The message dialog's stock dim stays: its highlighter is made when the dialog opens, before
  hook 51 runs.
- Any other content (the A/B kind's three labels, a label elsewhere) keeps stock's box. Dialogs with
  buttons are other dialogs and are not touched.

## Confirm dialog

Our yes/no questions (Rebuild Covers, Rebuild Artist Photos, Clear Cover Cache, Reset All Settings
and others) use the stock `dialog/confirminfo_dialog`, opened with `navigator_to_with_context`.

- The context is `{kind, ms, text[0x200], text2[0x200]}`; the text starts at +8.
- **Kind 5** gives wrapped 20 px text in a 260 x 80 box at y 25. **Kind 1** scrolls one line and
  must not be used for a long message.
- Only `CONFIRM_YES` (`0xa`, `btn_enter`) acts; No or a failed dialog does nothing.
- Stock's equalizer reset uses the same dialog.
- A delete of one item that can wait asks nothing and shows the Undo toast instead
  ([UI rules](ui-rules.md) "Confirm dialog").

## Wi-Fi and Bluetooth together

Stock keeps the two radios exclusive in the UI only. They are one RTL8733BS combo chip with both
drivers loaded at boot and BTCoex compiled in, and the switch functions never touch the other radio.
Turning one on while the other is on asked a kind-5 confirm (`msg_wifi_open` or `msg_bt_open`, "turn
the other off first?"); OK switched the other off, Cancel did nothing.

The confirm still appears, only when the other radio is on, but it is a warning now and OK leaves
the other radio on. Four pinned words in demo (`tools/coex.py`; no code added, nothing
boot-reachable, so no kill-switch wiring):

| Caller | Change | Skips after OK |
|---|---|---|
| Control Center Bluetooth tile | `beqz` becomes `b` | `wifi_switch(1)` (Wi-Fi stays on) |
| Bluetooth settings switch | `beqz` becomes `b` | `wifi_switch(1)` |
| Control Center Wi-Fi tile | first word of the preamble becomes a branch to the `wifi_switch(1)` call setup | the whole Bluetooth cancellation preamble |
| Wi-Fi settings switch (stock page, a fallback behind our own page) | same | the same preamble |

The Wi-Fi-side handlers do more before the switch: after OK they cancel a Bluetooth start in
progress (set `bt_exit_init`, wait up to 4 s, `switchBluetooth(1, 0)`). With only the switch-off
skipped, turning Wi-Fi on while Bluetooth was still starting aborted the startup worker and left
`bluetoothflag` 1: Bluetooth "on" but dead until an off/on cycle. So the Wi-Fi-side patch skips the
whole preamble. Cancel is unchanged. The words around each patch are pinned (`PINS`), so a different
firmware fails the build.

The text is one string under both keys, in the 13 language tables: "Bluetooth audio may stutter while
Wi-Fi is on." (`COEX_TEXT` has the other twelve). The buttons are stock's `msg_no` ("Cancel") and
`msg_yes` ("OK"). All 13 texts wrap to at most three lines. Audio stutter on 2.4 GHz (shared antenna
and band) is the expected risk.
