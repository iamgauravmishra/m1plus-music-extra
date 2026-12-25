/* M1+ Music Album End card (patch/albumend.c, docs/modules/albumend.md). Copyright (c) 2026 Xin. MIT licence (see LICENSE). */
#ifndef ALBUMEND_H
#define ALBUMEND_H
/* Now Playing's lit tick, with the page in front: 1 once when an album played to its end has just stopped and the card is for it (Now Playing then opens its More sheet). */
int ae_watch(void);
/* The More sheet's init: 1 when it is to open on the end page (asked by ae_watch), once. */
int ae_take(void);
/* The end page's Play Again: the queue from its first row. */
void ae_again(void);
/* The sheet's init, for the end page: reads More by's album and Something Similar's songs for the playing (ended) album. */
void ae_prep(void);
/* More by: the artist's other album nearest in year (NULL: none, the row is left out), its year (0 none), its cover's file:// url ("" none); play it from its first song (-1 nothing started). */
const char *ae_moreby_album(void);
int ae_moreby_year(void);
const char *ae_moreby_url(void);
int ae_moreby_play(void);
/* The album (its title, the cover key of its rows: cc_album_key) from the song at path and cue (NULL: the first; one gone: the first), in its order (disc, then track), started at sec
 * seconds (0: its start), the songs on the card only; -1 nothing started. */
int ae_album_play(const char *album, unsigned key, const char *path, int cue, int sec);
/* Something Similar: its songs (0 when fewer than AE_SIM_MIN: the row is left out); play them in order (-1 nothing started). */
unsigned ae_similar_count(void);
int ae_similar_play(void);
#endif
