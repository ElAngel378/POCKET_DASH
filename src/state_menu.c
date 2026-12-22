#pragma bank 29

#include "states.h"
#include "scratch.h"
#include "fade.h"
#include "gameplay.h"
#include "assets.h"

extern uint8_t selected;   // main.c: the level of the level selects
#include "rainbow.h"
#include "sgb.h"
#include "sgb_menu.h"
#include "sgb_art.h"
#include "logo.h"
#include "bg_parallax.h"
#include "settings.h"
#include "title_buttons.h"
#include "cube_icon_frames.h"
#include "icon_catalog.h"
#include "mini_cube_frames.h"
#include "menu_icon_cut.h"
void help_load_tiles(uint8_t dst, uint8_t what) BANKED;   // pause_button_tiles.c
void help_load_dmg_icons(uint8_t dst) BANKED;             // famidash_sprite_tiles.c
extern const uint16_t gbc_sprite_palettes[32];           // gbc_palettes.c (bank 0)
#include "sample_player.h"
#include "music.h"
#include "furnace_songs.h"
#include <gb/gb.h>
#include <gb/cgb.h>
#include <string.h>

// CGB: the menu BG never scrolls. The sky is the parallax pattern (VBlank handler) and the
// ground strip scrolls by rewriting its map rows. DMG: the sky scrolls with SCX between two
// scanline interrupts.
//
// Big buttons (icon / play / wrench), from tools/gen_title_buttons.py. Three side by side
// would be more than 10 sprites on a line, so on CGB each is a BG core plus 8x8 sprites for
// the rest (the sky shows through). Every CGB sprite here is 8x8, so the menu cube can jump
// past the big buttons (at most 9 sprites on a line).
// DMG: PLAY is 8x16 sprites; the side buttons are BG tiles blended with the sky for each of
// the 64 SCX values (tables in ROM), double buffered.

// Set to 1 to easily re-enable the version label in the bottom-right corner
#define SHOW_MENU_VERSION_LABEL 0

// Menu selections
#define SEL_PLAY     0
#define SEL_MUSIC    1
#define SEL_SETTINGS 2
#define SEL_ICON     3
#define SEL_WRENCH   4
#define SEL_HELP     5   // the ? on the ground: Credits / How to play
#define SEL_POPUP    0xFFu   // update_menu_sprites: the help box is open (no ground buttons, no cursor)

#define HELP_BTN_TILE 16   // sprite tiles 16..19: the ? button (free on the title)

// Back on the title from the help box's screens: the cursor on the ?. Two bytes at the end of
// scratch_buf (past the icon's state; no new statics: the stack), read and cleared on entry.
#define MENU_AT_HELP_0 scratch_buf[SCRATCH_SIZE - 2u]
#define MENU_AT_HELP_1 scratch_buf[SCRATCH_SIZE - 1u]
#define MENU_AT_HELP_SET() do { MENU_AT_HELP_0 = 0x5Cu; MENU_AT_HELP_1 = 0xA7u; } while (0)

#define MENU_BTN_PAL 5   // CGB: music and settings share a big button rim palette (lime, black, yellow)

// A random icon (cube, ship, ball, UFO) crosses the screen behind the buttons (GDA's title screen).
// CGB: 8x8 sprites, cut where the buttons' BG centres are (the rims are sprites drawn on top).
// DMG: 8x16 sprites (a column of the image each), cut wherever the big buttons have pixels
// (menu_icon_cut.c): PLAY is sprites too and a DMG sprite further left is drawn on top whatever its slot.
#define MC_OAM     36    // OAM 36..39: behind the other sprites (a lower slot is drawn on top on CGB)
// sprite tiles MC_TILE.. +3 / +4.. +7, double buffered. DMG: BG and sprites share tiles 0..127
// (sky 53..100): 101..127 are free there
#define MC_TILE    ((_cpu == CGB_TYPE) ? 52u : 104u)
#define MC_PAL     3
#define MC_REST_Y  104   // screen y of the icon standing on the ground
#define MC_REST_Y_MINI 109  // (of the player box: the mini image is drawn 3 px lower, 8 tall)
#define MC_TOP_Y   16    // the ship and the UFO fly no higher (below the logo)
#define MC_START_X (-17) // off the left edge
#define MC_CUT_ABOVE 41  // icon y from which it can touch the buttons' BG centres
#define MC_CUT_BELOW 80  // (map rows 7..9, lines 56..79; the icon is 16 lines tall)
#define CR_ROWS    8     // credits: the text band, map rows 0..7 (lines 0..63)
#define CR_TOP_Y   (CR_ROWS * 8)   // the ship and the UFO fly no higher there

// The icon's state: in scratch_buf, after the 64 bytes the ground buttons' tiles are built in (WRAM
// is full: a few dozen more bytes of globals run the stack into them)
typedef struct {
    uint8_t solid[18][3];        // map cells that are BG centres of the big buttons (a bit per column)
    uint8_t art_ram[64 + 15];    // art with the cut, for the GDMA: 16 byte aligned
    uint8_t *art;
    const uint8_t *src;          // the first image of this look, in ROM bank bank
    uint8_t bank, seed, mode;    // mode: MODE_CUBE .. MODE_UFO
    int16_t x;                   // screen x of the left edge
    uint16_t acc, speed, y;      // y: 8.8
    int16_t vy;
    uint8_t on_ground, frame, timer;   // frame / timer: as the player's anim_*
    uint8_t hold;                // ship: the button held
    uint8_t tilt;                // ship / UFO: the image shown, eased towards the flight direction
    uint8_t front;               // sprite tile buffer shown
    uint8_t art_id;              // image in it, 0xFF: none
    uint8_t art_cut;             // it has pixels cut out, for the position it was drawn at
    uint8_t wait;                // frames left before the next icon comes in
    uint8_t mini;                // the mini size: one 8x8 sprite
    uint8_t no_flip;             // a cube icon never drawn flipped (CUBE_NO_FLIP)
    uint16_t rest;               // y on the ground (8.8)
    uint8_t credits;             // the credits screen: no buttons to cut around, the text band above
    uint8_t page_mode;           // credits: the page's game mode (| 0x80: mini)
    uint8_t jump_d;              // credits cube: jumps when a spike's middle is this close (px)
    uint8_t sp_x[2];             // credits: ground spikes, screen x + 24 (0: none)
    uint8_t sp_timer;            // frames before the next spike may come
    uint8_t sp_up;               // bit i: spike i hangs from the text band (ship, ball pages);
                                 // bit 2: the next one hangs
    // What the next update draws (the copy into the buffer not shown takes a frame: the sprites
    // keep to the same frame as their art, or the cut would be a frame off the buttons)
    uint8_t q_valid, q_copied, q_id, q_flip, q_cut, q_y;
    int16_t q_x;
} mc_state_t;
typedef char mc_state_fits[(sizeof(mc_state_t) <= SCRATCH_SIZE - 64u - 2u) ? 1 : -1];   // (2: MENU_AT_HELP)
#define mc_s (*(mc_state_t *)(scratch_buf + 64u))
#define mc_solid mc_s.solid
#define mc_art mc_s.art
#define mc_src mc_s.src
#define mc_bank mc_s.bank
#define mc_seed mc_s.seed
#define mc_mode mc_s.mode
#define mc_x mc_s.x
#define mc_acc mc_s.acc
#define mc_speed mc_s.speed
#define mc_y mc_s.y
#define mc_vy mc_s.vy
#define mc_on_ground mc_s.on_ground
#define mc_frame mc_s.frame
#define mc_timer mc_s.timer
#define mc_hold mc_s.hold
#define mc_tilt mc_s.tilt
#define mc_front mc_s.front
#define mc_art_id mc_s.art_id
#define mc_art_cut mc_s.art_cut
#define mc_wait mc_s.wait
#define mc_mini mc_s.mini
#define mc_rest mc_s.rest
#define mc_credits mc_s.credits
#define mc_q_valid mc_s.q_valid
#define mc_q_copied mc_s.q_copied
#define mc_q_id mc_s.q_id
#define mc_q_flip mc_s.q_flip
#define mc_q_cut mc_s.q_cut
#define mc_q_y mc_s.q_y
#define mc_q_x mc_s.q_x

static uint8_t tb_cgb_place(uint8_t slot) __nonbanked;

static void update_menu_sprites(uint8_t sel) {
    // The ground buttons (16x16): music, settings, ? (screen x 40, 72, 104: centred), 2 px higher
    // when selected. Hidden while the help box is open (SEL_POPUP): it covers the ground.
    static const uint8_t gb_tile[3] = { 22, 28, HELP_BTN_TILE };
    static const uint8_t gb_sel[3] = { SEL_MUSIC, SEL_SETTINGS, SEL_HELP };
    uint8_t gy[3];
    for (uint8_t b = 0; b < 3; b++)
        gy[b] = (sel == SEL_POPUP) ? 0u : sgb_present ? 144u : (sel == gb_sel[b]) ? 138u : 140u;   // screen y 122 / 124
#define GB_X(b) ((uint8_t)(48u + ((b) << 5)))   // OAM x

    uint8_t slot;
    if (_cpu == CGB_TYPE) {
        slot = 0;
        for (uint8_t b = 0; b < 3; b++) {
            uint8_t x = GB_X(b), y = gy[b], t = gb_tile[b];
            for (uint8_t i = 0; i < 4; i++, slot++) {   // top and bottom of the left, then right column
                set_sprite_tile(slot, (uint8_t)(t + i));
                move_sprite(slot, (uint8_t)(x + ((i & 2u) << 2)), y ? (uint8_t)(y + ((i & 1u) << 3)) : 0u);
                set_sprite_prop(slot, MENU_BTN_PAL);
            }
        }
        slot = tb_cgb_place(slot);
    } else {
        // Play button sprites (OAM 4..11) - centered at Screen X = 64..96 (OAM X = 72)
        uint8_t bx = 72;
        uint8_t by = sgb_present ? 160 : 68;   // Screen Y = 52 (the big buttons do not move when selected; SGB: BG tiles)
        for (uint8_t c = 0; c < 4; c++) {
            set_sprite_tile(4 + 2 * c, 4 * c);     move_sprite(4 + 2 * c, bx + 8 * c, by);      set_sprite_prop(4 + 2 * c, 0);
            set_sprite_tile(5 + 2 * c, 4 * c + 2); move_sprite(5 + 2 * c, bx + 8 * c, by + 16); set_sprite_prop(5 + 2 * c, 0);
        }
        // ground buttons: OAM 0..3 (music, settings), 12..13 (?)
        for (uint8_t b = 0; b < 3; b++) {
            uint8_t s0 = (b < 2u) ? (uint8_t)(b << 1) : 12u;
            set_sprite_tile(s0, gb_tile[b]);              move_sprite(s0, GB_X(b), gy[b]);              set_sprite_prop(s0, 0);
            set_sprite_tile(s0 + 1u, (uint8_t)(gb_tile[b] + 2u)); move_sprite(s0 + 1u, (uint8_t)(GB_X(b) + 8u), gy[b]); set_sprite_prop(s0 + 1u, 0);
        }
        slot = 14;
    }

    // Select arrow cursor (tile 26) on top of the selected button, pointing down. Last in OAM:
    // on a line with too many sprites, the one dropped is the cursor, where it has no pixels.
    uint8_t prop_c = (_cpu == CGB_TYPE) ? 4 : 0;
    uint8_t cx, cy = TB_CURSOR_Y + 16;
    switch (sel) {
        case SEL_PLAY:     cx = TB_PLAY_CURSOR_X + 8; break;
        case SEL_ICON:     cx = TB_ICON_CURSOR_X + 8; break;
        case SEL_WRENCH:   cx = (uint8_t)(TB_WRENCH_CURSOR_X + 8); break;
        case SEL_MUSIC:    cx = GB_X(0) + 4; cy = gy[0] - 9; break;
        case SEL_SETTINGS: cx = GB_X(1) + 4; cy = gy[1] - 9; break;
        case SEL_HELP:     cx = GB_X(2) + 4; cy = gy[2] - 9; break;
        default:           cx = 0; cy = 0; break;   // SEL_POPUP
    }
    set_sprite_tile(slot, 26);
    set_sprite_prop(slot, prop_c);
    move_sprite(slot, cx, cy);

    for (uint8_t s = slot + 1; s < MC_OAM; s++) hide_sprite(s);
}

// This file lives in a switchable ROM bank, so everything that switches ROM
// banks (to read tile data from other banks) must run from bank 0: __nonbanked.
extern const uint8_t menu_ground_tiles[];
BANKREF_EXTERN(menu_bg)
extern const unsigned char playbutton[];
BANKREF_EXTERN(playbutton)

// Ground strip: menu_ground.png, 3 tile rows (screen y 120..143). Per row: a 64px period
// of start tile, 6 uniform tiles, end tile. See build_ground_variants().
#define GROUND_ROW            15
#define GROUND_ROWS           3
#define GROUND_PERIOD         64
#define GROUND_SPEED          3
#define GROUND_TILE_BASE      1    // VRAM tiles 1..48, 16 per row
#define GROUND_TILES_PER_ROW  16
#define GROUND_TILE_COUNT     9

// menu_ground_tiles, copied out of its bank: only while the ground tiles are built (scratch.h)
#define ground_src scratch_buf

static void menu_load_bg_gfx(void) __nonbanked {
    uint8_t prev_bank = _current_bank;
    SWITCH_ROM(BANK(menu_bg));
    for (uint8_t i = 0; i < GROUND_TILE_COUNT * 16; i++) ground_src[i] = menu_ground_tiles[i];

    // Load logo tiles from BANK(logo)
    SWITCH_ROM(BANK(logo));
    set_bkg_data(LOGO_TILE_START, LOGO_TILE_COUNT, logo_tiles);
    SWITCH_ROM(prev_bank);
}

// The ground is a flat strip with one 8px wide "pillar" every 64px. A pillar at any pixel
// position is a pair of tiles per row (the left one holds the pillar's first 8-o pixels,
// the right one the rest), so all 8 offsets o are loaded once and the strip scrolls by
// choosing tiles in the map. Per row: uniform, L(o) for o = 0..7, R(o) for o = 1..7.
#define GROUND_UNIFORM(k)  ((uint8_t)(GROUND_TILE_BASE + (k) * GROUND_TILES_PER_ROW))
#define GROUND_LEFT(k, o)  ((uint8_t)(GROUND_UNIFORM(k) + 1 + (o)))
#define GROUND_RIGHT(k, o) ((uint8_t)(GROUND_UNIFORM(k) + 8 + (o)))

static void build_ground_variants(void) {
    for (uint8_t k = 0; k < GROUND_ROWS; k++) {
        const uint8_t *st = &ground_src[k * 3 * 16];   // tile at the start of the period
        const uint8_t *un = st + 16;                   // uniform middle tile
        const uint8_t *en = st + 32;                   // tile at the end of the period
        set_bkg_data(GROUND_UNIFORM(k), 1, un);
        for (uint8_t o = 0; o < 8; o++) {
            uint8_t left[16], right[16];
            for (uint8_t i = 0; i < 16; i++) {         // bytes alternate between the 2 bit planes
                // the pillar: last 5 pixels of the end tile + first 3 of the start tile
                uint8_t pillar = (uint8_t)(((en[i] & 0x1F) << 3) | (st[i] >> 5));
                uint16_t w = ((uint16_t)un[i] << 8) | un[i];
                w = (w & ~(0xFF00u >> o)) | (((uint16_t)pillar << 8) >> o);
                left[i] = (uint8_t)(w >> 8);
                right[i] = (uint8_t)w;
            }
            set_bkg_data(GROUND_LEFT(k, o), 1, left);
            if (o) set_bkg_data(GROUND_RIGHT(k, o), 1, right);
        }
    }
}

// phase = screen x of the first pillar's left edge (pillars are GROUND_PERIOD apart)
static void ground_rows_hblank(uint8_t phase) __nonbanked;
#define GROUND_NEXT 0x80u   // SGB title, with the phase: into the map shown next
BANKREF_EXTERN(menu_ground_map)
extern const uint8_t menu_ground_map[];   // [phase][row][32]: tools/gen_menu_ground.py
BANKREF_EXTERN(menu_ground_map_sgb)
extern const uint8_t menu_ground_map_sgb[];   // the SGB title's: no pillars behind the small buttons

// The 3 rows are written whole (32 columns, contiguous in the map): on DMG with the fast HBlank
// copy (set_bkg_tiles waits on STAT per byte: ~66 scanlines for these 60 bytes). Columns 20..31
// are never seen on the ground lines (SCX 0 there).
static void draw_ground(uint8_t phase) {
    if (_cpu != CGB_TYPE && (LCDC_REG & LCDCF_ON)) {
        ground_rows_hblank(phase);   // the rows worked out offline (this took ~24 lines of a DMG frame)
        return;
    }
    // A row at a time, the 20 visible columns: the 3 x 32 byte array this was built in was the
    // deepest stack use in the game (the music interrupt on top of it came within 22 bytes of
    // the variables, 2026-11-13)
    uint8_t row[20];
    for (uint8_t k = 0; k < GROUND_ROWS; k++) {
        memset(row, GROUND_UNIFORM(k), 20);
        for (uint8_t j = 0; j < 3; j++) {
            int16_t xl = (int16_t)phase + (int16_t)(j * GROUND_PERIOD) - 8;
            int8_t tx = (int8_t)(xl >> 3);
            uint8_t o = (uint8_t)xl & 7;
            if (tx >= 0 && tx < 20) row[tx] = GROUND_LEFT(k, o);
            if (o && tx + 1 >= 0 && tx + 1 < 20) row[tx + 1] = GROUND_RIGHT(k, o);
        }
        set_bkg_tiles(0, (uint8_t)(GROUND_ROW + k), 20, 1, row);
    }
}

// DMG sky: the gameplay parallax block pattern (phase 0, 48 tiles, 8 tiles = 64px period),
// loaded into bank 0 VRAM and scrolled with SCX by a scanline (LYC) interrupt, the same
// look as the CGB menu. Rows 0..1 (logo) and the ground strip are drawn at SCX 0.
#define DMG_SKY_TILE   53
#define DMG_SKY_PERIOD 64
static volatile uint8_t menu_sky_scx;

// The interrupt comes a few lines early and waits for the line itself: the timer interrupt's entry
// (~3 lines before a music tick lets this one in, main.c) can no longer make the split land late.
#define MENU_LYC_TOP 12u   // the sky, from line 16
static void menu_stat_isr(void) __nonbanked {
    if (LYC_REG == MENU_LYC_TOP) {
        while (LY_REG < 16u);
        SCX_REG = menu_sky_scx;
        LYC_REG = 119;
    } else {
        while (LY_REG < 120u);
        SCX_REG = 0;
        LYC_REG = 255;
    }
}

static void menu_load_dmg_sky_tiles(void) __nonbanked {
    uint8_t prev_bank = _current_bank;
    SWITCH_ROM(BANK(bg_parallax_data_0));
    // the CGB stripes (colour 3, tools/stripe_parallax.py) back into the body colour 2
    const uint8_t *src = bg_parallax_phases_0[0];
    uint8_t row[16];
    for (uint8_t t = 0; t < BG_PARALLAX_NUM_TILES; t++, src += 16) {
        for (uint8_t i = 0; i < 16; i += 2) { row[i] = (uint8_t)(src[i] & ~src[i + 1]); row[i + 1] = src[i + 1]; }
        set_bkg_data((uint8_t)(DMG_SKY_TILE + t), 1, row);
    }
    SWITCH_ROM(prev_bank);
}

// Sky rows 2..14: the gameplay parallax pattern (48 tiles, tile row offsets 0/16/32,
// 8 tiles wide): VRAM bank 1 on CGB, bank 0 at DMG_SKY_TILE on DMG.
static void draw_sky(void) {
    uint8_t tiles[32];
    if (_cpu == CGB_TYPE && setting_show_bg_enabled) {
        static const uint8_t row_to_ty0[3] = { 0, 16, 32 };
        for (uint8_t ty = 2; ty < GROUND_ROW; ty++) {
            uint8_t ty0 = (uint8_t)(row_to_ty0[(ty >> 1) % 3] + ((ty & 1) << 3));
            for (uint8_t x = 0; x < 20; x++) tiles[x] = (uint8_t)(ty0 + (x & 7));
            VBK_REG = 0;
            set_bkg_tiles(0, ty, 20, 1, tiles);
        }
        VBK_REG = 1;
        fill_bkg_rect(0, 2, 20, GROUND_ROW - 2, 0x0B);   // bank 1, palette 3
        VBK_REG = 0;
    } else if (_cpu == CGB_TYPE) {
        VBK_REG = 1;
        fill_bkg_rect(0, 2, 20, GROUND_ROW - 2, 3);      // plain sky colour (palette 3)
        VBK_REG = 0;
    } else if (setting_show_bg_enabled) {
        static const uint8_t row_to_ty0[3] = { 0, 16, 32 };
        menu_load_dmg_sky_tiles();
        for (uint8_t ty = 2; ty < GROUND_ROW; ty++) {
            uint8_t ty0 = (uint8_t)(DMG_SKY_TILE + row_to_ty0[(ty >> 1) % 3] + ((ty & 1) << 3));
            for (uint8_t x = 0; x < 32; x++) tiles[x] = (uint8_t)(ty0 + (x & 7));   // all 32 columns: SCX scrolls
            set_bkg_tiles(0, ty, 32, 1, tiles);
        }
    }
}

// CGB: the sky's parallax GDMA (~3.4 lines) with the display on: only in a VBlank with time left
// for it. A music tick running into VBlank can wake the main code as late as line 152: most of
// the tiles were lost then (scrambled bricks through the fade-in).
static void sky_upload(uint8_t phase) {
    for (;;) {
        wait_vbl_done();
        disable_interrupts();   // no music tick between the check and the GDMA
        uint8_t ly = LY_REG;
        if (!(LCDC_REG & LCDCF_ON) || (ly >= 144u && ly <= 149u)) break;
        enable_interrupts();
    }
    set_bg_parallax_phase(phase);
    enable_interrupts();
}

static void menu_load_playbutton_gfx(void) __nonbanked {
    uint8_t prev_bank = _current_bank;
    SWITCH_ROM(BANK(playbutton));
    set_sprite_data(0, 16, &playbutton[16]);
    SWITCH_ROM(prev_bank);
}

// big buttons (generated data)
// Sky tile row offset of map row ty (draw_sky's pattern: 3 tile pairs, 16 tiles apart). A table:
// the __nonbanked functions below switch ROM banks and cannot call into this one.
static uint8_t sky_ty0_ram[18];
#define sky_ty0(ty) (sky_ty0_ram[(ty)])
static void sky_ty0_init(void) {
    for (uint8_t ty = 0; ty < 18; ty++)
        sky_ty0_ram[ty] = (uint8_t)((((ty >> 1) % 3) << 4) + ((ty & 1) << 3));
}

// CGB: place the rim sprites of the three big buttons from OAM slot `slot`, returns the next free slot
static uint8_t tb_cgb_place(uint8_t slot) __nonbanked {
    uint8_t prev_bank = _current_bank;
    SWITCH_ROM(BANK(title_buttons));
    for (uint8_t b = 0; b < 3; b++) {
        const uint8_t *e = tb_groups[b].spr;
        for (uint8_t i = tb_groups[b].nspr; i; i--, e += 4, slot++) {
            shadow_OAM[slot].y = e[0];
            shadow_OAM[slot].x = e[1];
            shadow_OAM[slot].tile = e[2];
            shadow_OAM[slot].prop = e[3];
        }
    }
    SWITCH_ROM(prev_bank);
    return slot;
}

// CGB: the BG core cells of the big buttons (tile in VRAM bank 0's map, attribute in bank 1's)
static void tb_cgb_cores(void) __nonbanked {
    uint8_t prev_bank = _current_bank;
    SWITCH_ROM(BANK(title_buttons));
    for (uint8_t b = 0; b < 3; b++) {
        const uint8_t *e = tb_groups[b].core;
        for (uint8_t i = tb_groups[b].ncore; i; i--, e += 4) {
            mc_solid[e[1]][e[0] >> 3] |= (uint8_t)(1u << (e[0] & 7u));
            VBK_REG = 1; set_bkg_tile_xy(e[0], e[1], e[3]);
            VBK_REG = 0; set_bkg_tile_xy(e[0], e[1], e[2]);
        }
    }
    SWITCH_ROM(prev_bank);
}

static palette_color_t tb_obj_pals_ram[TB_OBJ_PAL_COUNT * 4];
static palette_color_t tb_core_pals_ram[TB_CORE_PAL_COUNT * 4];

static void tb_cgb_load_gfx(void) __nonbanked {
    uint8_t prev_bank = _current_bank;
    SWITCH_ROM(BANK(title_buttons));
    set_sprite_data(TB_OBJ_TILE_BASE, TB_OBJ_TILE_COUNT, tb_obj_tiles);
    VBK_REG = 1;
    set_bkg_data(TB_CORE_TILE_BASE, TB_CORE_TILE_COUNT, tb_core_tiles);
    VBK_REG = 0;
    for (uint8_t i = 0; i < TB_OBJ_PAL_COUNT * 4; i++) tb_obj_pals_ram[i] = tb_obj_palettes[i];
    for (uint8_t i = 0; i < TB_CORE_PAL_COUNT * 4; i++) tb_core_pals_ram[i] = tb_core_palettes[i];
    SWITCH_ROM(prev_bank);
}

// DMG side buttons: TB_DMG_TILES tiles per side, 2 buffers (the one not shown is filled with the
// next scroll position while the sky waits its 2 frames)
static const uint8_t *tb_dmg_src[4];   // [side * 2 + half]: SCX 0..31, 32..63
static uint8_t tb_dmg_bank[4];
static uint8_t tb_dmg_left_ram[2], tb_dmg_row0_ram[2];
static uint8_t dmg_buf;            // buffer shown
static uint8_t dmg_scx;            // SCX the shown tiles are for
extern uint8_t play_div;   // sample_player.c: DIV at the last refill
#define VOICE_END 118u     // the line the title's sky copy has to be done by while the menu voice plays
static volatile uint8_t dmg_prep;  // 8-byte bursts (of TB_DMG_BURSTS) of scroll position dmg_scx + 1 copied into the other buffer
static uint8_t dmg_wait;           // VBlanks since the last scroll step
#define TB_DMG_SIDE_BURSTS (TB_DMG_TILES * 2u)   // 2 a tile
#define TB_DMG_BURSTS (2u * TB_DMG_SIDE_BURSTS)
static uint8_t dmg_c0[2];          // first map column shown per side (0xFF: none)

static void tb_dmg_init(void) __nonbanked {
    uint8_t prev_bank = _current_bank;
    tb_dmg_src[0] = tb_dmg_icon_0;   tb_dmg_bank[0] = BANK(tb_dmg_icon_0);
    tb_dmg_src[1] = tb_dmg_icon_1;   tb_dmg_bank[1] = BANK(tb_dmg_icon_1);
    tb_dmg_src[2] = tb_dmg_wrench_0; tb_dmg_bank[2] = BANK(tb_dmg_wrench_0);
    tb_dmg_src[3] = tb_dmg_wrench_1; tb_dmg_bank[3] = BANK(tb_dmg_wrench_1);
    SWITCH_ROM(BANK(title_buttons));
    for (uint8_t i = 0; i < 2; i++) { tb_dmg_left_ram[i] = tb_dmg_left[i]; tb_dmg_row0_ram[i] = tb_dmg_row0[i]; }
    SWITCH_ROM(prev_bank);
    dmg_buf = 1;
    dmg_c0[0] = dmg_c0[1] = 0xFF;
}

// VRAM copy with the display on, 8 bytes per HBlank: set_bkg_data waits on STAT before every byte
// and copying a side per frame with it made the DMG menu miss every other VBlank (30 fps).
// Waits for mode 3 with interrupts on, then (interrupts off) for its end and copies 8 bytes:
// 41 M-cycles + ~9 for noticing the mode change, inside HBlank + the next line's OAM scan (VRAM
// is free in both). That is >= 55 M-cycles on the menu's lines, which have at most ~5 sprites
// (a line with 10 sprites can cut HBlank to 21). An interrupt between the two waits makes it
// miss the mode 3 start: then it waits for the next line.
static const uint8_t *hb_src;
static uint8_t *hb_dst;
static uint8_t hb_bursts;    // 8-byte bursts, 1..255
static void tb_hblank_copy(void) __naked __nonbanked {   // (called with a data bank switched in)
    __asm
        ld      hl, #_hb_src
        ld      a, (hl+)
        ld      h, (hl)
        ld      l, a                    ; hl = src
        ld      a, (_hb_dst)
        ld      e, a
        ld      a, (_hb_dst + 1)
        ld      d, a                    ; de = dst
        ld      a, (_hb_bursts)
        ld      b, a
    1$:
        ldh     a, (_STAT_REG + 0)      ; mode 3 (interrupts on)
        and     a, #3
        cp      a, #3
        jr      NZ, 1$
        di
        ldh     a, (_STAT_REG + 0)
        and     a, #3
        cp      a, #3
        jr      Z, 2$
        ei                              ; mode 3 is over already (an interrupt): next line
        jr      1$
    2$:
        ldh     a, (_STAT_REG + 0)      ; until HBlank
        and     a, #3
        cp      a, #3
        jr      Z, 2$
        .rept 7                         ; (dst is 8-byte aligned: e only wraps on the 8th)
        ld      a, (hl+)
        ld      (de), a
        inc     e
        .endm
        ld      a, (hl+)
        ld      (de), a
        inc     de
        ei
        dec     b
        jr      NZ, 1$
        ret
    __endasm;
}

static void ground_rows_hblank(uint8_t phase) __nonbanked {
    uint8_t prev_bank = _current_bank;
    const uint8_t *map = menu_ground_map;
    uint8_t bank = BANK(menu_ground_map);
    if (sgb_present && !mc_credits) { map = menu_ground_map_sgb; bank = BANK(menu_ground_map_sgb); }
    SWITCH_ROM(bank);
    // the map shown (SGB title: two, sgb_title_sky), or with GROUND_NEXT the other one
    uint8_t second = LCDC_REG & LCDCF_BG9C00;
    if (phase & GROUND_NEXT) { phase &= (uint8_t)~GROUND_NEXT; second ^= LCDCF_BG9C00; }
    hb_src = map + (uint16_t)phase * (GROUND_ROWS * 32u);
    hb_dst = second ? (uint8_t *)(0x9CC0u + GROUND_ROW * 32u) : (uint8_t *)(0x9800u + GROUND_ROW * 32u);
    for (uint8_t k = GROUND_ROWS; k; k--) {   // (24 of a row's 32 cells: 20 are seen)
        hb_bursts = 3;
        tb_hblank_copy();
        hb_src += 32;
        hb_dst += 32;
    }
    SWITCH_ROM(prev_bank);
}

// n 8-byte bursts of the sides' tiles (icon, then wrench) for scroll position scx into buffer buf,
// from burst first on, all of one side: n lines and ~4 to set up
static void tb_dmg_copy(uint8_t first, uint8_t n, uint8_t scx, uint8_t buf) __nonbanked {
    uint8_t side = 0;
    if (first >= TB_DMG_SIDE_BURSTS) { side = 1; first -= TB_DMG_SIDE_BURSTS; }
    uint8_t prev_bank = _current_bank;
    const uint8_t *src;
    if (setting_show_bg_enabled) {
        uint8_t k = (uint8_t)(side * 2 + ((scx & 63) >> 5));   // (the sky repeats every 64 px)
        SWITCH_ROM(tb_dmg_bank[k]);
        src = tb_dmg_src[k] + (uint16_t)(scx & 31) * (TB_DMG_TILES * 16);
    } else {
        SWITCH_ROM(BANK(title_buttons));
        src = tb_dmg_plain + (uint16_t)side * (TB_DMG_TILES * 16);
    }
    uint8_t tile = (uint8_t)(TB_DMG_BUF_TILE + buf * (2 * TB_DMG_TILES) + side * TB_DMG_TILES);
    src += (uint16_t)first << 3;
    if (LCDC_REG & LCDCF_ON) {
        hb_src = src;
        hb_dst = (uint8_t *)(0x8800u + (uint16_t)(tile - 128u) * 16u + ((uint16_t)first << 3));   // (buffer tiles are >= 128)
        hb_bursts = n;
        tb_hblank_copy();
    } else {
        set_bkg_data((uint8_t)(tile + (first >> 1)), (uint8_t)(n >> 1), src);   // display off: no waiting
    }
    SWITCH_ROM(prev_bank);
}

// Map cells of the sides. SCX runs 0..255 (the sky repeats every 64 px and the 32 column map is
// 256 px wide), so a scroll step moves a side's cells by at most one column, wrapping around the
// map (no jump back at the 64 px wrap, which made that frame rewrite 13 columns and miss a VBlank).
// A step (tb_dmg_step) writes the button's 4 x 3 cells and the column it left (its sky tiles back)
static uint8_t dmg_sky_col[2][8][TB_DMG_ROWS];             // [side][map column & 7]: sky tiles

static void tb_dmg_sky_init(void) {
    for (uint8_t side = 0; side < 2; side++) {
        uint8_t row0 = tb_dmg_row0_ram[side];
        for (uint8_t c = 0; c < 8; c++)
            for (uint8_t r = 0; r < TB_DMG_ROWS; r++)
                dmg_sky_col[side][c][r] = setting_show_bg_enabled ? (uint8_t)(TB_DMG_SKY_TILE + sky_ty0(row0 + r) + c) : 0;
    }
}

// Start of every frame: logo at SCX 0, the STAT handler scrolls the sky from line 16. Done in
// the VBlank interrupt: the main loop's ground update can run well into the next frame.
// The sky moves a pixel every 2 frames, once the side buttons' tiles for the next position are
// ready (the main loop: a step put off a frame is not seen). Here too: the buttons' map cells (from
// line 48) have to move in the frame the STAT handler takes the new menu_sky_scx. In the main loop
// they were late whenever a music tick came first, and the buttons jumped for a frame.
#define MENU_BANK 29   // this file's

// The map writes of the next scroll step, worked out by the main loop (tb_dmg_plan)
typedef struct {            // (tb_dmg_step reads it in this order)
    uint8_t *cells;         // first cell of the button
    uint8_t tile;           // its first tile
    uint8_t wrap;           // across the map's right edge
    uint8_t *old;           // first cell of the column it leaves (0: none), its sky tiles
    const uint8_t *sky;
} tb_step_t;
static tb_step_t tb_steps[2];

static void tb_dmg_plan(uint8_t scx, uint8_t buf) {
    uint8_t tile = (uint8_t)(TB_DMG_BUF_TILE + buf * (2u * TB_DMG_TILES));
    tb_step_t *t = tb_steps;
    for (uint8_t side = 0; side < 2u; side++, t++) {
        uint8_t *map = (uint8_t *)(0x9800u + ((uint16_t)tb_dmg_row0_ram[side] << 5));
        uint8_t c0 = (uint8_t)((((uint16_t)tb_dmg_left_ram[side] + scx) >> 3) & 31u);
        uint8_t old = dmg_c0[side];
        t->cells = map + c0;
        t->tile = tile;
        t->wrap = (c0 > 32u - TB_DMG_COLS);
        t->old = (old != 0xFFu && old != c0) ? map + old : 0;
        t->sky = dmg_sky_col[side][old & 7u];
        dmg_c0[side] = c0;
        tile += TB_DMG_TILES;
    }
}

// (its numbers: TB_DMG_COLS 4, TB_DMG_ROWS 3). In VBlank, ~2 lines, ~3 with a button across the map's right edge. In C it took up to 7, and the
// last cells, written in line 0, were lost: wrong sky tiles stayed behind.
static void tb_dmg_step(void) __naked {
    __asm
        ld      hl, #_tb_steps
        ld      c, #2
    1$:
        push    bc
        ld      a, (hl+)
        ld      e, a
        ld      a, (hl+)
        ld      d, a                    ; first cell
        ld      a, (hl+)
        ld      b, a                    ; first tile
        ld      a, (hl+)                ; across the edge
        push    hl
        ld      h, d
        ld      l, e
        or      a, a
        ld      a, b
        jr      NZ, 2$
        ld      de, #29                 ; to the next row
        .rept 2
        .rept 3
        ld      (hl+), a
        inc     a
        .endm
        ld      (hl), a
        inc     a
        add     hl, de
        .endm
        .rept 3
        ld      (hl+), a
        inc     a
        .endm
        ld      (hl), a
        jr      4$
    2$:                                 ; a column at a time
        ld      de, #32
        ld      c, #4
    3$:
        ld      b, a
        push    hl
        .rept 2
        ld      (hl), a
        add     a, #4
        add     hl, de
        .endm
        ld      (hl), a
        pop     hl
        ld      a, l                    ; the next column, & 31
        inc     a
        xor     a, l
        and     a, #0x1f
        xor     a, l
        ld      l, a
        ld      a, b
        inc     a
        dec     c
        jr      NZ, 3$
    4$:
        pop     hl
        ld      a, (hl+)
        ld      e, a
        ld      a, (hl+)
        ld      d, a                    ; the column left
        ld      a, (hl+)
        ld      c, a
        ld      a, (hl+)
        ld      b, a                    ; its sky tiles
        push    hl
        ld      a, d
        or      a, a
        jr      Z, 5$
        ld      h, d
        ld      l, e
        ld      de, #32
        .rept 2
        ld      a, (bc)
        ld      (hl), a
        inc     bc
        add     hl, de
        .endm
        ld      a, (bc)
        ld      (hl), a
    5$:
        pop     hl
        pop     bc
        dec     c
        jp      NZ, 1$
        ret
    __endasm;
}

// Show both sides for scroll position scx now (while the title loads)
static void tb_dmg_show(uint8_t scx) {
    uint8_t nb = dmg_buf ^ 1u;
    tb_dmg_copy(0, TB_DMG_SIDE_BURSTS, scx, nb);
    tb_dmg_copy(TB_DMG_SIDE_BURSTS, TB_DMG_SIDE_BURSTS, scx, nb);
    tb_dmg_plan(scx, nb);
    uint8_t done = 0;
    while (!done) {
        disable_interrupts();
        if (!(LCDC_REG & LCDCF_ON) || (LY_REG >= 144u && LY_REG <= 146u)) {
            tb_dmg_step();
            done = 1;
        }
        enable_interrupts();
    }
    dmg_buf = nb; dmg_scx = scx; dmg_prep = 0;
}

static void menu_vbl_isr(void) __nonbanked {
    SCX_REG = 0;
    LYC_REG = MENU_LYC_TOP;
    if (dmg_wait < 255u) dmg_wait++;
    if (dmg_wait >= 2u && dmg_prep >= TB_DMG_BURSTS && LY_REG >= 144u && LY_REG <= 148u) {   // (later, the cells would not all make it before line 0: the next VBlank)
        uint8_t prev_bank = _current_bank;
        uint8_t scx = (uint8_t)(dmg_scx + 1u);   // 0..255, see dmg_sky_col
        menu_sky_scx = scx;
        SWITCH_ROM(MENU_BANK);
        tb_dmg_step();
        SWITCH_ROM(prev_bank);
        dmg_buf ^= 1u; dmg_scx = scx; dmg_wait = 0;
        dmg_prep = 0;
    }
}

static void menu_stop_irqs(uint8_t dmg_sky_irq) {
    if (dmg_sky_irq) {
        disable_interrupts();
        remove_LCD(menu_stat_isr);
        remove_VBL(menu_vbl_isr);
        STAT_REG &= ~STATF_LYC;
        SCX_REG = 0;
        set_interrupts(VBL_IFLAG | TIM_IFLAG);
        enable_interrupts();
    } else if (_cpu == CGB_TYPE) {
        SPRITES_8x16;   // what the other screens expect
    }
}

// Music / settings button art (colours 1 yellow, 2 lime, 3 black) into 4 sprite tiles. CGB: for
// the rim palette MENU_BTN_PAL (1 lime, 2 black, 3 yellow).
static void load_ground_button_tiles(uint8_t first, const uint8_t *src) {
    uint8_t *out = scratch_buf;   // (the ground tiles are built by now)
    for (uint8_t i = 0; i < 64u; i += 2) {
        uint8_t lo = src[i], hi = src[i + 1];
        out[i] = (_cpu == CGB_TYPE) ? (uint8_t)(lo ^ hi) : lo;
        out[i + 1] = (_cpu == CGB_TYPE) ? lo : hi;
    }
    set_sprite_data(first, 4, out);
}

// Half the game's speeds (8.8 px a frame): the screen is much narrower than the GBA's, where GDA
// uses them as they are
static const uint16_t mc_speeds[5] = { 288, 357, 444, 536, 660 };
static const uint16_t mc_ship_tilt_vy[] = SHIP_TILT_VY;
static const uint16_t mc_ufo_tilt_vy[] = UFO_TILT_VY;
static uint8_t mc_rnd(void) {
    mc_seed = (uint8_t)(((mc_seed & 0x80u) ? (uint8_t)((mc_seed << 1) ^ 0x1Du) : (uint8_t)(mc_seed << 1)) + DIV_REG);
    return mc_seed;
}

static uint8_t mc_colour(void) {
    uint8_t c = mc_rnd() & 15u;
    return (c >= NUM_PALETTE_COLORS) ? (uint8_t)(c - NUM_PALETTE_COLORS) : c;
}

// A new look, off the left edge. In VBlank: it writes a sprite palette.
static void mc_reset(void) {
    mc_mode = mc_rnd() & 3u;
    mc_mini = !(mc_rnd() & 3u);         // 1 in 4, like GDA
    if (mc_credits) {                   // each page its own
        mc_mode = mc_s.page_mode & 3u;
        mc_mini = mc_s.page_mode >> 7;
    }
    mc_bank = BANK(cube_icon_frames);
    mc_s.no_flip = 0;
    if (mc_mini) {
        if (mc_mode == MODE_CUBE) {
            mc_src = MINI_CUBE_FRAME(mc_rnd() & 31u, 0);
            mc_bank = BANK(mini_cube_frames);
        } else {
            mc_src = MINI_FRAME(0);
            if (_cpu != CGB_TYPE) mc_src += UFO_GB_OFFSET;
        }
    } else if (mc_mode == MODE_SHIP) {
        mc_src = SHIP_FRAME(0);
    } else if (mc_mode == MODE_BALL) {
        mc_src = BALL_FRAME(0);
    } else if (mc_mode == MODE_UFO) {
        mc_src = UFO_FRAME(0);
        if (_cpu != CGB_TYPE) mc_src += UFO_GB_OFFSET;
    } else {
        uint8_t icon = mc_rnd() & 63u;
        if (icon >= NUM_CUBE_ICONS) icon -= NUM_CUBE_ICONS;
        mc_s.no_flip = CUBE_NO_FLIP(icon);
        if (icon == 0) {
            mc_src = cube_icon_frames;
        } else {
            uint8_t j = (uint8_t)(icon - 1u);
            if (j < CUBE_FD_PER_BANK) { mc_src = cube_fd_frames_0; mc_bank = BANK(cube_fd_frames_0); }
            else if ((j -= CUBE_FD_PER_BANK) < CUBE_FD_PER_BANK) { mc_src = cube_fd_frames_1; mc_bank = BANK(cube_fd_frames_1); }
            else if ((j -= CUBE_FD_PER_BANK) < CUBE_FD_PER_BANK) { mc_src = cube_fd_frames_2; mc_bank = BANK(cube_fd_frames_2); }
            else if ((j -= CUBE_FD_PER_BANK) < CUBE_FD_PER_BANK) { mc_src = cube_fd_frames_3; mc_bank = BANK(cube_fd_frames_3); }
            else { j -= CUBE_FD_PER_BANK; mc_src = cube_fd_frames_4; mc_bank = BANK(cube_fd_frames_4); }
            mc_src += (uint16_t)j * CUBE_FD_FRAMES * 64u;
        }
    }
    if (_cpu == CGB_TYPE) {             // (DMG: OBP0, the player's greys)
        palette_color_t pal[4];
        pal[0] = RGB8(255, 255, 255);
        pal[1] = icon_color(mc_colour());   // secondary
        pal[2] = icon_color(mc_colour());   // primary
        pal[3] = RGB8(0, 0, 0);
        fade_set_sprite_palette(MC_PAL, 1, pal);
    }

    uint8_t s = mc_rnd() & 7u;
    if (mc_credits) {                   // the 3 fastest: a crossing fits a page (CR_PASS)
        s = mc_rnd() & 3u;
        s = (uint8_t)(2u + (s == 3u ? 0u : s));
    }
    mc_speed = mc_speeds[(s >= 5u) ? (uint8_t)(s - 5u) : s];
    mc_x = MC_START_X;
    mc_acc = 0;
    mc_rest = (uint16_t)(mc_mini ? MC_REST_Y_MINI : MC_REST_Y) << 8;
    mc_y = mc_rest;
    mc_vy = 0;
    mc_on_ground = 1;
    mc_frame = mc_timer = 0;
    mc_hold = 0;
    mc_tilt = (mc_mode == MODE_SHIP) ? SHIP_FRAME_LEVEL : UFO_FRAME_LEVEL;
    // the spikes come at the ground's speed; frames before a spike the runner acts: the top of a
    // cube's jump or a UFO's hop over its middle, a ball's switch, a ship's turn
    uint8_t lead = (mc_mode == MODE_CUBE) ? (mc_mini ? 11u : 13u)   // -JUMP_FORCE / GRAVITY
                 : (mc_mode == MODE_UFO) ? (mc_mini ? 14u : 16u)    // -UFO_JUMP_VEL / UFO_GRAVITY
                 : (mc_mode == MODE_BALL) ? 16u : 24u;
    mc_s.jump_d = (uint8_t)((uint16_t)(((GROUND_SPEED << 8) + mc_speed) >> 4) * lead >> 4);
    mc_art_id = 0xFF;
    mc_art_cut = 0;
    mc_q_valid = 0;
}

static void mc_spin(void) {
    mc_timer += 10;
    if (mc_timer >= 21) {
        mc_timer -= 21;
        if (++mc_frame >= 24) mc_frame = 0;
    }
}

// up (vel_y < 0) stops at the top, down lands on the ground
static void mc_move_y(void) {
    mc_y += (uint16_t)mc_vy;
    if (mc_y >= mc_rest) {
        mc_y = mc_rest;
        mc_vy = 0;
        mc_on_ground = 1;
    } else if (mc_y < ((uint16_t)(mc_credits ? CR_TOP_Y : MC_TOP_Y) << 8)) {
        mc_y = (uint16_t)(mc_credits ? CR_TOP_Y : MC_TOP_Y) << 8;
        mc_vy = 0;
    }
}

// credits: spikes ahead within the jump distance: 1 on the ground, 2 from the band; 4 any ahead
static uint8_t cr_spike_ahead(void) {
    uint8_t m = 0;
    for (uint8_t i = 0; i < 2u; i++) {
        uint8_t sx = mc_s.sp_x[i];
        if (!sx) continue;
        int16_t d = (int16_t)sx - 24 - mc_x;   // middle to middle (both 16 wide)
        if (d > -12) m |= 4u;
        if (d > -12 && d <= (int16_t)mc_s.jump_d) m |= (mc_s.sp_up & (uint8_t)(1u << i)) ? 2u : 1u;
    }
    return m;
}

static void mc_step_cube(void) {
    if (mc_on_ground && (mc_credits ? (cr_spike_ahead() & 1u) : !(mc_rnd() & 15u))) {
        mc_vy = mc_mini ? MINI_JUMP_FORCE : JUMP_FORCE;
        mc_on_ground = 0;
        if ((uint8_t)(mc_frame % 6u) == 0) { mc_frame = (uint8_t)((mc_frame + 1u) % 24u); mc_timer = 0; }
    }
    if (!mc_on_ground) {
        mc_vy += mc_mini ? MINI_GRAVITY : GRAVITY;
        if (mc_vy > MAX_FALL_SPEED) mc_vy = MAX_FALL_SPEED;
        mc_move_y();
    }
    if (mc_on_ground) {
        uint8_t st = (uint8_t)((mc_frame << 1) + (mc_timer >= 11u ? 1u : 0u));
        uint8_t q = (uint8_t)(((uint8_t)(mc_frame % 6u) << 1) + (st & 1u));
        if (q != 0) {                   // settle onto the nearest side
            if (q >= 6) st += (q == 11) ? 1 : 2;
            else st -= (q == 1) ? 1 : 2;
            if (st >= 48) st -= 48;
            mc_frame = (uint8_t)(st >> 1);
            mc_timer = (st & 1u) ? 11 : 0;
        } else {
            mc_timer = 0;
        }
    } else {
        mc_spin();
    }
}

static void mc_step_ship(void) {
    if (mc_credits) {
        // over a spike on the ground, under one from the band, else a gentle weave
        uint8_t m = cr_spike_ahead();
        uint8_t target = (m & 1u) ? 70u : (m & 2u) ? 96u : ((mc_x & 32) ? 78u : 90u);
        int16_t yp = (int16_t)(mc_y >> 8) + (mc_vy >> 5);   // where it is in ~8 frames
        mc_hold = (yp > (int16_t)target);
    } else if (!(mc_rnd() & 15u)) mc_hold ^= 1;
    uint8_t falling = (mc_vy > 0);
    if (mc_mini) {
        if (mc_hold) mc_vy += falling ? -MINI_SHIP_GRAVITY_HOLD_FALL : MINI_SHIP_THRUST;
        else mc_vy += falling ? MINI_SHIP_GRAVITY : MINI_SHIP_GRAVITY_AFTER_HOLD;
    } else if (mc_hold) {
        mc_vy += falling ? -SHIP_GRAVITY_HOLD_FALL : SHIP_THRUST;
    } else {
        mc_vy += falling ? SHIP_GRAVITY : SHIP_GRAVITY_AFTER_HOLD;
    }
    mc_move_y();
    if (mc_vy > SHIP_MAX_VEL_UP) mc_vy = SHIP_MAX_VEL_UP;
    if (mc_vy < -SHIP_MAX_VEL_DOWN) mc_vy = -SHIP_MAX_VEL_DOWN;

    uint16_t a = (mc_vy < 0) ? (uint16_t)-mc_vy : (uint16_t)mc_vy;
    uint8_t k = 0;
    while (k < (uint8_t)(sizeof(mc_ship_tilt_vy) / 2u) && a >= mc_ship_tilt_vy[k]) k++;
    uint8_t target = (mc_vy > 0) ? (uint8_t)(SHIP_FRAME_LEVEL - k) : (uint8_t)(SHIP_FRAME_LEVEL + k);
    if (mc_tilt + 2u <= target) mc_tilt += 2;
    else if (mc_tilt < target) mc_tilt++;
    else if (mc_tilt >= target + 2u) mc_tilt -= 2;
    else if (mc_tilt > target) mc_tilt--;
}

static void mc_step_ufo(void) {
    uint8_t hop;
    if (mc_credits) {
        // low, not rising, a spike close: hop (and now and then with none ahead)
        uint8_t m = cr_spike_ahead();
        hop = ((m & 1u) && mc_vy >= 0 && mc_y + (12u << 8) > mc_rest) || (!(m & 4u) && !(mc_rnd() & 63u));
    } else {
        hop = !(mc_rnd() & 31u);
    }
    if (hop) mc_vy = mc_mini ? MINI_UFO_JUMP_VEL : UFO_JUMP_VEL;
    if (mc_vy > (mc_mini ? MINI_UFO_MAX_FALL : UFO_MAX_FALL)) mc_vy -= UFO_GRAVITY;
    else mc_vy += UFO_GRAVITY;
    mc_move_y();

    uint16_t a = (mc_vy < 0) ? (uint16_t)-mc_vy : (uint16_t)mc_vy;
    uint8_t k = 0;
    while (k < (uint8_t)(sizeof(mc_ufo_tilt_vy) / 2u) && a >= mc_ufo_tilt_vy[k]) k++;
    uint8_t target = (mc_vy > 0) ? (uint8_t)(UFO_FRAME_LEVEL + k) : (uint8_t)(UFO_FRAME_LEVEL - k);
    if (mc_tilt < target) mc_tilt++;
    else if (mc_tilt > target) mc_tilt--;
}

// credits: the ball switches gravity (mc_hold: on the band's edge) when a spike on its side comes
static void cr_step_ball(void) {
    mc_spin();
    if (mc_on_ground) {
        if (cr_spike_ahead() & (mc_hold ? 2u : 1u)) {
            mc_hold ^= 1;
            mc_on_ground = 0;
            int16_t v = mc_mini ? MINI_BALL_SWITCH_VEL : BALL_SWITCH_VEL;
            mc_vy = mc_hold ? -v : v;
        }
        return;
    }
    int16_t g = mc_mini ? MINI_BALL_GRAVITY : BALL_GRAVITY;
    mc_vy += mc_hold ? -g : g;
    if (mc_vy > MAX_FALL_SPEED) mc_vy = MAX_FALL_SPEED;
    if (mc_vy < -MAX_FALL_SPEED) mc_vy = -MAX_FALL_SPEED;
    mc_y += (uint16_t)mc_vy;
    if (mc_hold && mc_y <= ((uint16_t)CR_TOP_Y << 8)) {
        mc_y = (uint16_t)CR_TOP_Y << 8;
        mc_vy = 0;
        mc_on_ground = 1;
    } else if (!mc_hold && mc_y >= mc_rest) {
        mc_y = mc_rest;
        mc_vy = 0;
        mc_on_ground = 1;
    }
}

// An image into RAM (it is in another ROM bank than this code: run from bank 0)
static void mc_art_load(const uint8_t *src) __nonbanked {
    uint8_t prev_bank = _current_bank;
    SWITCH_ROM(mc_bank);
    for (uint8_t i = 0; i < 64u; i++) mc_art[i] = src[i];
    SWITCH_ROM(prev_bank);
}

// Clears the pixels of mc_art that the BG centres of the big buttons cover, with its top left at
// (sx, sy), drawn with the sprite flips in flags: n = 4 tiles (2 x 2) or 1. Returns 1 if there were any.
static uint8_t mc_art_cut_out(int16_t sx, uint8_t sy, uint8_t flags, uint8_t n) {
    uint8_t any = 0;
    for (uint8_t i = 0; i < n; i++) {
        uint8_t *tile = mc_art + ((uint16_t)((n == 4u && flags) ? 3u - i : i) << 4);
        int16_t x = sx + (int16_t)((i & 2u) << 2);
        int8_t ca = (int8_t)(x >> 3);
        int8_t cb = (int8_t)(ca + 1);
        uint8_t off = (uint8_t)x & 7u;
        uint8_t y0 = (uint8_t)(sy + ((i & 1u) << 3));
        uint8_t ma = (flags & S_FLIPX) ? (uint8_t)(0xFFu >> off) : (uint8_t)(0xFFu << off);   // the pixels in cell ca
        for (uint8_t r = 0; r < 8u; r++) {
            uint8_t row = (uint8_t)((uint8_t)(y0 + r) >> 3);
            if (row >= 18u) continue;
            uint8_t m = 0;
            if (ca >= 0 && ca < 20 && (mc_solid[row][(uint8_t)ca >> 3] & (uint8_t)(1u << ((uint8_t)ca & 7u)))) m = ma;
            if (cb >= 0 && cb < 20 && (mc_solid[row][(uint8_t)cb >> 3] & (uint8_t)(1u << ((uint8_t)cb & 7u)))) m |= (uint8_t)~ma;
            if (m) {
                uint8_t tr = (flags & S_FLIPY) ? (uint8_t)(7u - r) : r;
                tile[(uint8_t)(tr << 1)] &= (uint8_t)~m;
                tile[(uint8_t)((tr << 1) + 1u)] &= (uint8_t)~m;
                any = 1;
            }
        }
    }
    return any;
}

// DMG: whether screen x .. x + w - 1 meets a big button (else no cut: most frames at their height)
static uint8_t mc_over_buttons(int16_t x, uint8_t w) {
    if (x <= -16 || x >= 160) return 0;
    uint8_t l = (uint8_t)(x + 16), r = (uint8_t)(l + w - 1u);   // (+16: no negatives)
    return (r >= TB_DMG_SPAN0_L + 16 && l <= TB_DMG_SPAN0_R + 16)
        || (r >= TB_DMG_SPAN1_L + 16 && l <= TB_DMG_SPAN1_R + 16)
        || (r >= TB_DMG_SPAN2_L + 16 && l <= TB_DMG_SPAN2_R + 16);
}

#define mc_cut_m (&mc_solid[0][0])          // DMG: menu_icon_cut's masks (mc_solid: CGB only)

// DMG: the image into RAM without the pixels in mc_cut_m (run from bank 0, like mc_art_load).
// Assembly: the DMG menu frame has little time to spare.
static const uint8_t *mc_lc_src;
static uint8_t *mc_lc_dst;
static const uint8_t *mc_lc_mask;
static uint8_t mc_lc_n;
static void mc_load_cut_asm(void) __naked __nonbanked {
    __asm
        ld      a, (_mc_lc_dst)
        ld      e, a
        ld      a, (_mc_lc_dst + 1)
        ld      d, a
        ld      a, (_mc_lc_mask)
        ld      c, a
        ld      a, (_mc_lc_mask + 1)
        ld      b, a
        ld      a, (_mc_lc_src)
        ld      l, a
        ld      a, (_mc_lc_src + 1)
        ld      h, a
        ld      a, #32
        ld      (_mc_lc_n), a
    1$:
        ld      a, (bc)                 ; a tile row: both bit planes without the mask
        cpl
        and     a, (hl)
        ld      (de), a
        inc     hl
        inc     de
        ld      a, (bc)
        cpl
        and     a, (hl)
        ld      (de), a
        inc     hl
        inc     de
        inc     bc
        ld      a, (_mc_lc_n)
        dec     a
        ld      (_mc_lc_n), a
        jr      NZ, 1$
        ret
    __endasm;
}
static void mc_art_load_cut(const uint8_t *src) __nonbanked {
    uint8_t prev_bank = _current_bank;
    SWITCH_ROM(mc_bank);
    mc_lc_src = src;
    mc_lc_dst = mc_art;
    mc_lc_mask = mc_cut_m;
    mc_load_cut_asm();
    SWITCH_ROM(prev_bank);
}

// The image at bg_cube_src to bg_cube_dst, 8 bytes a line
static void mc_copy_hblank(uint8_t bursts) __nonbanked {
    uint8_t prev_bank = _current_bank;
    hb_src = bg_cube_src;
    hb_dst = bg_cube_dst;
    hb_bursts = bursts;
    SWITCH_ROM(bg_cube_bank);
    tb_hblank_copy();
    SWITCH_ROM(prev_bank);
}

static void mc_draw(void) {
    uint8_t t = (uint8_t)(MC_TILE + (uint8_t)(mc_front << 2));
    int16_t ox = mc_q_x + 8;
    uint8_t oy = (uint8_t)(mc_q_y + 16u);
    if (_cpu != CGB_TYPE) {
        // 8x16: a column of the image a sprite (tiles t, t+1 / t+2, t+3), OAM MC_OAM and +1 (the
        // other 2 stay hidden). Flipped vertically the hardware swaps a sprite's halves; flipped
        // across, the columns are swapped here. Mini: the image in the top half (the bottom one
        // empty), 8 higher when flipped vertically.
        uint8_t prop = (sgb_present && !mc_credits) ? (uint8_t)(mc_q_flip | S_PALETTE) : mc_q_flip;   // (SGB title: OBP1, lighter)
        uint8_t tl = t, tr = (uint8_t)(t + 2u);
        if (mc_mini) {
            if (prop & S_FLIPY) oy -= 8u;
        } else if (prop & S_FLIPX) {
            tl = tr; tr = t;
        }
        OAM_item_t *o = &shadow_OAM[MC_OAM];
        if (ox > 0 && ox < 168) { o->y = oy; o->x = (uint8_t)ox; o->tile = tl; o->prop = prop; }
        else o->y = 0;
        o++;
        ox += 8;
        if (!mc_mini && ox > 0 && ox < 168) { o->y = oy; o->x = (uint8_t)ox; o->tile = tr; o->prop = prop; }
        else o->y = 0;
        return;
    }
    uint8_t n = mc_mini ? 1u : 4u;
    for (uint8_t i = 0; i < 4u; i++) {
        uint8_t s = (uint8_t)(MC_OAM + i);
        int16_t x = ox + (int16_t)((i & 2u) << 2);
        if (i >= n || x <= 0 || x >= 168) {
            hide_sprite(s);
        } else {
            set_sprite_tile(s, (uint8_t)(t + ((n == 4u && mc_q_flip) ? 3u - i : i)));
            set_sprite_prop(s, (uint8_t)(MC_PAL | mc_q_flip));
            move_sprite(s, (uint8_t)x, (uint8_t)(oy + ((i & 1u) << 3)));
        }
    }
}

static void mc_update(void) {
    if (mc_q_valid) {
        if (bg_cube_pending) return;    // (the copy always runs in the next VBlank)
        if (mc_q_copied) {
            // DMG title: the image in HBlanks, ~8 lines. In VBlank the side buttons' step comes first
            // (menu_vbl_isr) and left too little time for it: the icon stood still in ~30 % of the
            // frames. Not before this frame: until its VBlank these tiles were the ones on screen
            if (_cpu != CGB_TYPE && !mc_credits) mc_copy_hblank(mc_mini ? 4u : 8u);
            mc_front ^= 1;
            mc_art_id = mc_q_id;
            mc_art_cut = mc_q_cut;
        }
        mc_draw();
        mc_q_valid = 0;
    }
    if (mc_wait) {
        if (--mc_wait == 0) mc_reset();
        return;
    }
    if (mc_x >= 161) {                  // off the right edge: a short pause
        mc_wait = (uint8_t)(15u + (mc_rnd() & 15u));
        return;
    }

    mc_acc += mc_speed;
    mc_x += (int16_t)(mc_acc >> 8);
    mc_acc &= 0xFFu;
    if (mc_mode == MODE_CUBE) mc_step_cube();
    else if (mc_mode == MODE_SHIP) mc_step_ship();
    else if (mc_mode == MODE_UFO) mc_step_ufo();
    else if (mc_credits) cr_step_ball();
    else mc_spin();                     // the ball rolls along the ground

    uint8_t id, flip = 0;               // flip: the sprite flips
    uint8_t half_steps = (uint8_t)((mc_frame << 1) + (mc_timer >= 11u ? 1u : 0u));
    // credits ball on the band's edge: it rolls the other way, like the game's on the ceiling
    if (mc_credits && mc_mode == MODE_BALL && mc_hold && half_steps) half_steps = (uint8_t)(48u - half_steps);
    if (mc_mini) {
        // ship image (0 steep down .. 30 steep up) -> mini image (30, 15, 0, -15, -30 degrees)
        static const uint8_t mini_ship_img[SHIP_FRAME_COUNT] = {
            0, 0, 0, 0, 0, 0, 0, 0, 1, 1, 1, 1, 1, 2, 2, 2, 2, 2, 3, 3, 3, 3, 3, 4, 4, 4, 4, 4, 4, 4, 4 };
        if (mc_mode == MODE_CUBE) {
            id = mc_frame;      // 15 degree steps: 12 images, the second half turn flipped both ways
            if (id >= MINI_CUBE_FRAMES) { id -= MINI_CUBE_FRAMES; flip = S_FLIPX | S_FLIPY; }
        } else if (mc_mode == MODE_BALL) {
            uint8_t k = (uint8_t)(half_steps / 3u);
            if (k >= MINI_BALL_FRAMES) { k -= MINI_BALL_FRAMES; flip = S_FLIPX | S_FLIPY; }
            id = (uint8_t)(MINI_BALL_FIRST + k);
        } else if (mc_mode == MODE_SHIP) {
            id = (uint8_t)(MINI_SHIP_FIRST + mini_ship_img[mc_tilt]);
        } else {
            id = (uint8_t)(MINI_UFO_FIRST + ((mc_tilt > UFO_FRAME_LEVEL) ? (uint8_t)(mc_tilt - UFO_FRAME_LEVEL)
                                                                         : (uint8_t)(UFO_FRAME_LEVEL - mc_tilt)));
            if (mc_tilt > UFO_FRAME_LEVEL) flip = S_FLIPX;
        }
        mc_q_x = mc_x;
        mc_q_y = (uint8_t)((mc_y >> 8) + 3u);
    } else {
        if (mc_mode == MODE_CUBE || mc_mode == MODE_BALL) {
            id = half_steps;
            if (id >= CUBE_ICON_FRAMES) { id -= CUBE_ICON_FRAMES; if (!mc_s.no_flip) flip = S_FLIPX | S_FLIPY; }
        } else {
            id = mc_tilt;
        }
        mc_q_x = (mc_mode == MODE_BALL) ? mc_x : (int16_t)(mc_x - 1);
        mc_q_y = (uint8_t)((mc_y >> 8) - ((mc_mode == MODE_SHIP || mc_mode == MODE_UFO) ? 1u : 0u));
    }
    mc_q_id = id;
    mc_q_flip = flip;
    mc_q_cut = 0;
    uint8_t mini_cube = (mc_mini && mc_mode == MODE_CUBE);   // its images are 32 bytes each
    uint16_t at = (uint16_t)id << 5;     // (a shift: a 16-bit multiplication is a slow library call)
    if (!mini_cube) at <<= 1;
    const uint8_t *src = mc_src + at;
    uint8_t n = mc_mini ? 1u : 4u;
    if (mc_credits) {
        // nothing in front of it
    } else if (_cpu == CGB_TYPE) {
        if (mc_q_y >= MC_CUT_ABOVE && mc_q_y < MC_CUT_BELOW) {
            mc_art_load(src);
            mc_q_cut = mc_art_cut_out(mc_q_x, mc_q_y, flip, n);
        }
    } else if (sgb_present || (mc_q_y > (uint8_t)(TB_DMG_MASK_Y0 - 16) && mc_q_y < (uint8_t)(TB_DMG_MASK_Y0 + TB_DMG_MASK_ROWS)
               && mc_over_buttons(mc_q_x, mc_mini ? 8u : 16u))) {
        if (menu_icon_cut(mc_q_x, mc_q_y, flip, n, mc_cut_m)) {   // (SGB: it calls sgb_icon_cut)
            mc_art_load_cut(src);
            mc_q_cut = 1;
        }
    }
    mc_q_copied = (mc_q_cut || mc_art_cut || id != mc_art_id);
    if (mc_q_copied) {
        bg_cube_src = mc_q_cut ? (const uint8_t *)mc_art : src;
        bg_cube_bank = mc_bank;
        bg_cube_dst = (uint8_t *)(0x8000u + ((uint16_t)(MC_TILE + (uint8_t)((mc_front ^ 1u) << 2)) << 4));
        // (DMG title: copied by the next mc_update)
        if (_cpu == CGB_TYPE || mc_credits) bg_cube_pending = mc_mini ? 2u : 4u;   // (mini: the image, an empty tile)
    }
    mc_q_valid = 1;
}

// ---------------------------------------------------------------------------------------------
// The help box: the ? button opens it at the bottom of the screen (the window, 20 x 6 tiles, the
// settings screen's frame), Pokemon style: CREDITS / HOW TO PLAY, a > before the one picked.
// Its tiles: BG tiles 101..126, the only ones free on the title (DMG: the sky is 53..100, the side
// buttons' buffers 168..247 over the font): the frame, < >, and the 14 letters of its text.


#define HB_TILE   101u
#define HB_LT     (HB_TILE + 11u)   // <
#define HB_ARROW  (HB_TILE + 12u)   // >
#define HB_FONT   (HB_TILE + 13u)   // the letters of hb_letters (.. 126)
#define HB_ROWS   6u
#define HB_Y      (144u - HB_ROWS * 8u)   // WY
#define HB_PAL_CORNER 0u                  // CGB: the frame's corners and clasp (the rainbow's 0: no tile uses it)
#define HB_PAL_EDGE   4u                  // the frame (the ground's: the box covers the ground)
#define HB_PAL_BOARD  7u                  // the brown board and its text (unused on the title)
// settings_bg's tiles (help_box_load): board, top, top left, top right, left, right, bottom,
// clasp left, clasp right, bottom left, bottom right -> HB_TILE + 0 .. 10
#define HB_BOARD (HB_TILE + 0u)
// (corner, edge, board): in mj_out, mt_renderer.c's gameplay buffer (no new statics: the stack)
extern uint8_t mj_out[];
#define hb_pals_ram ((palette_color_t *)mj_out)
void help_box_load(uint8_t first, palette_color_t *pals) BANKED;   // state_settings.c
extern const unsigned char FontPusab[];   // (bank 0)
static const char hb_letters[] = "CREDITSHOWPLAY";   // the box's letters, each once

static void hb_load_gfx(void) {
    help_box_load(HB_TILE, hb_pals_ram);
    for (uint8_t i = 0; i < 14u; i++)
        set_bkg_data((uint8_t)(HB_FONT + i), 1, FontPusab + ((uint16_t)(13u + (uint8_t)(hb_letters[i] - 'A')) << 4));
}

static uint8_t hb_char(char c) {
    if (c == '>') return HB_ARROW;
    for (uint8_t i = 0; i < 14u; i++) if (hb_letters[i] == c) return (uint8_t)(HB_FONT + i);
    return HB_BOARD;
}

// The box's text rows: option o at row 2 + o, the > before option sel
static void hb_draw_text(uint8_t sel) {
    static const char * const opts[2] = { "CREDITS", "HOW TO PLAY" };
    uint8_t row[18];
    for (uint8_t o = 0; o < 2u; o++) {
        memset(row, HB_BOARD, 18);
        row[1] = (o == sel) ? hb_char('>') : HB_BOARD;
        const char *t = opts[o];
        for (uint8_t x = 3; *t; t++, x++) row[x] = hb_char(*t);
        set_win_tiles(1, (uint8_t)(2u + o), 18, 1, row);
    }
}

// The window map: the frame and the board (attributes on CGB). Built hidden, at the menu's start.
static void hb_build(void) {
    uint8_t row[20];
    for (uint8_t r = 0; r < HB_ROWS; r++) {
        uint8_t edge = (r == 0u) ? 1u : (r == HB_ROWS - 1u) ? 6u : 0u;   // the middle tile
        memset(row, HB_TILE + edge, 20);
        if (r == 0u) { row[0] = HB_TILE + 2u; row[19] = HB_TILE + 3u; }
        else if (r == HB_ROWS - 1u) { row[0] = HB_TILE + 9u; row[19] = HB_TILE + 10u; row[9] = HB_TILE + 7u; row[10] = HB_TILE + 8u; }
        else { row[0] = HB_TILE + 4u; row[19] = HB_TILE + 5u; }
        set_win_tiles(0, r, 20, 1, row);
        if (_cpu == CGB_TYPE) {
            for (uint8_t x = 0; x < 20u; x++) {
                uint8_t t = row[x];
                row[x] = (t == HB_TILE + 2u || t == HB_TILE + 3u || t == HB_TILE + 9u || t == HB_TILE + 10u
                          || t == HB_TILE + 7u || t == HB_TILE + 8u) ? HB_PAL_CORNER
                       : (t == HB_BOARD) ? HB_PAL_BOARD : HB_PAL_EDGE;
            }
            VBK_REG = 1;
            set_win_tiles(0, r, 20, 1, row);
            VBK_REG = 0;
        }
    }
    hb_draw_text(0);
    WX_REG = 7;
    WY_REG = HB_Y;
}

// CGB: the box's palettes over the rainbow's 0 and the ground's 4 (put back by the rainbow on close)
static void hb_palettes(void) {
    if (_cpu != CGB_TYPE) return;
    fade_set_bkg_palette(HB_PAL_CORNER, 1, &hb_pals_ram[0]);
    fade_set_bkg_palette(HB_PAL_EDGE, 1, &hb_pals_ram[4]);
    fade_set_bkg_palette(HB_PAL_BOARD, 1, &hb_pals_ram[8]);
}

static void help_screen(void);

GameState update_menu_state(void) BANKED {
    // back from the help box's screens: on the ? (read before scratch_buf is used below)
    uint8_t at_help = (MENU_AT_HELP_0 == 0x5Cu && MENU_AT_HELP_1 == 0xA7u);
    MENU_AT_HELP_0 = MENU_AT_HELP_1 = 0;

    // load with the display on (off shows white); fade_from_black shows the palettes
    fade_set_black();
    fade_hold = 1;

    // Restore standard palettes
    fade_set_dmg_palettes(0xE4, 0xE4, 0xD2);

    static uint16_t frame_counter = 77 << 4;   // the rainbow starts at an open blue
    sgb_menu(SGB_M_TITLE, (uint8_t)(frame_counter >> 4));

    sky_ty0_init();
    menu_load_bg_gfx();
    static const uint8_t blank_tile[16] = { 0 };
    set_bkg_data(0, 1, blank_tile);
    fill_bkg_rect(0, 0, 32, 32, 0);
    build_ground_variants();

#if SHOW_MENU_VERSION_LABEL
    // Load Pusab font tiles for version label
    setup_menu_font();

    // Version label "Demo v03" on window layer
    static const uint8_t ver_tiles[] = { 16, 17, 25, 27, 0, 34, 3, 6 };
    for (uint8_t i = 0; i < 8; i++) {
        set_win_tile_xy(i, 0, (uint8_t)(0xD0u + ver_tiles[i]));
    }
#endif

    // Title logo
    for (uint8_t x = 0; x < 20; x++) {
        set_bkg_tile_xy(x, 0, (uint8_t)(LOGO_TILE_START + x));
        set_bkg_tile_xy(x, 1, (uint8_t)(LOGO_TILE_START + 20 + x));
    }

    draw_sky();
    if (_cpu == CGB_TYPE) {
        VBK_REG = 1;
        fill_bkg_rect(0, 0, 20, 2, 1);                    // logo: palette 1
        fill_bkg_rect(0, GROUND_ROW, 20, GROUND_ROWS, 4); // ground: palette 4
        VBK_REG = 0;
        // Continue the rainbow where it was (entering with colour 0 flashed red)
        apply_rainbow_palette((uint8_t)(frame_counter >> 4));
    }
    uint8_t ground_x = 0;
    draw_ground(ground_x);

    // Play button
    menu_load_playbutton_gfx();

    if (_cpu == CGB_TYPE) {
        // Big buttons: rim sprite tiles (OBJ), core tiles (VRAM bank 1), their palettes
        tb_cgb_load_gfx();
        for (uint8_t i = 0; i < TB_CORE_PAL_COUNT; i++)   // BG palettes 2, 5, 6, 7
            fade_set_bkg_palette(i ? (uint8_t)(4 + i) : 2, 1, &tb_core_pals_ram[i * 4]);

        static const uint16_t cursor_palette[] = {
            RGB8(255, 255, 255),
            RGB8(255, 255, 255),
            RGB8(255, 255, 255),
            RGB8(0, 0, 0)
        };
        // fade_set_sprite_palette is banked: RAM copies of this bank's tables. Palettes 0..2 and
        // 5..7: big button rims (5: the ground buttons too), 3: menu cube, 4: cursor
        palette_color_t spr[32];
        for (uint8_t i = 0; i < 32; i++) spr[i] = RGB8(255, 255, 255);
        for (uint8_t i = 0; i < TB_OBJ_PAL_COUNT * 4; i++) spr[(i < 12) ? i : i + 8] = tb_obj_pals_ram[i];
        for (uint8_t i = 0; i < 4; i++) spr[16 + i] = cursor_palette[i];
        fade_set_sprite_palette(0, 8, spr);

    } else {
        tb_dmg_init();
        tb_dmg_sky_init();
    }
    memset(&mc_s, 0, sizeof(mc_state_t));
    mc_seed = DIV_REG | 1u;
    mc_art = (uint8_t *)(((uint16_t)mc_s.art_ram + 15u) & 0xFFF0u);
    mc_front = 0;
    bg_cube_pending = 0;
    for (uint8_t i = 0; i < 4u; i++) hide_sprite((uint8_t)(MC_OAM + i));
    mc_reset();

    // Music button tiles (16x16 icon -> 4 8x8 tiles = 2 8x16 sprites)
    // Colors: 0 transparent, 1 yellow (note), 2 lime (bg), 3 black (outline)
    static const uint8_t music_button_tiles[64] = {
        // Tile 0 (left top)
        0x00, 0x00, 0x0F, 0x0F, 0x18, 0x1F, 0x21, 0x3F, 0x63, 0x7E, 0x43, 0x7E, 0x43, 0x7E, 0x43, 0x7E,
        // Tile 1 (left bottom)
        0x43, 0x7E, 0x5F, 0x7E, 0x7F, 0x60, 0x7F, 0x60, 0x3F, 0x31, 0x1E, 0x1F, 0x0F, 0x0F, 0x00, 0x00,
        // Tile 2 (right top)
        0x00, 0x00, 0xF0, 0xF0, 0x18, 0xF8, 0x84, 0xFC, 0xC6, 0x7E, 0xE2, 0x3E, 0xF2, 0x9E, 0xF2, 0xDE,
        // Tile 3 (right bottom)
        0xA2, 0xFE, 0x82, 0xFE, 0x82, 0xFE, 0x86, 0xFE, 0x04, 0xFC, 0x18, 0xF8, 0xF0, 0xF0, 0x00, 0x00
    };
    load_ground_button_tiles(22, music_button_tiles);

    // Settings button tiles (16x16 icon -> 4 8x8 tiles = 2 8x16 sprites)
    // Colors: 0 transparent, 1 yellow (gear), 2 lime (bg), 3 black (outline)
    static const uint8_t settings_button_tiles[64] = {
        0x00, 0x00, 0x0F, 0x0F, 0x1B, 0x1E, 0x2F, 0x3E, 0x7F, 0x70, 0x5F, 0x71, 0x7E, 0x73, 0x7C, 0x47,
        0x7C, 0x47, 0x7E, 0x73, 0x5F, 0x71, 0x7F, 0x70, 0x2F, 0x3E, 0x1B, 0x1E, 0x0F, 0x0F, 0x00, 0x00,
        0x00, 0x00, 0xF0, 0xF0, 0xD8, 0x78, 0xF4, 0x7C, 0xFE, 0x0E, 0xFA, 0x8E, 0x7E, 0xCE, 0x3E, 0xE2,
        0x3E, 0xE2, 0x7E, 0xCE, 0xFA, 0x8E, 0xFE, 0x0E, 0xF4, 0x7C, 0xD8, 0x78, 0xF0, 0xF0, 0x00, 0x00,
    };
    load_ground_button_tiles(28, settings_button_tiles);

    // Help button: a ? (tools: drawn in the music / settings buttons' style)
    static const uint8_t help_button_tiles[64] = {
        0x00, 0x00, 0x0F, 0x0F, 0x18, 0x1F, 0x27, 0x3F, 0x4F, 0x7C, 0x4F, 0x79, 0x4F, 0x7F, 0x43, 0x7F,
        0x43, 0x7E, 0x43, 0x7E, 0x43, 0x7F, 0x43, 0x7E, 0x23, 0x3F, 0x18, 0x1F, 0x0F, 0x0F, 0x00, 0x00,
        0x00, 0x00, 0xF0, 0xF0, 0x18, 0xF8, 0xE4, 0xFC, 0xF2, 0x3E, 0xF2, 0x9E, 0xF2, 0x9E, 0xF2, 0x3E,
        0xE2, 0x7E, 0xC2, 0x7E, 0xC2, 0xFE, 0xC2, 0x7E, 0xC4, 0xFC, 0x18, 0xF8, 0xF0, 0xF0, 0x00, 0x00
    };
    load_ground_button_tiles(HELP_BTN_TILE, help_button_tiles);

    // the help box (window, hidden until the ? is pressed)
    hb_load_gfx();
    hb_build();
    if (sgb_present) {
        sgb_fix_tiles(HB_LT, 16, SGB_T_ONLY3);
    }

    // Cursor indicator tiles (downward-pointing chevron, 8x16 mode: white body, black border)
    static const uint8_t pause_cursor_tiles[32] = {
        0x7E, 0x7E, 0x7E, 0x42, 0x7E, 0x42, 0x3C, 0x24,
        0x3C, 0x24, 0x18, 0x18, 0x00, 0x00, 0x00, 0x00,
        0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00,
        0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00
    };
    set_sprite_data(26, 2, pause_cursor_tiles);

    if (_cpu == CGB_TYPE) SPRITES_8x8; else SPRITES_8x16;
    // Top row: icon, play, wrench. Ground row: music, settings.
    uint8_t menu_sel = at_help ? SEL_HELP : SEL_PLAY;
    uint8_t popup = 0;          // the help box: 0 closed, else 1 + the option picked
    uint8_t hb_closing = 0;     // it slides back down
    uint8_t hb_wy = 144;        // its WY, written in VBlank (changed mid-frame the window tore)

    update_menu_sprites(menu_sel);

    SCX_REG = 0;
    SCY_REG = 0;

    // The sky starts where it is drifting to (frame_counter carries over between visits): shown
    // at 0 through the fade-in, it jumped there on the first frame
    uint8_t sky_scx = (setting_parallax_enabled && setting_show_bg_enabled) ? (uint8_t)(frame_counter >> 1) : 0u;   // DMG SCX (no sky: the side buttons stay in place)
    uint8_t sky_phase = (uint8_t)(-(int8_t)sky_scx) & 63u;                            // CGB
    if (_cpu == CGB_TYPE && setting_show_bg_enabled) {
        sky_upload(sky_phase);
    }

    uint8_t dmg_sky_irq = (_cpu != CGB_TYPE && !sgb_present && setting_show_bg_enabled);
    if (_cpu == CGB_TYPE) {
        tb_cgb_cores();
    } else if (sgb_present) {
        sgb_title_load(sky_scx, setting_show_bg_enabled);
        dmg_prep = 0;
    } else {
        tb_dmg_show(sky_scx);
    }
    if (dmg_sky_irq) {
        menu_sky_scx = sky_scx;
        disable_interrupts();
        add_LCD(menu_stat_isr);
        add_VBL(menu_vbl_isr);
        STAT_REG |= STATF_LYC;
        LYC_REG = MENU_LYC_TOP;
        set_interrupts(VBL_IFLAG | LCD_IFLAG | TIM_IFLAG);
        enable_interrupts();
    }
    // DMG: the side buttons follow the sky scroll
    uint8_t dmg_scroll = dmg_sky_irq && setting_parallax_enabled;

    SHOW_BKG;
    SHOW_SPRITES;
#if SHOW_MENU_VERSION_LABEL
    WY_REG = 136;
    WX_REG = 103;
    SHOW_WIN;
#else
    HIDE_WIN;
#endif
    DISPLAY_ON;   // (only off at boot)

    // VBlank handler: runs the parallax GDMA at the start of VBlank (CGB)
    bg_parallax_isr_start();
    fade_from_black(2);
    uint8_t prev_joy = joypad();
    uint8_t rainbow_due = 0;
    uint8_t ground_ready = 0;

    while (1) {
        if (_cpu == CGB_TYPE && setting_show_bg_enabled && setting_parallax_enabled) {
            // the sky drifts left half a pixel per frame
            uint8_t phase = (uint8_t)(-(int8_t)(frame_counter >> 1)) & 63u;
            if (phase != sky_phase) {
                sky_phase = phase;
                request_bg_parallax(phase);
            }
        }
        bg_wait_vbl();
        if (popup) WY_REG = hb_wy;
        // SGB: before the beam is there. A map about to be shown got its ground with its sky (below): a
        // frame missed right then showed the ground of 2 frames before
        if (sgb_present && !ground_ready) draw_ground(ground_x);
        ground_ready = 0;
        if (sgb_present && setting_parallax_enabled) {
            dmg_prep = sgb_title_sky(dmg_prep, (uint8_t)(sky_scx + 1u));
            if (!dmg_prep) {
                sky_scx++;
                draw_ground((uint8_t)(((uint8_t)(ground_x - GROUND_SPEED) & (GROUND_PERIOD - 1)) | GROUND_NEXT));
                ground_ready = 1;
            }
        }
        if (!popup) mc_update();   // (the box covers the ground: the icon waits, hidden)
        if (!sgb_present) draw_ground(ground_x);
        if (dmg_scroll) {
            // the next scroll position into the buffer not shown, a burst a line, as many as fit
            // before the rest of the loop and VBlank (more, and frames are dropped). A music tick
            // takes up to ~35 lines of that: with one due by then (the timer: a count is 2.2 lines)
            // either done before it comes, or early enough for both
            while (dmg_prep < TB_DMG_BURSTS) {
                uint8_t ly = LY_REG;
                if (ly >= 144u) ly = 0;
                uint8_t end = 124u;
                uint8_t due = (uint8_t)(0u - TIMA_REG);
                if (sample_playing) {
                    // the menu voice has the timer: the tick is fur_left after its last refill (up to
                    // 31 lines ago). The lines left for the copy: without the tick (~26) and the map
                    // writes worked out at the end, and a fifth of the rest for the refills
                    uint8_t gone = (uint8_t)((uint8_t)(DIV_REG - play_div) >> 2);
                    due = (uint8_t)fur_left;
                    due = (due > gone) ? (uint8_t)(due - gone) : 0u;
                    end = VOICE_END;
                    if (dmg_wait >= 6u) end += 14u;   // (the icon cut out behind a button takes the time for many frames: a frame lost rather than the sky standing still)
                    if (ly < 136u && due < (uint8_t)((136u - ly) >> 1)) end -= 26u;
                    if (dmg_prep >= TB_DMG_SIDE_BURSTS) end -= 8u;
                    if (ly >= end || (ly >= 112u && ly < 144u)) break;
                    end -= (uint8_t)(end - ly) >> 2;
                } else if (ly < 136u && due < (uint8_t)((136u - ly) >> 1)) {
                    due = (uint8_t)(ly + (due << 1));   // its line
                    end = (due > 102u) ? (uint8_t)(due - 12u) : 90u;
                }
                if ((uint8_t)(ly + 4u) >= end) break;
                uint8_t n = (uint8_t)(end - ly);
                uint8_t left = (uint8_t)(((dmg_prep < TB_DMG_SIDE_BURSTS) ? TB_DMG_SIDE_BURSTS : TB_DMG_BURSTS) - dmg_prep);
                if (n > left) n = left;
                tb_dmg_copy(dmg_prep, n, (uint8_t)(dmg_scx + 1), dmg_buf ^ 1);
                n += dmg_prep;
                if (n == TB_DMG_BURSTS) tb_dmg_plan((uint8_t)(dmg_scx + 1), dmg_buf ^ 1);
                dmg_prep = n;
            }
        }
        if ((frame_counter & 15) == 0) rainbow_due = 1;
        if (sgb_present) {
            if ((frame_counter & 31) == 0) sgb_menu(popup ? SGB_M_BOX : SGB_M_TITLE, (uint8_t)(frame_counter >> 4));
            sgb_frame();
        }
        // (~35 lines: in a frame already busy it made the loop miss VBlank, so then it waits for the next)
        if (_cpu == CGB_TYPE && rainbow_due && (LY_REG < 80u || LY_REG >= 144u)) {
            rainbow_due = 0;
            // with the box open: the rainbow into the shadow palettes only, the box's own 0 / 4 / 7
            // over it, then all written at once with the title above the box darker
            if (popup) fade_hold = 1;
            apply_rainbow_palette((uint8_t)(frame_counter >> 4));
            if (popup) {
                hb_palettes();
                fade_hold = 0;
                fade_dim_palettes(0x6Eu);
            }
        }

        uint8_t joy = joypad();
        uint8_t pressed = joy & ~prev_joy;
        prev_joy = joy;
        uint8_t old_sel = menu_sel;

        uint8_t go = (pressed & (J_A | J_START)) != 0;
        if (popup) {
            // the help box slides up from the bottom (easing out), or back down when closing
            uint8_t wy = hb_wy;
            if (hb_closing) {
                wy = (uint8_t)(wy + 8u);
                if (wy >= 144u) {   // gone: the title as it was
                    popup = hb_closing = 0;
                    HIDE_WIN;
                    sgb_menu(SGB_M_TITLE, (uint8_t)(frame_counter >> 4));
                    if (_cpu == CGB_TYPE) {
                        apply_rainbow_palette((uint8_t)(frame_counter >> 4));   // palettes 0 and 4 back
                        fade_dim_palettes(0);
                    }
                    update_menu_sprites(menu_sel);
                }
            } else if (wy > HB_Y) {
                wy = (uint8_t)(wy - (uint8_t)(((uint8_t)(wy - HB_Y) >> 2) + 1u));
            }
            hb_wy = wy;
            // UP / DOWN pick, A / START go, B closes it
            if (hb_closing) {
                go = 0;
            } else if (pressed & (J_UP | J_DOWN)) {
                popup ^= 3u;   // 1 <-> 2
                hb_draw_text((uint8_t)(popup - 1u));
            } else if (pressed & J_B) {
                hb_closing = 1;
                go = 0;
            }
        } else if (go && menu_sel == SEL_HELP) {
            popup = 1;
            sgb_menu(SGB_M_BOX, (uint8_t)(frame_counter >> 4));
            hb_draw_text(0);
            update_menu_sprites(SEL_POPUP);
            for (uint8_t i = 0; i < 4u; i++) hide_sprite((uint8_t)(MC_OAM + i));
            hb_palettes();
            // CGB: the title above the box darker (logo 1, buttons 2 5 6, sky 3; the box has 0 4 7)
            fade_dim_palettes(0x6Eu);
            WY_REG = hb_wy = 144;
            SHOW_WIN;
            go = 0;
        } else

        if (pressed & (J_LEFT | J_RIGHT)) {
            uint8_t left = (pressed & J_LEFT) != 0;
            switch (menu_sel) {
                case SEL_PLAY:     menu_sel = left ? SEL_ICON : SEL_WRENCH; break;
                case SEL_ICON:     if (!left) menu_sel = SEL_PLAY; break;
                case SEL_WRENCH:   if (left) menu_sel = SEL_PLAY; break;
                case SEL_MUSIC:    if (!left) menu_sel = SEL_SETTINGS; break;
                case SEL_SETTINGS: menu_sel = left ? SEL_MUSIC : SEL_HELP; break;
                case SEL_HELP:     if (left) menu_sel = SEL_SETTINGS; break;
            }
        } else if (pressed & J_DOWN) {
            // each big button and the ground button below it: UP goes back where DOWN came from
            if (menu_sel == SEL_PLAY) menu_sel = SEL_SETTINGS;
            else if (menu_sel == SEL_ICON) menu_sel = SEL_MUSIC;
            else if (menu_sel == SEL_WRENCH) menu_sel = SEL_HELP;
        } else if (pressed & J_UP) {
            if (menu_sel == SEL_SETTINGS) menu_sel = SEL_PLAY;
            else if (menu_sel == SEL_MUSIC) menu_sel = SEL_ICON;
            else if (menu_sel == SEL_HELP) menu_sel = SEL_WRENCH;
        }
        if (menu_sel != old_sel) update_menu_sprites(menu_sel);

        if (go) {
            fade_capture_current();   // the rainbow palette changes: fade out from the current one
            fade_to_black(2);
            menu_stop_irqs(dmg_sky_irq);
            bg_parallax_isr_stop();
            if (sgb_present) sgb_title_leave();
            HIDE_SPRITES;
            HIDE_WIN;
            for (uint8_t s = 0; s < 40; s++) hide_sprite(s);
            if (popup) {   // from the help box: back on the ? afterwards
                MENU_AT_HELP_SET();
                if (popup == 1u) return STATE_CREDITS;
                help_screen();
                MENU_AT_HELP_SET();   // (help_screen uses scratch_buf)
                return STATE_MENU;
            }
            switch (menu_sel) {
                case SEL_PLAY:
                    if (selected >= NUM_MAIN_LEVELS) selected = 0;
                    return STATE_NEW_MENU_SELECT;
                case SEL_WRENCH:   // the extra levels
                    if (selected < NUM_MAIN_LEVELS) selected = NUM_MAIN_LEVELS;
                    return STATE_LEVEL_SELECT;
                case SEL_MUSIC: return STATE_MUSIC_TEST;
                case SEL_ICON:  return STATE_ICON_SELECT;
                default:        return STATE_SETTINGS;
            }
        }

        frame_counter++;
        ground_x = (uint8_t)(ground_x - GROUND_SPEED) & (GROUND_PERIOD - 1);
    }
}

// ---------------------------------------------------------------------------------------------
// Credits (the title's help box): the title's sky, ground and running icon, with a
// text band in place of the logo and the buttons. A page at a time, wiped in and out a column a
// frame. A: the next page, B / START: back.

#define CR_PAGES 8
#define CR_HOLD  210          // frames a page stays
#define CR_DASH  41           // the dash glyph, after the font
#define CR_PASS  110          // frames a runner may take to cross (the slowest of the credits' speeds: ~103)
#define CR_PAL_LOGO 2         // CGB band palettes (the rainbow has 0, 1, 3, 4)
#define CR_PAL_TEXT 5
#define CR_PAL_ROLE 6
#define CR_PAL_HEAD 7

// '@': the logo (this row and the next), '~' heading, '^' role, else a name. Centred. The last
// row stays blank: a margin above the sky.
static const char * const cr_pages[CR_PAGES][CR_ROWS] = {
    { "", "@", "", "", "A GEOMETRY DASH", "DEMAKE FOR THE", "GAME BOY", "" },
    { "~LEAD DEVELOPERS", "~---------------", "", "SOTOS 24", "ELANGEL378", "", "^CODE MUSIC ART", "" },
    { "~MUSIC", "", "CRAFTY JUMPER", "ZIQIANGAO", "BOBAJOEJOE", "NERDBOY628", "USERSNIPER", "" },
    { "~GRAPHICS", "", "CRAFTY JUMPER", "ZIQIANGAO", "PBAXX", "FINNTENDO", "SWITCHROOT", "" },
    { "~GRAPHICS", "", "BOBAJOEJOE", "RANEDOM", "", "", "", "" },
    { "~TOOLS", "", "ZIQIANGAO", "", "~LEVELS", "", "KIRIKKSISQ", "" },
    { "~THANK YOU", "", "TFDSOFT AND THE", "FAMIDASH TEAM", "^FOR THE ASSETS", "", "", "" },
    { "~AND OF COURSE", "", "GEOMETRY DASH", "^BY ROBTOP GAMES", "", "", "~THANKS FOR PLAYING", "" },
};

// The runner of each page (| 0x80: mini). Spikes on the ground; on the ship and ball pages from
// the text band too.
static const uint8_t cr_page_mode[CR_PAGES] = {
    MODE_CUBE, MODE_SHIP, MODE_BALL, MODE_UFO, MODE_CUBE | 0x80u, MODE_BALL | 0x80u, MODE_SHIP | 0x80u, MODE_CUBE
};

// Ground spikes: the game's spike (metatile SPIKE_UP, bg_tiles.png tiles 42, 43, 58, 59) as sprites,
// 16 x 16 (tiles TL, BL, TR, BR: one 8x16 column a pair on DMG): white outline (colour 1), the
// sky's dark shade (2), black (3). Sprite tiles 120..123 (MC_TILE's are below them).
#define CR_SPIKE_TILE 120u
#define CR_SPIKE_OAM  28u     // 28..35 (CGB, 8x8: 4 a spike), 32..35 (DMG, 8x16: 2 a spike)
#define CR_SPIKE_PAL  4u
#define CR_SPIKE_Y    (GROUND_ROW * 8 - 16)   // standing on the ground
static const uint8_t cr_spike_tiles[64] = {
    0x01, 0x00, 0x03, 0x01, 0x03, 0x01, 0x07, 0x03, 0x07, 0x03, 0x0D, 0x07, 0x0D, 0x07, 0x12, 0x0F,
    0x10, 0x0F, 0x20, 0x1F, 0x20, 0x15, 0x40, 0x15, 0x40, 0x2A, 0x80, 0x00, 0x80, 0x00, 0xFF, 0x00,
    0x80, 0x00, 0xC0, 0x80, 0xC0, 0x80, 0xE0, 0xC0, 0xE0, 0xC0, 0xB0, 0xE0, 0xB0, 0xE0, 0x48, 0xF0,
    0x08, 0xF0, 0x04, 0xF8, 0x04, 0xA8, 0x02, 0xA8, 0x02, 0x54, 0x01, 0x00, 0x01, 0x00, 0xFF, 0x00,
};

// CGB: like the game's level palette 0 (famidash_bg.c): white outline, the sky's dark shade (the
// default sky RGB(1, 9, 24) has RGB(0, 4, 14): about half), black. The sky: the rainbow's (palette 0)
static void cr_spike_palette(void) {
    palette_color_t sky = shadow_bkg_palettes[0];
    palette_color_t pal[4];
    pal[0] = pal[1] = RGB(31, 31, 31);
    pal[2] = (palette_color_t)((sky >> 1) & 0x3DEFu);   // each channel halved
    pal[3] = RGB(0, 0, 0);
    fade_set_sprite_palette(CR_SPIKE_PAL, 1, pal);
}

// Once a frame, with the ground: the spikes move with it; a new one comes while the runner still
// has room to get past it. Far enough apart to land (switch, turn) between two.
static void cr_spikes(void) {
    for (uint8_t i = 0; i < 2u; i++) {
        uint8_t sx = mc_s.sp_x[i];
        if (sx) mc_s.sp_x[i] = sx = (sx > GROUND_SPEED) ? (uint8_t)(sx - GROUND_SPEED) : 0u;
    }
    if (mc_s.sp_timer) mc_s.sp_timer--;
    else if (!mc_wait && mc_x < (int16_t)(152 - ((mc_s.jump_d > 96u) ? 96u : mc_s.jump_d))) {
        uint8_t i = mc_s.sp_x[0] ? 1u : 0u;
        if (!mc_s.sp_x[i]) {
            mc_s.sp_x[i] = 184;         // just off the right edge
            mc_s.sp_timer = (uint8_t)(56u + (mc_rnd() & 31u));
            // the ship and the ball meet them on the ground and hanging from the band in turn
            // (bit 2: the next one hangs)
            uint8_t b = (uint8_t)(1u << i);
            if ((mc_mode == MODE_SHIP || mc_mode == MODE_BALL) && (mc_s.sp_up & 4u)) mc_s.sp_up |= b;
            else mc_s.sp_up &= (uint8_t)~b;
            mc_s.sp_up ^= 4u;
        }
    }
    uint8_t cgb = (_cpu == CGB_TYPE);
    uint8_t pal = sgb_present ? S_PALETTE : 0u;
    OAM_item_t *o = &shadow_OAM[cgb ? CR_SPIKE_OAM : CR_SPIKE_OAM + 4u];
    for (uint8_t i = 0; i < 2u; i++) {
        uint8_t sx = mc_s.sp_x[i];
        uint8_t up = (mc_s.sp_up >> i) & 1u;
        uint8_t y = up ? (uint8_t)(CR_TOP_Y + 16) : (uint8_t)(CR_SPIKE_Y + 16);   // OAM y of its top
        uint8_t fl = up ? S_FLIPY : 0u;
        for (uint8_t c = 0; c < 2u; c++) {   // the two 8 px columns
            uint8_t ox = (uint8_t)(sx - 16u + (c << 3));   // OAM x = screen x + 8
            uint8_t on = sx && (uint8_t)(sx + (c << 3)) > 16u && ox < 168u;
            uint8_t t = (uint8_t)(CR_SPIKE_TILE + (c << 1));
            if (cgb) {   // (upside down: the bottom tile on top)
                o->y = on ? y : 0; o->x = ox; o->tile = (uint8_t)(t + up); o->prop = CR_SPIKE_PAL | fl; o++;
                o->y = on ? (uint8_t)(y + 8u) : 0; o->x = ox; o->tile = (uint8_t)(t + 1u - up); o->prop = CR_SPIKE_PAL | fl; o++;
            } else {     // (8x16: the hardware swaps the halves)
                o->y = on ? y : 0; o->x = ox; o->tile = t; o->prop = pal | fl; o++;
            }
        }
    }
}

static const uint8_t cr_dash_tile[16] = {
    0x00,0x00, 0x00,0x00, 0x00,0x7C, 0x38,0x7C, 0x00,0x7C, 0x00,0x00, 0x00,0x00, 0x00,0x00
};

static uint8_t cr_char(char c) {
    if (c >= '0' && c <= '9') return (uint8_t)(FONT_PUSAB_START + 3 + (c - '0'));
    if (c >= 'A' && c <= 'Z') return (uint8_t)(FONT_PUSAB_START + 13 + (c - 'A'));
    if (c == '-') return (uint8_t)(FONT_PUSAB_START + CR_DASH);
    return 0;   // blank tile
}

static uint8_t cr_is_logo(uint8_t p, uint8_t r) {   // 1: the logo's top row, 2: its bottom row
    if (cr_pages[p][r][0] == '@') return 1;
    if (r && cr_pages[p][r - 1u][0] == '@') return 2;
    return 0;
}

static uint8_t cr_cell(uint8_t p, uint8_t r, uint8_t x) {
    uint8_t lg = cr_is_logo(p, r);
    if (lg) return (uint8_t)(LOGO_TILE_START + x + ((lg == 2u) ? 20u : 0u));
    const char *str = cr_pages[p][r];
    if (*str == '~' || *str == '^') str++;
    uint8_t len = (uint8_t)strlen(str);
    uint8_t x0 = (uint8_t)((20u - len) >> 1);
    return (x >= x0 && x < x0 + len) ? cr_char(str[x - x0]) : 0u;
}

// column x of page p into the band (p = CR_PAGES: blank)
static void cr_column(uint8_t p, uint8_t x) {
    uint8_t col[CR_ROWS];
    for (uint8_t r = 0; r < CR_ROWS; r++) col[r] = (p < CR_PAGES) ? cr_cell(p, r, x) : 0u;
    set_bkg_tiles(x, 0, 1, CR_ROWS, col);
}

// CGB: the band rows' palettes for page p (while the band is blank)
static void cr_attrs(uint8_t p) {
    if (_cpu != CGB_TYPE) return;
    VBK_REG = 1;
    for (uint8_t r = 0; r < CR_ROWS; r++) {
        char c = cr_pages[p][r][0];
        uint8_t pal = cr_is_logo(p, r) ? CR_PAL_LOGO : (c == '~') ? CR_PAL_HEAD : (c == '^') ? CR_PAL_ROLE : CR_PAL_TEXT;
        fill_bkg_rect(0, r, 20, 1, pal);
    }
    VBK_REG = 0;
}

// DMG sky below the band: SCX from line CR_TOP_Y to the ground (as menu_stat_isr from line 16)
static void cr_stat_isr(void) __nonbanked {
    if (LYC_REG == CR_TOP_Y - 1) {
        while (LY_REG < (uint8_t)CR_TOP_Y);
        SCX_REG = menu_sky_scx;
        LYC_REG = 119;
    } else {
        while (LY_REG < 120u);
        SCX_REG = 0;
        LYC_REG = 255;
    }
}

static void cr_vbl_isr(void) __nonbanked {
    SCX_REG = 0;
    LYC_REG = CR_TOP_Y - 1;
}

GameState update_credits_state(void) BANKED {
    fade_set_black();
    fade_hold = 1;
    fade_set_dmg_palettes(0xE4, 0xE4, 0xD2);
    HIDE_SPRITES;
    for (uint8_t s = 0; s < 40; s++) hide_sprite(s);
    HIDE_WIN;
    SCX_REG = 0;
    SCY_REG = 0;

    uint16_t frame_counter = 77 << 4;   // the rainbow at an open blue

    sky_ty0_init();
    menu_load_bg_gfx();
    static const uint8_t blank_tile[16] = { 0 };
    set_bkg_data(0, 1, blank_tile);
    fill_bkg_rect(0, 0, 32, 32, 0);
    build_ground_variants();
    setup_menu_font();
    set_bkg_data((uint8_t)(FONT_PUSAB_START + CR_DASH), 1, cr_dash_tile);
    sgb_menu(SGB_M_CREDITS, 0);
    if (sgb_present) sgb_fix_tiles(GROUND_TILE_BASE, GROUND_ROWS * GROUND_TILES_PER_ROW, SGB_T_3TO2);   // (its colour 3 would be white)

    draw_sky();
    fill_bkg_rect(0, 0, 32, CR_ROWS, 0);   // the band (DMG: all 32 columns, SCX 0 there)
    if (_cpu == CGB_TYPE) {
        VBK_REG = 1;
        fill_bkg_rect(0, 0, 20, CR_ROWS, CR_PAL_TEXT);
        fill_bkg_rect(0, GROUND_ROW, 20, GROUND_ROWS, 4); // ground: palette 4
        VBK_REG = 0;
        apply_rainbow_palette((uint8_t)(frame_counter >> 4));
        static const palette_color_t cr_pals[16] = {
            RGB8(15, 20, 35), RGB8(185, 250, 70), RGB8(60, 175, 40), RGB8(0, 0, 0),         // 2 logo
            RGB8(15, 20, 35), RGB8(0, 130, 180), RGB8(60, 210, 255), RGB8(255, 255, 255),   // 5 names
            RGB8(15, 20, 35), RGB8(210, 140, 20), RGB8(255, 225, 40), RGB8(255, 255, 255),  // 6 roles
            RGB8(15, 20, 35), RGB8(20, 150, 70), RGB8(60, 245, 120), RGB8(255, 255, 255)    // 7 headings
        };
        palette_color_t pals[16];   // fade_set_bkg_palette is banked: a RAM copy
        for (uint8_t i = 0; i < 16; i++) pals[i] = cr_pals[i];
        fade_set_bkg_palette(CR_PAL_LOGO, 1, pals);
        fade_set_bkg_palette(CR_PAL_TEXT, 3, &pals[4]);
    }
    uint8_t ground_x = 0;
    draw_ground(ground_x);

    memset(&mc_s, 0, sizeof(mc_state_t));
    mc_credits = 1;
    mc_s.page_mode = cr_page_mode[0];
    mc_s.sp_timer = 30;
    set_sprite_data(CR_SPIKE_TILE, 4, cr_spike_tiles);
    if (_cpu == CGB_TYPE) cr_spike_palette();
    mc_seed = DIV_REG | 1u;
    mc_art = (uint8_t *)(((uint16_t)mc_s.art_ram + 15u) & 0xFFF0u);
    mc_front = 0;
    bg_cube_pending = 0;
    for (uint8_t i = 0; i < 4u; i++) hide_sprite((uint8_t)(MC_OAM + i));
    mc_reset();
    if (_cpu == CGB_TYPE) SPRITES_8x8; else SPRITES_8x16;

    uint8_t sky_scx = setting_parallax_enabled ? (uint8_t)(frame_counter >> 1) : 0u;   // DMG SCX
    uint8_t sky_phase = (uint8_t)(-(int8_t)sky_scx) & 63u;                            // CGB
    if (_cpu == CGB_TYPE && setting_show_bg_enabled) {
        sky_upload(sky_phase);
    }
    uint8_t dmg_sky_irq = (_cpu != CGB_TYPE && setting_show_bg_enabled);
    if (dmg_sky_irq) {
        menu_sky_scx = sky_scx;
        disable_interrupts();
        add_LCD(cr_stat_isr);
        add_VBL(cr_vbl_isr);
        STAT_REG |= STATF_LYC;
        LYC_REG = CR_TOP_Y - 1;
        set_interrupts(VBL_IFLAG | LCD_IFLAG | TIM_IFLAG);
        enable_interrupts();
    }

    SHOW_BKG;
    SHOW_SPRITES;
    DISPLAY_ON;
    bg_parallax_isr_start();
    fade_from_black(2);

#ifdef FUR_SCHEMINGWEASEL
    if (setting_music_enabled) {
        music_play_fur(FUR_SCHEMINGWEASEL);
        music_ready = 1;
    }
#endif

    uint8_t page = 0, wipe = 0, col = 0;   // wipe: 0 in, 1 holding, 2 out
    uint8_t hold = 0;
    uint8_t prev_joy = joypad();
    cr_attrs(0);

    while (1) {
        if (_cpu == CGB_TYPE && setting_show_bg_enabled && setting_parallax_enabled) {
            uint8_t phase = (uint8_t)(-(int8_t)(frame_counter >> 1)) & 63u;
            if (phase != sky_phase) {
                sky_phase = phase;
                request_bg_parallax(phase);
            }
        }
        bg_wait_vbl();
        if (dmg_sky_irq && setting_parallax_enabled) menu_sky_scx = (uint8_t)(frame_counter >> 1);
        mc_update();
        draw_ground(ground_x);
        cr_spikes();
        sgb_frame();
        if (_cpu == CGB_TYPE && (frame_counter & 15) == 0) {
            apply_rainbow_palette((uint8_t)(frame_counter >> 4));
            cr_spike_palette();
        }

        // The runner belongs to the page: a new one only if it can cross before the page goes
        if (mc_wait == 1u) {
            uint8_t left = (wipe == 0u) ? (uint8_t)(20u - col + CR_HOLD + 20u)
                         : (wipe == 1u) ? (uint8_t)(CR_HOLD - hold + 20u) : (uint8_t)(20u - col);
            if (left < CR_PASS) mc_wait = 2;   // (held until the next page)
        }

        if (wipe == 0) {
            cr_column(page, col);
            if (++col == 20u) { wipe = 1; hold = 0; }
        } else if (wipe == 1) {
            if (++hold >= CR_HOLD) { wipe = 2; col = 0; }
        } else {
            cr_column(CR_PAGES, col);
            if (++col == 20u) {
                if (++page == CR_PAGES) break;
                cr_attrs(page);
                sgb_menu(SGB_M_CREDITS, page);
                mc_s.page_mode = cr_page_mode[page];
                if (mc_wait) mc_wait = 1;   // the page's runner comes in now (one still crossing first)
                wipe = 0; col = 0;
            }
        }

        uint8_t joy = joypad();
        uint8_t pressed = joy & ~prev_joy;
        prev_joy = joy;
        if (pressed & (J_B | J_START)) break;
        if ((pressed & J_A) && wipe == 1) hold = CR_HOLD;

        frame_counter++;
        ground_x = (uint8_t)(ground_x - GROUND_SPEED) & (GROUND_PERIOD - 1);
    }

    fade_capture_current();
    fade_to_black(2);
    if (dmg_sky_irq) {
        disable_interrupts();
        remove_LCD(cr_stat_isr);
        remove_VBL(cr_vbl_isr);
        STAT_REG &= ~STATF_LYC;
        SCX_REG = 0;
        set_interrupts(VBL_IFLAG | TIM_IFLAG);
        enable_interrupts();
    }
    bg_parallax_isr_stop();
    HIDE_SPRITES;
    for (uint8_t s = 0; s < 40; s++) hide_sprite(s);
    SPRITES_8x16;   // what the other screens expect
    SCX_REG = 0;
    SCY_REG = 0;
    if (setting_music_enabled) {   // back to the menu theme
        music_play_menu();
        music_ready = 1;
    }
    return STATE_MENU;
}

// ---------------------------------------------------------------------------------------------
// How to play (the title's help box): GD's How To Play pages. The credits' text band on top (a
// brown board), below it a still picture on the title's sky and ground, like GD's: the player's
// icons, the game's portals, orbs, pads and practice art as sprites. A / RIGHT: the next page,
// LEFT: back a page, B / START: back to the title.

#define HP_PAGES 8
#define HP_PAL_TEXT  5   // CGB band palettes: white, the words GD colours green, yellow, blue
#define HP_PAL_GREEN 6
#define HP_PAL_GOLD  7
#define HP_PAL_BLUE  2
#define HP_PAL_HINT  1   // (the logo's: no logo here)

void help_text_row(uint8_t p, uint8_t r, uint8_t *tiles, uint8_t *attrs) BANKED;   // help_text.c

// Sprite tiles (8x16 pairs; BG and sprites only share tiles 128 and up here)
#define HP_T_ICON   0u    // the page's icon
#define HP_T_SPIKE  4u
#define HP_T_ARROW  8u
#define HP_T_PORTAL 12u   // 12 tiles
#define HP_T_PAD    24u
#define HP_T_ORB    28u
#define HP_T_CP     32u
#define HP_T_PRAC   36u   // 12 tiles, CGB: the inside of its diamond at 48..51
#define HP_T_ORB_RING 52u // the orb's and the pad's outlines (level metatiles' art)
#define HP_T_PAD_RING 56u
#define HP_T_DMGI   64u   // DMG: the gameplay's orb / pad icons and portal badges (26 tiles)
#define HP_DMGI_ORB    (HP_T_DMGI + 0u)    // the yellow orb (sp_draw.c DMG_ICON_ORB_YELLOW)
#define HP_DMGI_PAD    (HP_T_DMGI + 6u)    // the yellow pad
#define HP_T_DMGP   92u   // DMG: the page's portal as DMG gameplay paints it (18 tiles)
#define HP_DMG_OBJ  (S_PALETTE | 1)   // DMG: the objects' colours in OBP1 (outline black)

// the page's icon: through mc_art_load (bank 0), into scratch_buf
static void hp_icon_tiles(const uint8_t *src) {
    mc_art = (uint8_t *)(((uint16_t)mc_s.art_ram + 15u) & 0xFFF0u);
    mc_bank = BANK(cube_icon_frames);
    mc_art_load(src);
    set_sprite_data(HP_T_ICON, 4, mc_art);
}

#define hp_n (mj_out[127])   // OAM slots used (mj_out: see hb_pals_ram)
// an 8x16 sprite at screen (x, y)
static void hp_spr(uint8_t x, uint8_t y, uint8_t tile, uint8_t prop) {
    OAM_item_t *o = &shadow_OAM[hp_n++];
    o->y = (uint8_t)(y + 16u); o->x = (uint8_t)(x + 8u); o->tile = tile; o->prop = prop;
}
// 16 x 16: tiles t (left column) and t + 2
static void hp_spr16(uint8_t x, uint8_t y, uint8_t t, uint8_t prop) {
    hp_spr(x, y, t, prop);
    hp_spr((uint8_t)(x + 8u), y, (uint8_t)(t + 2u), prop);
}
// the mode portal (famidash_sprites.c famidash_*_portal: 3 x 3 sprites, its bottom row the top one
// flipped), CGB palette pal
static void hp_portal(uint8_t x, uint8_t y, uint8_t pal) {
    if (_cpu != CGB_TYPE) {   // DMG: gameplay's look, the ring and its mode badge (HP_T_DMGP)
        for (uint8_t i = 0; i < 9u; i++)
            hp_spr((uint8_t)(x + (uint8_t)((i % 3u) << 3)), (uint8_t)(y + (uint8_t)((i / 3u) << 4)), (uint8_t)(HP_T_DMGP + (i << 1)), 0);
        return;
    }
    uint8_t prop = pal;
    for (uint8_t r = 0; r < 3u; r++) {
        for (uint8_t c = 0; c < 3u; c++) {
            uint8_t t = (uint8_t)(HP_T_PORTAL + (c << 1) + ((r == 1u) ? 6u : 0u));
            hp_spr((uint8_t)(x + (c << 3)), (uint8_t)(y + (r << 4)), t, (r == 2u) ? (uint8_t)(prop | S_FLIPY) : prop);
        }
    }
}
// orb / pad (famidash_sprites.c TWO_TILE: the right half the right tile mirrored)
static void hp_two(uint8_t x, uint8_t y, uint8_t t, uint8_t pal) {
    uint8_t prop = (_cpu == CGB_TYPE) ? pal : HP_DMG_OBJ;
    hp_spr(x, y, t, prop);
    hp_spr((uint8_t)(x + 8u), y, (uint8_t)(t + 2u), (uint8_t)(prop | S_FLIPX));
}
static void hp_arrow(uint8_t x, uint8_t y) {
    hp_spr16(x, y, HP_T_ARROW, (_cpu == CGB_TYPE) ? 7u : HP_DMG_OBJ);
}

// band row r of the page (help_text_row)
static void hp_row(uint8_t page, uint8_t r) {
    uint8_t tiles[20], attrs[20];
    help_text_row(page, r, tiles, attrs);
    set_bkg_tiles(0, r, 20, 1, tiles);
    if (_cpu == CGB_TYPE) {
        VBK_REG = 1;
        set_bkg_tiles(0, r, 20, 1, attrs);
        VBK_REG = 0;
    }
}

// CGB sprite palettes: the game's (gbc_palettes.c: 0 the player, 1 checkpoints, 3 yellow orbs and
// pads, 4 / 5 / 6 the ship / ball / UFO portals), 2 the orb / pad outlines, 7 the spike and the arrows. The practice page:
// the pause menu's Practice button colours in 4 and 3 (gameplay.c pause_menu).
static void hp_sprite_palettes(uint8_t page) {
    if (_cpu != CGB_TYPE) return;
    palette_color_t pal[32];
    for (uint8_t i = 0; i < 32u; i++) pal[i] = gbc_sprite_palettes[i];
    palette_color_t sky = shadow_bkg_palettes[0];
    pal[28] = pal[29] = RGB(31, 31, 31);
    pal[30] = (palette_color_t)((sky >> 1) & 0x3DEFu);
    pal[31] = RGB(0, 0, 0);
    pal[9] = pal[30];   // 2: the outlines (level palette 0: the sky's dark shade, white)
    pal[11] = RGB(31, 31, 31);
    if (page == 6u) {
        static const palette_color_t prac[8] = {
            RGB8(0, 0, 0), RGB8(176, 244, 176), RGB8(92, 240, 56), RGB8(255, 255, 255),   // 3: diamond
            RGB8(0, 0, 0), RGB8(255, 255, 255), RGB8(176, 232, 96), RGB8(116, 196, 52)    // 4: button
        };
        for (uint8_t i = 0; i < 8u; i++) pal[12 + i] = prac[i];
    }
    fade_set_sprite_palette(0, 8, pal);
}

static void hp_page(uint8_t page) {
    // the band
    for (uint8_t r = 0; r < 8u; r++) hp_row(page, r);

    // the picture
    const uint8_t *icon;
    switch (page) {
        case 1:  icon = SHIP_FRAME(SHIP_FRAME_LEVEL + 4); break;
        case 2:  icon = BALL_FRAME(0); break;
        case 3:
            icon = UFO_FRAME(UFO_FRAME_LEVEL);
            if (_cpu != CGB_TYPE) icon += UFO_GB_OFFSET;
            break;
        case 0:  case 5: icon = cube_icon_frames + 3u * 64u; break;   // 22.5 degrees: jumping
        default: icon = cube_icon_frames; break;
    }
    hp_icon_tiles(icon);
    hp_sprite_palettes(page);

    hp_n = 0;
    uint8_t gy = GROUND_ROW * 8u;   // the ground's top
    uint8_t spike_pal = (_cpu == CGB_TYPE) ? 7u : 0u;
    uint8_t cp_pal = (_cpu == CGB_TYPE) ? 1u : 0u;
    uint8_t ring_pal = 2u;   // CGB: the outlines (white ring, dark sky inside)
    switch (page) {
        case 0:   // cube: a jump over a spike
            hp_arrow(36, (uint8_t)(gy - 28u));
            hp_spr16(58, (uint8_t)(gy - 44u), HP_T_ICON, 0);
            hp_spr16(84, (uint8_t)(gy - 16u), HP_T_SPIKE, spike_pal);
            break;
        case 1:   // ship / ball / UFO: through the portal
        case 2:
        case 3:
            if (_cpu != CGB_TYPE) help_load_tiles(HP_T_DMGP, (uint8_t)(7u + page));   // 8 ship, 9 ball, 10 UFO
            hp_portal(24, (uint8_t)(gy - 52u), (page == 1u) ? 4u : (page == 2u) ? 5u : 6u);
            if (page == 1u) {
                hp_spr16(84, (uint8_t)(gy - 34u), HP_T_ICON, 0);
            } else if (page == 2u) {
                hp_spr16(80, (uint8_t)(gy - 16u), HP_T_ICON, 0);
                hp_arrow(98, (uint8_t)(gy - 34u));
            } else {
                hp_arrow(62, (uint8_t)(gy - 26u));
                hp_spr16(84, (uint8_t)(gy - 46u), HP_T_ICON, 0);
            }
            break;
        case 4:   // a jump from an orb (its outline behind it: a later OAM slot)
            hp_arrow(24, (uint8_t)(gy - 20u));
            if (_cpu == CGB_TYPE) {
                hp_two(48, (uint8_t)(gy - 34u), HP_T_ORB, 3);
                hp_spr16(48, (uint8_t)(gy - 34u), HP_T_ORB_RING, ring_pal);
            } else {   // DMG gameplay's orb: its icon (the right half mirrored), the ring under it
                hp_spr(48, (uint8_t)(gy - 34u), HP_DMGI_ORB, 0);
                hp_spr(56, (uint8_t)(gy - 34u), HP_DMGI_ORB, S_FLIPX);
                hp_spr16(48, (uint8_t)(gy - 34u), HP_T_ORB_RING, 0);
            }
            hp_arrow(70, (uint8_t)(gy - 50u));
            hp_spr16(90, (uint8_t)(gy - 54u), HP_T_ICON, 0);
            break;
        case 5:   // a pad on the ground
            if (_cpu == CGB_TYPE) {
                hp_two(52, (uint8_t)(gy - 16u), HP_T_PAD, 3);
                hp_spr16(52, (uint8_t)(gy - 16u), HP_T_PAD_RING, ring_pal);
            } else {   // DMG gameplay's pad: its icon (one 8x16 sprite, centred, in the cell's
                       // bottom half) in front of the pad (the level's outline metatile)
                hp_spr(56, (uint8_t)(gy - 8u), HP_DMGI_PAD, 0);
                hp_spr16(52, (uint8_t)(gy - 16u), HP_T_PAD_RING, 0);
            }
            hp_arrow(70, (uint8_t)(gy - 36u));
            hp_spr16(90, (uint8_t)(gy - 52u), HP_T_ICON, 0);
            break;
        case 6:   // the pause menu's Practice button (pause_button_tiles.c draw_pause_menu_sprites)
            for (uint8_t c = 0; c < 3u; c++) {
                uint8_t t = (uint8_t)(HP_T_PRAC + (c << 2));
                uint8_t prop = (_cpu == CGB_TYPE) ? 4u : 0u;
                hp_spr((uint8_t)(68u + (c << 3)), (uint8_t)(gy - 44u), t, prop);
                hp_spr((uint8_t)(68u + (c << 3)), (uint8_t)(gy - 28u), (uint8_t)(t + 2u), prop);
            }
            if (_cpu == CGB_TYPE) {   // the inside of its diamond
                hp_spr(76, (uint8_t)(gy - 44u), (uint8_t)(HP_T_PRAC + 12u), 3);
                hp_spr(76, (uint8_t)(gy - 28u), (uint8_t)(HP_T_PRAC + 14u), 3);
            }
            break;
        default:  // checkpoints behind the player
            hp_spr16(40, (uint8_t)(gy - 24u), HP_T_CP, cp_pal);
            hp_spr16(72, (uint8_t)(gy - 24u), HP_T_CP, cp_pal);
            hp_spr16(104, (uint8_t)(gy - 16u), HP_T_ICON, 0);
            break;
    }
    for (uint8_t i = hp_n; i < 40u; i++) shadow_OAM[i].y = 0;
}

static void help_screen(void) {
    fade_set_black();
    fade_hold = 1;
    fade_set_dmg_palettes(0xE4, 0xE4, 0x6C);   // OBP1: the objects (colour 1 black, 3 light)
    HIDE_SPRITES;
    for (uint8_t s = 0; s < 40; s++) hide_sprite(s);
    HIDE_WIN;
    SCX_REG = 0;
    SCY_REG = 0;

    sky_ty0_init();
    menu_load_bg_gfx();
    static const uint8_t blank_tile[16] = { 0 };
    set_bkg_data(0, 1, blank_tile);
    fill_bkg_rect(0, 0, 32, 32, 0);
    build_ground_variants();
    setup_menu_font();
    hb_load_gfx();   // (the < > glyphs: HB_LT, HB_ARROW)
    sgb_menu(SGB_M_HOWTO, 0);
    if (sgb_present) sgb_fix_tiles(GROUND_TILE_BASE, GROUND_ROWS * GROUND_TILES_PER_ROW, SGB_T_3TO2);
    if (_cpu == CGB_TYPE) draw_sky();   // (DMG: no sky, like DMG gameplay)
    fill_bkg_rect(0, 0, 32, CR_ROWS, 0);   // the band
    if (_cpu == CGB_TYPE) {
        VBK_REG = 1;
        fill_bkg_rect(0, 0, 20, CR_ROWS, HP_PAL_TEXT);
        fill_bkg_rect(0, GROUND_ROW, 20, GROUND_ROWS, 4); // ground: palette 4
        VBK_REG = 0;
        apply_rainbow_palette(77);   // the title's open blue, still
        // the band: the settings board's brown and its text colours (white, then GD's word colours):
        // brown, black shadow, the letter's corner pixels (the colour at 68 %, white: grey), letter
#define HP_BROWN RGB8(153, 78, 0), RGB8(0, 0, 0)
        static const palette_color_t hp_pals[20] = {
            HP_BROWN, RGB8(173, 173, 173), RGB8(255, 255, 255),   // 5 text
            HP_BROWN, RGB8(54, 163, 27),   RGB8(80, 240, 40),     // 6 green
            HP_BROWN, RGB8(173, 156, 14),  RGB8(255, 230, 20),    // 7 yellow
            HP_BROWN, RGB8(48, 122, 173),  RGB8(70, 180, 255),    // 2 blue
            HP_BROWN, RGB8(163, 129, 95),  RGB8(240, 190, 140)    // 1 the page
        };
        palette_color_t pals[20];   // fade_set_bkg_palette is banked: a RAM copy
        for (uint8_t i = 0; i < 20u; i++) pals[i] = hp_pals[i];
        fade_set_bkg_palette(HP_PAL_TEXT, 3, pals);
        fade_set_bkg_palette(HP_PAL_BLUE, 1, &pals[12]);
        fade_set_bkg_palette(HP_PAL_HINT, 1, &pals[16]);
    }
    draw_ground(0);

    // sprite tiles
    set_sprite_data(HP_T_SPIKE, 4, cr_spike_tiles);
    help_load_tiles(HP_T_ARROW, 7);
    help_load_tiles(HP_T_ORB_RING, 5);
    help_load_tiles(HP_T_PAD_RING, 6);
    help_load_tiles(HP_T_PORTAL, 0);
    help_load_tiles(HP_T_PAD, 1);
    help_load_tiles(HP_T_ORB, 2);
    help_load_tiles(HP_T_CP, 3);
    help_load_tiles(HP_T_PRAC, 4);
    if (_cpu != CGB_TYPE) help_load_dmg_icons(HP_T_DMGI);
    SPRITES_8x16;

    if (_cpu == CGB_TYPE && setting_show_bg_enabled) {
        sky_upload(0);
    }

    uint8_t page = 0;
    hp_page(page);
    SHOW_BKG;
    SHOW_SPRITES;
    DISPLAY_ON;
    fade_from_black(2);

    uint8_t prev_joy = joypad();
    while (1) {
        wait_vbl_done();
        uint8_t joy = joypad();
        uint8_t pressed = joy & ~prev_joy;
        prev_joy = joy;
        if (pressed & (J_B | J_START)) break;
        if (pressed & (J_A | J_RIGHT)) {
            if (page + 1u == HP_PAGES) {
                if (pressed & J_A) break;   // A on the last page: done
            } else {
                hp_page(++page);
            }
        } else if ((pressed & J_LEFT) && page) {
            hp_page(--page);
        }
    }

    fade_capture_current();
    fade_to_black(2);
    HIDE_SPRITES;
    for (uint8_t s = 0; s < 40; s++) hide_sprite(s);
    SCX_REG = 0;
    SCY_REG = 0;
}
