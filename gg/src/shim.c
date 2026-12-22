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
#include "gg_title.h"
#include "../gen/looks.h"
#include "settings.h"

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
#define SPR_SLOTS 32u        // (28 on the title and the credits: the last 4 are the running icon)
#define RUN_TILE  28u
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
// (the levels keep their practice mode and more in it: gg/include/play.h)
uint8_t level_ram[WROWS * COLS * 4u + ROWS * COLS];
#define wcell(k) (level_ram + ((k) ? WROWS * COLS : 0))
#define wwords(y) (level_ram + WROWS * COLS * 2u + (uint16_t)(y) * (COLS * 2u))     // the window's rows as name table words
#define ccell (level_ram + WROWS * COLS * 4u)          // commit: each cell's slot
static uint8_t win_row_new[WROWS];
static uint8_t slot_max;                    // slots for cells (the title's buttons have the others)
static uint8_t fixd[64];                    // colours with a place that never changes
static uint8_t dim_mask;                    // palettes shown at half (fade_dim_palettes)
static uint8_t out_t, out_a;                // columns 20..31: one cell for all of them
static uint16_t slot_n;
static uint8_t spr_t[SPR_SLOTS], spr_a[SPR_SLOTS];
static uint8_t oam[5][40];
#define oam_y oam[0]
#define oam_x oam[1]
#define oam_t oam[2]
#define oam_a oam[3]
#define oam_g oam[4]
static uint8_t oam_new, oam_look, sat_n;    // changed since the last sprite table; some tile not looked up yet
static uint8_t sy[45], sxt[90];             // the VDP's: y, then x and tile
uint16_t col[64];                    // the palettes: background, sprites (Game Gear colours)
uint8_t place[64];                   // where they are in cram: 0..31
static uint16_t cram[32];
static uint8_t taken[32];
static uint8_t half[16];                    // palette: 0 or 16
static uint8_t pal_new;                     // palettes changed since the last frame: 1: those in chg, 2: all
static uint8_t chg[16], cnt[32], cnt_ok;    // colours at each place
static uint8_t row_new[ROWS];               // changed rows: 1, 2: their name table words wait for the blank
uint8_t fade_lv; static uint8_t cram_dirty, win_row, win_dirty;

// ---- the VDP's memory, a byte every 29 cycles or more (the picture is on). No interrupt in between: the split
// view's writes a register, and that would move the address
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
        ei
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
        ld      hl, (_vp)
        ld      a, (_vn)
        ld      b, a
        cp      a, #16
        jr      z, 2$
    1$: ld      a, (hl)
        out     (0xBE), a
        inc     hl
        nop
        djnz    1$
        ei
        ret
    2$: ld      c, #0xBE
        .rept 16
        outi
        nop
        nop
        nop
        .endm
        ei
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
static const uint8_t *px;                   // the tile's 16 bytes: px2, or right where they come from
static void v_convert(void) __naked {
    __asm
        ld      hl, (_va)
        ld      a, l
        di
        out     (0xBF), a
        ld      a, h
        or      a, #0x40
        out     (0xBF), a
        ld      hl, #1$
        push    hl
        ld      hl, (_code)
        push    hl
        ld      hl, (_px)
        ld      e, #8
        ret                             ; (the code's own ret comes back)
    1$: ei
        ret
    __endasm;
}
static void v_tile(void) __naked {      // the 16 bytes at va into px2
    __asm
        ld      hl, (_va)
        ld      a, l
        di
        out     (0xBF), a
        ld      a, h
        out     (0xBF), a
        ld      hl, #_px2
        ld      c, #0xBE
        nop
        nop
        .rept 16
        nop
        nop
        nop
        ini
        .endm
        ei
        ret
    __endasm;
}

static void hscroll(uint8_t x) {
    __asm__("di");
    VCTRL = x;
    VCTRL = 0x88;
    __asm__("ei");
}

// The level select's split view (sh_lcd): the banner's scroll counts for the lines between the corner buttons and
// the ground only. The chip's line interrupt comes at lines 46, 93 and 140; a running transfer holds it up for
// 5 lines at most, and there are more than that without a picture at both places
extern volatile uint8_t z_line, z_ev, z_low, zs_sky, zs_low;     // z_line: the first line, 0: no zones
extern volatile uint8_t split_x;            // (play.c: split_isr, in the bank that is always there)
void sh_lcd(uint8_t on) {                // 0: off, 1: the split view, others: zones from that line on
    disable_interrupts();
    sh_split = on == 1u; split_x = 0;
    z_line = (on > 1u) ? on : 0;
    if (on) {
        __asm
            ld      hl, #_split_isr
            call    _add_LCD                ; (the library's)
        __endasm;
    }
    VCTRL = z_line ? (uint8_t)(on - 1u) : on ? 46u : 0xFFu; VCTRL = 0x8A;
    VCTRL = on ? 0x16u : 0x06u; VCTRL = 0x80;
    enable_interrupts();
}

// The title and the credits (sh_zone: lines that stand still): the sky below them, the ground from line 120
// on and the help box each have their own scroll. A write must come in the line before; the VDP's registers
// cannot be written from an interrupt (it would break into a running transfer), so the lines are waited for:
// whatever takes longer than ZLEAD lines calls this in between.
#define ZLEAD 16u
static uint8_t z_lead = ZLEAD;
static uint8_t sh_zone, zs_ground;
uint8_t sh_late;                            // (tests: lines missed)
static void split_poll(void) {
    uint8_t v = VCOUNTER_;
    if (sh_zone) {
        if (z_ev == 1u) {
            uint8_t l = (uint8_t)(sh_zone + 23u);
            if (v >= 168u || (uint8_t)(v + z_lead) < l) return;
            if (v > l) sh_late++;
            while (VCOUNTER_ < l) ;
            hscroll(zs_sky);
            z_ev = 2;
        } else if (z_ev == 2u) {
            if (v < 168u) {
                if ((uint8_t)(v + z_lead) < z_low) return;
                if (v > z_low) sh_late++;
                while (VCOUNTER_ < z_low) ;
                hscroll(zs_low);
            } else sh_late++;
            z_ev = 0;
        } else if (v >= 168u || v < 32u) {
            hscroll(0);
            z_ev = 1;
        }
        return;
    }
}

static uint8_t bb_on;
static void win_words(uint8_t y);
static void zone_low(void);
static void zone_colours(void);
static void bb_first(void);
static void row_words(const uint8_t *c, uint8_t *w);
static void cells_slots(const uint8_t *c, uint8_t *w);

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
    *w++ = 0x46; *w++ = 0x23; *w++ = 0x4E; *w++ = 0x23;     // ld b,(hl)  inc hl  ld c,(hl)  inc hl
    for (uint8_t k = 0; k < 4u; k++) {
        const uint8_t *o = op[(uint8_t)((v0 & 1u) | ((v1 & 1u) << 1) | ((v2 & 1u) << 2) | ((v3 & 1u) << 3))];
        *w++ = o[0]; *w++ = o[1]; *w++ = o[2];  // (0: nop. The picture is on: 26 cycles from byte to byte)
        *w++ = 0;
        *w++ = 0xD3; *w++ = 0xBE;               // out (0xBE), a
        v0 >>= 1; v1 >>= 1; v2 >>= 1; v3 >>= 1;
    }
    *w++ = 0x1D; *w++ = 0x20; *w++ = 0xE1;  // dec e  jr nz, the start
    *w = 0xC9;
}

static void px_load(uint16_t from) {
    va = from;
    v_tile();
    px = px2;
}

// ---- the colours' places (cram: a free one is 0xFFFF)
static void pal_store(uint8_t i, uint8_t n, const palette_color_t *data);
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
static uint16_t colour(uint8_t i) {
    return ((dim_mask >> (uint8_t)((i & 31u) >> 2)) & 1u || (dim_mask && i >= 32u)) ? (col[i] >> 1) & 0x777u : col[i];
}
// The second half is full: the places of sprite palettes that no sprite has now are free again
static void oam_check(void);
static void colours_free(uint8_t keep) {
    uint8_t used = 0, gone = 0;
    for (uint8_t k = 0; k < 40u; k++) if (oam_y[k]) used |= (uint8_t)(1u << (oam_a[k] & 7u));
    if (keep >= 8u) used |= (uint8_t)(1u << (keep - 8u));
    for (uint8_t p = 0; p < 8u; p++) {
        if ((used >> p) & 1u || fixd[(uint8_t)(33u + (p << 2))]) continue;
        for (uint8_t k = 0; k < 4u; k++) place[(uint8_t)(32u + (p << 2) + k)] = NONE;
        code_ok[(uint8_t)(8u + p)] = 0;
        used |= (uint8_t)(1u << p);
        gone |= (uint8_t)(1u << p);
    }
    if (gone) {
        cnt_ok = 0;
        for (uint8_t s = 0; s < SPR_SLOTS; s++) if ((gone >> (spr_a[s] & 7u)) & 1u) spr_t[s] = NONE;
        oam_check();
    }
    for (uint8_t k = 17; k < 32u; k++) taken[k] = 0;
    for (uint8_t k = 0; k < 64u; k++) if (place[k] != NONE) taken[place[k]] = 1;
    for (uint8_t k = 17; k < 32u; k++) if (!taken[k]) cram[k] = 0xFFFF;
}
static uint8_t colour_place(uint8_t i) {        // for palette colour i, in its palette's half
    uint8_t h = (i >= 32u) ? 16u : half[i >> 2], best = NONE;
    uint16_t c = colour(i), dist = 0xFFFF;
    uint8_t from = (i >= 32u) ? 17u : h;        // (the first of the second half: see-through in sprites)
    fc_h = h; fc_c = c;
    best = find_colour();
    if (best != NONE && best >= from) return best;
    best = NONE;
    for (uint8_t again = 0; ; again++) {
        for (uint8_t k = (uint8_t)(h + 15u); ; k--) {
            if (!taken[k]) { best = k; break; }
            if (k == from) break;
        }
        if (best != NONE || again || !h) break;
        colours_free(i >> 2);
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
        ld      hl, (_px)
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

static void palettes_sync(void);
static void pal_need(uint8_t pal, uint8_t m) {
    if (pal_new && !fade_hold) palettes_sync();
    uint8_t i = (uint8_t)(pal << 2);
    if (pal >= 8u) m &= 0x0Eu;
    for (; m; m >>= 1, i++) if ((m & 1u) && place[i] == NONE) { place[i] = colour_place(i); cnt[place[i]]++; code_ok[pal] = 0; }
}

// ---- background tiles
static void slot_draw_px(uint8_t s);
static void slot_draw(uint8_t s) {
    split_poll();
    px_load(V_BG2 + ((uint16_t)slot_t[s] << 4));
    slot_draw_px(s);
}
static void slot_draw_px(uint8_t s) {       // (its tile at px)
    uint8_t pal = slot_a[s] & 7u;
    const uint8_t *q = place + (uint8_t)(pal << 2);
    if (!fade_hold && (q[0] == NONE || q[1] == NONE || q[2] == NONE || q[3] == NONE)) pal_need(pal, px_colours());
    if (code_ok[pal]) code = CODE(pal);
    else code_make(pal);
    va = (uint16_t)s << 5;
    v_convert();
}

static void slots_clear(void) {
    slot_n = 0;
    memset(slot_first, NONE, 256);
}

// (255 as a link: none. So slot 255 is not used)
static uint8_t slot_look(uint8_t t, uint8_t a) __naked {    // tile t in palette a & 7: its slot, or 255
    (void)t; (void)a;
    __asm
        ld      c, a
        ld      a, l
        and     a, #7
        ld      e, a
        ld      h, #0xDA                ; slot_first
        ld      l, c
    1$: ld      a, (hl)
        cp      a, #255
        ret     z
        ld      c, a
        ld      hl, #(_pair_tab + 256)  ; slot_a
        add     a, l
        ld      l, a
        adc     a, h
        sub     a, l
        ld      h, a
        ld      a, (hl)
        cp      a, e
        ld      a, c
        ret     z
        ld      hl, #_act               ; slot_next
        add     a, l
        ld      l, a
        adc     a, h
        sub     a, l
        ld      h, a
        jr      1$
    __endasm;
}
static uint8_t slot_find(uint8_t t, uint8_t a, uint8_t draw) {
    uint8_t s = slot_look(t, a);
    if (s != NONE) return s;
    a &= 7u;
    if (slot_n >= slot_max) {
        // full: only what the screen shows stays
        static uint8_t used[32];
        memset(used, 0, sizeof(used));
        for (uint16_t i = 0; i < ROWS * COLS; i++) {
            s = slot_look(cell_t[i], cell_a[i]);
            if (s != NONE) used[s >> 3] |= (uint8_t)(1u << (s & 7u));
            s = ccell[i];                               // (still shown until the next frame)
            if (s != NONE) used[s >> 3] |= (uint8_t)(1u << (s & 7u));
        }
        for (s = 0; s != slot_max; s++) if (!(used[s >> 3] & (uint8_t)(1u << (s & 7u)))) break;
        if (s == slot_max) return 0;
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
        if ((uint8_t)(y - win_row) < WROWS) map_put(x, y, wcell(0)[i], wcell(1)[i]);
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
    if (fade_hold) return;
    if (!sh_zone) row_new[y] = 1;
    else if (y < win_row) cell_show(x, y);
}

void set_bkg_tile_xy(uint8_t x, uint8_t y, uint8_t tile) { cell_set(x & 31u, y & 31u, tile); }
uint8_t get_bkg_tile_xy(uint8_t x, uint8_t y) { return ((VBK_REG & 1u) ? cell_a : cell_t)[(uint16_t)y * COLS + x]; }

void set_bkg_tiles(uint8_t x, uint8_t y, uint8_t w, uint8_t h, const uint8_t *tiles) {
    if ((fade_hold || !sh_zone) && (uint8_t)(x + w) <= COLS && (uint8_t)(y + h) <= ROWS) {
        uint8_t *p = ((VBK_REG & 1u) ? cell_a : cell_t) + ((uint16_t)y * COLS + x);
        for (; h; h--) { memcpy(p, tiles, w); p += COLS; tiles += w; row_new[y++] = 1; }
        return;
    }
    for (uint8_t r = 0; r < h; r++, split_poll()) for (uint8_t c = 0; c < w; c++) cell_set((uint8_t)(x + c) & 31u, (uint8_t)(y + r) & 31u, *tiles++);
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
    if ((fade_hold || !sh_zone) && (uint8_t)(x + w) <= COLS && (uint8_t)(y + h) <= ROWS) {
        uint8_t *p = ((VBK_REG & 1u) ? cell_a : cell_t) + ((uint16_t)y * COLS + x);
        for (; h; h--) { memset(p, tile, w); p += COLS; row_new[y++] = 1; }
        return;
    }
    for (uint8_t r = 0; r < h; r++, split_poll()) for (uint8_t c = 0; c < w; c++) cell_set((uint8_t)(x + c) & 31u, (uint8_t)(y + r) & 31u, tile);
}

void set_win_tile_xy(uint8_t x, uint8_t y, uint8_t tile) {
    if (x >= COLS || y >= WROWS) return;
    wcell(VBK_REG & 1u)[(uint16_t)y * COLS + x] = tile;
    win_dirty = win_row_new[y] = 1;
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
        if (!fade_hold) for (uint8_t s = slot_first[first]; s != NONE; s = slot_next[s]) { split_poll(); px = data; slot_draw_px(s); }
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
static void flip_h(void) __naked {
    __asm
        ld      hl, #_px2
        ld      d, #16
    1$: ld      c, (hl)
        ld      b, #4
    2$: rr      c
        rla
        rr      c
        rla
        djnz    2$
        ld      (hl), a
        inc     hl
        dec     d
        jr      nz, 1$
        ret
    __endasm;
}
static void flip_v(void) __naked {
    __asm
        ld      hl, #_px2
        ld      de, #(_px2 + 14)
        ld      b, #4
    1$: ld      c, (hl)
        ld      a, (de)
        ld      (hl), a
        ld      a, c
        ld      (de), a
        inc     hl
        inc     de
        ld      c, (hl)
        ld      a, (de)
        ld      (hl), a
        ld      a, c
        ld      (de), a
        inc     hl
        dec     de
        dec     de
        dec     de
        djnz    1$
        ret
    __endasm;
}
static void spr_draw(uint8_t s) {
    uint8_t a = spr_a[s];
    split_poll();
    px_load(V_SPR2 + ((uint16_t)spr_t[s] << 4));
    if (a & S_FLIPX) flip_h();
    if (a & S_FLIPY) flip_v();
    uint8_t pal = (uint8_t)(8u + (a & 7u));
    const uint8_t *q = place + (uint8_t)(pal << 2);
    if (pal_new || q[1] == NONE || q[2] == NONE || q[3] == NONE) pal_need(pal, px_colours());
    code_make(pal);
    va = V_SPR + ((uint16_t)s << 5);
    v_convert();
}

static uint8_t sf_t, sf_a, sf_n;
static uint8_t spr_look(void) __naked {         // the slot with it, or 255 (and sf_n: the first free one, if any)
    __asm
        ld      a, (_sf_n)
        ld      b, a
        ld      a, (_sf_t)
        ld      c, a
        ld      de, #255                ; e: the free one
        ld      hl, #_spr_t
    1$: ld      a, (hl)
        cp      a, c
        jr      z, 4$
        inc     a
        jr      z, 6$
    3$: inc     hl
        inc     d
        djnz    1$
        ld      a, e
        ld      (_sf_n), a
        ld      a, #255
        ret
    4$: push    hl
        ld      a, d
        ld      hl, #_spr_a
        add     a, l
        ld      l, a
        adc     a, h
        sub     a, l
        ld      h, a
        ld      a, (_sf_a)
        cp      a, (hl)
        pop     hl
        jr      nz, 3$
        ld      a, d
        ret
    6$: ld      a, e
        inc     a
        jr      nz, 3$
        ld      e, d
        jr      3$
    __endasm;
}
static uint8_t spr_find(uint8_t t, uint8_t a) {
    a &= 0x67u;
    uint8_t s, f = NONE;
    uint8_t mx = sh_zone ? RUN_TILE : SPR_SLOTS;
    sf_t = t; sf_a = a; sf_n = mx;
    s = spr_look();
    if (s != NONE) return s;
    if (sf_n < mx) f = sf_n;
    if (f == NONE) {            // full: one no sprite uses
        for (f = 0; f < mx; f++) {
            uint8_t k = 0;
            for (; k < 40u; k++) if (oam_g[k] == f && oam_y[k]) break;
            if (k == 40u) break;
        }
        if (f == mx) return 0;
        for (uint8_t k = 0; k < 40u; k++) if (oam_g[k] == f) { oam_g[k] = NONE; oam_new = oam_look = 1; }
    }
    spr_t[f] = t; spr_a[f] = a;
    spr_draw(f);
    return f;
}

static void oam_check(void) {           // sprites whose slot is gone: looked up again
    const uint8_t *g = oam_g;
    for (uint8_t i = 40; i; i--, g++) if (*g != NONE && spr_t[*g] == NONE) { *(uint8_t *)g = NONE; oam_new = oam_look = 1; }
}
void set_sprite_data(uint8_t first, uint8_t n, const uint8_t *data) {
    uint8_t k = n, t = first;
    do {
        va = V_SPR2 + ((uint16_t)t << 4); vp = (uint8_t *)data; vn = 16;
        v_write();
        data += 16;
        t++;
    } while (--k);
    if (fade_hold) return;
    // (drawn at the next frame, if a sprite still has them then)
    for (uint8_t s = 0; s < SPR_SLOTS; s++) if ((uint8_t)(spr_t[s] - first) < n) spr_t[s] = NONE;
    oam_check();
}
void set_sprite_tile(uint8_t n, uint8_t tile) { if (oam_t[n] != tile) { oam_t[n] = tile; oam_g[n] = NONE; oam_new = oam_look = 1; } }
void set_sprite_prop(uint8_t n, uint8_t prop) { if (oam_a[n] != prop) { oam_a[n] = prop; oam_g[n] = NONE; oam_new = oam_look = 1; } }
void move_sprite(uint8_t n, uint8_t x, uint8_t y) {
    if (oam_x[n] == x && oam_y[n] == y) return;
    if (!oam_y[n]) oam_look = 1;
    oam_x[n] = x; oam_y[n] = y; oam_new = 1;
}

// ---- palettes
// Colours that shared a place and no longer are the same get their own
static uint8_t seen[32], pal_any;
static const uint16_t *pp_c;
static uint8_t *pp_p;
static void pal_pass(void) __naked {    // each place its colour; a second one that differs: place 0xFE, pal_any 1
    __asm
        ld      hl, (_pp_p)
        ld      de, (_pp_c)
        ld      b, #32
    1$: ld      a, (hl)
        cp      a, #32
        jr      nc, 8$
        push    hl
        ld      c, a
        add     a, a
        ld      hl, #_cram
        add     a, l
        ld      l, a
        adc     a, h
        sub     a, l
        ld      h, a
        push    hl
        ld      hl, #_seen
        ld      a, c
        add     a, l
        ld      l, a
        adc     a, h
        sub     a, l
        ld      h, a
        ld      a, (hl)
        ld      (hl), #1
        pop     hl
        or      a, a
        jr      nz, 4$
        ld      a, (de)
        inc     de
        cp      a, (hl)
        jr      z, 3$
        ld      (hl), a
        ld      a, #1
        ld      (_cram_dirty), a
    3$: inc     hl
        ld      a, (de)
        cp      a, (hl)
        jr      z, 5$
        ld      (hl), a
        ld      a, #1
        ld      (_cram_dirty), a
        jr      5$
    4$: ld      a, (de)
        inc     de
        cp      a, (hl)
        jr      nz, 6$
        inc     hl
        ld      a, (de)
        cp      a, (hl)
        jr      z, 5$
    6$: pop     hl
        ld      (hl), #0xFE
        ld      a, #1
        ld      (_pal_any), a
        jr      7$
    5$: pop     hl
    7$: inc     hl
        inc     de
        djnz    1$
        ret
    8$: inc     hl
        inc     de
        inc     de
        djnz    1$
        ret
    __endasm;
}
static uint8_t run_px[128], run_new;
// Only the palettes that changed, if no colour of another one has their places. 0: all have to be looked at
static uint8_t palettes_few(void) {
    memset(seen, 0, sizeof(seen));
    for (uint8_t p = 0; p < 16u; p++) {
        if (!chg[p]) continue;
        uint8_t i = (uint8_t)(p << 2);
        const uint8_t *q = place + i;
        const uint16_t *v = col + i;
        for (uint8_t k = 4; k; k--, q++, v++, i++) {
            uint8_t s = *q;
            if (s == NONE) continue;
            uint16_t c = dim_mask ? colour(i) : *v;
            uint16_t *d = &cram[s];
            if (*d != c) {
                if (seen[s]) return 0;
                *d = c; cram_dirty = 1;
                seen[s] = 0x80;             // (this place's colour is another now)
            }
            seen[s]++;
        }
    }
    const uint8_t *a = seen, *b = cnt;
    for (uint8_t k = 32; k; k--, a++, b++) if ((*a & 0x80u) && (*a & 0x7Fu) != *b) return 0;
    return 1;
}
static void palettes_sync(void) {
    uint8_t redo[16], few = pal_new == 1u && cnt_ok;
    pal_new = 0;
    if (few) {                                      // (more than 3: the pass over all is faster)
        uint8_t n = 0;
        for (uint8_t p = 0; p < 16u; p++) n += chg[p];
        few = n <= 3u;
    }
    if (few) {
        split_poll();
        few = palettes_few();
        split_poll();
    }
    memset(chg, 0, sizeof(chg));
    if (few) return;
    pp_c = col;
    if (dim_mask) {             // (the title's help box: the running icon is gone, its picture's memory is free)
        const uint16_t *a = col;
        uint16_t *b = (uint16_t *)run_px;
        uint8_t m = dim_mask;
        run_new = 0;
        pp_c = b;
        for (uint8_t p = 0; p < 16u; p++, m >>= 1) {
            if (p == 8u) { m = 0xFF; split_poll(); }
            for (uint8_t k = 4; k; k--) { uint16_t c = *a++; *b++ = (m & 1u) ? (c >> 1) & 0x777u : c; }
        }
    }
    memset(seen, 0, sizeof(seen));
    if (sh_zone) {
        for (uint8_t i = 4; i < 48u; i++) {     // those that cannot move first
            uint8_t p = fixd[i];
            if (!p) continue;
            p--;
            seen[p] = 1;
            uint16_t c = pp_c[i];
            if (cram[p] != c) { cram[p] = c; cram_dirty = 1; }
        }
    }
    pal_any = 0;
    pp_p = place;
    for (uint8_t h = 2; h; h--) {
        z_lead = 40; split_poll(); split_poll(); z_lead = ZLEAD;
        pal_pass();
        pp_p += 32; pp_c += 32;
    }
    split_poll();
    if (!cnt_ok) {
        memset(cnt, 0, sizeof(cnt));
        for (uint8_t i = 0; i < 64u; i++) if (place[i] < 32u) cnt[place[i]]++;
        cnt_ok = 1;
    }
    if (!pal_any) return;
    uint8_t any = 0;
    memset(redo, 0, sizeof(redo));
    for (uint8_t i = 0; i < 64u; i++) if (place[i] == 0xFEu) {
        if (fixd[i]) { place[i] = fixd[i] - 1u; continue; }
        place[i] = NONE; code_ok[i >> 2] = 0; redo[i >> 2] = 1; any = 1; cnt_ok = 0;
    }
    if (!any) return;
    for (uint8_t k = 0; k < 32u; k++) if (!seen[k]) { taken[k] = 0; cram[k] = 0xFFFF; }
    for (uint8_t p = 0; p < 16u; p++) {
        if (!redo[p]) continue;
        if (p < 8u) { for (uint8_t s = 0; s < (uint8_t)slot_n; s++) if (slot_a[s] == p) slot_draw(s); }
        else {          // (drawn again when a sprite needs them)
            for (uint8_t s = 0; s < SPR_SLOTS; s++) if ((spr_a[s] & 7u) == (uint8_t)(p - 8u)) spr_t[s] = NONE;
            for (uint8_t k = 0; k < 40u; k++) if ((oam_a[k] & 7u) == (uint8_t)(p - 8u)) { oam_g[k] = NONE; oam_new = oam_look = 1; }
        }
    }
}

static uint8_t *ps_q, ps_n;
static const uint8_t *ps_p;
static void pal_copy(void) __naked {    // ps_n colours, 5 bits -> 4 (as gg/tools/convert.py); pal_any: some changed
    __asm
        xor     a, a
        ld      (_pal_any), a
        ld      hl, (_ps_q)
        ld      de, (_ps_p)
        ld      a, (_ps_n)
        ld      b, a
    1$: push    bc
        ld      a, (de)
        inc     de
        ld      c, a
        ld      a, (de)
        inc     de
        ld      b, a                    ; bc: 0bbbbbgg gggrrrrr
        ld      a, c
        srl     b
        rr      c
        srl     b
        rr      c
        rrca
        and     a, #0x0F
        push    de
        ld      e, a
        ld      a, c
        and     a, #0xF0
        or      a, e
        pop     de
        cp      a, (hl)
        jr      z, 2$
        ld      (hl), a
        ld      a, #1
        ld      (_pal_any), a
    2$: inc     hl
        ld      a, b
        rrca
        and     a, #0x0F
        cp      a, (hl)
        jr      z, 3$
        ld      (hl), a
        ld      a, #1
        ld      (_pal_any), a
    3$: inc     hl
        pop     bc
        djnz    1$
        ret
    __endasm;
}
palette_color_t shadow_bkg_palettes[32];      // (only the sky, 0, is kept)
static void pal_store(uint8_t i, uint8_t n, const palette_color_t *data) {
    if (!i) shadow_bkg_palettes[0] = data[0];
    ps_q = (uint8_t *)(col + i); ps_p = (const uint8_t *)data; ps_n = 4;
    if (n > 3u) {
        ps_n = (uint8_t)(n << 2);
        pal_copy();
        if (pal_any) pal_new = 2;
        return;
    }
    for (i >>= 2; n; n--, i++) {
        pal_copy();
        if (pal_any) { chg[i] = 1; pal_new |= 1u; }     // (they show with the next frame: palettes_sync)
        ps_q += 8; ps_p += 8;
    }
}
void fade_set_bkg_palette(uint8_t first, uint8_t count, const palette_color_t *data) BANKED { pal_store((uint8_t)(first << 2), count, data); }
void fade_set_sprite_palette(uint8_t first, uint8_t count, const palette_color_t *data) BANKED { pal_store((uint8_t)(32u + (first << 2)), count, data); }
void fade_set_dmg_palettes(uint8_t bgp, uint8_t obp0, uint8_t obp1) BANKED { (void)bgp; (void)obp0; (void)obp1; }
void fade_set_black(void) BANKED { fade_lv = 0; cram_dirty = 1; }
void fade_capture_current(void) BANKED {}
void fade_dim_palettes(uint8_t bkg_mask) BANKED { if (dim_mask != bkg_mask) { dim_mask = bkg_mask; pal_new = 2; } }

// ---- a frame
// To the lines under the picture. The title: or right on, if they have come and gone already
static void blank_wait(void) {
    uint8_t v;
    for (;;) {
        v = VCOUNTER_;
        if (sh_zone) { if (v >= 168u || v < 64u) return; }
        else if (v >= 168u && v < 192u) return;
    }
}
static const uint8_t *cd_d;
static uint8_t cd_b[64];
static void cram_dim(void) __naked {    // cram through the 16 bytes at cd_d into cd_b
    __asm
        ld      hl, #_cram
        ld      de, #_cd_b
        ld      b, #64
    1$: push    bc
        ld      a, (hl)
        inc     hl
        push    hl
        ld      c, a
        and     a, #0x0F
        ld      hl, (_cd_d)
        ld      b, #0
        push    hl
        add     a, l
        ld      l, a
        adc     a, h
        sub     a, l
        ld      h, a
        ld      b, (hl)
        pop     hl
        ld      a, c
        rrca
        rrca
        rrca
        rrca
        and     a, #0x0F
        add     a, l
        ld      l, a
        adc     a, h
        sub     a, l
        ld      h, a
        ld      a, (hl)
        rlca
        rlca
        rlca
        rlca
        or      a, b
        ld      (de), a
        inc     de
        pop     hl
        pop     bc
        djnz    1$
        ret
    __endasm;
}
static void cram_send(uint8_t early) {
    static const uint8_t dim[64] = {    // quarters
        0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,  0,0,0,0,1,1,1,1,2,2,2,2,3,3,3,3,
        0,0,1,1,2,2,3,3,4,4,5,5,6,6,7,7,  0,0,1,2,3,3,4,5,6,6,7,8,9,9,10,11 };
    if (cram_dirty == 1u && fade_lv != 4u) {
        cd_d = dim + (uint8_t)(fade_lv << 4);
        cram_dim();
    }
    if (early) { cram_dirty = 2; return; }          // (made before the wait for the blank)
    vp = (fade_lv != 4u) ? cd_b : (uint8_t *)cram;
    cram_dirty = 0;
    blank_wait();
    va = 0xC000u; vn = 64;
    v_write();
}


// ---- the title and the credits
extern const uint8_t gg_title_bank;
uint8_t sh_sky, sh_run_y, bg_cube_pending;
uint8_t mj_out[128];
uint8_t bb_buf, bb_n, bb_p, bb_shown;     // the big buttons: tiles of position bb_p sent so far
static uint8_t run_x;
#define BB_TILES 49u
#define BB_SLOT  157u

void sh_zone_start(uint8_t top, uint8_t buttons) {
    sh_zone = top;
    bb_on = buttons;
    sh_sky = zs_sky = zs_ground = zs_low = 0;
    z_ev = 0; z_low = 143;
    sh_lcd((uint8_t)(top + 23u));           // (the interrupt sees to the lines a long frame would miss)
    sh_run_y = 0;
    slot_max = buttons ? BB_SLOT : NONE;
}
void sh_zone_stop(void) {
    if (!sh_zone) return;
    sh_lcd(0);
    sh_zone = bb_on = sh_run_y = 0;
    slot_max = NONE;
    hscroll(0);
}
void sh_poll(void) { split_poll(); }
void sh_ground(uint8_t x) {
    zs_ground = x;
    if (win_row == ROWS) zs_low = x;
    split_poll();
}
static void zone_low(void) {            // the help box stands still, above the ground's line
    z_low = (win_row < 15u) ? (uint8_t)((win_row << 3) + 23u) : 143u;
    zs_low = (win_row < ROWS) ? 0 : zs_ground;
}
// The colours whose places the ready-made pictures know: the sky's and the buttons', the running icon's
static void zone_colours(void) {
    static const uint8_t fix[] = { 12, 0, 13, 1, 14, 2, 15, 3, 45, 17, 46, 18, 47, 19,
                                   4, 0, 16, 12, 17, 9, 18, 10, 19, 11,
                                   8, 4, 9, 5, 10, 6, 11, 7, 20, 4, 21, 5, 22, 6, 23, 8 };
    memset(half, 0, sizeof(half));
    if (!bb_on) half[2] = half[5] = half[6] = half[7] = 16;     // (the credits' texts: no picture shows their colours yet)
    for (uint8_t i = 0; i < (bb_on ? 40u : 24u); i += 2u) {
        uint8_t c = fix[i], p = fix[i + 1u];
        fixd[c] = p + 1u;
        place[c] = p; taken[p] = 1; cram[p] = (i < 8u || (i >= 14u && i < 24u)) ? 0xFFFEu : col[c];     // (the changing ones: no others may share them)
    }
}

// The sky's colours at a step of the rainbow, from gg/tools/looks.py's table: on the title and the credits
// their places are fixed, so nothing needs to be looked up
#include "rainbow.h"
void apply_rainbow_palette(uint8_t k) BANKED {
    static uint16_t v[9];
    static const uint8_t from[11] = { 1, 1, 2, 3, 3, 0, 6, 7, 8, 0, 0 }, to[11] = { 4, 12, 13, 14, 15, 16, 17, 18, 19, 0, 0 };
    uint8_t s = SLOT1;
    SLOT1 = (uint8_t)(gg_title_bank + 6u);
    memcpy(v, (const uint8_t *)(0x4000u + TITLE_RAINBOW_AT) + (uint16_t)(k & 127u) * 18u, 18);
    SLOT1 = s;
    shadow_bkg_palettes[0] = v[0];
    v[0] = 0xFFF;
    if (setting_bg_shades) { v[2] = v[4]; v[3] = v[5]; }
    col[5] = 0x4FB; col[6] = 0x2A3; col[7] = 0;       // (the logo's own)
    for (uint8_t i = 0; i < 9u; i++) {
        uint8_t c = to[i];
        uint16_t x = v[(c == 15u && setting_bg_stripes) ? 1u : from[i]];
        col[c] = x;
        if (!fade_hold) {
            if (dim_mask) x = colour(c);
            cram[place[c]] = x;
        }
    }
    cram_dirty = 1;
}

// n bytes as fast as the VDP takes them: in the frame's blank part, elsewhere
static void v_open(void) {              // (interrupts are on again after the bytes)
    __asm
        ld      hl, (_va)
        ld      a, l
        di
        out     (0xBF), a
        ld      a, h
        or      a, #0x40
        out     (0xBF), a
    __endasm;
}
static void v_fast(void) __naked {      // 64 bytes from vp on: 16 cycles each
    __asm
        ld      hl, (_vp)
        ld      c, #0xBE
        .rept 64
        outi
        .endm
        ld      (_vp), hl
        ei
        ret
    __endasm;
}
static void v_slow(void) __naked {      // vn bytes from vp on: 30 each
    __asm
        ld      hl, (_vp)
        ld      c, #0xBE
        ld      a, (_vn)
        ld      b, a
    1$: outi
        nop
        jp      nz, 1$
        ld      (_vp), hl
        ei
        ret
    __endasm;
}

// 2 tiles of the buttons at the next position, if there is time before the next line to wait for
static uint8_t bb_ready;
static void bb_plan(void);
static uint8_t bb_send(void) {
    if (bb_ready || (!bb_n && z_ev == 1u && VCOUNTER_ < 168u)) return 0;
    if (bb_n >= BB_TILES) { 
        uint8_t v = VCOUNTER_;                      // (~75 lines: before the picture's end, or before its first line)
        if (!z_line || (z_ev != 1u && v < 112u) || (z_ev == 1u && v >= 192u && v < 215u)) bb_plan();
        return 0;
    }
    uint8_t v = VCOUNTER_;
    if (z_ev == 1u && v < 168u && (uint8_t)(v + 12u) >= (uint8_t)(sh_zone + 23u)) return 0;
    if (z_ev == 2u && (uint8_t)(v + 12u) >= z_low) return 0;
    static uint8_t b;
    static uint16_t a;
    if (!bb_n) {                                    // (looked up with the first ones)
        uint8_t p = bb_p;
        b = (uint8_t)(gg_title_bank + 6u);
        a = 0x4000u + 4u * 1568u;                   // the plain sky's
        if (setting_show_bg_enabled) {
            b = gg_title_bank;
            while (p >= 10u) { p -= 10u; b++; }
            a = 0x4000u;
            while (p) { a += 1568u; p--; }
        }
        v = VCOUNTER_;
    }
    uint8_t s = SLOT1, n = bb_n, e = z_ev;
    vp = (uint8_t *)(a + ((uint16_t)n << 5));
    va = (uint16_t)(uint8_t)(BB_SLOT + (bb_buf ? 0 : BB_TILES) + n) << 5;
    SLOT1 = b;
    for (;;) {                                      // (several in one go: the way here is as long as a piece)
        v_open();
        if (v >= 193u && v < 243u && n < BB_TILES - 4u) {
            v_fast(); v_fast();
            n += 4u; va += 128u;
        } else {
            vn = (n == BB_TILES - 1u) ? 32u : 64u;
            if (v >= 192u && v < 247u && vn == 64u) v_fast(); else v_slow();
            n += 2u; va += 64u;
        }
        if (n >= BB_TILES || z_ev != e) break;
        v = VCOUNTER_;
        if (v < 192u) {
            if (v >= 168u) continue;
            if (z_ev == 1u && (uint8_t)(v + 11u) >= (uint8_t)(sh_zone + 23u)) break;
            if (z_ev == 2u && (uint8_t)(v + 11u) >= z_low) break;
            if (!z_ev) break;
        }
    }
    SLOT1 = s;
    bb_n = n;
    return 1;
}

// The cells of the buffer just filled, for the sky's next position: worked out ahead, as pieces for the VDP
// (address, bytes, the bytes), 0 bytes at the end
static uint8_t bb_ready, bb_sky;        // (the sky's scroll with them)
static uint8_t bb_list[190];
static uint8_t *pl_w;
static const uint8_t *pl_sky;
static uint16_t pl_at;                  // the row's address
static uint8_t pl_k, pl_m, pl_n, pl_s;  // bytes from there to the first cell, cells before the edge, after it, next picture
static void plan_row(void) __naked {
    __asm
        ld      hl, (_pl_w)
        ld      de, (_pl_at)
        ld      a, (_pl_k)
        add     a, e
        ld      (hl), a
        inc     hl
        ld      (hl), d
        inc     hl
        ld      a, (_pl_m)
        ld      b, a
        add     a, a
        ld      (hl), a
        inc     hl
        push    de
        ld      de, (_pl_sky)
        ld      a, (de)
        pop     de
        ld      (hl), a                 ; the sky
        inc     hl
        ld      (hl), #0
        inc     hl
        ld      a, (_pl_s)
        ld      c, a
        dec     b
        jr      z, 2$
    1$: ld      (hl), c
        inc     c
        inc     hl
        ld      (hl), #0
        inc     hl
        djnz    1$
    2$: ld      a, (_pl_n)
        or      a, a
        jr      z, 4$
        ld      b, a
        ld      (hl), e
        inc     hl
        ld      (hl), d
        inc     hl
        add     a, a
        ld      (hl), a
        inc     hl
    3$: ld      (hl), c
        inc     c
        inc     hl
        ld      (hl), #0
        inc     hl
        djnz    3$
    4$: ld      a, c
        ld      (_pl_s), a
        ld      (_pl_w), hl
        ld      hl, #64
        add     hl, de
        ld      (_pl_at), hl
        ld      hl, (_pl_sky)
        ld      de, #20
        add     hl, de
        ld      (_pl_sky), hl
        ret
    __endasm;
}
static void bb_plan(void) {
    static const uint8_t box[3][4] = { { 64, 5, 6, 5 }, { 24, 4, 7, 3 }, { 112, 4, 7, 3 } };
    pl_s = (uint8_t)(BB_SLOT + (bb_buf ? 0 : BB_TILES));
    pl_w = bb_list;
    bb_sky = (uint8_t)(zs_sky - ((uint8_t)(bb_shown - bb_p) & 63u));
    for (uint8_t b = 0; b < 3u; b++) {
        const uint8_t *q = box[b];
        // map column of the leftmost cell - 1: there the sky comes back
        uint8_t c = (uint8_t)((uint8_t)((uint8_t)(q[0] - bb_sky) >> 3) - 1u), n = q[1] + 1u;
        uint8_t k = (uint8_t)((c + 6u) & 31u), m = (uint8_t)(32u - k);      // (columns before the name table's edge)
        pl_sky = ccell + (uint16_t)q[2] * COLS + (c & 7u);
        pl_at = V_MAP + 0x4000u + ((uint16_t)(uint8_t)(q[2] + 3u) << 6);
        if (m > n) m = n;
        pl_k = (uint8_t)(k << 1); pl_m = m; pl_n = n - m;
        for (uint8_t r = q[3]; r; r--) plan_row();
    }
    pl_w[2] = 0;
    bb_ready = 1;
}
static void bb_show(void) __naked {
    __asm
        ld      hl, #_bb_list
        ld      c, #0xBE
    1$: ld      e, (hl)
        inc     hl
        ld      d, (hl)
        inc     hl
        ld      a, (hl)
        inc     hl
        or      a, a
        ret     z
        ld      b, a
        ld      a, e
        di
        out     (0xBF), a
        ld      a, d
        out     (0xBF), a
        nop
        nop
    2$: outi
        nop
        jp      nz, 2$
        ei
        jp      1$
    __endasm;
}
static void bb_flip(void) {
    bb_show();
    zs_sky = bb_sky;
    bb_shown = bb_p;
    bb_buf ^= 1u;
    bb_p = (uint8_t)(sh_sky - 1u) & 63u;    // (where it is due next: a late step catches up)
    bb_n = bb_ready = 0;
}
static void bb_first(void) {
    uint8_t e = z_ev, l = z_line;
    z_line = 0;                             // (the interrupts leave z_ev alone)
    z_ev = 0;
    bb_p = sh_sky; bb_n = 0; bb_buf = 0; bb_shown = 0; zs_sky = 0;
    bb_ready = 0;
    while (bb_send()) ;
    bb_flip();
    z_ev = e;
    z_line = l;
}

static const uint8_t *ct_m;
static uint8_t *ct_q, ct_n;
static void run_and(void) __naked {
    __asm
        ld      hl, (_ct_m)
        ld      de, (_ct_q)
        ld      a, (_ct_n)
        ld      b, a
    1$: push    bc
        ld      a, (hl)
        inc     hl
        ld      b, (hl)
        push    hl
        ex      de, hl
        cpl
        ld      c, a
        inc     a
        jr      z, 2$
        push    hl
        .rept 4
        ld      a, (hl)
        and     a, c
        ld      (hl), a
        inc     hl
        .endm
        pop     hl
    2$: ld      a, b
        cpl
        ld      c, a
        inc     a
        jr      z, 3$
        push    hl
        ld      de, #64
        add     hl, de
        .rept 4
        ld      a, (hl)
        and     a, c
        ld      (hl), a
        inc     hl
        .endm
        pop     hl
    3$: ld      de, #4
        add     hl, de
        ex      de, hl
        pop     hl
        ld      bc, #19
        add     hl, bc
        pop     bc
        djnz    1$
        ret
    __endasm;
}
static void run_cut(uint8_t x, uint8_t y) {     // the pixels behind the big buttons away
    uint8_t r = (y < 52u) ? (uint8_t)(52u - y) : 0, e = (y > 68u) ? (uint8_t)(84u - y) : 16u;
    const uint8_t *m = (const uint8_t *)(0x4000u + TITLE_MASK_AT) + (uint16_t)(x & 7u) * 640u
                       + (uint16_t)(uint8_t)(y + r - 52u) * 20u + (x >> 3);
    ct_m = m; ct_q = run_px + (uint8_t)(r << 2); ct_n = e - r;
    run_and();
}
static uint8_t cp_n;
static uint16_t cp_s;
static void run_copy(void) __naked {
    __asm
        ld      hl, (_cp_s)
        ld      de, #_run_px
        ld      a, (_cp_n)
        ld      c, a
        ld      b, #0
        ldir
        ret
    __endasm;
}
void sh_runner(uint8_t bank, uint16_t at, uint8_t n, int16_t x, uint8_t y, uint8_t cut) {
    if (x > 160 || x < -16) return;
    uint8_t s = SLOT1;
    SLOT1 = bank;
    cp_n = n; cp_s = at;
    run_copy();
    if (n < 128u) memset(run_px + n, 0, (uint8_t)(128u - n));
    if (cut && y > 36u && y < 84u && x >= 0 && x < 144) {
        SLOT1 = (uint8_t)(gg_title_bank + 6u);
        run_cut((uint8_t)x, y);
    }
    SLOT1 = s;
    run_x = (uint8_t)(x + 48);
    sh_run_y = y;
    run_new = 1;
}
void sh_bkg_pal(uint8_t first, uint8_t count, const palette_color_t *data) { pal_store((uint8_t)(first << 2), count, data); }
void sh_oam(uint8_t n, uint8_t y, uint8_t x, uint8_t tile, uint8_t prop) {
    set_sprite_tile(n, tile);
    set_sprite_prop(n, prop);
    move_sprite(n, x, y);
}
void sh_bkg_data(uint8_t bank, uint8_t first, uint8_t n, const uint8_t *data) {
    uint8_t s = SLOT1;
    SLOT1 = bank;
    set_bkg_data(first, n, data);
    SLOT1 = s;
}
void sh_sprite_data(uint8_t bank, uint8_t first, uint8_t n, const uint8_t *data) {
    uint8_t s = SLOT1;
    SLOT1 = bank;
    set_sprite_data(first, n, data);
    SLOT1 = s;
}

// The music room's bars: the volumes the song last wrote, 0..15
extern const uint8_t *volatile mus_q;
extern volatile uint8_t mus_n;
extern uint8_t mus_bank, mus_on;
void sh_levels(uint8_t *out) {
    static uint8_t lev[4];
    if (!mus_on) memset(lev, 0, 4);
    else {
        uint8_t s = SLOT1;
        disable_interrupts();
        const uint8_t *q = mus_q - 0x4000;      // (read through slot 1: this code is in slot 2)
        uint8_t n = mus_n;
        SLOT1 = mus_bank;
        enable_interrupts();
        for (; n; n--) {
            uint8_t b = *q++;
            if ((b & 0x90u) == 0x90u) lev[(b >> 5) & 3u] = (uint8_t)(~b & 15u);
        }
        SLOT1 = s;
    }
    memcpy(out, lev, 4);
}

// A row's cells to slots and those to name table words
static uint8_t cs_t, cs_a, cs_p;
static void cs_miss(void) { cs_a = slot_find(cs_t, cs_a, !fade_hold); }
static void cells_slots(const uint8_t *c, uint8_t *w) __naked {
    (void)c; (void)w;
    __asm
        push    ix
        push    de
        pop     ix                      ; w
        ld      b, #20
        ld      a, #255
        ld      (_cs_p), a
    1$: ld      a, (hl)                 ; the tile
        inc     hl
        push    hl
        ld      c, a
        ld      de, #359
        add     hl, de
        ld      a, (_cs_t)
        cp      a, c
        jr      nz, 4$
        ld      a, (_cs_p)              ; the same as the last one
        cp      a, (hl)
        jr      nz, 4$
        ld      a, -1 (ix)
        jr      3$
    4$: ld      a, c
        ld      (_cs_t), a
        ld      a, (hl)                 ; its attribute
        ld      (_cs_p), a
        ld      (_cs_a), a
        and     a, #7
        ld      e, a
        ld      h, #0xDA                ; slot_first
        ld      l, c
    2$: ld      a, (hl)
        cp      a, #255
        jr      z, 8$
        ld      c, a
        ld      hl, #(_pair_tab + 256)  ; slot_a
        add     a, l
        ld      l, a
        adc     a, h
        sub     a, l
        ld      h, a
        ld      a, (hl)
        cp      a, e
        ld      a, c
        jr      z, 3$
        ld      hl, #_act               ; slot_next
        add     a, l
        ld      l, a
        adc     a, h
        sub     a, l
        ld      h, a
        jr      2$
    8$: push    bc
        push    ix
        call    _cs_miss
        pop     ix
        pop     bc
        ld      a, (_cs_a)
    3$: ld      0 (ix), a
        inc     ix
        pop     hl
        djnz    1$
        pop     ix
        ret
    __endasm;
}
static void row_words(const uint8_t *c, uint8_t *w) __naked {
    (void)c; (void)w;
    __asm
        ld      b, #20
    1$: ld      a, (hl)
        inc     hl
        ld      (de), a
        inc     de
        push    hl
        ld      hl, #(_pair_tab + 256)  ; slot_a
        add     a, l
        ld      l, a
        adc     a, h
        sub     a, l
        ld      h, a
        ld      a, (hl)
        ld      hl, #_half
        add     a, l
        ld      l, a
        adc     a, h
        sub     a, l
        ld      h, a
        ld      a, (hl)
        rrca
        ld      (de), a
        inc     de
        pop     hl
        djnz    1$
        ret
    __endasm;
}

extern uint8_t music_ready;
void mus_menu_sync(void);

static void win_words(uint8_t y) {      // a changed row of the window as name table words
    if (!win_row_new[y]) return;
    win_row_new[y] = 0;
    split_poll();
    const uint8_t *c = wcell(0) + (uint16_t)y * COLS;
    uint8_t *w = wwords(y);
    for (uint8_t x = COLS; x; x--, c++) {
        uint8_t a = c[WROWS * COLS];
        *w++ = slot_find(*c, a, 1);
        *w++ = half[a & 7u] >> 1;
    }
}
static void sat_build(void) __naked {
    __asm
        push    ix
        ld      hl, #_oam
        ld      de, #_sy
        ld      ix, #_sxt
        ld      b, #40
        ld      c, #0
    1$: ld      a, (hl)
        or      a, a
        jr      z, 9$
        cp      a, #160
        jr      nc, 9$
        add     a, #7
        ld      (de), a
        push    hl
        push    de
        ld      de, #40
        add     hl, de
        ld      a, (hl)
        or      a, a
        jr      z, 8$
        cp      a, #168
        jr      nc, 8$
        add     a, #40
        ld      0 (ix), a
        ld      e, #120
        add     hl, de
        ld      a, (hl)
        ld      1 (ix), a
        inc     ix
        inc     ix
        inc     c
        pop     de
        inc     de
        jr      7$
    8$: pop     de
    7$: pop     hl
    9$: inc     hl
        djnz    1$
        ld      a, c
        ld      (_sat_n), a
        pop     ix
        ret
    __endasm;
}

static void win_show(void) {
    uint8_t wr = sh_win_on ? (uint8_t)((uint8_t)(WY_REG + 7u) >> 3) : ROWS;
    if (wr > ROWS) wr = ROWS;
    if (wr != win_row || (win_dirty && wr < ROWS)) {
        uint8_t r = (wr < win_row) ? wr : win_row;
        win_row = wr;
        zone_low();
        for (uint8_t y = 0; y < WROWS && (uint8_t)(wr + y) < ROWS; y++) win_words(y);
        for (; r < ROWS; r++) {
            uint8_t *const w = cd_b;
            split_poll();
            if (r < wr) {
                cells_slots(cell_t + (uint16_t)r * COLS, ccell + (uint16_t)r * COLS);
                row_words(ccell + (uint16_t)r * COLS, w);
                row_new[r] = 0;
                vp = w;
            } else if ((uint8_t)(r - wr) < WROWS) vp = wwords((uint8_t)(r - wr));
            else break;
            va = V_MAP + 12u + ((uint16_t)(uint8_t)(r + 3u) << 6); vn = COLS * 2;
            v_write();
        }
    }
    if (wr < ROWS) win_dirty = 0;
}

// The rows changed since the last frame: their name table words, in the window's memory (only the title and
// the credits have one, and they show their cells at once)
#define rwords(y) (level_ram + (uint16_t)(y) * (COLS * 2u))
static uint8_t rows_any;
static void rows_make(void) {
    rows_any = 0;
    for (uint8_t y = 0; y < ROWS; y++) {
        if (!row_new[y]) continue;
        uint8_t *s = ccell + (uint16_t)y * COLS;
        split_poll();
        cells_slots(cell_t + (uint16_t)y * COLS, s);
        split_poll();
        row_words(s, rwords(y));
        row_new[y] = 2; rows_any = 1;
    }
}
static void v_open(void);
static void v_row(void) __naked {       // 40 bytes from vp on, lines 192..261
    __asm
        ld      hl, (_vp)
        ld      c, #0xBE
        .rept 40
        outi
        .endm
        ei
        ret
    __endasm;
}
static void rows_send(void) {
    for (uint8_t y = 0; y < ROWS; y++) {
        if (row_new[y] != 2u) continue;
        uint8_t v = VCOUNTER_;
        if (v >= 16u && v < 168u) return;       // (the others in the next blank)
        row_new[y] = 0;
        va = V_MAP + 12u + ((uint16_t)(uint8_t)(y + 3u) << 6);
        vp = rwords(y);
        // (the chip draws lines 0..191, also those the screen doesn't show: the fast way only after them)
        if (v >= 192u && v < 250u) { v_open(); v_row(); }
        else { vn = COLS * 2; v_write(); }
    }
}

void wait_vbl_done(void) {
    if (pal_new) palettes_sync();
    if (sh_zone) {                              // the lines still to come, with the buttons' pictures meanwhile
        if (cram_dirty == 1u && fade_lv != 4u && !z_ev) cram_send(1);
        while (z_ev) { bb_send(); split_poll(); }
    }
    uint8_t n = 0;
    if (sh_spr_on) {
        if (oam_look) {
            oam_look = 0;
            uint8_t m = 0;
            for (uint8_t k = 0; k < 40u; k++) if (oam_g[k] == NONE && oam_y[k] && oam_y[k] < 160u) m++;
            if (m > 12u && fade_lv) {       // another set of pictures (the help's pages): not shown half drawn
                sy[0] = 0xD0; va = V_SAT; vp = sy; vn = 1;
                v_write();
                oam_new = 1;
            }
            for (uint8_t k = 0; k < 40u; k++)
                if (oam_g[k] == NONE && oam_y[k] && oam_y[k] < 160u) oam_g[k] = spr_find(oam_t[k], oam_a[k]);
        }
        if (oam_new) { oam_new = 0; sat_build(); }
        n = sat_n;
    }
    if (sh_run_y && sh_spr_on) {
        for (uint8_t k = 0; k < 4u; k++) {
            sy[n] = (uint8_t)(sh_run_y + 23u + ((k & 1u) << 3));
            sxt[(uint8_t)(n << 1)] = (uint8_t)(run_x + ((k & 2u) << 2));
            sxt[(uint8_t)(n << 1) + 1u] = (uint8_t)(RUN_TILE + k);
            n++;
        }
    }
    sy[n++] = 0xD0;
    if (!sh_zone) { win_show(); rows_make(); }
    mus_menu_sync();
    if (cram_dirty == 1u && fade_lv != 4u && !sh_zone) {
        cram_send(1);
    }
    if (cram_dirty) cram_send(0);
    else blank_wait();
    if (sh_zone) { hscroll(0); z_ev = 1; }
    else if (!sh_split) hscroll((uint8_t)-SCX_REG);
    va = V_SAT; vp = sy; vn = n;
    v_write();
    if (n > 1u) {
        va = V_SAT + 128u; vp = sxt; vn = (uint8_t)((n - 1u) << 1);
        v_write();
    }
    sys_time++;
    if (rows_any && !sh_zone) rows_send();
    if (sh_zone) {
        if (run_new) {
            run_new = 0;
            va = V_SPR + ((uint16_t)RUN_TILE << 5); vp = run_px; vn = 128;
            v_open(); v_slow();
        }
        if (bb_on) {
            if (bb_ready && ((uint8_t)(bb_p - sh_sky) & 63u) < 32u) bb_flip();
        } else zs_sky = sh_sky;
        win_show();
        // the title's first line comes soon: the pictures until then. The credits': sh_ground waits for it
        if (sh_zone < 32u) while (z_ev == 1u) { bb_send(); split_poll(); }
        return;
    }
    while (VCOUNTER_ >= 168u && VCOUNTER_ < 192u) ;
    split_x = (uint8_t)-level_banner_scx;
}

// The colours' places and everything drawn, behind black
static void commit(void) {
    static uint8_t need[16];
    fade_hold = 1;
    pal_new = cnt_ok = 0;
    memset(chg, 0, sizeof(chg));
    win_row = ROWS;
    cram_dirty = 1;
    slots_clear();
    memset(need, 0, sizeof(need));
    memset(place, NONE, sizeof(place));
    memset(taken, 0, sizeof(taken));
    memset(code_ok, 0, sizeof(code_ok));
    memset(cram, 0xFF, sizeof(cram));
    memset(spr_t, NONE, sizeof(spr_t));
    memset(oam_g, NONE, 40); oam_new = oam_look = 1;
    memset(fixd, 0, sizeof(fixd));
    sh_over = dim_mask = 0;
    if (sh_zone) zone_colours();
    for (uint8_t y = 0; y < ROWS; y++) {
        uint16_t o = (uint16_t)y * COLS;
        cells_slots(cell_t + o, ccell + o);
    }
    slot_find(out_t, out_a, 0);
    if (bb_on) for (uint8_t i = 0; i < 6u * COLS; i++) slot_find(wcell(0)[i], wcell(1)[i], 0);    // the help box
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
        if (!fixd[(uint8_t)(p << 2)] && (!sh_zone || bb_on)) half[p] = (want[1] < want[0]) ? 16u : 0;
        pal_need(p, need[p]);
    }
    for (uint8_t s = 0; s < (uint8_t)slot_n; s++) slot_draw(s);
    {
        // whole rows: columns 0..25 at 6..31 of the name table, 26..31 at its left edge
        uint8_t *const row = cd_b;      // (no fade goes on)
        const uint8_t *ct = ccell;
        uint8_t o = slot_find(out_t, out_a, 1), oh = half[out_a & 7u] ? 8u : 0;
        for (uint8_t i = 0; i < 64u; i += 2u) { row[i] = o; row[i + 1u] = oh; }
        va = V_MAP + (3u << 6); vn = 64;
        for (uint8_t y = 0; y < ROWS; y++) {
            row_words(ct, row + 12);
            if (sh_zone) {              // (the sky's and the ground's pictures repeat every 8 columns)
                memcpy(row, row + 32, 12);
                memcpy(row + 52, row + 20 + 16, 12);
            }
            ct += COLS;
            vp = row;
            v_write();
            va += 64u;
        }
    }
    fade_hold = 0;
    if (sh_zone) for (uint8_t i = 0; i < 64u; i++) if (fixd[i]) cram[place[i]] = col[i];
    memset(win_row_new, 1, sizeof(win_row_new));
    memset(row_new, 0, sizeof(row_new));
    if (bb_on) { bb_first(); for (uint8_t y = 0; y < 6u; y++) win_words(y); }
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
void sh_commit(void) { commit(); }
void sh_tile(uint8_t t, uint8_t a) { slot_find(t, a, 1); }      // (drawn before it is needed)
void fade_from_black(uint8_t delay_frames) BANKED {
    commit();
    sh_fade_in(delay_frames);
}
void sh_fade_in(uint8_t delay_frames) {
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
    memset(oam_y, 0, 40); oam_new = oam_look = 1; sat_n = 0;
    memset(oam_g, NONE, 40); oam_new = oam_look = 1;
    SCX_REG = SCY_REG = VBK_REG = 0;
    WY_REG = 144;
    sh_split = sh_win_on = sh_spr_on = z_line = 0;
    win_row = ROWS;
    fade_hold = 1;
    fade_lv = 0;
    va = 0xC000u; vp = (uint8_t *)0xDA00; vn = 64;
    memset(vp, 0, 64);
    v_write();
    slot_max = NONE; sh_zone = bb_on = dim_mask = sh_run_y = 0;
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

extern volatile uint8_t sfx_on;
void sfx_play(const uint8_t *p);
void sfx_stop(void);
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
    if (!sfx_on) psg_quiet();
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
extern const uint8_t play_sound_data[1], quit_sound_data[1];
void play_sample_with_music(uint8_t bank, const uint8_t *sample, uint16_t length) {
    (void)bank; (void)length;
    sfx_play((const uint8_t *)((sample == play_sound_data) ? A_SFX_PLAY : (sample == quit_sound_data) ? A_SFX_QUIT : A_SFX_DONE));
}
void play_sample(uint8_t bank, const uint8_t *sample, uint16_t length) {
    mus_on = 0; mus_set = 0; music_ready = 0;
    psg_quiet();
    play_sample_with_music(bank, sample, length);
}
uint8_t is_sample_playing(void) { return sfx_on; }
void stop_sample(void) { if (sfx_on) sfx_stop(); }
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
        if (state == STATE_NEW_MENU_SELECT && selected >= NUM_MAIN_LEVELS) state = STATE_LEVEL_SELECT;     // (back from an extra level's statistics)
        switch (state) {
        case STATE_MENU: state = update_menu_state(); break;
        case STATE_CREDITS: state = update_credits_state(); break;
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
