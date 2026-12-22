#pragma bank 1
// A level's start and the player's death (play.c has the frame)
#include <gbdk/platform.h>
#include <stdint.h>
#include <string.h>
#include "player.h"
#include "collision.h"
#include "bg_stream.h"
#include "music_beats.h"
#include "cube_icon_frames.h"
#include "hud.h"
#include "play.h"

#define SLOT2 (*(volatile uint8_t *)0xFFFF)
#define ST_OFS  ((uint8_t *)0xDBF0)     // 6: byte offset of the state shown, by object kind
#define QUEUE_MAX 20

void coins_reset(void) {
    coins_taken = cf_any = 0;
    SLOT2 = L.b_obj;
    for (uint8_t i = 0; i < COINS; i++) cf_t[i] = 0;
    for (const uint8_t *o = L.obj; o[1] != 0x70u; o += 8) {
        uint8_t k = (uint8_t)(o[6] - 3u);
        if (k < COINS) cf_def[k] = *(const uint8_t *const *)(o + 4);
    }
}

void psg_off(void) { PSG = 0x9F; PSG = 0xBF; PSG = 0xDF; PSG = 0xFF; }

void level_start(uint8_t n) {
    static const uint8_t regs[] = { 0x26, 0x80, 0xA2, 0x81, 0xFF, 0x82, 0xFF, 0x85, 0xFB, 0x86, 0x00, 0x87, 0xFF, 0x8A };
    disable_interrupts();
    mus_on = 0;
    psg_off();
    u_on = 0xA2;                        // the sky's colour until the level is there
    for (uint8_t i = 0; i < sizeof(regs); i++) VDP_CMD = regs[i];
    if (n != level_no) attempt_count = 0;
    lv = &gg_levels[n];
    memcpy(&L, lv, sizeof(L));
    level_no = n;
    fx = FX_IDLE; view_rev = pair_rev = 0; cv_n = 0;
    memset(pair_tab, 0, sizeof(pair_tab));
    SLOT2 = L.b_misc;
    memcpy(scratch_buf, L.coltab, 256);
    beat_p = L.beats; beat_f = 0; beat_c = 0;
    memset(act, 0, sizeof(act));
    memset(anim_tab, 0, sizeof(anim_tab));
    anim_hi = anim_i = anim_f = anim_tick = 0;
    level_top_px = L.top; level_top_px <<= 4;
    cam_px = 0; scroll_acc = 0;
    cam_py = MAP_Y0 + 128u;
    cam_py_max = 1024u - 128u;
    max_scroll_px = (uint16_t)(L.w - 10u) << 4;
    level_max_fall_7 = L.flags;
    saw_on = L.saws;
    cube_mirror = 0; ship_tilt = SHIP_FRAME_LEVEL; ufo_tilt = UFO_FRAME_LEVEL;
    cam_portal_y = 0;
    player_init(&player, 0, 240);
    player.orb_buffered = 0;
    player.y_base = Y_BASE_MAX;
    player_draw_dy_snap();
    col_loaded = 0xFFFF;
    lo_i = 0;
    broken_n = broken_i = broken_todo = swap_a = swap_b = cell_n = 0;
    swap_re = 255;
    vis_a = (uint16_t)L.obj;
    vis_b = (uint16_t)L.deco;
    rod_pulse = rod_fake = deco_big = 0;
    obj_tick = obj_f = coin_tick = coin_f = 0;
    ST_OFS[0] = 0;
    img_shown_l = img_shown_h = 0xFF;
    band = band_for(cam_py);
    rec_i = 0; rec_p = L.rec; rec_bank = L.b_rec;
    SLOT2 = L.b_misc;
    rec_goal = L.recn[0];
    cam_col = 0;
    SLOT2 = L.b_idx;
    pal_q = L.pal;
    cur_pal = *(const uint8_t *const *)(pal_q + 2); cur_pal_bank = pal_q[4];
    pal_q += 5;
    pal_next = *(const uint16_t *)pal_q;
    pal_addr = cur_pal; pal_bank = cur_pal_bank; pal_on = 1;
    sat_n = 0; a_n = 0; row_on = 0; col_on = 0;
    view_set();
    SLOT2 = L.b_misc;
    memcpy(end_tile, L.endt, sizeof(end_tile));
    end_reset();
    coins_reset();
    hud_start(max_scroll_px, cam_py);
    while (rec_i != rec_goal) { records_take(QUEUE_MAX - 2u); win_upload(); pal_on = 0; }
    q_n = 0;
    for (col_next = 0; col_next < 11u; col_next++) { col_on = 0; column_prepare(col_next); win_upload(); }
    col_goal = 11;
    col_on = 0;
    mus_frame = 0;
    if (L.song != 255u) {
        const GgSong *s = &gg_songs[L.song];
        mus_bank = s->bank; mus_p = s->p;
        mus_loop_bank = s->loop_bank; mus_loop = s->loop;
        mus_on = 1;
    }
    vbl_n = 0;
    u_on = 0xE2;
    (void)VDP_CMD;
    enable_interrupts();
}

// the player died: the music stops, a crash, the effect for 38 frames (death_effect.c)
void death_show(void) {
    // the GBC's crash: volume 15, a step down every 2/64 s, as steps of 2 dB, by frame / 2
    static const uint8_t vol[16] = { 0, 0, 1, 1, 2, 2, 3, 4, 5, 6, 7, 8, 9, 11, 13, 15 };
    mus_on = 0;
    psg_off();
    GG_SOUND_PAN = 0xFF;
    PSG = 0xE4;
    uint8_t hs = u_hs, vs = u_vs;
    q_n = a_n = row_on = col_on = cv_n = cell_n = pal_on = 0;
    for (uint8_t f = 0; f < 38u; f++) {
        PSG = 0xF0u | ((f < 32u) ? vol[f >> 1] : 15u);
        if (f < 6u) {
            u_hs = (uint8_t)(hs - death_shake[f][0]);
            uint8_t v = (uint8_t)(vs + death_shake[f][1]);
            u_vs = (v == 0xFFu) ? 223u : (v == 224u) ? 0 : v;
        }
        sat_n = 0;
        death_sprites(f);
        uint8_t v;
        do v = VCOUNTER; while (v < 168u || v >= 192u);
        win_upload();
        v = vbl_n;
        enable_interrupts();
        while (vbl_n == v) ;
    }
    psg_off();
}
