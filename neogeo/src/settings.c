// The game's settings, as they are at first (there are no menus yet)
#include <stdint.h>
#include "settings.h"
uint8_t setting_music_enabled = 1, setting_sfx_enabled = 1, setting_show_bg_enabled = 1, setting_parallax_enabled = 1, setting_effects_enabled = 1,
    setting_show_percent = 1, setting_trail = 1, setting_old_ship_cam, setting_cube_cam, setting_bg_shades = 1;
uint16_t stat_jumps;                    // (nothing keeps it yet)
