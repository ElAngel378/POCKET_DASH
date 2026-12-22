#ifndef BG_STREAM_H
#define BG_STREAM_H

#include <gb/gb.h>
#include <stdint.h>

// Background tile streaming (src/graphics/bg_stream.c, tools/bg_stream.py)

// the level's metatile tables (mt_renderer.c): normal, mirrored (left / right swapped)
extern uint8_t mt_ram[2][256][4];

// Tiles ready for the VBlank handler: bs_up_slot[i] gets bs_up_buf[16 i ..] for i in bs_up_i .. bs_up_n - 1
#define BS_UP_MAX 4
extern volatile uint8_t bs_up_i, bs_up_n;
extern uint8_t bs_up_slot[BS_UP_MAX];
extern uint8_t bs_up_buf[BS_UP_MAX * 16];

// Spinning objects turn with the saws (CGB; mt_renderer.c saw_anim_request)
extern uint8_t bs_spin_n;    // the level has some (CGB; 0: none)
extern uint8_t bs_spin_pos;  // 0: the step's copies start again
// The next copies of this step for the VBlank handler (bg_spin_list); 0: none left
uint8_t bg_stream_spin(uint8_t frame) BANKED;
// ...and of the shared saw tiles
#define SAW_CHUNK_TILES 13   // (SAW_ANIM_TILES / 4)
void bg_stream_saws(uint16_t i, uint8_t slot) BANKED;

// Breakable bricks (bg_stream.c): broken ones read as empty until broken_reset (level start, respawn)
extern uint8_t broken_n;
void broken_reset(void) BANKED;
void brick_break(uint16_t col, uint8_t row) BANKED;
void broken_fix_ring(uint16_t col, uint8_t *ids) BANKED;
void player_columns_load(uint16_t col) BANKED;

// Fading objects (bg_stream.c)
extern uint8_t fade_n, fade_first;
extern uint16_t fade_on, fade_any, fade_unknown;
void fade_hide(uint16_t col, uint8_t *ids, uint8_t n) BANKED;
void fade_row(uint8_t first, uint8_t n, uint8_t row, uint16_t loaded_r, uint8_t reversed, uint8_t *ids) BANKED;
void fade_reset_view(void) BANKED;
void fade_update(uint8_t scx) BANKED;
void fade_cells_copy(uint8_t ly_end);
BANKREF_EXTERN(fade_cells_copy)
extern volatile uint8_t bg_fj_n;
extern uint8_t mj_col[16], mj_out[128];
void fade_build(uint16_t col, uint8_t reversed, uint8_t r_start, uint8_t r_end) BANKED;

// The calls below are banked: callers check these first, so a frame with nothing to stream pays
// nothing (DMG frames are full)
extern uint8_t bs_q_n;       // tiles queued for bg_stream_feed
extern uint16_t bs_col;      // the next column with records to apply (bg_stream_to)
#define BG_STREAM_TO(col) do { if (bs_col <= (col)) bg_stream_to(col); } while (0)

// A level's tiles are (re)loaded (apply_level_bg_tiles): the stream starts again from column 0.
// tables_kept: mt_ram was not rebuilt (the same level again)
void bg_stream_reset(uint8_t level, uint8_t reversed, uint8_t tables_kept) BANKED;
// Applies the records of the columns up to `col` (display off: uploads them at once)
// Display on: as many as the tile queue and the frame have room for, bs_col > col once done
void bg_stream_to(uint16_t col) BANKED;
void bg_stream_all(uint16_t col) BANKED;   // all of them, waiting if it must
// Display off, after bg_stream_reset: back to the column the stream had reached (DMG mirror
// portal: the tiles in the other orientation)
void bg_stream_resume(void) BANKED;
// (src/bg_stream_home.c)
#define BSU_MAX 8
extern uint8_t bsu_n, bsu_bank, bsu_skip, bsu_m, bsu_copy, bsu_tbank;
extern uint16_t bsu_base;
// DMG, BOLD SPIKES: the pool's first bs_bold_n tiles come from bs_bold_add further in the tile space.
// In the CGB's spinning objects' variables (bg_stream.c; WRAM is full)
extern uint16_t bs_spin_tile;
extern uint8_t bs_spin_frame;
#define bs_bold_add bs_spin_tile
#define bs_bold_n   bs_spin_frame
extern const uint8_t *bsu_src;
extern uint8_t bsu_out[BSU_MAX * 3];
void bs_apply(void) NONBANKED;
extern uint8_t *bsf_dst;
extern uint8_t bsf_n;
void bs_flip_tiles(void) NONBANKED;
// DMG mirror portal (display off): the background tiles in VRAM mirrored in place, and what the
// stream uploads from now on in the new orientation
void bg_stream_mirror(uint8_t reversed) BANKED;
// Once a frame: the next queued tiles to the VBlank handler
void bg_stream_feed(void) BANKED;

#endif
