#ifndef SAVE_MANAGER_H
#define SAVE_MANAGER_H

#include <stdint.h>
#include <gbdk/platform.h>

// Save slots (each level has one: its "Save slot" map property, level_save_slot[]), room for more
// levels than fit in the ROM: changing this changes the save layout (see SAVE_VERSION) and
// tools/build_levels.py NUM_SAVE_SLOTS
#define NUM_SAVE_LEVELS 64
// The first slots are also in WRAM, the arrays below; the others only in SRAM (WRAM is full):
// saved_level_progress / saved_level_coins / record_level_* reach any slot
#define NUM_RAM_SAVE_LEVELS 16

extern uint8_t level_progress_normal[NUM_RAM_SAVE_LEVELS];
extern uint8_t level_progress_practice[NUM_RAM_SAVE_LEVELS];
// Famidash secret coins: bit 0/1/2 = coin 1/2/3 collected in a completed run
extern uint8_t level_coins[NUM_RAM_SAVE_LEVELS];

// The icon select menu's choices. LOOK_RANDOM (look.h): another one every attempt
extern uint8_t selected_icon;
extern uint8_t selected_color_primary;
extern uint8_t selected_color_secondary;
extern uint8_t selected_dmg_primary;     // DMG shades of the player (0 white .. 3 black)
extern uint8_t selected_dmg_secondary;

void init_save_system(void) BANKED;
// Percent / coins of save slot `slot` (any slot)
uint8_t saved_level_progress(uint8_t slot, uint8_t is_practice) BANKED;
uint8_t saved_level_coins(uint8_t slot) BANKED;
// SETTINGS -> WIPE SAVE: every slot's progress and coins / the settings, icon and colours back to
// the defaults / the whole save (takes effect at the next boot: reset() after it)
void clear_all_level_saves(void) BANKED;
void clear_settings(void) BANKED;
void clear_whole_save(void) BANKED;
void save_game_data(void) BANKED;
uint8_t dmg_look_saved(void) BANKED;         // DMG LOOK (dmg_look.h): not 0 when it is on
void dmg_look_save(uint8_t on) BANKED;
void record_level_progress(uint8_t level_idx, uint8_t pct, uint8_t is_practice) BANKED;
void record_level_coins(uint8_t level_idx, uint8_t coins) BANKED;
void record_level_progress_from_cam(uint8_t level_idx, uint16_t cam_x, uint16_t max_x, uint8_t is_practice) BANKED;

#endif // SAVE_MANAGER_H
