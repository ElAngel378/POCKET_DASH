// Parts of shim.c in bank 0, for want of room in its own (7): only assembler, its variables are there
#include <stdint.h>

void v_fast(void) __naked {      // 64 bytes from vp on: 16 cycles each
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

void v_slow(void) __naked {      // vn bytes from vp on: 30 each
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

void v_row(void) __naked {       // 40 bytes from vp on, lines 192..261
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

void bb_show(void) __naked {     // 24 lines, only while the chip draws nothing (12 cycles between bytes)
    __asm
        push    ix
        ld      ix, #_bb_box
        ld      a, (_bb_s)
        ld      e, a
        ld      d, #0
        ld      c, #0xBE
        di
    1$: ld      l, 0 (ix)
        ld      h, 1 (ix)
    2$: ld      a, l
        add     a, 2 (ix)
        out     (0xBF), a
        ld      a, h
        out     (0xBF), a
        push    hl
        ld      l, 5 (ix)
        ld      h, 6 (ix)
        ld      a, (hl)                 ; the sky
        out     (0xBE), a
        ld      a, l
        add     a, #20
        ld      5 (ix), a
        jr      nc, 3$
        inc     6 (ix)
    3$: out     (c), d
        pop     hl
        ld      b, 3 (ix)
        inc     b
        jr      5$
    4$: out     (c), e
        inc     e
        out     (c), d
    5$: djnz    4$
        ld      a, 4 (ix)
        or      a, a
        jr      z, 7$
        ld      b, a
        ld      a, l
        out     (0xBF), a
        ld      a, h
        out     (0xBF), a
    6$: out     (c), e
        inc     e
        out     (c), d
        djnz    6$
    7$: ld      a, l
        add     a, #64
        ld      l, a
        jr      nc, 8$
        inc     h
    8$: dec     7 (ix)
        jr      nz, 2$
        push    de
        ld      de, #8
        add     ix, de
        pop     de
        ld      a, e
        ld      hl, #_bb_s
        sub     a, (hl)
        cp      a, #49
        jr      c, 1$
        ei
        pop     ix
        ret
    __endasm;
}

void cram_dim(void) __naked {    // cram through the 16 bytes at cd_d into cd_b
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

void run_and(void) __naked {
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

void flip_h(void) __naked {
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

void flip_v(void) __naked {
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
