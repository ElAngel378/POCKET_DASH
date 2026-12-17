#pragma bank 255

// The player's look in an attempt: look.h

#include <gb/gb.h>
#include <gb/cgb.h>
#include "look.h"
#include "save_manager.h"
#include "icon_catalog.h"
#include "famidash_bg.h"
#include "fade.h"
#include "sgb.h"

uint8_t look_icon, look_1, look_2;

#define DMG_SHADES 3u   // random ones: white, light, dark grey (black is the outline)

// 0 .. n - 1, but not a or b
static uint8_t pick(uint16_t *r, uint8_t n, uint8_t a, uint8_t b) {
    uint8_t v;
    do {
        *r = *r * 25173u + 13849u;
        v = (uint8_t)(((uint16_t)(uint8_t)(*r >> 8) * n) >> 8);
    } while (v == a || v == b);
    return v;
}

void look_new(void) BANKED {
    uint16_t r = ((uint16_t)DIV_REG << 8) ^ sys_time;   // (when the player died or pressed a button)
    uint8_t cgb = (_cpu == CGB_TYPE), col1 = LOOK_COLOUR_1();
    uint8_t s1 = col1 ? selected_color_primary : selected_dmg_primary;
    uint8_t s2 = cgb ? selected_color_secondary : selected_dmg_secondary;
    // never the same icon or primary colour twice in a row, nor the two colours the same
    // (SGB: the primary colour is shade 2)
    look_icon = (selected_icon == LOOK_RANDOM) ? pick(&r, NUM_CUBE_ICONS, look_icon, LOOK_RANDOM) : selected_icon;
    look_1 = (s1 != LOOK_RANDOM) ? s1
           : col1 ? pick(&r, NUM_PALETTE_COLORS, look_1, cgb ? s2 : LOOK_RANDOM)
                  : pick(&r, DMG_SHADES, s2, LOOK_RANDOM);
    look_2 = (s2 != LOOK_RANDOM) ? s2
           : cgb ? pick(&r, NUM_PALETTE_COLORS, look_1, LOOK_RANDOM)
                 : pick(&r, DMG_SHADES, sgb_present ? 2u : look_1, LOOK_RANDOM);
    look_palette();
}

void look_palette(void) BANKED {
    if (_cpu != CGB_TYPE) return;
    palette_color_t p[4];
    p[0] = RGB8(255, 255, 255);
    p[1] = icon_color(look_2);
    p[2] = icon_color(look_1);
    p[3] = RGB8(0, 0, 0);
    fade_set_sprite_palette(0, 1, p);
    famidash_set_bg_accent(p[2], p[1]);   // the background decorations too
}

static uint8_t next(uint8_t v, uint8_t n, uint8_t not) {
    do {
        if (++v >= n) v = 0;
    } while (v == not);
    return v;
}

void look_menu(uint8_t step) BANKED {
    uint8_t cgb = (_cpu == CGB_TYPE), col1 = LOOK_COLOUR_1();
    uint8_t s1 = col1 ? selected_color_primary : selected_dmg_primary;
    uint8_t s2 = cgb ? selected_color_secondary : selected_dmg_secondary;
    uint8_t n1 = col1 ? NUM_PALETTE_COLORS : DMG_SHADES, n2 = cgb ? NUM_PALETTE_COLORS : DMG_SHADES;
    if (s1 != LOOK_RANDOM) look_1 = s1;
    if (s2 != LOOK_RANDOM) look_2 = s2;
    // (a shade left from the other console's colours, or the two the same)
    if (s1 == LOOK_RANDOM && (step || look_1 >= n1)) look_1 = next(look_1, n1, (sgb_present && !cgb) ? LOOK_RANDOM : look_2);
    if (s2 == LOOK_RANDOM && (step || look_2 >= n2)) look_2 = next(look_2, n2, (sgb_present && !cgb) ? 2u : look_1);
}
