// The Game Boy Color's screen for its own menu code: GBDK's calls (ws/menu/menu.h) on this console's sprites. Its 160 x 144 are in the
// middle; the rest of the 320 x 224 is this file's. Every 8 x 8 tile is in the sprite ROM, twice as big, and found by its 16 bytes
// (tools/menusrc.py); a strip of them shrunk to half its size is a column of the Game Boy's map.
//
// Sprites, from the back: the title's background (32 columns of 16 pixels: twice its pattern), its ground, the map's 40 columns, 40 more
// for the level card, which slides, the title's buttons, the running icon, the window's 28 columns, the Game Boy's 40 sprites
#include "../../ws/menu/menu.h"
#include "gbc.h"
#include "fade.h"
#include "states.h"
#include "music.h"
#include "sample_player.h"
#include "sfx_data.h"
#include "level_complete_sfx.h"
#include "settings.h"
#undef SCREEN_W
#define COLLISION_H
#include "hw.h"
#include "menuart.h"
#include "songs.h"
const char * const fur_names[] = { MUSIC_NAMES };

extern const uint16_t gt_table[GT_HASH];
extern const uint32_t gt_hash[], ng_icons[][72], ng_ground[4][4], ng_sky[2][16][16], ng_player[512];
typedef struct { int16_t x, y; uint32_t word; } Button;
extern const Button ng_buttons[];

#define EDGE_X 80                       // the Game Boy's screen starts here
#define EDGE_Y 40
#define S_SKY  1u
#define S_GRND 33u
#define S_MAP  65u
#define S_CARD 105u
#define S_BTN  145u
#define N_BTN  40u
#define S_RUN  185u
#define S_WIN  186u
#define S_OBJ  214u
#define COLS 40u
#define ROWS 28u
#define WIN_COLS 28u
#define Y_WORD(y, h) ((uint16_t)((496 - (y)) & 511) << 7 | (h))
#define FULL 33u                        // a strip that goes all the way round
#define HALF 0x077Fu

volatile uint8_t SCX_REG, SCY_REG, WX_REG, WY_REG, VBK_REG, gb_sink;
uint8_t gb_split, gb_spr_on, gb_win_on, gb_tall;
volatile uint16_t sys_time;
OAM_item_t shadow_OAM[40];
volatile uint8_t level_banner_scx;
uint8_t ws_sky, ws_ground, ws_run_y;
static uint8_t title, btn_n;
static int16_t run_x;
static uint32_t run_word;
int16_t ws_slide;
uint8_t gbc_on;
static uint8_t wide;                    // the page's corners go out to the screen's: 1 + the page
uint16_t gt_missing;                    // tiles that are not in the ROM (tools/menus.py), the last one
uint8_t gt_miss[16];

void far_copy(void *to, const void *from, uint16_t n) {
    uint8_t *d = to;
    const uint8_t *s = from;
    while (n--) *d++ = *s++;
}
uint16_t far_len(const char *s) { uint16_t n = 0; while (s[n]) n++; return n; }

// ---- tiles: their numbers in the ROM
static uint16_t t_bg[512], t_spr[256];
static uint8_t t_data[512][16];         // (get_bkg_data)
static uint32_t dirty_bg, dirty_win;    // rows of the maps to draw again
static uint16_t tile_find(const uint8_t *s) {
    uint32_t h = 0;
    for (uint8_t i = 0; i < 16u; i += 4u) {
        uint32_t v = (uint32_t)s[i] << 24 | (uint32_t)s[i + 1u] << 16 | (uint16_t)(s[i + 2u] << 8 | s[i + 3u]);
        h = ((h << 5) - h) + v;
        h = h << 7 | h >> 25;
    }
    uint16_t k = (uint16_t)(h ^ h >> 13 ^ h >> 19) & (GT_HASH - 1u), i;
    while ((i = gt_table[k])) {
        if (gt_hash[i - 1u] == h) return i - 1u;
        k = (k + 1u) & (GT_HASH - 1u);
    }
    for (uint8_t j = 0; j < 16u; j++) gt_miss[j] = s[j];
    gt_missing++;
    return 0;
}
void set_bkg_data(uint8_t first, uint8_t n, const uint8_t *data) {
    uint16_t bank = (VBK_REG & 1u) ? 256u : 0;
    for (uint16_t c = n ? n : 256u; c; c--, first++, data += 16) {
        uint16_t t = tile_find(data);
        far_copy(t_data[bank + first], data, 16);
        if (t_bg[bank + first] != t) { t_bg[bank + first] = t; dirty_bg = dirty_win = 0xFFFFFFFFul; }
    }
}
void get_bkg_data(uint8_t first, uint8_t n, uint8_t *data) { far_copy(data, t_data[((VBK_REG & 1u) ? 256u : 0) + first], (uint16_t)n << 4); }
void set_sprite_data(uint8_t first, uint8_t n, const uint8_t *data) {
    for (uint16_t c = n ? n : 256u; c; c--, data += 16) t_spr[first++] = tile_find(data);
}
static uint32_t tile_word(uint16_t t, uint8_t prop, uint8_t spr) {
    uint32_t n = GT_BASE + ((uint32_t)t << 1) + (spr ? 1u : 0);
    return n << 16 | (uint16_t)((uint16_t)((prop & 7u) + (spr ? 16u : 8u)) << 8 | (uint16_t)(n >> 16) << 4 | ((prop & 0x20u) ? 1u : 0) | ((prop & 0x40u) ? 2u : 0));
}

// ---- maps: the tile, its attribute above; CLEAR: see-through
#define CLEAR 0x8000u
static uint16_t map_bg[32][32], map_win[32][32];
static void put_cell(uint16_t *c, uint8_t v, uint8_t vbk) {
    if (vbk) *c = (*c & 0xFFu) | (uint16_t)(v & 0x7Fu) << 8;
    else *c = (*c & 0x7F00u) | v;
}
static void rect_put(uint8_t win, uint8_t x, uint8_t y, uint8_t w, uint8_t h, const uint8_t *t, uint8_t vbk) {
    for (; h; h--, y++) {
        uint16_t *m = (win ? map_win : map_bg)[y & 31u];
        if (win) dirty_win |= 1ul << (y & 31u); else dirty_bg |= 1ul << (y & 31u);
        for (uint8_t i = 0; i < w; i++) put_cell(m + ((uint8_t)(x + i) & 31u), *t++, vbk);
    }
}
static void rect_fill(uint8_t win, uint8_t x, uint8_t y, uint8_t w, uint8_t h, uint8_t v) {
    uint8_t vbk = VBK_REG & 1u;
    for (; h; h--, y++) {
        uint16_t *m = (win ? map_win : map_bg)[y & 31u];
        if (win) dirty_win |= 1ul << (y & 31u); else dirty_bg |= 1ul << (y & 31u);
        for (uint8_t i = 0; i < w; i++) put_cell(m + ((uint8_t)(x + i) & 31u), v, vbk);
    }
}
void set_bkg_tiles(uint8_t x, uint8_t y, uint8_t w, uint8_t h, const uint8_t *t) { rect_put(0, x, y, w, h, t, VBK_REG & 1u); }
void gb_attrs(uint8_t x, uint8_t y, uint8_t w, uint8_t h, const uint8_t *t) { rect_put(0, x, y, w, h, t, 1); }
void fill_bkg_rect(uint8_t x, uint8_t y, uint8_t w, uint8_t h, uint8_t v) { rect_fill(0, x, y, w, h, v); }
void set_bkg_tile_xy(uint8_t x, uint8_t y, uint8_t v) { rect_fill(0, x, y, 1, 1, v); }
uint8_t get_bkg_tile_xy(uint8_t x, uint8_t y) { return (uint8_t)map_bg[y & 31u][x & 31u]; }
// The window's boxes are as wide as the Game Boy's screen: their frame goes 4 cells on to both sides, the inside stays in the middle
void set_win_tiles(uint8_t x, uint8_t y, uint8_t w, uint8_t h, const uint8_t *t) {
    uint8_t vbk = VBK_REG & 1u;
    if (x || w != 20u) { rect_put(1, x + 4u, y, w, h, t, vbk); return; }
    for (; h; h--, y++, t += 20) {
        uint8_t row[28];
        for (uint8_t i = 0; i < 28u; i++) row[i] = t[(i == 0) ? 0 : (i < 5u) ? 1 : (i < 23u) ? i - 4u : (i < 27u) ? 18 : 19];
        rect_put(1, 0, y, 28, 1, row, vbk);
    }
}
void fill_win_rect(uint8_t x, uint8_t y, uint8_t w, uint8_t h, uint8_t v) {
    if (!x && w >= 20u) rect_fill(1, 0, y, 32, h, v);
    else rect_fill(1, x + 4u, y, w, h, v);
}
void set_win_tile_xy(uint8_t x, uint8_t y, uint8_t v) { rect_fill(1, x + 4u, y, 1, 1, v); }

void ws_wide(uint8_t page) {
    ws_slide = 0;                       // (left while the card slid)
    uint16_t blank = map_bg[6][0];
    for (uint8_t y = 0; y < 18u; y++) for (uint8_t x = 20; x < 32u; x++) map_bg[y][x] = blank;
    wide = page + 1u;
    dirty_bg = 0xFFFFFFFFul;
}
void ws_row(uint8_t y) { for (uint8_t x = 20; x < 32u; x++) map_bg[y][x] = map_bg[y][0]; dirty_bg |= 1ul << y; }
uint8_t ws_x(int16_t x) {               // the 8 bits reach 48 pixels over each side, -47 .. 208
    if (x < -47 || x > 207) return 0;
    return x ? (uint8_t)x : 1u;
}
#define FAR_LEFT 208u
void ws_clear(uint8_t x, uint8_t y, uint8_t w, uint8_t h) {
    for (; h; h--, y++) { dirty_bg |= 1ul << y; for (uint8_t i = 0; i < w; i++) map_bg[y][(x + i) & 31u] = CLEAR; }
}

// ---- the map on the screen
static void vram_long(uint32_t w) { VRAM_DATA = w >> 16; VRAM_DATA = (uint16_t)w; }
static uint8_t sky_on;
static uint32_t cell_word(uint16_t c) {
    if (c & CLEAR) return 0;
    // (the title's and the credits' colour 0 is the sky: see-through, a sprite's tile in palettes 24 .. 31)
    uint32_t w = tile_word(t_bg[(c & 0x800u ? 256u : 0) | (uint8_t)c], c >> 8, sky_on);
    return sky_on ? w + 0x800u : w;
}
// A page's corners: x, y, width, height on the Game Boy's screen; how far they go. (The bottom row's: 1 or 2 cells beside the column)
typedef struct { uint8_t pages, x, y, w, h; int8_t dx, dy; } Corner;
static const Corner corners[] = {
    { 7, 0, 15, 1, 3, -10, 5 }, { 3, 1, 17, 2, 1, -10, 5 }, { 4, 1, 17, 1, 1, -10, 5 },
    { 7, 19, 15, 1, 3, 10, 5 }, { 3, 17, 17, 2, 1, 10, 5 }, { 4, 18, 17, 1, 1, 10, 5 },
    { 6, 1, 1, 2, 2, -10, -5 }, { 1, 0, 0, 3, 3, -10, -5 }, { 2, 17, 1, 2, 2, 10, -5 } };
static uint8_t card_was;                // the card's rows are in their own columns
static uint8_t ground_first;            // the ground's tiles in the title's map
static uint16_t line[COLS];
static void row_line(int8_t r) {        // screen row r (the Game Boy's: -5 .. 22) -> its 40 cells
    uint8_t in = r >= 0 && r < 18, my = (uint8_t)((r < 0) ? 0 : (r > 17) ? 17 : r) + (SCY_REG >> 3);
    const uint16_t *m = map_bg[my & 31u];
    uint16_t far = m[26];
    uint8_t sx = SCX_REG >> 3;
    for (uint8_t i = 0; i < COLS; i++) line[i] = (in && i >= 6u && i < 34u) ? m[(uint8_t)(i - 10u + sx) & 31u] : far;
    if (title && (r < 0 || r >= 15)) for (uint8_t i = 0; i < COLS; i++)
        if (r < 0 || r > 17 || i < 10u || i >= 30u || (uint8_t)((uint8_t)line[i] - ground_first) < 24u) line[i] = CLEAR;     // (its ground is behind)
    if (!wide) return;
    uint8_t bit = 1u << (wide - 1u);
    for (const Corner *c = corners; c < corners + sizeof(corners) / sizeof(corners[0]); c++) {
        if (!(c->pages & bit)) continue;
        if (r >= (int8_t)c->y && r < (int8_t)(c->y + c->h)) for (uint8_t i = 0; i < c->w; i++) line[10u + c->x + i] = far;
    }
    for (const Corner *c = corners; c < corners + sizeof(corners) / sizeof(corners[0]); c++) {
        int8_t q = r - c->dy;
        if (!(c->pages & bit) || q < (int8_t)c->y || q >= (int8_t)(c->y + c->h)) continue;
        for (uint8_t i = 0; i < c->w; i++) line[10 + c->x + c->dx + i] = map_bg[q][c->x + i];
    }
}
static void map_draw(void) {
    static uint8_t scy_was, scx_was, title_was;
    if (scy_was != SCY_REG || scx_was != SCX_REG || title_was != title || card_was != gb_split) {
        scy_was = SCY_REG; scx_was = SCX_REG; title_was = title; card_was = gb_split;
        dirty_bg = 0xFFFFFFFFul;
    }
    if (dirty_bg) {
        sky_on = title != 0;
        for (int8_t r = -5; r < 23; r++) {
            uint8_t my = (uint8_t)((r < 0) ? 0 : (r > 17) ? 17 : r) + (SCY_REG >> 3);
            if (!(dirty_bg >> (my & 31u) & 1u) && !(wide && (r < 0 || r > 17))) continue;
            row_line(r);
            uint8_t card = gb_split && r >= 4 && r < 15;
            uint16_t at = (uint16_t)(r + 5) << 1;
            for (uint8_t i = 0; i < COLS; i++) {
                uint32_t w = cell_word(line[i]);
                VRAM_ADDR = (uint16_t)(S_MAP + i) << 6 | at;
                vram_long(card ? 0 : w);
                if (card) { VRAM_ADDR = (uint16_t)(S_CARD + i) << 6 | (at - 18u); vram_long(w); }
            }
        }
        dirty_bg = 0;
    }
    sky_on = 0;
    if (dirty_win && gb_win_on) {
        for (uint8_t y = 0; y < 18u; y++) {
            if (!(dirty_win >> y & 1u)) continue;
            for (uint8_t i = 0; i < WIN_COLS; i++) { VRAM_ADDR = (uint16_t)(S_WIN + i) << 6 | (uint16_t)y << 1; vram_long(cell_word(map_win[y][i])); }
        }
        dirty_win = 0;
    }
}

// ---- colours
palette_color_t shadow_bkg_palettes[32];
static palette_color_t shadow_spr[32], now_bkg[32], now_spr[32];
static palette_color_t big_pal[5];      // the big buttons'
uint8_t fade_hold;
static uint16_t hw_bkg[8][4], hw_spr[8][4], hw_ground[8], hw_big[5], hw_sky[3];
static volatile uint8_t pal_new;
static uint8_t pal_lv = 4;

static uint16_t dim(uint16_t c, uint8_t step) {
    if (!step) return 0;
    if (step >= 4u) return c;
    return ((c & 31u) * step >> 2) | ((c >> 5 & 31u) * step >> 2) << 5 | ((c >> 10 & 31u) * step >> 2) << 10;
}
static uint16_t hw(uint16_t c) {
    uint16_t r = c & 31u, g = c >> 5 & 31u, b = c >> 10 & 31u;
    return (r >> 1) << 8 | (g >> 1) << 4 | b >> 1 | (r & 1u) << 14 | (g & 1u) << 13 | (b & 1u) << 12;
}
static void pal_make(void) {
    pal_new = 0;
    for (uint8_t i = 0; i < 32u; i++) { hw_bkg[i >> 2][i & 3u] = hw(now_bkg[i]); hw_spr[i >> 2][i & 3u] = hw(now_spr[i]); }
    // the ground's, from the sky's (palette 4's own colours are the box's while that slides in): 3/4 of it, ever darker downwards, black, the line
    static const uint16_t deep[6] = { 192, 161, 130, 99, 68, 37 };
    uint16_t g = now_bkg[12];
    for (uint8_t i = 0; i < 6u; i++) {
        uint16_t d = deep[i];
        hw_ground[i] = hw(((g & 31u) * d + 128u) >> 8 | (((g >> 5 & 31u) * d + 128u) >> 8) << 5 | (((g >> 10 & 31u) * d + 128u) >> 8) << 10);
    }
    hw_ground[6] = 0x8000u;
    hw_ground[7] = hw(dim(0x7FFF, pal_lv));
    for (uint8_t i = 0; i < 5u; i++) hw_big[i] = hw(dim(big_pal[i], pal_lv));
    hw_sky[0] = hw(title ? now_bkg[12] : now_bkg[0]);
    hw_sky[1] = hw(now_bkg[13]); hw_sky[2] = hw(now_bkg[14]);
    pal_new = 1;
}
static void store(palette_color_t *shadow, palette_color_t *now, uint8_t first, uint8_t count, const palette_color_t *data) {
    first <<= 2; count <<= 2;
    for (uint8_t i = 0; i < count && first + i < 32u; i++) {
        shadow[first + i] = data[i];
        if (!fade_hold) now[first + i] = data[i];
    }
    if (!fade_hold) pal_make();
}
void fade_set_bkg_palette(uint8_t first, uint8_t count, const palette_color_t *data) { store(shadow_bkg_palettes, now_bkg, first, count, data); }
void fade_set_sprite_palette(uint8_t first, uint8_t count, const palette_color_t *data) { store(shadow_spr, now_spr, first, count, data); }
void fade_set_dmg_palettes(uint8_t a, uint8_t b, uint8_t c) { (void)a; (void)b; (void)c; }
static void step_show(uint8_t s) {
    for (uint8_t i = 0; i < 32u; i++) { now_bkg[i] = dim(shadow_bkg_palettes[i], s); now_spr[i] = dim(shadow_spr[i], s); }
    pal_lv = s;
    pal_make();
}
void fade_set_black(void) { step_show(0); }
void fade_capture_current(void) {
    for (uint8_t i = 0; i < 32u; i++) { shadow_bkg_palettes[i] = now_bkg[i]; shadow_spr[i] = now_spr[i]; }
    if (pal_lv == 2u) for (uint8_t i = 0; i < 5u; i++) big_pal[i] = dim(big_pal[i], 2);
}
void fade_dim_palettes(uint8_t mask) {
    for (uint8_t i = 0; i < 32u; i++) {
        now_bkg[i] = (mask >> (i >> 2) & 1u) ? dim(shadow_bkg_palettes[i], 2) : shadow_bkg_palettes[i];
        now_spr[i] = mask ? dim(shadow_spr[i], 2) : shadow_spr[i];
    }
    pal_lv = mask ? 2 : 4;
    pal_make();
}
void fade_to_black(uint8_t delay) {
    for (uint8_t s = 4; s--;) {
        step_show(s);
        for (uint8_t f = 0; f < delay; f++) wait_vbl_done();
    }
}
void fade_from_black(uint8_t delay) {
    for (uint8_t s = 1; s <= 4u; s++) {
        step_show(s);
        for (uint8_t f = 0; f < delay; f++) wait_vbl_done();
    }
    fade_hold = 0;
}

// ---- the frame. What moves is worked out here and written in the vertical blank
static uint16_t f_obj[40][4], f_card[COLS], f_map_y, f_win_y, f_run[4], f_run_y;
static uint8_t f_title, f_card_on, f_btn;
static uint16_t f_sky, f_ground;
static volatile uint8_t f_go;
void gbc_vblank(void) {
    sys_time++;
    if (!f_go) return;
    volatile uint16_t *d = &VRAM_DATA;
    VRAM_STEP = 1;
    VRAM_ADDR = SCB3 + S_SKY;
    // (96 sprites a line, also those beside the picture: what is not seen has no height)
#define SEEN(x) ((uint16_t)((x) + 15u & 511u) < 335u)
    uint16_t v = f_title ? Y_WORD(0, 10) : 0;
    for (uint8_t i = 0; i < 32u; i++) *d = SEEN((i << 4) + f_sky) ? v : 0;
    v = f_title ? Y_WORD(EDGE_Y + 120, 4) : 0;
    for (uint8_t i = 0; i < 32u; i++) *d = SEEN((i << 4) + f_ground) ? v : 0;
    for (uint8_t i = 0; i < COLS; i++) *d = (f_title && (i < 10u || i >= 30u)) ? 0 : f_map_y;
    v = f_card_on ? Y_WORD(EDGE_Y + 32, 6) : 0;
    for (uint8_t i = COLS; i; i--) *d = v;
    VRAM_ADDR = SCB4 + S_SKY;
    for (uint8_t i = 0; i < 32u; i++) *d = (uint16_t)((i << 4) + f_sky) << 7;
    for (uint8_t i = 0; i < 32u; i++) *d = (uint16_t)((i << 4) + f_ground) << 7;
    VRAM_ADDR = SCB4 + S_CARD;
    for (uint8_t i = 0; i < COLS; i++) *d = f_card[i];
    VRAM_ADDR = SCB3 + S_BTN;
    for (uint8_t i = 0; i < btn_n; i++) *d = f_btn ? Y_WORD(ng_buttons[i].y + EDGE_Y, 1) : 0;
    VRAM_ADDR = SCB3 + S_RUN;
    *d = f_run_y;
    for (uint8_t i = WIN_COLS; i; i--) *d = f_win_y;
    for (uint8_t i = 0; i < 40u; i++) *d = f_obj[i][2];
    VRAM_ADDR = SCB4 + S_RUN;
    *d = f_run[2];
    VRAM_ADDR = SCB4 + S_OBJ;
    for (uint8_t i = 0; i < 40u; i++) *d = f_obj[i][3];
    VRAM_ADDR = S_RUN << 6;
    *d = f_run[0]; *d = f_run[1];
    if (pal_new) {
        pal_new = 0;
        for (uint8_t i = 0; i < 8u; i++) {
            volatile uint16_t *p = PALETTES + ((8u + i) << 4) + 1;
            const uint16_t *s = hw_bkg[i];
            *p++ = *s++; *p++ = *s++; *p++ = *s++; *p = *s;
            p = PALETTES + ((24u + i) << 4) + 1;
            s = hw_bkg[i] + 1;
            *p++ = *s++; *p++ = *s++; *p = *s;
            p = PALETTES + ((16u + i) << 4) + 1;
            s = hw_spr[i] + 1;
            *p++ = *s++; *p++ = *s++; *p = *s;
        }
        for (uint8_t i = 0; i < 8u; i++) PALETTES[4u * 16u + 1u + i] = hw_ground[i];
        for (uint8_t i = 0; i < 5u; i++) PALETTES[5u * 16u + 1u + i] = hw_big[i];
        for (uint8_t i = 1; i < 4u; i++) PALETTES[16u + i] = hw_spr[3][i];
        PALETTES[33] = hw_sky[1];
        PALETTES[34] = hw_sky[2];
        BACKDROP = hw_sky[0];
    }
    f_go = 0;
}
static uint16_t tiles_shown[40][2];
static void frame_make(void) {
    f_title = title;
    f_btn = title == 2u;
    f_sky = (uint8_t)ws_sky;
    f_ground = EDGE_X + ws_ground;
    f_map_y = Y_WORD((uint8_t)-(SCY_REG & 7u), FULL);
    f_card_on = gb_split;
    for (uint8_t i = 0; i < COLS; i++) {
        int16_t x = ((int16_t)i << 3) - ws_slide;
        f_card[i] = (uint16_t)((x < -7 || x >= 320) ? 320 : x & 511) << 7;
    }
    f_win_y = (gb_win_on && WY_REG < 144u) ? Y_WORD(EDGE_Y + WY_REG, FULL) : 0;
    int16_t rx = run_x + EDGE_X;
    f_run_y = (title && ws_run_y && rx > -16 && rx < 320) ? Y_WORD(ws_run_y + EDGE_Y, 1) : 0;
    f_run[0] = run_word >> 16; f_run[1] = (uint16_t)run_word; f_run[2] = (uint16_t)(rx & 511) << 7;
    // (the first of the Game Boy's sprites is in front, here the last)
    for (uint8_t i = 0; i < 40u; i++) {
        const OAM_item_t *o = shadow_OAM + i;
        uint16_t *q = f_obj[39u - i];
        if (!gb_spr_on || !o->y || o->y >= 160u || !o->x) { q[2] = 0; q[3] = 0; continue; }
        int16_t x = (int16_t)o->x + EDGE_X - 8 - ((o->x >= FAR_LEFT) ? 256 : 0);
        uint32_t a, b = 0;
        if (gb_tall) {
            uint8_t t = o->tile & 0xFEu, f = (o->prop & S_FLIPY) ? 1 : 0;
            a = tile_word(t_spr[t + f], o->prop, 1);
            b = tile_word(t_spr[t + 1u - f], o->prop, 1);
        } else a = tile_word(t_spr[o->tile], o->prop, 1);
        q[2] = Y_WORD(EDGE_Y - 16 + o->y, 1);
        q[3] = (uint16_t)(x & 511) << 7;
        VRAM_ADDR = (uint16_t)(S_OBJ + 39u - i) << 6;
        vram_long(a); vram_long(b);
    }
}
void wait_vbl_done(void) {
    while (f_go) ;
    VRAM_STEP = 1;
    map_draw();
    frame_make();
    f_go = 1;
    while (f_go) ;
}

// ---- the title: sky, ground and the running icon
void ws_title(uint8_t on) {
    title = on;
    wide = 0;
    ws_run_y = 0;
    if (!on) return;
    ws_sky = ws_ground = 0;
    static const palette_color_t c[5] = { RGB(17, 30, 3), RGB(3, 17, 2), 0, RGB(0, 30, 31), RGB(31, 30, 0) };
    for (uint8_t i = 0; i < 5u; i++) big_pal[i] = c[i];
    dirty_bg = 0xFFFFFFFFul;
}
void ws_ground_tiles(uint8_t first) { ground_first = first; }
void ws_runner(uint8_t bank, uint16_t at, int16_t x, uint8_t y) {
    run_word = bank ? ng_icons[bank - 1u][at >> 7] : ng_player[at >> 7];
    run_x = x; ws_run_y = y;
}

uint8_t joypad(void) {
    uint8_t p = ~JOY_1, s = ~JOY_START, j = 0;
    if (p & 0x01u) j |= J_UP;
    if (p & 0x02u) j |= J_DOWN;
    if (p & 0x04u) j |= J_LEFT;
    if (p & 0x08u) j |= J_RIGHT;
    if (p & 0x10u) j |= J_A;
    if (p & 0x20u) j |= J_B;
    if (p & 0xC0u) j |= J_SELECT;
    if (s & 1u) j |= J_START;
    return j;
}
uint8_t gb_random(void) {
    static uint16_t s = 1;
    s = s * 25173u + 13849u + (sys_time << 5);
    return s >> 8;
}
void reset(void) { __asm__ volatile ("move.w #0x2700,%sr"); for (;;); }     // (the watchdog starts the console again)

extern const unsigned char FontPusab[];
void setup_menu_font(void) { set_bkg_data(0xD0, 39, FontPusab); }
void level_select_vbl_isr(void) {}
void level_select_stat_isr(void) {}

// ---- sound
uint8_t mj_out[128] __attribute__((aligned(4)));
volatile uint8_t sample_keeps_music, sfx_on;
const uint8_t play_sound_data[] = { 0 }, quit_sound_data[] = { 0 }, level_complete_sfx_data[] = { 0 };       // (only their addresses count)
static const uint8_t fur_song[] = { FUR_SONGS_HERE };
static const uint8_t music_ids[] = { MUSIC_ROOM };
const uint8_t ws_music_n = sizeof(music_ids);
static void fur_begin(uint8_t n) {
    if (!fur_song[n]) return;
    snd(SND_SONG + fur_song[n] - 1u);
    mus_on = 1;
}
void music_play_menu(void) { fur_begin(FUR_MENULOOP); }
void ws_song(uint8_t n) { fur_begin(music_ids[n]); }
extern void music_stop(void);
static void sample(const uint8_t *s) {
    uint8_t k = (s == quit_sound_data) ? 1 : (s == level_complete_sfx_data) ? 2 : 0;
    static const uint8_t cmd[3] = { SND_PLAY, SND_QUIT, SND_COMPLETE }, len[3] = { SFX_FRAMES };
    snd(cmd[k]);
    sfx_on = len[k];
}
void play_sample(uint8_t bank, const uint8_t *s, uint16_t n) { (void)bank; (void)n; music_stop(); sample(s); }
void play_sample_with_music(uint8_t bank, const uint8_t *s, uint16_t n) { (void)bank; (void)n; sample(s); }
uint8_t is_sample_playing(void) { return sfx_on; }
void stop_sample(void) { sfx_on = 0; }
void ws_levels_get(uint8_t *out) { (void)out; }
void ws_crash(void) { snd(SND_CRASH); }

static void clear_all(void) {
    VRAM_STEP = 1;
    VRAM_ADDR = SCB3;
    for (uint16_t i = 0; i < 512u; i++) VRAM_DATA = 0;
}
void gbc_enter(void) {                  // the console's sprites for the menus
    wait_vbl();
    clear_all();
    BACKDROP = 0x8000u;
    VRAM_ADDR = SCB2;
    for (uint16_t i = 0; i < 512u; i++)
        VRAM_DATA = ((i >= S_MAP && i < S_BTN) || i >= S_WIN) ? HALF : 0x0FFFu;
    VRAM_ADDR = SCB4 + S_MAP;
    for (uint8_t i = 0; i < COLS; i++) VRAM_DATA = (uint16_t)i << 10;
    VRAM_ADDR = SCB4 + S_WIN;
    for (uint8_t i = 0; i < WIN_COLS; i++) VRAM_DATA = (uint16_t)(EDGE_X - 32 + (i << 3)) << 7;
    for (uint8_t i = 0; i < 32u; i++) {
        VRAM_ADDR = (uint16_t)(S_SKY + i) << 6;
        for (uint8_t r = 0; r < 16u; r++) vram_long(ng_sky[0][i & 15u][r]);
        VRAM_ADDR = (uint16_t)(S_GRND + i) << 6;
        for (uint8_t r = 0; r < 4u; r++) vram_long(ng_ground[i & 3u][r]);
    }
    // strips that go round: nothing below the picture
    for (uint16_t s = S_MAP; s < S_OBJ + 40u; s++) {
        if (s >= S_BTN && s < S_WIN) continue;
        VRAM_ADDR = s << 6;
        for (uint8_t r = 0; r < 64u; r++) VRAM_DATA = 0;
    }
    for (btn_n = 0; ng_buttons[btn_n].x != 0x7000 && btn_n < N_BTN; btn_n++) {
        VRAM_ADDR = (S_BTN + btn_n) << 6;
        vram_long(ng_buttons[btn_n].word);
        VRAM_ADDR = SCB4 + S_BTN + btn_n;
        VRAM_DATA = (uint16_t)(ng_buttons[btn_n].x + EDGE_X) << 7;
    }
    title = gb_split = gb_win_on = gb_spr_on = wide = 0;
    SCX_REG = SCY_REG = VBK_REG = 0;
    ws_slide = 0;
    fade_hold = 0;
    for (uint8_t y = 0; y < 32u; y++) for (uint8_t x = 0; x < 32u; x++) map_win[y][x] = CLEAR;
    dirty_bg = dirty_win = 0xFFFFFFFFul;
    for (uint8_t i = 0; i < 40u; i++) shadow_OAM[i].y = shadow_OAM[i].x = 0;
    fade_set_black();
    gbc_on = 1;
    wait_vbl_done();
}
void gbc_leave(void) {
    while (f_go) ;
    gbc_on = 0;
    wait_vbl();
    clear_all();
    BACKDROP = 0x8000u;
    VRAM_ADDR = SCB2;
    for (uint16_t i = 0; i < 512u; i++) VRAM_DATA = 0x0FFFu;
}
