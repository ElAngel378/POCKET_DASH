#ifndef SGB_BORDER_H
#define SGB_BORDER_H

#include <gb/gb.h>
#include <stdint.h>

// The Super Game Boy border (src/sgb_border.c, tools/sgb_border.py), with a bar and coins below the screen.
// It travels through the screen: every SGB colour must be black, and tiles 128..383 and the 0x9800 map are 0
// afterwards (~0.4 s; the LCD stays on / off as it was). Nothing on other consoles.
#define SGB_BORDER_TOTAL 0xFFu    // the average best of all levels and all the coins
void sgb_border_load(void) BANKED;            // at boot, after the save: all of it, the total
void sgb_border_show(uint8_t level) BANKED;   // that level's best and coins, or the total

#endif
