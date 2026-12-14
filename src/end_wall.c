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

#define WALL_X 144          // the wall's first column on screen (mirror mode: it ends at WALL_REV_X)
#define WALL_REV_X 16
#define TARGET_Y 64u        // the screen's middle - 8
#define TARGET_PAST 16u     // px past the screen's edge

uint8_t end_x0, end_y0;     // the player on screen at the start
uint8_t end_x, end_y;       // ... and at the frame of the last end_pull_at
static int8_t end_vis;      // columns of its image not behind the wall there (<= 0: none)

uint8_t end_pull_at(uint8_t f) BANKED {
    if (f > END_PULL_FRAMES) f = END_PULL_FRAMES;
    uint8_t t = pull_t[f], t2 = pull_t2[f];
    // x0 + 2t(1-t) * y0/2 + t^2 (target - x0), y0 (1-t) + t^2 target
    uint8_t span = view_rev ? (uint8_t)(end_x0 + TARGET_PAST) : (uint8_t)(160u + TARGET_PAST - end_x0);
    uint8_t d = (uint8_t)(((uint16_t)(uint8_t)(t - t2) * end_y0 + (uint16_t)t2 * span) >> 8);
    end_y = (uint8_t)(((256u - t) * end_y0 + (uint16_t)t2 * TARGET_Y) >> 8);

    // the image's left edge on screen, from end_x (as gameplay.c draws it) and its width
    uint8_t w = player.mini ? 8u : 16u;
    int16_t left;
    if (view_rev) {
        left = (int16_t)end_x0 - d;
        end_x = (uint8_t)left;
        if (player.mini) left += 8;
        else if (player.mode != MODE_BALL) left++;
        left = left + w - WALL_REV_X;       // columns right of the wall
    } else {
        left = (int16_t)end_x0 + d;
        end_x = (uint8_t)left;
        if (!player.mini && player.mode != MODE_BALL) left--;
        left = WALL_X - left;               // columns left of the wall
    }
    if (left >= (int16_t)w) return END_PULL_CLEAR;
    end_vis = (int8_t)left;
    return (left > 0) ? END_PULL_CUT : END_PULL_GONE;
}

// The image at src for frame f (END_PULL_CUT), without what is behind the wall. The level's
// collision table was in scratch_buf: nothing reads it any more (no physics in the pull).
const uint8_t *end_pull_image(const uint8_t *src, uint8_t bank, uint8_t f, uint8_t flipx) BANKED {
    uint8_t *buf = (uint8_t *)(((uint16_t)scratch_buf + 15u) & 0xFFF0u);   // (GDMA: 16 byte aligned)
    fur_copy_banked(buf, src, player.mini ? 32u : 64u, bank);
    end_pull_at(f);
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
