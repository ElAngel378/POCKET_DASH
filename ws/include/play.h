#ifndef PLAY_H
#define PLAY_H
// The level's state, shared by play.c (the frame), start.c, hud.c, end.c
#include <ws.h>
#include <gb/gb.h>
#include "ws_level.h"
#include "player.h"
#include "collision.h"
#define MAP_Y0 ((uint16_t)(MAP_ROWS - 16u) << 4)
#define Y_BASE_MAX MAP_Y0
#define PLAYER_WORLD_Y() ((uint16_t)(player.y_base + player.world_y.b.h))
#define COINS 3u
#define SPR_MAX 128u

extern WsLevel L;
extern uint8_t scratch_buf[256];        // the level's collision types (col_tab)
extern uint8_t rod_pulse, rod_fake, deco_big, deco_set, cube_mirror, ship_tilt, ufo_tilt;
extern uint16_t level_top_px, cam_py, cam_py_max, cam_px, view, cam_portal_y;
extern uint16_t max_scroll_px, pal_x, pal_next, pal_q;
extern uint8_t scroll_acc, view_rev, level_no, band, coins_taken, saw_on;
extern uint8_t obj_tick, obj_f, coin_tick, coin_f;
extern uint16_t rec_i, rec_goal, cam_col, col_next, col_goal, col_loaded;
extern uint8_t anim_hi, anim_i, anim_f, anim_tick, broken_n, broken_i, broken_todo, swap_a, swap_b, lo_i;
extern uint16_t vis_a, vis_b, pl_id, sky_drift;
extern uint8_t act[256];
extern uint8_t cf_t[COINS];
extern uint16_t cf_def[COINS];
extern struct AnimTile { uint16_t to, from; uint8_t bank; } anim_tab[];
#define ANIM_MAX 160u

// what the vblank interrupt puts on the screen once `go` is set
extern volatile uint8_t go, vbl_n;
extern uint8_t v_x1, v_y1, v_x2, v_y2;
extern uint8_t v_ctl, v_wl, v_wr;       // the layers shown, the opening of the mirror portals' curtain (first, last x)
extern uint8_t pal_on;                  // the colours at pal_q have changed
extern uint16_t drops;                  // frames shown twice (for the tests)

// the sprites of this frame: word (tile, flips, in front of the level), then y and x
extern uint16_t *spr;
extern uint8_t spr_n;
static inline void put(int16_t x, int16_t y, uint16_t w) {
    uint16_t *s = spr + ((uint16_t)spr_n << 1);
    s[0] = w;
    s[1] = (uint16_t)x << 8 | (uint8_t)y;
    spr_n++;
}
#define FRONT 0x2000u
#define HUD_PAL 0x0200u                 // the colours of what stays out of the curtain's fade
#define FIX(n) ((FIX_AT + (n)) | FRONT)

// n bytes (even, also the addresses) from ROM window seg (2, 3) to RAM
static inline void dma(uint16_t to, uint8_t seg, uint16_t from, uint16_t n) {
    __asm__ volatile ("" ::: "memory");
    outportw(0x40, from);
    outportb(0x42, seg);
    outportw(0x44, to);
    outportw(0x46, n);
    outportb(0x48, 0x80);
    __asm__ volatile ("" ::: "memory");
}

// music (music.c)
extern volatile uint8_t mus_on, mus_again;
extern volatile uint16_t mus_frame;
extern uint16_t beat_p, beat_f;
extern uint8_t beat_c;
void mus_start(uint8_t song);
void mus_stop(void);
void mus_go(void);                      // on after mus_stop
void mus_tick(void);

extern uint8_t level_pick;               // the level level_start starts
void level_start(void);
void death_show(void);
void view_set(void);
void records_load(void);
void column_put(uint16_t c);
uint8_t band_for(uint16_t y);
void frame_show(void);                  // the sprites and scroll values are ready: on the screen, and wait for that
void screen_draw(void);
void sky_draw(void);
void swaps_again(void);
uint8_t buttons(void);

// mirror.c: the mirror portals' curtain
extern uint8_t fx, fx_up;               // state; colours ready in fx_pal (1: background, 2: sprites)
extern uint16_t fx_pal[32];
#define FX_IDLE 0
#define FX_CLOSE 1u
#define FX_LOAD 2u                      // closed, one colour: the mirrored map is drawn
#define FX_OPEN 3u
void fx_frame(void);
void fx_reset(void);                    // a level's start: no curtain
void fx_cancel(void);                   // death: as it would be after it
void fx_sprites(uint8_t hud);           // the first `hud` ones are never covered

// hud.c
extern uint16_t attempt_count;
extern uint8_t hud_tilt;
extern int16_t hud_px, hud_py;          // the player on the screen
void hud_start(void);
void hud_percent(void);
void hud_complete(void);
void hud_attempt(void);
void hud_trail(void);
void hud_trail_reset(void);
void death_sprites(uint8_t f);
extern const int8_t death_shake[6][2];

// end.c
extern uint8_t end_st;                  // 0: the level goes on, 1: the player is pulled in, 2: the shake
extern int16_t end_x, end_y, end_sx, end_sy;
#define END_AHEAD 152u
void end_reset(void);
void end_start(void);
void end_particles(void);
uint8_t end_step(void);                 // 0: over
#endif
