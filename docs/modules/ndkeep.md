# Navidrome queue: failing streams and power-off

**Sources:** `patch/ndhold.c` (a stream that fails), `patch/ndresume.c` (the queue over a power-off),
`patch/songops.c` (`so_take`: hciplayer's failure markers), `patch/radio.c` (hooks 16, 36 and 37),
`patch/sbapi.c` (`sba_check_track`, `sba_queue_save`), `patch/sbsrc.c` (`sbs_queue_make`, `sbs_watch`),
`POWEROFF_PINS` in `tools/pod_pins.py`; tests in `test/pod/ndhold.py` and `test/pod/ndresume.py`.

A queue of server tracks ([subsonic](subsonic.md) "Playback and the queue") keeps its song and second
when the Wi-Fi or the server goes away, and when the player is switched off. Every other queue, and
everything here with the kill switch, is stock's.

## A stream that fails

**Stock** takes every end of a song for its end and starts the next one, so a queue of streams
without Wi-Fi runs through in seconds, or stops at the "File Not Found" dialog. hciplayer does not
say what went wrong either:

| At the server or the Wi-Fi | hciplayer |
|---|---|
| the address cannot be opened | touches `/tmp/notfile`, "error" |
| an error page instead of music (a deleted song) | touches `/tmp/notsupport`, or "exit" at once |
| the connection closes in the middle | "exit", as at the song's end |
| the connection goes silent | plays its buffer, then the clock stands still |

**What counts as a failure** (`nd_look`, four times a second from the idle pass, and `nd_take`), for a
stream of the server at the player:

- either marker, when the stream was the last song hciplayer opened (`nd_ours`);
- an end with more than `ND_EARLY_S` (10 s) to go, by the server's length, else hciplayer's;
- a clock that stands still for `ND_STILL_MS` (45 s, longer than hciplayer needs to give up a dead
  connection), or `ND_DOWN_MS` (5 s) without Wi-Fi.

**Then the server is asked** whether it has the song (`sba_check_track`: `getSong` on the metadata
worker) before anything is started or left out:

| Answer | The queue |
|---|---|
| it has the song | starts it again at its second |
| error 70, not found | leaves the song out: "Song not found on the server" |
| it has the song, which failed twice at one place | leaves it out: "Can't play". One that had played and ended early is taken as shorter than its length says: the next song starts without a word. A clock that stands still waits as for no answer |
| no Wi-Fi | waits: "No Wi-Fi. Music continues when it’s back."; asked again 2 s after the signal is back |
| no answer | waits: "Can't connect to the server"; asked again after 5 s, doubled to 60 s |
| login refused | waits for Play: "Incorrect username or password" |

- **While it waits** the player is stopped and every page shows the song with its clock at the second
  (`nr_clock`); Play starts it there (`nd_started` sets `RESUME_POS` in `mclStartPlayer`'s hook). Each
  message shows once.
- **It goes on by itself for `ND_TRIES_MS` (10 minutes)**, with the player kept awake (`nd_holding`,
  `nl_awake_tick`), then with Play only, and the player may go to standby.
- **Paused:** a server closes the connection of a stream paused for long, which stock would take for
  the song's end. The song stays, silent, and Play starts it at its second.
- **It ends** when another song, queue or station is started (`pod_play_serial`). Editing the queue
  keeps it.
- **Nothing is asked or started** while something else has the sound: Wi-Fi Transfer, the USB page,
  the card script runner, the Bluetooth receiver, a USB DAC or AirPlay (`nd_free`).
- Songs left out count toward the same bound as missing files ([queue](queue.md) "A missing file
  while playing"): 20 in a row, or the whole queue, stop it.

## Over a power-off

**Stock's Resume** (and Car Mode, whatever Resume says) saves one song at power-off, its name and path
in `/mnt/data/memoryfile`, and looks for it in the library at the next start. A server track is never
found there, and its path is the stream address with the login token.

- **Power-off** (`nr_power_off`, hook 54: `into_poweroff`'s call of `save_memoryplay_info`): with a
  server track at the player and Resume or Car Mode on, the queue's server tracks go to `queue.idx` in
  the cache folder ([subsonic](subsonic.md) "Files on the card") and stock's record is deleted. A
  stream is never left to stock, also when the file cannot be written. For any other playing or paused
  song stock saves its record and `queue.idx` is deleted: the newest one resumes.
- **The file** is a track list like the cache's others, with no address, user or token. Row 0 is the
  state: `track` the song's index, `seconds` its second. The rows follow in the queue's order, `created`
  holding each one's place before Shuffle. At most `SBA_QUEUE_MAX` (500), from the song on. Sign Out and
  another server delete it with the cache.
- **Start** (`nr_boot`, in `home_boot`, when stock resumed nothing): `sbs_queue_make` builds the records
  again from the saved login; a downloaded song plays from its file, and a DSD song whose file is gone
  is left out. The queue is loaded in the order it had, shuffled or not (`pod_queue_load_kept`), and Now
  Playing opens on the song, stopped, at its second. Nothing is sent: the Wi-Fi comes up later.
- **Play** starts the song at its second with Resume at Location, from its beginning at Track, as
  stock does for a file. Any other song starts at its beginning. Without Wi-Fi it waits, as above.
- **Car Mode** plays by itself: a downloaded song at the first check (`NR_CAR_MS`, 2 s), a stream once
  the Wi-Fi was seen twice in a row, for up to 5 minutes.

## Limits

- A stream that breaks off in its last 10 seconds counts as ended.
- A song whose length neither the server nor hciplayer knows counts as ended wherever it ends.
- Songs of the library or another source in a server queue are not kept over a power-off.
- A power cut saves nothing: the last orderly power-off's queue comes back.
