// The Game Boy Color's screen for its own menu code: GBDK's calls on this console's video chip (ngpc/menu/menu.h). From ws/src/gbc.c.
//
// Its tiles have 4 colours, here one of them is see-through: plane 1 (in front) is the Game Boy's background with colours 1 to 3, and plane 2
// has a cell of colour 0 behind each one. On the title and in the credits that plane is GDA's background instead. The window is in the map
// below the Game Boy's 18 rows. The screen is 8 lines higher: one row of each page, of a single colour or pattern, is there twice (gap).
// Tiles: 0 the background's 256, 256 the sprites', from 370 on what the title adds, 425 the sky's.
#include "../menu/menu.h"
#include "play.h"
#include "gbc.h"
#include "fade.h"
#include "states.h"
#include "music.h"
#include "sample_player.h"
#include "sfx_data.h"
#include "level_complete_sfx.h"
#include "settings.h"
#include "../gen/looks.h"

#define SPR_AT    256u
#define T_RUN     370u
#define T_BUTTONS 374u
#define T_SOLID   423u
#define T_BLANK   (SKY_AT - 1u)         // 424
#define WIN_ROW   18u
#undef GROUND_ROW
#define GROUND_ROW 15u
typedef char title_fits[(T_BUTTONS + TITLE_TILES <= T_SOLID) ? 1 : -1];

static uint8_t crash_f = 255;           // the death noise in the music room
volatile uint8_t SCX_REG, SCY_REG, WX_REG, WY_REG, VBK_REG, gb_sink;
uint8_t gb_split, gb_spr_on, gb_win_on, gb_tall;
volatile uint16_t sys_time;
OAM_item_t shadow_OAM[40];
volatile uint8_t level_banner_scx;
uint8_t ws_sky, ws_ground, ws_run_y;
int16_t ws_slide;
static uint8_t title, sky_on;           // title 1: the credits, 2: with the big buttons
uint8_t gbc_gap;                        // from this line on everything is 8 lines lower
uint8_t gbc_clear;                      // the row before it is there twice, the second time its first `gbc_clear` cells like the one in the middle (at the top: the first one)
#define GAP_ROW 31u
static int16_t run_x;
extern uint8_t seen;

// ---- copies from the ROM
void far_copy(void *to, const void *from, uint16_t n) {
    uint8_t *d = to;
    const uint8_t *s = from;
    while (n--) *d++ = *s++;
}
uint16_t far_len(const char *s) { uint16_t n = 0; while (s[n]) n++; return n; }

// ---- tiles: 2 planes -> pairs of bits, the left pixel in the top ones
#define P(b) (((b) & 1u) | ((b) & 2u) << 1 | ((b) & 4u) << 2 | ((b) & 8u) << 3)
static uint8_t wide[16];                // 4 bits, a place between them
static void tiles_put(uint16_t to, const uint8_t *s, uint16_t n) {
    uint8_t *d = (uint8_t *)(TILES + (to << 4));
    for (n <<= 3; n; n--, s += 2) {
        uint8_t a = s[0], b = s[1];
        *d++ = wide[a & 15u] | wide[b & 15u] << 1;
        *d++ = wide[a >> 4] | wide[b >> 4] << 1;
    }
}
void set_bkg_data(uint8_t first, uint8_t n, const uint8_t *data) {
    uint16_t c = n ? n : 256u, k = 256u - first;
    if (VBK_REG & 1u) return;           // (the Game Boy's ground: GDA's is there)
    if (k > c) k = c;
    tiles_put(first, data, k);
    if (c > k) tiles_put(0, data + (k << 4), c - k);
}
void get_bkg_data(uint8_t first, uint8_t n, uint8_t *data) {
    uint16_t *s = (uint16_t *)(TILES + ((uint16_t)first << 4));
    for (uint16_t k = (uint16_t)n << 3; k; k--, data += 2) {
        uint16_t w = *s++;
        uint8_t a = 0, b = 0;
        for (uint8_t i = 8; i; i--) {
            b = b << 1 | w >> 15; w <<= 1;
            a = a << 1 | w >> 15; w <<= 1;
        }
        data[0] = a; data[1] = b;
    }
}
void set_sprite_data(uint8_t first, uint8_t n, const uint8_t *data) { tiles_put(SPR_AT + first, data, n ? n : 256u); }

// ---- the maps
static const uint8_t __far ground_pal[24] = GROUND_WORDS;
static inline uint16_t *cell(uint8_t x, uint8_t y) { return (uint16_t *)MAP2 + (((uint16_t)(y & 31u) << 5) | (x & 31u)); }
#define BEHIND ((MAP1 - MAP2) >> 1)     // the other plane's cell
static void put_cell(uint8_t x, uint8_t y, uint8_t v, uint8_t vbk) {
    uint16_t *c = cell(x, y);
    if (!vbk) { *c = (*c & 0xFE00u) | v; return; }
    uint16_t p = v & 7u;
    if (title && (uint8_t)(y - GROUND_ROW) < 3u) p = 12u + ground_pal[(uint8_t)(y - GROUND_ROW) << 3 | (x & 7u)];
    else c[BEHIND] = T_SOLID | p << 9;
    *c = (*c & 0xFFu) | p << 9 | ((v & 0x20u) ? HFLIP : 0) | ((v & 0x40u) ? 0x4000u : 0);
}
static void rect_put(uint8_t x, uint8_t y, uint8_t w, uint8_t h, const uint8_t *t, uint8_t vbk) {
    for (; h; h--, y++) for (uint8_t i = 0; i < w; i++) put_cell(x + i, y, *t++, vbk);
}
static void rect_fill(uint8_t x, uint8_t y, uint8_t w, uint8_t h, uint8_t v) {
    uint8_t vbk = VBK_REG & 1u;
    for (; h; h--, y++) for (uint8_t i = 0; i < w; i++) put_cell(x + i, y, v, vbk);
}
void set_bkg_tiles(uint8_t x, uint8_t y, uint8_t w, uint8_t h, const uint8_t *t) { rect_put(x, y, w, h, t, VBK_REG & 1u); }
void gb_attrs(uint8_t x, uint8_t y, uint8_t w, uint8_t h, const uint8_t *t) { rect_put(x, y, w, h, t, 1); }
void fill_bkg_rect(uint8_t x, uint8_t y, uint8_t w, uint8_t h, uint8_t v) { rect_fill(x, y, w, h, v); }
void set_bkg_tile_xy(uint8_t x, uint8_t y, uint8_t v) { put_cell(x, y, v, VBK_REG & 1u); }
uint8_t get_bkg_tile_xy(uint8_t x, uint8_t y) { return (uint8_t)*cell(x, y); }
void set_win_tiles(uint8_t x, uint8_t y, uint8_t w, uint8_t h, const uint8_t *t) { rect_put(x, y + WIN_ROW, w, h, t, VBK_REG & 1u); }
void fill_win_rect(uint8_t x, uint8_t y, uint8_t w, uint8_t h, uint8_t v) { rect_fill(x, y + WIN_ROW, w, h, v); }
void set_win_tile_xy(uint8_t x, uint8_t y, uint8_t v) { put_cell(x, y + WIN_ROW, v, VBK_REG & 1u); }

#define SKY_PAL 8u                      // plane 2's
void ws_clear(uint8_t x, uint8_t y, uint8_t w, uint8_t h) {     // see-through down to the ground: the sky shows
    const uint16_t __far *s = (const uint16_t __far *)MK_FP(ws_sky_bank, ws_sky_addr);
    (void)x; (void)w;
    for (uint8_t r = y; r < WIN_ROW; r++) for (uint8_t i = 0; i < 32u; i++) {
        uint16_t *c = cell(i, r);
        c[BEHIND] = s[(uint16_t)r << 5 | i] | SKY_PAL << 9;
        if (r < y + h) *c = T_BLANK;
    }
    sky_on = 1;
}

// ---- colours
palette_color_t shadow_bkg_palettes[32];
static palette_color_t shadow_spr[32], now_bkg[32], now_spr[32];
static palette_color_t big_pal[5];      // the big buttons'
uint8_t fade_hold;
static uint16_t behind[8], sky_col[2];  // plane 2: colour 0 of each Game Boy palette; the sky's body and border
static volatile uint8_t pal_new;
static uint8_t pal_lv = 4;

static uint16_t dim(uint16_t c, uint8_t step) {
    if (!step) return 0;
    if (step >= 4u) return c;
    return ((c & 31u) * step >> 2) | ((c >> 5 & 31u) * step >> 2) << 5 | ((c >> 10 & 31u) * step >> 2) << 10;
}
// 5 bits a channel -> 4
static uint16_t col(uint16_t c) { return (c >> 1 & 0xFu) | (c >> 2 & 0xF0u) | (c >> 3 & 0xF00u); }
static uint16_t pal_dirty;              // the palettes that changed (sprites', background's << 8): pal_make once a picture
static void pal_make(void) {
    uint16_t todo = pal_dirty;
    pal_dirty = 0;
    pal_new = 0;
    uint16_t *s = fx_pal, *b = fx_pal + PAL_MAP;
    for (uint8_t k = 0; todo; todo >>= 1, k += 4u) if (todo & 1u) {
        const uint16_t *f = (k < 32u) ? now_spr + k : now_bkg + (k - 32u);
        uint16_t *t = (k < 32u) ? s + k : b + (k - 32u);
        for (uint8_t i = 0; i < 4u; i++) *t++ = col(*f++);
    }
    for (uint8_t i = 0; i < 8u; i++) behind[i] = b[i << 2];
    if (title) {
        // the big buttons' five, then the ground's from the sky's: 3/4 of it, ever darker downwards (GDA's src/color.c), black, the line
        static const uint8_t deep[6] = { 192, 161, 130, 99, 68, 37 };
        static const uint8_t __far pal[24] = TITLE_PALS;
        static const uint8_t __far over[12] = TITLE_SPRITE_PALS;
        uint16_t g = now_bkg[12], c[13];
        for (uint8_t i = 0; i < 5u; i++) c[i] = col(dim(big_pal[i], pal_lv));
        for (uint8_t i = 0; i < 6u; i++) {
            uint16_t d = deep[i];
            c[5u + i] = col(((g & 31u) * d + 128u) >> 8 | (((g >> 5 & 31u) * d + 128u) >> 8) << 5 | (((g >> 10 & 31u) * d + 128u) >> 8) << 10);
        }
        c[11] = 0;
        c[12] = col(dim(0x7FFF, pal_lv));
        for (uint8_t i = 0, k = 0; i < 8u; i++) for (uint8_t j = 1; j < 4u; j++, k++) {
            b[32u + (i << 2) + j] = c[pal[k]];
            if (i < 4u) s[32u + (i << 2) + j] = c[over[k]];
        }
        sky_col[0] = b[14]; sky_col[1] = b[13];
    }
    __asm__ volatile ("" ::: "memory");
    pal_new = 1;
}
static void store(palette_color_t *shadow, palette_color_t *now, uint8_t first, uint8_t count, const palette_color_t *data) {
    first <<= 2; count <<= 2;
    for (uint8_t i = 0; i < count && first + i < 32u; i++) {
        shadow[first + i] = data[i];
        if (!fade_hold) now[first + i] = data[i];
    }
    if (!fade_hold) pal_dirty |= (uint16_t)((1u << (count >> 2)) - 1u) << (first >> 2) << ((now == now_bkg) ? 8 : 0);
}
void fade_set_bkg_palette(uint8_t first, uint8_t count, const palette_color_t *data) { store(shadow_bkg_palettes, now_bkg, first, count, data); }
void fade_set_sprite_palette(uint8_t first, uint8_t count, const palette_color_t *data) { store(shadow_spr, now_spr, first, count, data); }
void fade_set_dmg_palettes(uint8_t a, uint8_t b, uint8_t c) { (void)a; (void)b; (void)c; }
static void step_show(uint8_t s) {
    for (uint8_t i = 0; i < 32u; i++) { now_bkg[i] = dim(shadow_bkg_palettes[i], s); now_spr[i] = dim(shadow_spr[i], s); }
    pal_lv = s;
    pal_dirty = 0xFFFF;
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
    pal_dirty = 0xFFFF;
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

// ---- the frame: a list of screen parts, each with its scroll values, from the top down. The line interrupt puts them there
typedef struct { uint8_t x1, y1, x2, y2, wait; } Part;          // wait: lines to the next one, 0: the last
static Part parts[2][7];
static uint8_t part_line[7], part_n;
static volatile uint8_t part_set;
uint16_t line_p;                        // what the next interrupt shows (tools/build.py LINE)
uint8_t line_first[2];                  // lines to the second part, 0: there is none
uint8_t gbc_on;

void gbc_vblank(void) {                 // from play.c's interrupt
    REG8(0x20) &= 0xFEu;                // the line counter stands, at 0
    if (go) {
        part_set ^= 1u;
        copy(SPRITES, 0, (uint16_t)spr, sizeof(spr));
        copy(SPR_PALS, 0, (uint16_t)spr_pal, sizeof(spr_pal));
        if (pal_new) {
            pal_new = 0;
            copy(PALS, 0, (uint16_t)fx_pal, 256);
            for (uint8_t i = 0; i < 8u; i++) ((uint16_t *)(PALS + 256u))[(i << 2) + 1u] = behind[i];
            ((uint16_t *)(PALS + 256u))[33] = sky_col[0];
            ((uint16_t *)(PALS + 256u))[34] = sky_col[1];
            REG16(0x83E0) = fx_pal[PAL_MAP + 12u];              // the sky itself is behind everything
        }
        go = 0;
    }
    Part *p = parts[part_set];
    REG8(0x8032) = p->x1; REG8(0x8033) = p->y1;
    REG8(0x8034) = p->x2; REG8(0x8035) = p->y2;
    line_p = (uint16_t)(p + 1);
    if (line_first[part_set]) {
        REG8(0x22) = line_first[part_set];
        REG8(0x20) |= 0x81u;
    }
    sys_time++;
    if (crash_f < 36u) noise_step(crash_f++);
}

static void part_add(uint8_t line, uint8_t x1, uint8_t y1, uint8_t x2, uint8_t y2) {
    if (line >= 152u) return;
    if (part_n && part_line[part_n - 1u] == line) part_n--;
    Part *p = &parts[part_set ^ 1u][part_n];
    part_line[part_n++] = line;
    p->x1 = x1; p->y1 = y1; p->x2 = x2; p->y2 = y2;
}
static void gap_row(uint8_t x, uint8_t low) {
    uint8_t v = GAP_ROW * 8u - gbc_gap;
    uint16_t *c = cell(0, gbc_gap ? (gbc_gap >> 3) - 1u : 0), *d = cell(0, GAP_ROW);
    for (uint8_t i = 0; i < 20u; i++) {
        uint16_t *f = c + ((i >= gbc_clear) ? i : gbc_gap ? 10u : 0);
        d[i] = *f;
        d[(BEHIND) + i] = f[BEHIND];
    }
    part_n--;
    part_add(gbc_gap, 0, v, 0, v);
    part_add(gbc_gap + 8u, x, low, x, low);
}
static void parts_make(void) {
    uint8_t set = part_set ^ 1u, wy = gb_win_on ? WY_REG : 255u, x = SCX_REG, y = SCY_REG, low = y - 8u;
    part_n = 0;
    part_add(0, x, y, x, y);
    if (title) {
        // the buttons' page has the sky from below the logo on, the credits' from below their text on
        if (title == 2u && sky_on) part_add(16, 0, 0, -ws_sky, 0);
        part_add(gbc_gap, 0, low, sky_on && title == 2u ? -ws_sky : 0, sky_on && title == 2u ? 0 : low);
        if (gbc_clear) gap_row(0, low);
        if (title == 1u && sky_on) part_add(72, 0, low, -ws_sky, 0);
        part_add(128, -ws_ground, low, 0, low);
    } else {
        part_add(gbc_gap, x, low, x, low);
        if (gbc_clear) gap_row(x, low);
        if (gb_split) {                 // the level card
            part_add(39, level_banner_scx, low, level_banner_scx, low);
            part_add(128, x, low, x, low);
        }
    }
    if (wy < 144u) {
        uint8_t v = 144u - 8u - wy, at = wy + 8u;
        while (part_line[part_n - 1u] >= at) part_n--;
        part_add(at, 0, v, 0, v);
    }
    for (uint8_t i = 0; i < part_n; i++) parts[set][i].wait = (i + 1u < part_n) ? part_line[i + 1u] - part_line[i] : 0;
    line_first[set] = (part_n > 1u) ? part_line[1] + 1u : 0;    // (the counter's first line is the last one of the vblank)
}

static const uint8_t __far title_sprites[][4] = TITLE_SPRITES;
static const uint8_t __far title_cells[][4] = TITLE_CELLS;
static inline int16_t low_y(uint8_t y) { return (y < gbc_gap) ? (int16_t)y - 8 : y; }      // (put: 8 lines lower)
static void sprites_make(void) {
    uint8_t was = spr_n;
    spr_n = 0;
    if (gb_spr_on) {
        for (OAM_item_t *o = shadow_OAM; o < shadow_OAM + 40; o++) {
            if (!o->y || o->y >= 160u || !o->x || o->x >= 168u) continue;
            int16_t x = (int16_t)o->x - 8, y = (int16_t)o->y - 16;
            if (y < (int16_t)gbc_gap) y -= 8;
            uint16_t w = (uint16_t)(o->prop & 7u) << 9 | ((o->prop & 0x80u) ? 0 : FRONT) | ((o->prop & S_FLIPX) ? HFLIP : 0) | ((o->prop & S_FLIPY) ? 0x4000u : 0) | SPR_AT;
            if (gb_tall) {
                uint8_t t = o->tile & 0xFEu, f = (o->prop & S_FLIPY) ? 1 : 0;
                put(x, y, w + (t + f));
                put(x, y + 8, w + (t + 1u - f));
            } else put(x, y, w + o->tile);
        }
        if (title == 2u) for (uint8_t i = 0; i < TITLE_SPRITE_N; i++) {
            const uint8_t __far *b = title_sprites[i];
            put(b[0], b[1], (T_BUTTONS + b[2]) | (uint16_t)(8u + b[3]) << 9 | FRONT);
        }
        if (title && ws_run_y) for (uint8_t i = 0; i < 4u; i++) put(run_x + ((i & 2u) << 2), low_y(ws_run_y + ((i & 1u) << 3)), (T_RUN + i) | FRONT | 3u << 9);
    }
    for (uint8_t i = spr_n; i < was; i++) spr[(uint16_t)i << 1] = 0;
}

void wait_vbl_done(void) {
    if (pal_dirty) pal_make();
    while (go) halt();
    sprites_make();
    parts_make();
    __asm__ volatile ("" ::: "memory");
    go = 1;
    while (go) halt();
}

// ---- the title: sky, ground, big buttons and the running icon
void ws_title(uint8_t on) {
    if (on) { gbc_gap = (on == 2u) ? 24 : 64; gbc_clear = 0; }
    title = on;
    ws_run_y = 0;
    if (!on) { sky_on = 0; return; }
    ws_sky = ws_ground = 0;
    static const palette_color_t __far c[5] = { RGB(17, 30, 3), RGB(3, 17, 2), 0, RGB(0, 30, 31), RGB(31, 30, 0) };
    for (uint8_t i = 0; i < 5u; i++) big_pal[i] = c[i];
    copy(TILES + T_BUTTONS * 16u, ws_title_bank, ws_title_addr, TITLE_TILES << 4);
    copy(TILES + SKY_AT * 16u, ws_start_bank, ws_start_addr, SKY_N * 16u);
    if (on == 2u) for (uint8_t i = 0; i < sizeof(title_cells) / 4u; i++) {
        const uint8_t __far *b = title_cells[i];
        uint16_t *m = cell(b[0], b[1]);
        *m = (T_BUTTONS + b[2]) | (uint16_t)(8u + b[3]) << 9;
    }
}
// GDA's ground: 3 rows of 8 tiles from background tile `first` on
void ws_ground_tiles(uint8_t first) { copy(TILES + ((uint16_t)first << 4), ws_title_bank, ws_title_addr + (TITLE_TILES << 4), 24u * 16u); }
void ws_runner(uint8_t bank, uint16_t at, int16_t x, uint8_t y) {
    copy(TILES + T_RUN * 16u, bank, at, 64);
    run_x = x; ws_run_y = y;
}

uint8_t gb_random(void) {
    static uint16_t s = 1;
    s = s * 25173u + 13849u + REG8(0x8009) + (sys_time << 5);
    return s >> 8;
}
void ng_restart(void);                  // (tools/build.py)
void save_flush(void);
void reset(void) { save_flush(); ng_restart(); }

extern const unsigned char __far FontPusab[];
void setup_menu_font(void) { set_bkg_data(0xD0, 39, FontPusab); }
void level_select_vbl_isr(void) {}
void level_select_stat_isr(void) {}

// ---- sound
uint8_t mj_out[128];
volatile uint8_t sample_keeps_music;
// (only their addresses count: the recordings are ng_sfx)
const uint8_t __far play_sound_data[] = { 0 };
const uint8_t __far quit_sound_data[] = { 1 };
const uint8_t __far level_complete_sfx_data[] = { 2 };
void music_play_fur(uint8_t id) { mus_start(ws_fur_song[id]); }
void music_play_menu(void) { music_play_fur(FUR_MENULOOP); }
void ws_song(uint8_t n) { music_play_fur(ws_music_id[n]); }
void play_sample(uint8_t bank, const uint8_t *s, uint16_t n) { (void)bank; (void)n; mus_stop(); sfx_play(*s, SFX_ALONE); }
void play_sample_with_music(uint8_t bank, const uint8_t *s, uint16_t n) { (void)bank; (void)n; sfx_play(*s, mus_on ? SFX_OVER : SFX_ALONE); }
uint8_t is_sample_playing(void) { return sfx_on; }
void stop_sample(void) { sfx_stop(); }
void ws_levels_get(uint8_t *out) { mus_levels(out); }
void ws_crash(void) { crash_f = 0; noise_start(); }

static void fill(uint16_t at, uint16_t v, uint16_t n) { for (uint16_t *p = (uint16_t *)at; n; n--) *p++ = v; }
void gbc_enter(void) {                  // the console's screen for the menus
    screen_off();
    for (uint8_t i = 0; i < 16u; i++) wide[i] = P(i);
    title = sky_on = gb_split = gb_win_on = gb_spr_on = 0;
    SCX_REG = SCY_REG = VBK_REG = 0;
    ws_slide = 0;
    fade_hold = 0;
    crash_f = 255;
    memset(shadow_OAM, 0, sizeof(shadow_OAM));
    for (uint8_t i = 0; i < 64u; i++) { spr[(uint16_t)i << 1] = 0; }
    memset(fx_pal, 0, 256);
    fill(MAP2, 0, 1024);
    fill(MAP1, T_SOLID, 1024);
    fill(TILES + T_SOLID * 16u, 0x5555, 8);
    fill(TILES + T_BLANK * 16u, 0, 8);
    fade_set_black();
    go = 0;
    parts_make(); part_set ^= 1u; parts_make();
    gbc_on = 1;
    wait_vbl_done();
    v_wl = 0; v_wr = SCREEN_W - 1u;
    REG8(0x8002) = 0; REG8(0x8004) = SCREEN_W;
}
void gbc_leave(void) {
    screen_off();
    REG8(0x20) &= 0xFEu;
    gbc_on = 0;
    fill(MAP1, T_BLANK, 1024);
}
