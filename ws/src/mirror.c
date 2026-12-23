// Mirror portals (the GBC's src/fade.c): the view closes like a curtain, sky from both edges to the middle, in 14 frames;
// with every colour the sky's the mirrored map is drawn; then the colours come back in 8 frames. The curtain is the
// console's windows: they cut off the level's layer and the sprites, behind them is the sky's layer.
#include "play.h"
#include "settings.h"

#define CU_FRAMES 14u
#define PER_FRAME 6u                    // columns of the mirrored map a frame

#define LAYERS(v) (setting_show_bg_enabled ? (v) : (v) & 0xFEu)     // (SHOW BG)
uint8_t fx, fx_up;
uint16_t fx_pal[112] __attribute__((aligned(2)));
static uint8_t k;

#define SKY_COLOUR 15u
// n colours, t quarters of the way from the sky's to their own
static void mix(uint16_t *d, const uint16_t *s, uint16_t sky, uint8_t t) {
    uint16_t rb = (sky & 0xF0Fu) * (4u - t), g = (sky & 0x0F0u) * (4u - t);
    for (uint8_t i = 16; i; i--) {
        uint16_t c = *s++;
        *d++ = ((((c & 0xF0Fu) * t + rb) >> 2) & 0xF0Fu) | ((((c & 0x0F0u) * t + g) >> 2) & 0x0F0u);
    }
}
static void colours(uint8_t t, uint8_t which) {
    const uint16_t *b = lvl_pal;
    uint16_t sky = b[SKY_COLOUR];
    if (which & 1u) { mix(fx_pal, b, sky, t); mix(fx_pal + 32, b + 32, sky, t); mix(fx_pal + 96, b + 96, sky, t); }
    if (which & 2u) for (uint8_t i = 16; i < 96u; i += 16u) if (i != 32u) mix(fx_pal + i, b + i, sky, t);
    fx_up |= which;
}

static void open_all(void) {
    v_ctl = LAYERS(0x07);
    v_wl = 0; v_wr = SCREEN_W - 1u;
}
void fx_reset(void) {
    fx = FX_IDLE;
    fx_up = 0;
    open_all();
    pal_put(lvl_pal, 2);
}
static void map_go(void) {              // some columns of the mirrored map
    col_goal = (view >> 4) + 16u;
    if (col_goal > L.w) col_goal = L.w;
    for (uint8_t n = PER_FRAME; n && col_next < col_goal; n--) column_put(col_next++);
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
            v_wl = k << 3;
            v_wr = SCREEN_W - 1u - (k << 3);
            v_ctl = (k == CU_FRAMES) ? LAYERS(0x05) : LAYERS(0x2F);
            return;
        }
    }
    if (fx == FX_LOAD) {
        if (k == 1u) sky_draw();        // (every colour is the sky's now: not seen)
        else map_go();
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
    if (fx != FX_CLOSE) return;
    for (uint8_t i = 0; i < hud && spr_n < SPR_MAX; i++, spr_n++) {     // once more, for outside
        spr[(uint16_t)spr_n << 1] = spr[(uint16_t)i << 1] | 0x1000u;
        spr[((uint16_t)spr_n << 1) + 1u] = spr[((uint16_t)i << 1) + 1u];
    }
}
