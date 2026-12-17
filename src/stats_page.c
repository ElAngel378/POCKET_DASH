#pragma bank 12
// The statistics page (SELECT in the level select, its "i", and in the extra levels' list): the
// settings' hanging table (settings_bg.c). Page 1: the level's attempts, jumps and best runs, page 2:
// all the levels together. LEFT / RIGHT / A change the page, B / SELECT / START leave.

#include "stats.h"
#include "stats_rec.h"
#include "assets.h"
#include "save_manager.h"
#include "settings_bg.h"
#include "furplayer.h"
#include "fade.h"
#include "sgb.h"
#include "sgb_menu.h"
#include "scratch.h"
#include <gb/gb.h>
#include <gb/cgb.h>
#include <string.h>

#define BG_BANK 28            // settings_bg.c
#define FONT_START 0xD0u      // setup_menu_font
void setup_menu_font(void) BANKED;

#define COL0 2u               // the inside of the table
#define COLS 16u
#define PAL_TEXT 2u
#define PAL_NAME 4u           // gold letters on the board (palette 4 is free on this screen)

// WRAM is full (scratch.h): everything in scratch_buf
#define line ((uint8_t *)scratch_buf)                      // a row of tiles
#define digs ((uint8_t *)scratch_buf + 24)
#define buf  ((uint8_t *)scratch_buf + 32)                 // 128 bytes

static uint8_t glyph(char c) {
    if (c >= '0' && c <= '9') return (uint8_t)(FONT_START + 3u + (c - '0'));
    if (c >= 'A' && c <= 'Z') return (uint8_t)(FONT_START + 13u + (c - 'A'));
    if (c == '%') return (uint8_t)(FONT_START + 1u);
    if (c == '/') return (uint8_t)(FONT_START + 2u);
    return 0;   // the board
}

static void put_line(uint8_t y, uint8_t pal) {
    if (_cpu == CGB_TYPE) {
        VBK_REG = 1;
        fill_bkg_rect(COL0, y, COLS, 1, pal);
        VBK_REG = 0;
    }
    set_bkg_tiles(COL0, y, COLS, 1, line);
}

// n characters of s in the middle of row y
static void centred(uint8_t y, const char *s, uint8_t n, uint8_t pal) {
    memset(line, 0, COLS);
    if (n > COLS) n = COLS;
    uint8_t x = (uint8_t)((COLS - n) >> 1);
    while (n--) line[x++] = glyph(*s++);
    put_line(y, pal);
}

// v (and a '%', or "/of") at the right end of the line
static void number(uint32_t v, uint8_t of, uint8_t pct) {
    uint8_t x = COLS;
    if (pct) line[--x] = glyph('%');
    if (of) {
        do { line[--x] = (uint8_t)(FONT_START + 3u + of % 10u); of /= 10u; } while (of);
        line[--x] = glyph('/');
    }
    if (v > 9999999u) v = 9999999u;
    do { line[--x] = (uint8_t)(FONT_START + 3u + (uint8_t)(v % 10u)); v /= 10u; } while (v);
}

static void row(uint8_t y, const char *name, uint32_t v, uint8_t of, uint8_t pct) {
    memset(line, 0, COLS);
    for (uint8_t x = 0; *name; ) line[x++] = glyph(*name++);
    number(v, of, pct);
    put_line(y, PAL_TEXT);
}

static void show_level(uint8_t level) {
    StatsRec r;
    uint8_t slot = level_save_slot[level];
    const char *name = game_levels[level]->name;
    uint8_t len = 0, split, skip = 0;
    while (name[len]) len++;
    // up to two lines: at the space that leaves them the most even
    split = len;
    if (len > COLS) {
        uint8_t best = 0xFF;
        split = COLS;
        for (uint8_t i = 1; i <= COLS && i < len; i++) {
            if (name[i] != ' ') continue;
            uint8_t rest = (uint8_t)(len - i - 1u);
            uint8_t d = (i > rest) ? (uint8_t)(i - rest) : (uint8_t)(rest - i);
            if (rest <= COLS && d < best) { best = d; split = i; skip = 1; }
        }
    }
    // (one line: the lower row, clear of the page number)
    uint8_t two = (split != len);
    centred(5, name, two ? split : 0u, PAL_NAME);
    centred(6, two ? name + split + skip : name, two ? (uint8_t)(len - split - skip) : len, PAL_NAME);
    stats_get(slot, &r);
    row(8, "ATTEMPTS", r.attempts, 0, 0);
    row(10, "JUMPS", r.jumps, 0, 0);
    row(12, "NORMAL", saved_level_progress(slot, 0), 0, 1);
    row(14, "PRACTICE", saved_level_progress(slot, 1), 0, 1);
}

static void show_total(void) {
    StatsRec r;
    uint32_t attempts = 0, jumps = 0;
    uint8_t done = 0, coins = 0;
    for (uint8_t i = 0; i < MAX_LEVELS; i++) {
        uint8_t slot = level_save_slot[i];
        stats_get(slot, &r);
        attempts += r.attempts;
        jumps += r.jumps;
        if (saved_level_progress(slot, 0) >= 100u) done++;
        for (uint8_t c = saved_level_coins(slot); c; c >>= 1) coins += c & 1u;
    }
    centred(5, "", 0, PAL_NAME);
    centred(6, "ALL LEVELS", 10, PAL_NAME);
    row(8, "ATTEMPTS", attempts, 0, 0);
    row(10, "JUMPS", jumps, 0, 0);
    row(12, "COMPLETED", done, MAX_LEVELS, 0);
    row(14, "COINS", coins, 0, 0);
}

static void show(uint8_t page, uint8_t level) {
    if (page) show_total();
    else show_level(level);
    set_bkg_tile_xy(15, 4, (uint8_t)(FONT_START + 4u + page));   // "1/2", the table's top right corner
}

void stats_page(uint8_t level) BANKED {
    static const char title[] = "MY STATS";
    uint8_t i;
    fade_set_black();
    fade_hold = 1;
    HIDE_SPRITES;
    HIDE_WIN;
    SCX_REG = 0;
    SCY_REG = 0;
    fill_bkg_rect(0, 0, 32, 32, 0);
    for (i = 0; i < SETTINGS_BG_TILE_COUNT; i++) {
        fur_copy_banked(buf, settings_bg_tiles + ((uint16_t)i << 4), 16, BG_BANK);
        set_bkg_data(i, 1, buf);
    }
    setup_menu_font();
    for (i = 0; i < SETTINGS_BG_HEIGHT; i++) {
        uint16_t o = (uint16_t)i * 20u;
        fur_copy_banked(buf, settings_bg_map + o, 20, BG_BANK);
        set_bkg_tiles(0, i, 20, 1, buf);
        if (_cpu == CGB_TYPE) {
            fur_copy_banked(buf, settings_bg_attributes + o, 20, BG_BANK);
            VBK_REG = 1;
            set_bkg_tiles(0, i, 20, 1, buf);
            VBK_REG = 0;
        }
    }
    for (i = 0; i < 8u; i++) set_bkg_tile_xy((uint8_t)(6u + i), 3, glyph(title[i]));
    set_bkg_tile_xy(16, 4, glyph('/'));
    set_bkg_tile_xy(17, 4, glyph('2'));
    if (_cpu == CGB_TYPE) {
        palette_color_t *p = (palette_color_t *)buf;
        fur_copy_banked(p, settings_bg_palettes, 64, BG_BANK);
        p[PAL_NAME * 4u] = p[PAL_TEXT * 4u];
        p[PAL_NAME * 4u + 1u] = p[PAL_TEXT * 4u + 1u];
        p[PAL_NAME * 4u + 2u] = RGB8(200, 140, 30);
        p[PAL_NAME * 4u + 3u] = RGB8(255, 220, 60);
        fade_set_bkg_palette(0, 8, p);
    }
    fade_set_dmg_palettes(0xE4, 0xC4, 0xE4);
    sgb_menu(SGB_M_SETTINGS, 0);

    uint8_t page = 0;
    show(0, level);
    SHOW_BKG;
    DISPLAY_ON;
    fade_from_black(2);

    uint8_t prev = joypad();
    while (1) {
        wait_vbl_done();
        sgb_frame();
        uint8_t joy = joypad();
        uint8_t pressed = joy & ~prev;
        prev = joy;
        if (pressed & (J_LEFT | J_RIGHT | J_A)) {
            page ^= 1u;
            show(page, level);
        } else if (pressed & (J_B | J_SELECT | J_START)) {
            break;
        }
    }
    fade_capture_current();
    fade_to_black(2);
}
