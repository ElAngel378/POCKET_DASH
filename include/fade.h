#ifndef FADE_H
#define FADE_H

#include <gb/gb.h>
#include <gb/cgb.h>

void fade_set_bkg_palette(uint8_t first, uint8_t count, const palette_color_t *data) BANKED;
void fade_set_sprite_palette(uint8_t first, uint8_t count, const palette_color_t *data) BANKED;
void fade_set_dmg_palettes(uint8_t bgp, uint8_t obp0, uint8_t obp1) BANKED;
void fade_set_black(void) BANKED;
void fade_restore_dmg_palettes(void);   // (bank 221 only: sgb_menu.c) the DMG palettes set last, on screen
// The palettes set right now (directly, not through fade_set_*) become the fade target
void fade_capture_current(void) BANKED;
void fade_to_black(uint8_t delay_frames) BANKED;
void fade_from_black(uint8_t delay_frames) BANKED;
void fade_apply_pause_box_palettes(void) BANKED;
void fade_restore_pause_box_palettes(void) BANKED;
void fade_dim_palettes(uint8_t bkg_mask) BANKED;   // CGB: BG palettes in the mask and all sprites at half; 0: back

extern palette_color_t shadow_bkg_palettes[32];
// 1: fade_set_* only store the palettes (a menu loading behind a black screen); fade_from_black
// shows them and clears it
extern uint8_t fade_hold;

inline static uint8_t dim_dmg_byte(uint8_t pal, uint8_t step) {
    uint8_t out = 0;
    for (uint8_t shift = 0; shift < 8; shift += 2) {
        uint8_t col = ((pal >> shift) & 0x03) + step;
        if (col > 3) col = 3;
        out |= (col << shift);
    }
    return out;
}

// Mirror portal transition (CGB seamless levels): the view closes like a curtain (sky from both
// edges), gameplay switches maps, the mirrored view fades in from the sky's colour
#define MIRROR_FX_IDLE 0
#define MIRROR_FX_CLOSING 1
#define MIRROR_FX_CLOSED 2      // gameplay may switch (mirror_fx_open)
#define MIRROR_FX_OPEN 3
extern uint8_t mirror_fx_state;
void mirror_fx_frame(uint8_t scx) BANKED;
void mirror_fx_row(uint8_t maprow) BANKED;
void mirror_fx_open(void) BANKED;
void mirror_fx_cancel(void) BANKED;
void mirror_fx_vbl(void);       // the VBlank handler, its bank switched in
BANKREF_EXTERN(mirror_fx_vbl)

#endif
