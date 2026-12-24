#pragma bank 1
// Master System only: the borders beside a level. The name table goes round every 256 pixels and all of it shows,
// so of the map only the 21 cells of the picture are in it, the others are black; two columns of black sprites
// hide the parts of cells at its edges
#include "sms.h"
#ifdef SMS
#include <gbdk/platform.h>
#include "play.h"
#include "hud.h"
#define ROW_BUF ((uint8_t *)0xD900)
extern uint8_t col_buf[];

uint8_t sd_vt;                          // the cell column at the picture's left edge
uint8_t sd_r, sd_b, sd_n;               // to send: a map column (255: none), sd_n black ones from sd_b on
const uint8_t *sd_p;
static uint16_t sd_c;                   // the map column in col_buf
static uint8_t sd_band;

static uint8_t vt_now(void) { return (uint8_t)((uint8_t)(48u - u_hs) >> 3); }     // (u_hs: the shakes move the picture too)

static void side_real(uint8_t n) {      // cell column n of the picture
    uint8_t k = n >> 1;
    uint16_t c = view >> 4;
    if (c) c--;                         // (a shake shows some of the column before)
    if (view_rev) k = (uint8_t)-k;
    k = (uint8_t)(k - (uint8_t)c) & 15u;
    if (k > 12u) return;                // (a shake at the level's start: nothing there)
    c += k;
    if (c >= L.w || (fx == FX_LOAD && c >= col_next)) return;
    if (c != sd_c || band != sd_band) {
        col_on = 0;
        column_prepare(c);
        col_on = 0;
        sd_c = c; sd_band = band;
    }
    sd_p = col_buf + ((n & 1u) << 1);
    sd_r = n;
}
void side_frame(void) {
    uint8_t v = vt_now(), d = (uint8_t)(v - sd_vt) & 31u;
    sd_r = 255; sd_n = 0;
    if (!d) return;
    sd_vt = v;
    uint8_t in = v;
    sd_n = 1;
    if (d == 1u) { in = (uint8_t)(v + 20u) & 31u; sd_b = (uint8_t)(v - 1u) & 31u; }
    else {
        sd_b = (uint8_t)(v + 21u) & 31u;
        if (d != 31u) { sd_n = 11; sd_c = 0xFFFF; return; }
    }
    if (fx != FX_CLOSE && fx != FX_CLOSED) side_real(in);
}
void side_ahead(void) {                 // the next cell's map column, in a frame with little to do
    side_real((uint8_t)(view_rev ? sd_vt - 1u : sd_vt + 21u) & 31u);
    sd_r = 255;
}
void side_trim(uint8_t *buf, uint8_t s) {
    sd_c = 0xFFFF;
    s = (uint8_t)(s << 1) & 31u;
    for (uint8_t h = 0; h < 2u; h++, s++, buf += 2) {
        if (((uint8_t)(s - sd_vt) & 31u) < 21u) continue;
        uint8_t *q = buf;
        for (uint8_t i = 28; i; i--) { q[0] = (uint8_t)SMS_BLACK; q[1] = SMS_BLACK >> 8; q += 4; }
    }
}
void side_row(void) {
    uint8_t x = (uint8_t)(sd_vt + 21u);
    for (uint8_t n = 11; n; n--, x++) {
        uint8_t *q = ROW_BUF + (uint8_t)((x & 31u) << 1);
        q[0] = q[64] = (uint8_t)SMS_BLACK; q[1] = q[65] = SMS_BLACK >> 8;
    }
}

#define GAP() __asm__("nop\n\tnop\n\tnop\n\tnop\n\tnop")
static void at(uint16_t a) { VDP_CMD = (uint8_t)a; VDP_CMD = (uint8_t)(a >> 8) | 0x40u; }
static void solid(uint8_t n) {          // colour 3 everywhere (the sprites' black)
    for (uint8_t i = 0; i < n; i++) { uint8_t v = (i & 1u) ? 0 : 0xFF; VDP_DATA = v; GAP(); VDP_DATA = v; GAP(); }
}
static void masks(uint8_t on) {         // the first sprites of the table; win_upload writes behind them. 2: none beside NEW BEST
    disable_interrupts();
    at(0x3F00);
    for (uint8_t i = 0, y = 23; i < MASKS / 2u; i++, y += 16u) {
        uint8_t v = (!on || (on == 2u && i && i < 4u)) ? 200u : y;
        VDP_DATA = v; GAP(); VDP_DATA = v; GAP();
    }
    enable_interrupts();
}
void side_start(void) {                 // (interrupts are off)
    at(0x3F80);
    for (uint8_t i = 0; i < MASKS / 2u; i++) { VDP_DATA = 40; GAP(); VDP_DATA = MASK_TILE; GAP(); VDP_DATA = 208; GAP(); VDP_DATA = MASK_TILE; GAP(); }
    at(507u * 32u);
    solid(16);
    at(MASK_TILE * 32u);
    solid(32);
    masks(1);
    disable_interrupts();
    sd_vt = vt_now() ^ 16u;
    side_frame();
}
void side_still(uint8_t on) __banked {  // 1: the last cell black, 2 (once that is sent): no sprites (3: some), 0: both back
    uint8_t v = vt_now();
    if (on != 1u && on < 4u) masks((on == 3u) ? 2u : !on);
    static uint8_t e;
    sd_r = 255; sd_n = 0;
    if (on >= 2u) return;
    if (on) {
        e = (v == sd_vt) ? (uint8_t)(v + 20u) : v - 1u;
        e &= 31u;
        sd_b = e; sd_n = 1;
    } else side_real(e);
}

// sms_colours with the tables build_sms.py puts into the last bank: a quarter of the time
static void colours_fast(const uint8_t *p) __naked {
    (void)p;
    __asm
        ld      a, #255                 ; (SMS_TAB_BANK)
        ld      (0xFFFF), a
        exx
        ld      hl, #_sms_pal
        exx
        ld      d, #0x80
        ld      b, #32
1$:
        ld      e, (hl)                 ; green, red
        inc     hl
        ld      a, (de)
        ld      c, a
        ld      e, (hl)                 ; blue
        inc     hl
        inc     d
        ld      a, (de)
        dec     d
        or      a, c
        exx
        ld      (hl), a
        inc     hl
        exx
        djnz    1$
        ret
    __endasm;
}
extern volatile uint8_t sms_send;
void pal_ready(void) {
    sms_send = 0;                       // (these come instead)
    colours_fast(pal_addr);             // (all of them are in RAM)
    sms_pal[19] = 0;
    pal_on = 2;
}
// play.c's (its bank 0 is full with the Master System's parts)
#include <string.h>
typedef struct { const uint8_t *p; uint8_t bank, set; } ColRef;
extern uint8_t collision_columns[32];
extern uint16_t broken_c[];
extern uint8_t broken_r[];
void map_columns_load(uint16_t c) {
    uint8_t r = (uint8_t)(player.y_base >> 4);
    ColRef k[2];
    (*(volatile uint8_t *)0xFFFF) = L.b_idx;
    memcpy(k, L.mcol + (c << 2), sizeof(k));
    (*(volatile uint8_t *)0xFFFF) = k[0].bank;
    memcpy(collision_columns, k[0].p + r, 16);
    (*(volatile uint8_t *)0xFFFF) = k[1].bank;
    memcpy(collision_columns + 16, k[1].p + r, 16);
    for (uint8_t i = 0; i < broken_n; i++) {
        uint16_t d = broken_c[i] - c;
        uint8_t q = (uint8_t)(broken_r[i] - r);
        if (d < 2u && q < 16u) collision_columns[(uint8_t)((uint8_t)d << 4) + q] = 0;
    }
}
extern uint8_t sky_n, sky_at, sky_drift, sky_was, sky_t[6];
#ifdef DEBUG_PROFILE
extern uint16_t sky_skips;
#endif
void sky_fits(uint8_t start, uint8_t need) {
    uint16_t e = (uint16_t)start + need + (uint8_t)((uint8_t)(sky_n * 5u) >> 1) + 1u;
    e += (uint8_t)(sky_n >> 2);         // (its list without the stack pointer)
    if (e <= 118u) {
        uint8_t m = 0;
        const uint8_t *q = sky_t;
        for (uint8_t i = 6; i; i--, q++) if (*q > m) m = *q;
        if (e + m <= 262u + 118u - 32u) return;
    }
    sky_n = 0;
    sky_drift += (uint8_t)(sky_at - sky_was);
    sky_at = sky_was;
#ifdef DEBUG_PROFILE
    sky_skips++;
#endif
}
// lines the next upload takes, without the sky
uint8_t upload_lines(uint8_t tiles) {
    uint8_t n = (uint8_t)(tiles + (uint8_t)(tiles << 1)) + (uint8_t)(tiles >> 2) + 5u;
    n += (uint8_t)(sat_n >> 2) + (uint8_t)(sat_n >> 4);
    if (row_on) n += 10u;
    if (sd_r != 255u) n += 12u;
    if (sd_n) n += (uint8_t)(sd_n << 3) + sd_n;
    if (pal_on) n += 3u;                // (sms_colours: before)
    if (col_on) n += (col_on == 1u) ? 17u : 34u;
    if (cv_n) n += (uint8_t)(cv_n << 4) - (uint8_t)(cv_n << 1);
    return n + cell_n;
}
#endif
