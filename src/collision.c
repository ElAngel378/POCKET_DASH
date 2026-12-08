#include <gb/gb.h>
#include "music.h"
#include "collision.h"
#include "player.h"
#include "famidash_metatiles.h"
#include <string.h>
#include <gb/cgb.h>

#define BKG_MT_H 16

// A level map is MAP_ROWS metatiles tall, stored column by column (MAP_ROWS bytes each), and
// split into MAP_BANK_COLS-column chunks (16 KB), one per ROM bank, in consecutive banks
// starting at map_bank. Every chunk is the only thing in its bank, so each one starts at the
// same address as the first: column c is in bank map_bank + (c >> 8), at
// map + ((c & 255) << 6).
// In a LEVEL_SHORT_MAP level rows 0..MAP_HALF-1 read as 0 whatever the ROM holds there (another
// level's map, see collision.h; bank 0 for its column 0): the three functions below that read
// maps see to it.
#define MAP_BANK(map_bank, c) ((uint8_t)((map_bank) + (uint8_t)((c) >> MAP_BANK_COLS_SHIFT)))
#define MAP_COL(map, c) ((map) + (((uint16_t)(c) & (MAP_BANK_COLS - 1u)) << MAP_ROWS_SHIFT))

// Display-off VRAM copy of n bytes (a multiple of 16) to a 16-byte aligned dst: general purpose
// DMA on CGB when src is 16-byte aligned too (the DMA ignores the low 4 bits of the source; 16
// bytes per 8 cycles, the CPU halts), an unrolled loop otherwise. The ROM bank holding src must
// already be switched in.
static const uint8_t *vc_src;
static uint8_t *vc_dst;
static uint16_t vc_blocks;   // 16-byte blocks left
static void vram_copy_dmg(void) __naked {
    __asm
        ld      hl, #_vc_dst
        ld      a, (hl+)
        ld      e, a
        ld      d, (hl)                 ; de = dst
        ld      hl, #_vc_src
        ld      a, (hl+)
        ld      h, (hl)
        ld      l, a                    ; hl = src
        ld      bc, #_vc_blocks
        ld      a, (bc)
        ld      c, a
        ld      a, (_vc_blocks + 1)
        ld      b, a                    ; bc = blocks (never 0)
    1$:
        ld      a, (hl+)
        ld      (de), a
        inc     e
        ld      a, (hl+)
        ld      (de), a
        inc     e
        ld      a, (hl+)
        ld      (de), a
        inc     e
        ld      a, (hl+)
        ld      (de), a
        inc     e
        ld      a, (hl+)
        ld      (de), a
        inc     e
        ld      a, (hl+)
        ld      (de), a
        inc     e
        ld      a, (hl+)
        ld      (de), a
        inc     e
        ld      a, (hl+)
        ld      (de), a
        inc     e
        ld      a, (hl+)
        ld      (de), a
        inc     e
        ld      a, (hl+)
        ld      (de), a
        inc     e
        ld      a, (hl+)
        ld      (de), a
        inc     e
        ld      a, (hl+)
        ld      (de), a
        inc     e
        ld      a, (hl+)
        ld      (de), a
        inc     e
        ld      a, (hl+)
        ld      (de), a
        inc     e
        ld      a, (hl+)
        ld      (de), a
        inc     e
        ld      a, (hl+)
        ld      (de), a
        inc     de                      ; e wrapped to the next block: carry into d
        dec     bc
        ld      a, b
        or      a, c
        jr      NZ, 1$
        ret
    __endasm;
}

void vram_copy(uint8_t *dst, const uint8_t *src, uint16_t n) {
    if (!n) return;
    if (_cpu == CGB_TYPE && !((uint8_t)src & 15u)) {
        while (n) {
            uint8_t b = (n >= 2048u) ? 128u : (uint8_t)(n >> 4);
            HDMA1_REG = (uint8_t)((uint16_t)src >> 8);
            HDMA2_REG = (uint8_t)src;
            HDMA3_REG = (uint8_t)((uint16_t)dst >> 8);
            HDMA4_REG = (uint8_t)dst;
            HDMA5_REG = (uint8_t)(b - 1u);   // bit 7 clear: general purpose DMA
            src += (uint16_t)b << 4;
            dst += (uint16_t)b << 4;
            n -= (uint16_t)b << 4;
        }
        return;
    }
    vc_src = src;
    vc_dst = dst;
    vc_blocks = n >> 4;
    vram_copy_dmg();
}

// Upload tileset graphics to VRAM
// vram_copy from ROM bank `bank` (display off)
void vram_copy_banked(uint8_t *dst, const uint8_t *src, uint16_t n, uint8_t bank) {
  uint8_t _prev = _current_bank;
  SWITCH_ROM(bank);
  vram_copy(dst, src, n);
  SWITCH_ROM(_prev);
}

void load_bkg_tileset(const uint8_t* tiles, uint16_t tile_count, uint8_t bank) {
  uint8_t _prev = _current_bank;
  uint8_t lcd_on = LCDC_REG & LCDCF_ON;   // read first: SDCC miscompiled the test inside the if
  SWITCH_ROM(bank);
  VBK_REG = VBK_TILES;
  // BG tiles 0..127 and 128.. are separate VRAM blocks (0x9000 / 0x8800)
  if (!lcd_on) {
    // display off: VRAM is always accessible, plain copies (set_bkg_data waits on STAT per byte)
    uint16_t lo = (tile_count > 128u) ? 128u : tile_count;
    vram_copy((uint8_t *)0x9000, tiles, lo * 16u);
    if (tile_count > 128u) vram_copy((uint8_t *)0x8800, tiles + 128u * 16u, (tile_count - 128u) * 16u);
  } else if (tile_count > 128u) {
    set_bkg_data(0, 128, tiles);
    set_bkg_data(128, (uint8_t)(tile_count - 128u), tiles + (128u * 16u));
  } else {
    set_bkg_data(0, (uint8_t)tile_count, tiles);
  }
  SWITCH_ROM(_prev);
}

// Buffer current and adjacent map columns in WRAM to reduce bank switches

// 16 bytes of one map column (they never cross a 256-byte page: a column is 64 bytes, aligned)
static void copy_rows16(uint8_t *dst, const uint8_t *src) __naked {
    dst; src;                           // de, bc
    __asm
        ld      h, d
        ld      l, e
        .rept   16
        ld      a, (bc)
        ld      (hl+), a
        inc     c
        .endm
        ret
    __endasm;
}

// load_collision_columns in a LEVEL_SHORT_MAP level with row0 < MAP_HALF: the rows above MAP_HALF
// are 0, the rest is read
static void load_short_map_columns(uint16_t map_col, const uint8_t* map, uint16_t map_w, uint8_t map_bank,
                                   uint8_t* columns, uint8_t row0) {
  memset(columns, 0, 32);
  if (row0 <= (uint8_t)(MAP_HALF - 16u)) return;
  uint8_t n = row0 - (uint8_t)(MAP_HALF - 16u);
  columns += (uint8_t)(16u - n);
  uint8_t _prev = _current_bank;
  SWITCH_ROM(MAP_BANK(map_bank, map_col));
  memcpy(columns, MAP_COL(map, map_col) + MAP_HALF, n);
  if (map_col + 1u < map_w) map_col++;
  SWITCH_ROM(MAP_BANK(map_bank, map_col));
  memcpy(columns + 16, MAP_COL(map, map_col) + MAP_HALF, n);
  SWITCH_ROM(_prev);
}

// The player's collision window: map rows row0 .. row0+15 of columns map_col and map_col+1.
// Runs every frame, and DMG frames are tight: keep the normal way short.
void load_collision_columns(uint16_t map_col, const uint8_t* map,
                            uint16_t map_w, uint8_t map_bank,
                            uint8_t* columns, uint8_t row0) {
  if (row0 < (uint8_t)MAP_HALF && (level_max_fall_7 & LEVEL_SHORT_MAP)) {
    load_short_map_columns(map_col, map, map_w, map_bank, columns, row0);
    return;
  }
  uint8_t _prev = _current_bank;
  uint16_t right_col = (map_col + 1u < map_w) ? map_col + 1u : map_col;

  SWITCH_ROM(MAP_BANK(map_bank, map_col));
  copy_rows16(columns, MAP_COL(map, map_col) + row0);
  // the right column is in the next bank when map_col is the last column of a chunk
  SWITCH_ROM(MAP_BANK(map_bank, right_col));
  copy_rows16(columns + 16, MAP_COL(map, right_col) + row0);
  SWITCH_ROM(_prev);
}

// The 16 map rows the VRAM ring holds for band `band`: dest[k] = map row band + ((k - band) & 15),
// the row shown in VRAM metatile row k. Rows below the map (the ground row) read as 0.
void get_map_column(uint16_t map_col, const uint8_t *map, uint8_t map_bank, uint8_t *dest, uint8_t band) {
  uint8_t b = band & 15u;
  if (band < (uint8_t)MAP_HALF && (level_max_fall_7 & LEVEL_SHORT_MAP)) {
    // rows above MAP_HALF are 0: all 16, or all but the last b
    memset(dest, 0, 16);
    if (band <= (uint8_t)(MAP_HALF - 16u)) return;
    map += MAP_HALF - 16u;      // (VRAM rows 0..b-1 from MAP_HALF, below)
  } else {
    map += (uint8_t)(band & 0x30u);
  }
  uint8_t _prev = _current_bank;
  SWITCH_ROM(MAP_BANK(map_bank, map_col));
  // VRAM rows b..15 show map rows base+b..base+15, VRAM rows 0..b-1 rows base+16..base+16+b-1
  map = MAP_COL(map, map_col);
  if (band >= (uint8_t)MAP_HALF || !(level_max_fall_7 & LEVEL_SHORT_MAP)) memcpy(dest + b, map + b, (uint8_t)(16u - b));
  if (b) {
    if (band < (uint8_t)(MAP_ROWS - 16u)) memcpy(dest, map + 16, b);
    else memset(dest, 0, b);   // below the map: the ground row
  }
  SWITCH_ROM(_prev);
}

// Metatiles of map row `row` at ring positions first .. first+n-1 (the columns loaded_r maps them
// to), with as few bank switches as possible. Rows below the map read as 0.
// Reads rr_n map bytes from rr_src (ROM bank rr_bank) to rr_dst, rr_src stepping by rr_step
// (+32: next column, -32: previous one).
static const uint8_t *rr_src;
static uint8_t *rr_dst;
static uint8_t rr_bank, rr_n;
static int16_t rr_step;
static void map_row_read(void) __naked {
    __asm
        ldh     a, (__current_bank + 0)
        push    af
        ld      a, (_rr_bank)
        ldh     (__current_bank + 0), a
        ld      (#_rROMB0), a
        ld      hl, #_rr_step
        ld      a, (hl+)
        ld      c, a
        ld      b, (hl)                 ; bc = step
        ld      hl, #_rr_dst
        ld      a, (hl+)
        ld      e, a
        ld      d, (hl)                 ; de = destination
        ld      hl, #_rr_src
        ld      a, (hl+)
        ld      h, (hl)
        ld      l, a                    ; hl = source
        ld      a, (_rr_n)
    1$:
        push    af
        ld      a, (hl)
        ld      (de), a
        inc     de
        add     hl, bc
        pop     af
        dec     a
        jr      NZ, 1$
        ld      a, e
        ld      (_rr_dst), a
        ld      a, d
        ld      (_rr_dst + 1), a
        pop     af
        ldh     (__current_bank + 0), a
        ld      (#_rROMB0), a
        ret
    __endasm;
}

void get_map_row_slots(uint8_t first, uint8_t n, uint8_t row, uint16_t loaded_r, uint8_t reversed,
                       const uint8_t *map, uint16_t map_w, uint8_t map_bank, uint8_t *out) {
  if (row >= MAP_ROWS || (row < (uint8_t)MAP_HALF && (level_max_fall_7 & LEVEL_SHORT_MAP))) {
    memset(out, 0, n);
    return;
  }
  // Consecutive ring positions are consecutive columns (backwards in mirror mode), except where
  // the ring wraps: read runs of columns (cut at the wrap and at ROM bank boundaries) with
  // map_row_read. Column by column in C this took ~0.8k dots per position, ~1/10 of a DMG
  // frame per row job, and a long climb has a row job almost every frame.
  uint8_t slot = reversed ? (uint8_t)(-(int8_t)first & 15u) : first;
  uint16_t c = loaded_r - (uint8_t)((uint8_t)((uint8_t)loaded_r - slot) & 15u);
  uint16_t lo = loaded_r - 15u;     // the ring holds columns lo .. loaded_r
  rr_dst = out;
  rr_step = reversed ? -(int16_t)MAP_ROWS : (int16_t)MAP_ROWS;
  while (n) {
    // run: up to the ring's end and the bank's end in this direction
    uint16_t in_bank = (uint16_t)c & (MAP_BANK_COLS - 1u);
    uint16_t run = reversed ? (uint16_t)(c - lo + 1u) : (uint16_t)(loaded_r - c + 1u);
    uint16_t to_bank = reversed ? in_bank + 1u : MAP_BANK_COLS - in_bank;
    if (to_bank < run) run = to_bank;
    if (run > n) run = n;
    if (c < map_w) {
      rr_src = MAP_COL(map, c) + row;
      rr_bank = MAP_BANK(map_bank, c);
      rr_n = (uint8_t)run;
      map_row_read();
    } else {
      memset(rr_dst, 0, (uint8_t)run);
      rr_dst += (uint8_t)run;
    }
    n -= (uint8_t)run;
    if (!reversed) c = (c + run > loaded_r) ? lo : c + run;
    else c = (c - run < lo || c < run) ? loaded_r : c - run;
  }
}

