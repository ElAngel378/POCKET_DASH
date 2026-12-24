#ifndef SMS_H
#define SMS_H
// The Master System version (gg/tools/build_sms.py): the Game Gear's picture in the middle of the screen, black
// around it. The same code with -DSMS; the ROM is still built for GBDK's gg target, only what the hardware does
// differently is changed: 6-bit colours, no START (the pause button), mono, and all of the 256 x 192 picture shows.
#include <gbdk/platform.h>
#include <stdint.h>
#ifdef SMS
extern volatile uint8_t sms_pause;      // frames the pause button still counts as held START
extern uint8_t sms_mono;
#undef GG_SOUND_PAN
#define GG_SOUND_PAN sms_mono           // (port 6 is the memory control there)
extern uint8_t sms_pal[32];
void sms_colours(const uint8_t *p);     // 32 Game Gear colours -> sms_pal
extern volatile uint8_t sms_level;      // a level shows: the line interrupt turns the picture on and off
#define SMS_BLACK 0x09FBu               // a cell of the borders: tile 507 (free memory of the sprite table), palette 1
#define MASK_TILE 70u                   // black sprites over the picture's edges: the pair FIX 33
#define MASKS 18u
// the borders left and right of a level (gg/src/side.c)
extern uint8_t sd_vt, sd_r, sd_b, sd_n;
extern const uint8_t *sd_p;
void pal_ready(void);                   // the colours for the next win_upload, before its time comes
void side_frame(void);                  // after view_set: what enters and leaves the picture this frame
void side_trim(uint8_t *buf, uint8_t s); // a column just made: black outside
void side_ahead(void);                  // the next cell's map column, made in a frame with little to do
void sky_fits(uint8_t start, uint8_t need);
void side_row(void);
void side_start(void);
void side_still(uint8_t on) __banked;   // the map stands on whole cells (pause, LEVEL COMPLETE): no sprites needed
#endif
#endif
