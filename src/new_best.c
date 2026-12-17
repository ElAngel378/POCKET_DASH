#pragma bank 255
// "NEW BEST NN%" over the death effect (play_death_animation) of a run that got further than any
// before: gold letters like LEVEL COMPLETE's (tools/make_new_best_gfx.py), the number in the HUD's
// small font and colours. Its sprite tiles go over the
// ATTEMPT text's and what comes after them (36..71): the respawn loads every sprite tile
// again.

#include <gb/gb.h>
#include <gb/cgb.h>
#include "percent_hud.h"
#include "fade.h"
#include "sgb.h"
#include "graphics/gbc_palettes.h"
#include "graphics/new_best_gfx.h"

extern const unsigned char FontPusab[];

#define NB_TILE    36
#define NB_LETTERS 6            // N E W B S T, then the number's digits and '%'
#define NB_DIGIT0  3            // FontPusab's
#define NB_PERCENT 1
#define NB_LOAD    10           // frames: a glyph each
#define NB_NUMBER  24           // the number comes when the effect's circle has gone (OAM is full until then)
#define NB_Y       38           // OAM y of NEW
#define NB_LINE    15
#define NB_PAL_NUMBER 7         // GBC sprite palettes (7: the HUD's, white)
#define NB_PAL_WORDS  6
#define NB_DROP    7            // frames they take to fall in

uint8_t new_best;
static const uint8_t nb_new[3] = { 0, 1, 2 }, nb_word[4] = { 3, 1, 4, 5 };
static const int8_t nb_drop[NB_DROP] = { -16, -9, -4, 1, 2, 1, 0 };

static uint8_t nb_chars(uint8_t *g) {
    uint8_t n = 0, v = new_best;
    if (v >= 100u) { g[n++] = NB_LETTERS + 1; v -= 100u; }
    if (v >= 10u || n) g[n++] = (uint8_t)(NB_LETTERS + v / 10u);
    g[n++] = (uint8_t)(NB_LETTERS + v % 10u);
    g[n++] = NB_LETTERS + 10;
    return n;
}

static void nb_load(uint8_t slot, uint8_t g) {
    uint8_t b[64];
    if (g >= NB_LETTERS) {
        // a tile, and a blank one below it; SGB: the edge black, not the bright colour (percent_hud.c)
        const uint8_t *f = &FontPusab[(uint16_t)((g == NB_LETTERS + 10) ? NB_PERCENT : (uint8_t)(g - NB_LETTERS + NB_DIGIT0)) << 4];
        for (uint8_t i = 0; i < 16u; i += 2u) {
            uint8_t edge = sgb_present ? (uint8_t)(f[i] & (uint8_t)~f[i + 1u]) : 0;
            b[i] = f[i] ^ edge;
            b[i + 1u] = f[i + 1u] | edge;
            b[i + 16u] = b[i + 17u] = 0;
        }
        set_sprite_data((uint8_t)(NB_TILE + (slot << 2)), 2, b);
        return;
    }
    const uint8_t *s = nb_gfx[g];
    for (uint8_t i = 0; i < 64u; i += 2u) {
        uint8_t lo = *s++, hi = *s++;
        if (_cpu != CGB_TYPE) {
            uint8_t x = lo ^ hi;
            // GB: black edge, light, dark grey. SGB: black, white, the player's colour
            if (sgb_present) { lo = hi; hi = x; }
            else { hi = lo; lo = x; }
        }
        b[i] = lo;
        b[i + 1u] = hi;
    }
    set_sprite_data((uint8_t)(NB_TILE + (slot << 2)), 4, b);
}

// n glyphs in the middle of the line at OAM y, from OAM slot o on. slots: their tiles' places
static uint8_t nb_text(uint8_t o, uint8_t y, const uint8_t *g, uint8_t n, uint8_t first) {
    uint8_t w = 0, i;
    for (i = 0; i < n; i++) w += first ? 8u : nb_width[g[i]];
    uint8_t x = (uint8_t)(88u - (w >> 1));
    uint8_t prop = (_cpu != CGB_TYPE) ? 0 : first ? NB_PAL_NUMBER : NB_PAL_WORDS;
    OAM_item_t *s = &shadow_OAM[o];
    for (i = 0; i < n; i++) {
        uint8_t t = (uint8_t)(NB_TILE + ((first ? first + i : g[i]) << 2));
        s->y = y; s->x = x; s->tile = t; s->prop = prop; s++; o++;
        if (first) { x += 8u; continue; }
        if (nb_width[g[i]] > 8u) {
            s->y = y; s->x = (uint8_t)(x + 8u); s->tile = (uint8_t)(t + 2u); s->prop = prop; s++; o++;
        }
        x += nb_width[g[i]];
    }
    return o;
}

static uint8_t nb_fall(uint8_t y, uint8_t f) {
    return (f < NB_DROP) ? (uint8_t)(y + nb_drop[f]) : y;
}

// Gold for the words, or the level's own again: nothing else is on screen
// during the effect but the player's palette
static void nb_palettes(uint8_t on) {
    static const palette_color_t colors[4] = {
        RGB8(255, 255, 255), RGB8(0, 0, 0), RGB8(255, 240, 120), RGB8(230, 150, 30)
    };
    if (_cpu != CGB_TYPE) return;
    palette_color_t pal[4];   // fade_set_sprite_palette is banked: a RAM copy
    for (uint8_t i = 0; i < 4u; i++) pal[i] = on ? colors[i] : gbc_sprite_palettes[NB_PAL_WORDS * 4 + i];
    fade_set_sprite_palette(NB_PAL_WORDS, 1, pal);
}

// Frame f of it, in the first OAM slots (drawn over the effect). Returns the next free slot
uint8_t new_best_draw(uint8_t f) BANKED {
    uint8_t g[4], n = nb_chars(g);
    if (f == 0) nb_palettes(1);
    if (f == NEW_BEST_END) { nb_palettes(0); return 0; }
    if (f < NB_LETTERS) { nb_load(f, f); return 0; }
    if (f < NB_LOAD && f - NB_LETTERS < n) nb_load(f, g[f - NB_LETTERS]);
    uint8_t y = nb_fall(NB_Y, f - NB_LETTERS);
    uint8_t o = nb_text(0, y, nb_new, 3, 0);
    o = nb_text(o, (uint8_t)(y + NB_LINE), nb_word, 4, 0);
    if (f >= NB_NUMBER) o = nb_text(o, nb_fall(NB_Y + 2 * NB_LINE + 5, f - NB_NUMBER), g, n, NB_LETTERS);
    return o;
}
