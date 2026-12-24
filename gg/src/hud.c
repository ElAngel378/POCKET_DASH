#pragma bank 1
// Over the level: percentage, ATTEMPT N, trail, death effect (the GBC's percent_hud.c, trail.c, death_effect.c)
#include <gbdk/platform.h>
#include <stdint.h>
#include "player.h"
#include "hud.h"
#include "settings.h"
#include "sms.h"
#include "../gen/death_tables.h"

#define DEATH(k) FIX_TILE(FIX_DEATH + (k))
#define PART_TINY DEATH(7)

uint8_t hud_n, hud_px, hud_py, hud_tilt;
uint16_t attempt_count;
extern uint16_t stat_attempts;           // (src/stats.c)

static void put(uint8_t x, uint8_t y, uint8_t tile) {
    uint8_t n = sat_n;
    SAT_Y[n] = y;
    sat_n = n + 1u;
    n <<= 1;
    SAT_XT[n] = x;
    SAT_XT[(uint8_t)(n + 1u)] = tile;
}

// ---- percentage: the next one at ceil(p * max / 100), in integer steps
static uint8_t pct_new, pct, rem, step_r, pct_n, pct_x, pct_t[4];
static uint16_t thr, q, step_q;

static void pct_next(void) {
    q += step_q;
    rem += step_r;
    if (rem >= 100u) { rem -= 100u; q++; }
    thr = rem ? (uint16_t)(q + 1u) : q;
}
static void pct_digits(void) {
    uint8_t t = 0, o = pct, n = 0;
    while (o >= 10u) { o -= 10u; t++; }
    if (t) pct_t[n++] = FIX_TILE(t);
    pct_t[n++] = FIX_TILE(o);
    pct_t[n++] = FIX_TILE(FIX_PERCENT);
    pct_n = n;
    pct_new = 1;
    pct_x = (uint8_t)(48u + 80u - (uint8_t)(n << 2));
}
void hud_complete(void) {
    pct = 100;
    pct_digits();
    pct_t[0] = FIX_TILE(1); pct_t[1] = pct_t[2] = FIX_TILE(0); pct_t[3] = FIX_TILE(FIX_PERCENT);
    pct_n = 4;
    pct_x = 48u + 80u - 16u;
}
void hud_again(void) { pct_new = 1; }       // the sprite table was used for something else
void hud_percent(uint16_t cam_x) {
    if (cam_x >= thr && pct < 99u) {
        do { pct++; pct_next(); } while (cam_x >= thr && pct < 99u);
        pct_digits();
    }
    if (!setting_show_percent) hud_n = 0;
    else if (pct_new) {                          // (they stay in the sprite table: nothing else writes the first hud_n)
        uint8_t x = pct_x;
        pct_new = 0;
        sat_n = 0;
        for (uint8_t i = 0; i < pct_n; i++, x += 8u) put(x, 23, pct_t[i]);
        hud_n = sat_n;
    }
    sat_n = hud_n;
}

// ---- ATTEMPT N: in the level where it starts. 8 sprites a line: from 10 on the number is under the word
#define ATT_Y 40u
static uint8_t att_on, att_n, att_num[4], att_dx, att_dy;
static uint16_t att_x, att_y;
#ifndef SMS
static const uint8_t att_word[7] = { 0, 1, 1, 2, 3, 4, 1 };
#endif

void hud_start(uint16_t max_scroll, uint16_t cam_y) {
    pct = 0; q = 0; rem = 0;
    step_q = max_scroll / 100u;
    step_r = (uint8_t)(max_scroll % 100u);
    pct_next();
    pct_digits();
    if (attempt_count < 9999u) attempt_count++;
    stat_attempts++;
    uint16_t v = attempt_count;
    uint8_t n = 0;
    uint8_t d[4];
    do { d[n++] = (uint8_t)(v % 10u); v /= 10u; } while (v);
    att_n = n;
    for (uint8_t i = 0; i < n; i++) att_num[i] = FIX_TILE(d[(uint8_t)(n - 1u - i)]);
#ifndef SMS                                     // (there the borders' sprites leave no room)
    if (n == 1u) { att_x = 60; att_dx = 64; att_dy = 0; }
    else
#endif
    { att_x = 68; att_dx = (uint8_t)(28u - (uint8_t)(n << 2)); att_dy = 10; }
#ifdef SMS
    att_x = 72; att_dx -= 4u;
#endif
    att_x += viewb + 48u;
    att_y = cam_y + ATT_Y;
    att_on = 1;
    hud_trail_reset();
}

void hud_attempt(void) {
    if (!att_on) return;
    int16_t x = (int16_t)(att_x - viewb), y = (int16_t)(att_y - yb);
    if (x <= -32 || view_rev) { att_on = 0; return; }       // scrolled away
    if (y < 8 || y > 168) return;
    // (the number first: past 8 sprites a line, only empty lower halves of letters are lost)
    int16_t d = x + att_dx;
    for (uint8_t i = 0; i < att_n; i++, d += 8) if (d > 40) put((uint8_t)d, (uint8_t)((uint8_t)y + att_dy), att_num[i]);
#ifdef SMS                                      // (6 sprites: with the 2 of the borders a line is full)
    for (uint8_t i = 0; i < 6u; i++, x += 8) if (x > 40) put((uint8_t)x, (uint8_t)y, FIX_TILE(FIX_WORD + i));
#else
    for (uint8_t i = 0; i < 7u; i++, x += 8) if (x > 40) put((uint8_t)x, (uint8_t)y, FIX_TILE(FIX_LETTERS + att_word[i]));
#endif
}

// ---- trail (the view turned round: play.c turns all the sprites)
#define TRAIL_N     8u
#define TRAIL_LIFE  20u
#define TRAIL_EVERY 3u
#define BURST       3u
#define TRAIL_SPEED 2u
typedef struct { uint8_t life, rise, y, x; } Particle;  // y: screen + camera, they stay in the level
static Particle trail_p[TRAIL_N];
static uint8_t tr_next, tr_wait, tr_air, tr_rnd;

void hud_trail_reset(void) {
    for (uint8_t i = 0; i < TRAIL_N; i++) trail_p[i].life = 0;
    tr_wait = tr_air = 0;
}

static void add(uint8_t x, uint8_t y) {
    Particle *p = &trail_p[tr_next];
    tr_next = (tr_next + 1u) & (TRAIL_N - 1u);
    tr_rnd = (uint8_t)((uint8_t)(tr_rnd << 2) + tr_rnd + 17u);
    uint8_t r = tr_rnd >> 3;
    p->life = TRAIL_LIFE - (r & 3u);
    p->x = x;
    p->y = y;
    p->rise = (r & 4u) ? 1u : 3u;
}

// the ship's engine in its image by its tilt / 4: row, columns it is further in. Full size, mini
static const uint8_t ship_row[2][8] = { { 4, 7, 8, 10, 11, 12, 12, 13 }, { 3, 3, 4, 5, 5, 5, 6, 6 } };
static const uint8_t ship_col[2][8] = { { 0, 0, 0, 0, 1, 2, 3, 4 }, { 0, 0, 0, 0, 0, 0, 1, 1 } };

// Moves the particles and draws them from sat_n on
static uint8_t tv_dy, tv_cam;
static void trail_put(void) __naked {
    __asm
        ld      a, (_sat_n)
        exx
        ld      h, #0xDA                ; its y; x and tile: the same place doubled, a page on
        ld      l, a
        exx
        ld      hl, #_trail_p
        ld      a, (_tv_cam)
        ld      c, a
        ld      b, #8                   ; TRAIL_N
1$:
        ld      a, (hl)
        or      a, a
        jr      Z, 6$
        dec     a
        ld      (hl), a
        ld      d, a                    ; life
        inc     hl
        and     a, (hl)
        inc     hl
        jr      NZ, 2$
        ld      a, (_tv_dy)
        add     a, (hl)
        ld      (hl), a
2$:
        ld      a, (hl)
        sub     a, c
        inc     hl
        cp      a, #169
        jr      NC, 7$
        exx
        ld      e, a
        exx
        ld      a, (hl)
        sub     a, #2                   ; TRAIL_SPEED
        cp      a, #41
        jr      C, 7$
        ld      (hl), a
        exx
        ld      d, a
        ld      a, l
        cp      a, #SPR_MAX
        jr      NC, 5$
        ld      (hl), e
        ld      c, l
        inc     h
        sla     l
        ld      (hl), d
        inc     l
        exx
        ld      a, d
        cp      a, #7
        ld      a, #50                  ; DEATH(7), a pixel
        jr      C, 3$
        ld      a, #46                  ; DEATH(5)
3$:
        exx
        ld      (hl), a
        dec     h
        ld      l, c
        inc     l
5$:
        exx
4$:
        inc     hl
        djnz    1$
        exx
        ld      a, l
        exx
        ld      (_sat_n), a
        ret
6$:
        inc     hl
        inc     hl
        inc     hl
        jr      4$
7$:                                     ; off the screen: gone
        dec     hl
        dec     hl
        dec     hl
        ld      (hl), #0
        inc     hl
        inc     hl
        inc     hl
        jr      4$
    __endasm;
}

void hud_trail(void) {
    uint8_t cam = (uint8_t)yb, n = 0;           // sprite y + cam: fixed in the level
    uint8_t g = player.gravity_flipped;
    uint8_t fly = (player.mode == MODE_SHIP || player.mode == MODE_UFO);
    if (fly || player.on_ground) {
        if (tr_wait) tr_wait--;
        else { tr_wait = TRAIL_EVERY - 1u; n = 1; }
        if (!fly && tr_air > 6u) n = BURST;
        tr_air = 0;
    } else if (tr_air != 0xFFu) tr_air++;
    if (n && !end_st) {
        uint8_t m = player.mini ? 1u : 0u;
        uint8_t bottom = m ? MINI_BOX_BOTTOM : 16u, top = m ? MINI_BOX_TOP : 0u;
        uint8_t y = (uint8_t)(hud_py + 20u + cam);
        if (fly) y += ((uint8_t)(top + bottom) >> 1) - 1u;
        else if (g) y += top + 1u;
        else y += bottom - 3u;
        uint8_t x = (uint8_t)(hud_px + 48u);
        if (m) x += 2u;
        if (player.mode == MODE_SHIP) {
            uint8_t k = hud_tilt >> 2, v = ship_row[m][k];
            y = (uint8_t)(hud_py + 7u + cam);
            if (g) y += (m ? 22u : 24u) - v;
            else y += (m ? 16u : 14u) + v;
            x = (uint8_t)(hud_px + (m ? 48u : 47u) + ship_col[m][k]);
        }
        while (n--) {
            add(x, y);
            if (g && !fly) y += 3u; else y -= 3u;
            x += 4u;
        }
    }
    tv_dy = (g && !fly) ? 1u : 0xFFu;
    tv_cam = cam;
    trail_put();
}

// ---- the death effect: an expanding ring and 12 squares
const int8_t death_shake[6][2] = { {2, 1}, {-2, -1}, {1, -1}, {-1, 1}, {1, 0}, {0, 0} };

static void death_put(int8_t dx, int8_t dy, uint8_t tile) {
    // (the effect's sprites: their picture in the top left 8 x 8)
    int16_t x = (int16_t)hud_px + 8 + dx, y = (int16_t)hud_py + 8 + dy;
    if (view_rev) x = 152 - x;
    if (x > -8 && x < 160 && y > -8 && y < 144) put((uint8_t)(x + 48), (uint8_t)(y + 23), tile);
}

void death_sprites(uint8_t frame) {
    uint8_t i;
    if (frame < 24u) {
        const int8_t *c = circle_offsets[frame][0];
        uint8_t t = DEATH(frame >> 3);
        for (i = 0; i < 12u; i++, c += 2) death_put(c[0], c[1], t);
    }
    if (frame < 36u) {
        const int8_t *c = particle_trajectories[0][frame];
        uint8_t a, b;
        if (frame >= 24u) a = b = PART_TINY;
        else if (frame >= 13u) { a = DEATH(5); b = DEATH(6); }
        else { a = DEATH(3); b = DEATH(4); }
        for (i = 0; i < 12u; i++, c += 72) death_put(c[0], c[1], (i & 1u) ? b : a);
    }
}
