#pragma bank 255
// The player's trail: squares of the player's second colour (the death effect's tiles, always loaded)
// from its lower back corner while the cube or the ball is on the ground, a few at once when it
// lands, and all the time from the ship and the UFO. They drift back and up, and get smaller.
// The least important sprites of all: drawn last, in the OAM slots nothing else took.

#include "trail.h"
#include "player.h"
#include "gameplay.h"
#include "death_effect.h"
#include "fade.h"

extern uint8_t view_rev;
extern uint8_t ship_tilt;    // gameplay.c: 0 nose down .. 15 level .. 30 nose up

#define TRAIL_N     8u
#define TRAIL_LIFE  (_cpu == CGB_TYPE ? 20u : 16u)      // frames; under 7 (trail_put) a single pixel
#define TRAIL_EVERY (_cpu == CGB_TYPE ? 3u : 4u)        // frames between two
#define BURST       3u      // more at a landing
#define TRAIL_SPEED 2u      // px a frame on screen

typedef struct {
    uint8_t life;           // frames left, 0: free
    uint8_t rise;           // moves a pixel up when life & rise is 0
    uint8_t y;              // OAM y + the camera's (low byte): they stay in the level
    uint8_t x;              // OAM x
} Particle;

Particle trail_p[TRAIL_N];
static uint8_t tr_next, tr_wait, tr_air, tr_rev;

void trail_reset(void) BANKED {
    Particle *p = trail_p;
    for (uint8_t i = TRAIL_N; i; i--, p++) p->life = 0;
    tr_wait = 0;
    tr_air = 0;
}

// What trail_put reads. In asm: in C the loop took ~10 lines of a GB frame, and levels dropped frames
static uint8_t tv_big, tv_dx, tv_dy, tv_cam, tv_n;

// Moves the first tv_n particles and draws them from o (in DE) on. Returns the next slot (in BC)
static uint8_t *trail_put(uint8_t *o) __naked {
    (void)o;
    __asm
        ld      a, (_tv_cam)
        ld      b, a
        ld      a, (_tv_n)
        ld      c, a
        ld      hl, #_trail_p
    1$:
        ld      a, (hl)
        or      a, a
        jr      Z, 6$
        dec     a
        ld      (hl), a
        inc     e
        inc     e
        cp      a, #7
        ld      a, #34              ; DEATH_TILE_PART_TINY
        jr      C, 2$
        ld      a, (_tv_big)
    2$:
        ld      (de), a             ; tile
        dec     e
        dec     e
        ld      a, (hl+)
        and     a, (hl)
        inc     hl
        jr      NZ, 3$
        ld      a, (_tv_dy)
        add     a, (hl)
        ld      (hl), a
    3$:
        ld      a, (hl+)
        sub     a, b
        ld      (de), a             ; y (off the screen: not shown)
        inc     e
        ld      a, (_tv_dx)
        add     a, (hl)
        ld      (hl+), a
        cp      a, #168
        jr      NC, 7$
        ld      (de), a             ; x
        inc     e
        inc     e
        ld      a, #0x10            ; GBC: palette 0, GB: OBP1
        ld      (de), a
        inc     e
    4$:
        dec     c
        jr      NZ, 1$
        ld      b, d
        ld      c, e
        ret
    6$:
        inc     hl
        inc     hl
        inc     hl
        inc     hl
        jr      4$
    7$:                             ; off the screen: gone, and its slot is free again
        dec     e
        xor     a, a
        ld      (de), a
        push    hl
        dec     hl
        dec     hl
        dec     hl
        dec     hl
        ld      (hl), a
        pop     hl
        jr      4$
    __endasm;
}

static void add(uint8_t x, uint8_t y) {
    Particle *p = &trail_p[tr_next];
    tr_next = (tr_next + 1u) & (TRAIL_N - 1u);
    uint8_t r = DIV_REG;
    p->life = TRAIL_LIFE - (r & 3u);
    p->x = x;
    p->y = y;
    p->rise = (r & 4u) ? 1u : 3u;
}

// The ship's engine in its image, by ship_tilt / 4 (nose down .. up): the row of a square at its
// middle, and the columns it is further in. Full size (cube_icon_frames), mini
static const uint8_t ship_row[2][8] = { { 4, 7, 8, 10, 11, 12, 12, 13 }, { 3, 3, 4, 5, 5, 5, 6, 6 } };
static const uint8_t ship_col[2][8] = { { 0, 0, 0, 0, 1, 2, 3, 4 }, { 0, 0, 0, 0, 0, 0, 1, 1 } };

uint8_t trail_draw(uint8_t oam, uint8_t px, uint8_t py, uint8_t cam_y) BANKED {
    // the view turned round (mirror portal), or its curtain is over the sprites
    if (tr_rev != view_rev || mirror_fx_state) {
        tr_rev = view_rev;
        trail_reset();
        return oam;
    }
    if (end_anim_state == END_ANIM_INACTIVE) {
        uint8_t n = 0;
        uint8_t fly = (player.mode == MODE_SHIP || player.mode == MODE_UFO);
        if (fly || player.on_ground) {
            if (tr_wait) tr_wait--;
            else { tr_wait = TRAIL_EVERY - 1u; n = 1; }
            if (!fly && tr_air > 6u) n = BURST;
            tr_air = 0;
        } else if (tr_air != 0xFFu) {
            tr_air++;
        }
        if (n) {
            // the square is at (3, 3) of its tile. The lower back corner of the box (mini: 8 x 7, 4 down),
            // the upper one with the gravity turned; the UFO's: its back, in the middle
            uint8_t bottom = player.mini ? MINI_BOX_BOTTOM : 16u, top = player.mini ? MINI_BOX_TOP : 0u;
            uint8_t y = (uint8_t)(py + 16u - 3u + cam_y);
            if (fly) y += ((uint8_t)(top + bottom) >> 1) - 1u;
            else if (player.gravity_flipped) y += top + 1u;
            else y += bottom - 3u;
            // it starts 1 px inside the player (3 in the mirrored view), behind it (drawn last): it comes out of it
            uint8_t x = (uint8_t)(px + 6u + TRAIL_SPEED);
            if (view_rev) x += 5u;
            else if (player.mini) x += 2u;     // (narrower)
            if (player.mode == MODE_SHIP) {
                // its engine, wherever the tilt has it (the images are drawn as in gameplay.c)
                uint8_t k = ship_tilt >> 2;
                uint8_t m = player.mini ? 1u : 0u;
                const uint8_t *t = m ? ship_row[1] : ship_row[0];
                uint8_t v = t[k];
                y = (uint8_t)(py + cam_y);
                if (player.gravity_flipped) y += (m ? 22u : 24u) - v;
                else y += (m ? 16u : 14u) + v;
                t = m ? ship_col[1] : ship_col[0];
                v = t[k];
                if (view_rev) x = (uint8_t)(px + (m ? 16u : 17u) - v);
                else x = (uint8_t)(px + (m ? 8u : 7u) + v);
            }
            while (n--) {
                add(x, y);
                if (player.gravity_flipped && !fly) y += 3u; else y -= 3u;
                if (view_rev) x -= 4u; else x += 4u;
            }
        }
    }
    // (GB, SGB: the first colour, the second one is too close to the sky)
    tv_big = (_cpu == CGB_TYPE) ? DEATH_TILE_PART_SMALL_CYAN : DEATH_TILE_PART_SMALL_GREEN;
    tv_dx = view_rev ? TRAIL_SPEED : (uint8_t)(0u - TRAIL_SPEED);
    tv_dy = (player.gravity_flipped && player.mode != MODE_SHIP && player.mode != MODE_UFO) ? 1u : 0xFFu;
    tv_cam = cam_y;
    // fewer free slots than particles: the ones past them go
    tv_n = MAX_HARDWARE_SPRITES - oam;
    if (tv_n >= TRAIL_N) tv_n = TRAIL_N;
    else for (uint8_t i = tv_n; i < TRAIL_N; i++) trail_p[i].life = 0;
    if (!tv_n) return oam;
    // (shadow_OAM is page aligned)
    return (uint8_t)(uint16_t)trail_put((uint8_t *)&shadow_OAM[oam]) >> 2;
}
