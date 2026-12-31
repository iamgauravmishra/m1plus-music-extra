#ifndef PULLSEARCH_H
#define PULLSEARCH_H
/* Pull for Search (patch/pullsearch.c, docs/modules/gestures.md "Pull for Search"): a list pulled down past its top shows a Search hint above it; let go past PULL_SEARCH_PX, the page
 * opens Search. The state lives in the page's own struct. */
typedef struct {
    void *sv, *st; /* the page's scroll_view; the hidden label whose style the hint's word is drawn in */
    int pull,
        armed; /* how far the list is pulled down now; the pull was past PULL_SEARCH_PX while the finger was down */
} pull_t;

/* Binds the hint's paint to sv (EVT_AFTER_PAINT: drawn over the strip the list leaves at its top). 0 on success. */
int pull_bind(pull_t *p, void *sv, void *st);
/* At each of sv's EVT_SCROLL and scroll end: 1 when a pull past PULL_SEARCH_PX was let go (the page opens Search), else 0. */
int pull_scroll(pull_t *p);
#endif
