// The GBC's menus on the Game Gear: GBDK's drawing calls (gg/compat/gb/gb.h) for its VDP.
//
// The menu code thinks in GBC tiles (2 bits a pixel), 8 + 8 palettes of 4 colours and an attribute for
// each cell. Here every pair (tile, palette) in use becomes a Game Gear tile with the colours' places in
// the 32 colours. The GBC's tiles are kept in the VDP's memory after the ones shown. While a screen loads
// behind black (fade_hold) only the copies change; fade_from_black works out the colours' places
// (commit), after that every change shows at once.
//
// This code runs in ROM slot 2 (0x8000), which stays on it in the menus: the menu files, each in its own
// bank in slot 1, call it directly, and it can read their data. So its constants (font, level names) are
// there for all of them, like the GBC's bank 0.
#pragma codeseg LIT_7
#pragma constseg LIT_7
#include <gb/gb.h>
#include <gb/cgb.h>
#include "fade.h"
#include "gglevel.h"
#include "menu_consts.h"

__sfr __at 0x7E VCOUNTER_;
__sfr __at 0xBE VDATA;
__sfr __at 0xBF VCTRL;
__sfr __at 0x7F PSG_;
__sfr __at 0xDC JOY1;
__sfr __at 0x00 GGIO;
#define SLOT1 (*(volatile uint8_t *)0xFFFE)
#define SLOT2 (*(volatile uint8_t *)0xFFFF)

#define COLS 20u
#define ROWS 18u
#define WROWS 12u
#define SPR_SLOTS 32u
#define NONE 0xFFu
#define V_SPR   0x2000u     // the sprites' tiles
#define V_SPR2  0x2400u     // the GBC's sprite tiles (64)
#define V_BG2   0x2800u     // the GBC's background tiles (256)
#define V_MAP   0x3800u
#define V_SAT   0x3F00u

volatile uint8_t SCX_REG, SCY_REG, WX_REG, WY_REG, VBK_REG, sh_sink;
uint8_t sh_split, sh_start, sh_spr_on, sh_win_on;
volatile uint16_t sys_time;
uint8_t fade_hold;
uint8_t sh_over;                    // colours that found no place of their own (should stay 0)

// (in the level's big arrays, which each level's start clears: play.c)
extern uint8_t anim_tab[800], pair_tab[512], act[256];
#define cell_t     anim_tab
#define cell_a     (anim_tab + ROWS * COLS)
#define slot_t     pair_tab
#define slot_a     (pair_tab + 256)
#define slot_next  act
#define slot_first ((uint8_t *)0xDA00)
static uint8_t wcell[2][WROWS * COLS];
static uint8_t out_t, out_a;                // columns 20..31: one cell for all of them
static uint16_t slot_n;
static uint8_t spr_t[SPR_SLOTS], spr_a[SPR_SLOTS];
static uint8_t oam_y[40], oam_x[40], oam_t[40], oam_a[40], oam_g[40];
static uint16_t col[64];                    // the palettes: background, sprites (Game Gear colours)
static uint8_t place[64];                   // where they are in cram: 0..31
static uint16_t cram[32];
static uint8_t taken[32];
static uint8_t half[16];                    // palette: 0 or 16
uint8_t fade_lv; static uint8_t cram_dirty, win_row, win_dirty, split_wait;

// ---- the VDP's memory, a byte every 29 cycles or more (the picture is on)
static uint8_t *vp;
static uint16_t va;
static uint8_t vn;
static void v_read(void) __naked {      // vn bytes from va to vp
    __asm
        ld      hl, (_va)
        ld      a, l
        di
        out     (0xBF), a
        ld      a, h
        out     (0xBF), a
        ei
        ld      hl, (_vp)
        ld      a, (_vn)
        ld      b, a
        nop
        nop
    1$: in      a, (0xBE)
        ld      (hl), a
        inc     hl
        nop
        djnz    1$
        ret
    __endasm;
}
static void v_write(void) __naked {     // vn bytes from vp to va
    __asm
        ld      hl, (_va)
        ld      a, l
        di
        out     (0xBF), a
        ld      a, h
        or      a, #0x40
        out     (0xBF), a
        ei
        ld      hl, (_vp)
        ld      a, (_vn)
        ld      b, a
    1$: ld      a, (hl)
        out     (0xBE), a
        inc     hl
        nop
        djnz    1$
        ret
    __endasm;
}

// The tile in px2 (2 planes) in a palette's colours, to va. For each palette there is a piece of code in RAM
// that sends the 4 planes of a row from its 2 in b and c (code_make): each plane is one of the 16 functions
// of two bits, the operations below
static uint8_t px2[16];
#define CODE(p) ((uint8_t *)(((p) & 8u) ? 0xDB00u : 0xD900u) + (uint8_t)(((p) & 7u) << 5))     // 32 bytes each
static uint8_t code_ok[16];
static uint8_t *code;
static void v_convert(void) __naked {
    __asm
        ld      hl, (_va)
        ld      a, l
        di
        out     (0xBF), a
        ld      a, h
        or      a, #0x40
        out     (0xBF), a
        ei
        ld      hl, #_px2
        ld      a, #8
    1$: push    af
        ld      b, (hl)
        inc     hl
        ld      c, (hl)
        inc     hl
        push    hl
        ld      hl, #3$
        push    hl
        ld      hl, (_code)
        jp      (hl)
    3$: pop     hl
        pop     af
        dec     a
        jr      nz, 1$
        ret
    __endasm;
}

static void hscroll(uint8_t x) {
    __asm__("di");
    VCTRL = x;
    VCTRL = 0x88;
    __asm__("ei");
}

// the lines under a split view: SCX counts from line 31 to 119 only
static void split_poll(void) {
    if (split_wait && VCOUNTER_ >= 140u && VCOUNTER_ < 192u) {
        while (VCOUNTER_ < 144u) ;
        hscroll(0);
        split_wait = 0;
    }
}

static void code_make(uint8_t pal) {
    // by the function's values for (b, c) = 11, 01, 10, 00 (bits 3..0): b and c are planes 0 and 1
    static const uint8_t op[16][3] = {
        { 0xAF, 0, 0 },             // 0:        xor a
        { 0x78, 0xB1, 0x2F },       // 00:       ld a,b  or c   cpl
        { 0x79, 0x2F, 0xA0 },       // b & ~c:   ld a,c  cpl    and b
        { 0x79, 0x2F, 0 },          // ~c
        { 0x78, 0x2F, 0xA1 },       // c & ~b
        { 0x78, 0x2F, 0 },          // ~b
        { 0x78, 0xA9, 0 },          // b ^ c
        { 0x78, 0xA1, 0x2F },       // ~(b & c)
        { 0x78, 0xA1, 0 },          // b & c
        { 0x78, 0xA9, 0x2F },       // ~(b ^ c)
        { 0x78, 0, 0 },             // b
        { 0x79, 0x2F, 0xB0 },       // b | ~c
        { 0x79, 0, 0 },             // c
        { 0x78, 0x2F, 0xB1 },       // c | ~b
        { 0x78, 0xB1, 0 },          // b | c
        { 0x3E, 0xFF, 0 },          // 1
    };
    code = CODE(pal);
    if (code_ok[pal]) return;
    code_ok[pal] = 1;
    const uint8_t *q = place + (uint8_t)(pal << 2);
    uint8_t v0 = q[0], v1 = q[1], v2 = q[2], v3 = q[3];
    if (v1 == NONE) v1 = 0;
    if (v2 == NONE) v2 = 0;
    if (v3 == NONE) v3 = 0;
    if (pal >= 8u || v0 == NONE) v0 = 0;
    uint8_t *w = code;
    for (uint8_t k = 0; k < 4u; k++) {
        const uint8_t *o = op[(uint8_t)((v0 & 1u) | ((v1 & 1u) << 1) | ((v2 & 1u) << 2) | ((v3 & 1u) << 3))];
        *w++ = o[0]; *w++ = o[1]; *w++ = o[2];  // (0: nop. The picture is on: 26 cycles from byte to byte)
        *w++ = 0;
        *w++ = 0xD3; *w++ = 0xBE;               // out (0xBE), a
        v0 >>= 1; v1 >>= 1; v2 >>= 1; v3 >>= 1;
    }
    *w = 0xC9;
}

static uint8_t rev8(uint8_t v) {
    v = (uint8_t)((v << 4) | (v >> 4));
    v = (uint8_t)(((v & 0x33u) << 2) | ((v >> 2) & 0x33u));
    return (uint8_t)(((v & 0x55u) << 1) | ((v >> 1) & 0x55u));
}

static void px_load(uint16_t from) {
    va = from; vp = px2; vn = 16;
    v_read();
}

// ---- the colours' places (cram: a free one is 0xFFFF)
static uint16_t fc_c;
static uint8_t fc_h;
static uint8_t find_colour(void) __naked {      // fc_c among the 16 from fc_h on: its place, or 255
    __asm
        ld      a, (_fc_h)
        ld      c, a
        add     a, a
        ld      e, a
        ld      d, #0
        ld      hl, #_cram
        add     hl, de
        ld      de, (_fc_c)
        ld      b, #16
    1$: ld      a, (hl)
        inc     hl
        cp      a, e
        jr      nz, 2$
        ld      a, (hl)
        cp      a, d
        jr      z, 3$
    2$: inc     hl
        inc     c
        djnz    1$
        ld      c, #255
    3$: ld      a, c
        ret
    __endasm;
}
static uint8_t colour_place(uint8_t i) {        // for palette colour i, in its palette's half
    uint8_t h = (i >= 32u) ? 16u : half[i >> 2], best = NONE;
    uint16_t c = col[i], dist = 0xFFFF;
    uint8_t from = (i >= 32u) ? 17u : h;        // (the first of the second half: see-through in sprites)
    fc_h = h; fc_c = c;
    best = find_colour();
    if (best != NONE && best >= from) return best;
    best = NONE;
    for (uint8_t k = (uint8_t)(h + 15u); ; k--) {
        if (!taken[k]) { best = k; break; }
        if (k == from) break;
    }
    if (best == NONE) {                         // full: the nearest one
        sh_over++;
        for (uint8_t k = from; k < (uint8_t)(h + 16u); k++) {
            uint16_t d = 0, a = cram[k], b = c;
            for (uint8_t s = 0; s < 3u; s++) {
                int8_t e = (int8_t)((uint8_t)a & 15u) - (int8_t)((uint8_t)b & 15u);
                if (e < 0) e = -e;
                d += (uint8_t)((uint8_t)e * (uint8_t)e);
                a >>= 4; b >>= 4;
            }
            if (d < dist) { dist = d; best = k; }
        }
        return best;
    }
    taken[best] = 1;
    cram[best] = c;
    cram_dirty = 1;
    return best;
}

static uint8_t px_colours(void) __naked {       // which of its 4 colours the tile in px2 has (bits)
    __asm
        ld      hl, #_px2
        ld      bc, #0                  ; b: 11, c: 01
        ld      de, #0                  ; d: 10, e: not 00
        exx
        ld      b, #8
        exx
        push    ix
        .db     0xDD, 0x2E, 0           ; ld ixl, 0: 00
    1$: ld      a, (hl)
        inc     hl
        ld      e, a
        and     a, (hl)
        or      a, b
        ld      b, a
        ld      a, (hl)
        cpl
        and     a, e
        or      a, c
        ld      c, a
        ld      a, e
        cpl
        and     a, (hl)
        or      a, d
        ld      d, a
        ld      a, (hl)
        or      a, e
        cpl
        .db     0xDD, 0xB5              ; or a, ixl
        .db     0xDD, 0x6F              ; ld ixl, a
        inc     hl
        exx
        dec     b
        exx
        jr      nz, 1$
        .db     0xDD, 0x7D              ; ld a, ixl
        pop     ix
        ld      l, #0
        or      a, a
        jr      z, 2$
        set     0, l
    2$: ld      a, c
        or      a, a
        jr      z, 3$
        set     1, l
    3$: ld      a, d
        or      a, a
        jr      z, 4$
        set     2, l
    4$: ld      a, b
        or      a, a
        jr      z, 5$
        set     3, l
    5$: ld      a, l
        ret
    __endasm;
}

static void pal_need(uint8_t pal, uint8_t m) {
    uint8_t i = (uint8_t)(pal << 2);
    if (pal >= 8u) m &= 0x0Eu;
    for (; m; m >>= 1, i++) if ((m & 1u) && place[i] == NONE) { place[i] = colour_place(i); code_ok[pal] = 0; }
}

// ---- background tiles
static void slot_draw(uint8_t s) {
    split_poll();
    px_load(V_BG2 + ((uint16_t)slot_t[s] << 4));
    uint8_t pal = slot_a[s] & 7u;
    const uint8_t *q = place + (uint8_t)(pal << 2);
    if (!fade_hold && (q[0] == NONE || q[1] == NONE || q[2] == NONE || q[3] == NONE)) pal_need(pal, px_colours());
    code_make(pal);
    va = (uint16_t)s << 5;
    v_convert();
}

static void slots_clear(void) {
    slot_n = 0;
    memset(slot_first, NONE, 256);
}

// (255 as a link: none. So slot 255 is not used)
static uint8_t slot_find(uint8_t t, uint8_t a, uint8_t draw) {
    a &= 7u;
    uint8_t s = slot_first[t];
    while (s != NONE) {
        if (slot_a[s] == a) return s;
        s = slot_next[s];
    }
    if (slot_n >= NONE) {
        // full: only what the screen shows stays
        static uint8_t used[32];
        memset(used, 0, sizeof(used));
        for (uint16_t i = 0; i < ROWS * COLS; i++) {
            s = slot_first[cell_t[i]];
            while (s != NONE && slot_a[s] != (cell_a[i] & 7u)) s = slot_next[s];
            if (s != NONE) used[s >> 3] |= (uint8_t)(1u << (s & 7u));
        }
        for (s = 0; s != NONE; s++) if (!(used[s >> 3] & (uint8_t)(1u << (s & 7u)))) break;
        if (s == NONE) return 0;
        uint8_t *q = &slot_first[slot_t[s]];
        while (*q != s) q = &slot_next[*q];
        *q = slot_next[s];
    } else s = (uint8_t)slot_n++;
    slot_t[s] = t; slot_a[s] = a;
    slot_next[s] = slot_first[t];
    slot_first[t] = s;
    if (draw) slot_draw(s);
    return s;
}

static void map_put(uint8_t x, uint8_t y, uint8_t t, uint8_t a) {
    uint8_t s = slot_find(t, a, 1);
    static uint8_t w[2];
    w[0] = s;
    w[1] = half[a & 7u] ? 8u : 0;
    vp = w; vn = 2;
    va = V_MAP + ((uint16_t)(uint8_t)(y + 3u) << 6) + (uint8_t)((uint8_t)((x + 6u) & 31u) << 1);
    v_write();
}

static void cell_show(uint8_t x, uint8_t y) {
    uint16_t i;
    if (y >= win_row) {
        i = (uint16_t)(uint8_t)(y - win_row) * COLS + x;
        if ((uint8_t)(y - win_row) < WROWS) map_put(x, y, wcell[0][i], wcell[1][i]);
        return;
    }
    i = (uint16_t)y * COLS + x;
    map_put(x, y, cell_t[i], cell_a[i]);
}

static void cell_set(uint8_t x, uint8_t y, uint8_t v) {
    uint8_t k = VBK_REG & 1u;
    if (y >= ROWS) return;
    if (x >= COLS) {
        if (k) out_a = v; else out_t = v;
        return;
    }
    uint8_t *p = (k ? cell_a : cell_t) + ((uint16_t)y * COLS + x);
    if (*p == v) return;
    *p = v;
    // (an attribute shows with the tile set after it, or here when only it changes)
    if (!fade_hold && y < win_row) cell_show(x, y);
}

void set_bkg_tile_xy(uint8_t x, uint8_t y, uint8_t tile) { cell_set(x & 31u, y & 31u, tile); }
uint8_t get_bkg_tile_xy(uint8_t x, uint8_t y) { return ((VBK_REG & 1u) ? cell_a : cell_t)[(uint16_t)y * COLS + x]; }

void set_bkg_tiles(uint8_t x, uint8_t y, uint8_t w, uint8_t h, const uint8_t *tiles) {
    if (fade_hold && (uint8_t)(x + w) <= COLS && (uint8_t)(y + h) <= ROWS) {
        uint8_t *p = ((VBK_REG & 1u) ? cell_a : cell_t) + ((uint16_t)y * COLS + x);
        for (; h; h--) { memcpy(p, tiles, w); p += COLS; tiles += w; }
        return;
    }
    for (uint8_t r = 0; r < h; r++) for (uint8_t c = 0; c < w; c++) cell_set((uint8_t)(x + c) & 31u, (uint8_t)(y + r) & 31u, *tiles++);
}
void sh_attrs(uint8_t x, uint8_t y, uint8_t w, uint8_t h, const uint8_t *tiles) {
    VBK_REG = 1;
    set_bkg_tiles(x, y, w, h, tiles);
    VBK_REG = 0;
}
void fill_bkg_rect(uint8_t x, uint8_t y, uint8_t w, uint8_t h, uint8_t tile) {
    if (fade_hold && w == 32u && h == 32u) {
        if (VBK_REG & 1u) { memset(cell_a, tile, ROWS * COLS); out_a = tile; }
        else { memset(cell_t, tile, ROWS * COLS); out_t = tile; }
        return;
    }
    if (fade_hold && (uint8_t)(x + w) <= COLS && (uint8_t)(y + h) <= ROWS) {
        uint8_t *p = ((VBK_REG & 1u) ? cell_a : cell_t) + ((uint16_t)y * COLS + x);
        for (; h; h--) { memset(p, tile, w); p += COLS; }
        return;
    }
    for (uint8_t r = 0; r < h; r++) for (uint8_t c = 0; c < w; c++) cell_set((uint8_t)(x + c) & 31u, (uint8_t)(y + r) & 31u, tile);
}

void set_win_tile_xy(uint8_t x, uint8_t y, uint8_t tile) {
    if (x >= COLS || y >= WROWS) return;
    wcell[VBK_REG & 1u][(uint16_t)y * COLS + x] = tile;
    win_dirty = 1;
}
void set_win_tiles(uint8_t x, uint8_t y, uint8_t w, uint8_t h, const uint8_t *tiles) {
    for (uint8_t r = 0; r < h; r++) for (uint8_t c = 0; c < w; c++) set_win_tile_xy((uint8_t)(x + c), (uint8_t)(y + r), *tiles++);
}
void fill_win_rect(uint8_t x, uint8_t y, uint8_t w, uint8_t h, uint8_t tile) {
    for (uint8_t r = 0; r < h; r++) for (uint8_t c = 0; c < w; c++) set_win_tile_xy((uint8_t)(x + c), (uint8_t)(y + r), tile);
}

void set_bkg_data(uint8_t first, uint8_t n, const uint8_t *data) {
    do {
        va = V_BG2 + ((uint16_t)first << 4); vp = (uint8_t *)data; vn = 16;
        v_write();
        if (!fade_hold) for (uint8_t s = slot_first[first]; s != NONE; s = slot_next[s]) slot_draw(s);
        data += 16;
        first++;
    } while (--n);
}
void get_bkg_data(uint8_t first, uint8_t n, uint8_t *data) {
    do {
        va = V_BG2 + ((uint16_t)first << 4); vp = data; vn = 16;
        v_read();
        data += 16;
        first++;
    } while (--n);
}

// ---- sprites
static void spr_draw(uint8_t s) {
    uint8_t a = spr_a[s];
    px_load(V_SPR2 + ((uint16_t)spr_t[s] << 4));
    if (a & S_FLIPX) for (uint8_t i = 0; i < 16u; i++) px2[i] = rev8(px2[i]);
    if (a & S_FLIPY) for (uint8_t i = 0; i < 8u; i++) {
        uint8_t j = (uint8_t)(14u - (i & 0xFEu)) | (i & 1u), t = px2[i];
        px2[i] = px2[j]; px2[j] = t;
    }
    uint8_t pal = (uint8_t)(8u + (a & 7u));
    pal_need(pal, px_colours());
    code_make(pal);
    va = V_SPR + ((uint16_t)s << 5);
    v_convert();
}

static uint8_t spr_find(uint8_t t, uint8_t a) {
    a &= 0x67u;
    uint8_t s, f = NONE;
    for (s = 0; s < SPR_SLOTS; s++) {
        if (spr_t[s] == t && spr_a[s] == a) return s;
        if (spr_t[s] == NONE && f == NONE) f = s;
    }
    if (f == NONE) {            // full: one no sprite uses
        for (f = 0; f < SPR_SLOTS; f++) {
            uint8_t k = 0;
            for (; k < 40u; k++) if (oam_g[k] == f && oam_y[k]) break;
            if (k == 40u) break;
        }
        if (f == SPR_SLOTS) return 0;
        for (uint8_t k = 0; k < 40u; k++) if (oam_g[k] == f) oam_g[k] = NONE;
    }
    spr_t[f] = t; spr_a[f] = a;
    spr_draw(f);
    return f;
}

void set_sprite_data(uint8_t first, uint8_t n, const uint8_t *data) {
    do {
        va = V_SPR2 + ((uint16_t)first << 4); vp = (uint8_t *)data; vn = 16;
        v_write();
        if (!fade_hold) for (uint8_t s = 0; s < SPR_SLOTS; s++) if (spr_t[s] == first) spr_draw(s);
        data += 16;
        first++;
    } while (--n);
}
void set_sprite_tile(uint8_t n, uint8_t tile) { if (oam_t[n] != tile) { oam_t[n] = tile; oam_g[n] = NONE; } }
void set_sprite_prop(uint8_t n, uint8_t prop) { if (oam_a[n] != prop) { oam_a[n] = prop; oam_g[n] = NONE; } }
void move_sprite(uint8_t n, uint8_t x, uint8_t y) { oam_x[n] = x; oam_y[n] = y; }

// ---- palettes
// Colours that shared a place and no longer are the same get their own
static void palettes_sync(void) {
    static uint8_t seen[32];
    uint8_t redo[16], any = 0;
    memset(seen, 0, sizeof(seen));
    memset(redo, 0, sizeof(redo));
    for (uint8_t i = 0; i < 64u; i++) {
        uint8_t p = place[i];
        if (p == NONE) continue;
        if (!seen[p]) {
            seen[p] = 1;
            if (cram[p] != col[i]) { cram[p] = col[i]; cram_dirty = 1; }
        } else if (cram[p] != col[i]) { place[i] = NONE; code_ok[i >> 2] = 0; redo[i >> 2] = 1; any = 1; }
    }
    if (!any) return;
    for (uint8_t k = 0; k < 32u; k++) if (!seen[k]) { taken[k] = 0; cram[k] = 0xFFFF; }
    for (uint8_t p = 0; p < 16u; p++) {
        if (!redo[p]) continue;
        if (p < 8u) { for (uint8_t s = 0; s < (uint8_t)slot_n; s++) if (slot_a[s] == p) slot_draw(s); }
        else for (uint8_t s = 0; s < SPR_SLOTS; s++) if (spr_t[s] != NONE && (spr_a[s] & 7u) == (uint8_t)(p - 8u)) spr_draw(s);
    }
}

static void pal_store(uint8_t i, uint8_t n, const palette_color_t *data) {
    // 5 bits -> 4, as gg/tools/convert.py
    static const uint8_t c4[32] = { 0,0,1,1,2,2,3,3,4,4,5,5,6,6,7,7,8,8,9,9,10,10,11,11,12,12,13,13,14,14,15,15 };
    uint8_t *q = (uint8_t *)(col + i);
    const uint8_t *p = (const uint8_t *)data;
    for (n <<= 2; n; n--) {
        uint8_t l = *p++, h = *p++;
        *q++ = c4[l & 31u] | (uint8_t)(c4[(uint8_t)((l >> 5) | (h << 3)) & 31u] << 4);
        *q++ = c4[(h >> 2) & 31u];
    }
    if (!fade_hold) palettes_sync();
}
void fade_set_bkg_palette(uint8_t first, uint8_t count, const palette_color_t *data) BANKED { pal_store((uint8_t)(first << 2), count, data); }
void fade_set_sprite_palette(uint8_t first, uint8_t count, const palette_color_t *data) BANKED { pal_store((uint8_t)(32u + (first << 2)), count, data); }
void fade_set_dmg_palettes(uint8_t bgp, uint8_t obp0, uint8_t obp1) BANKED { (void)bgp; (void)obp0; (void)obp1; }
void fade_set_black(void) BANKED { fade_lv = 0; cram_dirty = 1; }
void fade_capture_current(void) BANKED {}

// ---- a frame
static void cram_send(void) {
    static const uint8_t dim[64] = {    // quarters
        0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,  0,0,0,0,1,1,1,1,2,2,2,2,3,3,3,3,
        0,0,1,1,2,2,3,3,4,4,5,5,6,6,7,7,  0,0,1,2,3,3,4,5,6,6,7,8,9,9,10,11 };
    static uint8_t b[64];
    for (uint8_t i = 0; i < 32u; i++) {
        uint16_t c = cram[i];
        uint8_t l = (uint8_t)c, h = (uint8_t)(c >> 8);
        if (fade_lv < 4u) {
            const uint8_t *d = dim + (uint8_t)(fade_lv << 4);
            l = d[l & 15u] | (uint8_t)(d[l >> 4] << 4);
            h = d[h];
        }
        b[(uint8_t)(i << 1)] = l;
        b[(uint8_t)(i << 1) + 1u] = h;
    }
    cram_dirty = 0;
    while (VCOUNTER_ < 168u || VCOUNTER_ >= 192u) ;
    va = 0xC000u; vp = b; vn = 64;
    v_write();
}

extern uint8_t music_ready;
void mus_menu_sync(void);

void wait_vbl_done(void) {
    static uint8_t sy[41], sxt[80];
    uint8_t n = 0;
    if (sh_spr_on) for (uint8_t k = 0; k < 40u; k++) {
        uint8_t y = oam_y[k], x = oam_x[k];
        if (!y || y >= 160u || !x || x >= 168u) continue;
        if (oam_g[k] == NONE) {
            uint8_t s = spr_find(oam_t[k], oam_a[k]);
            oam_g[k] = s;
        }
        sy[n] = (uint8_t)(y + 7u);
        sxt[(uint8_t)(n << 1)] = (uint8_t)(x + 40u);
        sxt[(uint8_t)(n << 1) + 1u] = oam_g[k];
        n++;
    }
    sy[n++] = 0xD0;
    uint8_t wr = sh_win_on ? (uint8_t)((uint8_t)(WY_REG + 7u) >> 3) : ROWS;
    if (wr > ROWS) wr = ROWS;
    if (wr != win_row || (win_dirty && wr < ROWS)) {
        uint8_t r = (wr < win_row) ? wr : win_row;
        win_row = wr;
        for (; r < ROWS; r++) for (uint8_t x = 0; x < COLS; x++) cell_show(x, r);
    }
    win_dirty = 0;
    mus_menu_sync();
    while (split_wait) split_poll();
    if (cram_dirty) cram_send();
    else while (VCOUNTER_ < 168u || VCOUNTER_ >= 192u) ;
    if (!sh_split) hscroll((uint8_t)-SCX_REG);
    va = V_SAT; vp = sy; vn = n;
    v_write();
    if (n > 1u) {
        va = V_SAT + 128u; vp = sxt; vn = (uint8_t)((n - 1u) << 1);
        v_write();
    }
    sys_time++;
    while (VCOUNTER_ >= 168u && VCOUNTER_ < 192u) ;
    if (sh_split) {
        while (VCOUNTER_ >= 192u || VCOUNTER_ < 53u) ;
        if (VCOUNTER_ < 140u) {
            hscroll((uint8_t)-level_banner_scx);
            split_wait = 1;
        }
    }
}

// A row's cells to slots (kept in the window's cells, which nothing uses yet), and those to name table words
static void cells_slots(const uint8_t *c, uint8_t *w) {
    static uint8_t lt, la, ls;
    for (uint8_t x = COLS; x; x--) {
        uint8_t a = c[ROWS * COLS];
        if (*c != lt || a != la || !slot_n) { lt = *c; la = a; ls = slot_find(lt, a, 0); }
        *w++ = ls;
        c++;
    }
}
static void row_words(const uint8_t *c, uint8_t *w) {
    for (uint8_t x = COLS; x; x--) {
        uint8_t s = *c++;
        *w++ = s;
        *w++ = half[slot_a[s]] >> 1;
    }
}

// The colours' places and everything drawn, behind black
static void commit(void) {
    static uint8_t need[16];
    fade_hold = 1;
    win_row = ROWS;
    cram_dirty = 1;
    slots_clear();
    memset(need, 0, sizeof(need));
    memset(place, NONE, sizeof(place));
    memset(taken, 0, sizeof(taken));
    memset(code_ok, 0, sizeof(code_ok));
    memset(cram, 0xFF, sizeof(cram));
    memset(spr_t, NONE, sizeof(spr_t));
    memset(oam_g, NONE, sizeof(oam_g));
    sh_over = 0;
    for (uint8_t y = 0; y < ROWS; y++) {
        uint16_t o = (uint16_t)y * COLS;
        cells_slots(cell_t + o, wcell[0] + o);
    }
    slot_find(out_t, out_a, 0);
    for (uint8_t s = 0; s < (uint8_t)slot_n; s++) {
        uint8_t p = slot_a[s];
        if (need[p] == 15u) continue;
        px_load(V_BG2 + ((uint16_t)slot_t[s] << 4));
        need[p] |= px_colours();
    }
    // the sprites' colours first (only the second half can have them), then the palettes, each in the half
    // where it needs fewer new places
    if (sh_spr_on) for (uint8_t k = 0; k < 40u; k++) if (oam_y[k] && oam_y[k] < 160u) {
        px_load(V_SPR2 + ((uint16_t)oam_t[k] << 4));
        pal_need((uint8_t)(8u + (oam_a[k] & 7u)), px_colours());
    }
    for (uint8_t t = 4; t; t--) for (uint8_t p = 0; p < 8u; p++) {      // those with the most colours first
        static const uint8_t bits[16] = { 0, 1, 1, 2, 1, 2, 2, 3, 1, 2, 2, 3, 2, 3, 3, 4 };
        if (bits[need[p]] != t) continue;
        uint8_t want[2];
        for (uint8_t h = 0; h < 2u; h++) {
            uint8_t n = 0, room = 0, f = h ? 16u : 0;
            { const uint8_t *q = taken + f; for (uint8_t k = 16; k; k--) if (!*q++) room++; }
            const uint16_t *v = col + (uint8_t)(p << 2);
            fc_h = f;
            for (uint8_t m = need[p]; m; m >>= 1, v++) {
                if (!(m & 1u)) continue;
                fc_c = *v;
                if (find_colour() == NONE) n++;
            }
            want[h] = (n > room) ? (uint8_t)(n + 8u) : n;
        }
        half[p] = (want[1] < want[0]) ? 16u : 0;
        pal_need(p, need[p]);
    }
    for (uint8_t s = 0; s < (uint8_t)slot_n; s++) slot_draw(s);
    {
        // whole rows: columns 0..25 at 6..31 of the name table, 26..31 at its left edge
        static uint8_t row[64];
        const uint8_t *ct = wcell[0];
        uint8_t o = slot_find(out_t, out_a, 1), oh = half[out_a & 7u] ? 8u : 0;
        for (uint8_t i = 0; i < 64u; i += 2u) { row[i] = o; row[i + 1u] = oh; }
        va = V_MAP + (3u << 6); vn = 64;
        for (uint8_t y = 0; y < ROWS; y++) {
            row_words(ct, row + 12);
            ct += COLS;
            vp = row;
            v_write();
            va += 64u;
        }
    }
    fade_hold = 0;
    if (sh_spr_on) for (uint8_t k = 0; k < 40u; k++) if (oam_y[k] && oam_y[k] < 160u) oam_g[k] = spr_find(oam_t[k], oam_a[k]);
}

void fade_to_black(uint8_t delay_frames) BANKED {
    for (uint8_t s = 4; s; ) {
        s--;
        fade_lv = s; cram_dirty = 1;
        wait_vbl_done();
        for (uint8_t f = 1; f < delay_frames; f++) wait_vbl_done();
    }
}
void fade_from_black(uint8_t delay_frames) BANKED {
    commit();
    for (uint8_t s = 1; s <= 4u; s++) {
        fade_lv = s; cram_dirty = 1;
        wait_vbl_done();
        for (uint8_t f = 1; f < delay_frames; f++) wait_vbl_done();
    }
}

uint8_t joypad(void) {
    uint8_t v = (uint8_t)~JOY1 & 0x3Fu;
    if (!(GGIO & 0x80u)) v |= sh_start;
    return v;
}

uint8_t sh_random(void) __naked {
    __asm
        ld      a, r
        ret
    __endasm;
}

// The menus begin: the VDP's registers, the sound of the menus stays as it is
void shim_init(void) {
    static const uint8_t regs[] = { 0x06, 0x80, 0xE0, 0x81, 0xFF, 0x82, 0xFF, 0x85, 0xFF, 0x86, 0x00, 0x87, 0x00, 0x88, 0x00, 0x89, 0xFF, 0x8A };
    for (uint8_t i = 0; i < sizeof(regs); i++) VCTRL = regs[i];
    memset(oam_y, 0, sizeof(oam_y));
    memset(oam_g, NONE, sizeof(oam_g));
    SCX_REG = SCY_REG = VBK_REG = 0;
    WY_REG = 144;
    sh_split = sh_win_on = sh_spr_on = split_wait = 0;
    win_row = ROWS;
    fade_hold = 1;
    fade_lv = 0;
    va = 0xC000u; vp = (uint8_t *)0xDA00; vn = 64;
    memset(vp, 0, 64);
    v_write();
    slots_clear();
    memset(spr_t, NONE, sizeof(spr_t));
}

// ---- small things of the GBC's bank 0 and shared files
#include "music.h"
#include "sample_player.h"
#include "settings.h"
#include "save_manager.h"

void setup_menu_font(void) BANKED { set_bkg_data(0xD0, 39, FontPusab); }
void fur_copy_banked(void *dst, const void *src, uint16_t n, uint8_t bank) {
    uint8_t s = SLOT1;
    SLOT1 = bank;
    memcpy(dst, src, n);
    SLOT1 = s;
}
volatile uint8_t level_banner_scx;
void level_select_vbl_isr(void) {}
void reset(void) __naked { __asm__("di\n\tjp 0"); }
palette_color_t famidash_bg_palettes[1];     // (famidash_bg.h's inline functions, not used here)
uint8_t famidash_bkg_palettes_dirty;
const uint8_t level_complete_sfx_data[1];
void famidash_set_bg_accent(palette_color_t a, palette_color_t b) BANKED { (void)a; (void)b; }

// ---- music (play.c's interrupt plays it): the menus only say when with music_ready
extern const uint8_t *mus_p;
extern uint8_t mus_bank, mus_on;
extern const uint8_t *mus_loop;
extern uint8_t mus_loop_bank;
extern volatile uint16_t mus_frame;
uint8_t music_ready;
static uint8_t mus_set;             // a song waits for music_ready

static void psg_quiet(void) { PSG_ = 0x9F; PSG_ = 0xBF; PSG_ = 0xDF; PSG_ = 0xFF; }
void music_play_fur(uint8_t id) BANKED {
    const GgSong *s = &gg_songs[id];
    mus_on = 0;
    psg_quiet();
    mus_bank = s->bank; mus_p = s->p;
    mus_loop_bank = s->loop_bank; mus_loop = s->loop;
    mus_frame = 0;
    mus_set = 1;
}
void music_play_menu(void) BANKED { music_play_fur(FUR_MENULOOP); }
void mus_menu_sync(void) {
    if (mus_on) {
        if (!music_ready) { mus_on = 0; mus_set = 0; psg_quiet(); }
    } else if (music_ready && mus_set) { mus_set = 0; mus_on = 1; }
    else if (!mus_set) music_ready = 0;         // (a song that plays once is over)
}
void sound_init(void) BANKED {}

volatile uint8_t sample_playing, sample_keeps_music;
void play_sample(uint8_t bank, const uint8_t *sample, uint16_t length) { (void)bank; (void)sample; (void)length; }
void play_sample_with_music(uint8_t bank, const uint8_t *sample, uint16_t length) { (void)bank; (void)sample; (void)length; }
uint8_t is_sample_playing(void) { return 0; }
void stop_sample(void) {}
const uint8_t play_sound_data[1], quit_sound_data[1];

// ---- the screens, one after the other, until a level is picked
uint8_t selected, redraw;
static uint8_t state;
uint8_t sh_next;                    // (tests: the state after the next one)

void menu_boot(void) {
    shim_init();
    init_save_system();
    state = STATE_INTRO;
}
uint8_t menu_run(void) {
    shim_init();
    for (;;) {
        sh_start = J_START;
        if (sh_next) { state = sh_next; sh_next = 0; }
        switch (state) {
        case STATE_INTRO: state = update_intro_state(); break;
        case STATE_LEVEL_SELECT: sh_start = J_SELECT; state = update_level_select_state(); break;
        case STATE_ICON_SELECT: sh_start = J_SELECT; state = update_icon_select_state(); break;
        case STATE_SETTINGS: state = update_settings_state(); break;
        case STATE_MUSIC_TEST: state = update_music_test_state(); break;
        case STATE_PLAY_LEVEL:
            state = (selected < NUM_MAIN_LEVELS) ? STATE_NEW_MENU_SELECT : STATE_LEVEL_SELECT;
            return selected;
        default: sh_start = J_SELECT; state = update_new_menu_select_state(); break;
        }
    }
}
