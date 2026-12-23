// The level's end (src/end_wall.c, gameplay.c): the player is pulled into the end wall and goes behind it, then the
// screen shakes. The wall's glow and the particles it pulls in
#include "play.h"
#include "settings.h"
#define PULL_FRAMES 60u
#define SHAKE_FRAMES 108u
#define TARGET_X (SCREEN_W - 64)        // the wall's edge
#define TARGET_Y 64
uint8_t end_st;
int16_t end_x, end_y, end_sx, end_sy;
static uint8_t end_f, rnd, end_t, end_old;
static int16_t end_y0;

void end_reset(void) { end_st = end_t = end_old = 0; end_sx = end_sy = 0; }
void end_start(void) {
    end_st = 1;
    end_f = 0;
    end_y0 = (int16_t)PLAYER_WORLD_Y() + player_draw_dy - (int16_t)cam_py;
    if (end_y0 < 0) end_y0 = 0;
    else if (end_y0 > 143) end_y0 = 143;
    hud_complete();
    // the ship spins into the wall from its tilt (45 - 3 * tilt degrees, to the nearest 15)
    if (player.mode == MODE_SHIP) {
        int8_t st = 3 - (hud_tilt * 3 + 7) / 15;
        player.anim_frame = (st < 0) ? st + 24 : st;
        player.anim_timer = 0;
    }
}
uint8_t end_step(void) {
    if (end_st == 1u) {
        end_f++;
        // t: the pull so far, 0..255, slow at first (its square), and t^2
        uint16_t t = (uint16_t)((uint32_t)end_f * end_f * 256u / (PULL_FRAMES * PULL_FRAMES));
        if (t > 255u) t = 255u;
        uint16_t t2 = (t * t) >> 8;
        end_x = PLAYER_X + (int16_t)(((uint32_t)(t - t2) * end_y0 + (uint32_t)t2 * (TARGET_X - PLAYER_X + 32u)) >> 8);
        end_y = (int16_t)(((uint32_t)(256u - t) * end_y0 + (uint32_t)t2 * TARGET_Y) >> 8);
        player.anim_timer += 10;
        if (player.anim_timer >= 21) {
            player.anim_timer -= 21;
            if (++player.anim_frame >= 24) player.anim_frame = 0;
        }
        if (end_f < PULL_FRAMES) return 1;
        end_st = 2;
        end_f = SHAKE_FRAMES;
        if (setting_sfx_enabled) sfx_play(2, mus_on ? SFX_OVER : SFX_ALONE);
        return 1;
    }
    if (!end_f) { end_sx = end_sy = 0; return 0; }
    end_f--;
    if (setting_effects_enabled) {
        rnd = inportb(0x02) + rnd * 5u + 17u;
        uint8_t v = rnd % 5u, w = (rnd >> 3) % 5u;
        if (v == 2u && w == 2u) v = (rnd & 1u) ? 3 : 1;
        end_sx = (int16_t)v - 2;
        end_sy = (int16_t)w - 2;
    }
    return 1;
}

#define GAP_SHIFT 2
#define LIFE 64u
#define PARTICLES 16u
static void end_put(int16_t x, int16_t y, uint16_t w) {
    if (w && x > -8 && x < (int16_t)SCREEN_W && y > -8 && y < 144 && spr_n < SPR_MAX) put(x, y, w);
}
// From END_AHEAD px before the camera stops
void end_particles(void) {
    uint8_t off = max_scroll_px - cam_px, t = end_t, step = 1, n = PARTICLES, first = 0;
    if (t < LIFE) n = (t >> GAP_SHIFT) + 1u;
    if (end_st == 2u) {
        step += end_f & 1u;
        if (end_f < 50u && end_old < LIFE) end_old += step;
        uint8_t low = t & 3u;
        if (end_old > low) {
            first = (uint8_t)(end_old - low + 3u) >> GAP_SHIFT;
            n = (n > first) ? n - first : 0;
        }
    } else if (end_st && end_f >= 30u) step += end_f & 1u;
    int16_t gy = 1024 - cam_py, x = TARGET_X + off - end_sx - 8;
    if (gy > 144) gy = 144;
    gy -= end_sy;
    // the glow, from the ground up
    if (off < 72u && (end_st != 2u || end_f >= 4u)) {
        uint16_t w = FIX(FIX_END) + ((end_st != 2u || end_f >= 18u) ? 0 : (end_f < 10u) ? 4u : 2u);
        for (int16_t y = gy - 16; y > -16; y -= 16) { end_put(x, y, w); end_put(x, y + 8, w + 1u); }
    }
    BANK1(ws_end_bank);
    const uint16_t __far *p = ROM1(ws_end_addr + (t & 127u) * (PARTICLES * 6u) + first * 6u);
    for (; n; n--, p += 3) {
        int16_t px = x - (uint8_t)(p[0] >> 8), y = gy - 160 + (uint8_t)p[0];
        end_put(px, y, p[1]);
        end_put(px, y + 8, p[2]);
    }
    t += step;
    if (t >= 192u) t -= 128u;
    end_t = t;
}
