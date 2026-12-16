#pragma bank 221

// The menus' Super Game Boy colours. tools/sgb_menus.py makes them and explains how they work.

#include <gb/gb.h>
#include <gb/sgb.h>
#include <string.h>
#include "sgb.h"
#include "sgb_menu.h"
#include "fade.h"
#include "graphics/sgb_menu_data.h"

BANKREF(sgb_menu)

// No room for new variables in WRAM: these are in the CGB shadow palettes, which nothing uses in the
// DMG menus. sgb_in_level: 0 no SGB colours (black), 1 a level, SG_LOADING / SG_SHOWN a menu.
#define SM_ID   (((uint8_t *)shadow_bkg_palettes)[0])
#define SM_ARG  (((uint8_t *)shadow_bkg_palettes)[1])
#define SM_LATE (((uint8_t *)shadow_bkg_palettes)[2])
#define SG_LOADING 2u
#define SG_SHOWN   3u

// Per menu: BGP, OBP0, OBP1, the palettes (4, then 4 at half brightness), the map of the squares
typedef struct { uint8_t bgp, obp0, obp1; uint16_t pal; uint8_t atf; } menu_look_t;
static const menu_look_t looks[] = {
    { 0xE4, 0x1C, 0x38, 0, SA_TITLE },
    { 0xE4, 0x1C, 0x38, 0, SA_BOX },
    { 0xE4, 0x2C, 0x1C, 0, SA_LEVELS },
    { 0x39, 0x30, 0xE4, SP_SETTINGS, SA_SETTINGS },
    { 0x39, 0x30, 0xE4, SP_SETTINGS, SA_WIPE },
    { 0xE4, 0x24, 0xE4, SP_EXTRA, SA_EXTRA },
    { 0x39, 0x04, 0x08, SP_ICON, SA_ICON },
    { 0x39, 0x40, 0xE4, SP_MUSIC, SA_MUSIC0 },
    { 0x39, 0xE4, 0xE4, SP_INTRO, SA_INTRO },
    { 0x39, 0xE0, 0x2C, SP_HOWTO, SA_HOWTO },
    { 0x39, 0x84, 0xB0, SP_CREDITS, SA_CREDITS0 },
};

// PAL_SET: 4 of the SGB's palettes, a map of the squares, the mask off
static void send_set(const uint16_t *p, uint8_t atf) {
    uint8_t pkt[16];
    memset(pkt, 0, sizeof pkt);
    pkt[0] = (SGB_PAL_SET << 3) | 1;
    memcpy(pkt + 1, p, 8);
    pkt[9] = (uint8_t)(0xC0u | atf);
    sgb_send_packet(pkt);
}

static void send_look(uint8_t dim) {
    uint16_t p[4];
    uint8_t id = SM_ID, arg = SM_ARG, atf = looks[id].atf;
    if (id <= SGB_M_BOX) {
        uint16_t k;
        arg &= 127u;
        if (dim || id == SGB_M_BOX) {
            k = (uint16_t)(SP_TITLE_H + (uint8_t)((arg >> 2) * 3u));
            p[2] = SP_BTN + 1u;
        } else {
            k = (uint16_t)(SP_TITLE + (uint8_t)((arg >> 1) * 3u));
            p[2] = SP_BTN;
        }
        p[0] = k;
        p[1] = k + 1u;
        p[3] = (id == SGB_M_BOX) ? SP_BOX : k + 2u;
    } else {
        uint16_t k = looks[id].pal, last = 0;
        if (id == SGB_M_LEVELS) {
            while (arg >= SGB_LEVEL_COLOURS) arg -= SGB_LEVEL_COLOURS;
            k = (dim ? SP_LEVELS_H : SP_LEVELS) + (uint8_t)(arg << 2);
        } else if (id == SGB_M_EXTRA) {
            last = (uint16_t)(SP_PAIRS + arg);
            if (dim) { k += 3u; last += SGB_PAIRS; }
        } else {
            if (id == SGB_M_CREDITS && arg) last = dim ? SP_CREDITS_T + 1u : SP_CREDITS_T;
            if (id == SGB_M_CREDITS || id == SGB_M_MUSIC) atf += arg;
            if (dim) k += 4u;
        }
        for (uint8_t i = 0; i < 4u; i++) p[i] = k + i;
        if (last) p[3] = last;
        if (id == SGB_M_ICON) {
            p[0] = SP_ICON;
            p[1] = SP_ICON_P + arg;
            p[2] = SP_ICON_T + (uint8_t)((arg >= 3u) ? arg - 3u : arg + (SGB_SWATCHES - 3u));
            p[3] = SP_ICON_T + (uint8_t)((arg == SGB_SWATCHES - 1u) ? 0u : arg + 1u);
            if (dim) {         // (no room for all of them at half brightness)
                p[0] = p[1] = SP_ICON + 1u;
                p[2] = p[3] = SP_BLACK;
            }
        }
    }
    send_set(p, atf);
}

// the frames until the SGB takes the next packet
static void wait_gap_vbl(void) {
    while (sgb_gap) { wait_vbl_done(); sgb_gap--; }
}

void sgb_menu(uint8_t m, uint8_t arg) BANKED {
    if (!sgb_present) return;
    SM_ID = m;
    SM_ARG = arg;
    if (sgb_in_level == SG_SHOWN) {
        SM_LATE = 0;
        sgb_pending = 1;
        return;
    }
    sgb_in_level = SG_LOADING;
    sgb_pending = 0;
    fade_set_dmg_palettes(looks[m].bgp, looks[m].obp0, looks[m].obp1);
}

// A change goes out in a frame with the time for it left, or after a few frames
void sgb_menu_update(void) BANKED {
    if (sgb_gap) { sgb_gap--; return; }
    if (!sgb_pending) return;
    // this takes ~47 lines, a music tick ~22 more: with one due meanwhile (the timer: a count is ~2
    // lines) there has to be time for both. The title's loop is the only full one: its colours
    // change every 32 frames and may wait that long
    uint8_t ly = LY_REG, end = 76u;
    if ((uint8_t)(0u - TIMA_REG) < 28u) end = 54u;
    if (ly >= end && ly < 144u && ++SM_LATE < ((SM_ID <= SGB_M_BOX) ? 30u : 12u)) return;
    sgb_pending = 0;
    send_look(0);
}

static void send_black(void) {
    static const uint16_t black[4] = { SP_BLACK, SP_BLACK, SP_BLACK, SP_BLACK };
    uint16_t p[4];
    for (uint8_t i = 0; i < 4u; i++) p[i] = black[i];
    send_set(p, SA_NONE);
}

void sgb_menu_black(void) BANKED {
    if (!sgb_present) return;
    if (sgb_gap) { delay((uint16_t)sgb_gap * 17u); sgb_gap = 0; }
    send_black();
    sgb_pending = 0;
    sgb_in_level = 0;
}

uint8_t sgb_menu_fade_in(void) BANKED {
    if (sgb_in_level != SG_LOADING) return 0;
    wait_gap_vbl();            // (the colours are all black: the shades can change unseen)
    fade_hold = 0;
    fade_restore_dmg_palettes();
    send_look(1);
    wait_gap_vbl();
    send_look(0);
    sgb_in_level = SG_SHOWN;
    return 1;
}

uint8_t sgb_menu_fade_out(void) BANKED {
    if (sgb_in_level != SG_SHOWN) return 0;
    wait_gap_vbl();
    if (SM_ID != SGB_M_BOX) {  // (that one is at half brightness)
        send_look(1);
        wait_gap_vbl();
    }
    send_black();
    wait_gap_vbl();            // black on the screen before the shades change
    sgb_pending = 0;
    sgb_in_level = 0;
    fade_set_black();
    return 1;
}

uint8_t sgb_faces(const uint8_t *diff, uint8_t n, uint8_t *body) BANKED {
    uint8_t best = 0xFF, pick = 0;
    for (uint8_t p = 0; p < SGB_PAIRS; p++) {
        uint8_t off = 0;
        for (uint8_t i = 0; i < n; i++) {
            const uint8_t *f = class_far[face_class[diff[i]]];
            uint8_t a = f[face_pairs[p][0]], b = f[face_pairs[p][1]];
            off += (a < b) ? a : b;
        }
        if (off < best) { best = off; pick = p; }
    }
    for (uint8_t i = 0; i < n; i++) {
        const uint8_t *f = class_far[face_class[diff[i]]];
        body[i] = (f[face_pairs[pick][0]] <= f[face_pairs[pick][1]]) ? 1u : 2u;
    }
    return pick;
}

void sgb_fix_tiles(uint8_t first, uint8_t n, uint8_t how) BANKED {
    uint8_t t[16];
    for (; n; n--, first++) {
        get_bkg_data(first, 1, t);
        for (uint8_t i = 0; i < 16u; i += 2u) {
            uint8_t lo = t[i], hi = t[i + 1u];
            if (how == SGB_T_3TO2) lo &= (uint8_t)~hi;
            else if (how == SGB_T_2TO3) lo |= hi;
            else lo = hi = lo & hi;   // SGB_T_ONLY3
            t[i] = lo;
            t[i + 1u] = hi;
        }
        set_bkg_data(first, 1, t);
    }
}

// Seven squares, each with a round swatch on black: the colour numbers 0..2 of the squares' palettes,
// the middle one (the colour chosen) 2
void sgb_swatches(uint8_t first, uint8_t x, uint8_t y) BANKED {
    static const uint8_t round[8] = { 0x00, 0x3C, 0x7E, 0x7E, 0x7E, 0x7E, 0x3C, 0x00 };
    uint8_t t[16];
    for (uint8_t c = 0; c < 3u; c++) {
        for (uint8_t i = 0; i < 8u; i++) {
            uint8_t in = round[i], out = (uint8_t)~in;
            t[i << 1] = (c == 1u) ? 0xFFu : out;
            t[(i << 1) + 1u] = (c == 2u) ? 0xFFu : out;
        }
        set_bkg_data(first + c, 1, t);
        set_bkg_tile_xy(x + c, y, first + c);
        set_bkg_tile_xy(x + 4u + c, y, first + c);
    }
    set_bkg_tile_xy(x + 3u, y, first + 2u);
}

// The SGB reads 4 KB off the screen: the picture's first 256 tiles, shown in order
static void transfer(uint8_t cmd, const uint8_t *data, uint16_t size) {
    uint8_t pkt[16];
    DISPLAY_OFF;
    vmemset((uint8_t *)0x8800u, 0, 0x1000u);
    vmemcpy((uint8_t *)0x9000u, data, (size > 0x800u) ? 0x800u : size);
    if (size > 0x800u) vmemcpy((uint8_t *)0x8800u, data + 0x800u, size - 0x800u);
    memset(pkt, 0, sizeof pkt);
    pkt[0] = (uint8_t)((cmd << 3) | 1u);
    LCDC_REG = LCDCF_ON | LCDCF_BG8800 | LCDCF_BG9800 | LCDCF_BGON;
    delay(100);
    sgb_send_packet(pkt);
    delay(120);
}

void sgb_menu_load(void) BANKED {
    uint8_t pkt[16], t = 0, lcdc = LCDC_REG, bgp = BGP_REG;
    memset(pkt, 0, sizeof pkt);
    pkt[0] = (SGB_MASK_EN << 3) | 1;
    pkt[1] = 1;                // the screen stays as it is meanwhile
    delay(70);
    sgb_send_packet(pkt);
    delay(100);
    if (LCDC_REG & LCDCF_ON) display_off();
    uint8_t *map = (uint8_t *)0x9800u;
    for (uint8_t y = 0; y < 18u; y++, map += 12u)
        for (uint8_t x = 0; x < 20u; x++) *map++ = t++;
    BGP_REG = 0xE4;
    SCX_REG = SCY_REG = 0;
    transfer(SGB_PAL_TRN, (const uint8_t *)sgb_pals, sizeof sgb_pals);
    display_off();
    transfer(SGB_ATTR_TRN, sgb_atfs, sizeof sgb_atfs);
    BGP_REG = 0xFF;
    sgb_gap = 0;
    send_black();              // (and the mask off)
    delay(100);
    sgb_gap = 0;
    display_off();
    vmemset((uint8_t *)0x8800u, 0, 0x1400u);
    BGP_REG = bgp;
    LCDC_REG = lcdc;
}
