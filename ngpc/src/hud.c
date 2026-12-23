// Over the level: percentage, ATTEMPT N, trail, death effect (the GBC's percent_hud.c, trail.c, death_effect.c)
#include "play.h"
#include "settings.h"
#include "../../ws/gen/death_tables.h"

#define DEATH(k) FIX(FIX_DEATH + (k))
#define MID (SCREEN_W / 2u)

int16_t hud_px, hud_py;
uint8_t hud_tilt;
uint16_t attempt_count;
extern uint16_t stat_attempts;

// ---- percentage: the next one at ceil(p * max / 100), in integer steps
static uint8_t pct, rem, step_r, pct_n, pct_t[4];
static uint16_t thr, q, step_q;
static void pct_next(void) {
    q += step_q;
    rem += step_r;
    if (rem >= 100u) { rem -= 100u; q++; }
    thr = rem ? q + 1u : q;
}
static void pct_digits(void) {
    uint8_t n = 0;
    if (pct >= 100u) pct_t[n++] = 1;
    if (pct >= 10u) pct_t[n++] = pct / 10u % 10u;
    pct_t[n++] = pct % 10u;
    pct_t[n++] = FIX_PERCENT;
    pct_n = n;
}
void hud_complete(void) { pct = 100; pct_digits(); }
void hud_percent(void) {
    if (cam_px >= thr && pct < 99u) {
        do { pct++; pct_next(); } while (cam_px >= thr && pct < 99u);
        pct_digits();
    }
    if (!setting_show_percent) return;
    int16_t x = MID - (pct_n << 2);
    for (uint8_t i = 0; i < pct_n; i++, x += 8) put(x, -UP, FIX(pct_t[i]));
}

// ---- ATTEMPT N: stays in the level where it starts
static uint8_t att_on, att_n, att_t[12];
static int16_t att_x, att_y;
void hud_start(void) {
    static const uint8_t word[8] = { 0, 1, 1, 2, 3, 4, 1, 255 };
    pct = 0; q = 0; rem = 0;
    step_q = max_scroll_px / 100u;
    step_r = max_scroll_px % 100u;
    pct_next();
    pct_digits();
    if (attempt_count < 9999u) attempt_count++;
    stat_attempts++;
    uint8_t n = 0, d[4], k = 0;
    for (; n < 8u; n++) att_t[n] = (n == 7u) ? 255u : FIX_LETTERS + word[n];
    uint16_t v = attempt_count;
    do { d[k++] = v % 10u; v /= 10u; } while (v);
    while (k) att_t[n++] = d[--k];
    att_n = n;
    att_x = view + MID + 16 - (n << 2);         // a bit right of the middle, as on the GBC
    att_y = cam_py + 40;
    att_on = 1;
    hud_trail_reset();
}
void hud_attempt(void) {
    if (!att_on) return;
    int16_t x = att_x - view, y = att_y - cam_py;
    if (x + (att_n << 3) <= 0 || view_rev) { att_on = 0; return; }
    if (y <= -8 - UP || y >= 144) return;
    for (uint8_t i = 0; i < att_n; i++, x += 8)
        if (att_t[i] != 255u && x > -8 && x < (int16_t)SCREEN_W) put(x, y, FIX(att_t[i]));
}

// ---- trail
#define TRAIL_N     8u
#define TRAIL_LIFE  20u
#define TRAIL_EVERY 3u
#define BURST       3u
#define TRAIL_SPEED 2
typedef struct { uint8_t life, rise; int16_t x, y; } Particle;      // x: on the screen, y: in the level
static Particle trail_p[TRAIL_N];
static uint8_t tr_next, tr_wait, tr_air, tr_rnd;
void hud_trail_reset(void) {
    for (uint8_t i = 0; i < TRAIL_N; i++) trail_p[i].life = 0;
    tr_wait = tr_air = 0;
}
static void add(int16_t x, int16_t y) {
    Particle *p = &trail_p[tr_next];
    tr_next = (tr_next + 1u) & (TRAIL_N - 1u);
    tr_rnd = tr_rnd * 5u + 17u;
    uint8_t r = tr_rnd >> 3;
    p->life = TRAIL_LIFE - (r & 3u);
    p->x = x;
    p->y = y;
    p->rise = (r & 4u) ? 1u : 3u;
}
// the ship's engine in its image by its tilt / 4: row, columns it is further in. Full size, mini
static const uint8_t ship_row[2][8] = { { 4, 7, 8, 10, 11, 12, 12, 13 }, { 3, 3, 4, 5, 5, 5, 6, 6 } };
static const uint8_t ship_col[2][8] = { { 0, 0, 0, 0, 1, 2, 3, 4 }, { 0, 0, 0, 0, 0, 0, 1, 1 } };

void hud_trail(void) {
    uint8_t n = 0, g = player.gravity_flipped, m = player.mini ? 1u : 0;
    uint8_t fly = (player.mode == MODE_SHIP || player.mode == MODE_UFO);
    if (fly || player.on_ground) {
        if (tr_wait) tr_wait--;
        else { tr_wait = TRAIL_EVERY - 1u; n = 1; }
        if (!fly && tr_air > 6u) n = BURST;
        tr_air = 0;
    } else if (tr_air != 0xFFu) tr_air++;
    if (n && !end_st) {
        int16_t bottom = m ? MINI_BOX_BOTTOM : 16, top = m ? MINI_BOX_TOP : 0;
        int16_t y = hud_py + cam_py - 3, x = hud_px;
        if (fly) y += ((top + bottom) >> 1) - 1;
        else if (g) y += top + 1;
        else y += bottom - 3;
        if (m) x += 2;
        if (player.mode == MODE_SHIP) {
            uint8_t k = hud_tilt >> 2, v = ship_row[m][k];
            y = hud_py + cam_py - 16;
            if (g) y += (m ? 22 : 24) - v;
            else y += (m ? 16 : 14) + v;
            x = hud_px + (m ? 0 : -1) + ship_col[m][k];
        }
        while (n--) {
            add(x, y);
            y += (g && !fly) ? 3 : -3;
            x += 4;
        }
    }
    int8_t dy = (g && !fly) ? 1 : -1;
    Particle *p = trail_p;
    for (uint8_t i = TRAIL_N; i; i--, p++) {
        if (!p->life) continue;
        p->life--;
        if (!(p->life & p->rise)) p->y += dy;
        p->x -= TRAIL_SPEED;
        int16_t y = p->y - cam_py;
        if (p->x <= -8 || y <= -8 - UP || y >= 144) { p->life = 0; continue; }
        if (spr_n < SPR_MAX) put(p->x, y, (p->life < 7u) ? DEATH(7) : DEATH(5));
    }
}

// ---- the death effect: an expanding ring and 12 squares
const int8_t death_shake[6][2] = { {2, 1}, {-2, -1}, {1, -1}, {-1, 1}, {1, 0}, {0, 0} };
static void death_put(int8_t dx, int8_t dy, uint16_t w) {
    int16_t x = hud_px + 8 + dx, y = hud_py + 8 + dy;
    if (view_rev) x = SCREEN_W - 8 - x;
    if (x > -8 && x < (int16_t)SCREEN_W && y > -8 - UP && y < 144) put(x, y, w);
}
void death_burst(int16_t x, int16_t y, uint8_t f) {      // the squares alone, from a disc of LEVEL COMPLETE
    for (uint8_t i = 0; i < 12u; i++) {
        int16_t px = x + particle_trajectories[i][f][0], py = y + particle_trajectories[i][f][1];
        uint8_t t = (f >= 24u) ? 7u : (f >= 13u) ? 5u + (i & 1u) : 3u + (i & 1u);
        if (px > -8 && px < (int16_t)SCREEN_W && py > -8 - UP && py < 144 && spr_n < SPR_MAX) put(px, py, DEATH(t));
    }
}
void death_sprites(uint8_t f) {
    if (f < 24u) for (uint8_t i = 0; i < 12u; i++) death_put(circle_offsets[f][i][0], circle_offsets[f][i][1], DEATH(f >> 3));
    if (f < 36u) for (uint8_t i = 0; i < 12u; i++) {
        uint8_t t = (f >= 24u) ? 7u : (f >= 13u) ? 5u + (i & 1u) : 3u + (i & 1u);
        death_put(particle_trajectories[i][f][0], particle_trajectories[i][f][1], DEATH(t));
    }
}
