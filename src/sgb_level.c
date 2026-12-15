#pragma bank 255

// The SGB's own level graphics that are not streamed: the saws. (The streamed tiles: bg_stream.c.)
// SGB levels have one palette: white, the sky, one bright colour, black. The DMG's light grey is the
// bright colour's number, so the saws' light grey ring is left out (tools/build_bg_tiles.py).

#include <gb/gb.h>
#include <gbdk/incbin.h>
#include <stdint.h>
#include "sgb.h"
#include "collision.h"
#include "bg_parallax.h"

#include "bg_level_tables.h"

INCBIN(sgb_saw_tiles, "levels/chr_data/game_art/sgb_saw_tiles.bin")   // as bg_extra_tiles: the same places
INCBIN_EXTERN(sgb_saw_tiles)
extern const uint8_t bg_extra_tiles[];   // (another bank: only its address)
extern uint8_t *saw_dmg_dst[SAW_ANIM_TILES];

void sgb_saw_src(void) BANKED {
    bg_saw_src += (uint16_t)sgb_saw_tiles - (uint16_t)bg_extra_tiles;
    bg_saw_bank = _current_bank;
}

void reapply_shared_slots(uint8_t level, uint8_t reversed) BANKED {
    reapply_bg_shared_slots(level, reversed);
    if (!sgb_present) return;
    const uint8_t *src = sgb_saw_tiles + ((uint16_t)saw_frame_first[0] << 5) + (reversed ? 16u : 0u);
    for (uint8_t i = 0; i < SAW_ANIM_TILES; i++, src += 32)
        if (saw_dmg_dst[i]) vmemcpy(saw_dmg_dst[i], src, 16);
}
