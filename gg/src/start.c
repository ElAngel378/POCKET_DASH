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
#include "settings.h"
#include "look.h"
#include "icon_catalog.h"
#include "over.h"
#include "finish.h"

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

uint8_t pl_rgb[2][3];                   // the player's: primary, secondary, 5 bits a channel
static uint8_t ac_l;
static uint8_t accent(const uint8_t *c) {       // with a quarter of the sky (famidash_bg.c add_sky). The low byte: ac_l
    uint8_t s = PAL_RAM[0], v = s;
    v &= 15u; v >>= 1; v += *c++;
    if (v > 31u) v = 31;
    ac_l = v >> 1;
    v = s; v >>= 5; v += *c++;
    if (v > 31u) v = 31;
    v <<= 3; v &= 0xF0u;
    ac_l |= v;
    v = PAL_RAM[1]; v >>= 1; v += *c;
    if (v > 31u) v = 31;
    return v >> 1;
}
static void pal_copy64(void) __naked {
    __asm
        ld      hl, (_cur_pal)
        ld      de, #_level_ram
        .rept 64
        ldi
        .endm
        ret
    __endasm;
}
// cur_pal -> PAL_RAM, with the player's colours and what the settings change
void pal_take(void) {
    SLOT2 = cur_pal_bank;
    pal_copy64();
    uint16_t *q = (uint16_t *)PAL_RAM;
    uint8_t s = PAL_RAM[0];
    q[17] = pl_word[1]; q[18] = pl_word[0];
    uint8_t h1 = accent(pl_rgb[0]);
    PAL_RAM[10] = ac_l; PAL_RAM[11] = h1;
    if (L.acc1) { uint8_t *w = PAL_RAM + (uint8_t)(L.acc1 << 1); *w++ = ac_l; *w = h1; }
    if (L.acc2) { h1 = accent(pl_rgb[1]); uint8_t *w = PAL_RAM + (uint8_t)(L.acc2 << 1); *w++ = ac_l; *w = h1; }
    if (!setting_show_bg_enabled) q[6] = q[7] = q[0];
    else if (!setting_bg_shades) {      // BG MODE B: the sky x 133 / 256, x 174 / 256
        static const uint8_t edge[16] = { 0, 0, 1, 1, 2, 2, 3, 3, 4, 4, 5, 5, 6, 7, 7, 8 }, body[16] = { 0, 1, 1, 2, 3, 3, 4, 5, 5, 6, 7, 7, 8, 9, 9, 10 };
        uint8_t h = PAL_RAM[1];
        PAL_RAM[12] = (uint8_t)(edge[s >> 4] << 4) | edge[s & 15u]; PAL_RAM[13] = edge[h];
        PAL_RAM[14] = (uint8_t)(body[s >> 4] << 4) | body[s & 15u]; PAL_RAM[15] = body[h];
    }
    pal_addr = PAL_RAM; pal_on = 1;
}


// Up jumps too, and button 1 (GBDK: J_B) unless it places checkpoints; FLIP A/B: the other button does
uint8_t level_joypad(void) {
    uint8_t joy = buttons();
    if (setting_flip_ab) {
        uint8_t ab = joy & (J_A | J_B);
        if (ab == J_A || ab == J_B) joy ^= (J_A | J_B);
    }
    if ((joy & J_UP) || (!practice && (joy & J_B))) joy |= J_A;
    if (jump_off) {
        if (joy & J_A) joy &= (uint8_t)~J_A;
        else jump_off = 0;
    }
    return joy;
}
uint8_t practice;                       // practice mode
uint8_t jump_off;
uint8_t entering;                       // the level comes out of the dark


void psg_off(void) { PSG = 0x9F; PSG = 0xBF; PSG = 0xDF; PSG = 0xFF; }

// The icon and the colours of this attempt
static void look_take(void) {
    look_new();
    for (uint8_t i = 0; i < 2u; i++) {
        uint16_t c = icon_color(i ? look_2 : look_1);
        uint8_t *q = pl_rgb[i];
        q[0] = (uint8_t)c & 31u; q[1] = (uint8_t)(c >> 5) & 31u; q[2] = (uint8_t)(c >> 10) & 31u;
        pl_word[i] = ((uint16_t)(q[2] >> 1) << 8) | (uint8_t)((uint8_t)(q[1] >> 1 << 4) | (q[0] >> 1));
    }
}

void level_start(uint8_t n) {
    static const uint8_t regs[] =
#ifdef SMS
        { 0x36, 0x80, 0xA2, 0x81, 0xFF, 0x82, 0xFF, 0x85, 0xFB, 0x86, 0xF3, 0x87, 22, 0x8A };
#else
        { 0x26, 0x80, 0xA2, 0x81, 0xFF, 0x82, 0xFF, 0x85, 0xFB, 0x86, 0x00, 0x87, 0xFF, 0x8A };
#endif
    // practice mode: the song goes on, from the last checkpoint
    uint8_t cp = practice && cp_n, keep = practice && mus_on, coins = (cp && n == level_no) ? coins_taken : 0;
    disable_interrupts();
    if (!keep) { mus_on = 0; psg_off(); }
    jump_off = 0;
#ifdef SMS
    sms_level = 1; sd_n = 0; sd_r = 255;
#endif
    u_on = 0xA2;                        // the sky's colour until the level is there
    for (uint8_t i = 0; i < sizeof(regs); i++) VDP_CMD = regs[i];
    if (entering) {                     // black, whatever the menus left
        VDP_CMD = 0; VDP_CMD = 0xC0;
        for (uint8_t i = 0; i < 64u; i++) VDP_DATA = 0;
    }
    if (n != level_no) attempt_count = 0;
    SLOT2 = 13;
    memcpy(&L, (const uint8_t *)&gg_levels[n] + 0x4000u, sizeof(L));
    level_no = n;
    fx = FX_IDLE; view_rev = pair_rev = 0; cv_n = 0;
    memset(pair_tab, 0, sizeof(pair_tab));
    SLOT2 = L.b_misc;
    memcpy(scratch_buf, L.coltab, 256);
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
    if (cp) { cp_take(); band = band_for(cam_py); }
    player_draw_dy_snap();
    look_take();
    pal_take();
    if (entering) { memset(fx_pal, 0, 64); FX_PAL_SEND(); }
    sat_n = 0; a_n = 0; row_on = 0; col_on = 0;
    view_set();
    SLOT2 = L.b_misc;
    memcpy(end_tile, L.endt, sizeof(end_tile));
    end_reset();
    coins_reset();
    coins_taken = coins;
    hud_start(max_scroll_px, cam_py);
    if (cp) cp_tiles();
    while (rec_i != rec_goal) { records_take(QUEUE_MAX - 2u); win_upload(); pal_on = 0; }
    q_n = 0;
    col_goal = cam_col + 11u;
    if (col_goal > L.w) col_goal = L.w;
    sky_start();                                // (with the first column)
#ifdef SMS
    side_start();
    win_upload();
    sd_n = 0; sd_r = 255;
#endif
    for (col_next = view >> 4; col_next < col_goal; col_next++) {
        col_on = 0;
        column_prepare(col_next);
#ifdef SMS
        { extern uint8_t col_buf[]; side_trim(col_buf, view_rev ? (uint8_t)-(uint8_t)col_next : (uint8_t)col_next); }
#endif
        win_upload();
        if (keep) enable_interrupts();
    }
    col_on = 0;
    if (entering) {
        entering = 0;
        u_on = 0xE2;
        enable_interrupts();
        level_fade(1);
    }
    if (!keep) {
    beat_bank = L.b_misc; beat_0 = L.beats;
    mus_again = 1;
    mus_frame = 0;
    if (practice) {
        if (setting_music_enabled) { practice_song(); mus_on = 1; }
    } else if (L.song != 255u && setting_music_enabled) {
        const GgSong *s = &gg_songs[L.song];
        mus_bank = s->bank; mus_p = s->p;
        mus_loop_bank = s->loop_bank; mus_loop = s->loop;
        mus_on = 1;
    }
    }
    disable_interrupts();
    vbl_n = 0;
    u_on = 0xE2;
    (void)VDP_CMD;
    enable_interrupts();
}

// the player died: the music stops, a crash, the effect for 38 frames (death_effect.c)
void death_show(void) {
    run_save();
    // the GBC's crash: volume 15, a step down every 2/64 s, as steps of 2 dB, by frame / 2
    static const uint8_t vol[16] = { 0, 0, 1, 1, 2, 2, 3, 4, 5, 6, 7, 8, 9, 11, 13, 15 };
    uint8_t keep = practice && mus_on, prev = 0xFF, away = 0;
    if (!keep) { mus_on = 0; psg_off(); GG_SOUND_PAN = 0xFF; }
    if (setting_sfx_enabled) PSG = 0xE4;
    uint8_t hs = u_hs, vs = u_vs;
    q_n = a_n = row_on = col_on = cv_n = cell_n = pal_on = 0;
    // INST RESPWN: no effect, only the crash's start
    uint8_t n = !setting_effects_enabled ? 8u : new_best ? NEW_BEST_FRAMES : 38u;
    for (uint8_t f = 0; f < n; f++) {
        if (f < 32u && setting_sfx_enabled) PSG = 0xF0u | vol[f >> 1];     // (over the practice song's drums)
        else if (f == 32u) PSG = 0xFF;
        uint8_t j = buttons(), down = j & (uint8_t)~prev;
        prev = j;
        if (practice && (down & (J_DOWN | J_SELECT))) away++;       // a checkpoint less
        if (f >= 38u && (down & (J_A | J_START))) break;            // a new best stays a bit longer
        sat_n = q_n = pal_on = 0;
        if (setting_effects_enabled) {
            if (f < 6u) {
                u_hs = (uint8_t)(hs - death_shake[f][0]);
                uint8_t v = (uint8_t)(vs + death_shake[f][1]);
                u_vs = (v == 0xFFu) ? 223u : (v == 224u) ? 0 : v;
            }
            if (new_best) new_best_frame(f);
            death_sprites(f);
        }
#ifdef SMS
        // NEW BEST needs all 8 sprites of a line: the map stands on whole cells then
        if (new_best && f >= 5u && setting_effects_enabled) {
            if (f == 5u) u_hs = view_rev ? (uint8_t)(hs & 0xF8u) : (uint8_t)((uint8_t)(hs + 7u) & 0xF8u);
            if (f == 5u) side_frame();
            else side_still((f == 6u) ? 1u : (f == 7u) ? 3u : 4u);
        } else side_frame();                    // (the shake)
#endif
        uint8_t v;
        do v = VCOUNTER; while (v < 168u || v >= 192u);
        win_upload();
        v = vbl_n;
        enable_interrupts();
        while (vbl_n == v) ;
    }
    if (!keep) psg_off();
    while (away--) cp_remove();
}
