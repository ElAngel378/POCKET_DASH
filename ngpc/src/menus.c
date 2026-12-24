// The menus' loop (the Game Boy's src/main.c): each screen returns the next one.
#include "../menu/menu.h"
#include "gbc.h"
#include "states.h"
#include "save_manager.h"
#include "settings.h"
#include "music.h"

extern const uint8_t NUM_MAIN_LEVELS;
extern uint8_t gbc_gap, gbc_clear;
uint8_t selected, redraw;
GameState current_state;
void play(uint8_t n);
void save_load(void);
void save_flush(void);

void menus_run(void) {
    current_state = STATE_INTRO;
    save_load();
    init_save_system();
    gbc_enter();
    for (;;) {
        ws_title(0);
        save_flush();
        // the console's 8 more lines: a row that may be there twice. Between the arrows and the level card, the board's chains
        // (without the arrow next to them), above everything
        gbc_gap = 32; gbc_clear = 0;
        switch (current_state) {
        case STATE_MENU: current_state = update_menu_state(); break;
        case STATE_LEVEL_SELECT: gbc_gap = 24; gbc_clear = 4; current_state = update_level_select_state(); break;
        // (back from an extra level: its list)
        case STATE_NEW_MENU_SELECT:
            if (selected >= NUM_MAIN_LEVELS) { gbc_gap = 24; gbc_clear = 4; current_state = update_level_select_state(); }
            else current_state = update_new_menu_select_state();
            break;
        case STATE_MUSIC_TEST: current_state = update_music_test_state(); break;
        case STATE_SETTINGS: gbc_gap = 24; gbc_clear = 4; current_state = update_settings_state(); break;
        case STATE_ICON_SELECT: gbc_gap = 8; current_state = update_icon_select_state(); break;
        case STATE_CREDITS: current_state = update_credits_state(); break;
        case STATE_INTRO: gbc_gap = 40; current_state = update_intro_state(); break;
        default:
            gbc_leave();
            play(selected);
            gbc_enter();
            if (setting_music_enabled) music_play_menu();
            current_state = STATE_NEW_MENU_SELECT;
        }
    }
}
