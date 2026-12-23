// The Game Boy Color's screen for its own menu code: GBDK's calls on the WonderSwan Color's video chip (ws/menu/menu.h).
// Its tiles, maps, palettes and window are nearly the same thing here. A tile's colours 0..3 become 4..7 of the palette with
// the same number (0 would be see-through), a sprite's stay as they are, in palettes 8 to 15.
//
// Memory: sprite tiles 0x4000 (256), the window's map 0x6000, the sky, the big big_pal and the running icon 0x6800 on,
// background tiles 0x8000 (512, tile bank 1). Screen 2 is the Game Boy's background, screen 1 the sky of the title.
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

#define SPR_TILES 0x4000u
#define WIN_MAP   0x6000u
#define T_CLEAR   368u                  // (tile numbers of bank 0)
#define T_RUN     372u
#define T_BUTTONS 376u
#define T_SKY     414u                  // GDA's background: its different tiles (looks.py)
#define T_SKY_N   87u
#define TITLE_SKY (ws_title_addr + ((uint16_t)ws_button_n << 5))        // in the ROM: its tiles, its map, the ground's tiles
#define BG_TILES  0x8000u
#define BANK_1    0x2000u
#define EDGE      32                    // the Game Boy's screen starts here

static uint8_t crash_f = 255;           // the death noise in the music room
volatile uint8_t SCX_REG, SCY_REG, WX_REG, WY_REG, VBK_REG, gb_sink;
uint8_t gb_split, gb_spr_on, gb_win_on, gb_tall;
volatile uint16_t sys_time;
OAM_item_t shadow_OAM[40];
volatile uint8_t level_banner_scx;
uint8_t ws_sky, ws_ground, ws_run_y;
static uint8_t title;
static int16_t run_x;
int16_t ws_slide;

// ---- copies from the ROM
void far_copy(void *to, const void *from, uint16_t n) {
    uint8_t *d = to;
    const uint8_t *s = from;
    while (n--) *d++ = *s++;
}
uint16_t far_len(const char *s) { uint16_t n = 0; while (s[n]) n++; return n; }

// ---- tiles: 2 planes -> 4
static void tiles_put(uint16_t to, const uint8_t *s, uint16_t n, uint8_t third) {
    uint16_t *d = (uint16_t *)to;
    for (n <<= 3; n; n--, s += 2) {
        *d++ = *(const uint16_t *)s;
        *d++ = third;
    }
}
void set_bkg_data(uint8_t first, uint8_t n, const uint8_t *data) {
    uint16_t base = BG_TILES + ((VBK_REG & 1u) ? 0x2000u : 0);
    uint16_t c = n ? n : 256u, k = 256u - first;
    if (k > c) k = c;
    tiles_put(base + ((uint16_t)first << 5), data, k, 0xFF);
    if (c > k) tiles_put(base, data + (k << 4), c - k, 0xFF);
}
void get_bkg_data(uint8_t first, uint8_t n, uint8_t *data) {
    uint16_t at = BG_TILES + ((VBK_REG & 1u) ? 0x2000u : 0) + ((uint16_t)first << 5), *s = (uint16_t *)at;
    for (uint16_t k = (uint16_t)n << 3; k; k--, s += 2, data += 2) { data[0] = (uint8_t)*s; data[1] = *s >> 8; }
}
void set_sprite_data(uint8_t first, uint8_t n, const uint8_t *data) { tiles_put(SPR_TILES + ((uint16_t)first << 5), data, n ? n : 256u, 0); }

// ---- maps: tile bits 0..7, the rest from the attribute
static uint16_t attr(uint8_t a) {
    return BANK_1 | (uint16_t)(a & 7u) << 9 | ((a & 8u) ? 0x100u : 0) | ((a & 0x20u) ? 0x4000u : 0) | ((a & 0x40u) ? 0x8000u : 0);
}
static inline uint16_t *cell(uint16_t map, uint8_t x, uint8_t y) { return (uint16_t *)map + (((uint16_t)(y & 31u) << 5) | (x & 31u)); }
static void put_cell(uint16_t *c, uint8_t v, uint8_t vbk) {
    if (vbk) *c = (*c & 0xFFu) | attr(v);
    else *c = (*c & 0xFF00u) | v | BANK_1;
}
static void rect_put(uint16_t map, uint8_t x, uint8_t y, uint8_t w, uint8_t h, const uint8_t *t, uint8_t vbk) {
    for (; h; h--, y++) for (uint8_t i = 0; i < w; i++) put_cell(cell(map, x + i, y), *t++, vbk);
}
static void rect_fill(uint16_t map, uint8_t x, uint8_t y, uint8_t w, uint8_t h, uint8_t v) {
    uint8_t vbk = VBK_REG & 1u;
    for (; h; h--, y++) for (uint8_t i = 0; i < w; i++) put_cell(cell(map, x + i, y), v, vbk);
}
void set_bkg_tiles(uint8_t x, uint8_t y, uint8_t w, uint8_t h, const uint8_t *t) { rect_put(MAP2, x, y, w, h, t, VBK_REG & 1u); }
void gb_attrs(uint8_t x, uint8_t y, uint8_t w, uint8_t h, const uint8_t *t) { rect_put(MAP2, x, y, w, h, t, 1); }
void fill_bkg_rect(uint8_t x, uint8_t y, uint8_t w, uint8_t h, uint8_t v) { rect_fill(MAP2, x, y, w, h, v); }
void set_bkg_tile_xy(uint8_t x, uint8_t y, uint8_t v) { put_cell(cell(MAP2, x, y), v, VBK_REG & 1u); }
uint8_t get_bkg_tile_xy(uint8_t x, uint8_t y) { return (uint8_t)*cell(MAP2, x, y); }
// The window: its boxes are as wide as the Game Boy's screen. Here the frame goes on to both sides, the inside stays in the middle
void set_win_tiles(uint8_t x, uint8_t y, uint8_t w, uint8_t h, const uint8_t *t) {
    uint8_t vbk = VBK_REG & 1u;
    if (x || w != 20u) { rect_put(WIN_MAP, x + 4u, y, w, h, t, vbk); return; }
    for (; h; h--, y++, t += 20) {
        for (uint8_t i = 0; i < 28u; i++)
            put_cell(cell(WIN_MAP, i, y), t[(i == 0) ? 0 : (i < 5u) ? 1 : (i < 23u) ? i - 4u : (i < 27u) ? 18 : 19], vbk);
    }
}
void fill_win_rect(uint8_t x, uint8_t y, uint8_t w, uint8_t h, uint8_t v) {
    if (!x && w >= 20u) rect_fill(WIN_MAP, 0, y, 32, h, v);
    else rect_fill(WIN_MAP, x + 4u, y, w, h, v);
}
void set_win_tile_xy(uint8_t x, uint8_t y, uint8_t v) { put_cell(cell(WIN_MAP, x + 4u, y), v, VBK_REG & 1u); }

static void move(uint8_t x, uint8_t y, uint8_t w, uint8_t h, int8_t dx, uint16_t blank) {
    for (; h; h--, y++) for (uint8_t k = 0; k < w; k++) {
        uint8_t i = (dx < 0) ? k : w - 1u - k;
        uint16_t *a = cell(MAP2, x + i, y);
        *cell(MAP2, x + i + dx, y) = *a;
        *a = blank;
    }
}
void ws_wide(uint8_t page) {
    ws_slide = 0;                       // (left while the card slid)
    uint16_t blank = *cell(MAP2, 0, 6);
    for (uint8_t y = 0; y < 18u; y++) for (uint8_t x = 20; x < 32u; x++) *cell(MAP2, x, y) = blank;
    // the corners: a column of 3 and the row at the bottom
    uint8_t w = (page == 2u) ? 1 : 2;
    move(0, 15, 1, 3, -4, blank);
    move(1, 17, w, 1, -4, blank);
    move(19, 15, 1, 3, 4, blank);
    move(19u - w, 17, w, 1, 4, blank);
    if (page) move(1, 1, 2, 2, -4, blank);
    else move(0, 0, 3, 3, -4, blank);
    if (page == 1u) move(17, 1, 2, 2, 4, blank);
}
void ws_row(uint8_t y) { for (uint8_t x = 20; x < 32u; x++) *cell(MAP2, x, y) = *cell(MAP2, 0, y); }
uint8_t ws_x(int16_t x) {
    if (x < -30 || x > 199) return 0;
    return x ? (uint8_t)x : 1u;
}
void ws_clear(uint8_t x, uint8_t y, uint8_t w, uint8_t h) {
    for (; h; h--, y++) for (uint8_t i = 0; i < w; i++) *cell(MAP2, x + i, y) = T_CLEAR;
}

// ---- colours
palette_color_t shadow_bkg_palettes[32];
static palette_color_t shadow_spr[32], now_bkg[32], now_spr[32];
static palette_color_t big_pal[8];      // the big big_pal': 4..8 of the first sprite palette
uint8_t fade_hold;
static uint16_t pal_ram[256] __attribute__((aligned(2)));
static volatile uint8_t pal_new;
static uint8_t pal_lv = 4;

static uint16_t dim(uint16_t c, uint8_t step) {
    if (!step) return 0;
    if (step >= 4u) return c;
    return ((c & 31u) * step >> 2) | ((c >> 5 & 31u) * step >> 2) << 5 | ((c >> 10 & 31u) * step >> 2) << 10;
}
static uint16_t ws_col(uint16_t c) {
    static const uint8_t q[32] = { 0, 0, 1, 1, 2, 2, 3, 3, 4, 4, 5, 5, 6, 6, 7, 7, 8, 8, 9, 9, 10, 10, 11, 11, 12, 12, 13, 13, 14, 14, 15, 15 };
    return (uint16_t)q[c & 31u] << 8 | q[c >> 5 & 31u] << 4 | q[c >> 10 & 31u];
}
static void pal_make(void) {
    pal_new = 0;
    for (uint8_t i = 0; i < 32u; i++) {
        pal_ram[((uint16_t)(i >> 2) << 4) + 4u + (i & 3u)] = ws_col(now_bkg[i]);
        pal_ram[128u + ((uint16_t)(i >> 2) << 4) + (i & 3u)] = ws_col(now_spr[i]);
    }
    // the ground's, from the sky's (palette 4's own colours are the box's while that slides in): 3/4 of it, ever darker downwards
    // (GDA's src/color.c), black, the line
    static const uint16_t deep[6] = { 192, 161, 130, 99, 68, 37 };
    uint16_t g = now_bkg[12], *q = pal_ram + 4u * 16u + 8u;
    for (uint8_t i = 0; i < 6u; i++) {
        uint16_t d = deep[i];
        *q++ = ws_col(((g & 31u) * d + 128u) >> 8 | (((g >> 5 & 31u) * d + 128u) >> 8) << 5 | (((g >> 10 & 31u) * d + 128u) >> 8) << 10);
    }
    *q++ = 0;
    *q = ws_col(dim(0x7FFF, pal_lv));
    for (uint8_t i = 0; i < 5u; i++) pal_ram[132u + i] = ws_col(dim(big_pal[i], pal_lv));
    __asm__ volatile ("" ::: "memory");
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

// ---- the frame: a list of screen parts, each with its scroll values, from the top down
typedef struct { uint8_t line, x2, y2, map, wl, wr; } Part;
static Part parts[2][5];
static uint8_t part_n[2];
static volatile uint8_t part_set, part_i, part_go;
static uint8_t f_x1;
uint8_t gbc_on;

static void part_write(uint8_t set, uint8_t i) {
    Part *p = &parts[set][i];
    outportb(0x12, p->x2); outportb(0x13, p->y2);
    outportb(0x07, p->map);
    outportb(0x08, p->wl); outportb(0x0A, p->wr);
}
__attribute__((assume_ss_data, interrupt)) void __far gbc_line(void) {
    uint8_t i = part_i;
    if (i < part_n[part_set]) {
        Part *p = &parts[part_set][i];
        while (inportb(0x02) < p->line && inportb(0x02) >= p->line - 1u);     // (it comes a line early)
        part_write(part_set, i);
        part_i = ++i;
        if (i < part_n[part_set]) outportb(0x03, parts[part_set][i].line - 1u);
    }
    ws_int_ack(WS_INT_ACK_LINE_MATCH);
}
void gbc_vblank(void) {                 // from play.c's interrupt
    if (go) {
        part_set ^= 1u;
        outportb(0x10, f_x1); outportb(0x11, 0);
        outportb(0x00, v_ctl);
        if (pal_new) { pal_new = 0; dma(PALETTES, 0, (uint16_t)pal_ram, 512); }
        go = 0;
    }
    part_write(part_set, 0);
    part_i = 1;
    if (part_n[part_set] > 1u) outportb(0x03, parts[part_set][1].line - 1u);
    sys_time++;
    if (crash_f < 36u) noise_step(crash_f++);
}

static Part *part_add(Part *p, uint8_t set, uint8_t line, uint8_t x, uint8_t y) {
    if (part_n[set] && p[-1].line == line) p--;
    else part_n[set]++;
    p->line = line; p->x2 = x; p->y2 = y;
    p->map = MAP2 >> 11 << 4 | MAP1 >> 11;
    p->wl = 0; p->wr = 223;
    return p + 1;
}
static void parts_make(void) {
    uint8_t set = part_set ^ 1u, wy = gb_win_on ? WY_REG : 255u;
    Part *p = parts[set];
    part_n[set] = 0;
    p = part_add(p, set, 0, SCX_REG - EDGE, SCY_REG);
    if (gb_split) {
        int16_t s = ws_slide;
        p = part_add(p, set, 31, (uint8_t)s - EDGE, SCY_REG);
        // the card goes out on one side, the next one comes in on the other: never both
        if (s > 0) p[-1].wr = (s > 184) ? 0 : 184 - s;
        else if (s < 0) p[-1].wl = (s < -184) ? 223 : 39 - s;
        p = part_add(p, set, 120, SCX_REG - EDGE, SCY_REG);
    }
    if (title && wy > 120u) p = part_add(p, set, 120, (uint8_t)-ws_ground - EDGE, SCY_REG);
    if (wy < 144u) {
        p = part_add(p, set, wy, 0, (uint8_t)-wy);
        p[-1].map = WIN_MAP >> 11 << 4 | MAP1 >> 11;
    }
    f_x1 = -ws_sky;
}

static void sprites_make(void) {
    spr = (uint16_t *)((uint16_t)spr ^ SPR_TAB0 ^ SPR_TAB1);
    spr_n = 0;
    if (!gb_spr_on) return;
    for (OAM_item_t *o = shadow_OAM; o < shadow_OAM + 40; o++) {
        if (!o->y || o->y >= 160u || !o->x) continue;
        int16_t x = (int16_t)o->x + EDGE - 8 - ((o->x >= 200u) ? 256 : 0);     // (ws_x)
        uint8_t y = o->y - 16u;
        uint16_t w = (uint16_t)(o->prop & 7u) << 9 | ((o->prop & 0x80u) ? 0 : FRONT) | ((o->prop & S_FLIPX) ? 0x4000u : 0) | ((o->prop & S_FLIPY) ? 0x8000u : 0);
        if (gb_tall) {
            uint8_t t = o->tile & 0xFEu, f = (o->prop & S_FLIPY) ? 1 : 0;
            put(x, y, w | (t + f));
            put(x, y + 8, w | (t + 1u - f));
        } else put(x, y, w | o->tile);
    }
    if (title == 2u) for (const WsButton *b = ws_buttons; b < ws_buttons + ws_button_n; b++)
        put(b->x + EDGE, b->y, (T_BUTTONS + b->tile) | FRONT);
    if (title && ws_run_y) for (uint8_t i = 0; i < 4u; i++) {
        int16_t x = run_x + EDGE + ((i & 2u) << 2);
        if (x > -8 && x < 224) put(x, ws_run_y + ((i & 1u) << 3), (T_RUN + i) | FRONT | 3u << 9);
    }
}

void wait_vbl_done(void) {
    while (go) ia16_halt();
    sprites_make();
    parts_make();
    uint8_t v;
    while ((v = inportb(0x02)) >= 138u && v < 144u) ;       // (the console reads the sprite table about line 142)
    outportb(0x04, (uint16_t)spr >> 9);
    outportb(0x06, spr_n);
    v_ctl = title ? 0x27 : 0x26;
    __asm__ volatile ("" ::: "memory");
    go = 1;
    while (go) ia16_halt();
}

// ---- the title: sky, ground and the running icon
void ws_title(uint8_t on) {
    title = on;
    ws_run_y = 0;
    if (!on) return;
    ws_sky = ws_ground = 0;
    static const palette_color_t c[5] = { RGB(17, 30, 3), RGB(3, 17, 2), 0, RGB(0, 30, 31), RGB(31, 30, 0) };
    for (uint8_t i = 0; i < 5u; i++) big_pal[i] = c[i];
    memset((void *)(SPR_TILES + T_CLEAR * 32u), 0, 32);
    uint8_t bank = inportb(0xC3);
    BANK1(ws_title_bank);
    dma(SPR_TILES + T_BUTTONS * 32u, 3, ws_title_addr, (uint16_t)ws_button_n << 5);
    dma(SPR_TILES + T_SKY * 32u, 3, TITLE_SKY, T_SKY_N * 32u);
    dma(MAP1, 3, TITLE_SKY + T_SKY_N * 32u, 2048);
    BANK1(bank);
}
// GDA's ground: 3 rows of 8 tiles from background tile `first` on
void ws_ground_tiles(uint8_t first) {
    uint8_t bank = inportb(0xC3);
    BANK1(ws_title_bank);
    dma(BG_TILES + ((uint16_t)first << 5), 3, TITLE_SKY + T_SKY_N * 32u + 2048u, 24u * 32u);
    BANK1(bank);
}
void ws_runner(uint8_t bank, uint16_t at, int16_t x, uint8_t y) {
    uint8_t b = inportb(0xC3);
    BANK1(bank);
    dma(SPR_TILES + T_RUN * 32u, 3, at, 128);
    BANK1(b);
    run_x = x; ws_run_y = y;
}

// ---- big_pal. The second pad is SELECT
uint8_t joypad(void) {
    uint16_t k = ws_keypad_scan();
    uint8_t j = 0;
    if (k & WS_KEY_X1) j |= J_UP;
    if (k & WS_KEY_X2) j |= J_RIGHT;
    if (k & WS_KEY_X3) j |= J_DOWN;
    if (k & WS_KEY_X4) j |= J_LEFT;
    if (k & WS_KEY_A) j |= J_A;
    if (k & WS_KEY_B) j |= J_B;
    if (k & WS_KEY_START) j |= J_START;
    if (k & (WS_KEY_Y1 | WS_KEY_Y2 | WS_KEY_Y3 | WS_KEY_Y4)) j |= J_SELECT;
    return j;
}
uint8_t gb_random(void) {
    static uint16_t s = 1;
    s = s * 25173u + 13849u + inportb(0x02) + (sys_time << 5);
    return s >> 8;
}
void reset(void) { ia16_disable_irq(); __asm__ volatile ("ljmp $0xFFFF, $0"); for (;;); }

extern const unsigned char FontPusab[];
void setup_menu_font(void) { set_bkg_data(0xD0, 39, FontPusab); }
void level_select_vbl_isr(void) {}
void level_select_stat_isr(void) {}

// ---- sound
uint8_t mj_out[128];
volatile uint8_t sample_keeps_music;
// (only their addresses count: the recordings are ws_sfx)
const uint8_t play_sound_data[] = { 0 }, quit_sound_data[] = { 0 }, level_complete_sfx_data[] = { 0 };
void music_play_menu(void) { mus_start(ws_fur_song[FUR_MENULOOP]); }
void ws_song(uint8_t n) { mus_start(ws_fur_song[ws_music_id[n]]); }
static void sample(const uint8_t *s, uint8_t vol) { sfx_play((s == quit_sound_data) ? 1 : (s == level_complete_sfx_data) ? 2 : 0, vol); }
void play_sample(uint8_t bank, const uint8_t *s, uint16_t n) { (void)bank; (void)n; mus_stop(); sample(s, SFX_ALONE); }
void play_sample_with_music(uint8_t bank, const uint8_t *s, uint16_t n) { (void)bank; (void)n; sample(s, mus_on ? SFX_OVER : SFX_ALONE); }
uint8_t is_sample_playing(void) { return sfx_on; }
void stop_sample(void) { sfx_stop(); }
void ws_levels_get(uint8_t *out) { mus_levels(out); }
void ws_crash(void) { crash_f = 0; noise_start(); }

void gbc_enter(void) {                  // the console's screen for the menus
    outportb(0x00, 0);
    ws_int_disable(WS_INT_ENABLE_LINE_MATCH);
    title = gb_split = gb_win_on = gb_spr_on = 0;
    SCX_REG = SCY_REG = VBK_REG = 0;
    ws_slide = 0;
    fade_hold = 0;
    memset(shadow_OAM, 0, sizeof(shadow_OAM));
    memset(pal_ram, 0, sizeof(pal_ram));
    fade_set_black();
    outportb(0x01, 0x04);               // behind everything: colour 0 of the first palette
    part_n[0] = part_n[1] = 0;
    parts_make(); part_set ^= 1u; parts_make();
    gbc_on = 1;
    ws_int_set_handler(WS_INT_LINE_MATCH, gbc_line);
    ws_int_enable(WS_INT_ENABLE_LINE_MATCH);
    wait_vbl_done();
}
void gbc_leave(void) {
    ws_int_disable(WS_INT_ENABLE_LINE_MATCH);
    outportb(0x00, 0);
    gbc_on = 0;
    v_ctl = 0x07;
    outportb(0x07, MAP2 >> 11 << 4 | MAP1 >> 11);
    outportb(0x01, 0x0F);
}
