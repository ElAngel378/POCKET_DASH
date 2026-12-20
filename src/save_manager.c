#pragma bank 23

#include "save_manager.h"
#include <gb/gb.h>
#include "stats.h"

BANKREF(save_manager)

#define SRAM_BASE_ADDR ((volatile uint8_t *)0xA000)
#define SAVE_MAGIC_0 'P'
#define SAVE_MAGIC_1 'D'
#define SAVE_MAGIC_2 'S'
#define SAVE_MAGIC_3 'H'
#define SAVE_VERSION 13
// Level count of the version 3 layout (progress arrays were 11 entries long)
#define V3_NUM_SAVE_LEVELS 11
#define NUM_SETTINGS_BYTES 6
// Levels of the version 1..10 layouts (progress / coins arrays of 16 entries); version 11 puts the
// slots after them (V10_SAVE_LEVELS..NUM_SAVE_LEVELS - 1) at the end
#define V10_SAVE_LEVELS 16

#include "settings.h"
#include "icon_catalog.h"
#include "look.h"

// (no initializers: they would take bank 0 ROM; init_save_system sets them at boot)
uint8_t level_progress_normal[NUM_RAM_SAVE_LEVELS];
uint8_t level_progress_practice[NUM_RAM_SAVE_LEVELS];
uint8_t level_coins[NUM_RAM_SAVE_LEVELS];

uint8_t selected_icon = 0;
uint8_t selected_color_primary = 0;
uint8_t selected_color_secondary = 1;
uint8_t selected_dmg_primary = 2;     // DMG shades (0 white .. 3 black): the original cube's
uint8_t selected_dmg_secondary = 1;

// Version 4 layout: progress normal[N], practice[N], settings[6], coins[N], checksum
#define V4_COINS_OFS (5 + V10_SAVE_LEVELS * 2 + NUM_SETTINGS_BYTES)
#define V4_DATA_LEN  (V10_SAVE_LEVELS * 3 + NUM_SETTINGS_BYTES)
// Version 5: version 4 + one more settings byte (SHOW %) before the checksum
#define V5_SHOW_PCT_OFS (5 + V4_DATA_LEN)
#define V5_DATA_LEN  (V4_DATA_LEN + 1)
// Version 6: version 5 + SHIP CAM
#define V6_SHIP_CAM_OFS (5 + V5_DATA_LEN)
#define V6_DATA_LEN  (V5_DATA_LEN + 1)
// Version 7: version 6 + AUTO CP
#define V7_AUTO_CP_OFS (5 + V6_DATA_LEN)
#define V7_DATA_LEN  (V6_DATA_LEN + 1)
// Version 8: version 7 + 3 customization bytes (selected_icon, selected_color_primary, selected_color_secondary)
#define V8_ICON_OFS  (5 + V7_DATA_LEN)
#define V8_COL1_OFS  (V8_ICON_OFS + 1)
#define V8_COL2_OFS  (V8_ICON_OFS + 2)
#define V8_DATA_LEN  (V7_DATA_LEN + 3)
// Version 9: version 8 + 2 bytes: DMG primary / secondary shade. Icon numbers changed (Famidash
// icons): a version 8 icon is reset to the original cube.
#define V9_DMG1_OFS  (5 + V8_DATA_LEN)
#define V9_DMG2_OFS  (V9_DMG1_OFS + 1)
#define V9_DATA_LEN  (V8_DATA_LEN + 2)
// Version 10: version 9 + 1 byte, once the FURNACE test setting (always written 0); now CUBE CAM
#define V10_FURNACE_OFS (5 + V9_DATA_LEN)
#define V10_DATA_LEN (V9_DATA_LEN + 1)
// Version 11: version 10 + the progress normal, practice and coins of the slots after the first
// V10_SAVE_LEVELS (the extra levels). Those are only in SRAM (WRAM is full): read and written
// there by the functions below, kept as they are by save_game_data.
#if V10_SAVE_LEVELS != NUM_RAM_SAVE_LEVELS
#error the version 1..10 slots are the ones in WRAM
#endif
#define V11_SAVE_LEVELS 24
#define V11_MORE (V11_SAVE_LEVELS - V10_SAVE_LEVELS)
#define V11_NORMAL_OFS   (5 + V10_DATA_LEN)
#define V11_PRACTICE_OFS (V11_NORMAL_OFS + V11_MORE)
#define V11_COINS_OFS    (V11_PRACTICE_OFS + V11_MORE)
#define V11_DATA_LEN (V10_DATA_LEN + V11_MORE * 3)
// Version 12: the version 11 layout. Clubstep moved to the main levels: its slot went from 20
// (SRAM only) to 15 (WRAM; before, Madness's, a removed level). Older saves: slot 20 -> 15.
#define V12_CLUBSTEP_OLD_SLOT 20
#define V12_CLUBSTEP_SLOT     15
// Version 13: the version 12 layout, and further into the SRAM a block of its own (normal, practice
// and coins of the slots V11_SAVE_LEVELS.. , then a checksum: calc_checksum counts up to 255 bytes)
#define V13_MORE (NUM_SAVE_LEVELS - V11_SAVE_LEVELS)
#define V13_OFS  0x100
#define V13_DATA_LEN (V13_MORE * 3)
#if V13_DATA_LEN > 255
#error calc_checksum counts up to 255 bytes
#endif
// The three values of a slot
#define SLOT_NORMAL   0
#define SLOT_PRACTICE 1
#define SLOT_COINS    2

uint8_t setting_music_enabled   = 1;
uint8_t setting_sfx_enabled     = 1;
uint8_t setting_dmg_gradient    = 0;
uint8_t setting_dmg_30fps       = 0;
uint8_t setting_show_bg_enabled = 1;
uint8_t setting_parallax_enabled = 1;
uint8_t setting_effects_enabled = 1;
uint8_t setting_show_percent    = 1;
uint8_t setting_trail           = 1;   // saved the other way round in bit 1 of the effects byte
uint8_t setting_old_ship_cam    = 0;
uint8_t setting_cube_cam        = 0;   // saved in the version 10 byte (once FURNACE)
uint8_t setting_auto_checkpoints = 1;
uint8_t setting_bg_shades        = 1;   // saved in bit 2 of the gradient / 30 FPS byte
uint8_t setting_bg_stripes       = 0;   // saved in bits 3, 4 of that byte (0 off, 1 A, 2 B)
uint8_t setting_bold_spikes      = 0;   // saved in bit 6 of that byte
uint8_t setting_flip_ab          = 0;   // saved in bit 5 of that byte
uint8_t setting_music_fix        = 0;   // saved in bit 2 of the effects byte

static uint8_t calc_checksum(const uint8_t *data, uint8_t len) {
    uint8_t sum = 0x5A;
    for (uint8_t i = 0; i < len; i++) {
        sum = (uint8_t)(sum + data[i] + (uint8_t)(i * 7));
    }
    return sum;
}

#define V13_CHECKSUM(sram) calc_checksum((const uint8_t *)&(sram)[V13_OFS], V13_DATA_LEN)

// The version 13 block of a save without it: all 0
static void clear_v13_slots(volatile uint8_t *sram) {
    volatile uint8_t *p = sram + V13_OFS;   // (sram[V13_OFS + k] miscompiles: SDCC 4.5 loses the high byte)
    for (uint8_t k = 0; k < V13_DATA_LEN; k++) *p++ = 0;
    sram[V13_OFS + V13_DATA_LEN] = V13_CHECKSUM(sram);
}

// Every slot that is only in SRAM, and the statistics (stats.h): all 0
static void clear_extra_slots(volatile uint8_t *sram) {
    for (uint8_t k = 0; k < V11_MORE * 3; k++) sram[V11_NORMAL_OFS + k] = 0;
    clear_v13_slots(sram);
    volatile uint8_t *p = sram + STATS_OFS;
    for (uint16_t k = STATS_LEN; k; k--) *p++ = 0;
}

// A save older than version 12: Clubstep's slot 20 (version 11) to 15, Madness's progress there
// dropped
static void move_clubstep_slot(volatile uint8_t *sram, uint8_t v11) {
    uint8_t k = V12_CLUBSTEP_OLD_SLOT - V10_SAVE_LEVELS;
    level_progress_normal[V12_CLUBSTEP_SLOT] = v11 ? sram[V11_NORMAL_OFS + k] : 0;
    level_progress_practice[V12_CLUBSTEP_SLOT] = v11 ? sram[V11_PRACTICE_OFS + k] : 0;
    level_coins[V12_CLUBSTEP_SLOT] = v11 ? (sram[V11_COINS_OFS + k] & 7) : 0;
    if (level_progress_normal[V12_CLUBSTEP_SLOT] > 100) level_progress_normal[V12_CLUBSTEP_SLOT] = 100;
    if (level_progress_practice[V12_CLUBSTEP_SLOT] > 100) level_progress_practice[V12_CLUBSTEP_SLOT] = 100;
    sram[V11_NORMAL_OFS + k] = 0;
    sram[V11_PRACTICE_OFS + k] = 0;
    sram[V11_COINS_OFS + k] = 0;
}

// Slots NUM_RAM_SAVE_LEVELS.. (only in SRAM): where a value is, reading it and storing it (with
// the checksums)
static volatile uint8_t *extra_addr(uint8_t slot, uint8_t what) {
    if (slot < V11_SAVE_LEVELS)
        return SRAM_BASE_ADDR + V11_NORMAL_OFS + what * V11_MORE + (uint8_t)(slot - NUM_RAM_SAVE_LEVELS);
    return SRAM_BASE_ADDR + V13_OFS + what * V13_MORE + (uint8_t)(slot - V11_SAVE_LEVELS);
}
static uint8_t extra_get(uint8_t slot, uint8_t what) {
    ENABLE_RAM;
    uint8_t v = *extra_addr(slot, what);
    DISABLE_RAM;
    return v;
}
static void extra_set(uint8_t slot, uint8_t what, uint8_t v) {
    ENABLE_RAM;
    volatile uint8_t *sram = SRAM_BASE_ADDR;
    *extra_addr(slot, what) = v;
    sram[5 + V11_DATA_LEN] = calc_checksum((const uint8_t *)&sram[5], V11_DATA_LEN);
    sram[V13_OFS + V13_DATA_LEN] = V13_CHECKSUM(sram);
    DISABLE_RAM;
}

uint8_t saved_level_coins(uint8_t slot) BANKED {
    if (slot < NUM_RAM_SAVE_LEVELS) return level_coins[slot];
    if (slot < NUM_SAVE_LEVELS) return extra_get(slot, SLOT_COINS) & 7;
    return 0;
}

uint8_t saved_level_progress(uint8_t slot, uint8_t is_practice) BANKED {
    if (slot < NUM_RAM_SAVE_LEVELS) return is_practice ? level_progress_practice[slot] : level_progress_normal[slot];
    if (slot < NUM_SAVE_LEVELS) return extra_get(slot, is_practice ? SLOT_PRACTICE : SLOT_NORMAL);
    return 0;
}

// The settings, icon and colours of a first boot
static void default_settings(void) {
    setting_music_enabled   = 1;
    setting_sfx_enabled     = 1;
    setting_dmg_gradient    = 0;
    setting_dmg_30fps       = 0;
    setting_show_bg_enabled = 1;
    setting_parallax_enabled = 1;
    setting_effects_enabled = 1;
    setting_show_percent    = 1;
    setting_trail           = 1;
    setting_old_ship_cam    = 0;
    setting_cube_cam        = 0;
    setting_auto_checkpoints = 1;
    setting_bg_shades       = 1;
    setting_bg_stripes      = 0;
    setting_flip_ab         = 0;
    setting_bold_spikes     = 0;
    setting_music_fix       = 0;
    selected_icon           = 0;
    selected_color_primary  = 0;
    selected_color_secondary = 1;
    selected_dmg_primary    = 2;
    selected_dmg_secondary  = 1;
}

void clear_settings(void) BANKED {
    default_settings();
    save_game_data();
}

// No signature: init_save_system starts a new save
void clear_whole_save(void) BANKED {
    ENABLE_RAM;
    SRAM_BASE_ADDR[0] = 0;
    DISABLE_RAM;
}

void clear_all_level_saves(void) BANKED {
    for (uint8_t i = 0; i < NUM_RAM_SAVE_LEVELS; i++) {
        level_progress_normal[i] = 0;
        level_progress_practice[i] = 0;
        level_coins[i] = 0;
    }
    ENABLE_RAM;
    clear_extra_slots(SRAM_BASE_ADDR);
    DISABLE_RAM;
    save_game_data();
}

void init_save_system(void) BANKED {
    ENABLE_RAM;
    volatile uint8_t *sram = SRAM_BASE_ADDR;

    // Check magic signature and version
    if (sram[0] == SAVE_MAGIC_0 && sram[1] == SAVE_MAGIC_1 &&
        sram[2] == SAVE_MAGIC_2 && sram[3] == SAVE_MAGIC_3) {

        if (sram[4] == 13 || sram[4] == 12 || sram[4] == 11 || sram[4] == 10 || sram[4] == 9 || sram[4] == 8 || sram[4] == 7 || sram[4] == 6 || sram[4] == 5 || sram[4] == 4) {
            uint8_t v5 = (sram[4] >= 5);
            uint8_t v6 = (sram[4] >= 6);
            uint8_t v7 = (sram[4] >= 7);
            uint8_t v8 = (sram[4] >= 8);
            uint8_t v9 = (sram[4] >= 9);
            uint8_t v10 = (sram[4] >= 10);
            uint8_t v11 = (sram[4] >= 11);
            uint8_t v12 = (sram[4] >= 12);
            uint8_t v13 = (sram[4] == 13);
            uint8_t len = v11 ? V11_DATA_LEN : v10 ? V10_DATA_LEN : v9 ? V9_DATA_LEN : v8 ? V8_DATA_LEN : (v7 ? V7_DATA_LEN : (v6 ? V6_DATA_LEN : (v5 ? V5_DATA_LEN : V4_DATA_LEN)));
            uint8_t chk = calc_checksum((const uint8_t *)&sram[5], len);
            if (sram[5 + len] == chk) {
                for (uint8_t i = 0; i < V10_SAVE_LEVELS; i++) {
                    level_coins[i] = sram[V4_COINS_OFS + i] & 7;
                    level_progress_normal[i] = sram[5 + i];
                    level_progress_practice[i] = sram[5 + V10_SAVE_LEVELS + i];
                    if (level_progress_normal[i] > 100) level_progress_normal[i] = 100;
                    if (level_progress_practice[i] > 100) level_progress_practice[i] = 100;
                }
                setting_music_enabled    = sram[5 + V10_SAVE_LEVELS * 2 + 0] ? 1 : 0;
                setting_sfx_enabled      = sram[5 + V10_SAVE_LEVELS * 2 + 1] ? 1 : 0;
                setting_dmg_gradient     = sram[5 + V10_SAVE_LEVELS * 2 + 2] & 1u;   // (bit 1: 30 FPS)
                setting_dmg_30fps        = (sram[5 + V10_SAVE_LEVELS * 2 + 2] >> 1) & 1u;
                setting_bg_shades        = (sram[5 + V10_SAVE_LEVELS * 2 + 2] >> 2) & 1u;
                setting_bg_stripes       = (sram[5 + V10_SAVE_LEVELS * 2 + 2] >> 3) & 3u;
                if (setting_bg_stripes > STRIPES_B) setting_bg_stripes = 0;
                if (setting_bg_stripes) setting_bg_shades = 0;   // (no BG MODE has both)
                setting_flip_ab          = (sram[5 + V10_SAVE_LEVELS * 2 + 2] >> 5) & 1u;
                setting_bold_spikes      = (sram[5 + V10_SAVE_LEVELS * 2 + 2] >> 6) & 1u;
                setting_show_bg_enabled  = sram[5 + V10_SAVE_LEVELS * 2 + 3] ? 1 : 0;
                setting_parallax_enabled = sram[5 + V10_SAVE_LEVELS * 2 + 4] ? 1 : 0;
                setting_effects_enabled  = sram[5 + V10_SAVE_LEVELS * 2 + 5] & 1u;
                setting_trail            = (sram[5 + V10_SAVE_LEVELS * 2 + 5] & 2u) ? 0 : 1;
                setting_music_fix        = (sram[5 + V10_SAVE_LEVELS * 2 + 5] >> 2) & 1u;
                setting_show_percent     = v5 ? (sram[V5_SHOW_PCT_OFS] ? 1 : 0) : 1;
                setting_old_ship_cam     = v6 ? (sram[V6_SHIP_CAM_OFS] ? 1 : 0) : 0;
                setting_cube_cam         = v10 ? sram[V10_FURNACE_OFS] : 0;
                if (setting_cube_cam > 2) setting_cube_cam = 0;
                setting_auto_checkpoints = v7 ? (sram[V7_AUTO_CP_OFS] ? 1 : 0) : 1;
                selected_icon            = v9 ? sram[V8_ICON_OFS] : 0;
                selected_color_primary   = v8 ? sram[V8_COL1_OFS] : 0;
                selected_color_secondary = v8 ? sram[V8_COL2_OFS] : 1;
                selected_dmg_primary     = v9 ? sram[V9_DMG1_OFS] : 2;
                selected_dmg_secondary   = v9 ? sram[V9_DMG2_OFS] : 1;
                if (selected_icon >= NUM_CUBE_ICONS && selected_icon != LOOK_RANDOM) selected_icon = 0;
                if (selected_dmg_primary > 3 && selected_dmg_primary != LOOK_RANDOM) selected_dmg_primary = 2;
                if (selected_dmg_secondary > 3 && selected_dmg_secondary != LOOK_RANDOM) selected_dmg_secondary = 1;
                if (selected_color_primary >= 12 && selected_color_primary != LOOK_RANDOM) selected_color_primary = 0;
                if (selected_color_secondary >= 12 && selected_color_secondary != LOOK_RANDOM) selected_color_secondary = 1;
                if (!v12) move_clubstep_slot(sram, v11);
                if (!v11) clear_extra_slots(sram);
                else if (!v13 || sram[V13_OFS + V13_DATA_LEN] != V13_CHECKSUM(sram)) clear_v13_slots(sram);
                if (!setting_show_bg_enabled) setting_parallax_enabled = 0;
                DISABLE_RAM;
                if (!v13) save_game_data();   // upgrade to version 13
                return;
            }
        } else if (sram[4] == 3) {
            // Upgrade from Version 3 (11 levels, 6 settings bytes)
            uint8_t chk = calc_checksum((const uint8_t *)&sram[5], V3_NUM_SAVE_LEVELS * 2 + NUM_SETTINGS_BYTES);
            if (sram[5 + V3_NUM_SAVE_LEVELS * 2 + NUM_SETTINGS_BYTES] == chk) {
                for (uint8_t i = 0; i < V3_NUM_SAVE_LEVELS; i++) {
                    level_progress_normal[i] = sram[5 + i];
                    level_progress_practice[i] = sram[5 + V3_NUM_SAVE_LEVELS + i];
                    if (level_progress_normal[i] > 100) level_progress_normal[i] = 100;
                    if (level_progress_practice[i] > 100) level_progress_practice[i] = 100;
                }
                setting_music_enabled    = sram[5 + V3_NUM_SAVE_LEVELS * 2 + 0] ? 1 : 0;
                setting_sfx_enabled      = sram[5 + V3_NUM_SAVE_LEVELS * 2 + 1] ? 1 : 0;
                setting_dmg_gradient     = sram[5 + V3_NUM_SAVE_LEVELS * 2 + 2] ? 1 : 0;
                setting_show_bg_enabled  = sram[5 + V3_NUM_SAVE_LEVELS * 2 + 3] ? 1 : 0;
                setting_parallax_enabled = sram[5 + V3_NUM_SAVE_LEVELS * 2 + 4] ? 1 : 0;
                setting_effects_enabled  = sram[5 + V3_NUM_SAVE_LEVELS * 2 + 5] ? 1 : 0;
                if (!setting_show_bg_enabled) setting_parallax_enabled = 0;
                move_clubstep_slot(sram, 0);
                clear_extra_slots(sram);
                DISABLE_RAM;
                save_game_data();
                return;
            }
        } else if (sram[4] == 2) {
            // Upgrade from Version 2 (5 settings bytes, no SHOW BG)
            uint8_t chk = calc_checksum((const uint8_t *)&sram[5], V10_SAVE_LEVELS * 2 + 5);
            if (sram[5 + V10_SAVE_LEVELS * 2 + 5] == chk) {
                for (uint8_t i = 0; i < V10_SAVE_LEVELS; i++) {
                    level_progress_normal[i] = sram[5 + i];
                    level_progress_practice[i] = sram[5 + V10_SAVE_LEVELS + i];
                    if (level_progress_normal[i] > 100) level_progress_normal[i] = 100;
                    if (level_progress_practice[i] > 100) level_progress_practice[i] = 100;
                }
                setting_music_enabled    = sram[5 + V10_SAVE_LEVELS * 2 + 0] ? 1 : 0;
                setting_sfx_enabled      = sram[5 + V10_SAVE_LEVELS * 2 + 1] ? 1 : 0;
                setting_dmg_gradient     = sram[5 + V10_SAVE_LEVELS * 2 + 2] ? 1 : 0;
                setting_parallax_enabled = sram[5 + V10_SAVE_LEVELS * 2 + 3] ? 1 : 0;
                setting_effects_enabled  = sram[5 + V10_SAVE_LEVELS * 2 + 4] ? 1 : 0;
                setting_show_bg_enabled  = 1;
                move_clubstep_slot(sram, 0);
                clear_extra_slots(sram);
                DISABLE_RAM;
                save_game_data();
                return;
            }
        } else if (sram[4] == 1) {
            // Upgrade from Version 1
            uint8_t chk = calc_checksum((const uint8_t *)&sram[5], V10_SAVE_LEVELS * 2);
            if (sram[5 + V10_SAVE_LEVELS * 2] == chk) {
                for (uint8_t i = 0; i < V10_SAVE_LEVELS; i++) {
                    level_progress_normal[i] = sram[5 + i];
                    level_progress_practice[i] = sram[5 + V10_SAVE_LEVELS + i];
                    if (level_progress_normal[i] > 100) level_progress_normal[i] = 100;
                    if (level_progress_practice[i] > 100) level_progress_practice[i] = 100;
                }
                move_clubstep_slot(sram, 0);
                clear_extra_slots(sram);
                DISABLE_RAM;
                save_game_data();
                return;
            }
        }
    }

    // Default to 0 on first boot or corrupt save
    sram[5 + V10_SAVE_LEVELS * 2 + 2] = 0;   // (DMG LOOK: save_game_data keeps it)
    clear_extra_slots(sram);
    for (uint8_t i = 0; i < NUM_RAM_SAVE_LEVELS; i++) {
        level_progress_normal[i] = 0;
        level_progress_practice[i] = 0;
        level_coins[i] = 0;
    }
    default_settings();
    DISABLE_RAM;
    save_game_data();
}

// DMG LOOK: only in the save (dmg_look.h), bit 7 of the gradient / 30 FPS byte
#define LOOK_OFS (5 + V10_SAVE_LEVELS * 2 + 2)
#define LOOK_BIT 0x80u

// The save's: 0 without one. The main program asks before init_save_system
uint8_t dmg_look_saved(void) BANKED {
    ENABLE_RAM;
    volatile uint8_t *sram = SRAM_BASE_ADDR;
    uint8_t v = 0;
    if (sram[0] == SAVE_MAGIC_0 && sram[1] == SAVE_MAGIC_1 && sram[2] == SAVE_MAGIC_2 && sram[3] == SAVE_MAGIC_3)
        v = sram[LOOK_OFS] & LOOK_BIT;
    DISABLE_RAM;
    return v;
}

void dmg_look_save(uint8_t on) BANKED {
    ENABLE_RAM;
    SRAM_BASE_ADDR[LOOK_OFS] = on ? LOOK_BIT : 0;
    DISABLE_RAM;
    save_game_data();   // (keeps that bit, writes the others)
}

void save_game_data(void) BANKED {
    ENABLE_RAM;
    volatile uint8_t *sram = SRAM_BASE_ADDR;
    uint8_t look = sram[LOOK_OFS] & LOOK_BIT;

    sram[0] = SAVE_MAGIC_0;
    sram[1] = SAVE_MAGIC_1;
    sram[2] = SAVE_MAGIC_2;
    sram[3] = SAVE_MAGIC_3;
    sram[4] = SAVE_VERSION;

    for (uint8_t i = 0; i < V10_SAVE_LEVELS; i++) {
        sram[5 + i] = level_progress_normal[i];
        sram[5 + V10_SAVE_LEVELS + i] = level_progress_practice[i];
    }

    sram[5 + V10_SAVE_LEVELS * 2 + 0] = setting_music_enabled;
    sram[5 + V10_SAVE_LEVELS * 2 + 1] = setting_sfx_enabled;
    sram[5 + V10_SAVE_LEVELS * 2 + 2] = (uint8_t)(setting_dmg_gradient | (setting_dmg_30fps << 1) | (setting_bg_shades << 2) | (setting_bg_stripes << 3) | (setting_flip_ab << 5) | (setting_bold_spikes << 6) | look);
    sram[5 + V10_SAVE_LEVELS * 2 + 3] = setting_show_bg_enabled;
    sram[5 + V10_SAVE_LEVELS * 2 + 4] = setting_parallax_enabled;
    sram[5 + V10_SAVE_LEVELS * 2 + 5] = (uint8_t)(setting_effects_enabled | (setting_trail ? 0u : 2u) | (setting_music_fix << 2));

    for (uint8_t i = 0; i < V10_SAVE_LEVELS; i++) {
        sram[V4_COINS_OFS + i] = level_coins[i];
    }

    sram[V5_SHOW_PCT_OFS] = setting_show_percent;
    sram[V6_SHIP_CAM_OFS] = setting_old_ship_cam;
    sram[V7_AUTO_CP_OFS] = setting_auto_checkpoints;
    sram[V8_ICON_OFS] = selected_icon;
    sram[V8_COL1_OFS] = selected_color_primary;
    sram[V8_COL2_OFS] = selected_color_secondary;
    sram[V9_DMG1_OFS] = selected_dmg_primary;
    sram[V9_DMG2_OFS] = selected_dmg_secondary;
    sram[V10_FURNACE_OFS] = setting_cube_cam;   // CUBE CAM (the old FURNACE byte, always 0 before)
    // (the extra slots, V11_*_OFS, stay as they are in SRAM)
    sram[5 + V11_DATA_LEN] = calc_checksum((const uint8_t *)&sram[5], V11_DATA_LEN);
    DISABLE_RAM;
}

void record_level_progress(uint8_t level_idx, uint8_t pct, uint8_t is_practice) BANKED {
    if (level_idx >= NUM_SAVE_LEVELS) return;
    if (pct > 100) pct = 100;
    if (level_idx >= NUM_RAM_SAVE_LEVELS) {
        uint8_t what = is_practice ? SLOT_PRACTICE : SLOT_NORMAL;
        if (pct > extra_get(level_idx, what)) extra_set(level_idx, what, pct);
        return;
    }

    if (is_practice) {
        if (pct > level_progress_practice[level_idx]) {
            level_progress_practice[level_idx] = pct;
            save_game_data();
        }
    } else {
        if (pct > level_progress_normal[level_idx]) {
            level_progress_normal[level_idx] = pct;
            save_game_data();
        }
    }
}

void record_level_coins(uint8_t level_idx, uint8_t coins) BANKED {
    if (level_idx >= NUM_SAVE_LEVELS) return;
    if (level_idx >= NUM_RAM_SAVE_LEVELS) {
        uint8_t c = extra_get(level_idx, SLOT_COINS);
        if ((c | coins) != c) extra_set(level_idx, SLOT_COINS, c | coins);
        return;
    }
    if ((level_coins[level_idx] | coins) != level_coins[level_idx]) {
        level_coins[level_idx] |= coins;
        save_game_data();
    }
}

void record_level_progress_from_cam(uint8_t level_idx, uint16_t cam_x, uint16_t max_x, uint8_t is_practice) BANKED {
    if (level_idx >= NUM_SAVE_LEVELS) return;
    uint8_t pct;
    if (max_x == 0) pct = 0;
    else if (cam_x >= max_x) pct = 100;
    else {
        uint32_t p = ((uint32_t)cam_x * 100u) / max_x;
        pct = (p > 100u) ? 100u : (uint8_t)p;
    }
    record_level_progress(level_idx, pct, is_practice);
}
