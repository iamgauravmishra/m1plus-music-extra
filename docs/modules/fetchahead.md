# Fetch ahead

**Sources:** `patch/sbahead.c`, `patch/sbahead.h`; the queue helpers `pod_queue_streams_after`,
`pod_queue_local` and `pod_queue_paths` in `patch/shuffle.c`; the calls in `sba_stream_watch` and
`sba_xfer` (`patch/sbapi.c`) and in `patch/sbsrc.c`; constants `FA_*` in `offsets.inc`; tests in
`test/pod/sbahead.py`.

While a server queue plays, the next `FA_AHEAD` (2) songs that would stream are fetched to the
card, one at a time, and their queue rows then play the copy, so a Wi-Fi drop between songs does
not stop the music ([subsonic](subsonic.md)). No setting.

- **When:** `fa_watch` runs in `sba_stream_watch` (UI thread, once a second). It starts once the
  playing server song has played on for `FA_SETTLE_MS` (20 s; the player's own buffer gives no level
  the payload can read safely, so steady play stands for "buffered"). A stop, a seek back or another
  song counts from 0 again. Never in Battery Saver, with the kill switch, without Wi-Fi, a card or a
  server, or while the radio plays; Battery Saver or a lost Wi-Fi also ends a running fetch
  (`fa_xfer`, read by `sba_xfer`). A DSD song is not fetched. A failed fetch is not asked again
  while the same song plays.
- **The fetch:** one detached worker (`patch/m1job.h`), `download.view` through `sbn_download`
  with a resume: the identity (server, user, id) and the server's ETag let a fetch cut off part
  way (network trouble, or stopped by `fa_xfer`: `keep_abort` on the sink) keep its `.part`, and
  the next try asks for the rest with a Range request. It runs beside the stream hold (the hold is for
  the library fill and the downloads). The keep-awake tick keeps the player awake while one is out.
- **The copy:** `FA_DIR/<id>.<suffix>` (ids and suffixes of plain letters, digits, `-` and `_`
  only). On success the UI thread calls `pod_queue_local` ([shuffle](shuffle.md) lock): the rows
  after the playing one with that REC_ID and a stream address get the copy's path, except the next
  row while a gapless preload is open on it. The stream address a row gave up is freed 32
  replacements later (`OLD_PATHS`), not at once: the player's thread reads a row's path without
  the lock.
- **Gapless** (off by default; on, the preload opens the next song about 6 s before the end): a
  copy fetched in time is what the preload opens. A next song whose preload opened first is not
  fetched (`pod_queue_streams_after` leaves it out), and a fetch still running for it is stopped
  (`pod_queue_preloaded`), unless the song also streams later in the queue. The queue map, scrobbles, the power-off queue and
  Previous Queue keep using the song's id, so a copy plays as the stream it stands for:
  `sbs_playing_stream`, `sbs_playing_server`, `sbs_play_record` and the lyrics for streams treat
  it as a stream.
- **Bounds:** at most `FA_FILES` (6) copies and `FA_MAX_KB` (400 MB) in all, and the card keeps
  `SBA_RESERVE_KB` free. `fa_sweep` deletes every file of `FA_DIR` that no queue row holds and
  that is not one of the next `FA_AHEAD` streams' copy or its `.part` (before each fetch and every
  `FA_SWEEP_MS`, also after a Sign Out). A copy a row holds is kept, so Previous plays it too; the
  copy of a song still to come is kept, so the same album loaded again plays it without a new fetch. Copies are not downloads: not in `dl.idx`, Downloaded or the library.
