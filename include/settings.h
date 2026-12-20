#ifndef SETTINGS_H
#define SETTINGS_H

#include <stdint.h>

extern uint8_t setting_music_enabled;
extern uint8_t setting_sfx_enabled;
extern uint8_t setting_dmg_gradient;
extern uint8_t setting_dmg_30fps;
extern uint8_t setting_bold_spikes;    // BOLD SPIKES: the spikes' borders a pixel thicker (DMG, not SGB)
extern uint8_t setting_show_bg_enabled;
extern uint8_t setting_parallax_enabled;
extern uint8_t setting_effects_enabled;   // the death animation and the screen shakes (menu: INST RESPWN, the other way round)
extern uint8_t setting_show_percent;
extern uint8_t setting_trail;          // TRAIL: the squares the player leaves behind (trail.h)
extern uint8_t setting_old_ship_cam;   // ship camera: 0 = corridor, 1 = the cube dead zone
extern uint8_t setting_cube_cam;       // CUBE CAM: 0 = A (wide dead zone, the default), 1 = B, 2 = C (narrow zones, distance easing curves)
extern uint8_t setting_auto_checkpoints;  // practice: places checkpoints by itself (menu: CHECKPOINTS)
extern uint8_t setting_flip_ab;           // FLIP A/B: in levels B jumps and A places checkpoints
extern uint8_t setting_music_fix;         // MUSIC FIX: the zombie step's middle write is always 09 (fur_zalt, music_select.c)
extern uint8_t setting_bg_stripes;     // STRIPES: Famidash-style stripes in the see-through part of objects (CGB): 0 off,
                                       // STRIPES_A (the parallax stripes move with the panels), STRIPES_B (fixed columns)
#define STRIPES_A 1u
#define STRIPES_B 2u
                                       // (settings menu: BG MODE sets the stripes and the shades together)
extern uint8_t setting_bg_shades;      // BG SHADES: 0 (OFF) = the old parallax shades (more contrast), 1 (ON, the default) = GDA's (brighter)

#endif // SETTINGS_H
