// NEW BEST over the death effect, LEVEL COMPLETE, what is saved of a run (the GBC's new_best.c, state_level_complete.c,
// death_effect.c end_fx_*). From ws/src/finish.c
#include "play.h"
#include <string.h>
#include "settings.h"
#include "save_manager.h"
#include "stats.h"
#include "gbc.h"
#include "../gen/looks.h"

extern const uint8_t __far level_save_slot[];
extern uint8_t seen;

// ---- saving
uint8_t new_best;
void run_save(void) {
    uint8_t s = level_save_slot[level_no], best = saved_level_progress(s, 0);
    record_level_progress_from_cam(s, cam_px, max_scroll_px, practice);
    stats_flush(s);
    new_best = saved_level_progress(s, 0);
    if (new_best == best) new_best = 0;
}
void stats_save(void) { stats_flush(level_save_slot[level_no]); }

#define PAL_TEXT 14u                    // sprite palettes the level's own ones over it do not use
#define PAL_FX 15u
static uint16_t art_pal;
static void art(int16_t x, int16_t y, uint8_t k, uint16_t flip) { put(x, y, place[k] | FRONT | art_pal | flip); }
static void colours(uint8_t pal, const uint16_t *c) { for (uint8_t i = 1; i < 4u; i++) ((uint16_t *)PALS)[(pal << 2) + i] = lvl_pal[(pal << 2) + i] = *c++; }

// ---- NEW BEST: the letters fall in, then the percentage
static int16_t nb_fall(int16_t y, uint8_t f) {
    static const int8_t drop[7] = { -16, -9, -4, 1, 2, 1, 0 };
    return (f < 7u) ? y + drop[f] : y;
}
static void nb_text(int16_t y, const uint8_t *g, uint8_t n) {
    static const uint8_t width[6] = { NB_WIDTH };
    uint8_t w = 0;
    for (uint8_t i = 0; i < n; i++) w += width[g[i]];
    int16_t x = 80 - (w >> 1);
    for (; n; n--, g++) {
        for (uint8_t k = 0; k < 4u; k++) art(x + ((k & 2u) << 2), y + ((k & 1u) << 3), (*g << 2) + k, 0);
        x += width[*g];
    }
}
void new_best_frame(uint8_t f) {
    static const uint8_t w1[3] = { 0, 1, 2 }, w2[4] = { 3, 1, 4, 5 };
    static const uint16_t col[3] = { NB_COLOURS };
    if (f == 0) {
        tiles_scan();
        tiles_take(0, A_NB, N_NB);
        colours(PAL_TEXT, col);
        art_pal = PAL_TEXT << 9;
    }
    if (f < 6u) return;
    int16_t y = nb_fall(22, f - 6u);
    nb_text(y, w1, 3);
    nb_text(y + 15, w2, 4);
    if (f < 24u) return;
    y = nb_fall(57, f - 24u);
    uint8_t v = new_best, n = 0, d[4];
    if (v >= 100u) d[n++] = 1;
    if (v >= 10u) d[n++] = v / 10u % 10u;
    d[n++] = v % 10u; d[n++] = FIX_PERCENT;
    int16_t x = 80 - (n << 2);
    for (uint8_t i = 0; i < n; i++, x += 8) put(x, y, FIX(d[i]));
}

// ---- LEVEL COMPLETE. Rising discs that burst, a splash of stars
typedef struct { uint8_t frame, size, step, cx, cy; } Disc;     // frame 0xFF: idle
typedef struct { uint8_t x, y, life; int8_t vx, vy; } Spark;
#define SPARKS 12u
static struct { Disc disc[2]; Spark spark[SPARKS]; uint8_t cur, next, rng; } fxs;
#define P_FX   0u                       // places: discs and stars, text, box, font
#define P_TEXT N_FX
#define P_BOX  (P_TEXT + N_LC_PRACT)
#define P_FONT (P_BOX + N_BOX)
#define STAR_BIG 32u
#define STAR_SMALL 34u

static uint8_t rnd(void) { return fxs.rng = fxs.rng * 5u + 17u + REG8(0x8009); }
static void fx_init(void) {
    memset(&fxs, 0, sizeof(fxs));
    fxs.disc[0].frame = fxs.disc[1].frame = 0xFF;
    fxs.disc[0].cy = 68;
}
static void fx_splash(void) {
    for (uint8_t i = 0; i < SPARKS; i++) {
        Spark *s = &fxs.spark[i];
        uint8_t x = 24u + i * 10u + (rnd() & 7u), y = 36u + (rnd() & 31u);
        int8_t dx = x - 88u;
        s->x = x; s->y = y;
        s->vx = (dx > 12) ? 1 : (dx < -12) ? -1 : 0;
        s->vy = (dx > 52 || dx < -52) ? 0 : (y < 50u) ? -1 : 1;
        if (!s->vx && !s->vy) s->vy = -1;
        s->life = 26u + (rnd() & 7u);
    }
}
static void disc_draw(Disc *d) {
    if (d->frame == 0xFFu) return;
    int16_t x = -16 + d->cx, y = d->cy - 16;
    if (d->size < 8u) {                 // a quarter, 16 x 16, four times
        uint8_t t = d->size << 2;
        for (uint8_t k = 0; k < 4u; k++) {
            uint8_t dx = (k & 2u) << 2, dy = (k & 1u) << 3;
            art(x + dx, y + dy, t + k, 0);
            art(x + 23 - dx, y + dy, t + k, HFLIP);
            art(x + dx, y + 23 - dy, t + k, 0x4000u);
            art(x + 23 - dx, y + 23 - dy, t + k, 0xC000u);
        }
    }
    death_burst(x + 16, y + 16, d->frame);
    if (++d->step == 3u) { d->step = 0; d->size++; }
    if (++d->frame >= 28u) d->frame = 0xFF;
}
static void fx_draw(void) {
    art_pal = PAL_FX << 9;
    static const uint8_t tiles[4] = { 255, STAR_SMALL, STAR_BIG, STAR_SMALL };
    for (uint8_t i = 0; i < SPARKS; i++) {
        Spark *s = &fxs.spark[i];
        uint8_t l = s->life;
        if (!l) continue;
        s->life = --l;
        if (l >= 22u || (l >= 12u ? !(l & 1u) : !(l & 3u))) { s->x += s->vx; s->y += s->vy; }
        if (l > 6u || (l & 1u)) {
            uint8_t t = tiles[((uint8_t)(l + (i << 1)) >> 2) & 3u];
            int16_t x = -8 + s->x, y = s->y - 16;
            if (t == 255u) put(x, y, FIX(FIX_DEATH + 7));
            else { art(x, y, t, 0); art(x, y + 8, t + 1u, 0); }
        }
    }
    Disc *n = &fxs.disc[fxs.cur];
    if (n->frame == 0xFFu || n->frame >= fxs.next) {
        uint8_t y = n->cy;
        if (y < 100u) { y += 31u + (rnd() & 15u); if (y > 131u) y = 131; }
        else { y -= 31u + (rnd() & 15u); if (y < 68u) y = 68; }
        fxs.cur ^= 1u;
        n = &fxs.disc[fxs.cur];
        n->cx = 24u + (rnd() & 127u);
        n->cy = y;
        n->frame = n->size = n->step = 0;
        fxs.next = 18u + (rnd() & 3u);
    }
    disc_draw(n);
    disc_draw(&fxs.disc[fxs.cur ^ 1u]);
}

static uint8_t skip, fx_go, prev_joy, mx0, my0, text_n;         // text_n: columns shown from the middle
static uint16_t *map_at(uint8_t x, uint8_t y) { return (uint16_t *)MAP2 + (((uint16_t)((my0 + y) & 31u) << 5) | ((mx0 + x) & 31u)); }
// How many of the visible cells use each palette of the level's plane, without the box's when it is there
static uint16_t uses[16];
static void uses_count(uint8_t box) {
    memset(uses, 0, sizeof(uses));
    for (uint8_t y = 0; y < 19u; y++) for (uint8_t x = 0; x < 20u; x++) {
        if (box && x >= 2u && x < 18u && y >= 9u && y < 18u) continue;
        uint16_t w = *map_at(x, y);
        if ((w & 511u) != SKY_AT - 1u) uses[w >> 9 & 15u]++;
    }
}
static uint8_t least(void) {
    uint8_t m = 0;
    for (uint8_t i = 1; i < 16u; i++) if (uses[i] < uses[m]) m = i;
    return m;
}
static uint8_t text_pal;                // the text is in the level's cells where they are empty (0xFF: no palette is free), else sprites
static const uint8_t map_level[64] = { MAP_LC_LEVEL }, map_pract[64] = { MAP_LC_PRACT };
static void text_draw(void) {
    art_pal = PAL_TEXT << 9;
    const uint8_t *m = practice ? map_pract : map_level;
    for (uint8_t r = 0; r < 4u; r++) for (uint8_t c = 0; c < 16u; c++, m++) {
        if (*m == 0xFFu) continue;
        uint8_t mid = (r >= 2u) ? 8u : practice ? 7u : 5u;      // (PRACTICE has a middle column)
        uint8_t out = (c >= mid) ? c - mid + ((r < 2u && practice) ? 0 : 1) : mid - c;
        if (r < 2u && practice) out++;
        if (out > text_n) continue;
        int16_t x = 16 + (c << 3) + ((r >= 2u) ? 0 : practice ? 8 : 24);
        if (text_pal != 0xFFu) {
            uint16_t *d = map_at(x >> 3, r + 3u), w = place[P_TEXT + *m] | (uint16_t)text_pal << 9;
            if (*d == w) continue;
            if ((*d & 511u) == SKY_AT - 1u) { *d = w; continue; }
        }
        art(x, 16 + (r << 3), P_TEXT + *m, 0);
    }
}
static void frame(void) {
    spr_n = 0;
    hud_percent();
    text_draw();
    if (fx_go) fx_draw();
    show();
}
static void waits(uint8_t n) {          // frames; A: the rest without
    while (n--) {
        if (skip) return;
        frame();
        uint8_t j = joypad();
        if (j & (uint8_t)~prev_joy & J_A) skip = 1;
        prev_joy = j;
    }
}
// The box: its cells have 4 colours, the first one is on the other plane behind them (there only the background's palette is in use). On the
// level's plane it takes the two palettes that the rest of the picture uses least
static uint8_t bx0, by0, box_pal[2];
uint16_t box_cost;                      // cells of the level whose colours change (for the tests)
#define P_SOLID (P_FONT + N_FONT)
static void cell(uint8_t x, uint8_t y, uint8_t k) {
    uint8_t p = (k >= P_FONT) ? 1u : 0;
    ((uint16_t *)MAP2)[((uint16_t)((my0 + y + 1u) & 31u) << 5) | ((mx0 + x) & 31u)] = place[k] | (uint16_t)box_pal[p] << 9;
    ((uint16_t *)MAP1)[((uint16_t)((by0 + y + 1u) & 31u) << 5) | ((bx0 + x) & 31u)] = place[P_SOLID] | (p + 1u) << 9;
}
static void box_start(void) {
    static const uint16_t c[] = { BOX_COLOURS };
    uses_count(1);
    if (text_pal != 0xFFu) uses[text_pal] = 0xFFFF;
    box_cost = 0;
    for (uint8_t k = 0; k < 2u; k++) {
        uint8_t m = least();
        box_pal[k] = m;
        box_cost += uses[m];
        uses[m] = 0xFFFF;
    }
    // (the cells under the box that use them are only covered later: they may look wrong for a moment, so all at once)
    for (uint8_t k = 0; k < 2u; k++) {
        colours(16u + box_pal[k], c + (k << 2) + 1u);
        ((uint16_t *)(PALS + 256u))[(k << 2) + 5u] = c[k << 2];
    }
    tiles_take(P_SOLID, 0, 1);
    for (uint8_t i = 0; i < 16u; i++) REG8(TILES + (place[P_SOLID] << 4) + i) = 0x55;
}
static void fade_out(void) {
    static const uint16_t c[] = { BOX_COLOURS };
    for (uint8_t s = 4; s--;) {
        colours_show(s);
        for (uint8_t k = 0; k < 2u; k++) ((uint16_t *)(PALS + 256u))[(k << 2) + 5u] = part(c[k << 2], s);
        for (uint8_t v = vbl_n; vbl_n == v;) halt();
    }
}
static uint8_t glyph(char c) {
    static const char set[] = LC_FONT;
    uint8_t i = 0;
    while (set[i] != c) i++;
    return P_FONT + i;
}
static void text(uint8_t x, uint8_t y, const char *s) { for (; *s; s++, x++) cell(x, y, glyph(*s)); }
static void box_row(uint8_t y) {
    uint8_t l = 3, m = 0xFF, r = 4;     // left, middle, right
    if (y == 8u) { l = 1; m = 0; r = 2; }
    else if (y == 16u) { l = 8; m = 5; r = 9; }
    cell(2, y, P_BOX + l);
    for (uint8_t x = 3; x < 17u; x++)
        cell(x, y, (m == 0xFFu) ? P_FONT : (m == 5u && (x == 9u || x == 10u)) ? P_BOX + x - 3u : P_BOX + m);
    cell(17, y, P_BOX + r);
}
static void buttons_draw(uint8_t sel) {
    text(4, 15, sel ? " RETRY" : ">RETRY");
    text(11, 15, sel ? ">MENU" : " MENU");
}

uint8_t level_complete(void) {
    static const uint16_t c1[] = { LC_COLOURS }, c2[] = { LC_PRACT_COLOURS }, c3[] = { FX_COLOURS };
    uint8_t s = level_save_slot[level_no];
    record_level_progress(s, 100, practice);
    if (!practice) record_level_coins(s, coins_taken);
    stats_flush(s);
    skip = fx_go = text_n = 0;
    prev_joy = joypad();
    // the map stands on whole cells
    v_x2 &= 0xF8u; v_y2 &= 0xF8u; v_x1 &= 0xF8u; v_y1 &= 0xF8u;
    mx0 = v_x2 >> 3; my0 = v_y2 >> 3; bx0 = v_x1 >> 3; by0 = v_y1 >> 3;
    fx_init();
    spr_n = 0;
    hud_percent();
    show();
    tiles_scan();
    tiles_take(P_FX, A_FX, N_FX);
    if (practice) tiles_take(P_TEXT, A_LC_PRACT, N_LC_PRACT);
    else tiles_take(P_TEXT, A_LC_LEVEL, N_LC_LEVEL);
    tiles_take(P_BOX, A_BOX, N_BOX);
    tiles_take(P_FONT, A_FONT, N_FONT);
    colours(PAL_TEXT, practice ? c2 : c1);
    colours(PAL_FX, c3);
    uses_count(0);
    text_pal = least();
    if (uses[text_pal]) text_pal = 0xFF;
    else colours(16u + text_pal, practice ? c2 : c1);
    fx_go = 1;
    waits(4);
    // both lines grow from the middle outwards
    for (uint8_t c = 0; c < 8u; c++) { text_n = c + 1u; waits(2); }
    text_n = 8;
    fx_splash();
    waits(120);
    skip = fx_go = 0;
    box_start();
    for (uint8_t y = 8; y <= 16u; y++) { box_row(y); waits(2); }
    text(4, 10, "ATTEMPTS");
    uint16_t v = attempt_count;
    uint8_t x = 15;
    do { cell(x--, 10, glyph('0' + v % 10u)); v /= 10u; } while (v);
    text(4, 12, "COINS");
    cell(13, 12, glyph('0' + (coins_taken & 1u) + (coins_taken >> 1 & 1u) + (coins_taken >> 2 & 1u)));
    text(14, 12, "/3");
    if (practice) text(4, 13, "PRACTICE RUN");
    uint8_t sel = 0;
    buttons_draw(0);
    while (joypad() & (J_A | J_START | J_B)) frame();
    prev_joy = 0;
    for (;;) {
        frame();
        uint8_t j = joypad(), down = j & (uint8_t)~prev_joy;
        prev_joy = j;
        if (down & (J_LEFT | J_RIGHT)) { sel ^= 1u; buttons_draw(sel); }
        if (down & J_B) sel = 1;
        if (down & (J_A | J_START | J_B)) break;
    }
    if (setting_sfx_enabled) {
        while (sfx_on) frame();         // (the jingle first)
        sfx_play(sel, mus_on ? SFX_OVER : SFX_ALONE);
    }
    fade_out();
    while (sfx_on) halt();
    mus_stop();
    return !sel;
}
