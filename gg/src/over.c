#pragma bank 12
// The pause menu and practice mode (the GBC's: gameplay.c pause_menu, practice_*; pause_button_tiles.c)
#include <gbdk/platform.h>
#include <stdint.h>
#include <string.h>
#include "play.h"
#include "hud.h"
#include "settings.h"
#include "over.h"
#include "../gen/looks.h"

#define SLOT2 (*(volatile uint8_t *)0xFFFF)
#define QUEUE ((uint8_t *)0xD980)
#define PLAYER_WORLD_Y() ((uint16_t)(player.y_base + player.world_y.b.h))
typedef struct { uint8_t lo, hi, bank; const uint8_t *src; uint8_t blocks, kind, no; } Rec;    // gg/tools/convert.py

// Everything prepared goes to the VDP in this frame's window; waits for the next frame
static void frame(void) {
    uint8_t v;
    do v = VCOUNTER; while (v < 168u || v >= 192u);
    win_upload();
    v = vbl_n;
    enable_interrupts();
    while (vbl_n == v) ;
    q_n = pal_on = 0;
}
static void queue(uint8_t tile, uint8_t bank, const uint8_t *src, uint8_t blocks) {
    uint8_t *q = QUEUE + (uint8_t)((uint8_t)(q_n << 2) + (uint8_t)(q_n << 1));
    uint16_t a = 0x4000u + ((uint16_t)tile << 5);
    q[0] = (uint8_t)a; q[1] = (uint8_t)(a >> 8); q[2] = bank;
    q[3] = (uint8_t)(uint16_t)src; q[4] = (uint8_t)((uint16_t)src >> 8); q[5] = blocks;
    q_n++;
}

// ---- the pause menu
enum { P_MENU, P_PLAY, P_RESTART, P_PRACTICE };
#define T_MID 62u               // PLAY's middle: map cells (more than 8 sprites on these lines otherwise)
#define A_MID ((const uint8_t *)0x8000 + T_MID * 32u)

static void put(uint8_t x, uint8_t y, uint8_t tile) {
    uint8_t n = sat_n++;
    SAT_Y[n] = (uint8_t)(y + 23u);
    n <<= 1;
    SAT_XT[n] = (uint8_t)(x + 48u);
    SAT_XT[(uint8_t)(n + 1u)] = tile;
}
static void button(uint8_t x, uint8_t y, uint8_t tile) {
    for (uint8_t c = 0; c < 3u; c++, x += 8u, tile += 4u) { put(x, y, tile); put(x, (uint8_t)(y + 16u), (uint8_t)(tile + 2u)); }
}
static void menu_draw(uint8_t sel) {
    static const uint8_t cx[4] = { 32, 76, 120, 76 }, cy[4] = { 86, 85, 86, 124 };
    uint8_t y = (sel == P_PLAY) ? 52u : 54u;
    sat_n = 0;
    // (PLAY first: past 8 sprites a line only empty lines of the others are lost)
    put(64, y, 48); put(64, (uint8_t)(y + 16u), 50); put(88, y, 52); put(88, (uint8_t)(y + 16u), 54);
    if (sel != P_PLAY) { put(72, 84, 58); put(80, 84, 60); }
    button(24, (sel == P_MENU) ? 52u : 54u, 12);
    button(112, (sel == P_RESTART) ? 52u : 54u, 24);
    button(68, (sel == P_PRACTICE) ? 96u : 98u, 36);
    put(cx[sel], cy[sel], 56);
    for (uint8_t i = 0; i < 6u; i++) put((uint8_t)(56u + (uint8_t)(i << 3)), 32, (uint8_t)(i << 1));
}

static uint16_t cells[8];
static uint16_t cell_at(uint8_t i) {        // of PLAY's middle: 2 x 4
    uint8_t c = (uint8_t)((uint8_t)((uint8_t)(120u - u_hs) >> 3) + (i & 1u)) & 31u;
    uint8_t r = (uint8_t)((uint8_t)((uint16_t)(76u + u_vs) >> 3) + (i >> 1));
    if (r >= 28u) r -= 28u;
    if (r >= 28u) r -= 28u;
    return 0x3800u + ((uint16_t)r << 6) + (uint8_t)(c << 1);
}
static void cells_read(void) {
    for (uint8_t i = 0; i < 8u; i++) {
        uint16_t a = cell_at(i);
        disable_interrupts();
        VDP_CMD = (uint8_t)a; VDP_CMD = (uint8_t)(a >> 8);
        __asm__("nop\n\tnop\n\tnop\n\tnop\n\tnop\n\tnop");
        uint8_t l = VDP_DATA;
        __asm__("nop\n\tnop\n\tnop\n\tnop\n\tnop\n\tnop");
        cells[i] = ((uint16_t)VDP_DATA << 8) | l;
        enable_interrupts();
    }
}
static void cells_write(uint8_t own) {
    for (uint8_t i = 0; i < 8u; i++) {
        uint16_t a = cell_at(i) | 0x4000u, w = own ? (uint16_t)(0x0800u + T_MID + i) : cells[i];
        disable_interrupts();
        VDP_CMD = (uint8_t)a; VDP_CMD = (uint8_t)(a >> 8);
        __asm__("nop\n\tnop\n\tnop\n\tnop\n\tnop\n\tnop");
        VDP_DATA = (uint8_t)w;
        __asm__("nop\n\tnop\n\tnop\n\tnop\n\tnop\n\tnop");
        VDP_DATA = (uint8_t)(w >> 8);
        enable_interrupts();
    }
}

// A quarter of every colour; the menu's in palette 1
static void colours_dim(void) {
    static const uint16_t own[9] = { PAUSE_COLOURS };
    uint8_t *q = (uint8_t *)fx_pal;
    for (uint8_t i = 0; i < 64u; i++) q[i] = (PAL_RAM[i] >> 2) & 0x33u;
    fx_pal[16] = fx_pal[L.sky];
    memcpy(fx_pal + 17, own, sizeof(own));
#ifdef SMS
    fx_pal[18] = own[2];                // (its black is the borders': build_sms.py changes the pictures)
#endif
    FX_PAL_SEND();
}

// The tiles every level keeps loaded (after the player's 4): the first records have them
static void fixed_load(void) {
    SLOT2 = L.b_misc;
    uint16_t n = L.recn[0];
    const Rec *r = (const Rec *)L.rec;
    uint8_t bank = L.b_rec, blocks = 0;
    for (; n; n--) {
        SLOT2 = bank;
        uint16_t a = (((uint16_t)r->hi << 8) | r->lo) & 0x3FFFu;
        if (a < 72u * 32u && !r->kind) {
            queue((uint8_t)(a >> 5), r->bank, r->src, r->blocks);
            blocks += r->blocks;
            if (blocks >= 24u || q_n >= 18u) { frame(); blocks = 0; }
        }
        r++;
        if ((uint16_t)r == 0xC000u) { r = (const Rec *)0x8000u; bank++; }
    }
    if (q_n) frame();
}

uint8_t pause_run(void) BANKED {
    uint8_t mus = mus_on, hs = u_hs, vs = u_vs, sel = P_PLAY, prev = 0xFF, out = 0;
    mus_on = 0;
    PSG = 0x9F; PSG = 0xBF; PSG = 0xDF; PSG = 0xFF;
    // the map stands on whole cells (towards columns that were there)
    u_hs = view_rev ? (uint8_t)(hs & 0xF8u) : (uint8_t)((uint8_t)(hs + 7u) & 0xF8u);
    u_vs = (uint8_t)((vs & 0xF8u) | 4u);
    a_n = row_on = col_on = cv_n = cell_n = q_n = sat_n = 0;
    colours_dim();
    frame();
#ifdef SMS
    side_still(1);
    frame();
    side_still(2);
#endif
    cells_read();
    for (uint8_t i = 0; i < 72u; i += 24u) {
        queue(i, gg_over_bank, (const uint8_t *)0x8000 + ((uint16_t)i << 5), (i == 48u) ? 22u : 24u);
        frame();
    }
    cells_write(1);
    menu_draw(sel);
    for (;;) {
        frame();
        uint8_t joy = buttons(), down = joy & (uint8_t)~prev, was = sel;
        prev = joy;
        if (down & J_LEFT) sel = (uint8_t)(sel - 1u) & 3u;
        else if (down & J_RIGHT) sel = (uint8_t)(sel + 1u) & 3u;
        else if (down & (J_UP | J_DOWN)) sel = (sel == P_PRACTICE) ? P_PLAY : P_PRACTICE;
        else if (down & (J_START | J_B)) break;
        else if (down & J_A) {
            if (sel == P_MENU) out = PAUSE_MENU;
            else if (sel == P_RESTART) out = PAUSE_RESTART;
            else if (sel == P_PRACTICE) {
                if (practice) { practice = 0; out = PAUSE_RESTART; }
                else {
                    practice = 1;
                    cp_n = 0;
                    cp_add();
                    if (setting_music_enabled) { practice_song(); mus = 1; }
                }
            }
            break;
        }
        if (sel != was) {
            menu_draw(sel);
            if (sel == P_PLAY || was == P_PLAY) queue(T_MID, gg_over_bank, (sel == P_PLAY) ? A_MID : A_MID + 256, 8);
        }
    }
    sat_n = 0;
    frame();
    cells_write(0);
#ifdef SMS
    side_still(0);
    frame();
    sd_r = 255;
#endif
    if (out == PAUSE_MENU) {
        u_hs = hs; u_vs = vs;
        pal_addr = PAL_RAM; pal_on = 1;
        frame();
    } else {
        if (practice) mus_on = mus;
        if (!out) {
            fixed_load();
            u_hs = hs; u_vs = vs;
            pal_addr = PAL_RAM; pal_on = 1;
            frame();
            img_shown_l = img_shown_h = 0xFF;
            mus_on = mus;
        }
    }
    return out;
}

// ---- practice mode
#define CP_MAX 10u
#define CP_EVERY 140u
typedef struct { Player p; uint16_t cam_px, cam_py, portal_y; uint8_t acc; } Check;
#define checks ((Check *)(level_ram + 132))         // up to 480
uint8_t cp_n;
static uint16_t cp_last;

void practice_song(void) BANKED {
    const GgSong *s = &gg_songs[PRACTICE_SONG];
    mus_bank = mus_loop_bank = s->bank;
    mus_p = mus_loop = s->p;                        // it goes round
    beat_bank = gg_beats_bank;
    beat_0 = gg_beats;
    mus_again = 1;
    mus_frame = 0;
}

void cp_add(void) {
    if (cp_n == CP_MAX) {
        cp_n--;
        for (uint8_t i = 0; i < cp_n; i++) memcpy(&checks[i], &checks[i + 1u], sizeof(Check));
    }
    Check *c = &checks[cp_n++];
    memcpy(&c->p, &player, sizeof(Player));
    c->cam_px = cam_px; c->cam_py = cam_py; c->portal_y = cam_portal_y; c->acc = scroll_acc;
    cp_last = cam_px;
}
void cp_remove(void) BANKED {
    cp_last = cam_px;
    if (cp_n > 1u) { cp_n--; return; }
    // the first one: back to the level's start
    Check *c = checks;
    memset(c, 0, sizeof(Check));
    player_init(&c->p, 0, 240);
    c->p.y_base = Y_BASE_MAX;
    c->cam_py = MAP_Y0 + 128u;
}

// A frame of it: the buttons, a checkpoint by itself every 140 px
void cp_frame(uint8_t down) BANKED {
    if (down & J_B) cp_add();
    if (down & (J_DOWN | J_SELECT)) cp_remove();
    if (setting_auto_checkpoints && cam_px > cp_last + CP_EVERY && (player.mode == MODE_SHIP || player.on_ground)) cp_add();
}

void cp_draw(void) BANKED {
    for (uint8_t i = 0; i < cp_n; i++) {
        const Check *c = &checks[i];
        uint16_t x = c->cam_px - viewb, y = (uint16_t)(c->p.y_base + c->p.world_y.b.h) - yb;
        if (x < 32u || x > 208u || y < 8u || y > 168u || sat_n > SPR_MAX - 2u) continue;
#ifdef SMS
        if (x < 40u || x > 200u) continue;  // (it would show beside the picture)
#endif
        uint8_t n = sat_n, t = view_rev ? 2u : 0;       // (turned round with the view: the halves change places)
        SAT_Y[n] = SAT_Y[(uint8_t)(n + 1u)] = (uint8_t)y;
        sat_n = n + 2u;
        uint8_t *q = SAT_XT + (uint8_t)(n << 1);
        q[0] = (uint8_t)x; q[1] = FIX_TILE(FIX_CHECK) + t;
        q[2] = (uint8_t)(x + 8u); q[3] = (uint8_t)(FIX_TILE(FIX_CHECK) + 2u) - t;
    }
}

// level_start (start.c) from the last checkpoint: the player, the camera and where the level's lists are there
void cp_take(void) BANKED {
    const Check *c = &checks[cp_n - 1u];
    memcpy(&player, &c->p, sizeof(Player));
    player.dead = 0;
    player.last_joy = 0;
    cam_px = cp_last = c->cam_px; cam_py = c->cam_py; cam_portal_y = c->portal_y; scroll_acc = c->acc;
    view_rev = pair_rev = player.reversed;
    cam_col = cam_px >> 4;
    SLOT2 = L.b_idx;
    const uint8_t *q = pal_q;
    while (cam_px >= pal_next) {
        cur_pal = *(const uint8_t *const *)(q + 2); cur_pal_bank = q[4];
        q += 5;
        pal_next = *(const uint16_t *)q;
    }
    pal_q = q;
    uint16_t v = (cam_px > PLAYER_SCREEN_X) ? (uint16_t)(cam_px - PLAYER_SCREEN_X) >> 4 : 0;
    SLOT2 = L.b_misc;
    uint8_t i = 0;
    while (i < L.n_swap && L.swaps[i].c < v) i++;
    swap_a = swap_b = i;
    if (cam_col < L.rec_cols) rec_goal = L.recn[cam_col];
    else rec_goal = L.recn[L.rec_cols - 1u];
}

// Its tiles: the records up to the camera, backwards, so that each place in VRAM is loaded once
#define seen_t (level_ram + 480)        // 512 tiles
#define seen_a (level_ram + 992)        // 160 animated
#define seen_p (level_ram + 1152)       // 128 pairs
void cp_tiles(void) BANKED {
    uint8_t bank = (uint8_t)(L.b_rec + (uint8_t)(rec_goal >> 11));
    uint16_t o = ((uint16_t)L.rec & 0x3FFFu) + ((uint16_t)((uint16_t)rec_goal & 2047u) << 3);
    if (o >= 0x4000u) { o -= 0x4000u; bank++; }
    rec_i = rec_goal;
    rec_bank = bank;
    rec_p = (const uint8_t *)(0x8000u + o);
    memset(seen_t, 0, 800);
    const Rec *r = (const Rec *)rec_p;
    SLOT2 = bank;
    q_n = 0;
    for (uint16_t n = rec_goal; n; n--) {
        if ((uint16_t)r == 0x8000u) { r = (const Rec *)0xC000u; SLOT2 = --bank; }
        r--;
        uint8_t k = r->kind;
        if (k) {
            uint8_t i = r->no;
            if (k <= 2u) {
                if (!seen_a[i]) {
                    seen_a[i] = 1;
                    if (k == 1u) {
                        memcpy(anim_tab + (uint16_t)i * 5u, r, 5);
                        if (anim_hi <= i) anim_hi = (uint8_t)(i + 1u);
                    }
                }
            } else if (!seen_p[i]) {
                seen_p[i] = 1;
                if (k == 3u) {
                    uint8_t *q = pair_tab + ((uint16_t)i << 2);
                    q[0] = (uint8_t)(uint16_t)r->src; q[1] = (uint8_t)((uint16_t)r->src >> 8); q[2] = r->bank; q[3] = 1;
                }
            }
            if (!(k & 1u)) continue;
        }
        uint16_t t = (uint16_t)((((uint16_t)r->hi << 8) | r->lo) & 0x3FFFu) >> 5;
        uint8_t *s = seen_t + t;
        const uint8_t *src = r->src;
        if (k == 3u && pair_rev) src += 64;
        for (uint8_t b = r->blocks; b; b--, s++, t++, src += 32) {
            if (*s) continue;
            *s = 1;
            uint8_t *q = QUEUE + (uint8_t)((uint8_t)(q_n << 2) + (uint8_t)(q_n << 1));
            uint16_t a = 0x4000u + (t << 5);
            q[0] = (uint8_t)a; q[1] = (uint8_t)(a >> 8); q[2] = r->bank;
            q[3] = (uint8_t)(uint16_t)src; q[4] = (uint8_t)((uint16_t)src >> 8); q[5] = 1;
            if (++q_n == 20u) { win_upload(); enable_interrupts(); q_n = pal_on = 0; SLOT2 = bank; }
        }
    }
    win_upload();
    enable_interrupts();
    q_n = pal_on = 0;
}
