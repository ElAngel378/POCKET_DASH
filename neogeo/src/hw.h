#ifndef HW_H
#define HW_H
#include <stdint.h>
// ---- the console
#define VRAM_ADDR (*(volatile uint16_t *)0x3C0000)
#define VRAM_DATA (*(volatile uint16_t *)0x3C0002)
#define VRAM_STEP (*(volatile uint16_t *)0x3C0004)
#define SOUND     (*(volatile uint8_t *)0x320000)
#define JOY_1     (*(volatile uint8_t *)0x300000)       // 0: pressed. Up, down, left, right, A, B, C, D
#define JOY_START (*(volatile uint8_t *)0x380000)       // start, select
#define PALETTES  ((volatile uint16_t *)0x400000)
#define BACKDROP  PALETTES[4095]
#define SCB2 0x8000u                    // sizes
#define SCB3 0x8200u                    // y, height
#define SCB4 0x8400u                    // x
#define FIXMAP 0x7000u

// sound (sound.s): commands of the sound processor
#define SND_STOP 4u
#define SND_CRASH 5u
#define SND_COMPLETE 6u
#define SND_QUIT 7u
#define SND_PLAY 8u
#define SND_HOLD 9u                     // the song waits, goes on (20 kHz, 12)
#define SND_GO 10u
#define SND_GO_12 11u
#define SND_SONG 16u                    // + the song's number, from 1
void snd(uint8_t c);
extern uint8_t mus_on;         // a song plays; 0: it stops
extern volatile uint8_t sfx_on;         // frames a recording still plays
extern uint8_t mus_hold;
void wait_vbl(void);
#endif
