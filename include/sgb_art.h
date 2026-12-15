#ifndef SGB_ART_H
#define SGB_ART_H

#include <gb/gb.h>
#include <stdint.h>

// The Super Game Boy's own menu graphics (tools/sgb_art.py). Only called with sgb_present.

// The title (src/sgb_title.c): its tiles over the loaded ones (logo, ground, buttons) and its map.
// Nothing scrolls with SCX: the buttons stay in their squares, the blocks move by their map cells.
void sgb_title_load(uint8_t scx, uint8_t blocks) BANKED;
// The map from scroll position shown to scx (0..255), right after VBlank began. Returns the one shown:
// the old one when there was no time (the next frame tries again)
uint8_t sgb_title_sky(uint8_t shown, uint8_t scx) BANKED;
// As menu_icon_cut, for these buttons
uint8_t sgb_icon_cut(int16_t sx, uint8_t sy, uint8_t flags, uint8_t n, uint8_t *out) BANKED;

// The lists (src/sgb_lists.c): the level select, the extra levels
void sgb_levels_load(void) BANKED;
void sgb_extra_load(void) BANKED;
// A difficulty's face into 4 sprite tiles. body: its colour number in the sprites' (1 or 2); eyes: the
// white ones as colour 2
void sgb_face(uint8_t first, uint8_t diff, uint8_t body, uint8_t eyes) BANKED;
#define SGB_LV_BAR2 1u      // level select: the background in the practice bar's row
// extra levels' tiles
#define SGB_EX_FONT   0xD0u // = FONT_PUSAB_START
#define SGB_EX_SEL    0x80u // the font on the selected row (43 tiles)
#define SGB_EX_CURSOR 0xACu // and the next one: on the selected row
#define SGB_EX_FACE   0xAEu // behind the faces
#define SGB_EX_ROW    0xAFu // empty: a row
#define SGB_EX_ROWSEL 0xB0u // the selected one
#define SGB_EX_GAP    0xB1u // under a row
#define SGB_EX_GAPSEL 0xB2u // under the selected one
#define SGB_EX_NUM    0xB3u // the counter's %, /, 0..9 (12 tiles)

#endif
