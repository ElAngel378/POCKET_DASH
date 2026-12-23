#ifndef WS_MENU_H
#define WS_MENU_H
// What the GBC's menu files use of GBDK, for the WonderSwan Color (ws/src/gbc.c). The menus' files are compiled as they are
// (ws/tools/menusrc.py), with this included first: their constants stay in the ROM, so every `const` is a far one.
#include <stdint.h>
#include <stdbool.h>
#include <string.h>
#include <wonderful.h>
#include <ws.h>
#include <gb/gb.h>
#include "ws_level.h"

#define __nonbanked
#define __naked
#define S_FLIPY   0x40u
#define S_FLIPX   0x20u
#define S_PALETTE 0x10u
#define S_BANK    0x08u
#define VBL_IFLAG 1u
#define LCD_IFLAG 2u
#define TIM_IFLAG 4u
#define STATF_LYC 0x40u
#define LCDCF_ON  0x80u

#define enable_interrupts()
#define disable_interrupts()
#define set_interrupts(x)
#define add_VBL(f)
#define remove_VBL(f)
#define add_LCD(f)    (gb_split = 1)    // (the level card's lines 31 to 119: level_banner_scx)
#define remove_LCD(f) (gb_split = 0)

extern volatile uint8_t SCX_REG, SCY_REG, WX_REG, WY_REG, VBK_REG, gb_sink;
extern uint8_t gb_split, gb_spr_on, gb_win_on, gb_tall;
extern volatile uint16_t sys_time;
#define STAT_REG gb_sink
#define TAC_REG  gb_sink
#define LCDC_REG gb_sink
#define NR12_REG gb_sink
#define NR14_REG gb_sink
#define NR22_REG gb_sink
#define NR24_REG gb_sink
#define NR30_REG gb_sink
#define NR32_REG gb_sink
#define NR41_REG gb_sink
#define NR42_REG gb_sink
#define NR43_REG gb_sink
#define NR44_REG gb_sink
#define NR50_REG gb_sink
#define NR51_REG gb_sink
#define NR52_REG gb_sink
#define BGP_REG  gb_sink
#define BCPS_REG gb_sink
#define BCPD_REG gb_sink
#define OBP0_REG gb_sink
#define OBP1_REG gb_sink
#define LY_REG 0
#define PCM12_REG 0
#define PCM34_REG 0
uint8_t gb_random(void);
#define DIV_REG gb_random()

#define DISPLAY_ON
#define DISPLAY_OFF
#define SHOW_BKG
#define HIDE_BKG
#define SHOW_SPRITES (gb_spr_on = 1)
#define HIDE_SPRITES (gb_spr_on = 0)
#define SHOW_WIN     (gb_win_on = 1)
#define HIDE_WIN     (gb_win_on = 0)
#define SPRITES_8x8  (gb_tall = 0)
#define SPRITES_8x16 (gb_tall = 1)
#define ENABLE_RAM   outportb(0xC1, 0)
#define DISABLE_RAM
#define SAVE_RAM(a)  ((uint8_t __far *)MK_FP(0x1000, (a)))

#define const const __far
uint8_t joypad(void);
void wait_vbl_done(void);
#define vsync wait_vbl_done
void set_bkg_data(uint8_t first, uint8_t n, const uint8_t *data);
void get_bkg_data(uint8_t first, uint8_t n, uint8_t *data);
void set_bkg_tiles(uint8_t x, uint8_t y, uint8_t w, uint8_t h, const uint8_t *tiles);
#define set_bkg_attributes gb_attrs
void gb_attrs(uint8_t x, uint8_t y, uint8_t w, uint8_t h, const uint8_t *tiles);
void fill_bkg_rect(uint8_t x, uint8_t y, uint8_t w, uint8_t h, uint8_t tile);
void set_bkg_tile_xy(uint8_t x, uint8_t y, uint8_t tile);
uint8_t get_bkg_tile_xy(uint8_t x, uint8_t y);
void set_win_tiles(uint8_t x, uint8_t y, uint8_t w, uint8_t h, const uint8_t *tiles);
void fill_win_rect(uint8_t x, uint8_t y, uint8_t w, uint8_t h, uint8_t tile);
void set_win_tile_xy(uint8_t x, uint8_t y, uint8_t tile);
#define move_bkg(x, y) (SCX_REG = (x), SCY_REG = (y))
void set_sprite_data(uint8_t first, uint8_t n, const uint8_t *data);
typedef struct { uint8_t y, x, tile, prop; } OAM_item_t;
extern OAM_item_t shadow_OAM[40];
#define set_sprite_tile(n, t) (shadow_OAM[n].tile = (t))
#define set_sprite_prop(n, p) (shadow_OAM[n].prop = (p))
#define get_sprite_prop(n) (shadow_OAM[n].prop)
static inline void move_sprite(uint8_t n, uint8_t x, uint8_t y) { shadow_OAM[n].y = y; shadow_OAM[n].x = x; }
#define hide_sprite(n) (shadow_OAM[n].y = 0)
void reset(void);

// data in the ROM: the libraries' functions only know near addresses
void far_copy(void *to, const void *from, uint16_t n);
uint16_t far_len(const char *s);
#undef memcpy
#undef strlen
#define memcpy far_copy
#define strlen far_len

// ---- what the wider screen needs, and what is no longer worked out in tiles
// The outer 4 columns on each side are 28..31 and 20..23 of the map
void ws_wide(uint8_t page);             // a page's corners and buttons go out to the wider screen's edges (1: the level card, 2: the icons)
void ws_row(uint8_t y);                 // the row's first cell on in the outer columns
void ws_clear(uint8_t x, uint8_t y, uint8_t w, uint8_t h);      // see-through: the sky's layer shows
void ws_ground_tiles(uint8_t first);    // GDA's ground, 3 rows of 8
void ws_title(uint8_t on);              // the sky's layer, the ground's own scroll; 2: with the big buttons
extern uint8_t ws_sky, ws_ground, ws_run_y;
void ws_runner(uint8_t bank, uint16_t at, int16_t x, uint8_t y);
uint8_t ws_x(int16_t x);                // a sprite's x that may be anywhere, 0: not on the screen. (The left edge is at -31)
void ws_song(uint8_t n);                // the music room's n-th
void ws_crash(void);
extern int16_t ws_slide;                // the level card's place while it slides (none: 0)
void ws_levels_get(uint8_t *out);       // the song's voices, 0..15
#define RGB(r, g, b) ((palette_color_t)((r) | (uint16_t)(g) << 5 | (uint16_t)(b) << 10))
#define RGB8(r, g, b) RGB((r) >> 3, (g) >> 3, (b) >> 3)
#define music_ready mus_on               // (0: the song stops, ws/src/music.c)
#define sample_playing sfx_on
#define SWITCH_ROM(b)
#define BANK(x) 0
#define _current_bank 0
#include <gb/cgb.h>
#endif
