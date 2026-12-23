// What is still to come: menus, saves, sound. The settings are as they are the first time
#include "play.h"
#include "gbc.h"
#include "settings.h"
#include "stats.h"

void menus_run(void) { for (;;) play(level_pick); }
uint8_t pause_run(void) {
    uint8_t up = 0;
    for (;;) {                          // START again: goes on
        uint8_t v = vbl_n;
        while (v == vbl_n) halt();
        uint8_t j = joypad() & J_START;
        if (!j) up = 1;
        else if (up) return 0;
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
uint8_t level_complete(void) { return 0; }
volatile uint8_t mus_on, mus_again, mus_out, sfx_on;
volatile uint16_t mus_frame;
void mus_start(uint8_t song) { mus_frame = 0; mus_again = 1; }
void mus_stop(void) {}
void mus_tick(void) {}
void sfx_play(uint8_t n, uint8_t vol) {}
void noise_start(void) {}
void noise_step(uint8_t f) {}
void noise_stop(void) {}
uint8_t setting_music_enabled = 1, setting_sfx_enabled = 1, setting_dmg_gradient, setting_dmg_30fps, setting_bold_spikes, setting_show_bg_enabled = 1;
uint8_t setting_parallax_enabled = 1, setting_effects_enabled = 1, setting_show_percent = 1, setting_trail = 1, setting_old_ship_cam, setting_cube_cam;
uint8_t setting_auto_checkpoints = 1, setting_flip_ab, setting_bg_stripes, setting_bg_shades = 1;
uint16_t stat_jumps, stat_attempts;
