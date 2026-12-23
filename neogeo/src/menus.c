// The menus' loop (the Game Boy's src/main.c): each screen returns the next one.
#include "../../ws/menu/menu.h"
#include "gbc.h"
#include "states.h"
#include "save_manager.h"
#include "settings.h"
#include "music.h"

extern const uint8_t NUM_MAIN_LEVELS;
uint8_t selected, redraw;
uint8_t save_ram[2048] __attribute__((aligned(4)));
GameState current_state = STATE_INTRO;
void play(uint8_t n);
void card_load(void);
void card_save(void);

void menus_run(void) {
    current_state = STATE_INTRO;
    card_load();
    init_save_system();
    gbc_enter();
    for (;;) {
        ws_title(0);
        card_save();
        switch (current_state) {
        case STATE_MENU: current_state = update_menu_state(); break;
        case STATE_LEVEL_SELECT: current_state = update_level_select_state(); break;
        // (back from an extra level: its list)
        case STATE_NEW_MENU_SELECT: current_state = (selected >= NUM_MAIN_LEVELS) ? update_level_select_state() : update_new_menu_select_state(); break;
        case STATE_MUSIC_TEST: current_state = update_music_test_state(); break;
        case STATE_SETTINGS: current_state = update_settings_state(); break;
        case STATE_ICON_SELECT: current_state = update_icon_select_state(); break;
        case STATE_CREDITS: current_state = update_credits_state(); break;
        case STATE_INTRO: current_state = update_intro_state(); break;
        default:
            gbc_leave();
            play(selected);
            gbc_enter();
            if (setting_music_enabled) music_play_menu();
            current_state = STATE_NEW_MENU_SELECT;
        }
    }
}
