#ifndef GG_COMPAT_GB_H
#define GG_COMPAT_GB_H
// What the GBC's menu code uses of GBDK's <gb/gb.h>, for the Game Gear (gg/src/shim.c draws it).
// The menus' files are compiled as they are (gg/tools/menusrc.py), with this header in GBDK's place.
#include <types.h>
#include <stdint.h>
#include <stdbool.h>
#include <string.h>

#define J_UP     0x01u
#define J_DOWN   0x02u
#define J_LEFT   0x04u
#define J_RIGHT  0x08u
#define J_B      0x10u      // button 1
#define J_A      0x20u      // button 2
#define J_START  0x40u
#define J_SELECT 0x80u      // START, on the screens that have a use for it (sh_start)

#define S_FLIPY   0x40u
#define S_FLIPX   0x20u
#define S_PALETTE 0x10u
#define S_BANK    0x08u

#define CGB_TYPE 0x11
#define _cpu CGB_TYPE

#define VBL_IFLAG 1u
#define LCD_IFLAG 2u
#define TIM_IFLAG 4u
#define STATF_LYC 0x40u
#define LCDCF_ON  0x80u

typedef void (*int_handler)(void);
#define enable_interrupts()  __asm__("ei")
#define disable_interrupts() __asm__("di")
#define set_interrupts(x)
// (the level select's split: sh_split says which lines SCX counts for)
#define add_VBL(f)
void sh_levels(uint8_t *out);               // the song's volumes
void sh_lcd(uint8_t on);
#define add_LCD(f) sh_lcd(1)
#define remove_VBL(f)
#define remove_LCD(f) sh_lcd(0)

extern volatile uint8_t SCX_REG, SCY_REG, WX_REG, WY_REG, VBK_REG, sh_sink;
extern uint8_t sh_split, sh_start, sh_spr_on, sh_win_on;
extern volatile uint16_t sh_time;
#define STAT_REG sh_sink
#define TAC_REG  sh_sink
#define LCDC_REG sh_sink
#define NR12_REG sh_sink
#define NR14_REG sh_sink
#define NR22_REG sh_sink
#define NR24_REG sh_sink
#define NR30_REG sh_sink
#define NR32_REG sh_sink
#define NR41_REG sh_sink
#define NR42_REG sh_sink
#define NR43_REG sh_sink
#define NR44_REG sh_sink
#define NR50_REG sh_sink
#define NR51_REG sh_sink
#define NR52_REG sh_sink
#define BCPS_REG sh_sink
#define BCPD_REG sh_sink
#define OCPS_REG sh_sink
#define OCPD_REG sh_sink
#define VBK_REG_ 
#define LY_REG 0
#define PCM12_REG 0
#define PCM34_REG 0
#define BGP_REG  sh_sink
#define OBP0_REG sh_sink
#define OBP1_REG sh_sink
uint8_t sh_random(void);
#define DIV_REG sh_random()

#define DISPLAY_ON
#define DISPLAY_OFF
#define SHOW_BKG
#define HIDE_BKG
#define SHOW_SPRITES (sh_spr_on = 1)
#define HIDE_SPRITES (sh_spr_on = 0)
#define SHOW_WIN     (sh_win_on = 1)
#define HIDE_WIN     (sh_win_on = 0)
#define SPRITES_8x8
#define SPRITES_8x16

// the battery RAM, in slot 2 (over the shim: only code of slot 1 runs meanwhile)
#define GG_RAMCTL (*(volatile uint8_t *)0xFFFC)
#define ENABLE_RAM  (GG_RAMCTL = 0x08u)
#define DISABLE_RAM (GG_RAMCTL = 0)

// (names of GBDK's own, which the level uses)
#define joypad sh_joypad
#define wait_vbl_done sh_wait_vbl
#define sys_time sh_time
uint8_t joypad(void);
void wait_vbl_done(void);
void sh_commit(void);
void sh_fade_in(uint8_t delay_frames);
void sh_tile(uint8_t t, uint8_t a);
#define vsync wait_vbl_done
void set_bkg_data(uint8_t first, uint8_t n, const uint8_t *data);
void get_bkg_data(uint8_t first, uint8_t n, uint8_t *data);
void set_bkg_tiles(uint8_t x, uint8_t y, uint8_t w, uint8_t h, const uint8_t *tiles);
void sh_attrs(uint8_t x, uint8_t y, uint8_t w, uint8_t h, const uint8_t *tiles);
#define set_bkg_attributes sh_attrs
void fill_bkg_rect(uint8_t x, uint8_t y, uint8_t w, uint8_t h, uint8_t tile);
void set_bkg_tile_xy(uint8_t x, uint8_t y, uint8_t tile);
uint8_t get_bkg_tile_xy(uint8_t x, uint8_t y);
void set_win_tiles(uint8_t x, uint8_t y, uint8_t w, uint8_t h, const uint8_t *tiles);
void fill_win_rect(uint8_t x, uint8_t y, uint8_t w, uint8_t h, uint8_t tile);
void set_win_tile_xy(uint8_t x, uint8_t y, uint8_t tile);
#define move_bkg(x, y) (SCX_REG = (x), SCY_REG = (y))
void set_sprite_data(uint8_t first, uint8_t n, const uint8_t *data);
void set_sprite_tile(uint8_t n, uint8_t tile);
void set_sprite_prop(uint8_t n, uint8_t prop);
void move_sprite(uint8_t n, uint8_t x, uint8_t y);
#define hide_sprite(n) move_sprite((n), 0, 0)
void reset(void);

#define BANK(v) ((uint8_t)&__bank_ ## v)
#define BANKREF(v)
#define BANKREF_EXTERN(v) extern const void __bank_ ## v;
#endif
