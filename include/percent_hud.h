#ifndef PERCENT_HUD_H
#define PERCENT_HUD_H

#include <gb/gb.h>
#include <stdint.h>

// Level progress "NN%" at the top centre of the screen (setting SHOW %).
// Uses OAM slots 0..3 (the first sprites of a scanline always get drawn);
// player and level sprites start at PERCENT_HUD_OAM.
#define PERCENT_HUD_OAM 4

void percent_hud_load_tiles(void) BANKED;
void percent_hud_reset(uint16_t max_scroll_px) BANKED;
void percent_hud_update(uint16_t cam_px) BANKED;
void percent_hud_hide(void) BANKED;
// Level end reached (end animation starts): show 100%
void percent_hud_complete(void) BANKED;

// "ATTEMPT N" text at the level start (percent_hud.c). Its glyph tiles are reloaded with the
// % digits (percent_hud_load_tiles) and by attempt_text_load_tiles after the pause menu.
extern uint16_t attempt_count;
void attempt_text_load_tiles(void) BANKED;
void attempt_text_start(uint8_t show, uint16_t scroll_x, uint16_t cam_y) BANKED;
void attempt_text_hide(void) BANKED;
uint8_t attempt_text_draw(uint8_t oam, uint16_t scroll_x, uint16_t cam_y) BANKED;

// A death: saves the run and shows it, "NEW BEST NN%" over the death effect included
uint8_t death_show(uint8_t idx, uint8_t x, uint8_t y, uint8_t scx, uint8_t practice) BANKED;
extern uint8_t new_best;                      // the new best percent, 0: none
uint8_t new_best_draw(uint8_t f) BANKED;      // (death_effect.c)
#define NEW_BEST_END 0xFFu                     // f once the sprites are gone: its palette back
#define NEW_BEST_FRAMES 84                    // how long it stays, the death effect's frames included

#endif
