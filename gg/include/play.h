#ifndef PLAY_H
#define PLAY_H
// play.c's state, for the parts of it in other banks (start.c)
#include "gglevel.h"
#include "player.h"
#include "collision.h"
#include "sms.h"
#define COINS 3u
#define MAP_Y0 ((uint16_t)(MAP_ROWS - 16u) << 4)
#define Y_BASE_MAX MAP_Y0
enum { FX_IDLE, FX_CLOSE, FX_CLOSED, FX_LOAD, FX_FADE };
extern uint8_t rod_pulse, rod_fake, deco_big, deco_set, cube_mirror, ship_tilt, ufo_tilt;
extern uint16_t level_top_px, cam_py, cam_py_max;
extern Player player;
extern uint8_t scratch_buf[256];
extern uint8_t saw_on;
extern uint16_t cam_portal_y;
extern const uint8_t *mus_p;
extern uint8_t mus_bank, mus_on;
extern const uint8_t *mus_loop;
extern uint8_t mus_loop_bank;
extern volatile uint8_t vbl_n;
extern volatile uint16_t mus_frame;
extern GgLevel L;
extern const uint8_t *beat_p;
extern uint16_t beat_f;
extern uint8_t beat_c;
extern uint8_t u_on, u_hs, u_vs, sat_n, q_n;
extern uint8_t a_n, a_ofs;
extern uint8_t col_on, row_on, pal_on, pal_bank;
extern const uint8_t *pal_addr;
extern uint8_t cell_n;
extern uint8_t cv_n, cv_x[3], cv_rows[28];
extern const uint8_t mod14[66];
extern uint16_t row_addr;
extern uint8_t anim_tab[160 * 5];
extern uint16_t vis_a, vis_b;
extern uint16_t cam_px, view;
extern uint8_t scroll_acc;
extern uint16_t max_scroll_px;
extern uint16_t rec_i, rec_goal;
extern const uint8_t *rec_p, *rec_q;
extern uint8_t rec_bank;
extern uint16_t cam_col, col_next, col_goal;
extern uint8_t band;
extern uint8_t anim_hi;
extern uint8_t anim_i, anim_f, anim_tick;
extern const uint8_t *pal_q;
extern uint16_t pal_next, pal_x;
extern uint8_t img_shown_l, img_shown_h;
extern uint8_t obj_tick, obj_f, coin_tick, coin_f;
extern uint8_t act[256];
extern uint8_t lo_i;
extern uint16_t col_loaded;
extern uint8_t level_no;
extern uint8_t broken_n;
extern uint8_t broken_i, broken_todo;
extern uint8_t swap_a, swap_b, swap_re;
extern uint8_t view_rev;
extern uint8_t pair_rev;
extern uint8_t pair_tab[128 * 4];
extern uint8_t coins_taken;
extern uint8_t cf_any, cf_t[COINS];
extern const uint8_t *cf_def[COINS];
extern uint8_t fx, fx_k, fx_pair;
// the mirror portals' effect (curtain.c)
#define fx_pal ((uint16_t *)(level_ram + 64))
#define FX_PAL_SEND() (pal_addr = (const uint8_t *)fx_pal, pal_on = 1)
extern uint8_t cu_open_l, cu_open_r;
void curtain_start(void);
void curtain_frame(void);
void curtain_row(uint8_t r);
void curtain_sprites(void);
void sprites_turn(void) __naked;
void fx_colours(uint8_t k);
void view_turn(void);
uint8_t pairs_reload(uint8_t room);
extern const uint8_t *cur_pal;
extern uint8_t cur_pal_bank;
extern uint8_t pl_rgb[2][3], practice;
void pal_take(void);
uint8_t level_joypad(void);
extern uint8_t entering, hud_n;
// GBDK's joypad() has no START on the Game Gear
#ifdef SMS
#define buttons() ((uint8_t)((uint8_t)(~JOY_PORT1 & 0x3Fu) | (sms_pause ? J_START : 0)))
#else
#define buttons() ((uint8_t)((uint8_t)(~JOY_PORT1 & 0x3Fu) | ((GG_STATE & 0x80u) ? 0 : J_START)))
#endif
// The menus' memory (shim.c), theirs again after a level: the level's colours with the player's (64), the
// curtain's (64)
#define SKY_ROW 168u                    // the sky's pattern: tiles 424 (256 + this) to 447, 3 rows of 8 (gg/tools/convert.py)
void sky_start(void);
extern uint8_t level_ram[];
uint8_t pcm_play(uint8_t quit, uint8_t fade, const uint8_t *p);
#define PAL_RAM level_ram
#define pl_word ((uint16_t *)(level_ram + 128))      // the player's two colours for the VDP
void win_upload(void) __naked;
void column_prepare(uint16_t c);
uint8_t records_take(uint8_t room);
void view_set(void);
uint8_t band_for(uint16_t y);
void psg_off(void);
void level_start(uint8_t n);
void death_show(void);
#endif
