// What is still to come: menus, saves, sound. The settings are as they are the first time
#include "play.h"
#include "gbc.h"
#include "settings.h"
#include "stats.h"
extern uint8_t seen;

void menus_run(void) { for (;;) play(level_pick); }
static void level_next(uint8_t back) {
    if (back) level_pick = (level_pick ? level_pick : ws_level_count) - 1u;
    else if (++level_pick >= ws_level_count) level_pick = 0;
}
// Until there are menus: left and right go to another level, OPTION goes on
uint8_t pause_run(void) {
    uint8_t was = 0xFF, on = mus_on;
    mus_stop();
    for (;;) {
        uint8_t v = vbl_n;
        while (v == vbl_n) halt();
        uint8_t j = joypad(), down = j & (uint8_t)~was;
        was = j;
        if (down & J_START) { if (on) mus_go(); seen = vbl_n; return 0; }
        if (down & (J_LEFT | J_RIGHT)) { level_next(down & J_LEFT); return PAUSE_MENU; }
    }
}
uint8_t practice, cp_n, new_best;
void practice_song(void) {}
void cp_frame(uint8_t down) {}
void cp_take(void) {}
void cp_draw(void) {}
void cp_remove(void) {}
void tiles_back(void) {}
void new_best_frame(uint8_t f) {}
void run_save(void) {}
void stats_save(void) {}
uint8_t level_complete(void) { mus_stop(); level_next(0); return 0; }
uint8_t setting_music_enabled = 1, setting_sfx_enabled = 1, setting_dmg_gradient, setting_dmg_30fps, setting_bold_spikes, setting_show_bg_enabled = 1;
uint8_t setting_parallax_enabled = 1, setting_effects_enabled = 1, setting_show_percent = 1, setting_trail = 1, setting_old_ship_cam, setting_cube_cam;
uint8_t setting_auto_checkpoints = 1, setting_flip_ab, setting_bg_stripes, setting_bg_shades = 1;
uint16_t stat_jumps, stat_attempts;
