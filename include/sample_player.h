#ifndef SAMPLE_PLAYER_H
#define SAMPLE_PLAYER_H

#include <gb/gb.h>

// sample_playing
#define SAMPLE_SFX   1
#define SAMPLE_VOICE 2   // the menu theme's voice
#define SAMPLE_ENDED 3   // inside the timer interrupt only

extern volatile uint8_t sample_playing;
extern volatile uint8_t sample_keeps_music;

uint8_t sample_play_isr(void) __nonbanked;
void sample_schedule(void);
void sample_start_voice(uint8_t bank, const uint8_t *sample, uint16_t length);
void play_sample(uint8_t bank, const uint8_t *sample, uint16_t length);
void play_sample_with_music(uint8_t bank, const uint8_t *sample, uint16_t length);
uint8_t is_sample_playing(void);
void stop_sample(void);

#endif
