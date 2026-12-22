#ifndef OVER_H
#define OVER_H
#include <gbdk/platform.h>
#include <stdint.h>
// The pause menu and practice mode (gg/src/over.c)
#define PRACTICE_SONG 21u       // FUR_STAYINSIDEME
enum { PAUSE_GO_ON, PAUSE_MENU, PAUSE_RESTART };
extern uint8_t cp_n;            // practice mode's checkpoints
extern uint8_t beat_bank;       // the hits of the song that plays
extern const uint8_t *beat_0;
extern volatile uint8_t mus_again;      // the song starts (again)
extern uint8_t jump_off;        // a held button does not jump until it is let go
extern const uint8_t gg_over_bank, gg_pcm_bank;
extern volatile uint8_t sfx_on;
void sfx_play(const uint8_t *p);        // A_SFX_... (gen/looks.h), over the song if there is one
void sfx_stop(void);
uint8_t pause_run(void) BANKED;
void practice_song(void) BANKED;
void cp_add(void);
void cp_remove(void) BANKED;
void cp_frame(uint8_t down) BANKED;
void cp_draw(void) BANKED;
void cp_take(void) BANKED;
void cp_tiles(void) BANKED;
#endif
