#ifndef GAME_H
#define GAME_H
// Pocket Dash, Neo Geo (neogeo/README.md): the hardware, the converted levels, what the files here share
#include <stdint.h>
#include <gb/gb.h>
#include "player.h"
#include "collision.h"

// ---- the console
#define VRAM_ADDR (*(volatile uint16_t *)0x3C0000)
#define VRAM_DATA (*(volatile uint16_t *)0x3C0002)
#define VRAM_STEP (*(volatile uint16_t *)0x3C0004)
#define SOUND     (*(volatile uint8_t *)0x320000)
#define JOY_1     (*(volatile uint8_t *)0x300000)       // 0: pressed. Up, down, left, right, A, B, C, D
#define JOY_START (*(volatile uint8_t *)0x380000)       // start, select
#define PALETTES  ((volatile uint16_t *)0x400000)
#define BACKDROP  PALETTES[4095]
#define SCB2 0x8000u                    // sizes
#define SCB3 0x8200u                    // y, height
#define SCB4 0x8400u                    // x
#define FIXMAP 0x7000u

// ---- the picture: 320 x 224. The Game Boy's 144 lines are its lines 40 .. 183: all the game's own y are the Game Boy's
#define SCREEN_W 320
#define SCREEN_H 224
#define TOP_Y 40
#define PLAYER_X 92                     // the player's place on the screen, as far along as on the WonderSwan
#define WALL_AT(end) ((end) + 112)      // the end wall's edge in the level; convert.py WALL_SHOWN: how much of it is seen
#define WALL_SHOWN 48
#define VIEW_END(end) (WALL_AT(end) + WALL_SHOWN - SCREEN_W)

// sprites: later ones are in front
#define COLUMNS 22u                     // of the screen, one more than fit
#define SPR_BACK 1u                     // the background's columns, then the level's; both again for a picture made unseen
#define SPR_OBJ (SPR_BACK + 4u * COLUMNS)       // two lots of the rest, that take turns
#define SPR_MAX 146u
#define ROWS_KEPT 18u                   // rows of a level's column that are up to date

// ---- a converted level (neogeo/tools/convert.py)
typedef struct { uint16_t x, y; uint8_t o, pad; } LObj;
typedef struct { uint16_t frame, code; } Beat;
typedef struct { uint16_t c; uint8_t r, kind; uint32_t look[2]; } Swap;     // kind 0: fades, 1: brick
typedef struct { uint16_t c, r; uint32_t word; } Spin;
typedef struct { uint16_t x, y; const uint16_t *const *states; uint16_t kind; } Obj;
typedef struct { uint16_t x, bg[16]; const uint16_t *ground; } PalStep;
typedef struct {
    const uint16_t *const *vcol;        // by column: its cells from row `top` on
    const uint8_t *const *mcol;         // its collision ids from there on
    const LObj *logic;
    const Beat *beats;
    const uint8_t *coltab;
    const Swap *swaps;                  // cells with a second look
    const Spin *spins;                  // turning ones: 3 pictures
    const Obj *obj, *deco;
    const PalStep *pal;
    uint16_t w, end_x, n_logic, n_swap;
    uint8_t top, song, flags, saws;     // song: 0 none
} Level;
extern const Level ng_levels[];
extern const uint32_t ng_cells[], ng_player[512], ng_fixed[], ng_sky[2][16][16], ng_glow[3];
extern const uint16_t ng_obj_pal[], ng_own_pal[16];
extern const uint8_t ng_map_pal[];
typedef struct { uint16_t x, y; uint32_t word; } EndDot;
extern const EndDot ng_ends[128][16];
#include "data.h"
// ng_fixed
#define FIX_PERCENT 10u
#define FIX_LETTERS 11u                 // A T E M P
#define FIX_DEATH 16u

// ---- the frame (play.c)
#define MAP_Y0 ((uint16_t)(MAP_ROWS - 16u) << 4)
#define Y_BASE_MAX MAP_Y0
#define PLAYER_WORLD_Y() ((uint16_t)(player.y_base + player.world_y.b.h))
#define COINS 3u
extern const Level *L;
extern uint8_t rod_pulse, rod_fake, deco_big, deco_set, cube_mirror, ship_tilt, ufo_tilt;
extern uint16_t level_top_px, cam_py, cam_py_max, cam_px, cam_portal_y, max_scroll_px;
extern uint8_t view_rev;
extern int16_t view, player_sx;         // the picture's first x in the level, the player's x on the screen
extern volatile uint16_t vbl_n;
extern volatile uint8_t go;
extern volatile uint16_t mus_frame;
extern uint16_t drops;
void play(uint8_t n);
void frame_show(void);
void pal_take(void);
void wait_vbl(void);
uint8_t joy_read(void);

// this frame's sprites: the first is in front of the others
extern uint16_t spr_n;
void put(int16_t x, int16_t y, uint32_t word);                  // one tile. x, y: the Game Boy's lines
void put_strips(const uint16_t *q, int16_t x, int16_t y);       // an object's picture

// the vertical blank's list of single writes
void vram_put(uint16_t at, uint16_t v);

// hud.c
extern int16_t hud_px, hud_py;
extern uint8_t hud_tilt;
extern uint16_t attempt_count;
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

// sound (sound.s): commands of the sound processor
#define SND_STOP 4u
#define SND_CRASH 5u
#define SND_COMPLETE 6u
#define SND_QUIT 7u
#define SND_SONG 16u                    // + the song's number, from 1
void snd(uint8_t c);
#endif
