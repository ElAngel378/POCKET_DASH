#pragma bank 12
// Attempts and jumps of every level, kept in SRAM (stats.h)

#include "stats.h"
#include "stats_rec.h"
#include "save_manager.h"
#include <string.h>

uint16_t stat_jumps;
uint16_t stat_attempts;

static uint16_t rec_check(const uint8_t *p) {
    uint16_t c = 0x5A3C;
    for (uint8_t i = STATS_REC - 2u; i; i--) c = ((c << 1) | (c >> 15)) ^ *p++;
    return c;
}

static uint8_t *rec_addr(uint8_t slot) {
    uint8_t *p = (uint8_t *)(0xA000u + STATS_OFS);
    return p + (uint16_t)slot * STATS_REC;
}

void stats_get(uint8_t slot, StatsRec *r) {
    ENABLE_RAM;
    memcpy(r, rec_addr(slot), STATS_REC);
    DISABLE_RAM;
    if (r->check != rec_check((const uint8_t *)r)) memset(r, 0, STATS_REC);
}

void stats_flush(uint8_t slot) BANKED {
    StatsRec r;
    if (slot < NUM_SAVE_LEVELS && (stat_attempts || stat_jumps)) {
        stats_get(slot, &r);
        r.attempts += stat_attempts;
        r.jumps += stat_jumps;
        r.check = rec_check((const uint8_t *)&r);
        ENABLE_RAM;
        memcpy(rec_addr(slot), &r, STATS_REC);
        DISABLE_RAM;
    }
    stat_attempts = 0;
    stat_jumps = 0;
}
