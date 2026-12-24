#pragma bank 13
// NEW BEST over the death effect, LEVEL COMPLETE, a level's fades, what is saved of a run
// (the GBC's: new_best.c, state_level_complete.c, death_effect.c end_fx_*, percent_hud.c death_show)
#include <gbdk/platform.h>
#include <stdint.h>
#include <string.h>
#include "play.h"
#include "hud.h"
#include "settings.h"
#include "save_manager.h"
#include "stats.h"
#include "over.h"
#include "finish.h"
#include "../gen/looks.h"
#include "../gen/death_tables.h"

#define SLOT2 (*(volatile uint8_t *)0xFFFF)
#define QUEUE ((uint8_t *)0xD980)
#define ART(n) ((const uint8_t *)(0x8000u + (uint16_t)(n) * 32u))
#define COL(r, g, b) ((uint16_t)(((b) >> 4 << 8) | ((g) >> 4 << 4) | ((r) >> 4)))
#define DEATH(k) FIX_TILE(FIX_DEATH + (k))
#define pal fx_pal                              // the colours shown, before a fade
#define pal_out (level_ram + 132)               // 64: faded (practice mode's checkpoints: over by then)
#define used (level_ram + 480)                  // 448: tiles the screen shows

extern const uint8_t level_save_slot[];         // (in the menus' bank, slot 2)
extern uint16_t stat_attempts;

static void frame(void) {
    uint8_t v;
    do v = VCOUNTER; while (v < 168u || v >= 192u);
    win_upload();
    v = vbl_n;
    enable_interrupts();
    while (vbl_n == v) ;
    q_n = pal_on = 0;
}
static void queue(uint16_t tile, const uint8_t *src, uint8_t blocks) {
    uint8_t *q = QUEUE + (uint8_t)((uint8_t)(q_n << 2) + (uint8_t)(q_n << 1));
    uint16_t a = 0x4000u + (tile << 5);
    q[0] = (uint8_t)a; q[1] = (uint8_t)(a >> 8); q[2] = gg_over_bank;
    q[3] = (uint8_t)(uint16_t)src; q[4] = (uint8_t)((uint16_t)src >> 8); q[5] = blocks;
    q_n++;
}
// A sprite at the GBC's x, y
static void put(uint8_t x, uint8_t y, uint8_t tile) {
    uint8_t n = sat_n;
    if (n >= SPR_MAX) return;
#ifdef SMS
    if ((uint8_t)(x - 8u) > 152u) return;       // (beside the picture)
#endif
    SAT_Y[n] = (uint8_t)(y + 7u);
    sat_n = n + 1u;
    n <<= 1;
    SAT_XT[n] = (uint8_t)(x + 40u);
    SAT_XT[(uint8_t)(n + 1u)] = tile;
}

// ---- fades: 0 black .. 4
static void pal_fade(uint8_t s) {
    const uint8_t *p = (const uint8_t *)pal;
    uint8_t t[16];
    for (uint8_t i = 0; i < 16u; i++) t[i] = (uint8_t)(i * s) >> 2;
    for (uint8_t i = 0; i < 64u; i++) { uint8_t v = p[i]; pal_out[i] = (uint8_t)(t[v >> 4] << 4) | t[v & 15u]; }
    pal_addr = pal_out; pal_on = 1;
}
void level_fade(uint8_t in) BANKED {
    if (in != 2u) memcpy(pal, PAL_RAM, 64);     // (2: the colours LEVEL COMPLETE made)
    for (uint8_t i = 1; i <= 4u; i++) {
        pal_fade((in == 1u) ? i : (uint8_t)(4u - i));
        frame();
        frame();
    }
}

// ---- saving
static uint8_t slot(void) { SLOT2 = 7; return level_save_slot[level_no]; }

uint8_t new_best;
void run_save(void) BANKED {
    uint8_t s = slot(), best = saved_level_progress(s, 0);
    record_level_progress_from_cam(s, cam_px, max_scroll_px, practice);
    stats_flush(s);
    new_best = saved_level_progress(s, 0);
    if (new_best == best) new_best = 0;
}
void stats_save(void) BANKED { stats_flush(slot()); }

// ---- NEW BEST: letters 16 x 16 in the places of ATTEMPT's and in the free ones
#ifdef SMS
#define NB_S 13                         // (the last pairs are the borders')
#define STAR 11
#else
#define NB_S 32
#define STAR 32
#endif
static const uint8_t nb_place[6] = { 24, 26, 28, 30, NB_S, 11 };     // N E W B S T
static const int8_t nb_drop[7] = { -16, -9, -4, 1, 2, 1, 0 };
static uint8_t nb_fall(uint8_t y, uint8_t f) { return (f < 7u) ? (uint8_t)(y + nb_drop[f]) : y; }
static void nb_text(uint8_t y, const uint8_t *g, uint8_t n) {
    uint8_t x = (n == 3u) ? 66u : 58u;          // (15 px each, in the middle)
    for (; n; n--, g++, x += 15u) {
        uint8_t t = FIX_TILE(nb_place[*g]);
        put(x, y, t);
        put((uint8_t)(x + 8u), y, (uint8_t)(t + 2u));
    }
}
void new_best_frame(uint8_t f) BANKED {
    static const uint8_t w1[3] = { 0, 1, 2 }, w2[4] = { 3, 1, 4, 5 };
    q_n = pal_on = 0;
    if (f == 0) {
        for (uint8_t i = 0; i < 6u; i++) queue(FIX_TILE(nb_place[i]), ART(A_NB) + ((uint16_t)i << 7), 4);
        memcpy(pal, PAL_RAM, 64);
        pal[16 + 5] = COL(255, 240, 120); pal[16 + 6] = COL(230, 150, 30);
        FX_PAL_SEND();
    }
    if (f < 6u) return;
    uint8_t y = nb_fall(38, (uint8_t)(f - 6u));
    nb_text(y, w1, 3);
    nb_text((uint8_t)(y + 15u), w2, 4);
    if (f < 24u) return;
    y = nb_fall(73, (uint8_t)(f - 24u));
    uint8_t v = new_best, n = 0, d[4];
    if (v >= 100u) { d[n++] = 1; v -= 100u; }
    uint8_t t = 0;
    while (v >= 10u) { v -= 10u; t++; }
    if (t || n) d[n++] = t;
    d[n++] = v; d[n++] = FIX_PERCENT;
    uint8_t x = (uint8_t)(88u - (uint8_t)(n << 2));
    for (uint8_t i = 0; i < n; i++, x += 8u) put(x, y, FIX_TILE(d[i]));
}

// ---- LEVEL COMPLETE: rising discs that burst, and a splash of stars
typedef struct { uint8_t frame, size, step, cx, cy, shown; } Disc;     // frame 0xFF: idle
typedef struct { uint8_t x, y, life; int8_t vx, vy; } Spark;
#define SPARKS 12u
#define FX_RAM (level_ram + 200)
#define disc ((Disc *)FX_RAM)
#define spark ((Spark *)(FX_RAM + 16))
static uint8_t fx_cur, fx_next, fx_rng;
#define T_STAR_BIG FIX_TILE(STAR)
#define T_STAR_SMALL FIX_TILE(STAR + 1)

static uint8_t fx_rand(void) {
    uint8_t v = VCOUNTER, r = fx_rng;
    r = (uint8_t)((uint8_t)(r << 2) + r);
    r += 17u;
    r += v;
    fx_rng = r;
    return r;
}

static void fx_init(void) {
    memset(FX_RAM, 0, 80);
    Disc *d = disc;
    d->frame = 0xFF; d->cy = 68;
    d++;
    d->frame = 0xFF;
    fx_cur = fx_next = 0;
    queue(T_STAR_BIG, ART(A_STARS), 4);
}
static void fx_splash(void) {
    Spark *s = spark;
    for (uint8_t i = 0; i < SPARKS; i++, s++) {
        uint8_t x = (uint8_t)(24u + (uint8_t)(i * 10u) + (fx_rand() & 7u)), y = (uint8_t)(36u + (fx_rand() & 31u));
        int8_t dx = (int8_t)(x - 88u);
        s->x = x; s->y = y;
        s->vx = (dx > 12) ? 1 : (dx < -12) ? -1 : 0;
        s->vy = (dx > 52 || dx < -52) ? 0 : (y < 50u) ? -1 : 1;
        if (!s->vx && !s->vy) s->vy = -1;
        s->life = (uint8_t)(26u + (fx_rand() & 7u));
    }
}
static void disc_draw(uint8_t k) {
    Disc *d = disc;
    if (k) d++;
    if (d->frame == 0xFFu) return;
    if (d->size < 8u) {
        uint8_t t = FIX_TILE(k ? 24 : 2);               // its 8 sprites, loaded when it grows
        if (d->shown != d->size + 1u && !q_n) {         // (one of them a frame)
            queue(t, ART(A_DISC) + ((uint16_t)d->size << 9), 16);
            d->shown = d->size + 1u;
        }
        if (d->shown) {
            uint8_t x = (uint8_t)(d->cx - 8u), y = d->cy;
            for (uint8_t i = 0; i < 2u; i++, y += 15u) {
                put(x, y, t); put((uint8_t)(x + 8u), y, (uint8_t)(t + 2u));
                put((uint8_t)(x + 15u), y, (uint8_t)(t + 4u)); put((uint8_t)(x + 23u), y, (uint8_t)(t + 6u));
                t += 8u;
            }
        }
    }
    uint8_t f = d->frame, a, b;
    if (f >= 24u) a = b = DEATH(7);
    else if (f >= 13u) { a = DEATH(5); b = DEATH(6); }
    else { a = DEATH(3); b = DEATH(4); }
    const int8_t *p = particle_trajectories[0][f];
    uint8_t cx = (uint8_t)(d->cx + 8u), cy = (uint8_t)(d->cy + 16u);
    for (uint8_t i = 0; i < 12u; i++, p += 72) put((uint8_t)(cx + p[0]), (uint8_t)(cy + p[1]), (i & 1u) ? b : a);
    if (++d->step == 3u) { d->step = 0; d->size++; }
    if (++d->frame >= 28u) d->frame = 0xFF;
}
static void fx_draw(void) {
    static const uint8_t tiles[4] = { DEATH(7), T_STAR_SMALL, T_STAR_BIG, T_STAR_SMALL };
    Spark *s = spark;
    for (uint8_t i = 0; i < SPARKS; i++, s++) {
        uint8_t l = s->life;
        if (!l) continue;
        s->life = --l;
        if (l >= 22u || (l >= 12u ? !(l & 1u) : !(l & 3u))) { s->x += s->vx; s->y += s->vy; }
        if (l > 6u || (l & 1u)) put(s->x, s->y, tiles[((uint8_t)(l + (i << 1)) >> 2) & 3u]);
    }
    Disc *n = disc;
    if (fx_cur) n++;
    if (n->frame == 0xFFu || n->frame >= fx_next) {
        uint8_t y = n->cy;
        if (y < 100u) { y = (uint8_t)(y + 31u + (fx_rand() & 15u)); if (y > 131u) y = 131; }
        else { y = (uint8_t)(y - 31u - (fx_rand() & 15u)); if (y < 68u) y = 68; }
        fx_cur ^= 1u;
        n = disc;
        if (fx_cur) n++;
        n->cx = (uint8_t)(24u + (fx_rand() & 127u));
        n->cy = y;
        n->frame = n->size = n->step = n->shown = 0;
        fx_next = (uint8_t)(18u + (fx_rand() & 3u));
    }
    disc_draw(fx_cur);
    disc_draw(fx_cur ^ 1u);
}

// ---- its text and box, in map cells
static uint8_t skip, fx_go, prev_joy, mx0, my0;
static uint16_t free_t;                 // the next tile to look at

static uint8_t waits(uint8_t n) {       // frames; A: the rest without
    while (n--) {
        if (skip) return 1;
        sat_n = hud_n;
        if (fx_go) fx_draw();
        frame();
        uint8_t j = buttons();
        if (j & (uint8_t)~prev_joy & J_A) skip = 1;
        prev_joy = j;
    }
    return 0;
}
static uint16_t cell_addr(uint8_t x, uint8_t y) {
    uint8_t r = (uint8_t)(my0 + y), c = (uint8_t)(mx0 + x) & 31u;
    while (r >= 28u) r -= 28u;
    return 0x3800u + ((uint16_t)r << 6) + (uint8_t)(c << 1);
}
#define GAP() __asm__("nop\n\tnop\n\tnop\n\tnop\n\tnop\n\tnop")
static void cell(uint8_t x, uint8_t y, uint16_t tile) {
    uint16_t a = cell_addr(x, y) | 0x4000u;
    disable_interrupts();
    VDP_CMD = (uint8_t)a; VDP_CMD = (uint8_t)(a >> 8);
    GAP();
    VDP_DATA = (uint8_t)tile;
    GAP();
    VDP_DATA = (uint8_t)(tile >> 8) | 8u;       // palette 1
    enable_interrupts();
}
static uint16_t cell_read(uint8_t x, uint8_t y) {
    uint16_t a = cell_addr(x, y);
    disable_interrupts();
    VDP_CMD = (uint8_t)a; VDP_CMD = (uint8_t)(a >> 8);
    GAP();
    uint8_t l = VDP_DATA;
    GAP();
    a = ((uint16_t)VDP_DATA << 8) | l;
    enable_interrupts();
    return a;
}
// The colour the level shows around the text: the most common one of the first cell of its background there
static uint8_t level_colour(void) {
    for (uint8_t y = 2; y < 6u; y++) for (uint8_t x = 0; x < 20u; x++) {
        uint16_t w = cell_read(x, y), a = (w & 511u) << 5;
        if (w & 0x0800u) continue;
        uint8_t n[16];
        memset(n, 0, 16);
        disable_interrupts();
        VDP_CMD = (uint8_t)a; VDP_CMD = (uint8_t)(a >> 8);
        for (uint8_t r = 0; r < 8u; r++) {
            GAP(); uint8_t p0 = VDP_DATA;
            GAP(); uint8_t p1 = VDP_DATA;
            GAP(); uint8_t p2 = VDP_DATA;
            GAP(); uint8_t p3 = VDP_DATA;
            for (uint8_t b = 0; b < 8u; b++) {
                uint8_t v = 0;
                if (p3 & 0x80u) v = 8;
                if (p2 & 0x80u) v |= 4u;
                if (p1 & 0x80u) v |= 2u;
                if (p0 & 0x80u) v |= 1u;
                n[v]++;
                p0 <<= 1; p1 <<= 1; p2 <<= 1; p3 <<= 1;
            }
        }
        enable_interrupts();
        uint8_t best = 0;
        for (uint8_t i = 1; i < 16u; i++) if (n[i] > n[best]) best = i;
        if (best == L.sky || best == 6u || best == 7u) return best;     // (the sky, the bricks of the background)
    }
    return L.sky;
}
static uint16_t free_tile(void) {
    while (free_t < 448u && used[free_t]) free_t++;
    return free_t++;
}
// n tiles of the art into free places, their places into at
#define place ((uint16_t *)(level_ram + 930))         // text, box, font: 60 + 10 + 26
static void load(const uint8_t *src, uint8_t n, uint8_t at) {
    uint16_t *p = place + at;
    while (n) {
        uint8_t k = (n > 18u) ? 18u : n;
        n -= k;
        for (; k; k--, src += 32) { uint16_t t = free_tile(); *p++ = t; queue(t, src, 1); }
        sat_n = hud_n;
        frame();
    }
}
#define P_BOX 60u
#define P_FONT 70u
static const uint8_t map_level[64] = { MAP_LC_LEVEL }, map_pract[64] = { MAP_LC_PRACT };
static void text_column(uint8_t row, uint8_t c) {
    const uint8_t *m = (practice ? map_pract : map_level) + (uint8_t)(row << 4) + c;
    uint8_t x = (uint8_t)(2u + c + (row ? 0 : practice ? 1u : 3u));
    for (uint8_t i = 0; i < 2u; i++, row++, m += 16) if (*m != 0xFFu) cell(x, (uint8_t)(2u + row), place[*m]);
}
static uint16_t glyph(char c) {
    static const char set[] = LC_FONT;
    uint8_t i = 0;
    if (c != ' ') { while (set[i] != c) i++; i++; }
    return place[P_FONT + i];
}
static void text(uint8_t x, uint8_t y, const char *s) { for (; *s; s++, x++) cell(x, y, glyph(*s)); }
static void box_row(uint8_t y) {
    uint8_t l = 3, m = 0xFF, r = 4;             // left, middle, right
    const uint16_t *b = place + P_BOX;
    if (y == 8u) { l = 1; m = 0; r = 2; }
    else if (y == 16u) { l = 8; m = 5; r = 9; }
    cell(2, y, b[l]);
    for (uint8_t x = 3; x < 17u; x++)
        cell(x, y, (m == 0xFFu) ? place[P_FONT] : (m == 5u && (x == 9u || x == 10u)) ? b[(uint8_t)(x - 3u)] : b[m]);
    cell(17, y, b[r]);
}
static void buttons_draw(uint8_t sel) {
    text(4, 15, sel ? " RETRY" : ">RETRY");
    text(11, 15, sel ? ">MENU" : " MENU");
}

// 1: again, 0: the menus
uint8_t level_complete(void) BANKED {
    uint8_t s = slot();
    record_level_progress(s, 100, practice);
    if (!practice) record_level_coins(s, coins_taken);
    stats_flush(s);
    skip = fx_go = 0;
    prev_joy = buttons();
    // the map stands on whole cells
    u_hs = view_rev ? (uint8_t)(u_hs & 0xF8u) : (uint8_t)((uint8_t)(u_hs + 7u) & 0xF8u);
    u_vs &= 0xF8u;
    mx0 = (uint8_t)(48u - u_hs) >> 3;
    my0 = (uint8_t)(3u + (u_vs >> 3));
    q_n = a_n = row_on = col_on = cv_n = cell_n = pal_on = 0;
    sat_n = hud_n;
#ifdef SMS
    side_still(1);
#endif
    frame();
#ifdef SMS
    side_still(2);
#endif
    memset(used, 0, 448);
    for (uint8_t y = 0; y < 18u; y++) for (uint8_t x = 0; x < 20u; x++) {
        uint16_t t = cell_read(x, y) & 511u;
        if (t < 448u) used[t] = 1;
    }
    free_t = 72;                                // (below: the sprites this screen uses)
    memcpy(pal, PAL_RAM, 64);
    pal[16] = pal[level_colour()];
    if (practice) { pal[21] = COL(120, 236, 244); pal[22] = COL(44, 170, 220); }
    else { pal[21] = COL(176, 226, 64); pal[22] = COL(104, 178, 28); }
    pal[23] = COL(255, 240, 140); pal[24] = COL(170, 236, 255);
    load(practice ? ART(A_LC_PRACT) : ART(A_LC_LEVEL), practice ? N_LC_PRACT : N_LC_LEVEL, 0);
    FX_PAL_SEND();
    fx_init();
    waits(1);
    fx_go = 1;
    waits(3);
    // both lines grow from the middle outwards
    for (uint8_t c = 0; c < 8u; c++) {
        if (practice) {
            text_column(0, (uint8_t)(7u - c));
            if (c) text_column(0, (uint8_t)(7u + c));
        } else if (c < 5u) {
            text_column(0, (uint8_t)(4u - c));
            text_column(0, (uint8_t)(5u + c));
        }
        text_column(2, (uint8_t)(7u - c));
        text_column(2, (uint8_t)(8u + c));
        waits(2);
    }
    fx_splash();
    waits(120);
    skip = fx_go = 0;
    sat_n = hud_n;
    pal[23] = COL(208, 240, 152); pal[24] = COL(88, 216, 48); pal[25] = COL(153, 78, 0); pal[26] = COL(173, 173, 173);
    FX_PAL_SEND();
    load(ART(A_LC_BOX), 10, P_BOX);
    load(ART(A_LC_FONT), sizeof(LC_FONT), P_FONT);      // (the board's own tile first)
    for (uint8_t y = 8; y <= 16u; y++) { box_row(y); waits(2); }
    text(4, 10, "ATTEMPTS");
    {
        uint16_t v = attempt_count;
        uint8_t x = 15;
        do { cell(x--, 10, glyph((char)('0' + (uint8_t)(v % 10u)))); v /= 10u; } while (v);
    }
    text(4, 12, "COINS");
    {
        uint8_t c = coins_taken;
        cell(13, 12, glyph((char)('0' + (c & 1u) + ((c >> 1) & 1u) + ((c >> 2) & 1u))));
        text(14, 12, "/3");
    }
    if (practice) text(4, 13, "PRACTICE RUN");
    uint8_t sel = 0;
    buttons_draw(0);
    skip = 0;
    while (buttons() & (J_A | J_START | J_B)) frame();
    prev_joy = 0;
    for (;;) {
        frame();
        uint8_t j = buttons(), down = j & (uint8_t)~prev_joy;
        prev_joy = j;
        if (down & (J_LEFT | J_RIGHT)) { sel ^= 1u; buttons_draw(sel); }
        if (down & J_B) sel = 1;
        if (down & (J_A | J_START | J_B)) break;
    }
    while (sfx_on) frame();                     // (the jingle first)
    sat_n = 0;
    frame();
    if (!pcm_play(sel, 1, (const uint8_t *)pal)) level_fade(2);
    mus_on = 0;
    sfx_stop();
    return !sel;
}
