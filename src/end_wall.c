#pragma bank 228
// The level end: the player is pulled into the end wall, and goes behind it (gameplay.c).
//
// The path is GDA's (src/player.c anim_player_to_wall): a quadratic Bezier curve from where the
// player is to 16 px past the screen's edge, 8 px above its middle, the control point half the
// player's screen height up and ahead. t = (frame / 60)^2: slow at first, then fast into the wall.
//
// Behind the wall: the sprites can't be put behind the BG (the sky has no colour 0 to show them,
// and the wall has some, its grid lines), so the player's image is copied to RAM without its
// columns past the wall's edge, and that copy goes to VRAM. Both GB and GBC.

#include <gb/gb.h>
#include <stdint.h>
#include "end_wall.h"
#include "gameplay.h"
#include "scratch.h"
#include "furplayer.h"
#include "death_effect.h"

extern uint8_t view_rev;

// 256 * t and 256 * t^2 of each frame (the last one, 256, is past the wall's edge anyway)
static const uint8_t pull_t[END_PULL_FRAMES + 1] = {
      0,   0,   0,   1,   1,   2,   3,   3,   5,   6,   7,   9,
     10,  12,  14,  16,  18,  21,  23,  26,  28,  31,  34,  38,
     41,  44,  48,  52,  56,  60,  64,  68,  73,  77,  82,  87,
     92,  97, 103, 108, 114, 120, 125, 131, 138, 144, 150, 157,
    164, 171, 178, 185, 192, 200, 207, 215, 223, 231, 239, 248,
    255,
};
static const uint8_t pull_t2[END_PULL_FRAMES + 1] = {
      0,   0,   0,   0,   0,   0,   0,   0,   0,   0,   0,   0,
      0,   1,   1,   1,   1,   2,   2,   3,   3,   4,   5,   6,
      7,   8,   9,  10,  12,  14,  16,  18,  21,  23,  26,  30,
     33,  37,  41,  46,  51,  56,  61,  68,  74,  81,  88,  96,
    105, 114, 123, 134, 144, 156, 168, 181, 194, 209, 224, 239,
    255,
};

#define WALL_X 144          // the wall's first column on screen, + end_wall_off (mirror mode: it ends at WALL_REV_X -)
#define WALL_REV_X 16
#define TARGET_Y 64u        // the screen's middle - 8
#define TARGET_PAST 16u     // px past the screen's edge

uint8_t end_x0, end_y0;     // the player on screen at the start
uint8_t end_x, end_y;       // ... and in this frame
uint8_t end_nx, end_ny;     // ... and in the next one (end_pull_next)
uint8_t end_ncov;           // END_PULL_* of the next one
uint8_t end_wall_off;
static int8_t end_vis;      // columns of its image not behind the wall there (<= 0: none)

void end_pull_next(uint8_t f) BANKED {
    if (f > END_PULL_FRAMES) f = END_PULL_FRAMES;
    uint8_t t = pull_t[f], t2 = pull_t2[f];
    // x0 + 2t(1-t) * y0/2 + t^2 (target - x0), y0 (1-t) + t^2 target
    uint8_t span = view_rev ? (uint8_t)(end_x0 + TARGET_PAST) : (uint8_t)(160u + TARGET_PAST - end_x0);
    uint8_t d = (uint8_t)(((uint16_t)(uint8_t)(t - t2) * end_y0 + (uint16_t)t2 * span) >> 8);
    end_ny = (uint8_t)(((256u - t) * end_y0 + (uint16_t)t2 * TARGET_Y) >> 8);

    // the image's left edge on screen, from end_nx (as gameplay.c draws it) and its width
    uint8_t w = player.mini ? 8u : 16u;
    int16_t left;
    if (view_rev) {
        left = (int16_t)end_x0 - d;
        end_nx = (uint8_t)left;
        if (player.mini) left += 8;
        else if (player.mode != MODE_BALL) left++;
        left = left + w - WALL_REV_X + end_wall_off;       // columns right of the wall
    } else {
        left = (int16_t)end_x0 + d;
        end_nx = (uint8_t)left;
        if (!player.mini && player.mode != MODE_BALL) left--;
        left = WALL_X + end_wall_off - left;               // columns left of the wall
    }
    if (left >= (int16_t)w) { end_ncov = END_PULL_CLEAR; return; }
    end_vis = (int8_t)left;
    end_ncov = (left > 0) ? END_PULL_CUT : END_PULL_GONE;
}

// The image at src for the next frame (END_PULL_CUT), without what is behind the wall. The level's
// collision table was in scratch_buf: nothing reads it any more (no physics in the pull).
const uint8_t *end_pull_image(const uint8_t *src, uint8_t bank, uint8_t flipx) BANKED {
    uint8_t *buf = (uint8_t *)(((uint16_t)scratch_buf + 15u) & 0xFFF0u);   // (GDMA: 16 byte aligned)
    fur_copy_banked(buf, src, player.mini ? 32u : 64u, bank);
    uint8_t n = (uint8_t)end_vis;
    uint8_t l, r;       // the pixels kept in the image's left and right half (mini: both the image's)
    if ((view_rev ? 1u : 0u) == (flipx ? 1u : 0u)) {
        // the image's left n columns
        l = (n >= 8u) ? 0xFFu : (uint8_t)~(0xFFu >> n);
        r = (n > 8u) ? (uint8_t)~(0xFFu >> (uint8_t)(n - 8u)) : 0;
    } else {
        // its right n columns
        r = (n >= 8u) ? 0xFFu : (uint8_t)~(0xFFu << n);
        l = (n > 8u) ? (uint8_t)~(0xFFu << (uint8_t)(n - 8u)) : 0;
        if (player.mini) l = r;
    }
    uint8_t *p = buf;
    uint8_t i;
    for (i = 32u; i; i--) *p++ &= l;
    if (!player.mini) for (i = 32u; i; i--) *p++ &= r;
    return buf;
}

// The particles: 16 sprites of 1..4 squares, one started every 4 steps and each on its way for 64.
// Where they all are at each step is a table (its 128 steps repeat), the newest first, so the k-th
// one is (step & 3) + 4 k steps old: no state per particle, and the DMG only has to copy them.
#define GAP_SHIFT 2
#define LIFE 64u
#define GLOW_FULL  END_WALL_TILE_BASE
#define GLOW_THIN  (END_WALL_TILE_BASE + 2)
#define GLOW_LAST  (END_WALL_TILE_BASE + 4)
#define GLOW_PROP  0x17     // CGB: the % display's palette 7 (light blue, white). DMG: OBP1, the player's

uint8_t end_particle_t;
static uint8_t end_particle_old;    // steps since the last one started (0: they still do)

// The two loops are in asm: in C they took ~20 lines of a DMG frame, and levels repeated frames
static uint8_t ep_y, ep_x;      // what they add to each sprite's y and x
static uint8_t ep_tile, ep_prop;
static uint8_t ep_neg;                          // 0xFF: x goes down with the distance (x = ep_x + ~d)
static uint8_t ep_n;                            // sprites left to draw

// The glow: sprites from y ep_y up to the top of the screen, at most ep_n. o: in DE
static uint8_t *glow_put(uint8_t *o) __naked {
    (void)o;
    __asm
        ld      h, d
        ld      l, e
        ld      a, (_ep_x)
        ld      b, a
        ld      a, (_ep_tile)
        ld      c, a
        ld      a, (_ep_prop)
        ld      d, a
        ld      a, (_ep_n)
        ld      e, a
        ld      a, (_ep_y)
    1$:
        ld      (hl+), a
        ld      (hl), b
        inc     l
        ld      (hl), c
        inc     l
        ld      (hl), d
        inc     l
        dec     e
        jr      Z, 2$
        sub     a, #16
        jr      Z, 2$
        cp      a, #200
        jr      C, 1$
    2$:
        ld      a, e
        ld      (_ep_n), a
        ld      b, h
        ld      c, l
        ret
    __endasm;
}

// ep_n entries of end_particle_steps from p on (in BC), those on screen. o: in DE
static uint8_t *particles_put(uint8_t *o, const uint8_t *p) __naked {
    (void)o; (void)p;
    __asm
        ld      h, b
        ld      l, c
        ld      a, (_ep_n)
        ld      b, a
        ld      a, (_ep_x)
        ld      c, a
    1$:
        ld      a, (_ep_y)
        add     a, (hl)
        inc     hl
        cp      a, #200             ; off the top (it wraps)
        jr      NC, 4$
        ld      (de), a
        ld      a, (_ep_neg)
        xor     a, (hl)
        inc     hl
        add     a, c
        cp      a, #168             ; off the side
        jr      NC, 5$
        inc     e
        ld      (de), a
        inc     e
        ld      a, (hl+)
        ld      (de), a
        inc     e
        ld      a, (hl+)
        ld      (de), a
        inc     e
    2$:
        dec     b
        jr      NZ, 1$
        ld      b, d
        ld      c, e
        ret
    4$:
        inc     hl
    5$:
        xor     a, a                ; its y may be in the slot: if no other one takes the slot, it
        ld      (de), a             ; would show the old sprite there
        inc     hl
        inc     hl
        jr      2$
    __endasm;
}

uint8_t end_particles_draw(uint8_t oam, uint8_t off, uint8_t ground, uint8_t shake_x) BANKED {
    if (oam >= MAX_HARDWARE_SPRITES) return oam;
    uint8_t *o = (uint8_t *)&shadow_OAM[oam];
    uint8_t left = (uint8_t)(MAX_HARDWARE_SPRITES - oam);
    uint8_t t = end_particle_t;
    const uint8_t *p = end_particle_steps[t & 127u];
    uint8_t step = 1, n = END_PARTICLE_SPRITES;

    // the x of a sprite touching the wall
    ep_neg = view_rev ? 0 : 0xFF;
    ep_x = (view_rev ? (uint8_t)(WALL_REV_X + 8 - off) : (uint8_t)(WALL_X + off)) - shake_x;

    if (t < LIFE) n = (uint8_t)((t >> GAP_SHIFT) + 1u);     // the first ones: none older than t
    if (end_anim_state == END_ANIM_INACTIVE) {
        end_particle_old = 0;
    } else {
        // faster as the player is pulled in; the last ones get to the wall as the shake ends
        if (end_anim_state == END_ANIM_SHAKE) {
            step += end_shake_timer & 1u;
            if (end_shake_timer < 50u && end_particle_old < LIFE) end_particle_old += step;
            uint8_t low = t & ((1u << GAP_SHIFT) - 1u);
            if (end_particle_old > low) {
                low = (uint8_t)(end_particle_old - low + 3u) >> GAP_SHIFT;
                n = (n > low) ? (uint8_t)(n - low) : 0;
                p += (uint8_t)(low << 2);
            }
        } else if (end_anim_frame >= 30u) {
            step += end_anim_frame & 1u;
        }
    }
    t += step;
    if (t >= 192u) t -= 128u;
    end_particle_t = t;

    // the glow, from the ground up; it goes out at the end of the shake
    if (off < 24u && (end_anim_state != END_ANIM_SHAKE || end_shake_timer >= 4u)) {
        ep_tile = GLOW_FULL;
        if (end_anim_state == END_ANIM_SHAKE) {
            if (end_shake_timer < 10u) ep_tile = GLOW_LAST;
            else if (end_shake_timer < 18u) ep_tile = GLOW_THIN;
        }
        ep_prop = view_rev ? (GLOW_PROP | S_FLIPX) : GLOW_PROP;
        ep_y = ground;
        ep_n = left;
        o = glow_put(o);
        left = ep_n;
    }

    if (n > left) n = left;
    if (n) {
        ep_n = n;
        ep_y = (uint8_t)(ground - 144u);
        if (ep_neg) ep_x++;         // (~d is -d - 1)
        o = particles_put(o, p);
    }
    return (uint8_t)(uint16_t)o >> 2;   // (shadow_OAM is page aligned)
}
