#ifndef TRAIL_H
#define TRAIL_H

#include <gb/gb.h>
#include <stdint.h>

// The small squares the player leaves behind, like Geometry Dash's (src/trail.c).
// A frame whose work ends after this line has no time for them (gameplay.c): they are not shown
#define TRAIL_LY 116u

// No particle left (a level or an attempt starts)
void trail_reset(void) BANKED;
// A frame: new ones from the player at (px, py) on screen, and all drawn from OAM slot oam on. Called
// at the end of the frame's work: they only get the slots and the time the rest left. Returns the next free slot.
uint8_t trail_draw(uint8_t oam, uint8_t px, uint8_t py, uint8_t cam_y) BANKED;

#endif
