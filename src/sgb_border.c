#pragma bank 255

// The Super Game Boy border. tools/sgb_border.py draws it.

#include <gb/gb.h>
#include <gb/sgb.h>
#include <string.h>
#include "sgb.h"
#include "sgb_border.h"
#include "sgb_menu.h"
#include "dmg_look.h"
#include "assets.h"
#include "save_manager.h"
#include "graphics/sgb_border_data.h"

BANKREF(sgb_border)

// Tiles 128.. of the border while they are on the GB's screen (32 bytes each: SNES tiles)
#define BOX_TILE(row, col) ((uint8_t *)0x9000u + ((uint16_t)((row) * SBR_COLS + (col)) << 5))

// 4 KB at most to the GB's first 256 screen tiles (the LCD is off)
static void put(const uint8_t *data, uint16_t size) {
    display_off();
    memcpy((uint8_t *)0x9000u, data, (size > 0x800u) ? 0x800u : size);
    if (size > 0x800u) memcpy((uint8_t *)0x8800u, data + 0x800u, size - 0x800u);
}

// The SGB reads them off the screen
static void send(uint8_t cmd, uint8_t arg) {
    uint8_t pkt[16];
    memset(pkt, 0, sizeof pkt);
    pkt[0] = (uint8_t)((cmd << 3) | 1u);
    pkt[1] = arg;
    LCDC_REG = LCDCF_ON | LCDCF_BG8800 | LCDCF_BG9800 | LCDCF_BGON;
    delay(50);
    sgb_send_packet(pkt);
    delay(100);
}

// The first px columns (from the bar's first square on) of the full bar over the empty one
static void fill_bar(const uint8_t *full, uint8_t px) {
    for (uint8_t row = 0; row < 3u; row++) {
        uint8_t *d = BOX_TILE(row, SBR_BAR_COL);
        uint8_t left = px;
        for (uint8_t col = 0; col < SBR_BAR_COLS; col++) {
            uint8_t m = 0xFFu;
            if (left < 8u) { m = (uint8_t)~(uint8_t)(0xFFu >> left); left = 0; }
            else left -= 8u;
            for (uint8_t i = 0; i < 32u; i++, d++, full++) *d = (*d & (uint8_t)~m) | (*full & m);
        }
    }
}

static void put_coin(uint8_t n, const uint8_t *t) {
    for (uint8_t row = 0; row < 3u; row++, t += 64) memcpy(BOX_TILE(row, SBR_COIN_COL + (n << 1)), t, 64);
}

// Digit (10: %) at x pixels from the box's first square, in its middle row: the font's own colours 1-3
static void put_digit(uint8_t c, uint8_t x) {
    const uint8_t *g = sbr_digits + ((uint16_t)c << 4);
    uint8_t *d = BOX_TILE(1u, x >> 3);
    uint8_t shift = x & 7u;
    for (uint8_t i = 0; i < 8u; i++, d += 2) {
        uint8_t lo = *g++, hi = *g++;
        uint16_t any = (uint16_t)((uint16_t)(uint8_t)(lo | hi) << 8) >> shift;
        uint16_t low = (uint16_t)((uint16_t)lo << 8) >> shift, high = (uint16_t)((uint16_t)hi << 8) >> shift;
        uint8_t a = (uint8_t)(any >> 8), l = (uint8_t)(low >> 8), h = (uint8_t)(high >> 8);
        uint8_t *p = d;
        for (uint8_t side = 0; side < 2u; side++) {
            p[0] = (p[0] & (uint8_t)~a) | l;
            p[1] = (p[1] & (uint8_t)~a) | h;
            p[16] &= (uint8_t)~a;
            p[17] &= (uint8_t)~a;
            a = (uint8_t)any;
            l = (uint8_t)low;
            h = (uint8_t)high;
            p += 32;
        }
    }
}

static uint8_t put_number(uint8_t n, uint8_t x) {
    if (n >= 100u) { put_digit(1, x); x += 8u; n -= 100u; put_digit(n / 10u, x); x += 8u; }
    else if (n >= 10u) { put_digit(n / 10u, x); x += 8u; }
    put_digit(n % 10u, x);
    return x + 8u;
}

// DMG LOOK: the SGB keeps its greys, so it has to cover the GB's screen itself: 2 black, 0 as it is
static void mask(uint8_t mode) {
    uint8_t pkt[16];
    if (sgb_in_level < SGB_DMG_TOTAL) return;
    if (sgb_gap) delay((uint16_t)sgb_gap * 17u);
    memset(pkt, 0, sizeof pkt);
    pkt[0] = (uint8_t)((SGB_MASK_EN << 3) | 1u);
    pkt[1] = mode;
    sgb_send_packet(pkt);
}

static void show(uint8_t level, uint8_t all) {
    uint8_t lcdc = LCDC_REG, bgp = BGP_REG, scx = SCX_REG, scy = SCY_REG, ie = IE_REG, pct, coins = 0;
    if (level == SGB_BORDER_TOTAL) {
        uint16_t sum = 0;
        uint8_t n = NUM_MAIN_LEVELS + NUM_EXTRA_LEVELS;
        for (uint8_t i = 0; i < n; i++) {
            sum += saved_level_progress(level_save_slot[i], 0);
            for (uint8_t c = saved_level_coins(level_save_slot[i]); c; c >>= 1) coins += c & 1u;
        }
        pct = (uint8_t)(sum / n);
    } else {
        pct = saved_level_progress(level_save_slot[level], 0);
        coins = saved_level_coins(level_save_slot[level]);
    }
    if (pct > 100u) pct = 100u;

    IE_REG = ie & TIM_IFLAG;   // the music goes on; no handler changes the screen
    mask(2);
    if (sgb_gap) { delay((uint16_t)sgb_gap * 17u); sgb_gap = 0; }
    display_off();
    uint8_t *map = (uint8_t *)0x9800u, t = 0;
    for (uint8_t y = 0; y < 13u; y++, map += 12u)
        for (uint8_t x = 0; x < 20u; x++) {
            *map++ = t;
            if (++t == 0u) break;
        }
    BGP_REG = 0xE4;
    SCX_REG = SCY_REG = 0;
    if (all) {
        put(sbr_chars, 0x1000u);
        send(SGB_CHR_TRN, 0);
    }
    put(sbr_chars + 0x1000u, 0x1000u);
    fill_bar((level == SGB_BORDER_TOTAL) ? sbr_bar_gold : sbr_bar_lime, 2u + (uint8_t)((uint16_t)pct * 73u / 100u));
    put_digit(10u, put_number(pct, (pct >= 100u) ? 30u : (pct >= 10u) ? 34u : 38u));
    if (level == SGB_BORDER_TOTAL) {
        put_coin(0, sbr_coin);
        put_number(coins, 108u);
    } else {
        for (uint8_t i = 0; i < 3u; i++, coins >>= 1) put_coin(i, (coins & 1u) ? sbr_coin : sbr_no_coin);
    }
    send(SGB_CHR_TRN, 1);
    put(sbr_map, sizeof sbr_map);
    send(SGB_PCT_TRN, 0);
    sgb_gap = 1;       // (the menus' fade in then waits for a VBlank before it changes the shades)
    BGP_REG = 0xFFu;   // the SGB shows the last picture while the LCD is off: black, not the border's tiles
    delay(40);
    mask(0);
    display_off();
    memset((uint8_t *)0x8800u, 0, 0x1400u);
    BGP_REG = bgp;
    SCX_REG = scx;
    SCY_REG = scy;
    LCDC_REG = lcdc;
    IF_REG &= (uint8_t)~(VBL_IFLAG | LCD_IFLAG);
    IE_REG = ie;
}

void sgb_border_load(void) BANKED {
    if (sgb_present || sgb_in_level == SGB_DMG_TOTAL) show(SGB_BORDER_TOTAL, 1);
}

void sgb_border_show(uint8_t level) BANKED {
    if (sgb_in_level >= SGB_DMG_TOTAL) sgb_in_level = (level == SGB_BORDER_TOTAL) ? SGB_DMG_TOTAL : SGB_DMG_LEVEL;
    else if (!sgb_present) return;
    if (sgb_in_level == 1u) sgb_menu_black();   // (again after a level complete: its colours are still on)
    show(level, 0);
}
