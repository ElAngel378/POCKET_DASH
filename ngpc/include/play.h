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
#define SPR_MAX 64u
#define FRONT 0x2000u
extern uint16_t spr_lost;               // no room for them (for the tests)

// the colours as the chip has them: the sprites' 16 palettes, plane 1's, the background's first (with the sky's behind everything)
#define PAL_MAP 64u
#define PAL_SKY 128u
#define PAL_N 132u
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
extern uint8_t v_wl, v_wr;              // the opening of the mirror portals' curtain (first, last x)
extern uint8_t pal_on;                  // the colours at pal_q have changed
extern uint16_t drops;                  // frames shown twice (for the tests)

// the sprites of this frame as the chip wants them: tile and flips, x, y; their palettes
extern uint16_t spr[SPR_MAX * 2u];
extern uint8_t spr_pal[SPR_MAX], spr_n;
// a sprite at x, y of the GBC's screen, unless it is outside: a map word (tile, palette, flips), FRONT: before the level (tools/lib.py)
void put(int16_t x, int16_t y, uint16_t w);
#define HFLIP 0x8000u
extern const uint16_t __far fix_words[];
#define FIX(n) (fix_words[n] | FRONT)

// n bytes (even, also the addresses) of the ROM's 64 KB number seg to RAM
static inline void copy(uint16_t to, uint16_t seg, uint16_t from, uint16_t n) {
    n >>= 1;
    __asm__ volatile ("@@ ld qiy,wa\n\t@@ ldirw (xix+),(xiy+)\n\t@@ ld qiy,0" : "+S" (to), "+D" (from), "+c" (n) : "a" (seg) : "memory", "cc");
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
void mus_levels(uint8_t *out);          // 4 bars, 0..15
extern volatile uint8_t mus_out;        // a song's notes may still sound: mus_tick goes on
void sound_start(void);                 // the second processor's program
extern volatile uint8_t sfx_on;         // a recording plays
#define SFX_ALONE 110u
#define SFX_OVER 60u                    // over a song, which gets quieter
void sfx_play(uint8_t n, uint8_t vol);  // 0: play, 1: quit, 2: level complete
void sfx_stop(void);
void noise_start(void);                 // the crash: the Game Boy's noise
void noise_step(uint8_t f);

extern uint8_t level_pick;               // the level level_start starts
void level_start(void);
void level_screen(void);
void play(uint8_t n);
void death_show(void);
void view_set(void);
void records_load(void);
void column_put(uint16_t c);
uint8_t band_for(uint16_t y);
void frame_show(void);                  // the sprites and scroll values are ready: on the screen, and wait for that
void screen_draw(void);
void sky_draw(void);
void swaps_again(void);

// mirror.c: the mirror portals' curtain
extern uint8_t fx, fx_up;               // state; colours ready in fx_pal (1: background, 2: sprites)
extern uint16_t fx_pal[PAL_N];           // (as lvl_pal)
#define FX_IDLE 0
#define FX_CLOSE 1u
#define FX_LOAD 2u                      // closed, one colour: the mirrored map is drawn
#define FX_OPEN 3u
void fx_frame(void);
void fx_reset(void);                    // a level's start: no curtain
void fx_cancel(void);                   // death: as it would be after it
void fx_sprites(uint8_t hud);           // the first `hud` ones are never covered

// over.c: the pause menu, practice mode
extern uint8_t practice, cp_n;          // practice mode, its checkpoints
#define NEW_BEST_FRAMES 84u             // how long NEW BEST stays, the death effect included
#define PAUSE_RESTART 1u
#define PAUSE_MENU 2u
uint8_t pause_run(void);                // 0: the level goes on
void practice_song(void);
void cp_frame(uint8_t down);
void cp_take(void);                     // level_start from the last checkpoint
void cp_draw(void);
void cp_remove(void);
uint16_t part(uint16_t c, uint8_t t);     // t quarters of a colour
void save_flush(void);                  // save.c
void show(void);                        // the sprites made: on the screen, waits a frame

void tiles_scan(void);
extern uint16_t place[];                // the tiles taken
extern uint8_t tiles_short;             // there was no room (for the tests)
void tiles_take(uint8_t place, uint16_t art, uint8_t n);
void tiles_back(void);
void screen_off(void);
void noise_stop(void);
#define halt() __asm__ volatile ("@@ halt" ::: "memory")
void colours_show(uint8_t s);           // s quarters of the saved ones
void level_fade(uint8_t in);

// finish.c: NEW BEST, LEVEL COMPLETE, saving
extern uint8_t new_best;
void run_save(void);
void stats_save(void);
void new_best_frame(uint8_t f);
uint8_t level_complete(void);           // 1: again
void death_burst(int16_t x, int16_t y, uint8_t f);

// start.c: the player's look
extern uint16_t lvl_pal[PAL_N];
extern uint8_t pl_bank;                 // the cube's pictures
extern uint16_t pl_at;
void pal_take(void);                    // those at pal_q, with the player's and what the settings change
extern uint8_t entering, jump_off;
uint8_t level_joypad(void);
void pal_put(const uint16_t *s, uint8_t which);   // lvl_pal or fx_pal to the screen. 1: map, ground; 2: sprites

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
