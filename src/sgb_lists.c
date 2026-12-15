#pragma bank 255
// The level select's and the extra levels' own graphics on a Super Game Boy (tools/sgb_art.py draws
// them, include/sgb_art.h)

#include <gb/gb.h>
#include <string.h>
#include "sgb_art.h"
#include "gameplay.h"
#include "graphics/sgb_lists_art.h"

BANKREF(sgb_lists)

extern const unsigned char FontPusab[];              // (bank 0)

static void put_tiles(const uint8_t *p) {
    while (p[1]) {
        uint8_t n = p[1];
        set_bkg_data(p[0], n, p + 2);
        p += ((uint16_t)n << 4) + 2u;
    }
}

static void uniform(uint8_t t, uint8_t lo, uint8_t hi, uint8_t last_black) {
    uint8_t b[16];
    for (uint8_t i = 0; i < 16u; i += 2u) { b[i] = lo; b[i + 1u] = hi; }
    if (last_black) b[14] = b[15] = 0;
    set_bkg_data(t, 1, b);
}

void sgb_levels_load(void) BANKED {
    uint8_t b[16];
    put_tiles(levels_tiles);
    set_bkg_tiles(0, 0, 20, 18, levels_map);
    fill_bkg_rect(20, 14, 12, 1, SGB_LV_BAR2);       // (the row scrolls)
    for (uint8_t t = 0; t < 39u; t++) {              // the box colour 0, the letters 2
        const uint8_t *s = FontPusab + ((uint16_t)t << 4);
        for (uint8_t i = 0; i < 16u; i += 2u) { b[i] = 0; b[i + 1u] = s[i + 1u]; }
        set_bkg_data((uint8_t)(FONT_PUSAB_START + t), 1, b);
    }
    for (uint8_t t = 0x70; t < 0x72u; t++) {         // the coins (state_new_menu_select.c) on it
        get_bkg_data(t, 1, b);
        for (uint8_t i = 0; i < 16u; i += 2u) b[i] &= b[i + 1u];
        set_bkg_data(t, 1, b);
    }
}

// The letters (colour 3) on the two rows' colours and, for the counter, colour 2 on black. They come
// from the loaded font: it has the 4 extra letters too
void sgb_extra_load(void) BANKED {
    uint8_t s[16], b[16], i;
    for (uint8_t t = 0; t < 43u; t++) {
        get_bkg_data((uint8_t)(SGB_EX_FONT + t), 1, s);
        for (i = 0; i < 16u; i += 2u) {
            uint8_t w = s[i] & s[i + 1u];
            s[i] = w;                                // the letter's pixels
            b[i] = w; b[i + 1u] = 0xFF;
        }
        set_bkg_data((uint8_t)(SGB_EX_SEL + t), 1, b);
        if (t && t < 13u) {
            for (i = 0; i < 16u; i += 2u) { b[i] = 0; b[i + 1u] = s[i]; }
            set_bkg_data((uint8_t)(SGB_EX_NUM + t - 1u), 1, b);
        }
        for (i = 0; i < 16u; i += 2u) { b[i] = 0xFF; b[i + 1u] = s[i]; }
        set_bkg_data((uint8_t)(SGB_EX_FONT + t), 1, b);
    }
    put_tiles(extra_tiles);
    set_bkg_tiles(0, 0, 20, 18, extra_map);
    static const uint8_t cursor[16] = { 0, 0, 0xE0, 0xF0, 0xF8, 0xFC, 0xFE, 0xFE, 0xFE, 0xFE, 0xFC, 0xF8, 0xF0, 0xE0, 0, 0 };
    for (uint8_t t = 0; t < 2u; t++) {
        for (i = 0; i < 8u; i++) { b[i << 1] = cursor[(uint8_t)(t << 3) + i]; b[(uint8_t)(i << 1) + 1u] = 0xFF; }
        set_bkg_data((uint8_t)(SGB_EX_CURSOR + t), 1, b);
    }
    uniform(SGB_EX_FACE, 0xFF, 0xFF, 0);
    uniform(SGB_EX_ROW, 0xFF, 0, 0);
    uniform(SGB_EX_ROWSEL, 0, 0xFF, 0);
    uniform(SGB_EX_GAP, 0xFF, 0, 1);
    uniform(SGB_EX_GAPSEL, 0, 0xFF, 1);
}

void sgb_face(uint8_t first, uint8_t diff, uint8_t body, uint8_t eyes) BANKED {
    uint8_t b[16];
    const uint8_t *s = faces + ((uint16_t)diff << 6);
    for (uint8_t t = 0; t < 4u; t++, s += 16) {
        for (uint8_t i = 0; i < 16u; i += 2u) {      // in the data: 1 the body, 2 white, 3 black
            uint8_t k = s[i] & s[i + 1u], w = s[i + 1u] & (uint8_t)~k, c = s[i] & (uint8_t)~k;
            if (!eyes) { c |= w; w = 0; }
            b[i] = k | ((body == 1u) ? c : 0u);
            b[i + 1u] = k | w | ((body == 1u) ? 0u : c);
        }
        set_sprite_data((uint8_t)(first + t), 1, b);
    }
}
