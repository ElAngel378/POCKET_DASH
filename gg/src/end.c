// The level's end (src/end_wall.c, gameplay.c): the player is pulled into the end wall and goes behind it (its
// picture is cut at the wall's edge), then the screen shakes. The wall's glow and the particles it pulls in.
#pragma bank 1
#include <gbdk/platform.h>
#include <stdint.h>
#include "over.h"
#include "../gen/looks.h"
#include "player.h"
#include "gglevel.h"
#include "hud.h"
#include "settings.h"
#define SLOT2 (*(volatile uint8_t *)0xFFFF)
#define PLAYER_WORLD_Y() ((uint16_t)(player.y_base + player.world_y.b.h))
#define PULL_FRAMES 60u
#define SHAKE_FRAMES 108u
#define WALL_X 144
#define TARGET_Y 64u
#define TARGET_PAST 16u
#define END_PULL_FRAMES PULL_FRAMES
extern uint16_t cam_px, cam_py, max_scroll_px;
extern uint8_t scratch_buf[];

uint8_t end_st;                     // 0: the level goes on, 1: the pull, 2: the shake
uint8_t end_x, end_y;               // the player on screen in the pull (not mirrored)
uint8_t end_vis;                    // columns of its picture not behind the wall, 16: all
int8_t end_sx, end_sy;              // the shake
uint8_t end_tile[56];               // the level's sprite tiles: glow, particles, 4 flips each
static uint8_t end_f, end_t, end_old, end_y0, rnd;

// 256 * t and 256 * t^2 of each frame (the last one, 256, is past the wall's edge anyway)
static const uint8_t pull_t[PULL_FRAMES + 1] = {
      0,   0,   0,   1,   1,   2,   3,   3,   5,   6,   7,   9,
     10,  12,  14,  16,  18,  21,  23,  26,  28,  31,  34,  38,
     41,  44,  48,  52,  56,  60,  64,  68,  73,  77,  82,  87,
     92,  97, 103, 108, 114, 120, 125, 131, 138, 144, 150, 157,
    164, 171, 178, 185, 192, 200, 207, 215, 223, 231, 239, 248,
    255,
};
static const uint8_t pull_t2[PULL_FRAMES + 1] = {
      0,   0,   0,   0,   0,   0,   0,   0,   0,   0,   0,   0,
      0,   1,   1,   1,   1,   2,   2,   3,   3,   4,   5,   6,
      7,   8,   9,  10,  12,  14,  16,  18,  21,  23,  26,  30,
     33,  37,  41,  46,  51,  56,  61,  68,  74,  81,  88,  96,
    105, 114, 123, 134, 144, 156, 168, 181, 194, 209, 224, 239,
    255,
};

void end_reset(void) {
    end_st = 0; end_t = 0; end_old = 0;
    end_vis = 16;
}
void end_start(void) {
    end_st = 1;
    end_f = 0;
    int16_t y = (int16_t)PLAYER_WORLD_Y() + player_draw_dy - (int16_t)cam_py;
    end_y0 = (y < 0) ? 0 : (y > 143) ? 143u : (uint8_t)y;
    hud_complete();
    // the ship spins into the wall from its tilt (45 - 3 * tilt degrees, to the nearest 15)
    if (player.mode == MODE_SHIP) {
        uint8_t t = (uint8_t)(hud_tilt * 3u + 7u);
        int8_t st = 3;
        while (t >= 15u) { t -= 15u; st--; }
        player.anim_frame = (uint8_t)((st < 0) ? st + 24 : st);
        player.anim_timer = 0;
    }
}

static void shake_next(void) {
    uint8_t v = VCOUNTER;
    v += rnd;
    v += (uint8_t)(rnd << 2);
    v += 17u;
    rnd = v;
    uint8_t w = v >> 3;
    while (v >= 5u) v -= 5u;
    while (w >= 5u) w -= 5u;
    if (v == 2u && w == 2u) { v = 1; if (rnd & 1u) v = 3; }
    v -= 2u;
    w -= 2u;
    end_sx = (int8_t)v;
    end_sy = (int8_t)w;
}

// A frame of it. 0: over, 1: it goes on, 2: the shake starts
uint8_t end_step(void) {
    if (end_st == 1u) {
        uint8_t f = ++end_f;
        uint8_t t = pull_t[f], t2 = pull_t2[f];
        end_x = (uint8_t)(32u + (uint8_t)(((uint16_t)(uint8_t)(t - t2) * end_y0 + (uint16_t)t2 * (128u + TARGET_PAST)) >> 8));
        end_y = (uint8_t)(((256u - t) * end_y0 + (uint16_t)t2 * TARGET_Y) >> 8);
        uint8_t l = end_x;
        if (!player.mini && player.mode != MODE_BALL) l--;
        end_vis = (l >= WALL_X) ? 0 : ((uint8_t)(WALL_X - l) > 16u) ? 16u : (uint8_t)(WALL_X - l);
        player.anim_timer += 10;
        if (player.anim_timer >= 21) {
            player.anim_timer -= 21;
            player.anim_frame++;
            if (player.anim_frame >= 24) player.anim_frame = 0;
        }
        if (f < PULL_FRAMES) return 1;
        end_st = 2;
        sfx_play((const uint8_t *)A_SFX_DONE);
        end_f = SHAKE_FRAMES;
        end_vis = 0;
        end_sx = end_sy = 0;
        return 2;
    }
    if (!end_f) return 0;
    end_f--;
    if (setting_effects_enabled) shake_next();
    return 1;
}

// the player's 4 tiles (slot 2 has them) without the columns behind the wall -> their copy
uint8_t *end_cut(const uint8_t *src) {
    uint8_t n = end_vis, l, r;
    static const uint8_t left[9] = { 0, 0x80, 0xC0, 0xE0, 0xF0, 0xF8, 0xFC, 0xFE, 0xFF }, right[9] = { 0, 1, 3, 7, 15, 31, 63, 127, 255 };
    const uint8_t *m = view_rev ? right : left;
    l = m[(n > 8u) ? 8u : n];
    r = m[(n > 8u) ? (uint8_t)(n - 8u) : 0];
    if (player.mode == MODE_CUBE) {
        if (player.mini) r = 0;         // (its picture has only the left half)
        else if (view_rev) { uint8_t k = l; l = r; r = k; }     // (its halves change places: player_draw)
    }
    uint8_t *p = scratch_buf;           // (the collision table was there: no physics any more)
    uint8_t i;
    for (i = 64u; i; i--) *p++ = *src++ & l;
    for (i = 64u; i; i--) *p++ = *src++ & r;
    return scratch_buf;
}

#define GAP_SHIFT 2
#define LIFE 64u
#define PARTICLES 16u
// From 104 px before the camera stops
void end_particles(void) {
    uint8_t off = (uint8_t)(max_scroll_px - cam_px);
    uint8_t t = end_t, step = 1, n = PARTICLES, first = 0;
    if (t < LIFE) n = (uint8_t)((t >> GAP_SHIFT) + 1u);
    if (end_st == 2u) {
        step += end_f & 1u;
        if (end_f < 50u && end_old < LIFE) end_old += step;
        uint8_t low = t & 3u;
        if (end_old > low) {
            low = (uint8_t)(end_old - low + 3u) >> GAP_SHIFT;
            n = (n > low) ? (uint8_t)(n - low) : 0;
            first = low;
        }
    } else if (end_st && end_f >= 30u) step += end_f & 1u;
    uint16_t ground = 1024u - cam_py;
    uint8_t gy = (uint8_t)((ground > 144u) ? 144u : ground);
    uint8_t sx = 0;
    if (end_st == 2u) { gy -= (uint8_t)end_sy; sx = (uint8_t)end_sx; }
    // the glow, from the ground up
    uint8_t s = sat_n;
    uint8_t *xt = SAT_XT + (uint8_t)(s << 1);
    if (off < 24u && (end_st != 2u || end_f >= 4u)) {
        uint8_t tile = end_tile[(end_st == 2u) ? ((end_f < 10u) ? 8 : (end_f < 18u) ? 4 : 0) : 0];
        uint8_t x = (uint8_t)(WALL_X + 40u + off) - sx;
        for (uint8_t y = gy; s < SPR_MAX;) {            // (y: its lower edge)
            SAT_Y[s] = (uint8_t)(y + 7u);
            s++;
            *xt++ = x; *xt++ = tile;
            if (y <= 16u) break;
            y -= 16u;
        }
    }
    if (n) {
        SLOT2 = gg_end_bank;
        const uint8_t *p = (const uint8_t *)0x8000u + ((uint16_t)(t & 127u) << 5) + ((uint16_t)(t & 127u) << 4) + (uint8_t)((uint8_t)(first << 1) + first);
        uint8_t ey = (uint8_t)(gy - 144u), ex = (uint8_t)(WALL_X + off) - sx;
        for (; n && s < SPR_MAX; n--, p += 3) {
            uint8_t y = (uint8_t)(ey + p[0]), x = (uint8_t)(ex - p[1]);
            if (y >= 160u || x >= 168u) continue;
            SAT_Y[s] = (uint8_t)(y + 7u);
            s++;
            *xt++ = (uint8_t)(x + 40u); *xt++ = end_tile[p[2]];
        }
    }
    sat_n = s;
    t += step;
    if (t >= 192u) t -= 128u;
    end_t = t;
}
