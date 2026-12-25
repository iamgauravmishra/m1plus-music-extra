/* Navidrome fetches ahead (patch/sbahead.c, docs/modules/subsonic.md "Fetch ahead"). */
#pragma once

void fa_watch(unsigned now); /* the UI thread, about once a second (patch/sbapi.c sba_stream_watch) */
int fa_busy(void); /* a fetch is out: the player stays awake for it */
int fa_xfer(void *sink); /* the transfer hook: 1 ends the fetch's transfer */
int fa_is_path(const char *path); /* a fetched copy (it plays as the stream it stands for) */
