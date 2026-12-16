#ifndef SGB_MENU_H
#define SGB_MENU_H

#include <gb/gb.h>
#include <stdint.h>

// The menus' colours on a Super Game Boy (src/sgb_menu.c, tools/sgb_menus.py), like the GBC ones as
// far as 4 palettes a screen go. Everything here does nothing on other consoles.
enum {
    SGB_M_TITLE,      // arg: the rainbow's colour index (0..127)
    SGB_M_BOX,        // the title with its help box open; arg: the same
    SGB_M_LEVELS,     // arg: the level
    SGB_M_SETTINGS,
    SGB_M_WIPE,       // the settings with the wipe box open
    SGB_M_EXTRA,      // arg: the faces' colours (sgb_faces)
    SGB_M_ICON,       // arg: player 1's colour
    SGB_M_MUSIC,      // arg: the active section
    SGB_M_INTRO,
    SGB_M_HOWTO,
    SGB_M_CREDITS     // arg: the page
};

// The palettes and maps into the SGB's memory (sgb_init, at boot, before the interrupts)
void sgb_menu_load(void) BANKED;
// The colours of menu m. Loading (the screen black): also its DMG palettes, fade_from_black shows all.
// Shown already: the colours change within a few frames, sgb_frame() (sgb.h) once a frame sends them.
void sgb_menu(uint8_t m, uint8_t arg) BANKED;
void sgb_menu_update(void) BANKED;       // (sgb_update)
void sgb_menu_black(void) BANKED;        // every colour black, the whole screen palette 0
// fade.c: 1 = a menu with SGB colours, the fade is done
uint8_t sgb_menu_fade_in(void) BANKED;
uint8_t sgb_menu_fade_out(void) BANKED;
// n BG tiles from first on, for the SGB's shades
#define SGB_T_3TO2  0u     // the pixels of colour 3 turned into 2, and so on
#define SGB_T_2TO3  1u
#define SGB_T_ONLY3 2u     // only those of colour 3 stay (letters without their shadow)
void sgb_fix_tiles(uint8_t first, uint8_t n, uint8_t how) BANKED;

// The icon kit's row of colours: 3 tiles from first on, 7 squares from (x, y) on
void sgb_swatches(uint8_t first, uint8_t x, uint8_t y) BANKED;

// The extra levels' faces: n (4 at most) difficulties on the screen share the 2 colours that suit them
// best. Returns the menu's arg, each face's colour number (1 or 2) in body
uint8_t sgb_faces(const uint8_t *diff, uint8_t n, uint8_t *body) BANKED;

#endif
