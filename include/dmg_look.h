#ifndef DMG_LOOK_H
#define DMG_LOOK_H

#include <stdint.h>
#include <gb/gb.h>

// The DMG LOOK setting: the plain Game Boy version on an SGB or a GBC. It is one bit in the save, read at
// boot (main.c), so changing it restarts the game. With it on _cpu says DMG and sgb_present is 0: the
// whole game takes its DMG paths, at the DMG's speed. Off, none of this runs.
//
// A GBC stays in its color mode, where BGP / OBP0 / OBP1 can be written and read but change nothing:
// DMG_LOOK_SYNC() after a write turns them into greys in BG palette 0 and sprite palettes 0 (OBP0) and
// 1 (OBP1). So a sprite for OBP1 needs S_PALETTE | 1 (a DMG ignores the 1); in a level dmg_look_oam()
// sets it, as its tables have the GBC's palettes and VRAM banks in them.

// A GBC's hardware, whatever _cpu says (VRAM bank 0 set, as always on the DMG paths): a DMG reads 0xFF
#define GBC_HARDWARE() (VBK_REG == 0xFEu)
// 1: the DMG look is on, on a GBC (not on an SGB, where the registers work)
#define DMG_LOOK_GBC() (GBC_HARDWARE() && _cpu != CGB_TYPE)

// sgb_in_level with the DMG look on an SGB: only the border is left. The total on it / a level's best
#define SGB_DMG_TOTAL 4u
#define SGB_DMG_LEVEL 5u

void dmg_look_boot(void) BANKED;     // boot, with the setting on, before anything looks at _cpu
void dmg_look_sync(void) BANKED;     // BGP, OBP0, OBP1 -> the GBC's palettes
void dmg_look_oam(void) BANKED;      // shadow_OAM: each sprite's palette from its S_PALETTE bit
void dmg_look_write(void);           // the same as sync for the VBlank handler (its bank switched in)
BANKREF_EXTERN(dmg_look)
#define DMG_LOOK_SYNC() do { if (DMG_LOOK_GBC()) dmg_look_sync(); } while (0)

uint8_t dmg_look_on(void) BANKED;    // 1 / 0; 0xFF: a plain DMG, there is no choice
void dmg_look_restart(void) BANKED;  // reset(), as the console it is

#endif // DMG_LOOK_H
