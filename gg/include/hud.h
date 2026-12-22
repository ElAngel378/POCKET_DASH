#ifndef HUD_H
#define HUD_H
#include <stdint.h>
// What is drawn over the level (gg/src/hud.c): the percentage, ATTEMPT N, the trail, the death effect.
// Their tiles stay loaded at fixed places (gg/tools/convert.py fixed_pairs)
#define SAT_Y   ((uint8_t *)0xDA00)     // up to 76
#define SAT_XT  ((uint8_t *)0xDB00)     // up to 152
#define SPR_MAX 64
#define FIX_TILE(n) ((uint8_t)(4u + ((n) << 1)))
#define FIX_PERCENT 10u                 // 0..9: digits
#define FIX_LETTERS 11u                 // A T E M P
#define FIX_DEATH   16u                 // the 8 of death_effect.h, in its order

extern uint8_t sat_n, view_rev, hud_n;
extern uint16_t viewb, yb;              // world x, y of sprite x 0, y 0
extern uint8_t hud_px, hud_py;          // the player on screen
extern uint8_t hud_tilt;                // the ship's image
extern uint16_t attempt_count;

void hud_start(uint16_t max_scroll, uint16_t cam_y);    // an attempt starts
void hud_percent(uint16_t cam_x);       // first in the sprite table: hud_n sprites
void hud_attempt(void);
void hud_trail(void);                   // last
void hud_trail_reset(void);
void death_sprites(uint8_t frame);
extern const int8_t death_shake[6][2];
#endif
