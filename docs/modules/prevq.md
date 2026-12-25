# Previous Queue

**Sources:** `patch/prevq.c`, `patch/prevq.h`; the keep in `sh_load_playlist` and
`pod_queue_keep_next` in `patch/shuffle.c`; the start in `rd_start_player` (`patch/radio.c`); the
row `pod_prevq` in `patch/playmore.c` and `tools/mod_lists.py`; `sba_prevq_save` /
`sba_prevq_load` in `patch/sbapi.c`; `dailymix_lib_rows` in `patch/dailymix.c`; constants
`PRQ_*` in `offsets.inc`; tests in `test/pod/prevq.py`.

Now Playing's More sheet, page 2, has **Previous Queue**: the queue a new one replaced plays
again, in its order, from the song that was playing and at its second. The queue it replaces is
the previous one in turn, so two taps swap back. The row is dimmed and takes no touch while there
is none.

## What is kept

mclLoadPlayList's hook (`sh_load_playlist`, no new hook) calls `pq_capture` under the payload
lock before stock replaces the queue. It copies the playing queue into the heap; `pq_flush` writes
it after the lock is let go. At most `PRQ_MAX` songs are kept, from `PRQ_BEFORE` before the
playing one (near the end of a long queue, more of the songs before it). Each keeps the place it
had before a Shuffle. Any thread may load a queue (the boot resume, DLNA), so the copy and its
write are one thread's at a time: a writer's flag (`pq_take`), never waited for, from the capture
to its flush. A load while another thread holds it keeps no previous queue.

- **Local queue:** one text file, `PRQ_FILE` (`/mnt/mmc/.m1plus/prev-queue`): `M1PQ1`, then
  `L<TAB>row<TAB>second`, then a line a song: CUE start, place, path. Written atomically
  (`m1_card_write`), at most `PRQ_FILE_MAX` bytes.
- **Navidrome queue:** the rows the power-off queue uses ([ndkeep](ndkeep.md)): ids and tags,
  never an address, user or login, in `SBA_PREVQ_IDX` (`prevq.idx` in the cache, so it goes with
  Sign Out). The text file says `S` and is written last.
- **Not kept:** nothing playing, the kill switch, a radio station or a stream of another server,
  and the same queue loaded again (as big, the same first and last song: a tap on another of its
  songs keeps the earlier previous queue).
- A song at its end is kept at second 0.

## Back

`pq_restore` (the row's tap, after the sheet closes) reads the file (a damaged one is no previous
queue: "No previous queue"):

- **Local:** the songs are read from the library by path (`dailymix_lib_rows`, the Daily Mix's
  query) and matched by path and CUE start; a song not in the library or not on the card is left
  out. If the playing song is gone, the next one plays from its start. The queue is made as the
  Daily Mix makes its own (`loadSongList` over a shown list), then `pod_open_player`.
- **Navidrome:** `sbs_queue_make` makes the queue from the rows, so the addresses come from the
  saved login. Offline with the playing song not downloaded: "Connect to Wi-Fi first".
- **Order:** `pod_queue_keep_next` makes the next load keep the queue as it is. With Shuffle on it
  is not shuffled again, and Shuffle off puts back the order before the shuffle (the kept places).
- **The second:** `pq_start` in mclStartPlayer's hook sets `RESUME_POS` once, for that song. `pq_resume_at` arms it the same way for a song another module starts ([Continue albums and playlists](contplaces.md)).

## Limits

- Podcast episodes and audiobook parts are kept, but only library songs come back.
- A restore whose Now Playing does not load the queue leaves the order kept for the next load.
- The file is written on every queue load that replaces a queue (a few KB, synchronously after
  the load's lock).
