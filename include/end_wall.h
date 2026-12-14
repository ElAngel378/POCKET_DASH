#ifndef END_WALL_H
#define END_WALL_H

#include <gb/gb.h>
#include <stdint.h>

// The level end's pull into the end wall (end_wall.c)
#define END_PULL_FRAMES 60      // GDA's TOTAL_CUTSCENE_FRAMES

#define END_PULL_CLEAR 0        // the player is not at the wall yet
#define END_PULL_CUT   1        // partly behind it: needs its image cut for this frame
#define END_PULL_GONE  2        // all of it behind it: not drawn

extern uint8_t end_x0, end_y0;  // the player on screen when the pull starts
extern uint8_t end_x, end_y;    // ... at the frame given to end_pull_at

uint8_t end_pull_at(uint8_t f) BANKED;
const uint8_t *end_pull_image(const uint8_t *src, uint8_t bank, uint8_t f, uint8_t flipx) BANKED;

#endif
