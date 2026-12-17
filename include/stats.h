#ifndef STATS_H
#define STATS_H

#include <gb/gb.h>
#include <stdint.h>

// Attempts and jumps of every level (src/stats.c), for the statistics page. Only in SRAM: a record
// of STATS_REC bytes per save slot, each with its own check, so a save without them (older, or a new
// one) simply reads as 0.
#define STATS_OFS 0x200
#define STATS_REC 10
#define STATS_LEN (NUM_SAVE_LEVELS * STATS_REC)

extern uint16_t stat_jumps;      // since the last stats_flush (player.c counts them)
extern uint16_t stat_attempts;   // attempts started since then (percent_hud.c attempt_text_start)

// Adds both to save slot slot and clears them (a death, the level left)
void stats_flush(uint8_t slot) BANKED;

// The statistics page (src/stats_page.c): the level's, and all the levels' together. Draws over the
// whole screen, returns when it is left (the screen is black then).
void stats_page(uint8_t level) BANKED;

#endif
