// Mirror portals (the GBC's src/fade.c): the view closes like a curtain, sky from both edges to the middle, in 14 frames;
// with every colour the sky's the mirrored map is drawn; then the colours come back in 8 frames. The curtain is the
// console's windows: they cut off the level's layer and the sprites, around them is the sky's colour.
#include "play.h"
#include "settings.h"
#include <string.h>

#define CU_FRAMES 14u


uint8_t fx, fx_up;
uint16_t fx_pal[PAL_N] __attribute__((aligned(2)));
static uint8_t k;

uint16_t mix_rb, mix_g, mix_t;
void blend(uint16_t *d, const uint16_t *s, uint16_t n);     // (tools/lib.py)
// n colours, t quarters of the way from the sky's to their own
static void mix(uint8_t i, uint8_t n, uint16_t sky, uint8_t t) {
    if (!t) { for (uint16_t *q = fx_pal + i; n; n--) *q++ = sky; return; }
    if (t == 4u) { memcpy(fx_pal + i, lvl_pal + i, (uint16_t)n << 1); return; }
    mix_rb = (sky & 0xF0Fu) * (4u - t);
    mix_g = (sky & 0x0F0u) * (4u - t);
    mix_t = t;
    blend(fx_pal + i, lvl_pal + i, n);
}
static void colours(uint8_t t, uint8_t which) {
    uint16_t sky = lvl_pal[PAL_SKY];
    if (which & 1u) mix(PAL_MAP, PAL_N - PAL_MAP, sky, t);
    if (which & 2u) mix(0, 64, sky, t);
    fx_up |= which;
}

static void open_all(void) {
    v_wl = 0; v_wr = SCREEN_W - 1u;
}
void fx_reset(void) {
    fx = FX_IDLE;
    fx_up = 0;
    open_all();
    pal_put(lvl_pal, 2);
}
static void map_go(void) {              // some columns of the mirrored map
    col_goal = (view >> 4) + AHEAD;
    if (col_goal > L.w) col_goal = L.w;
    for (uint8_t n = !k ? 4u : k == 1u ? 3u : 5u; n && col_next < col_goal; n--) column_put(col_next++);
}
void fx_cancel(void) {
    if (fx < FX_LOAD) return;
    while (fx == FX_LOAD) fx_frame();
    fx = FX_IDLE;
    colours(4, 3);
    open_all();
}

// Once a frame, after the scroll values
void fx_frame(void) {
    if (fx == FX_IDLE) {
        if (player.reversed == view_rev) return;
        fx = FX_CLOSE;
        k = 0;
        hud_trail_reset();
    }
    if (fx == FX_CLOSE) {
        if (player.reversed == view_rev) { fx = FX_IDLE; open_all(); return; }     // back through a portal meanwhile
        if (k == CU_FRAMES) {           // closed: turn round
            fx = FX_LOAD;
            colours(0, 3);
            view_rev ^= 1u;
            view_set();
            col_next = view >> 4;
            k = 0;
        } else {
            k++;
            v_wl = (uint16_t)k * (SCREEN_W / 2u) / CU_FRAMES;
            v_wr = SCREEN_W - 1u - v_wl;
            return;
        }
    }
    if (fx == FX_LOAD) {
        if (k == 1u) sky_draw();        // (every colour is the sky's now: not seen)
        map_go();
        k++;
        if (k < 3u || col_next < col_goal) return;
        if (L.n_swap) swaps_again();
        fx = FX_OPEN;
        k = 0;
        return;
    }
    if (!k) open_all();
    colours((k >> 1) + 1u, (k & 1u) ? 2u : 1u);
    if (++k == 8u) fx = FX_IDLE;
}

// the sprites and the curtain: cut off outside the opening, but not the percentage
void fx_sprites(uint8_t hud) {
    if (fx == FX_CLOSE && k == CU_FRAMES) { spr_n = hud; return; }
    if (fx == FX_LOAD) { spr_n = hud; return; }
}
