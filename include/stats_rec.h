#ifndef STATS_REC_H
#define STATS_REC_H

#include <stdint.h>

// stats.c and stats_page.c only (the same bank)
typedef struct {
    uint32_t attempts;
    uint32_t jumps;
    uint16_t check;
} StatsRec;

void stats_get(uint8_t slot, StatsRec *r);

#endif
