#ifndef FINISH_H
#define FINISH_H
#include <gbdk/platform.h>
#include <stdint.h>
extern uint8_t new_best;                // the new best percent of the run that just ended, 0: none
void run_save(void) BANKED;             // the player died: progress, attempts, jumps
void stats_save(void) BANKED;
void new_best_frame(uint8_t f) BANKED;  // NEW_BEST_FRAMES of them, the death effect's included
#define NEW_BEST_FRAMES 84u
uint8_t level_complete(void) BANKED;
void level_fade(uint8_t in) BANKED;     // 0: to black, 1: from black
#endif
