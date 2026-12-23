// The pause menu and practice mode (the GBC's gameplay.c: pause_menu, practice_*), and what the screens over a level share:
// their pictures go into tiles the map does not show, whose own pictures come back afterwards.
#include "play.h"
#include <string.h>
#include "cube_icon_frames.h"
#include "settings.h"
#include "gbc.h"
#include "../gen/looks.h"

extern uint8_t seen;
extern uint16_t pl_shown;

void show(void) {
    frame_show();
    drops = 0;                          // (only the level's frames count)
}

// ---- tiles
static uint16_t tk_next, tk_n;          // the next one to look at, taken so far
#define TAKEN ((uint16_t *)0xFC00)      // 128 (0xFD00 on: free)
void tiles_scan(void) {
    memset(USED, 0, 512);
    for (uint16_t *m = (uint16_t *)MAP2; m < (uint16_t *)(MAP2 + 0x800u); m++) if (!(*m & 0x2000u)) USED[*m & 511u] = 1;
    memset(USED + FIX_AT, 1, ws_start_len / 32u - SKY_N);
    USED[0] = 1;
    tk_next = 0; tk_n = 0;
}
// n tiles of the art; their places from PLACE[place] on
void tiles_take(uint8_t place, uint16_t art, uint8_t n) {
    uint8_t bank = inportb(0xC3);
    BANK1(ws_over_bank);
    for (; n; n--, art++) {
        while (tk_next < 511u && USED[tk_next]) tk_next++;
        uint16_t t = TILES + (tk_next << 5);
        dma(TILES_SAVE + (tk_n << 5), 0, t, 32);
        dma(t, 3, ws_over_addr + (art << 5), 32);
        TAKEN[tk_n++] = tk_next;
        PLACE[place++] = tk_next++;
    }
    BANK1(bank);
}
void tiles_back(void) {
    for (uint16_t i = 0; i < tk_n; i++) dma(TILES + (TAKEN[i] << 5), 0, TILES_SAVE + (i << 5), 32);
    tk_n = 0;
    pl_shown = 0xFFFF;
}

// ---- colours
void colours_save(void) { memcpy(PAL_SAVE, (void *)PALETTES, 512); }
void colours_show(uint8_t s) {
    uint16_t *d = (uint16_t *)PALETTES;
    const uint16_t *q = PAL_SAVE;
    for (uint16_t i = 256; i; i--) {
        uint16_t c = *q++;
        if (c && s < 4u) c = (((c & 0xF0Fu) * s >> 2) & 0xF0Fu) | (((c & 0x0F0u) * s >> 2) & 0x0F0u);
        *d++ = c;
    }
}
// The level comes out of the dark or goes: the colours at PAL_SAVE
void level_fade(uint8_t in) {
    for (uint8_t i = 1; i <= 4u; i++) {
        for (uint8_t v = vbl_n; vbl_n == v;) ia16_halt();
        colours_show(in ? i : 4u - i);
        for (uint8_t v = vbl_n; vbl_n == v;) ia16_halt();
    }
    seen = vbl_n;
}

// ---- the pause menu
enum { P_MENU, P_PLAY, P_RESTART, P_PRACTICE };
#define N_PAUSE (A_PRACTICE + N_PRACTICE)
#define OVER_PAL 0x0400u                // sprite palette 2
static void art(int16_t x, int16_t y, uint8_t k) { put(x, y, PLACE[k] | FRONT | OVER_PAL); }
static void button(int16_t x, int16_t y, uint8_t k, uint8_t w) {
    for (; w; w--, x += 8) for (uint8_t r = 0; r < 32u; r += 8u) art(x, y + r, k++);
}
static void menu_draw(uint8_t sel) {
    static const uint8_t cx[4] = { 32, 76, 120, 76 }, cy[4] = { 86, 85, 86, 124 };
    spr_n = 0;
    art(32 + cx[sel], cy[sel], A_CURSOR);
    button(32 + 24, (sel == P_MENU) ? 52 : 54, A_MENU, 3);
    button(32 + 64, (sel == P_PLAY) ? 52 : 54, A_PLAY, 4);
    button(32 + 112, (sel == P_RESTART) ? 52 : 54, A_RESTART, 3);
    button(32 + 68, (sel == P_PRACTICE) ? 96 : 98, A_PRACTICE, 3);
    for (uint8_t i = 0; i < N_PAUSED; i++) art(32 + 56 + (i << 3), 32, A_PAUSED + i);
}
uint8_t pause_run(void) {
    static const uint16_t own[] = { PAUSE_COLOURS };
    uint8_t mus = mus_on, sel = P_PLAY, prev = 0xFF, out = 0;
    mus_stop();
    spr_n = 0;
    show();
    colours_save();
    colours_show(1);
    memcpy((uint16_t *)PALETTES + 128 + 33, own, sizeof(own));
    tiles_scan();
    tiles_take(0, 0, N_PAUSE);
    for (;;) {
        menu_draw(sel);
        show();
        uint8_t joy = joypad(), down = joy & (uint8_t)~prev;
        prev = joy;
        if (down & J_LEFT) sel = (sel - 1u) & 3u;
        else if (down & J_RIGHT) sel = (sel + 1u) & 3u;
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
                    cp_frame(J_B);
                    if (setting_music_enabled) { practice_song(); mus_stop(); mus = 1; }
                }
            }
            break;
        }
    }
    spr_n = 0;
    show();
    tiles_back();
    colours_show(4);
    if (mus && out != PAUSE_MENU && (practice || !out)) mus_go();
    seen = vbl_n;
    return out;
}

// ---- practice mode
#define CP_MAX 10u
#define CP_EVERY 140u
typedef struct { Player p; uint16_t cam_px, cam_py, portal_y, drift; uint8_t acc, tilt, ufo; } Check;
#define checks ((Check *)CHECKS)
typedef char checks_fit[(sizeof(Check) * CP_MAX <= TILES_SAVE - CHECKS) ? 1 : -1];
uint8_t practice, cp_n;
static uint16_t cp_last;

void practice_song(void) { mus_start(ws_fur_song[21]); }        // (FUR_STAYINSIDEME)

static void cp_add(void) {
    if (cp_n == CP_MAX) {
        cp_n--;
        for (uint8_t i = 0; i < cp_n; i++) checks[i] = checks[i + 1u];
    }
    Check *c = &checks[cp_n++];
    c->p = player;
    c->cam_px = cam_px; c->cam_py = cam_py; c->portal_y = cam_portal_y; c->acc = scroll_acc; c->drift = sky_drift;
    c->tilt = ship_tilt; c->ufo = ufo_tilt;
    cp_last = cam_px;
}
void cp_remove(void) {
    cp_last = cam_px;
    if (cp_n > 1u) { cp_n--; return; }
    // the first one: back to the level's start
    Check *c = checks;
    memset(c, 0, sizeof(Check));
    player_init(&c->p, 0, 240);
    c->p.y_base = Y_BASE_MAX;
    c->cam_py = MAP_Y0 + 128u;
    c->tilt = SHIP_FRAME_LEVEL; c->ufo = UFO_FRAME_LEVEL;
}
// A frame of it: the buttons, a checkpoint by itself every 140 px
void cp_frame(uint8_t down) {
    if (down & J_B) cp_add();
    if (down & (J_DOWN | J_SELECT)) cp_remove();
    if (setting_auto_checkpoints && cam_px > cp_last + CP_EVERY && (player.mode == MODE_SHIP || player.on_ground)) cp_add();
}
void cp_draw(void) {
    for (uint8_t i = 0; i < cp_n; i++) {
        const Check *c = &checks[i];
        int16_t x = c->cam_px - view, y = c->p.y_base + c->p.world_y.b.h - cam_py;
        if (x < -15 || x > (int16_t)SCREEN_W || y < -15 || y > 143 || spr_n > SPR_MAX - 4u) continue;
        for (uint8_t k = 0; k < 4u; k++) {
            int16_t sx = x + ((k & 2u) << 2), sy = y + ((k & 1u) << 3);
            if (sx > -8 && sx < (int16_t)SCREEN_W && sy > -8 && sy < 144) put(sx, sy, FIX(FIX_CHECK + k));
        }
    }
}
// The player, the camera and where the level's lists are there
void cp_take(void) {
    const Check *c = &checks[cp_n - 1u];
    player = c->p;
    player.dead = 0;
    player.last_joy = 0;
    cam_px = pal_x = cp_last = c->cam_px; cam_py = c->cam_py; cam_portal_y = c->portal_y; scroll_acc = c->acc; sky_drift = c->drift;
    ship_tilt = c->tilt; ufo_tilt = c->ufo;
    view_rev = player.reversed;
    cam_col = cam_px >> 4;
    while (cam_px >= pal_next) {
        pal_q += PAL_STEP;
        pal_next = *(const uint16_t __far *)ROM0(pal_q + PAL_STEP);
    }
    uint16_t v = (cam_px > PLAYER_X) ? (cam_px - PLAYER_X) >> 4 : 0;
    const WsSwap __far *s = ROM0(L.swaps);
    uint8_t i = 0;
    while (i < L.n_swap && s[i].c < v) i++;
    swap_a = swap_b = i;
    rec_goal = ((const uint16_t __far *)ROM0(L.recn))[(cam_col < L.rec_cols) ? cam_col : L.rec_cols - 1u];
}
