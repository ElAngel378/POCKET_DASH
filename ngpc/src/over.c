// The pause menu and practice mode (the GBC's gameplay.c: pause_menu, practice_*), and what the screens over a level share: their pictures go
// into tiles the picture does not show, whose own pictures come back afterwards. From ws/src/over.c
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
#define SAVED 60u                       // (more: LEVEL COMPLETE, after which the level is loaded again)
typedef char saved_fits[(PAUSE_TILES <= SAVED && N_NB <= SAVED) ? 1 : -1];
uint16_t place[128];
uint8_t tiles_short;
static uint8_t used[64];                // a bit each
static uint16_t taken[SAVED], tk_next, tk_n;            // the next one to look at, taken so far
static uint8_t tiles_save[SAVED * 16u] __attribute__((aligned(2)));
static void use(uint16_t t) { used[t >> 3] |= 1u << (t & 7u); }
void tiles_scan(void) {
    memset(used, 0, sizeof(used));
    uint8_t x = v_x2 >> 3, y = v_y2 >> 3;
    for (uint8_t r = 0; r < 20u; r++) for (uint8_t c = 0; c < 21u; c++)
        use(((uint16_t *)MAP2)[(uint16_t)((y + r) & 31u) << 5 | ((x + c) & 31u)] & 511u);
    for (uint16_t t = 0; t < FIX_AT + (ws_start_len >> 4) - SKY_N; t++) use(t);
    tk_next = tk_n = 0;
}
// n tiles of the art; where they are: place[at] on
void tiles_take(uint8_t at, uint16_t art, uint8_t n) {
    for (; n; n--, art++) {
        while (tk_next < SKY_AT - 1u && (used[tk_next >> 3] >> (tk_next & 7u) & 1u)) tk_next++;
        if (tk_next >= SKY_AT - 1u) { tiles_short++; place[at++] = SKY_AT - 1u; continue; }
        uint16_t t = TILES + (tk_next << 4);
        if (tk_n < SAVED) {
            copy((uint16_t)tiles_save + (tk_n << 4), 0, t, 16);
            taken[tk_n++] = tk_next;
        }
        copy(t, ws_over_bank, ws_over_addr + (art << 4), 16);
        place[at++] = tk_next++;
    }
}
void tiles_back(void) {
    for (uint16_t i = 0; i < tk_n; i++) copy(TILES + (taken[i] << 4), 0, (uint16_t)tiles_save + (i << 4), 16);
    tk_n = 0;
    pl_shown = 0xFFFF;
}

// ---- the pause menu
enum { P_MENU, P_PLAY, P_RESTART, P_PRACTICE };
static const struct { uint8_t tile, pal; } __far pics[] = PAUSE_ART;
static void art(int16_t x, int16_t y, uint8_t k) {
    if (pics[k].tile != 255u) put(x, y, place[pics[k].tile] | (uint16_t)pics[k].pal << 9 | FRONT);
#if PAUSE_MORE_N
    static const uint8_t __far more[][3] = PAUSE_MORE;          // what has more than 3 colours
    for (uint8_t i = 0; i < PAUSE_MORE_N; i++) if (more[i][0] == k) put(x, y, place[more[i][1]] | (uint16_t)more[i][2] << 9 | FRONT);
#endif
}
static void button(int16_t x, int16_t y, uint8_t k, uint8_t w) {
    for (; w; w--, x += 8) for (uint8_t r = 0; r < 32u; r += 8u) art(x, y + r, k++);
}
static void menu_draw(uint8_t sel) {
    static const uint8_t cx[4] = { 32, 76, 120, 76 }, cy[4] = { 86, 85, 86, 124 };
    spr_n = 0;
    art(cx[sel], cy[sel], A_CURSOR);
    button(24, (sel == P_MENU) ? 52 : 54, A_MENU, 3);
    button(64, (sel == P_PLAY) ? 52 : 54, A_PLAY, 4);
    button(112, (sel == P_RESTART) ? 52 : 54, A_RESTART, 3);
    button(68, (sel == P_PRACTICE) ? 96 : 98, A_PRACTICE, 3);
    for (uint8_t i = 0; i < N_PAUSED; i++) art(56 + (i << 3), 32, A_PAUSED + i);
}
uint8_t pause_run(void) {
    static const uint16_t __far own[PAUSE_PALS * 4u] = PAUSE_COLOURS;
    uint8_t mus = mus_on, sel = P_PLAY, prev = 0xFF, out = 0;
    mus_stop();
    spr_n = 0;
    show();
    colours_show(1);
    for (uint8_t i = 0; i < PAUSE_PALS * 4u; i++) ((uint16_t *)PALS)[i] = own[i];
    tiles_scan();
    tiles_take(0, 0, PAUSE_TILES);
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
static Check checks[CP_MAX];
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
        if (x < -15 || x > (int16_t)SCREEN_W || y < -15 - UP || y > 143) continue;
        for (uint8_t k = 0; k < 4u; k++) put(x + ((k & 2u) << 2), y + ((k & 1u) << 3), FIX(FIX_CHECK + k));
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
