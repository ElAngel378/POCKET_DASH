// The console's setup, a level's start and the player's death (play.c has the frame)
#include "play.h"
#include <string.h>
#include "cube_icon_frames.h"
#include "settings.h"

// the settings as the game has them at first (save_manager.c)
uint8_t setting_music_enabled = 1, setting_sfx_enabled = 1, setting_show_percent = 1, setting_trail = 1,
        setting_effects_enabled = 1, setting_old_ship_cam, setting_cube_cam;
uint8_t level_max_fall_7;
extern uint16_t pl_shown;
extern uint8_t seen, turn_was;

uint8_t level_pick;
void level_start(void) {
    uint8_t n = level_pick;
    outportb(0x00, 0);                  // only the sky's colour until the level is there
    if (mus_on) mus_stop();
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
    coins_taken = 0;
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
    pal_next = *(const uint16_t __far *)ROM0(pal_q + 34);
    pal_on = 0;
    dma(PALETTES, 2, pal_q + 2, 32);
    view_set();
    records_load();
    screen_draw();
    hud_start();
    outportb(0x06, 0);
    if (L.song != 255u && setting_music_enabled) mus_start(L.song);
    go = 1;                             // (the scroll values)
    while (go) ia16_halt();
    seen = vbl_n;
    outportb(0x00, 0x07);
}

static uint16_t shake_x2, shake_y2;
// the player died: the music stops, a crash, the effect for 38 frames (death_effect.c)
void death_show(void) {
    mus_stop();
    uint8_t x1 = v_x1, y1 = v_y1;
    shake_x2 = v_x2; shake_y2 = v_y2;
    if (setting_sfx_enabled) {          // the Game Boy's noise: 5461 steps a second
        outportw(0x86, 2048u - 562u);
        outportb(0x8E, 0x18);
    }
    uint8_t n = setting_effects_enabled ? 38u : 8u;
    for (uint8_t f = 0; f < n; f++) {
        uint8_t q = ((uint16_t)f * 137u) >> 8;             // a step quieter every 2 / 64 s
        if (setting_sfx_enabled) outportb(0x8B, (q < 15u) ? (15u - q) * 0x11u : 0);
        spr_n = 0;
        if (setting_effects_enabled) {
            int8_t dx = 0, dy = 0;
            if (f < 6u) { dx = death_shake[f][0]; dy = death_shake[f][1]; }
            v_x1 = x1 + dx; v_y1 = y1 + dy;
            v_x2 = shake_x2 + dx; v_y2 = shake_y2 + dy;
            death_sprites(f);
        }
        frame_show();
    }
    outportb(0x8B, 0);
}

void play(uint8_t n);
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
    for (uint8_t i = 0; i < 16; i++) ((uint16_t *)(PALETTES + 256 + 32))[i] = ws_spr_pal[i];   // (HUD_PAL)
    memset((void *)TILES, 0, 0x8000);
    memset((void *)WAVES, 0, 64);
    BANK1(ws_start_bank);
    dma(TILES + SKY_AT * 32u, 3, ws_start_addr, 48 * 32);
    dma(TILES + FIX_AT * 32u, 3, ws_start_addr + 48 * 32, ws_start_len - 48 * 32);
    outportb(0x8F, WAVES >> 6);
    outportw(0x88, 0); outportw(0x8A, 0);
    outportb(0x90, 0x88);               // the fourth channel: noise (music.c has the others)
    outportb(0x91, 0x09 | WS_SOUND_OUT_CTRL_SPEAKER_VOLUME_400);  // (the speaker: 8 bits of left + right, one full channel fits)
    outportb(0x09, 0); outportb(0x0B, 143);     // the windows: full height
    outportb(0x0D, 0); outportb(0x0F, 143);
    ws_int_set_handler(WS_INT_VBLANK, vbl);
    ws_int_enable(WS_INT_ENABLE_VBLANK);
    ia16_enable_irq();
    play(0);
    return 0;
}
