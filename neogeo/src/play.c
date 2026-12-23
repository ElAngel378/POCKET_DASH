// Pocket Dash, Neo Geo: a level's frame (neogeo/README.md), after the WonderSwan version's (ws/src/play.c).
//
// The console has only sprites: the background is 22 columns of tiles, the level 22 more, each as high as the memory for it
// goes round (512 lines), so a column is written once, when it comes in at the right. Everything else is in two lots of
// sprites that take turns: this frame's are written while the last ones show, and the vertical blank swaps them.
#include "game.h"
#include "gbc.h"
#include "songs.h"
#include "bg_stream.h"
#include "music_beats.h"
#include "cube_icon_frames.h"
#include "settings.h"
#include "look.h"
#include "icon_catalog.h"

// ---- state the game's own files expect
Player player;
uint8_t collision_columns[32];
uint8_t scratch_buf[256] __attribute__((aligned(4)));               // the level's collision types (col_tab)
uint8_t saw_on, debug_mode, mirror_instant;
uint16_t cam_portal_y;
static uint16_t level_map_h = 64;
extern uint8_t player_draw_dy;

const Level *L;
volatile uint16_t vbl_n, mus_frame;
volatile uint8_t go;
uint8_t mus_on, mus_hold;
uint16_t drops, drops_last;             // frames shown twice: in this level, in the last one (the tests)
volatile uint16_t level_no;

// ---- the song's hits
static const Beat *beat_p;
static uint8_t beat_c;
static uint16_t beat_f;
extern volatile uint8_t test_mode;
extern const uint32_t ng_icons[][72];
static uint8_t fur_beats_poll(void) {
    if (!mus_on || mus_frame < beat_f) return 0;
    uint8_t c = beat_c;
    beat_f = beat_p->frame;
    beat_c = (uint8_t)beat_p->code;
    beat_p++;
    return c;
}
#include "shared.h"

// ---- level state
uint16_t cam_px, max_scroll_px;
int16_t view, player_sx;
uint8_t view_rev;
static uint16_t pal_x;
static const PalStep *pal_q;
static uint8_t scroll_acc, band;        // band: the first row kept up to date
static uint16_t sky_drift;              // the background's own way
static uint16_t col_next, sky_next;     // columns to write next: the level's, the background's
static uint16_t col_first;              // the level's first one that is there
static uint16_t col_loaded;             // collision columns
static uint8_t spin_f, spin_t;          // turning pictures: which of 3, and which sixth of them is next
static uint16_t spin_a, spin_b;         // those in the columns written: L->spins[a .. b - 1]
static uint8_t obj_tick, obj_f, coin_tick, coin_f;
static uint8_t act[256];                // touchable objects used
static uint16_t lo_i;                   // the first not yet left behind
static const Obj *vis_a, *vis_b;        // the same of the objects shown: the player's, decorations
static uint8_t st_now[6];               // the state shown, by object kind

#define FX_IDLE 0                       // the mirror portals' curtain
#define FX_CLOSE 1u
#define FX_LOAD 2u
#define FX_OPEN 3u
static uint8_t fx, fx_k;

// ---- what the vertical blank writes
#define QUEUE 512u
static uint16_t vq[QUEUE][2];
static uint16_t vq_n;
void vram_put(uint16_t at, uint16_t v) { vq[vq_n][0] = at; vq[vq_n][1] = v; if (vq_n < QUEUE - 1u) vq_n++; }
static uint16_t v_y[2][SPR_MAX];        // the sprites' y and height, for both lots
static uint16_t v_n[2];
uint16_t spr_n;
static uint8_t lot;                     // the lot being written
static uint8_t back;                    // which of the two sets of columns is shown (from the next frame on)
#define SPR_SKY (SPR_BACK + (back ? 2u * COLUMNS : 0))
#define SPR_MAP (SPR_SKY + COLUMNS)
static uint16_t v_sky_x[COLUMNS], v_map_x[COLUMNS], v_sky_y, v_map_y;
uint16_t src_pal[48];                   // the level's source colours (convert.py), and all palettes from them
static uint16_t map_pal[MAP_PALS * 16u];
static uint16_t pal_sky[3];
static uint16_t spr_pal[(1u + OBJ_PALS) * 16u];         // the player's, the objects'
static uint8_t pal_on, pal_ready;       // 1: the level's, 2: the sprites'
static uint8_t mix_map = 4, mix_spr = 4;                // quarters of the way from the sky's colour to their own
static int16_t open_l = -16, open_r = SCREEN_W;         // where the mirror portals' curtain is open

#define Y_WORD(y, h) ((uint16_t)((496 - (y)) & 511) << 7 | (h))

void rom_callback_VBlank(void) {
    vbl_n++;
    if (mus_on && !mus_hold) mus_frame++;
    static uint8_t sent;
    extern uint8_t snd_q[8], snd_w;     // one command a frame: the sound processor needs its time
    static uint8_t playing;
    if (playing && !mus_on) { SOUND = SND_STOP; playing = 0; }
    else if (sent != snd_w) {
        uint8_t c = snd_q[sent++ & 7u];
        SOUND = c;
        if (c >= SND_SONG) playing = 1;
    }
    if (sfx_on) sfx_on--;
    if (gbc_on) { gbc_vblank(); return; }
    if (!go) return;
    volatile uint16_t *d = &VRAM_DATA;
    VRAM_STEP = 1;
    const uint16_t *q = v_y[lot];
    VRAM_ADDR = SCB3 + SPR_OBJ + (lot ? SPR_MAX : 0);
    for (uint16_t n = v_n[lot]; n; n--) *d = *q++;
    VRAM_ADDR = SCB3 + SPR_OBJ + (lot ? 0 : SPR_MAX);
    for (uint16_t n = v_n[lot ^ 1u]; n; n--) *d = 0;
    VRAM_ADDR = SCB3 + SPR_BACK;
    if (back) for (uint16_t n = 2u * COLUMNS; n; n--) *d = 0;
    uint16_t y = v_sky_y;
    for (uint16_t n = COLUMNS; n; n--) *d = y;
    y = v_map_y;
    for (uint16_t n = COLUMNS; n; n--) *d = y;
    if (!back) for (uint16_t n = 2u * COLUMNS; n; n--) *d = 0;
    q = v_sky_x;
    VRAM_ADDR = SCB4 + SPR_SKY;
    for (uint16_t n = COLUMNS; n; n--) *d = *q++;
    q = v_map_x;
    for (uint16_t n = COLUMNS; n; n--) *d = *q++;
    q = vq[0];
    for (uint16_t n = vq_n; n; n--) { VRAM_ADDR = *q++; *d = *q++; }
    vq_n = 0;
    if (pal_ready & 2u) {
        const uint16_t *s = spr_pal;
        volatile uint16_t *p = PALETTES + 16;
        for (uint16_t n = 16; n; n--) *p++ = *s++;
        p = PALETTES + PAL_OBJ * 16u;
        for (uint16_t n = OBJ_PALS * 16u; n; n--) *p++ = *s++;
    }
    if (pal_ready & 1u) {
        volatile uint32_t *p = (volatile uint32_t *)(PALETTES + PAL_MAP * 16u);
        const uint32_t *s = (const uint32_t *)map_pal;
        for (uint16_t n = MAP_PALS * 2u; n; n--) { *p++ = *s++; *p++ = *s++; *p++ = *s++; *p++ = *s++; }
        PALETTES[33] = pal_sky[1];
        PALETTES[34] = pal_sky[2];
        BACKDROP = pal_sky[0];
    }
    pal_ready = 0;
    go = 0;
}
void wait_vbl(void) { uint16_t v = vbl_n; while (vbl_n == v) ; }

uint8_t snd_q[8], snd_w;
void snd(uint8_t c) {
    snd_q[snd_w & 7u] = c;
    snd_w++;
}

// ---- colours: 15 bits with red lowest (as on the Game Boy Color) -> the console's, whose lowest bits are apart
static uint16_t hw(uint16_t c) {
    uint16_t r = c & 31u, g = c >> 5 & 31u, b = c >> 10 & 31u;
    return (r >> 1) << 8 | (g >> 1) << 4 | b >> 1 | (r & 1u) << 14 | (g & 1u) << 13 | (b & 1u) << 12;
}
static uint16_t between(uint16_t a, uint16_t b, uint16_t t) {   // t sixteenths of a, the rest b
    if (!t) return b;
    uint16_t u = 16u - t, o = 0;
    for (uint16_t s = 0; s < 15u; s += 5u) o |= ((a >> s & 31u) * t + (b >> s & 31u) * u + 8u) >> 4 << s;
    return o;
}
static uint16_t look_col[2] = { 15u | 31u << 5, 31u << 5 | 31u << 10 };        // the player's colours
static uint16_t accent(uint16_t c, uint16_t sky) {      // with a quarter of the sky (famidash_bg.c add_sky)
    uint16_t o = 0;
    for (uint16_t s = 0; s < 15u; s += 5u) {
        uint16_t v = (c >> s & 31u) + ((sky >> s & 31u) >> 2);
        o |= ((v > 31u) ? 31u : v) << s;
    }
    return o;
}
void pal_take(void) {                   // the colours at pal_q, into map_pal
    uint16_t *c = src_pal, *m = src_pal + 32;
    for (uint8_t i = 1; i < 16u; i++) c[i] = pal_q->bg[i];
    for (uint8_t i = 1; i < 16u; i++) c[16u + i] = pal_q->ground[i];
    uint16_t sky = c[15], line = c[3];
    pal_sky[1] = hw(between(setting_bg_shades ? c[6] : pal_q->bg[0], sky, mix_map << 2));
    pal_sky[2] = hw(between(setting_bg_shades ? c[7] : pal_q->bg[14], sky, mix_map << 2));
    pal_sky[0] = hw(sky);
    c[5] = accent(look_col[0], sky);
    c[11] = accent(look_col[1], sky);
    static const uint8_t step[5] = { 13, 11, 8, 6, 3 };
    for (uint8_t i = 0; i < 5u; i++) m[1u + i] = between(sky, 0, step[i]);
    m[7] = between(sky, line, 11); m[8] = between(sky, line, 8);
    m[11] = between(c[5], 0, 12); m[12] = between(c[5], 0, 8);          // (shades.py MAP_PAL)
    m[14] = between(c[11], 0, 12);
    static uint16_t h[48];
    if (mix_map == 4u) for (uint8_t i = 1; i < 48u; i++) h[i] = hw(c[i]);
    else for (uint8_t i = 1; i < 48u; i++) h[i] = hw(between(c[i], sky, mix_map << 2));
    const uint8_t *q = ng_map_pal;
    uint16_t *d = map_pal;
    for (uint16_t n = MAP_PALS * 16u; n; n--) *d++ = h[*q++];
    pal_on |= 1u;
}
static void look_take(void);
static uint16_t own_col[(1u + OBJ_PALS) * 16u];         // what no level changes: the player's, the objects'
static void own_colours(void) {
    uint16_t two = look_col[0], one = look_col[1], *c = own_col;
    for (uint8_t i = 1; i < 16u; i++) c[i] = ng_own_pal[i];
    c[1] = one; c[2] = two;
    c[6] = between(two, 0, 12); c[7] = between(two, 0, 8); c[8] = between(one, 0, 12);          // (shades.py OWN)
    c[9] = between(two, 0x7FFF, 8);
    for (uint16_t i = 0; i < OBJ_PALS * 16u; i++) c[16u + i] = ng_obj_pal[i];
    PALETTES[0] = 0x8000;
}
static void spr_colours(void) {
    uint16_t sky = src_pal[15];
    for (uint8_t i = 0; i < (1u + OBJ_PALS) * 16u; i++) spr_pal[i] = hw(mix_spr == 4u ? own_col[i] : between(own_col[i], sky, mix_spr << 2));
    pal_on |= 2u;
}

static void look_take(void) {            // the icon's colours for this attempt (one may be a random one)
    look_new();
    look_col[0] = icon_color(look_1); look_col[1] = icon_color(look_2);
    own_colours();
    spr_colours();
}

// ---- the sprites: tiles and x at once into the lot not shown, y and height in the vertical blank
void put(int16_t x, int16_t y, uint32_t word) {
    if (x <= -16 || x >= SCREEN_W || y <= -16 - TOP_Y || y >= SCREEN_H - TOP_Y || spr_n >= SPR_MAX || x < open_l || x >= open_r) return;
    uint16_t s = SPR_OBJ + (lot ? SPR_MAX : 0) + (SPR_MAX - 1u) - spr_n;
    VRAM_ADDR = s << 6;
    VRAM_DATA = word >> 16;
    VRAM_DATA = (uint16_t)word ^ view_rev;
    VRAM_ADDR = SCB4 + s;
    VRAM_DATA = (uint16_t)(view_rev ? SCREEN_W - 16 - x : x) << 7;
    v_y[lot][SPR_MAX - 1u - spr_n] = Y_WORD(y + TOP_Y, 1);
    spr_n++;
}
void put_strips(const uint16_t *q, int16_t x, int16_t y) {
    for (uint16_t n = *q++; n; n--) {
        int16_t dx = (int8_t)(*q >> 8), dy = (int8_t)*q;
        uint16_t h = q[1];
        q += 2;
        int16_t sx = x + dx, sy = y + dy;
        if (sx <= -16 || sx >= SCREEN_W || spr_n >= SPR_MAX || sx < open_l || sx >= open_r || sy >= SCREEN_H - TOP_Y || sy + (int16_t)(h << 4) <= -TOP_Y) { q += h << 1; continue; }
        uint16_t s = SPR_OBJ + (lot ? SPR_MAX : 0) + (SPR_MAX - 1u) - spr_n;
        VRAM_ADDR = SCB4 + s;
        VRAM_DATA = (uint16_t)(view_rev ? SCREEN_W - 16 - sx : sx) << 7;
        v_y[lot][SPR_MAX - 1u - spr_n] = Y_WORD(sy + TOP_Y, h);
        spr_n++;
        VRAM_ADDR = s << 6;
        for (; h; h--) { VRAM_DATA = *q++; VRAM_DATA = *q++ ^ view_rev; }
    }
}

// ---- the map: column c in sprite c % 22, row r in its place r % 32
static uint8_t mod22(uint16_t c) { return c % COLUMNS; }
#define MAP_AT(c, r) ((uint16_t)(SPR_MAP + mod22(c)) << 6 | ((r) & 31u) << 1)
#define SPIN_BIT 4u                     // in a cell's second word: three pictures
static uint32_t cell_word(uint16_t c, uint16_t r) {
    if (c >= L->w || r < L->top) return 0;
    if (r > MAP_ROWS + 5u) r = MAP_ROWS + 5u;
    uint32_t w = ng_cells[L->vcol[c][r - L->top]];
    if (w & SPIN_BIT) w = (w ^ SPIN_BIT) + ((uint32_t)spin_f << 16);
    return w;
}
static void cell_queue(uint16_t c, uint16_t r, uint32_t w) {
    if (w & SPIN_BIT) w = (w ^ SPIN_BIT) + ((uint32_t)spin_f << 16);
    uint16_t at = MAP_AT(c, r);
    vram_put(at, w >> 16);
    vram_put(at + 1u, (uint16_t)w ^ view_rev);
}
static void column_put(uint16_t c) {
    if (c >= col_first + COLUMNS) col_first = c - COLUMNS + 1u;
    uint16_t at = (uint16_t)(SPR_MAP + mod22(c)) << 6, r = band, rev = view_rev;
    VRAM_ADDR = at | (r & 31u) << 1;
    const uint16_t *q = (c < L->w) ? L->vcol[c] + (band - L->top) : 0;
    for (uint8_t i = ROWS_KEPT; i; i--, r++) {
        if (!(r & 31u)) VRAM_ADDR = at;
        uint32_t w = 0;
        if (q && r < MAP_ROWS + 6u) {
            if (r >= L->top) w = ng_cells[*q];
            q++;
        }
        if (w & SPIN_BIT) w = (w ^ SPIN_BIT) + ((uint32_t)spin_f << 16);
        VRAM_DATA = w >> 16;
        VRAM_DATA = (uint16_t)w ^ rev;
    }
}
static void sky_put(uint16_t c) {       // the background's pattern: 16 tiles square, twice below each other
    const uint16_t *q = (const uint16_t *)ng_sky[view_rev][view_rev ? 15u - (c & 15u) : c & 15u];
    VRAM_ADDR = (uint16_t)(SPR_SKY + mod22(c)) << 6;
    for (uint8_t k = 2; k; k--) {
        const uint16_t *p = q;
        for (uint8_t i = 16; i; i--) { VRAM_DATA = *p++; VRAM_DATA = *p++; }
    }
}
static uint8_t band_for(uint16_t y) {   // the first row for a camera at y: a row or two above the picture
    int16_t t = ((int16_t)y - TOP_Y) >> 4;
    return (t < 2) ? 0 : t - 1;
}

// ---- cells with a second look (bg_stream.c): fading objects, by their place on the screen, and bricks, gone when broken
#define BROKEN_MAX 8u
static uint16_t broken_c[BROKEN_MAX];
static uint8_t broken_r[BROKEN_MAX];
uint8_t broken_n;
static uint8_t broken_i;
static uint16_t swap_a, swap_b;         // swap_a .. swap_b - 1: the fading ones faded now
static void swap_put(const Swap *s, uint8_t look) {
    if ((uint8_t)(s->r - band) < ROWS_KEPT && s->c >= col_first && s->c < col_next) cell_queue(s->c, s->r, s->look[look]);
}
static void swap_brick(uint8_t i) {
    for (const Swap *s = L->swaps; s->c <= broken_c[i]; s++)
        if (s->c == broken_c[i] && s->r == broken_r[i]) { swap_put(s, 1); return; }
}
void brick_break(uint16_t col, uint8_t row) {
    broken_c[broken_i] = col;
    broken_r[broken_i] = row;
    swap_brick(broken_i);
    broken_i = (broken_i + 1u) & (BROKEN_MAX - 1u);
    if (broken_n < BROKEN_MAX) broken_n++;
    col_loaded = 0xFFFF;
}
static void swaps_update(void) {        // (as far from the player as on the GBC, there and mirrored)
    uint16_t at = cam_px, in = at + (view_rev ? 70u : 96u), out = at + 11u - (view_rev ? 26u : 0);
    for (; swap_b < L->n_swap && (L->swaps[swap_b].c << 4) < in; swap_b++) if (!L->swaps[swap_b].kind) swap_put(L->swaps + swap_b, 1);
    for (; swap_a < swap_b && (L->swaps[swap_a].c << 4) < out; swap_a++) if (!L->swaps[swap_a].kind) swap_put(L->swaps + swap_a, 0);
}
static void swaps_again(void) {
    for (uint16_t i = swap_a; i < swap_b; i++) if (!L->swaps[i].kind) swap_put(L->swaps + i, 1);
    for (uint8_t i = 0; i < broken_n; i++) swap_brick(i);
}
static void row_put(uint8_t r) {
    for (uint16_t c = col_first; c < col_next; c++) {
        uint32_t w = cell_word(c, r);
        uint16_t at = MAP_AT(c, r);
        vram_put(at, w >> 16);
        vram_put(at + 1u, (uint16_t)w ^ view_rev);
    }
    if (L->n_swap) swaps_again();
}

// the turning ones: a sixth of them a frame, all of them a picture on every 6 frames, like the GBC
static void spins_update(void) {
    const Spin *s = L->spins;
    while (s[spin_b].c < col_next) spin_b++;
    while (s[spin_a].c < col_first) spin_a++;
    for (uint16_t i = spin_a + spin_t; i < spin_b; i += 6u)
        if ((uint8_t)(s[i].r - band) < ROWS_KEPT) vram_put(MAP_AT(s[i].c, s[i].r), (uint16_t)(s[i].word >> 16) + spin_f);
    if (++spin_t >= 6u) {
        spin_t = 0;
        if (++spin_f >= 3u) spin_f = 0;
    }
}

static void map_columns_load(uint16_t c) {
    uint8_t r = player.y_base >> 4;     // (never above the level's first row)
    for (uint8_t k = 0; k < 2; k++) {
        const uint8_t *q = L->mcol[c + k] + (r - L->top);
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
static const Obj *draw_objects(const Obj *o) {
    uint16_t left = (view > 48) ? view - 48 : 0, right = view + SCREEN_W + 24;
    while (o->x < left) o++;
    const Obj *first = o;
    for (; o->x < right; o++) {
        int16_t y = o->y - cam_py - end_sy;
        if (y < -48 - TOP_Y || y > SCREEN_H - TOP_Y + 24) continue;
        put_strips(o->states[st_now[o->kind]], (int16_t)(o->x - view) - end_sx, y);
    }
    return first;
}

// coins (sp_draw.c): one the player touches flies up for 40 frames
uint8_t coins_taken;
static uint8_t cf_t[COINS];
static uint16_t cf_x[COINS], cf_y[COINS], cf_v[COINS];
static const uint16_t *const *cf_def[COINS];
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
        if (y > 184) y -= 256;
        put_strips(cf_def[k][coin_f], x, y);
    }
}

// the objects the player touches (sp_draw.c process_sprite_logic; colour triggers are in the colour track)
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
    while (lo_i < L->n_logic && L->logic[lo_i].x < back) lo_i++;
    const LObj *k = L->logic + lo_i;
    for (uint16_t i = lo_i; k->x < px + 18u; k++, i++) {
        if (act[i]) continue;
        uint16_t x = k->x, y = k->y;
        uint8_t o = k->o;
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
static uint8_t turn_was;                // upside down, + 2 mirrored
static uint8_t cube_id(uint8_t step) { return (view_rev && step) ? 48u - step : step; }
static void player_draw(void) {
    int16_t x = player_sx, y = (int16_t)PLAYER_WORLD_Y() + player_draw_dy - (int16_t)cam_py;
    uint8_t id, g = player.gravity_flipped;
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
    // (the cube is never mirrored: the mirrored view turns it the other way)
    uint32_t w = ng_player[id | (uint16_t)g << 8];
    // the icon's own pictures: 48 of the cube, 24 of the mini cube
    if (id < 48u) w = ng_icons[look_icon][id] ^ (g ? 2u : 0);
    else if ((uint8_t)(id - PL_MINI_CUBE) < 24u) w = ng_icons[look_icon][id - PL_MINI_CUBE + 48u] ^ (g ? 2u : 0);
    if (view_rev && player.mode == MODE_CUBE) w ^= 1u;
    // (in the pull it is gone once it is inside the end wall)
    if (end_st && x >= (int16_t)(WALL_AT(L->end_x) - view)) return;
    put(x, y, w);
}

// ---- mirror portals (the GBC's src/fade.c): the level closes like a curtain from both edges to the middle, in 14 frames; then
// the mirrored picture, made unseen in the other set of columns, comes out of the sky's colour in 8
#define CU_FRAMES 14
#define LOAD_N 6u                       // columns a frame in between
static void columns_new(void) {         // everything on the screen anew, in the set not shown until now: columns_some writes them
    back ^= 1u;
    col_first = col_next = (view > 2) ? (view - 2) >> 4 : 0;
    int16_t d = setting_parallax_enabled ? (int16_t)sky_drift : view;
    sky_next = (d > 2) ? (d - 2) >> 4 : 0;
}
static uint8_t columns_some(uint8_t n) { // 1: all there
    uint16_t c = ((view > 2) ? (view - 2) >> 4 : 0) + COLUMNS;
    for (uint8_t i = n; i && col_next < c; i--) column_put(col_next++);
    int16_t d = setting_parallax_enabled ? (int16_t)sky_drift : view;
    uint16_t s = ((d > 2) ? (d - 2) >> 4 : 0) + COLUMNS;
    for (; n && sky_next < s; n--) sky_put(sky_next++);
    return col_next >= c && sky_next >= s;
}
static void curtain(int16_t gone) {     // so many pixels of each side
    open_l = gone ? gone - 8 : -16;
    open_r = gone ? SCREEN_W - 8 - gone : SCREEN_W;
}
static void fx_stop(void) {
    if (fx >= FX_LOAD) { mix_map = mix_spr = 4; pal_take(); spr_colours(); }
    fx = FX_IDLE;
    curtain(0);
}
static void fx_frame(void) {            // once a frame, after view_set
    if (fx == FX_IDLE) {
        if (player.reversed == view_rev) return;
        fx = FX_CLOSE;
        fx_k = 0;
        hud_trail_reset();
    }
    if (fx == FX_CLOSE) {
        if (player.reversed == view_rev) { fx_stop(); return; }         // back through a portal meanwhile
        if (fx_k < CU_FRAMES) { fx_k++; curtain((int16_t)(fx_k * (SCREEN_W / 2)) / CU_FRAMES); return; }
        view_rev ^= 1u;                 // closed: turn round, every colour is the sky's meanwhile
        columns_new();
        mix_map = mix_spr = 0;
        pal_take(); spr_colours();
        fx = FX_LOAD;
        fx_k = 0;
        return;
    }
    if (fx == FX_LOAD) {
        if (!columns_some(LOAD_N)) return;
        if (L->n_swap) swaps_again();
        fx = FX_OPEN;
        curtain(0);
        return;
    }
    if (fx_k & 1u) { mix_spr = (fx_k >> 1) + 1u; spr_colours(); }
    else { mix_map = (fx_k >> 1) + 1u; pal_take(); }
    if (++fx_k == 8u) fx = FX_IDLE;
}

static void view_set(void) {
    int16_t stop = VIEW_END(L->end_x);
    view = (cam_px > PLAYER_X) ? cam_px - PLAYER_X : 0;
    if (view > stop) view = stop;       // the end wall: the picture stands, the player goes on
    player_sx = cam_px - view;
}
static void scroll_set(void) {
    int16_t top = (int16_t)cam_py - TOP_Y;
    v_map_y = Y_WORD(-top - end_sy, 33);
    v_sky_y = !setting_show_bg_enabled ? 0 : Y_WORD((setting_parallax_enabled ? -(34 + (int16_t)(cam_py >> 5)) : -top) - end_sy, 33);  // (as in Geometry Dash Advance)
    uint16_t c = col_next - COLUMNS;
    for (uint8_t i = 0; i < COLUMNS; i++, c++) {
        int16_t x = (int16_t)(c << 4) - view - end_sx;
        if (fx && (x < open_l || x >= open_r)) x = SCREEN_W + 16;       // (away)
        v_map_x[mod22(c)] = (uint16_t)(view_rev ? SCREEN_W - 16 - x : x) << 7;
    }
    int16_t from = setting_parallax_enabled ? (int16_t)sky_drift : view;
    c = sky_next - COLUMNS;
    for (uint8_t i = 0; i < COLUMNS; i++, c++) {
        int16_t x = (int16_t)(c << 4) - from - end_sx;
        v_sky_x[mod22(c)] = (uint16_t)(view_rev ? SCREEN_W - 16 - x : x) << 7;
    }
}

// The sprites and the scroll values are ready: shown from the next frame on. Returns in that frame's blank
static uint16_t seen;                   // vbl_n when the last one was shown
void frame_show(void) {
    // the lot fills from its end: the front ones are the last. What it does not use has no height
    uint16_t keep = SPR_MAX - spr_n;
    for (uint16_t i = 0; i < keep; i++) v_y[lot][i] = 0;
    v_n[0] = v_n[1] = SPR_MAX;
    pal_ready = pal_on;
    pal_on = 0;
    uint16_t late = vbl_n - seen;       // blanks since the last one shown: 0 if in time
    go = 1;
    while (go) ;
    drops += late;
    seen = vbl_n;
    lot ^= 1u;
    spr_n = 0;
}

uint8_t joy_read(void) {
    uint8_t p = ~JOY_1, j = 0;
    if (p & 0x01u) j |= J_UP;
    if (p & 0x02u) j |= J_DOWN;
    if (p & 0x04u) j |= J_LEFT;
    if (p & 0x08u) j |= J_RIGHT;
    if (p & 0x10u) j |= J_A;
    if (p & 0x20u) j |= J_B;
    if (p & 0xC0u) j |= J_SELECT;
    if (!(JOY_START & 1u)) j |= J_START;
    return j;
}
static uint8_t jump_off;                 // the button that closed the pause menu does not jump
uint8_t level_joypad(void) {            // A, up and, without checkpoints to set, B jump
    uint8_t j = joy_read();
    if ((j & J_UP) || (!practice && (j & J_B))) j |= J_A;
    if (jump_off) { if (j & J_A) j &= (uint8_t)~J_A; else jump_off = 0; }
    return j;
}

static void music_start(void) {
    beat_p = L->beats;
    beat_f = 0;
    beat_c = 0;
    if (!L->song || !setting_music_enabled) return;
    mus_frame = 0;
    mus_on = 1;
    snd(SND_SONG + L->song - 1u);
}
void music_stop(void) {
    mus_on = 0;
}

void song_play(uint8_t song) { mus_frame = 0; mus_on = 1; snd(SND_SONG + song - 1u); }
void sfx(uint8_t cmd) {
    static const uint8_t len[3] = { SFX_FRAMES };
    if (!setting_sfx_enabled) return;
    snd(cmd);
    sfx_on = len[(cmd == SND_QUIT) ? 1 : (cmd == SND_COMPLETE) ? 2 : 0];
}
void frame_seen(void) { seen = vbl_n; }
void show_bare(void) { spr_n = 0; frame_show(); drops = 0; }
// The end's box: the first 16 sprites of both lots at half size
void half_slots(uint8_t on) {
    show_bare(); show_bare();
    VRAM_STEP = 1;
    for (uint8_t k = 0; k < 2u; k++) {
        VRAM_ADDR = SCB2 + SPR_OBJ + (k + 1u) * SPR_MAX - 16u;
        for (uint8_t i = 0; i < 16u; i++) VRAM_DATA = on ? 0x077Fu : 0x0FFFu;
    }
}
void put_half(int16_t x, int16_t y, const uint32_t *w, uint8_t n) {
    uint16_t s = SPR_OBJ + (lot ? SPR_MAX : 0) + (SPR_MAX - 1u) - spr_n;
    VRAM_ADDR = SCB4 + s;
    VRAM_DATA = (uint16_t)x << 7;
    v_y[lot][SPR_MAX - 1u - spr_n] = Y_WORD(y + TOP_Y, (n + 1u) >> 1);
    spr_n++;
    VRAM_ADDR = s << 6;
    for (; n; n--, w++) { VRAM_DATA = *w >> 16; VRAM_DATA = (uint16_t)*w; }
}

// ---- checkpoints
void cp_state(Check *c) {
    c->p = player;
    c->cam_px = cam_px; c->cam_py = cam_py; c->portal_y = cam_portal_y; c->acc = scroll_acc; c->drift = sky_drift;
    c->tilt = ship_tilt; c->ufo = ufo_tilt;
}
static void cp_take(void) {             // the player, the camera and where the level's colours are there
    const Check *c = &checks[cp_n - 1u];
    player = c->p;
    player.dead = 0;
    player.last_joy = 0;
    cam_px = pal_x = cp_last = c->cam_px; cam_py = c->cam_py; cam_portal_y = c->portal_y; scroll_acc = c->acc; sky_drift = c->drift;
    ship_tilt = c->tilt; ufo_tilt = c->ufo;
    view_rev = player.reversed;
    while (pal_x >= pal_q[1].x) pal_q++;
}

static void level_start(uint8_t n) {
    uint8_t cp = practice && cp_n, keep = practice && mus_on, coins = cp ? coins_taken : 0;
    L = ng_levels + n;
    for (uint16_t i = 0; i < 256u; i++) { scratch_buf[i] = L->coltab[i]; act[i] = 0; }
    view_rev = 0;
    fx_stop();
    level_top_px = (uint16_t)L->top << 4;
    cam_px = pal_x = sky_drift = 0; scroll_acc = 0;
    cam_py = MAP_Y0 + 128u;
    cam_py_max = 1024u - 128u;
    max_scroll_px = L->end_x;
    level_max_fall_7 = L->flags;
    saw_on = L->saws;
    cube_mirror = turn_was = 0; ship_tilt = SHIP_FRAME_LEVEL; ufo_tilt = UFO_FRAME_LEVEL;
    cam_portal_y = 0;
    player_init(&player, 0, 240);
    player.orb_buffered = 0;
    player.y_base = Y_BASE_MAX;
    player_draw_dy_snap();
    col_loaded = 0xFFFF;
    lo_i = 0;
    broken_n = broken_i = 0; swap_a = swap_b = 0;
    spin_f = spin_t = 0; spin_a = spin_b = 0;
    vis_a = L->obj;
    vis_b = L->deco;
    coins_taken = coins;
    for (uint8_t i = 0; i < COINS; i++) cf_t[i] = 0;
    for (const Obj *o = L->obj; o->x != 0x7000u; o++) if (o->kind >= 3u) cf_def[o->kind - 3u] = o->states;
    rod_pulse = rod_fake = deco_big = 0;
    obj_tick = obj_f = coin_tick = coin_f = 0;
    end_reset();
    pal_q = L->pal;
    if (cp) {
        cp_take();
        player_draw_dy_snap();
        turn_was = player.gravity_flipped | view_rev << 1;
    }
    band = band_for(cam_py);
    look_take();
    pal_take();
    view_set();
    vq_n = 0;
    VRAM_STEP = 1;
    columns_new();                      // (unseen: the last picture stays until this one is ready)
    columns_some(COLUMNS);
    hud_start();
    spr_n = 0;
    if (!keep) {
        if (practice) { beat_f = 0xFFFFu; beat_c = 0; if (setting_music_enabled) song_play(SONG_PRACTICE); }
        else music_start();
    }
    seen = vbl_n;
}

// the player died: the music stops, a crash, the effect for 38 frames (death_effect.c)
static uint8_t prev_down(uint8_t j) { static uint8_t was; uint8_t d = j & (uint8_t)~was; was = j; return d; }
static void death_show(void) {
    uint8_t away = 0;
    if (!test_mode) run_save();
    if (!(practice && mus_on)) music_stop();
    prev_down(0xFF);
    if (setting_sfx_enabled) snd(SND_CRASH);
    uint8_t n = !setting_effects_enabled ? 8u : new_best ? NEW_BEST_FRAMES : 38u;
    for (uint8_t f = 0; f < n; f++) {
        uint8_t down = prev_down(joy_read());
        if (practice && (down & (J_DOWN | J_SELECT))) away++;       // a checkpoint less
        if (f >= 38u && (down & (J_A | J_START))) break;            // a new best stays a bit longer
        if (setting_effects_enabled) {
            end_sx = end_sy = 0;
            if (f < 6u) { end_sx = death_shake[f][0]; end_sy = death_shake[f][1]; }
            scroll_set();
            VRAM_STEP = 1;
            if (new_best) new_best_frame(f);
            death_sprites(f);
        }
        frame_show();
    }
    end_sx = end_sy = 0;
    new_best = 0;
    while (away--) cp_remove();
}

volatile uint16_t frame_mark;           // written before each player_update (the tests read the player's state then)

void play(uint8_t n) {
    attempt_count = 0;
    level_no = n;
    over_start();
    practice = cp_n = 0;
    level_start(n);
    drops = 0;
    uint8_t prev = 0xFF;
    for (;;) {
        VRAM_STEP = 1;
        uint8_t joy = level_joypad(), down = joy & (uint8_t)~prev;
        prev = joy;
        if ((down & J_START) && !end_st && fx == FX_IDLE) {
            uint8_t p = pause_run();
            if (p == PAUSE_MENU) {
                stats_save();
                mus_on = 0;
                sfx(SND_QUIT);
                colours_save();
                level_fade(0);
                while (sfx_on) ;
                return;
            }
            if (p) level_start(n);
            prev = 0xFF;
            jump_off = 1;
            continue;
        }
        if (practice && !end_st) cp_frame(down);
        if (!end_st) {
            uint16_t s = scroll_acc + SCROLL_SPEED_FP;
            cam_px += s >> 8;
            scroll_acc = (uint8_t)s;
            if (cam_px > PLAYER_X && view < VIEW_END(L->end_x)) sky_drift++;
            if (cam_px >= max_scroll_px) { cam_px = max_scroll_px; view_set(); end_start(); }
            pal_x = cam_px;
        }
        if (end_st) {
            pal_x += SCROLL_SPEED_FP >> 8;
            if (!end_step()) {
                drops_last = drops;
                if (test_mode) { music_stop(); return; }
                if (!level_complete()) return;
                attempt_count = 0;
                cp_n = 0;
                over_start();
                level_start(n);
                continue;
            }
        }
        player.world_x = cam_px;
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
            uint16_t cc = cam_px >> 4;
            if (cc != col_loaded) { map_columns_load(cc); col_loaded = cc; }
            frame_mark = cam_px;
            uint8_t died = player_update(&player, joy, collision_columns, 16);
            if (debug_mode) died = player.dead = 0;     // (the tests)
            if (died) {
                fx_stop();
                death_show();
                level_start(n);
                continue;
            }
            update_camera_y();
        }
        int16_t shown = view;           // (a column's sprite is free when the picture on the screen now has left it behind)
        view_set();
        fx_frame();
        {
            uint8_t b = band_for(cam_py);
            while (band > b) row_put(--band);
            while (band < b) { band++; row_put(band + ROWS_KEPT - 1u); }
            // (2 pixels more at the left, for the shakes)
            while (fx != FX_LOAD && (int16_t)col_next < ((shown - 2) >> 4) + (int16_t)COLUMNS) column_put(col_next++);
            int16_t drift = setting_parallax_enabled ? (int16_t)sky_drift - 1 : shown;
            while (fx != FX_LOAD && (int16_t)sky_next < ((drift - 2) >> 4) + (int16_t)COLUMNS) sky_put(sky_next++);
        }
        if (L->n_swap) swaps_update();
        spins_update();
        uint8_t pal = 0;
        while (pal_x >= pal_q[1].x) { pal_q++; pal = 1; }
        if (pal) pal_take();
        scroll_set();

        // sprites
        rod_pulse_update();
        st_now[1] = deco_set >> 1;
        if (++obj_tick >= 5u) { obj_tick = 0; obj_f = (obj_f + 1u) & 3u; }
        st_now[2] = obj_f;
        if (++coin_tick >= 5u) { coin_tick = 0; if (++coin_f >= 6u) coin_f = 0; }
        for (uint8_t k = 0; k < COINS; k++) st_now[3u + k] = (coins_taken & (1u << k)) ? 6u : coin_f;
        {
            int16_t l = open_l, r = open_r;     // (the curtain never covers the percentage)
            curtain(0);
            hud_percent();
            open_l = l; open_r = r;
        }
        if (end_st < 2u) player_draw();
        hud_attempt();
        if (practice) cp_draw();
        coins_fly();
        vis_a = draw_objects(vis_a);
        vis_b = draw_objects(vis_b);
        if (max_scroll_px - cam_px <= END_AHEAD) end_particles();
        if (setting_trail && !fx) hud_trail();
        frame_show();
    }
}

volatile uint8_t test_mode;
int main(void) {
    VRAM_STEP = 1;
    VRAM_ADDR = SCB2;                   // full size
    for (uint16_t i = 0; i < 512u; i++) VRAM_DATA = 0x0FFF;
    VRAM_ADDR = SCB3;
    for (uint16_t i = 0; i < 512u; i++) VRAM_DATA = 0;
    VRAM_ADDR = FIXMAP;
    for (uint16_t i = 0; i < 1280u; i++) VRAM_DATA = 0;
    snd(3);                             // (nullsound: start again)
    for (uint8_t i = 0; i < 30u; i++) wait_vbl();       // (the sound processor starts again)
    level_no = 0;
    while (test_mode) {                 // (tools/play_ng.py: levels only, one after the other)
        play(level_no);
        level_no = (level_no + 1u >= LEVELS) ? 0 : level_no + 1u;
    }
    menus_run();
}

// (int has 16 bits here, 32 in the C library's)
void *memset(void *d, int v, size_t n) { uint8_t *p = d; while (n--) *p++ = v; return d; }
void *memcpy(void *restrict d, const void *restrict s, size_t n) { uint8_t *p = d; const uint8_t *q = s; while (n--) *p++ = *q++; return d; }
