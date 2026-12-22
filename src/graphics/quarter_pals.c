#pragma bank 255   // (RAM only besides its own tables: any bank with room)

#include <gb/gb.h>
#include <stdint.h>
#include "bg_level_info.h"
#include "quarter_pals_tables.h"

// A cell whose objects fit no one palette (tools/compose.py quarter_split): its palette byte is
// 0x81 | index << 1 (saws: 0x80 and an even palette), index into the level's list of 4 palettes, one
// per 8x8 quarter (+ 8: its tiles are in VRAM bank 1). Empty quarters keep what they have (the parallax, attribute 0x0B).
static void put_pals(uint8_t *top, uint8_t *bottom, uint8_t id, uint8_t v, uint8_t reversed) {
    const uint8_t *tiles = (reversed ? &mt_tab_rev[0][0] : &mt_tab[0][0]) + ((uint16_t)id << 2);
    const uint8_t *p = mixed_pals[(uint8_t)(bm_mixed - 1u)] + (uint8_t)((v & 0x7Eu) << 1);
    if (reversed) {
        uint8_t flip = mt_cgb_flip ? 0x20u : 0u;
        if (tiles[0] != 12u) top[0] = p[1] | flip;
        if (tiles[1] != 12u) top[1] = p[0] | flip;
        if (tiles[2] != 12u) bottom[0] = p[3] | flip;
        if (tiles[3] != 12u) bottom[1] = p[2] | flip;
    } else {
        if (tiles[0] != 12u) top[0] = p[0];
        if (tiles[1] != 12u) top[1] = p[1];
        if (tiles[2] != 12u) bottom[0] = p[2];
        if (tiles[3] != 12u) bottom[1] = p[3];
    }
}

void quarter_pals_column(uint8_t *attrs, const uint8_t *ids, uint8_t reversed, uint8_t r_start, uint8_t r_end, uint8_t skip) BANKED {
    uint8_t *a = attrs + (uint8_t)(r_start << 2);
    ids += r_start;
    for (uint8_t r = r_start; r < r_end; r++, a += 4) {
        uint8_t id = *ids++;
        uint8_t v = bm_info[id];
        if ((v & 0x81u) == 0x81u && r != skip) put_pals(a, a + 2, id, v, reversed);
    }
}

void quarter_pals_row(uint8_t n, uint8_t reversed) BANKED {
    uint8_t *a = row_attrs[0];
    const uint8_t *ids = rt_ids;
    for (; n; n--, a += 2) {
        uint8_t id = *ids++;
        uint8_t v = bm_info[id];
        if ((v & 0x81u) == 0x81u) put_pals(a, a + 16, id, v, reversed);
    }
}
