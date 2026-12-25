# Learns from Skips

**Sources:** `patch/skips.c`, `patch/skips.h`; the count in `patch/scrobble.c` (`skn`, `sc_leave`,
`scrobble_note`); the readers `dm_weigh` (`patch/dailymix.c`, model `tools/pod_mix.py` `weights`)
and `skip_order` (`patch/shuffle.c`); the Forget Skips row (`ACT_SKIPCLEAR`, `tools/pod_pages.py`,
`patch/m1plus.c`); constants `SK_*` in `offsets.inc`, `SK_FILE` in `home.h`; tests in
`test/pod/skips.py`.

A song left early with Next comes up less often in Daily Mix and in Shuffle. A song heard to its
end gets some of its place back. There is no setting; **Settings > Home Screen > Forget Skips**
clears everything.

## What counts

The listening poll ([scrobble](scrobble.md)) sees every play. When a play of a **local** song ends
(another song starts), it is parked for the next poll, because a play can end in the tag reader's
hook, which writes no file and asks the player nothing.

- **A skip:** the song was seen playing, it was left before `SK_EARLY_S` (30) seconds, it is longer
  than `SK_EARLY_S + SC_SLACK_S` seconds, and the queue row after it is the one that plays next.
  Previous, a tap on another row, a new queue and Repeat All's wrap are no skip.
- **Heard to its end:** the position reached the length less `SC_SLACK_S`.
- **Neither:** a file that never had a length (it failed to open), podcasts, audiobooks, streams and
  server songs, a song left after 30 s.

## Weights

A song's weight is a percent. A skip halves it, never under `SK_FLOOR` (15). An end adds `SK_BACK`
(25). At 100 the song leaves the table. A song not in the table is at 100.

The key is `cc_fnv` of the card path, as Daily Mix's, so the tracks of one CUE image share one
weight.

## File

`SK_FILE` (`/mnt/mmc/.m1plus/skips`), read once, then kept in RAM (8 KB): `SK1\n`, the count, the
(hash, percent) pairs sorted by hash (u32 each, little-endian), and an FNV-1a checksum of the
pairs. It is written atomically (`m1_card_write`) after a change only. A song at 100 heard to its
end writes nothing. A file of another size, a bad checksum, an unsorted table or a weight out of
range is ignored, and the next change replaces it. At most `SK_MAX` (1024) songs: a full table
drops its highest weight for a new skip.

## Readers

- **Daily Mix** (`dm_weigh`, [dailymix](dailymix.md)): each slot weight times the percent, at
  least 1. The model (`weights`, the song's `skip`) does the same, so the job and the model agree.
- **Shuffle Songs and Shuffle on** (`skip_order`, [shuffle](shuffle.md)): only while some song is
  under 100. After the uniform Fisher-Yates permutation, each song gets an exponential variate
  divided by its weight, and the songs are ordered by that key (Shell sort). Each next song is
  drawn with a chance in proportion to its weight among those left. Shuffle Albums and Folders keep
  their order.

## Forget Skips

An action row (no chevron) before Regenerate Daily Mix on the Home Screen page, with the note
"Skipped songs back to normal". `skips_clear` deletes the file and empties the
table: toast `Skips forgotten`, or `Can't forget skips` without a card or when the file can be
neither deleted nor emptied.
