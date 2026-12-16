#ifndef SGB_H
#define SGB_H

#include <stdint.h>
#include <gbdk/platform.h>

// Super Game Boy: 1 on an SGB / SGB2 (set by sgb_init), 0 on every other console.
extern uint8_t sgb_present;

// Boot only (before the timer interrupt and the joypad reads: the packets go out through the joypad
// register): detects the SGB, then loads the menus' colours into it (sgb_menu.h). Does nothing elsewhere.
void sgb_init(void) BANKED;

// Colors of the screen (SGB palette 0, the one every tile uses): c0 is the lightest shade (BGP
// color 0), c3 the darkest, each a 15 bit RGB value (RGB8() in gb/cgb.h). No-op unless sgb_present.
void sgb_set_palette(uint16_t c0, uint16_t c1, uint16_t c2, uint16_t c3) BANKED;

// The level's SGB colours: one palette for the whole screen (the SNES colours regions, not tiles), the
// CGB level palette's sky, with black, white and player 1's colour from the icon kit (the tiles: tools/compose.py
// sgb_tiles). On SGB the DMG theme stays bg_pals[1] (the gradient setting does
// nothing, like on CGB) and the colour triggers change these instead. color_id is the background
// colour id (the colour triggers' ids). The packet goes out later, sgb_frame() (once per frame while
// playing), or at once with sgb_flush(). No-ops unless sgb_present.
void sgb_set_sky(uint8_t color_id) BANKED;
void sgb_flush(void) BANKED;
// A colour trigger: the same over its fade time (FAMIDASH_FADE_*, famidash_bg.h), in sgb_frame()
void sgb_fade_sky(uint8_t color_id, uint8_t time) BANKED;
// A level was left: black, until the menu fades in with its colours (sgb_menu.h)
void sgb_leave_level(void) BANKED;
void sgb_update(void) BANKED;
// The pause menu's colours, not on CGB: 1 a pause starts, 0 it ends (the caller restores the registers)
void dmg_pause_colours(uint8_t on) BANKED;
void sgb_saw_src(void) BANKED;   // bg_saw_src / bg_saw_bank: the same tile of the SGB's saws (sgb_level.c)
void sgb_send_packet(const uint8_t *pkt) BANKED;   // 16 bytes in RAM; sgb_gap then says when the next may go

extern uint8_t sgb_pending;   // a palette waits to be sent (1) or fades (2)
extern uint8_t sgb_sky_id;    // the sky colour id the level has now (practice checkpoints keep it)
extern uint8_t sgb_in_level;  // 1: a level, 2 / 3: a menu with SGB colours (sgb_menu.c), 0: black
extern uint8_t sgb_gap;
// the level's sky is near black (set with the palette it goes out with) and the player's colour is
// dark too: it gets a white outline
extern uint8_t sgb_dark_sky;

// Once per frame in the level and the menus that change colour: counts the gap down, sends a waiting palette
inline static void sgb_frame(void) {
  if (sgb_pending || sgb_gap) sgb_update();
}

#endif // SGB_H
