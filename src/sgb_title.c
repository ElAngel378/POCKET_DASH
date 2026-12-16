#pragma bank 255
// The title's own graphics on a Super Game Boy (tools/sgb_art.py draws them, include/sgb_art.h)

#include <gb/gb.h>
#include <string.h>
#include "sgb_art.h"
#include "logo.h"
#include "bg_parallax.h"
#include "graphics/sgb_title_art.h"

BANKREF(sgb_title)

static void put_tiles(const uint8_t *p) {
    while (p[1]) {
        uint8_t n = p[1];
        set_bkg_data(p[0], n, p + 2);
        p += ((uint16_t)n << 4) + 2u;
    }
}

// rows of 20 map cells from src (skip bytes between its rows), 10 at a time: in VBlank at once, else
// in the HBlank after a whole mode 3 and the next line's OAM scan (as tb_hblank_copy, state_menu.c, but
// 10: these lines have 3 sprites at most), so 2 lines a row
static void copy_rows(const uint8_t *src, uint8_t *dst, uint8_t rows, uint8_t skip) __naked {
    src; dst; rows; skip;
    __asm
        ld      h, d
        ld      l, e
        ld      d, b
        ld      e, c                    ; hl: src, de: dst (SDCC: de, bc, then the stack)
        push    hl
        ldhl    sp, #4
        ld      a, (hl+)
        ld      b, a                    ; rows
        ld      c, (hl)                 ; skip
        pop     hl
    1$:
        call    7$
        call    7$
        ld      a, l
        add     a, c
        ld      l, a
        jr      NC, 2$
        inc     h
    2$:
        ld      a, e
        add     a, #12
        ld      e, a
        jr      NC, 3$
        inc     d
    3$:
        dec     b
        jr      NZ, 1$
        pop     hl                      ; (the callee takes its 2 bytes off the stack)
        pop     af
        jp      (hl)

    7$:
        di
        ldh     a, (_LY_REG + 0)
        cp      a, #144
        jr      C, 8$
        cp      a, #153
        jr      C, 11$                  ; VBlank, with a line or more of it left
    8$:
        ei
    9$:
        ldh     a, (_STAT_REG + 0)
        and     a, #3
        cp      a, #3
        jr      NZ, 9$
        di
        ldh     a, (_STAT_REG + 0)
        and     a, #3
        cp      a, #3
        jr      NZ, 8$                  ; over already (an interrupt): the next line
    10$:
        ldh     a, (_STAT_REG + 0)
        and     a, #3
        cp      a, #3
        jr      Z, 10$
    11$:
        .rept 10
        ld      a, (hl+)
        ld      (de), a
        inc     e
        .endm
        ei
        ret
    __endasm;
}

static void put_map(uint8_t scx) {
    uint8_t p = scx & 63u;
    const uint8_t *pl = title_plain + ((uint16_t)(p & 7u) * 192u) + (p >> 3);   // [fine][row % 6][32]
    const uint8_t *bk = title_baked + (uint16_t)p * 100u;                       // [phase][row - 6][20]
    if (!(LCDC_REG & LCDCF_ON)) {                    // (no HBlank to wait for)
        set_bkg_tiles(0, 6, 20, 5, bk);
        for (uint8_t r = 2; r < 15u; r++)
            if (r < 6u || r > 10u) set_bkg_tiles(0, r, 20, 1, pl + ((uint16_t)(r % 6u) << 5));
        return;
    }
    copy_rows(pl + 64, (uint8_t *)0x9840u, 4, 12);
    copy_rows(bk, (uint8_t *)0x98C0u, 5, 0);
    copy_rows(pl + 160, (uint8_t *)0x9960u, 1, 0);
    copy_rows(pl, (uint8_t *)0x9980u, 3, 12);
}

// The sky in steps of a pixel every 2 frames: the next one into the map not shown, half of it a frame,
// then shown by the VBlank handler. (Straight into the map shown it had to stay ahead of the beam, and
// every fourth step was put off for a music tick: the blocks moved unevenly.)
// The second map is at 0x9C00, under the help box's 6 rows (the window), so shown with SCY 48.
uint8_t sgb_title_sky(uint8_t half, uint8_t scx) BANKED {
    if (bg_scroll_pending) return half;              // (the last one is not shown yet)
    uint8_t p = scx & 63u, second = !(LCDC_REG & LCDCF_BG9C00);
    uint8_t *map = second ? (uint8_t *)0x9CC0u : (uint8_t *)0x9800u;
    const uint8_t *pl = title_plain + ((uint16_t)(p & 7u) * 192u) + (p >> 3);   // as put_map
    const uint8_t *bk = title_baked + (uint16_t)p * 100u;
    if (!half) {
        copy_rows(pl + 64, map + 0x40u, 4, 12);      // rows 2..5
        copy_rows(bk, map + 0xC0u, 3, 0);            // 6..8
        return 1;
    }
    copy_rows(bk + 60, map + 0x120u, 2, 0);          // 9, 10
    copy_rows(pl + 160, map + 0x160u, 1, 0);         // 11
    copy_rows(pl, map + 0x180u, 3, 12);              // 12..14
    bg_scx = 0;
    bg_scy = second ? 48u : 0u;
    bg_lcdc_map = second ? LCDCF_BG9C00 : 0u;
    bg_scroll_pending = 1;
    return 0;
}

// Leaving the title (the screen black, the VBlank handler off): the first map again
void sgb_title_leave(void) BANKED {
    bg_scroll_pending = 0;
    bg_lcdc_map = 0xFF;
    LCDC_REG &= (uint8_t)~LCDCF_BG9C00;
    SCY_REG = 0;
}

void sgb_title_load(uint8_t scx, uint8_t blocks) BANKED {
    put_tiles(title_tiles);
    set_bkg_data(LOGO_TILE_START, LOGO_TILE_COUNT, title_logo);
    set_bkg_data(1, 48, title_ground);
    if (!blocks) {
        uint8_t t[16];
        for (uint8_t i = 0; i < 16u; i += 2u) { t[i] = 0xFF; t[i + 1u] = 0; }
        for (const uint8_t *s = title_sky_tiles; *s; s++) set_bkg_data(*s, 1, t);
    }
    put_map(scx);
    for (uint8_t r = 0; r < 18u; r++) {              // the second map (sgb_title_sky)
        uint8_t row[20];
        get_bkg_tiles(0, r, 20, 1, row);
        set_data((uint8_t *)0x9CC0u + ((uint16_t)r << 5), row, 20);   // (set_tiles wraps its rows)
    }
}

uint8_t sgb_icon_cut(int16_t sx, uint8_t sy, uint8_t flags, uint8_t n, uint8_t *out) BANKED {
    uint8_t h = (n == 4u) ? 16u : 8u, cols = (n == 4u) ? 2u : 1u, any = 0;
    if (sy >= 88u || (uint8_t)(sy + h) <= 48u) return 0;   // (most of the time)
    uint8_t r0 = 0, r1 = h;                          // its rows between the lines 48 and 87
    if (sy < 48u) r0 = (uint8_t)(48u - sy);
    if ((uint8_t)(sy + h) > 88u) r1 = (uint8_t)(88u - sy);
    memset(out, 0, 32);
    for (uint8_t i = 0; i < cols; i++) {
        int16_t x = sx + (int16_t)(i << 3);
        if (x <= -8 || x >= 160) continue;
        uint8_t xs = (uint8_t)(x + 8);
        const uint8_t *m = title_cut + (uint8_t)((uint8_t)(xs & 7u) * 21u) + (xs >> 3);   // [ends, middle][x & 7][column]
        uint8_t ends = m[0], mid = m[168];
        if (flags & S_FLIPX) {
            uint8_t e = 0, d = 0;
            for (uint8_t b = 8; b; b--) { e = (uint8_t)((e << 1) | (ends & 1u)); ends >>= 1; d = (uint8_t)((d << 1) | (mid & 1u)); mid >>= 1; }
            ends = e; mid = d;
        }
        if (!mid) continue;                          // (the ends are above and below the middle)
        uint8_t col = (cols == 2u && flags) ? (uint8_t)(1u - i) : i;
        uint8_t *d = out + (uint8_t)(col << 4);
        uint8_t y = (uint8_t)(sy + r0), m1 = (uint8_t)(r1 - r0);
        any = 1;
        if (flags & S_FLIPY) {
            d += (uint8_t)(h - 1u - r0);
            for (; m1; m1--, y++) *d-- = ((uint8_t)(y - 56u) < 24u) ? mid : ends;
        } else {
            d += r0;
            for (; m1; m1--, y++) *d++ = ((uint8_t)(y - 56u) < 24u) ? mid : ends;
        }
    }
    return any != 0;
}
