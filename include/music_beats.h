// The music's hits, for the pulsing rods (sp_draw.c). The Furnace songs' timelines:
// tools/convert_furnace.py (furnace_beats_*.c, fur_beats_poll in furnace_songs.h).
#ifndef MUSIC_BEATS_H
#define MUSIC_BEATS_H

#include <gb/gb.h>
#include <stdint.h>

#define MUSIC_HIT_WEAK 1
#define MUSIC_HIT_STRONG 2
#define MUSIC_HIT_FAKE 3     // the drums have been silent a second or more: a beat of the song's tempo

extern volatile uint16_t music_ticks;   // Furnace ticks since the song started (main.c)

#endif
