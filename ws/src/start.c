// The console's setup, a level's start and the player's death (play.c has the frame)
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
uint16_t lvl_pal[112] __attribute__((aligned(2)));
uint8_t pl_bank;
uint16_t pl_at;
static uint8_t look_rgb[2][3];          // primary, secondary: 5 bits red, green, blue
static uint16_t accent(const uint8_t *c, uint16_t sky) {        // with a quarter of the sky (famidash_bg.c add_sky)
    uint16_t w = 0;
    for (uint8_t i = 0; i < 3u; i++) {
        uint8_t v = c[i] + ((sky >> 8 & 15u) >> 1);
        w = w << 4 | ((v > 31u) ? 15u : v >> 1);
        sky <<= 4;
    }
    return w;
}
static uint16_t part(uint16_t c, uint8_t t) {      // t quarters of it
    return (((c & 0xF0Fu) * t >> 2) & 0xF0Fu) | (((c & 0x0F0u) * t >> 2) & 0x0F0u);
}
static uint16_t between(uint16_t a, uint16_t b, uint8_t t) {    // t sixteenths of a, the rest b
    uint8_t u = 16u - t;
    return ((uint16_t)((a & 0xF0Fu) * t + (b & 0xF0Fu) * u + 0x808u) >> 4 & 0xF0Fu)
        | (((a >> 4 & 0xFu) * t + (b >> 4 & 0xFu) * u + 8u) & 0xF0u);
}
void pal_take(void) {
    dma((uint16_t)lvl_pal, 2, pal_q + 2, 32);
    uint16_t sky = lvl_pal[15];
    lvl_pal[5] = accent(look_rgb[0], sky);
    lvl_pal[11] = accent(look_rgb[1], sky);
    if (!setting_bg_shades) { lvl_pal[6] = lvl_pal[0]; lvl_pal[7] = lvl_pal[14]; }     // BG MODE B
    lvl_pal[0] = lvl_pal[14] = 0;
    dma((uint16_t)(lvl_pal + 32), 2, *(const uint16_t __far *)ROM0(pal_q + 34), 32);
    uint16_t *m = lvl_pal + 96;
    static const uint8_t step[5] = { 13, 11, 8, 6, 3 };
    uint16_t line = lvl_pal[3];
    m[0] = m[6] = 0;
    for (uint8_t i = 0; i < 5u; i++) m[1u + i] = between(sky, 0, step[i]);
    m[7] = between(sky, line, 11); m[8] = between(sky, line, 8);
    m[9] = line; m[15] = sky;
    m[10] = lvl_pal[5]; m[11] = part(m[10], 3); m[12] = part(m[10], 2);        // (shades.py MAP_PAL)
    m[13] = lvl_pal[11]; m[14] = part(m[13], 3);
}
static void look_take(void) {
    look_new();
    for (uint8_t i = 0; i < 16u; i++) lvl_pal[16u + i] = ws_spr_pal[i];
    for (uint8_t i = 0; i < 2u; i++) {
        uint16_t c = icon_color(i ? look_2 : look_1);
        uint8_t *q = look_rgb[i];
        q[0] = c & 31u; q[1] = c >> 5 & 31u; q[2] = c >> 10 & 31u;
        lvl_pal[18u - i] = (uint16_t)(q[0] >> 1) << 8 | (q[1] >> 1) << 4 | q[2] >> 1;
    }
    // the decorations' shades of them (shades.py OWN): 2 at 3/4 and at half, 1 at 3/4, 2 lighter
    uint16_t two = lvl_pal[18], one = lvl_pal[17];
    lvl_pal[22] = part(two, 3); lvl_pal[23] = part(two, 2); lvl_pal[24] = part(one, 3);
    lvl_pal[25] = two + ((0xFFFu - two) >> 1 & 0x777u);
    for (uint8_t i = 0; i < 48u; i++) lvl_pal[48u + i] = ws_obj_pal[i];
    pl_bank = ws_icons[look_icon].bank;
    pl_at = ws_icons[look_icon].at;
}
void level_start(void) {
    uint8_t n = level_pick, cp = practice && cp_n, keep = practice && mus_on, coins = cp ? coins_taken : 0;
    outportb(0x00, 0);                  // only the sky's colour until the level is there
    if (!keep) mus_stop();
    look_take();
    L = ws_levels[n];
    BANK0(L.bank);
    level_no = n;
    view_rev = 0;
    fx_reset();
    dma((uint16_t)scratch_buf, 2, L.coltab, 256);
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
    pal_put(lvl_pal, 3);
    view_set();
    records_load();
    screen_draw();
    hud_start();
    outportb(0x06, 0);
    if (entering) { colours_save(); colours_show(0); }
    go = 1;                             // (the scroll values)
    while (go) ia16_halt();
    outportb(0x01, 0x0F);
    outportb(0x00, v_ctl);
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
    outportb(0x8B, 0);
    if (new_best) tiles_back();
    while (away--) cp_remove();
}

// What stays loaded in every level (after the menus)
void level_screen(void) {
    memset((void *)TILES, 0, 0x8000);
    memset((void *)PALETTES, 0, 512);
    for (uint8_t i = 0; i < 16; i++) ((uint16_t *)(PALETTES + 256 + 32))[i] = ws_spr_pal[i];   // (HUD_PAL)
    BANK1(ws_start_bank);
    dma(TILES + SKY_AT * 32u, 3, ws_start_addr, SKY_N * 32u);
    dma(TILES + FIX_AT * 32u, 3, ws_start_addr + SKY_N * 32u, ws_start_len - SKY_N * 32u);
}

__attribute__((assume_ss_data, interrupt)) void __far vbl(void);

int main(void) {
    ia16_disable_irq();
    outportb(0x00, 0);
    outportb(0x60, 0xC0);               // colour, 16 colours a tile
    outportb(0x16, 200);                // 201 lines: 59.7 frames a second, as on the Game Boy
    outportb(0x17, 197);
    outportb(0x01, 0x0F);               // behind everything: the sky's colour
    outportb(0x07, MAP2 >> 11 << 4 | MAP1 >> 11);
    outportb(0x05, 0);
    outportb(0x06, 0);
    outportb(0x04, SPR_TAB0 >> 9);
    outportb(0x14, 1);
    memset((void *)PALETTES, 0, 512);
    memset((void *)WAVES, 0, 64);
    outportb(0x8F, WAVES >> 6);
    outportw(0x88, 0); outportw(0x8A, 0);
    outportb(0x90, 0x88);               // the fourth channel: noise (music.c has the others)
    outportb(0x91, 0x09 | WS_SOUND_OUT_CTRL_SPEAKER_VOLUME_400);  // (the speaker: 8 bits of left + right, one full channel fits)
    outportb(0x09, 0); outportb(0x0B, 143);     // the windows: full height
    outportb(0x0D, 0); outportb(0x0F, 143);
    ws_int_set_handler(WS_INT_VBLANK, vbl);
    ws_int_enable(WS_INT_ENABLE_VBLANK);
    ia16_enable_irq();
    menus_run();
    return 0;
}
