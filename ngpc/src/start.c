// A level's start and the player's death (play.c has the frame)
#include "play.h"
#include <string.h>
#include "cube_icon_frames.h"
#include "settings.h"

#include "gbc.h"
#include "look.h"
#include "icon_catalog.h"

uint8_t level_max_fall_7;
extern uint16_t pl_shown;
extern uint8_t seen, turn_was;

uint8_t level_pick, entering;           // entering: the level comes out of the dark

// ---- the player's look: its icon's pictures, its colours in the level's
uint16_t lvl_pal[PAL_N] __attribute__((aligned(2)));
uint8_t pl_bank;
uint16_t pl_at;
static uint8_t look_rgb[2][3];          // primary, secondary: 5 bits blue, green, red
static uint16_t accent(const uint8_t *c, uint16_t sky) {        // with a quarter of the sky (famidash_bg.c add_sky)
    uint16_t w = 0;
    for (uint8_t i = 0; i < 3u; i++) {
        uint8_t v = c[i] + ((sky >> 8 & 15u) >> 1);
        w = w << 4 | ((v > 31u) ? 15u : v >> 1);
        sky <<= 4;
    }
    return w;
}
uint16_t part(uint16_t c, uint8_t t) {   // t quarters of it
    return (((c & 0xF0Fu) * t >> 2) & 0xF0Fu) | (((c & 0x0F0u) * t >> 2) & 0x0F0u);
}
static uint16_t between(uint16_t a, uint16_t b, uint8_t t) {    // t sixteenths of a, the rest b
    uint8_t u = 16u - t;
    return ((uint16_t)((a & 0xF0Fu) * t + (b & 0xF0Fu) * u + 0x808u) >> 4 & 0xF0Fu)
        | (((a >> 4 & 0xFu) * t + (b >> 4 & 0xFu) * u + 8u) & 0xF0u);
}
// 16 palettes of three of the source colours at c
static void triples(uint16_t *d, const uint16_t *c, uint16_t at) {
    const uint8_t __far *t = ROM0(at);
#define SRC(k) (*(const uint16_t *)((const uint8_t *)c + t[k]))
    for (uint8_t i = 0; i < 16u; i++, d += 4, t += 3) { d[1] = SRC(0); d[2] = SRC(1); d[3] = SRC(2); }
}
void pal_take(void) {
    uint16_t c[48];                     // map, ground, shaded map (convert.py sources)
    copy((uint16_t)c, rom0, pal_q + 2, 32);
    uint16_t sky = c[15];
    c[5] = accent(look_rgb[0], sky);
    c[11] = accent(look_rgb[1], sky);
    if (!setting_bg_shades) { c[6] = c[0]; c[7] = c[14]; }     // BG MODE B
    c[0] = c[14] = 0;
    copy((uint16_t)(c + 16), rom0, *(const uint16_t __far *)ROM0(pal_q + 34), 32);
    uint16_t *m = c + 32;
    static const uint8_t step[5] = { 13, 11, 8, 6, 3 };
    uint16_t line = c[3];
    m[0] = m[6] = 0;
    for (uint8_t i = 0; i < 5u; i++) m[1u + i] = between(sky, 0, step[i]);
    m[7] = between(sky, line, 11); m[8] = between(sky, line, 8);
    m[9] = line; m[15] = sky;
    m[10] = c[5]; m[11] = part(m[10], 3); m[12] = part(m[10], 2);        // (shades.py MAP_PAL)
    m[13] = c[11]; m[14] = part(m[13], 3);
    triples(lvl_pal + PAL_MAP, c, L.trip);
    lvl_pal[PAL_SKY] = sky;
    lvl_pal[PAL_SKY + 1u] = c[7];
    lvl_pal[PAL_SKY + 2u] = c[6];
}
static void look_take(void) {
    look_new();
    uint16_t c[64];                     // the player's, the objects' (convert.py sprite_sources)
    for (uint8_t i = 0; i < 16u; i++) c[i] = ws_spr_pal[i];
    for (uint8_t i = 0; i < 48u; i++) c[16u + i] = ws_obj_pal[i];
    for (uint8_t i = 0; i < 2u; i++) {
        uint16_t v = icon_color(i ? look_2 : look_1);
        uint8_t *q = look_rgb[i];
        q[0] = v >> 10 & 31u; q[1] = v >> 5 & 31u; q[2] = v & 31u;
        c[2u - i] = (uint16_t)(q[0] >> 1) << 8 | (q[1] >> 1) << 4 | q[2] >> 1;
    }
    // the decorations' shades of them (shades.py OWN): 2 at 3/4 and at half, 1 at 3/4, 2 lighter
    uint16_t two = c[2], one = c[1];
    c[6] = part(two, 3); c[7] = part(two, 2); c[8] = part(one, 3);
    c[9] = two + ((0xFFFu - two) >> 1 & 0x777u);
    triples(lvl_pal, c, L.trip + 48u);
    pl_bank = ws_icons[look_icon].bank;
    pl_at = ws_icons[look_icon].at;
}
// nothing but one colour: the picture's window is closed
void screen_off(void) { REG16(0x83F0) = 0; REG8(0x8004) = 0; }
void level_start(void) {
    uint8_t n = level_pick, cp = practice && cp_n, keep = practice && mus_on, coins = cp ? coins_taken : 0;
    screen_off();
    if (!keep) mus_stop();
    L = ws_levels[n];
    BANK0(L.bank);
    look_take();
    level_no = n;
    view_rev = 0;
    fx_reset();
    copy((uint16_t)scratch_buf, rom0, L.coltab, 256);
    memset(act, 0, sizeof(act));
    memset(anim_tab, 0, ANIM_MAX * sizeof(anim_tab[0]));
    anim_hi = anim_i = anim_f = anim_tick = 0;
    level_top_px = (uint16_t)L.top << 4;
    cam_px = pal_x = sky_drift = 0; scroll_acc = 0;
    cam_py = MAP_Y0 + 128u;
    cam_py_max = 1024u - 128u;
    max_scroll_px = L.end_x;
    level_max_fall_7 = L.flags;
    saw_on = L.saws;
    cube_mirror = turn_was = 0; ship_tilt = SHIP_FRAME_LEVEL; ufo_tilt = UFO_FRAME_LEVEL;
    cam_portal_y = 0;
    player_init(&player, 0, 240);
    player.orb_buffered = 0;
    player.y_base = Y_BASE_MAX;
    player_draw_dy_snap();
    col_loaded = 0xFFFF;
    lo_i = 0;
    broken_n = broken_i = broken_todo = swap_a = swap_b = 0;
    vis_a = L.obj;
    vis_b = L.deco;
    coins_taken = coins;
    for (uint8_t i = 0; i < COINS; i++) cf_t[i] = 0;
    for (const WsObj __far *o = ROM0(L.obj); o->x != 0x7000u; o++) if (o->kind >= 3u) cf_def[o->kind - 3u] = o->states;
    rod_pulse = rod_fake = deco_big = 0;
    obj_tick = obj_f = coin_tick = coin_f = 0;
    pl_shown = 0xFFFF;
    end_reset();
    band = band_for(cam_py);
    rec_i = 0;
    rec_goal = *(const uint16_t __far *)ROM0(L.recn);
    cam_col = 0;
    pal_q = L.pal;
    pal_next = *(const uint16_t __far *)ROM0(pal_q + PAL_STEP);
    pal_on = 0;
    if (cp) {
        cp_take();
        band = band_for(cam_py);
        player_draw_dy_snap();
        turn_was = player.gravity_flipped | view_rev << 1;
    }
    pal_take();
    if (entering) colours_show(0); else pal_put(lvl_pal, 3);
    view_set();
    records_load();
    screen_draw();
    hud_start();
    spr_n = 0;
    { uint8_t n = SPR_MAX; while (n) spr[(uint16_t)--n << 1] = 0; }
    go = 1;                             // (the scroll values)
    while (go) halt();
    if (entering) { entering = 0; level_fade(1); }
    if (!keep && setting_music_enabled) {
        if (practice) practice_song();
        else if (L.song != 255u) mus_start(L.song);
    }
    seen = vbl_n;
}

static uint16_t shake_x2, shake_y2;
// the player died: the music stops, a crash, the effect for 38 frames (death_effect.c)
void death_show(void) {
    run_save();
    uint8_t keep = practice && mus_on, prev = 0xFF, away = 0;
    if (!keep) mus_stop();
    uint8_t x1 = v_x1, y1 = v_y1;
    shake_x2 = v_x2; shake_y2 = v_y2;
    if (setting_sfx_enabled) {          // the Game Boy's noise: 5461 steps a second
        noise_start();
    }
    uint8_t n = !setting_effects_enabled ? 8u : new_best ? NEW_BEST_FRAMES : 38u;
    for (uint8_t f = 0; f < n; f++) {
        if (setting_sfx_enabled && f < 38u) noise_step(f);
        uint8_t j = joypad(), down = j & (uint8_t)~prev;
        prev = j;
        if (practice && (down & (J_DOWN | J_SELECT))) away++;       // a checkpoint less
        if (f >= 38u && (down & (J_A | J_START))) break;            // a new best stays a bit longer
        spr_n = 0;
        if (setting_effects_enabled) {
            int8_t dx = 0, dy = 0;
            if (f < 6u) { dx = death_shake[f][0]; dy = death_shake[f][1]; }
            v_x1 = x1 + dx; v_y1 = y1 + dy;
            v_x2 = shake_x2 + dx; v_y2 = shake_y2 + dy;
            if (new_best) new_best_frame(f);
            death_sprites(f);
        }
        frame_show();
    }
    noise_stop();
    if (new_best) tiles_back();
    while (away--) cp_remove();
    if (new_best) { screen_off(); save_flush(); }       // (a twentieth of a second, in the dark before the next attempt)
}

// What stays loaded in every level (after the menus)
void level_screen(void) {
    for (uint16_t a = MAP2; a < MAP2 + 2048u; a += 2u) REG16(a) = SKY_AT - 1u;
    copy(TILES + SKY_AT * 16u, ws_start_bank, ws_start_addr, SKY_N * 16u);
    copy(TILES + FIX_AT * 16u, ws_start_bank, ws_start_addr + SKY_N * 16u, ws_start_len - SKY_N * 16u);
    memset((void *)(TILES + (SKY_AT - 1u) * 16u), 0, 16);
}
// s quarters of the level's colours
void colours_show(uint8_t s) {
    for (uint8_t i = 0; i < PAL_N; i++) fx_pal[i] = part(lvl_pal[i], s);
    extern volatile uint8_t pal_now;
    pal_now = 1;                        // (all at once, not in the middle of a picture)
    while (pal_now) halt();
}
void level_fade(uint8_t in) {
    for (uint8_t s = 0; s < 5u; s++) {
        colours_show(in ? s : 4u - s);
        uint8_t v = vbl_n;
        while (vbl_n == v) halt();
    }
}

int main(void) {
    REG8(0x8002) = 0; REG8(0x8003) = 0; REG8(0x8004) = 160; REG8(0x8005) = 152;
    REG8(0x8012) = 0;                   // outside the window: colour 0
    REG8(0x8020) = REG8(0x8021) = 0;    // the sprites' place
    REG8(0x8030) = 0;                   // plane 1 in front
    REG8(0x8118) = 0x80;                // behind everything: colour 0
    memset((void *)SPRITES, 0, 256);
    sound_start();
    menus_run();
    return 0;
}
