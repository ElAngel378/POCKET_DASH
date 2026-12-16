#pragma bank 255

// The DMG LOOK setting on a GBC and an SGB (dmg_look.h)

#include <gb/gb.h>
#include <gb/cgb.h>
#include <string.h>
#include "dmg_look.h"
#include "sgb.h"

BANKREF(dmg_look)

#define GREY(v) RGB(v, v, v)
static const uint16_t greys[4] = { GREY(31), GREY(21), GREY(10), GREY(0) };

void dmg_look_boot(void) BANKED {
    if (_cpu != CGB_TYPE) return;   // (an SGB: sgb_init)
    cpu_slow();                     // (a restart from the color version comes here in double speed)
    display_off();
    // no tile has attributes; nor leftovers in the second bank
    VBK_REG = 1;
    memset((uint8_t *)0x8000u, 0, 0x2000u);
    VBK_REG = 0;
    // the sprite palettes that only a late frame can show (dmg_look_oam)
    for (uint8_t i = 0; i < 8u; i++) {
        set_bkg_palette(i, 1, greys);
        set_sprite_palette(i, 1, greys);
    }
    _cpu = DMG_TYPE;
}

// 12 colours, ~4 lines. Each byte waits until the palettes can be written (not in mode 3)
void dmg_look_write(void) __naked {
    __asm
        push    bc
        ld      c, #0x68                ; BCPS: BG palette 0
        ld      a, #0x80
        ldh     (c), a
        inc     c
        ldh     a, (_BGP_REG + 0)
        call    3$
        ld      c, #0x6A                ; OCPS: sprite palettes 0, 1
        ld      a, #0x80
        ldh     (c), a
        inc     c
        ldh     a, (_OBP0_REG + 0)
        call    3$
        ldh     a, (_OBP1_REG + 0)
        call    3$
        pop     bc
        ret
    3$:                                 ; a: the register, c: the data port
        ld      d, a
        ld      b, #4
    4$:
        ld      a, d
        and     a, #3
        add     a, a
        ld      hl, #_greys
        add     a, l
        ld      l, a
        jr      NC, 5$
        inc     h
    5$:
        ldh     a, (_STAT_REG + 0)
        bit     1, a
        jr      NZ, 5$
        ld      a, (hl+)
        ldh     (c), a
    6$:
        ldh     a, (_STAT_REG + 0)
        bit     1, a
        jr      NZ, 6$
        ld      a, (hl)
        ldh     (c), a
        srl     d
        srl     d
        dec     b
        jr      NZ, 4$
        ret
    __endasm;
}

void dmg_look_sync(void) BANKED {
    // (IE, not di: some callers have the interrupts off, and they have to stay off)
    uint8_t ie = IE_REG;
    IE_REG = 0;
    dmg_look_write();
    IE_REG = ie;
}

// All 40, unrolled: ~4 lines (a loop took ~7, which dropped frames in the fullest level)
static void oam_fix(void) __naked {
    __asm
        push    bc
        ld      hl, #_shadow_OAM + 3
        ld      bc, #0x10F0             ; b: S_PALETTE, c: the bits that stay
        .rept 40
        ld      a, (hl)
        and     a, #0x1F
        jr      Z, . + 12               ; nothing set: as it should be
        and     a, b
        jr      Z, . + 4
        ld      a, #1
        ld      e, a
        ld      a, (hl)
        and     a, c
        or      a, e
        ld      (hl), a
        inc     l
        inc     l
        inc     l
        inc     l
        .endm
        pop     bc
        ret
    __endasm;
}

void dmg_look_oam(void) BANKED {
    oam_fix();
}

uint8_t dmg_look_on(void) BANKED {
    if (GBC_HARDWARE()) return (_cpu != CGB_TYPE);
    if (sgb_in_level >= SGB_DMG_TOTAL) return 1;
    return sgb_present ? 0 : 0xFFu;
}

void dmg_look_restart(void) BANKED {
    disable_interrupts();
    NR52_REG = 0;
    if (GBC_HARDWARE()) _cpu = CGB_TYPE;   // (reset() hands it to the boot code)
    reset();
}
