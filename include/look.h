#ifndef LOOK_H
#define LOOK_H

#include <stdint.h>
#include <gb/gb.h>

// The player's look in this attempt (src/look.c): what the icon select menu has chosen (selected_*,
// save_manager.h), with a random one for each part set to LOOK_RANDOM there
#define LOOK_RANDOM 0xFFu

extern uint8_t look_icon;
extern uint8_t look_1, look_2;   // primary, secondary: CGB colours, DMG shades (SGB: primary a colour)

// Is the primary (or the secondary) colour one of the icon kit's colours here, not a DMG shade?
#define LOOK_COLOUR_1() (_cpu == CGB_TYPE || sgb_present)

// A new attempt: the look for it, and the sprite palette (CGB)
void look_new(void) BANKED;
// Player colours of look_1 / look_2: sprite palette 0, the background decorations
void look_palette(void) BANKED;
// The parts that are not random, for the menu; step: the random colours move on to the next one
void look_menu(uint8_t step) BANKED;

#endif
