#ifndef SETTINGS_H
#define SETTINGS_H

#include <stdint.h>

extern uint8_t setting_music_enabled;
extern uint8_t setting_sfx_enabled;
extern uint8_t setting_dmg_gradient;
extern uint8_t setting_dmg_30fps;
extern uint8_t setting_show_bg_enabled;
extern uint8_t setting_parallax_enabled;
extern uint8_t setting_effects_enabled;
extern uint8_t setting_show_percent;
extern uint8_t setting_old_ship_cam;   // ship camera: 0 = corridor, 1 = the cube dead zone
extern uint8_t setting_cube_cam;       // CUBE CAM: 0 = A (wide dead zone, the default), 1 = B, 2 = C (narrow zones, distance easing curves)
extern uint8_t setting_auto_checkpoints;
extern uint8_t setting_bg_stripes;     // STRIPES: 1 = Famidash-style stripes in the see-through part of objects (CGB)
extern uint8_t setting_bg_shades;      // BG SHADES: 0 (OFF) = the old parallax shades (more contrast), 1 (ON) = GDA's (brighter)
extern uint8_t setting_legacy_music;   // LEGACY: the hUGETracker songs (hUGEDriver) instead of the Furnace ones

#endif // SETTINGS_H
