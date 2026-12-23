// Pocket Dash, WonderSwan Color: a level's frame (ws/README.md).
//
// A frame: the game's logic, the map and the tiles of the columns to come, the sprites into the table not shown now. If
// that is done before line 140 the screen takes the new table there, and the vblank interrupt the new scroll values.
// All the data is in the console's formats (ws/tools/convert.py); nothing is converted while playing.
#include "play.h"
#include <string.h>
#include "bg_stream.h"
#include "music_beats.h"
#include "cube_icon_frames.h"
#include "settings.h"
#include "stats.h"
#include "gbc.h"

// ---- state other files expect
Player player;
uint8_t collision_columns[32];
uint8_t scratch_buf[256] __attribute__((aligned(2)));       // (dma)
uint8_t saw_on, debug_mode, mirror_instant;
uint16_t cam_portal_y;
static uint16_t level_map_h = 64;

volatile uint8_t go, vbl_n;
uint8_t v_x1, v_y1, v_x2, v_y2, v_ctl = 0x07, v_wl, v_wr, pal_on;
uint16_t drops;
uint16_t *spr = (uint16_t *)SPR_TAB0;
uint8_t spr_n;

static volatile uint8_t vb_work;        // the level's frame: also colours and tiles (volatile: only the interrupt reads it)
static void vblank_tiles(void);
__attribute__((assume_ss_data, interrupt)) void __far vbl(void) {
    if (gbc_on) gbc_vblank();
    else if (go) {
        outportb(0x10, v_x1); outportb(0x11, v_y1);
        outportb(0x12, v_x2); outportb(0x13, v_y2);
        outportb(0x00, v_ctl);
        outportb(0x08, v_wl); outportb(0x0A, v_wr);
        outportb(0x0C, v_wl); outportb(0x0E, v_wr);
        if (vb_work) vblank_tiles();
        go = 0;
    }
    vbl_n++;
    ws_int_ack(WS_INT_ACK_VBLANK);
    if (gbc_on) ia16_enable_irq();      // (the menus' screen changes at some lines)
    if (mus_on | mus_out | sfx_on) mus_tick();   // (the frame's end: up to 90 lines)
}

static uint8_t fur_beats_poll(void);
#include "../gen/shared.h"

WsLevel L;

// ---- the song's hits
uint16_t beat_p, beat_f;
uint8_t beat_c;
static uint8_t fur_beats_poll(void) {
    if (mus_again) { mus_again = 0; beat_p = L.beats; beat_f = 0; beat_c = 0; }
    if (mus_frame < beat_f) return 0;
    uint8_t c = beat_c;
    const uint8_t __far *q = ROM0(beat_p);
    beat_f = *(const uint16_t __far *)q;
    beat_c = q[2];
    beat_p += 3;
    return c;
}

// ---- level state
uint16_t cam_px, view, max_scroll_px, pal_x, pal_next, pal_q;
uint8_t scroll_acc, view_rev, level_no, band;
uint16_t rec_i, rec_goal;               // tile records done, to do up to this camera column
uint16_t cam_col, col_next, col_goal;   // map columns written / to write
uint16_t col_loaded;                    // collision columns
uint16_t sky_drift;                     // the background's own way
struct AnimTile anim_tab[ANIM_MAX];     // to 0: free
uint8_t anim_hi, anim_i, anim_f, anim_tick;
uint8_t obj_tick, obj_f, coin_tick, coin_f;
uint8_t act[256], lo_i;                 // touchable objects used; the first not yet left behind
uint16_t vis_a, vis_b;                  // the same of the objects shown: the player's, decorations
static uint8_t st_ofs[6];               // byte offset of the state shown, by object kind

// ---- tiles
void records_load(void) {
    while (rec_i != rec_goal) {
        BANK1(L.b_rec);
        WsRec r = *(const WsRec __far *)ROM1(L.rec + rec_i * 10u);
        rec_i++;
        if (r.kind == 2) { anim_tab[r.k].to = 0; continue; }
        BANK1(r.bank);
        if (r.kind) {
            struct AnimTile *a = anim_tab + r.k;
            a->to = r.to; a->from = r.from; a->bank = r.bank;
            if (r.k >= anim_hi) anim_hi = r.k + 1;
            dma(r.to, 3, r.from + ((uint16_t)anim_f << 5), 32);
        } else dma(r.to, 3, r.from, r.n);
    }
}

// ---- the map: 16 x 16 metatiles of the level, row r and column c at r & 15, c & 15 (mirrored: -c & 15)
static inline uint16_t *map_at(uint16_t c, uint8_t r) {
    uint8_t x = (uint8_t)c & 15;
    if (view_rev) x = -x & 15;
    return (uint16_t *)MAP2 + (((uint16_t)(r & 15) << 6) | (x << 1));
}
static inline void cell_put(uint16_t *m, uint16_t a, uint16_t b, uint16_t c, uint16_t d) {
    if (view_rev) {
        m[0] = b ^ 0x4000u; m[1] = a ^ 0x4000u;
        m[32] = d ^ 0x4000u; m[33] = c ^ 0x4000u;
    } else { m[0] = a; m[1] = b; m[32] = c; m[33] = d; }
}

// ---- cells with a second look (bg_stream.c): fading objects, by their place on the screen, and bricks, gone when
// broken. swap_a .. swap_b - 1: the fading ones faded now
#define BROKEN_MAX 8u
static uint16_t broken_c[BROKEN_MAX];
static uint8_t broken_r[BROKEN_MAX];
uint8_t broken_n, broken_i, broken_todo, swap_a, swap_b;
#define SWAPS ((const WsSwap __far *)ROM0(L.swaps))

void brick_break(uint16_t col, uint8_t row) {
    broken_c[broken_i] = col;
    broken_r[broken_i] = row;
    broken_todo |= 1u << broken_i;
    broken_i = (broken_i + 1u) & (BROKEN_MAX - 1u);
    if (broken_n < BROKEN_MAX) broken_n++;
    col_loaded = 0xFFFF;
}
static void swap_put(const WsSwap __far *s, uint8_t look) {
    if ((uint8_t)(s->r - band) >= 16u || (uint16_t)(col_next - 1u - s->c) > 15u) return;
    const uint16_t __far *w = s->look[look];
    cell_put(map_at(s->c, s->r), w[0], w[1], w[2], w[3]);
}
static void swap_brick(uint8_t i) {
    for (const WsSwap __far *s = SWAPS; s->c <= broken_c[i]; s++)
        if (s->c == broken_c[i] && s->r == broken_r[i]) { swap_put(s, 1); return; }
}
static void swaps_update(void) {
    for (uint8_t i = 0; broken_todo; i++) {
        if (broken_todo & (1u << i)) { broken_todo &= ~(1u << i); swap_brick(i); }
    }
    // (as far from the player as on the GBC, there and mirrored)
    uint16_t at = view + PLAYER_X, in = at + (view_rev ? 70u : 96u), out = at + 11u - (view_rev ? 26u : 0);
    for (; swap_b < L.n_swap && (SWAPS[swap_b].c << 4) < in; swap_b++) if (!SWAPS[swap_b].kind) swap_put(SWAPS + swap_b, 1);
    for (; swap_a < swap_b && (SWAPS[swap_a].c << 4) < out; swap_a++) if (!SWAPS[swap_a].kind) swap_put(SWAPS + swap_a, 0);
}
// drawn anew: again at their second look
void swaps_again(void) {
    for (uint8_t i = swap_a; i < swap_b; i++) if (!SWAPS[i].kind) swap_put(SWAPS + i, 1);
    for (uint8_t i = 0; i < broken_n; i++) swap_brick(i);
}

void column_put(uint16_t c) {
    const WsCol __far *v = (const WsCol __far *)ROM0(L.vcol) + c;
    uint16_t ids[16];
    BANK1((uint8_t)v->bank);
    const uint16_t __far *q = (const uint16_t __far *)ROM1(v->at) + (band - L.top);
    for (uint8_t i = 0; i < 16; i++) ids[i] = *q++;
    BANK1(L.b_cells);
    for (uint8_t i = 0; i < 16; i++) {
        const uint16_t __far *w = ROM1(L.cells + ids[i]);
        cell_put(map_at(c, band + i), w[0], w[1], w[2], w[3]);
    }
}
static void row_put(uint8_t r) {
    uint16_t c = (col_next > 16u) ? col_next - 16u : 0;
    for (; c < col_next; c++) {
        const WsCol __far *v = (const WsCol __far *)ROM0(L.vcol) + c;
        BANK1((uint8_t)v->bank);
        uint16_t id = ((const uint16_t __far *)ROM1(v->at))[r - L.top];
        BANK1(L.b_cells);
        const uint16_t __far *w = ROM1(L.cells + id);
        cell_put(map_at(c, r), w[0], w[1], w[2], w[3]);
    }
    if (L.n_swap) swaps_again();
}
uint8_t band_for(uint16_t y) {
    uint8_t t = y >> 4, b = (t > L.top + 3u) ? t - 3u : L.top;
    return (b > 49u) ? 49u : b;
}
// everything on the screen anew
void screen_draw(void) {
    col_goal = (view >> 4) + 16u;
    if (col_goal > L.w) col_goal = L.w;
    for (col_next = view >> 4; col_next < col_goal; col_next++) column_put(col_next);
    if (L.n_swap) swaps_again();
    sky_draw();
}
void sky_draw(void) {
    BANK1(ws_sky_bank);
    uint16_t from = ws_sky_addr + (view_rev ? 2048u : 0);
    for (uint16_t i = 0; i < 2048u; i += 512u) dma(MAP1 + i, 3, from + i, 512);
}

static void map_columns_load(uint16_t c) {
    uint8_t r = player.y_base >> 4;
    for (uint8_t k = 0; k < 2; k++) {
        WsCol v = ((const WsCol __far *)ROM0(L.mcol))[c + k];
        BANK1((uint8_t)v.bank);
        const uint8_t __far *q = ROM1(v.at + r);
        uint8_t *t = collision_columns + (k << 4);
        for (uint8_t i = 16; i; i--) *t++ = *q++;
    }
    for (uint8_t i = 0; i < broken_n; i++) {
        uint16_t d = broken_c[i] - c;
        uint8_t q = broken_r[i] - r;
        if (d < 2u && q < 16u) collision_columns[(d << 4) + q] = 0;
    }
}

// ---- objects
static uint16_t draw_objects(uint16_t p) {
    const WsObj __far *o = ROM0(p);
    uint16_t left = (view > 48u) ? view - 48u : 0, right = view + SCREEN_W + 24u;
    while (o->x < left) o++;
    p = FP_OFF(o);
    for (; o->x < right; o++) {
        int16_t y = o->y - cam_py - end_sy;
        if (y < -48 || y > 168) continue;
        int16_t x = o->x - view - end_sx;
        const uint16_t __far *q = ROM0(*(const uint16_t __far *)ROM0(o->states + st_ofs[(uint8_t)o->kind]));
        uint8_t n = (uint8_t)*q++;
        if (spr_n + n > SPR_MAX) break;
        for (; n; n--) {
            uint16_t d = *q++, w = *q++;
            int16_t sx = x + (int8_t)d, sy = y + (int8_t)(d >> 8);
            if (sx > -8 && sx < (int16_t)SCREEN_W && sy > -8 && sy < 144) put(sx, sy, w);
        }
    }
    return p;
}

// coins (sp_draw.c): one the player touches flies up for 40 frames
uint8_t coins_taken, cf_t[COINS];
static uint16_t cf_x[COINS], cf_y[COINS], cf_v[COINS];
uint16_t cf_def[COINS];
static void coin_take(uint8_t k, uint16_t x, uint16_t y) {
    coins_taken |= 1u << k;
    cf_t[k] = 1; cf_x[k] = x; cf_y[k] = y << 8; cf_v[k] = 0x0200;
}
static void coins_fly(void) {
    for (uint8_t k = 0; k < COINS; k++) {
        if (!cf_t[k]) continue;
        cf_y[k] -= cf_v[k] & 0xFF00u;
        cf_v[k] -= 0x0040u;
        if (++cf_t[k] >= 40u) { cf_t[k] = 0; continue; }
        int16_t x = cf_x[k] - view, y = (uint8_t)((cf_y[k] >> 8) - cam_py);
        if (y > 144) y -= 256;
        const uint16_t __far *q = ROM0(*(const uint16_t __far *)ROM0(cf_def[k] + coin_f));
        for (uint8_t n = (uint8_t)*q++; n && spr_n < SPR_MAX; n--) {
            uint16_t d = *q++, w = *q++;
            int16_t sx = x + (int8_t)d, sy = y + (int8_t)(d >> 8);
            if (sx > -8 && sx < (int16_t)SCREEN_W && sy > -8 && sy < 144) put(sx, sy, w);
        }
    }
}

// the objects the player touches (sp_draw.c process_sprite_logic; colour triggers are in the colour track)
typedef struct { uint16_t x, y; uint8_t o, pad; } LObj;
static void objects_logic(uint8_t joy) {
    uint16_t px = player.world_x, py = PLAYER_WORLD_Y(), p_front, back = (px > 48u) ? px - 48u : 0;
    t_px = px + 1u;
    if (player.mini) {
        py += MINI_BOX_TOP;
        p_front = px + MINI_BOX_RIGHT;
        t_py = py;
        t_bottom = py + 7u;
    } else {
        p_front = px + 15u;
        t_py = py + 1u;
        t_bottom = t_py + 15u;
    }
    t_front = p_front + 1u;
#define K ((const LObj __far *)ROM0(k))     // (a far pointer that moves crashes the compiler here)
    uint16_t k = L.logic + lo_i * (uint16_t)sizeof(LObj);
    while (lo_i < L.n_logic && K->x < back) { k += sizeof(LObj); lo_i++; }
    for (uint8_t i = lo_i; K->x < px + 18u; k += sizeof(LObj), i++) {
        if (act[i]) continue;
        uint16_t x = K->x, y = K->y;
        uint8_t o = K->o;
        if ((uint8_t)(o - 16u) < 4u) {
            if (touch_box(x, y, 4, 40, 1, 14)) {
                uint8_t f = (o >= 18u);
                if (player.gravity_flipped != f) { player.gravity_flipped = f; player.vel_y.w /= 2; }
                act[i] = 1;
            }
        } else if (o == OBJ_COIN1 || o == OBJ_COIN2 || o == OBJ_COIN3) {
            if (x <= p_front && px <= x + 15u && py <= y + 15u && (uint16_t)(py + (player.mini ? 6u : 15u)) >= y) {
                act[i] = 1;
                coin_take((o == OBJ_COIN1) ? 0 : (o == OBJ_COIN2) ? 1u : 2u, x, y);
            }
        } else if (x <= t_front && px <= x + 24u) touch_object(&player, o, x, y, joy, act + i);
    }
}

// ---- the player
uint16_t pl_id; uint16_t pl_shown;             // its picture: id, + 256 upside down
uint8_t turn_was;                       // upside down, + 2 mirrored
static uint8_t cube_id(uint8_t step) { return (view_rev && step) ? 48u - step : step; }
static void player_draw(void) {
    int16_t x = (cam_px < PLAYER_X) ? cam_px : PLAYER_X;
    int16_t y = (int16_t)PLAYER_WORLD_Y() + player_draw_dy - (int16_t)cam_py;
    uint8_t id, g = player.gravity_flipped;
    if (y < 0) y = 0;
    else if (y > 144) y = 144;
    if (end_st) { x = end_x; y = end_y; }
    hud_px = x;
    hud_py = y;
    hud_tilt = ship_tilt;
    // the cube spins the other way from now on: the step that looks the same (gameplay.c)
    uint8_t mir = g | view_rev << 1;
    if (mir != turn_was) {
        uint8_t s0 = cube_step(), c = mir ^ turn_was;
        if ((c == 1u || c == 2u) && s0) player.anim_frame = (uint8_t)(48u - s0) >> 1;
        if (c & 1u) ship_tilt = SHIP_FRAME_COUNT - 1u - ship_tilt;
        turn_was = mir;
    }
    cube_mirror = g;
    if (player.mode == MODE_SHIP) { if (!end_st) ship_tilt_update(); }
    else if (player.mode == MODE_UFO) ufo_tilt_update();
    if (player.mini) {
        y += 3;
        if (player.mode == MODE_CUBE) id = PL_MINI_CUBE + (cube_id(cube_turn(cube_step())) >> 1);
        else if (player.mode == MODE_BALL) {
            uint8_t k = cube_turn(ball_step()) / 3u;
            id = (k >= MINI_BALL_FRAMES) ? 243u + k - MINI_BALL_FRAMES : PL_MINI + MINI_BALL_FIRST + k;
        } else {
            if (player.mode == MODE_SHIP) id = end_st ? 176u + (player.anim_frame >> 1) : PL_MINI + MINI_SHIP_FIRST + mini_ship_img[ship_tilt];
            else if (ufo_tilt > UFO_FRAME_LEVEL) id = 240u + ufo_tilt - UFO_FRAME_LEVEL;
            else id = PL_MINI + MINI_UFO_FIRST + UFO_FRAME_LEVEL - ufo_tilt;
            if (g) y -= 8;
        }
    } else if (player.mode == MODE_SHIP) {
        id = end_st ? PL_SHIP_SPIN + player.anim_frame : PL_SHIP + ship_tilt;
        y += g ? -3 : 1;
        x--;
    } else if (player.mode == MODE_UFO) {
        id = PL_UFO + ufo_tilt;
        y--;
        x--;
    } else if (player.mode == MODE_BALL) {
        id = PL_BALL + cube_turn(ball_step());
    } else {
        id = cube_id(cube_turn(cube_step()));
        x--;
    }
    pl_id = id | (uint16_t)g << 8;
    // (the cube is never mirrored: the mirrored view turns it the other way)
    uint16_t w = FRONT;
    uint8_t swap = (view_rev && player.mode == MODE_CUBE && !player.mini) ? 2u : 0;
    if (view_rev && player.mode == MODE_CUBE) w |= 0x4000u;
    for (uint8_t i = 0; i < 4; i++) {
        int16_t sx = x + ((i & 2) << 2), sy = y + ((i & 1) << 3);
        // (in the pull each half goes behind the end wall once it touches it)
        if (sy < 144) put(sx, sy, ((end_st && sx > (int16_t)WALL_X - 8) ? w & (uint16_t)~FRONT : w) | (i ^ swap));
    }
}

// all sprites from n on for the mirrored view
static void sprites_turn(uint8_t n) {
    for (uint16_t *s = spr + ((uint16_t)n << 1); n < spr_n; n++, s += 2) {
        s[0] ^= 0x4000u;
        s[1] = (uint16_t)((uint8_t)(SCREEN_W - 8u) - (uint8_t)(s[1] >> 8)) << 8 | (uint8_t)s[1];
    }
}

void view_set(void) {
    view = (cam_px > PLAYER_X) ? cam_px - PLAYER_X : 0;
    int16_t sx = view_rev ? -end_sx : end_sx;
    v_x2 = (view_rev ? 48u - (uint8_t)view : (uint8_t)view) + sx;
    v_y2 = (uint8_t)cam_py + end_sy;
    if (setting_parallax_enabled) {
        v_x1 = (view_rev ? 32u - (uint8_t)sky_drift : (uint8_t)sky_drift) + sx;
        v_y1 = (uint8_t)(34u + (cam_py >> 5)) + end_sy;    // (as in Geometry Dash Advance)
    } else {                            // (SHOW BG: it stays with the level)
        v_x1 = v_x2;
        v_y1 = v_y2;
    }
}

// The sprites and the scroll values are ready: shown from the next frame on. Returns in that frame's vblank
uint8_t seen;                           // vbl_n when the last one was shown
void frame_show(void) {
    uint8_t v;
    while ((v = inportb(0x02)) >= 138u && v < 144u) ;       // (the console reads the sprite table about line 142)
    uint8_t late = (uint8_t)(vbl_n - seen);                 // vblanks since the last one shown: 0 if in time
    outportb(0x04, (uint16_t)spr >> 9);
    outportb(0x06, spr_n);
    v = vbl_n;
    __asm__ volatile ("" ::: "memory");   // (all the interrupt reads is in memory now)
    go = 1;
    while (vbl_n == v) ia16_halt();
    drops += late;
    seen = vbl_n;
    spr = (uint16_t *)((uint16_t)spr ^ (SPR_TAB0 ^ SPR_TAB1));
}

uint8_t jump_off;                       // a jump button still held from a menu
// Up jumps too, and B unless it places checkpoints; FLIP A/B: the other button does
uint8_t level_joypad(void) {
    uint8_t joy = joypad();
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

// Colours and tiles for the frame shown now, before the music takes its time
extern uint16_t pl_shown;
void pal_put(const uint16_t *s, uint8_t which) {
    if (which & 1u) {
        dma(PALETTES, 0, (uint16_t)s, 32);
        dma(PALETTES + 2u * 32u, 0, (uint16_t)(s + 32), 32);
        dma(PALETTES + 3u * 32u, 0, (uint16_t)(s + 96), 32);
    }
    if (which & 2u) {
        dma(PALETTES + 256, 0, (uint16_t)(s + 16), 32);
        dma(PALETTES + 256 + 3u * 32u, 0, (uint16_t)(s + 48), 96);
    }
}
static void vblank_tiles(void) {
    uint8_t bank = inportb(0xC3);
    if (fx_up) {
        pal_put(fx_pal, fx_up);
        fx_up = 0;
    }
    if (pal_on && fx < FX_LOAD) { pal_on = 0; pal_put(lvl_pal, 1); }
    if (pl_id != pl_shown) {
        pl_shown = pl_id;
        uint8_t id = (uint8_t)pl_id;
        if (id < 48u || (uint8_t)(id - PL_MINI_CUBE) < 24u) {   // the icon's
            if (id >= 48u) id -= PL_MINI_CUBE - 48u;
            BANK1(pl_bank);
            dma(TILES, 3, pl_at + ((uint16_t)id << 7), 128);
        } else {
            BANK1(ws_player_bank);
            dma(TILES, 3, pl_id << 7, 128);
        }
    }
    // a step of the animated tiles: a sixth of them a frame, like the GBC (a step every 6 frames)
    for (uint8_t k = (uint8_t)(anim_hi + 5u) / 6u; k && anim_i < anim_hi; k--, anim_i++) {
        struct AnimTile *a = anim_tab + anim_i;
        if (!a->to) continue;
        BANK1(a->bank);
        dma(a->to, 3, a->from + ((uint16_t)anim_f << 5), 32);
    }
    if (++anim_tick >= 6u && anim_i >= anim_hi) {
        anim_tick = 0;
        anim_i = 0;
        if (++anim_f >= 3u) anim_f = 0;
        while (anim_hi && !anim_tab[anim_hi - 1].to) anim_hi--;
    }
    BANK1(bank);
}

// dark before a level: about as long as the Game Boy Color takes to load one
#define ENTER_FRAMES 38u
void play(uint8_t n) {
    uint8_t prev = 0xFF;
    attempt_count = 0;
    level_pick = n;
    practice = cp_n = 0;
again:
    entering = 1;
    outportb(0x01, 0);                  // black until the level comes out of the dark
    {
        uint8_t t = vbl_n;
        level_screen();
        while ((uint8_t)(vbl_n - t) < ENTER_FRAMES) ia16_halt();
    }
    level_start();
    for (;;) {
        uint8_t joy = level_joypad(), down = joy & (uint8_t)~prev;
        prev = joy;
        if ((down & J_START) && !end_st && fx == FX_IDLE) {
            uint8_t r = pause_run();
            if (r == PAUSE_MENU) {
                stats_save();
                mus_stop();
                if (setting_sfx_enabled) sfx_play(1, SFX_ALONE);
                colours_save();
                level_fade(0);
                while (sfx_on) ia16_halt();
                return;
            }
            if (r) level_start();
            prev = 0xFF;
            jump_off = 1;
            continue;
        }
        if (practice && !end_st) cp_frame(down);
        if (!end_st) {
            uint16_t s = scroll_acc + SCROLL_SPEED_FP;
            cam_px += s >> 8;
            scroll_acc = (uint8_t)s;
            if (view_rev || cam_px > PLAYER_X) sky_drift++;
            if (cam_px >= max_scroll_px) { cam_px = max_scroll_px; end_start(); }
            pal_x = cam_px;
        }
        if (end_st) {
            pal_x += SCROLL_SPEED_FP >> 8;
            if (!end_step()) {
                if (!level_complete()) return;
                attempt_count = 0;
                cp_n = 0;
                goto again;
            }
        }
        player.world_x = cam_px;
        // (what the level needs from here on waits for the next frame: until then the last picture shows the places it takes)
        if (rec_i != rec_goal) records_load();
        uint16_t cc = cam_px >> 4;
        if (cc != cam_col) {
            cam_col = cc;
            if (cc < L.rec_cols) rec_goal = ((const uint16_t __far *)ROM0(L.recn))[cc];
        }

        if (!end_st) {
            if ((joy & J_A) && !(player.last_joy & J_A) && player.vel_y.w != 0 &&
                player.mode != MODE_UFO && player.mode != MODE_SHIP) player.orb_buffered = 1;
            objects_logic(joy);
            uint8_t ly = player.world_y.b.h;
            if (ly < 48u && player.y_base > level_top_px) {
                uint8_t d = (player.y_base - level_top_px > 128u) ? 128u : player.y_base - level_top_px;
                player.y_base -= d;
                player.world_y.b.h = ly + d;
                col_loaded = 0xFFFF;
            } else if (ly >= 208u && player.y_base < Y_BASE_MAX) {
                uint8_t d = (Y_BASE_MAX - player.y_base > 128u) ? 128u : Y_BASE_MAX - player.y_base;
                player.y_base += d;
                player.world_y.b.h = ly - d;
                col_loaded = 0xFFFF;
            }
            if (cc != col_loaded) { map_columns_load(cc); col_loaded = cc; }
            uint8_t died = player_update(&player, joy, collision_columns, 16);
            if (debug_mode) died = player.dead = 0;     // (the tests)
            if (died) {
                fx_cancel();
                death_show();
                level_start();
                continue;
            }
            update_camera_y();
        }
        uint16_t shown = view;
        view_set();

        // the map of what comes next
        fx_frame();
        {
            uint8_t t = cam_py >> 4, b = (cam_py + 145u) >> 4;
            if (t < band + 1u && band > L.top) row_put(--band);
            else if (b > band + 14u && band < 49u) { band++; row_put(band + 15u); }
            col_goal = (shown >> 4) + 16u;
            if (col_goal > L.w) col_goal = L.w;
            if (fx != FX_LOAD) while (col_next < col_goal) { column_put(col_next); col_next++; }
        }
        if (L.n_swap) swaps_update();
        uint8_t pal = 0;
        while (pal_x >= pal_next) {
            pal_q += PAL_STEP;
            pal_next = *(const uint16_t __far *)ROM0(pal_q + PAL_STEP);
            pal = 1;
        }
        if (pal) { pal_take(); pal_on = 1; }

        // sprites
        rod_pulse_update();
        st_ofs[1] = deco_set;
        if (++obj_tick >= 5u) { obj_tick = 0; obj_f = (obj_f + 2u) & 7u; }
        st_ofs[2] = obj_f;
        if (++coin_tick >= 5u) { coin_tick = 0; coin_f += 2; if (coin_f >= 12u) coin_f = 0; }
        for (uint8_t k = 0; k < COINS; k++) st_ofs[3 + k] = (coins_taken & (1u << k)) ? 12u : coin_f;
        spr_n = 0;
        hud_percent();
        uint8_t hud_n = spr_n;
        if (end_st < 2u) player_draw();
        hud_attempt();
        if (practice) cp_draw();
        coins_fly();
        vis_a = draw_objects(vis_a);
        vis_b = draw_objects(vis_b);
        if (max_scroll_px - cam_px <= END_AHEAD) end_particles();
        if (setting_trail && !fx) hud_trail();
        if (view_rev) sprites_turn(hud_n);
        if (fx) fx_sprites(hud_n);

        vb_work = 1;
        frame_show();
        vb_work = 0;
    }
}
