#pragma bank 1
#include <gbdk/platform.h>
#include <stdint.h>
#include <string.h>
#include "play.h"
#include "hud.h"
#include "bg_stream.h"

#define ROW_BUF ((uint8_t *)0xD900)
#define QUEUE   ((uint8_t *)0xD980)
#define QUEUE_MAX 20

// ---- mirror portals (the GBC's src/fade.c): the view closes like a curtain, sky from both edges to the middle in
// CU_FRAMES frames; the sprites' flipped tiles are loaded; with every colour the sky's the mirrored map is written;
// then the colours come back in 8 frames
uint8_t fx, fx_k, fx_pair;
uint8_t cu_open_l, cu_open_r;
static uint8_t cu_s, cu_cov_l, cu_cov_r;
#define CU_FRAMES 14u
#ifdef SMS
#define CU_OUT 0u                       // (beside the picture it is black)
#else
#define CU_OUT 1u
#endif
static const uint8_t cu_left[CU_FRAMES + 1u] = {0, 1, 2, 3, 4, 4, 5, 6, 7, 8, 8, 9, 10, 11, 11};
static const uint8_t cu_right[CU_FRAMES + 1u] = {0, 1, 2, 3, 3, 4, 5, 5, 6, 7, 8, 8, 9, 10, 10};
const uint8_t *cur_pal;          // the level's colours now
uint8_t cur_pal_bank;
#define VIEW_TILE() ((uint8_t)((uint8_t)(48u - u_hs) >> 3))     // name table column at the screen's left edge


static void curtain_rows(void) {        // the pattern repeats every 3 map rows
    // a tile row's first tile; 4: the lower half's columns are the upper one's 4 further (^ with the column)
    static const uint8_t row[6] = { SKY_ROW, SKY_ROW + 8u, SKY_ROW + 16u, SKY_ROW + 4u, SKY_ROW + 12u, SKY_ROW + 20u };
    uint8_t k = mod14[band], b = (uint8_t)((uint8_t)((uint8_t)(band + 1u) % 3u) << 1);
    for (uint8_t i = 14; i; i--) {
        cv_rows[(uint8_t)(k << 1)] = row[b++];
        cv_rows[(uint8_t)(k << 1) + 1u] = row[b++];
        if (++k == 14u) k = 0;
        if (b == 6u) b = 0;
    }
}

void curtain_start(void) {
    curtain_rows();
    cu_s = VIEW_TILE() + 64u;
    cu_open_l = cu_cov_l = cu_s;
    cu_open_r = cu_cov_r = (uint8_t)(cu_s + 21u);
    fx_k = 0;
    fx = FX_CLOSE;
}

void curtain_frame(void) {
    uint8_t s = cu_s, d = (uint8_t)(VIEW_TILE() - s) & 31u, n = 0;
    if (d & 16u) d |= 0xE0u;
    s += d;
    cu_s = s;
    if ((int8_t)(cu_open_l - s) < 0) cu_open_l = s;
    if ((int8_t)(cu_open_r - (uint8_t)(s + 21u)) > 0) cu_open_r = (uint8_t)(s + 21u);
    if ((int8_t)(cu_open_r - cu_open_l) < 0) cu_open_r = cu_open_l;
    while (n < 3u && (int8_t)(cu_cov_r - (uint8_t)(s + 21u + CU_OUT)) < 0) cv_x[n++] = (uint8_t)(cu_cov_r++ & 31u);
    while (n < 3u && (int8_t)(cu_cov_l - (uint8_t)(s - CU_OUT)) > 0) cv_x[n++] = (uint8_t)(--cu_cov_l & 31u);
    if (fx_k < CU_FRAMES) fx_k++;
    uint8_t l = (uint8_t)(s + cu_left[fx_k]), r = (uint8_t)(s + 21u - cu_right[fx_k]);
    while (n < 3u && cu_open_l != cu_open_r) {
        if ((int8_t)(cu_open_l - l) < 0) cv_x[n++] = (uint8_t)(cu_open_l++ & 31u);
        else if ((int8_t)(cu_open_r - r) > 0) cv_x[n++] = (uint8_t)(--cu_open_r & 31u);
        else break;
    }
    cv_n = n;
}

// map row r while the view closes: sky outside the opening
void curtain_row(uint8_t r) {
    curtain_rows();
    uint8_t b = cv_rows[(uint8_t)(mod14[r] << 1)], b2 = cv_rows[(uint8_t)(mod14[r] << 1) + 1u], x = cu_open_r & 31u;
    for (uint8_t n = (uint8_t)(32u - (uint8_t)(cu_open_r - cu_open_l)); n; n--) {
        uint8_t *q = ROW_BUF + (uint8_t)(x << 1);
        uint8_t v = x & 7u;
        *q++ = b ^ v; *q = 1;
        q = (uint8_t *)((uint16_t)q | 64u);
        *q-- = 1; *q = b2 ^ v;
        x = (uint8_t)(x + 1u) & 31u;
    }
    row_addr = 0x7800u + ((uint16_t)mod14[r] << 7);
    row_on = 1;
}

// the sprites whose middle is outside the opening
static void sprites_clip(uint8_t off, uint8_t w) __naked {     // hides those with x - off >= w
    (void)off; (void)w;
    __asm
        ld      c, a                    ; c = off
        ld      h, #0
        push    hl
        pop     iy                      ; iyl = w
        ld      hl, #_hud_n             ; (not the percentage)
        ld      e, (hl)
        ld      a, (_sat_n)
        sub     a, e
        ret     Z
        ld      b, a
        ld      d, #0xDA
        ld      a, e
        add     a, a
        ld      l, a
        ld      h, #0xDB
1$:
        ld      a, (hl)
        sub     a, c
        .db     0xFD, 0xBD              ; cp a, iyl
        jr      C, 2$
        ld      a, #200
        ld      (de), a
2$:
        inc     l
        inc     l
        inc     e
        djnz    1$
        ret
    __endasm;
}
void curtain_sprites(void) {
    sprites_clip((uint8_t)((uint8_t)((uint8_t)(cu_open_l - cu_s) << 3) - ((uint8_t)(48u - u_hs) & 7u) + 44u),
                 (uint8_t)((uint8_t)(cu_open_r - cu_open_l) << 3));
}

// the mirrored view's sprites: x -> 248 - x
void sprites_turn(void) __naked {
    __asm
        ld      hl, #_hud_n             ; (not the percentage)
        ld      e, (hl)
        ld      a, (_sat_n)
        sub     a, e
        ret     Z
        ld      b, a
        ld      a, e
        add     a, a
        ld      l, a
        ld      h, #0xDB
1$:
        ld      a, #248
        sub     a, (hl)
        ld      (hl), a
        inc     l
        inc     l
        djnz    1$
        ret
    __endasm;
}

// fx_pal: the colours k quarters of the way from the sky's to their own
#define FX_LUT ((uint8_t *)0xDBA0)      // 3 x 16: red, green, blue
static void fx_mix(const uint8_t *p, uint8_t *q) __naked {
    (void)p; (void)q;
    __asm
        push    de
        pop     iy
        ld      d, #0xDB
        exx
        ld      b, #32
1$:
        exx
        ld      a, (hl)
        inc     hl
        ld      c, a
        and     a, #0x0F
        or      a, #0xA0
        ld      e, a
        ld      a, (de)
        ld      b, a
        ld      a, c
        rrca
        rrca
        rrca
        rrca
        and     a, #0x0F
        or      a, #0xB0
        ld      e, a
        ld      a, (de)
        or      a, b
        ld      0 (iy), a
        inc     iy
        ld      a, (hl)
        inc     hl
        and     a, #0x0F
        or      a, #0xC0
        ld      e, a
        ld      a, (de)
        ld      0 (iy), a
        inc     iy
        exx
        djnz    1$
        ret
    __endasm;
}
void fx_colours(uint8_t k) {
    const uint8_t *p = PAL_RAM;
    uint8_t a = p[0], b = p[1], i = (uint8_t)(4u - k);
    if (!k) {
        uint8_t *q = (uint8_t *)fx_pal;
        q[0] = a; q[1] = b;
        memcpy(q + 2, q, 62);           // (32 colours; fx_pal is a pointer)
        return;
    }
    uint8_t vr = 0, vg = 0, vb = 0;
    for (; i; i--) { vr += a & 15u; vg += a >> 4; vb += b; }
    uint8_t *q = FX_LUT;
    for (i = 16; i; i--) {
        q[0] = vr >> 2; q[16] = (uint8_t)(vg << 2) & 0xF0u; q[32] = vb >> 2;
        q++;
        vr += k; vg += k; vb += k;
    }
    fx_mix(PAL_RAM, (uint8_t *)fx_pal);
}

// the closed view turns round: everything is loaded again
void view_turn(void) {
    view_rev = pair_rev;
    view_set();
    fx = FX_LOAD;
    fx_k = 0;
    img_shown_l = img_shown_h = 0xFF;
    col_next = view >> 4;
    fx_colours(0);
}

// sprite pairs of the new view, up to pr_n -> queued (pr_n: what is left of it)
uint8_t pr_n;
uint8_t *pr_q;
static void pairs_copy(void) __naked {
    __asm
        ld      a, (_fx_pair)
        ld      c, a                    ; c = the pair
        ld      l, a
        ld      h, #0
        add     hl, hl
        add     hl, hl
        ld      de, #_pair_tab + 3
        add     hl, de
        ld      de, (_pr_q)
1$:
        bit     7, c
        jr      NZ, 9$
        ld      a, (hl)
        or      a, a
        jr      Z, 3$
        ld      a, (_pr_n)
        or      a, a
        jr      Z, 9$
        dec     a
        ld      (_pr_n), a
        ; VRAM: 0x4000 + 64 x the pair
        ld      a, c
        rrca
        rrca
        ld      b, a
        and     a, #0xC0
        ld      (de), a
        inc     e
        ld      a, b
        and     a, #0x3F
        or      a, #0x40
        ld      (de), a
        inc     e
        dec     hl
        ld      a, (hl)                 ; bank
        ld      (de), a
        inc     e
        dec     hl
        dec     hl
        ld      a, (_pair_rev)
        or      a, a
        jr      Z, 2$
        ld      a, #64
2$:
        add     a, (hl)
        ld      (de), a
        inc     e
        inc     hl
        ld      a, #0
        adc     a, (hl)
        ld      (de), a
        inc     e
        inc     hl
        inc     hl
        ld      a, #2
        ld      (de), a
        inc     e
        ld      a, (_q_n)
        inc     a
        ld      (_q_n), a
3$:
        inc     hl
        inc     hl
        inc     hl
        inc     hl
        inc     c
        jr      1$
9$:
        ld      a, c
        ld      (_fx_pair), a
        ret
    __endasm;
}
uint8_t pairs_reload(uint8_t room) {     // blocks -> blocks queued
    uint8_t n = room >> 1;
    if (n > (uint8_t)(QUEUE_MAX - q_n)) n = (uint8_t)(QUEUE_MAX - q_n);
    pr_n = n;
    pr_q = QUEUE + (uint8_t)((uint8_t)(q_n << 2) + (uint8_t)(q_n << 1));
    pairs_copy();
    return (uint8_t)((uint8_t)(n - pr_n) << 1);
}

