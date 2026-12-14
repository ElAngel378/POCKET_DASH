#ifndef END_WALL_H
#define END_WALL_H

#include <gb/gb.h>
#include <stdint.h>

// The level end's pull into the end wall (end_wall.c)
#define END_PULL_FRAMES 60      // GDA's TOTAL_CUTSCENE_FRAMES

#define END_PULL_CLEAR 0        // the player is not at the wall yet
#define END_PULL_CUT   1        // partly behind it: needs its image cut for this frame
#define END_PULL_GONE  2        // all of it behind it: not drawn

extern uint8_t end_x0, end_y0;  // the player on screen when the pull starts
extern uint8_t end_x, end_y;    // ... in this frame
extern uint8_t end_nx, end_ny;  // ... in the next one, from end_pull_next
extern uint8_t end_ncov;        // END_PULL_* of the next one

extern uint8_t end_wall_off;    // px the wall is past where the camera stops it (a Level end object
                                // ends the level before that; 32 and more: off screen)

void end_pull_next(uint8_t f) BANKED;   // works out frame f as the next one
const uint8_t *end_pull_image(const uint8_t *src, uint8_t bank, uint8_t flipx) BANKED;

// The wall's glow and the particles it pulls in: from END_PARTICLES_AHEAD px before the camera stops
// (the wall itself is on screen for the last 16) until the level complete screen, whose discs load
// over their tiles (death_effect.h END_FX_TILE_BASE). Tiles: tools/make_end_particles.py
#define END_PARTICLES_AHEAD 104u
#define END_PARTICLE_SPRITES 16u
#define END_WALL_TILE_BASE 36
#define END_WALL_TILE_COUNT 28
extern const uint8_t end_particle_steps[128][END_PARTICLE_SPRITES * 4];
extern uint8_t end_particle_t;  // their clock: 0 starts them anew

// Draws them from OAM slot oam, returns the next free one. off: px the camera still has to go;
// ground: the ground's screen y (at most 144); shake_x: the camera's, as the level sprites get it
uint8_t end_particles_draw(uint8_t oam, uint8_t off, uint8_t ground, uint8_t shake_x) BANKED;

#endif
