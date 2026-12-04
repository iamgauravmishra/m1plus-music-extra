#pragma once

#define CREDIT_NAME_MAX 96
#define CREDIT_LINK_MAX 8

typedef struct {
    unsigned role;
    char name[CREDIT_NAME_MAX + 1];
} credit_link_t;

int libraryviews_open(void);
unsigned credits_read(const char *path, credit_link_t out[CREDIT_LINK_MAX]);
const char *credits_role(unsigned role);
int credits_open(const credit_link_t *credit);
