#pragma bank 28

#include <gb/gb.h>
#include <string.h>
#include "music.h"
#include <gb/cgb.h>
#include "states.h"
#include "settings_bg.h"
#include "sample_player.h"
#include "sfx_data.h"
#include "save_manager.h"
#include "collision.h"
#include "fade.h"

BANKREF(state_settings)

#define FONT_PUSAB_START 0xD0
extern const unsigned char FontPusab[];
extern uint8_t music_ready;

void setup_menu_font(void) BANKED;

// Custom font tiles: < (39), > (40), - (41), : (42)
const uint8_t extra_font_tiles[4 * 16] = {  // also used by state_level_complete.c (same bank)
    // 39: Left arrow <: 40 mirrored
    0x00,0x00, 0x04,0x0C, 0x1C,0x3C, 0x7C,0xFC, 0x7C,0xFC, 0x1C,0x3C, 0x04,0x0C, 0x00,0x00,
    // 40: Right arrow cursor > (White body color 3, dark outline color 2)
    0x00,0x00, 0x20,0x30, 0x38,0x3C, 0x3E,0x3F, 0x3E,0x3F, 0x38,0x3C, 0x20,0x30, 0x00,0x00,
    // 41: Dash -
    0x00,0x00, 0x00,0x00, 0x00,0x7C, 0x38,0x7C, 0x00,0x7C, 0x00,0x00, 0x00,0x00, 0x00,0x00,
    // 42: Colon :
    0x00,0x00, 0x00,0x30, 0x10,0x38, 0x00,0x30, 0x00,0x30, 0x10,0x38, 0x00,0x30, 0x00,0x00
};

// Setting item definitions
typedef enum {
    SETTING_TYPE_TOGGLE = 0,
    SETTING_TYPE_CHOICE,
    SETTING_TYPE_ACTION
} SettingType;

typedef struct {
    const char *name;
    SettingType type;
    uint8_t *val_ptr;
    uint8_t min_val;
    uint8_t max_val;
    const char * const *val_labels;
    void (*on_change)(uint8_t new_val);
    uint8_t page;       // page (bits 0, 1) and where the row shows (SP_*)
} SettingItem;

// The pages: the title row shows the page's name (< AUDIO >); LEFT / RIGHT there, or SELECT
// anywhere, turn the page
#define SP_DMG_ONLY 4u      // GRADIENT, 30 FPS, BOLD SPIKES: on DMG only
#define SP_LOOK     8u      // DMG LOOK: only where there is a choice, not on a plain DMG
#define NUM_PAGES   3u

#include "settings.h"
#include "scratch.h"
#include "sgb.h"
#include "sgb_menu.h"
#include "sgb_border.h"
#include "dmg_look.h"

static const char * const toggle_labels[] = { "OFF", "ON" };
static const char * const ship_cam_labels[] = { "A", "B" };
static const char * const cube_cam_labels[] = { "A", "B", "C" };
static const char * const show_bg_labels[] = { "ON", "OFF", "STA" };
static const char * const bg_mode_labels[] = { "A", "B", "C", "D" };
static const char * const inst_respawn_labels[] = { "ON", "OFF" };   // (EFFECTS the other way round)
static const char * const checkpoints_labels[] = { "OFF", "AUTO" };

// Two rows that each stand for two settings (ui_load, on_show_bg_change, on_bg_mode_change)
#define SHOW_BG_ON  0u
#define SHOW_BG_OFF 1u
#define SHOW_BG_STA 2u      // a still background (no parallax)
// (in scratch_buf, which nothing else uses here: WRAM is full)
#define ui_show_bg scratch_buf[0]
#define ui_look    scratch_buf[2]   // DMG LOOK: 1 on (dmg_look.h)
#define ui_bg_mode scratch_buf[1]   // BG MODE: 0 A .. 3 D, bg_modes
// The background boxes' shades (0 the old ones, more contrast; 1 GDA's, brighter) and the stripes
// instead of a flat box of sky behind spikes and other objects (CGB: STRIPES_A they move with the
// panels, STRIPES_B fixed columns, like Famidash)
static const uint8_t bg_modes[4][2] = { { 0, 0 }, { 1, 0 }, { 0, STRIPES_A }, { 0, STRIPES_B } };

static void ui_load(void) {
    ui_show_bg = !setting_show_bg_enabled ? SHOW_BG_OFF : setting_parallax_enabled ? SHOW_BG_ON : SHOW_BG_STA;
    // (bg_modes the other way. Not a search through it: SDCC 4.5 compared setting_bg_stripes with
    // itself there, and every mode without shades showed as D)
    ui_look = (dmg_look_on() == 1u);
    ui_bg_mode = setting_bg_shades ? 1u : (setting_bg_stripes == STRIPES_A) ? 2u : (setting_bg_stripes == STRIPES_B) ? 3u : 0u;
}

static void stop_music_safe(void) {
    disable_interrupts();
    music_ready = 0;
    NR12_REG = 0; NR14_REG = 0x80;
    NR22_REG = 0; NR24_REG = 0x80;
    NR30_REG = 0;
    NR42_REG = 0; NR44_REG = 0x80;
    enable_interrupts();
}

static void on_music_toggle(uint8_t new_val) {
    if (!new_val) {
        stop_music_safe();
    } else {
        music_play_menu();
        music_ready = 1;
    }
    save_game_data();
}

static void on_sfx_toggle(uint8_t new_val) {
    if (new_val) {
        play_sample_with_music(BANK_SFX_DATA, play_sound_data, PLAY_SOUND_LEN);
    }
    save_game_data();
}

static void on_show_bg_change(uint8_t new_val) {
    setting_show_bg_enabled = (new_val != SHOW_BG_OFF);
    setting_parallax_enabled = (new_val == SHOW_BG_ON);
    save_game_data();
}

static void on_bg_mode_change(uint8_t new_val) {
    setting_bg_shades = bg_modes[new_val][0];
    setting_bg_stripes = bg_modes[new_val][1];
    save_game_data();
}

static void on_setting_change(uint8_t new_val) {
    (void)new_val;
    save_game_data();
}

static void reset_audio_full(void);

// MUSIC FIX: the sound chip is tested again with the new setting (sound_init); the menu music
// starts again as the screen closes
static void on_music_fix(uint8_t new_val) {
    (void)new_val;
    reset_audio_full();
    sound_init();
    save_game_data();
}

static const SettingItem settings_list[] = {
    // AUDIO
    { "MUSIC",        SETTING_TYPE_TOGGLE, &setting_music_enabled,    0, 1, toggle_labels, on_music_toggle, 0 },
    { "SFX",          SETTING_TYPE_TOGGLE, &setting_sfx_enabled,      0, 1, toggle_labels, on_sfx_toggle, 0 },
    { "MUSIC FIX",    SETTING_TYPE_TOGGLE, &setting_music_fix,        0, 1, toggle_labels, on_music_fix, 0 },
    // VISUALS
    { "GRADIENT",     SETTING_TYPE_TOGGLE, &setting_dmg_gradient,     0, 1, toggle_labels, on_setting_change, 1 | SP_DMG_ONLY },
    { "30 FPS",       SETTING_TYPE_TOGGLE, &setting_dmg_30fps,        0, 1, toggle_labels, on_setting_change, 1 | SP_DMG_ONLY },
    { "BOLD SPIKES",  SETTING_TYPE_TOGGLE, &setting_bold_spikes,      0, 1, toggle_labels, on_setting_change, 1 | SP_DMG_ONLY },
    { "SHOW BG",      SETTING_TYPE_CHOICE, &ui_show_bg,               0, 2, show_bg_labels, on_show_bg_change, 1 },
    { "BG MODE",      SETTING_TYPE_CHOICE, &ui_bg_mode,               0, 3, bg_mode_labels, on_bg_mode_change, 1 },
    { "TRAIL",        SETTING_TYPE_TOGGLE, &setting_trail,            0, 1, toggle_labels, on_setting_change, 1 },
    { "SHOW %",       SETTING_TYPE_TOGGLE, &setting_show_percent,     0, 1, toggle_labels, on_setting_change, 1 },
    { "DMG LOOK",     SETTING_TYPE_ACTION, &ui_look,                  0, 1, toggle_labels, NULL, 1 | SP_LOOK },  // A: the other one, and a restart
    // GAMEPLAY
    { "INST RESPWN",  SETTING_TYPE_TOGGLE, &setting_effects_enabled,  0, 1, inst_respawn_labels, on_setting_change, 2 },
    { "CUBE CAM",     SETTING_TYPE_CHOICE, &setting_cube_cam,         0, 2, cube_cam_labels, on_setting_change, 2 },
    { "SHIP CAM",     SETTING_TYPE_TOGGLE, &setting_old_ship_cam,     0, 1, ship_cam_labels, on_setting_change, 2 },
    { "CHECKPOINT",   SETTING_TYPE_TOGGLE, &setting_auto_checkpoints, 0, 1, checkpoints_labels, on_setting_change, 2 },
    { "FLIP A/B",     SETTING_TYPE_TOGGLE, &setting_flip_ab,          0, 1, toggle_labels, on_setting_change, 2 },
    { "WIPE SAVE",    SETTING_TYPE_ACTION, NULL,                      0, 0, NULL, NULL, 2 }   // opens the wipe box
};
#define NUM_ITEMS ((uint8_t)(sizeof(settings_list) / sizeof(settings_list[0])))
static const char * const page_names[NUM_PAGES] = { "AUDIO", "VISUALS", "GAMEPLAY" };

// The rows of the page shown: indexes into settings_list (scratch_buf, see ui_show_bg)
#define page_items (scratch_buf + 8)
#define ui_page    scratch_buf[3]
#define ui_count   scratch_buf[4]
static void page_load(void) {
    uint8_t hide = ((_cpu == CGB_TYPE || sgb_present) ? SP_DMG_ONLY : 0u) | ((dmg_look_on() == 0xFFu) ? SP_LOOK : 0u);
    uint8_t n = 0;
    for (uint8_t i = 0; i < NUM_ITEMS; i++) {
        uint8_t pg = settings_list[i].page;
        if ((pg & 3u) == ui_page && !(pg & hide)) page_items[n++] = i;
    }
    ui_count = n;
}
#define SET_ITEM(i) (page_items[i])
#define NUM_SETTINGS ui_count
#define VISIBLE_ROWS 5

static void reset_audio_full(void) {  // (declared above)
    disable_interrupts();
    stop_sample();
    music_ready = 0;
    sample_playing = 0;
    sample_keeps_music = 0;

    NR52_REG = 0x80;
    NR50_REG = 0x77;
    NR51_REG = 0xFF;

    NR12_REG = 0; NR14_REG = 0x80;
    NR22_REG = 0; NR24_REG = 0x80;
    NR30_REG = 0;
    NR42_REG = 0; NR44_REG = 0x80;

    enable_interrupts();
}

// The table: columns 1..18 (settings_bg.c's, a column wider on both sides). The rows' text takes all
// of its inside, the cursor is a sprite left of the table.
#define ROW_X     2u
#define ROW_COLS  16u
#define ROW_Y(r)  ((uint8_t)(5u + ((r) << 1)))
#define PAL_BOARD 2u
#define PAL_RED   6u      // CGB: the board with red letters (no tile of settings_bg uses it)
#define PAL_BLUE  4u      // and with blue ones (free once the chains take palette 5, which has their two colours)

static uint8_t text_tile(char c) {
    if (c >= 'A' && c <= 'Z') return (uint8_t)(FONT_PUSAB_START + 13 + (c - 'A'));
    if (c >= '0' && c <= '9') return (uint8_t)(FONT_PUSAB_START + 3 + (c - '0'));
    if (c == '%') return (uint8_t)(FONT_PUSAB_START + 1);
    if (c == '/') return (uint8_t)(FONT_PUSAB_START + 2);
    if (c == '>') return (uint8_t)(FONT_PUSAB_START + 40);
    if (c == '<') return (uint8_t)(FONT_PUSAB_START + 39);
    return 0;   // the board
}

// The title row (settings_bg's row 3, columns 2..17: the frame's top, SETTINGS on palette 3 in
// columns 6..13) as < NAME >: the name centred, the arrows two columns in from the corners
#define TITLE_Y    3u
#define TITLE_X    2u
#define TITLE_COLS 16u
static void render_title(void) {
    uint8_t line[TITLE_COLS], attr[TITLE_COLS];
    memset(line, 0x02, TITLE_COLS);   // the frame's top
    memset(attr, 1, TITLE_COLS);
    const char *n = page_names[ui_page];
    uint8_t len = 0;
    while (n[len]) len++;
    uint8_t x = (uint8_t)((TITLE_COLS - len) >> 1);
    for (; *n; n++) { attr[x] = 3; line[x++] = text_tile(*n); }
    line[1] = text_tile('<'); attr[1] = 3;
    line[TITLE_COLS - 2u] = text_tile('>'); attr[TITLE_COLS - 2u] = 3;
    if (_cpu == CGB_TYPE) {
        VBK_REG = 1;
        set_bkg_tiles(TITLE_X, TITLE_Y, TITLE_COLS, 1, attr);
        VBK_REG = 0;
    }
    set_bkg_tiles(TITLE_X, TITLE_Y, TITLE_COLS, 1, line);
}

static void render_setting_row(uint8_t visible_row, uint8_t item_idx) {
    uint8_t row_y = ROW_Y(visible_row);
    uint8_t line[ROW_COLS];
    memset(line, 0, ROW_COLS);
    if (item_idx >= NUM_SETTINGS) {   // past the page's last row: the board
        set_bkg_tiles(ROW_X, row_y, ROW_COLS, 1, line);
        return;
    }
    const SettingItem *item = &settings_list[SET_ITEM(item_idx)];

    // the name at the left, the value at the right
    uint8_t x = 0;
    for (const char *n = item->name; *n; n++) line[x++] = text_tile(*n);
    if (item->val_ptr) {
        const char *v = item->val_labels[*item->val_ptr];
        uint8_t len = 0;
        while (v[len]) len++;
        x = (uint8_t)(ROW_COLS - len);
        while (*v) line[x++] = text_tile(*v++);
    }

    if (_cpu == CGB_TYPE) {
        VBK_REG = 1;
        fill_bkg_rect(ROW_X, row_y, ROW_COLS, 1, !item->val_ptr ? PAL_RED : PAL_BOARD);
        VBK_REG = 0;
    }
    set_bkg_tiles(ROW_X, row_y, ROW_COLS, 1, line);
}

#define SEL_TITLE 0xFFu
static void render_all_settings(uint8_t current_sel, uint8_t scroll_offset) {
    for (uint8_t r = 0; r < VISIBLE_ROWS; r++) render_setting_row(r, (uint8_t)(scroll_offset + r));
    // SEL_TITLE: on the title row
    move_sprite(0, 7u, (uint8_t)(((current_sel == SEL_TITLE ? TITLE_Y : ROW_Y(current_sel - scroll_offset)) << 3) + 16u));
}

// ---- WIPE SAVE's box: the window, the title's help box again (state_menu.c). UP / DOWN pick, START
// and A together wipe, B closes it.
#define WB_ROWS 11u
#define WB_Y    (144u - WB_ROWS * 8u)
#define WB_WAIT 75u       // frames the "wiped" line stays
#define WB_KEYS (J_START | J_A)

// A line of text in row y of the box, from column x of its inside. CGB: $blue$, #red#
static void wb_text(uint8_t y, uint8_t x, const char *str) {
    uint8_t line[18], attr[18];
    uint8_t pal = PAL_BOARD;
    memset(line, 0, 18);
    memset(attr, PAL_BOARD, 18);
    for (; *str; str++) {
        if (*str == '$' || *str == '#') {
            pal = (pal != PAL_BOARD) ? PAL_BOARD : (*str == '$') ? PAL_BLUE : PAL_RED;
            continue;
        }
        attr[x] = pal;
        line[x++] = text_tile(*str);
    }
    if (_cpu == CGB_TYPE) {
        VBK_REG = 1;
        set_win_tiles(1, y, 18, 1, attr);
        VBK_REG = 0;
    }
    set_win_tiles(1, y, 18, 1, line);
}

static void wb_options(uint8_t sel) {
    static const char * const opts[3] = { "  WIPE PROGRESS", "  WIPE MEMORY", "  #WIPE ALL#" };
    static const char * const what[3] = { "LEVELS AND COINS", "SETTINGS AND ICON", "EVERYTHING" };
    static const uint8_t what_x[3] = { 1, 0, 4 };
    for (uint8_t o = 0; o < 3u; o++) {
        wb_text((uint8_t)(2u + o), 1, opts[o]);
        if (o == sel) set_win_tile_xy(2, (uint8_t)(2u + o), text_tile('>'));
    }
    wb_text(6, what_x[sel], what[sel]);
    wb_text(8, 0, "PRESS $START$ AND $A$");
}

static void wb_build(void) {
    for (uint8_t y = 0; y < WB_ROWS; y++) {
        // (settings_bg's frame: top 2 .. 4, sides 5 6, bottom 7 .. 9 24 25)
        uint8_t l = 5, m = 0, r = 6;
        if (y == 0u) { l = 3; m = 2; r = 4; }
        else if (y == WB_ROWS - 1u) { l = 24; m = 7; r = 25; }
        uint8_t edge = (m != 0u);
        for (uint8_t k = 0; ; k++) {   // the tiles, then (CGB) the attributes
            fill_win_rect(1, y, 18, 1, m);
            set_win_tile_xy(0, y, l);
            set_win_tile_xy(19, y, r);
            if (y == WB_ROWS - 1u) {
                set_win_tile_xy(9, y, k ? 7 : 8);
                set_win_tile_xy(10, y, k ? 7 : 9);
            }
            if (k || _cpu != CGB_TYPE) break;
            VBK_REG = 1;
            m = edge ? 1 : PAL_BOARD;
            l = r = edge ? 7 : 1;
        }
        VBK_REG = 0;
    }
}

// Wipes as picked. Returns 1 when the whole save went: the game restarts.
static uint8_t wb_wipe(uint8_t sel) {
    if (sel == 2u) {
        clear_whole_save();
        return 1;
    }
    if (setting_sfx_enabled) play_sample_with_music(BANK_SFX_DATA, quit_sound_data, QUIT_SOUND_LEN);
    if (sel == 0u) {
        clear_all_level_saves();
        wb_text(6, 2, "PROGRESS #WIPED#");
    } else {
        if (dmg_look_on() == 1u) dmg_look_save(0);
        clear_settings();
        if (dmg_look_on() == 1u) return 1;   // (back to the colours: a restart)
        ui_load();
        wb_text(6, 3, "MEMORY #WIPED#");
    }
    wb_text(8, 0, "");
    return 0;
}

// Returns 1 when the game has to restart, 2 when the progress went
static uint8_t wipe_box(void) {
    uint8_t wiped = 0;
    uint8_t sel = 0, wy = 144, closing = 0, wait = 0;
    uint8_t prev_joy = J_A;
    uint8_t armed = 0;   // the A that opened the box has to be let go first
    hide_sprite(0);   // the list's cursor (render_all_settings shows it again)
    wb_build();
    wb_options(0);
    WX_REG = 7;
    WY_REG = 144;
    SHOW_WIN;
    sgb_menu(SGB_M_WIPE, 0);
    while (1) {
        wait_vbl_done();
        WY_REG = wy;
        sgb_frame();
        if (closing) {
            wy = (uint8_t)(wy + 8u);
            if (wy >= 144u) break;
            continue;
        }
        if (wy > WB_Y) wy = (uint8_t)(wy - (uint8_t)(((uint8_t)(wy - WB_Y) >> 2) + 1u));
        if (wait && --wait == 0u) wb_options(sel);

        uint8_t joy = joypad();
        uint8_t pressed = joy & ~prev_joy;
        prev_joy = joy;
        if (!(joy & WB_KEYS)) armed = 1;
        if (pressed & J_B) {
            closing = 1;
        } else if (armed && !wait && (joy & WB_KEYS) == WB_KEYS) {
            if (wb_wipe(sel)) return 1;
            if (sel == 0u) wiped = 2;
            armed = 0;
            wait = WB_WAIT;
        } else if (!wait && (pressed & (J_UP | J_DOWN))) {
            if (pressed & J_DOWN) sel = (sel == 2u) ? 0u : (uint8_t)(sel + 1u);
            else sel = (sel == 0u) ? 2u : (uint8_t)(sel - 1u);
            wb_options(sel);
        }
    }
    HIDE_WIN;
    sgb_menu(SGB_M_SETTINGS, 0);
    return wiped;
}

static void leave_settings(void) {
    fade_capture_current();
    fade_to_black(2);
    HIDE_SPRITES;
    HIDE_WIN;
    for (uint8_t s = 0; s < 40; s++) hide_sprite(s);
    SPRITES_8x16;   // what the other screens expect
    SCX_REG = 0;
    SCY_REG = 0;
}

GameState update_settings_state(void) BANKED {
    uint8_t wiped = 0;   // the progress: the SGB border shows it
    // load with the display on (off shows white); fade_from_black shows the palettes
    fade_set_black();
    fade_hold = 1;
    HIDE_SPRITES;
    for (uint8_t s = 0; s < 40; s++) hide_sprite(s);
    HIDE_WIN;
    SPRITES_8x8;

    SCX_REG = 0;
    SCY_REG = 0;

    reset_audio_full();

    fill_bkg_rect(0, 0, 32, 32, 0);

    // Load background tiles & tilemap
    set_bkg_data(0, SETTINGS_BG_TILE_COUNT, settings_bg_tiles);
    set_bkg_tiles(0, 0, SETTINGS_BG_WIDTH, SETTINGS_BG_HEIGHT, settings_bg_map);

    // white Pusab font
    setup_menu_font();
    set_bkg_data((uint8_t)(FONT_PUSAB_START + 39), 4, extra_font_tiles);

    // the cursor: the font's > as a sprite
    set_sprite_data(0, 1, extra_font_tiles + 16);
    set_sprite_tile(0, 0);
    set_sprite_prop(0, 0);

    if (_cpu == CGB_TYPE) {
        palette_color_t pals[32];   // fade_set_bkg_palette is banked: a RAM copy
        for (uint8_t i = 0; i < 32; i++) pals[i] = settings_bg_palettes[i];
        // red letters: the text's palette, its white and its grey corners red
        pals[PAL_RED * 4u] = pals[PAL_BOARD * 4u];
        pals[PAL_RED * 4u + 1u] = pals[PAL_BOARD * 4u + 1u];
        pals[PAL_RED * 4u + 2u] = RGB8(200, 60, 60);
        pals[PAL_RED * 4u + 3u] = RGB8(255, 112, 112);
        pals[PAL_BLUE * 4u] = pals[PAL_BOARD * 4u];
        pals[PAL_BLUE * 4u + 1u] = pals[PAL_BOARD * 4u + 1u];
        pals[PAL_BLUE * 4u + 2u] = RGB8(48, 122, 173);
        pals[PAL_BLUE * 4u + 3u] = RGB8(70, 180, 255);   // (How to play's blue)
        fade_set_bkg_palette(0, 8, pals);
        pals[2] = RGB8(0, 0, 0);    // the cursor: white, black outline
        pals[3] = RGB8(255, 255, 255);
        fade_set_sprite_palette(0, 1, pals);
        set_bkg_attributes(0, 0, SETTINGS_BG_WIDTH, SETTINGS_BG_HEIGHT, settings_bg_attributes);
    }

    fade_set_dmg_palettes(0xE4, 0xC4, 0xE4);   // (the cursor: black, white outline)

    sgb_menu(SGB_M_SETTINGS, 0);

    uint8_t current_sel = SEL_TITLE;   // on the page's name: LEFT / RIGHT turn the page
    uint8_t scroll_offset = 0;
    ui_load();
    ui_page = 0;
    page_load();
    render_title();
    render_all_settings(current_sel, scroll_offset);

    SHOW_BKG;
    SHOW_SPRITES;
    DISPLAY_ON;
    fade_from_black(2);

    uint8_t prev_joy = joypad();

    while (1) {
        wait_vbl_done();
        sgb_frame();

        uint8_t joy = joypad();
        uint8_t pressed = joy & ~prev_joy;
        prev_joy = joy;

        // Turn the page: SELECT, or LEFT / RIGHT on the title row
        if ((pressed & J_SELECT) || (current_sel == SEL_TITLE && (pressed & (J_LEFT | J_RIGHT)))) {
            if (pressed & J_LEFT) ui_page = ui_page ? (uint8_t)(ui_page - 1u) : (uint8_t)(NUM_PAGES - 1u);
            else ui_page = (ui_page < NUM_PAGES - 1u) ? (uint8_t)(ui_page + 1u) : 0u;
            page_load();
            if (current_sel != SEL_TITLE) current_sel = 0;
            scroll_offset = 0;
            if (setting_sfx_enabled) play_sample_with_music(BANK_SFX_DATA, play_sound_data, PLAY_SOUND_LEN);
            render_title();
            render_all_settings(current_sel, scroll_offset);
            continue;
        }

        // Navigation Up / Down (the title row is above the first one)
        if (pressed & (J_UP | J_DOWN)) {
            if (pressed & J_UP) current_sel = (current_sel == SEL_TITLE) ? (uint8_t)(NUM_SETTINGS - 1u) : current_sel ? (uint8_t)(current_sel - 1u) : SEL_TITLE;
            else current_sel = (current_sel == SEL_TITLE) ? 0u : (current_sel < NUM_SETTINGS - 1u) ? (uint8_t)(current_sel + 1u) : SEL_TITLE;
            if (current_sel == SEL_TITLE) {
                // (the rows stay where they were)
            } else if (current_sel < scroll_offset) {
                scroll_offset = current_sel;
            } else if (current_sel >= scroll_offset + VISIBLE_ROWS) {
                scroll_offset = (uint8_t)(current_sel - VISIBLE_ROWS + 1);
            }
            render_all_settings(current_sel, scroll_offset);
        }

        // Toggle / Action on Left / Right / A
        if (current_sel != SEL_TITLE && (pressed & (J_LEFT | J_RIGHT | J_A))) {
            const SettingItem *item = &settings_list[SET_ITEM(current_sel)];
            if (item->type == SETTING_TYPE_ACTION) {
                if ((pressed & J_A) && item->val_ptr) {
                    ui_look ^= 1u;
                    render_setting_row((uint8_t)(current_sel - scroll_offset), current_sel);
                    dmg_look_save(ui_look);
                    leave_settings();
                    dmg_look_restart();
                }
                if (pressed & J_A) {
                    uint8_t r = wipe_box();
                    if (r == 2u) wiped = 1;
                    if (r == 1u) {
                        leave_settings();
                        dmg_look_restart();   // boots again, without a save
                    }
                    render_all_settings(current_sel, scroll_offset);
                    prev_joy = joypad();
                }
                continue;
            }
            if (item->type == SETTING_TYPE_TOGGLE) {
                *item->val_ptr ^= 1;
            } else if (pressed & J_LEFT) {
                if (*item->val_ptr > item->min_val) (*item->val_ptr)--;
                else *item->val_ptr = item->max_val;
            } else {
                if (*item->val_ptr < item->max_val) (*item->val_ptr)++;
                else *item->val_ptr = item->min_val;
            }
            item->on_change(*item->val_ptr);
            render_setting_row((uint8_t)(current_sel - scroll_offset), current_sel);
        }

        // Exit on B or START
        if (pressed & (J_B | J_START)) {
            leave_settings();
            if (wiped) sgb_border_show(SGB_BORDER_TOTAL);
            if (setting_music_enabled && !music_ready) {
                music_play_menu();
                music_ready = 1;
            } else if (!setting_music_enabled) {
                stop_music_safe();
            }
            return STATE_MENU;
        }
    }
}

// The title's help box (state_menu.c): the board's frame tiles into BG tiles first.., the font's
// < > after them, and the palettes (12 colours: corners, edges, board) into pals
void help_box_load(uint8_t first, palette_color_t *pals) BANKED {
    // board, top, top left, top right, left, right, bottom, clasp left, clasp right, bottom left,
    // bottom right
    static const uint8_t src[11] = { 0x00, 0x02, 0x03, 0x04, 0x05, 0x06, 0x07, 0x08, 0x09, 0x18, 0x19 };
    for (uint8_t i = 0; i < 11u; i++) set_bkg_data((uint8_t)(first + i), 1, settings_bg_tiles + ((uint16_t)src[i] << 4));
    set_bkg_data((uint8_t)(first + 11u), 2, extra_font_tiles);   // < >
    for (uint8_t i = 0; i < 4u; i++) {
        pals[i] = settings_bg_palettes[7 * 4 + i];
        pals[4 + i] = settings_bg_palettes[1 * 4 + i];
        pals[8 + i] = settings_bg_palettes[2 * 4 + i];
    }
}
