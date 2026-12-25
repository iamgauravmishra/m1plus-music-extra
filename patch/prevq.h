/* M1+ Music Previous Queue (patch/prevq.c, docs/modules/prevq.md). Copyright (c) 2026 Xin. MIT licence (see LICENSE). */
#ifndef PREVQ_H
#define PREVQ_H
/* mclLoadPlayList's hook (patch/shuffle.c sh_load_playlist), under the payload lock: the queue that plays now copied for pq_flush, unless next (the queue about to load) is the same one.
 * was: the place each slot had before a Shuffle (NULL: the play order). pq_flush, once the lock is let go: the copy written to the card. */
void pq_capture(void *next, const unsigned *was);
void pq_flush(void);
/* A previous queue is on the card (looked at once, then kept up to date). */
int pq_have(void);
/* The More sheet's row: the previous queue plays from its song and second (the queue playing now becomes the previous one); a toast says why not. */
void pq_restore(void);
/* mclStartPlayer's hook: the song pq_restore started begins at its second. */
void pq_start(void);
/* That record, about to start (pod_open_player next), begins at sec seconds (pq_start: the record must still be the one that starts). */
void pq_resume_at(void *rec, int sec);
#endif
