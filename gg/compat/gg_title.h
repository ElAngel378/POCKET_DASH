#ifndef GG_TITLE_H
#define GG_TITLE_H
// The title and the credits (src/state_menu.c) on the Game Gear: gg/src/shim.c's scrolling zones
#include <stdint.h>
#include "looks.h"
extern const uint8_t gg_title_bank, gg_icon_bank, gg_player_bank;
#define TB_CURSOR_Y 43
#define TB_PLAY_CURSOR_X 76
#define TB_ICON_CURSOR_X 32
#define TB_WRENCH_CURSOR_X 120
#define TB_OBJ_PAL_COUNT 6
// the buttons' colours (tools/gen_title_buttons.py); of the sprites' only the ground buttons' are needed
static const palette_color_t tb_core_pals_ram[8] = {
    RGB8(138, 245, 30), RGB8(30, 140, 20), RGB8(0, 0, 0), RGB8(0, 240, 255),
    RGB8(138, 245, 30), RGB8(30, 140, 20), RGB8(0, 0, 0), RGB8(255, 240, 0) };
static const palette_color_t tb_obj_pals_ram[24] = {
    0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, RGB8(255, 255, 255), RGB8(138, 245, 30), RGB8(0, 0, 0), RGB8(255, 240, 0) };
// the lines before `top` stand still, the sky follows sh_sky, the ground (line 120 on) sh_ground
void sh_zone_start(uint8_t top, uint8_t buttons);
void sh_zone_stop(void);
void sh_ground(uint8_t x);
void sh_poll(void);         // (in between, in what takes long)
extern uint8_t sh_sky;
#define request_bg_parallax(p) (sh_sky = (p))
#define bg_wait_vbl() wait_vbl_done()
#define bg_parallax_isr_start()
#define bg_parallax_isr_stop() sh_zone_stop()
extern uint8_t bg_cube_pending, sh_run_y;
extern uint8_t mj_out[128];
// the running icon: n bytes at `at` (slot 1) in ROM bank `bank`; cut: not in front of the big buttons
void sh_runner(uint8_t bank, uint16_t at, uint8_t n, int16_t x, uint8_t y, uint8_t cut);
void sh_bkg_pal(uint8_t first, uint8_t count, const palette_color_t *data);  // (data in the caller's bank)
void sh_oam(uint8_t n, uint8_t y, uint8_t x, uint8_t tile, uint8_t prop);
void sh_bkg_data(uint8_t bank, uint8_t first, uint8_t n, const uint8_t *data);
void sh_sprite_data(uint8_t bank, uint8_t first, uint8_t n, const uint8_t *data);
void help_load_icon(uint8_t dst, uint8_t page) BANKED;
#endif
