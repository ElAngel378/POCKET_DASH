// Over a level: the pause menu and practice mode (the GBC's gameplay.c), NEW BEST (new_best.c), LEVEL COMPLETE
// (state_level_complete.c), after the WonderSwan version's (ws/src/over.c, finish.c). x and y are the Game Boy's screen's
#include "game.h"
#include "settings.h"
#include "save_manager.h"
#include "stats.h"
#include "songs.h"
#include "over.h"
#include "cube_icon_frames.h"
#define EDGE 80
#define FIX(n) ng_fixed[n]
#define PAL_OVER 8u
extern const uint16_t ov_paused[], ov_cursor[], ov_menu[], ov_play[], ov_restart[], ov_practice[], ov_pal[6 * 16];
extern const uint16_t *const ov_level[10], *const ov_pract[10];
extern const uint32_t ov_nb[6], ov_disc[8], ov_star[2], ov_cells[], ov_check[1];
extern const uint8_t level_save_slot[];
extern volatile uint16_t level_no;
extern uint16_t stat_jumps;

void over_start(void) { for (uint16_t i = 0; i < 6u * 16u; i++) PALETTES[PAL_OVER * 16u + i] = ov_pal[i]; }

// ---- colours: palettes 1 .. 7 and what is behind everything
#define N_KEEP ((PAL_MAP + MAP_PALS) * 16u)
static uint16_t kept[N_KEEP + 1u], shown_[N_KEEP + 1u];
void colours_save(void) {
    for (uint16_t i = 0; i < N_KEEP; i++) kept[i] = PALETTES[i];
    kept[N_KEEP] = BACKDROP;
}
void colours_show(uint8_t s) {
    for (uint16_t i = 0; i <= N_KEEP; i++) {
        uint16_t c = kept[i];
        if (s < 4u && (c & 0x7FFFu)) {
            uint16_t r = ((c >> 7 & 30u) | (c >> 14 & 1u)) * s >> 2, g = ((c >> 3 & 30u) | (c >> 13 & 1u)) * s >> 2, b = ((c << 1 & 30u) | (c >> 12 & 1u)) * s >> 2;
            c = (r >> 1) << 8 | (g >> 1) << 4 | b >> 1 | (r & 1u) << 14 | (g & 1u) << 13 | (b & 1u) << 12;
        }
        shown_[i] = c;
    }
    wait_vbl();
    for (uint16_t i = 16; i < N_KEEP; i++) PALETTES[i] = shown_[i];
    BACKDROP = shown_[N_KEEP];
}
void level_fade(uint8_t in) {           // the colours at `kept`
    for (uint8_t i = 1; i <= 4u; i++) { colours_show(in ? i : 4u - i); wait_vbl(); }
    frame_seen();
}
static void show(void) { frame_show(); drops = 0; }     // (only the level's frames count)

// ---- the pause menu
enum { P_MENU, P_PLAY, P_RESTART, P_PRACTICE };
static void menu_draw(uint8_t sel) {
    static const uint8_t cx[4] = { 32, 76, 120, 76 }, cy[4] = { 86, 85, 86, 124 };
    put_strips(ov_cursor, EDGE + cx[sel], cy[sel]);
    put_strips(ov_menu, EDGE + 24, (sel == P_MENU) ? 52 : 54);
    put_strips(ov_play, EDGE + 64, (sel == P_PLAY) ? 52 : 54);
    put_strips(ov_restart, EDGE + 112, (sel == P_RESTART) ? 52 : 54);
    put_strips(ov_practice, EDGE + 68, (sel == P_PRACTICE) ? 96 : 98);
    put_strips(ov_paused, EDGE + 56, 32);
}
uint8_t pause_run(void) {
    uint8_t sel = P_PLAY, prev = 0xFF, out = 0, go_ = practice ? SND_GO_12 : SND_GO, rev = view_rev;
    if (mus_on) { mus_hold = 1; snd(SND_HOLD); }
    show_bare();
    colours_save();
    colours_show(1);
    view_rev = 0;                       // (the menu is never mirrored)
    for (;;) {
        VRAM_STEP = 1;
        menu_draw(sel);
        show();
        uint8_t joy = joy_read(), down = joy & (uint8_t)~prev;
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
                    if (setting_music_enabled) { song_play(SONG_PRACTICE); go_ = 0; }
                }
            }
            break;
        }
    }
    show_bare();
    view_rev = rev;
    colours_show(4);
    if (mus_hold) {
        mus_hold = 0;
        if (out == PAUSE_MENU || (out && !practice)) mus_on = 0;
        else if (go_) snd(go_);
    }
    frame_seen();
    return out;
}

// ---- practice mode
#define CP_MAX 10u
#define CP_EVERY 140u
uint8_t practice, cp_n;
Check checks[CP_MAX];
uint16_t cp_last;
extern uint16_t scroll_acc_get(void);
extern void cp_state(Check *c);
static void cp_add(void) {
    if (cp_n == CP_MAX) {
        cp_n--;
        for (uint8_t i = 0; i < cp_n; i++) checks[i] = checks[i + 1u];
    }
    cp_state(&checks[cp_n++]);
    cp_last = cam_px;
}
void cp_remove(void) {
    cp_last = cam_px;
    if (cp_n > 1u) { cp_n--; return; }
    Check *c = checks;                  // the first one: back to the level's start
    for (uint16_t i = 0; i < sizeof(Check); i++) ((uint8_t *)c)[i] = 0;
    player_init(&c->p, 0, 240);
    c->p.y_base = Y_BASE_MAX;
    c->cam_py = MAP_Y0 + 128u;
    c->tilt = SHIP_FRAME_LEVEL; c->ufo = UFO_FRAME_LEVEL;
}
void cp_frame(uint8_t down) {           // a frame of it: the buttons, a checkpoint by itself every 140 px
    if (down & J_B) cp_add();
    if (down & (J_DOWN | J_SELECT)) cp_remove();
    if (setting_auto_checkpoints && cam_px > cp_last + CP_EVERY && (player.mode == MODE_SHIP || player.on_ground)) cp_add();
}
void cp_draw(void) {
    for (uint8_t i = 0; i < cp_n; i++) put(checks[i].cam_px - view, checks[i].p.y_base + checks[i].p.world_y.b.h - cam_py, ov_check[0]);
}

// ---- saving
uint8_t new_best;
void run_save(void) {
    uint8_t s = level_save_slot[level_no], best = saved_level_progress(s, 0);
    record_level_progress_from_cam(s, cam_px, max_scroll_px, practice);
    stats_flush(s);
    new_best = saved_level_progress(s, 0);
    if (new_best == best) new_best = 0;
}
void stats_save(void) { stats_flush(level_save_slot[level_no]); }

// ---- NEW BEST: the letters fall in, then the percentage
static int16_t nb_fall(int16_t y, uint8_t f) {
    static const int8_t drop[7] = { -16, -9, -4, 1, 2, 1, 0 };
    return (f < 7u) ? y + drop[f] : y;
}
static void nb_text(int16_t y, const uint8_t *g, uint8_t n) {
    static const uint8_t width[6] = { NB_WIDTH };
    uint8_t w = 0;
    for (uint8_t i = 0; i < n; i++) w += width[g[i]];
    int16_t x = EDGE + 80 - (w >> 1);
    for (; n; n--, g++) { put(x, y, ov_nb[*g]); x += width[*g]; }
}
void new_best_frame(uint8_t f) {
    static const uint8_t w1[3] = { 0, 1, 2 }, w2[4] = { 3, 1, 4, 5 };
    if (f < 6u) return;
    uint8_t rev = view_rev;
    view_rev = 0;
    int16_t y = nb_fall(22, f - 6u);
    nb_text(y, w1, 3);
    nb_text(y + 15, w2, 4);
    if (f >= 24u) {
        y = nb_fall(57, f - 24u);
        uint8_t v = new_best, n = 0, d[4];
        if (v >= 100u) d[n++] = 1;
        if (v >= 10u) d[n++] = v / 10u % 10u;
        d[n++] = v % 10u; d[n++] = FIX_PERCENT;
        int16_t x = EDGE + 80 - (n << 2);
        for (uint8_t i = 0; i < n; i++, x += 8) put(x, y, FIX(d[i]));
    }
    view_rev = rev;
}

// ---- LEVEL COMPLETE. Rising discs that burst, a splash of stars
typedef struct { uint8_t frame, size, step, cx, cy; } Disc;     // frame 0xFF: idle
typedef struct { uint8_t x, y, life; int8_t vx, vy; } Spark;
#define SPARKS 12u
static struct { Disc disc[2]; Spark spark[SPARKS]; uint8_t cur, next, rng; } fxs;
static uint8_t rnd(void) { return fxs.rng = fxs.rng * 5u + 17u + (uint8_t)vbl_n; }
static void fx_init(void) {
    for (uint16_t i = 0; i < sizeof(fxs); i++) ((uint8_t *)&fxs)[i] = 0;
    fxs.disc[0].frame = fxs.disc[1].frame = 0xFF;
    fxs.disc[0].cy = 68;
}
static void fx_splash(void) {
    for (uint8_t i = 0; i < SPARKS; i++) {
        Spark *s = &fxs.spark[i];
        uint8_t x = 24u + i * 10u + (rnd() & 7u), y = 36u + (rnd() & 31u);
        int8_t dx = x - 88u;
        s->x = x; s->y = y;
        s->vx = (dx > 12) ? 1 : (dx < -12) ? -1 : 0;
        s->vy = (dx > 52 || dx < -52) ? 0 : (y < 50u) ? -1 : 1;
        if (!s->vx && !s->vy) s->vy = -1;
        s->life = 26u + (rnd() & 7u);
    }
}
static void disc_draw(Disc *d) {
    if (d->frame == 0xFFu) return;
    int16_t x = EDGE - 16 + d->cx, y = d->cy - 16;
    if (d->size < 8u) {                 // a quarter, 16 x 16, four times
        uint32_t t = ov_disc[d->size];
        put(x, y, t); put(x + 15, y, t ^ 1u); put(x, y + 15, t ^ 2u); put(x + 15, y + 15, t ^ 3u);
    }
    death_burst(x + 16, y + 16, d->frame);
    if (++d->step == 3u) { d->step = 0; d->size++; }
    if (++d->frame >= 28u) d->frame = 0xFF;
}
static void fx_draw(void) {
    static const uint8_t star[4] = { 2, 1, 0, 1 };
    for (uint8_t i = 0; i < SPARKS; i++) {
        Spark *s = &fxs.spark[i];
        uint8_t l = s->life;
        if (!l) continue;
        s->life = --l;
        if (l >= 22u || (l >= 12u ? !(l & 1u) : !(l & 3u))) { s->x += s->vx; s->y += s->vy; }
        if (l > 6u || (l & 1u)) {
            uint8_t t = star[((uint8_t)(l + (i << 1)) >> 2) & 3u];
            put(EDGE - 8 + s->x, (int16_t)s->y - 16, (t == 2u) ? FIX(FIX_DEATH + 7) : ov_star[t]);
        }
    }
    Disc *n = &fxs.disc[fxs.cur];
    if (n->frame == 0xFFu || n->frame >= fxs.next) {
        uint8_t y = n->cy;
        if (y < 100u) { y += 31u + (rnd() & 15u); if (y > 131u) y = 131; }
        else { y -= 31u + (rnd() & 15u); if (y < 68u) y = 68; }
        fxs.cur ^= 1u;
        n = &fxs.disc[fxs.cur];
        n->cx = 24u + (rnd() & 127u);
        n->cy = y;
        n->frame = n->size = n->step = 0;
        fxs.next = 18u + (rnd() & 3u);
    }
    disc_draw(n);
    disc_draw(&fxs.disc[fxs.cur ^ 1u]);
}

static uint8_t skip, fx_go, prev_joy, text_n;           // text_n: how much of the text, from the middle
#define BOX_W 16u                       // the box: cells 2 .. 17 across, 8 .. 16 down
static uint32_t box[BOX_W][10];
static void frame(void) {
    VRAM_STEP = 1;
    for (uint8_t i = 0; i < BOX_W; i++) put_half(EDGE + 16 + (i << 3), 64, box[i], 10);
    hud_percent();
    const uint16_t *const *t = practice ? ov_pract : ov_level;
    for (uint8_t c = 0; c < 10u; c++) if (((c < 5u) ? 5u - c : c - 4u) << 1 <= text_n + 1u) put_strips(t[c], EDGE + 16 + (c << 4), 16);
    if (fx_go) fx_draw();
    show();
}
static void waits(uint8_t n) {          // frames; A: the rest without
    while (n--) {
        if (skip) return;
        frame();
        uint8_t j = joy_read();
        if (j & (uint8_t)~prev_joy & J_A) skip = 1;
        prev_joy = j;
    }
}
static uint8_t glyph(char c) {
    static const char set[] = LC_FONT;
    uint8_t i = 0;
    while (set[i] != c) i++;
    return N_BOX + i;
}
static void cell(uint8_t x, uint8_t y, uint8_t k) { box[x - 2u][y - 8u] = ov_cells[k]; }
static void text(uint8_t x, uint8_t y, const char *s) { for (; *s; s++, x++) cell(x, y, glyph(*s)); }
static void box_row(uint8_t y) {
    uint8_t l = 3, m = 0xFF, r = 4;     // left, middle, right
    if (y == 8u) { l = 1; m = 0; r = 2; }
    else if (y == 16u) { l = 8; m = 5; r = 9; }
    cell(2, y, l);
    for (uint8_t x = 3; x < 17u; x++) cell(x, y, (m == 0xFFu) ? N_BOX : (m == 5u && (x == 9u || x == 10u)) ? x - 3u : m);
    cell(17, y, r);
}
static void buttons_draw(uint8_t sel) {
    text(4, 15, sel ? " RETRY" : ">RETRY");
    text(11, 15, sel ? ">MENU" : " MENU");
}
uint8_t level_complete(void) {
    uint8_t s = level_save_slot[level_no];
    record_level_progress(s, 100, practice);
    if (!practice) record_level_coins(s, coins_taken);
    stats_flush(s);
    skip = fx_go = text_n = 0;
    prev_joy = joy_read();
    view_rev = 0;
    for (uint8_t i = 0; i < BOX_W; i++) for (uint8_t k = 0; k < 10u; k++) box[i][k] = 0;
    fx_init();
    half_slots(1);
    fx_go = 1;
    waits(4);
    for (uint8_t c = 0; c < 8u; c++) { text_n = c + 1u; waits(2); }     // both lines grow from the middle outwards
    text_n = 10;
    fx_splash();
    waits(120);
    skip = fx_go = 0;
    for (uint8_t y = 8; y <= 16u; y++) { box_row(y); waits(2); }
    text(4, 10, "ATTEMPTS");
    uint16_t v = attempt_count;
    uint8_t x = 15;
    do { cell(x--, 10, glyph('0' + v % 10u)); v /= 10u; } while (v);
    text(4, 12, "COINS");
    cell(13, 12, glyph('0' + (coins_taken & 1u) + (coins_taken >> 1 & 1u) + (coins_taken >> 2 & 1u)));
    text(14, 12, "/3");
    if (practice) text(4, 13, "PRACTICE RUN");
    uint8_t sel = 0;
    buttons_draw(0);
    while (joy_read() & (J_A | J_START | J_B)) frame();
    prev_joy = 0;
    for (;;) {
        frame();
        uint8_t j = joy_read(), down = j & (uint8_t)~prev_joy;
        prev_joy = j;
        if (down & (J_LEFT | J_RIGHT)) { sel ^= 1u; buttons_draw(sel); }
        if (down & J_B) sel = 1;
        if (down & (J_A | J_START | J_B)) break;
    }
    while (sfx_on) frame();             // (the jingle first)
    sfx(sel ? SND_QUIT : SND_PLAY);
    show_bare();
    colours_save();
    level_fade(0);
    while (sfx_on) ;
    half_slots(0);
    mus_on = 0;
    return !sel;
}
