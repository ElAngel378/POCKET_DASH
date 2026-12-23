/* The screens around the levels: the main menu, the level select. */
#include "game.h"
#include "vram.h"

#pragma code-name("MENU")
#pragma rodata-name("MENU")
#include "menu_tables.h"

#define PAL(n) ((u16)(n) << 12)
#define TILE0 (V_MTILES >> 4)
enum { P_SKY, P_GROUND2, P_BOX, P_ORN, P_BAR2 };        /* background palettes */
enum { SP_LOGO, SP_BUT, SP_WHITE, SP_COIN, SP_DIM, SP_FACE, SP_ICON };

#define LOAD(from, to) (v_bank = from##_BANK, v_from = from, v_to = to, v_len = from##_SIZE, vram_copy())

static u8 screen, i, k, hue_t, text_pal;
static const u16 *font;
/* RAM is short: these screens keep their variables in an array that only levels use (game_begin clears it) */
#define M(n) (activated[n])
static u16 w;
static const u16 *tp;

/* ---------------------------------------------------------------- drawing */

static void __fastcall__ block32(u8 n)          /* 32 x 32 at sx, sy; fx_pal, fx_flip */
{
    static u8 *o;
    if (satn >= 64) return;
    o = (u8 *)satp;
    w = sy + 64;
    o[0] = w; o[1] = w >> 8;
    w = sx + 32;
    o[2] = w; o[3] = w >> 8;
    w = (V_MSPRITES >> 5) + ((u16)n << 3);
    o[4] = w; o[5] = w >> 8;
    o[6] = fx_pal;
    o[7] = fx_flip | 0x11;
    satp += 8;
    ++satn;
}

#define VCE(n) (*(volatile u8 *)(0x0400 + (n)))
static void colour(u16 n, u16 c)
{
    VCE(2) = n; VCE(3) = n >> 8;
    VCE(4) = c; VCE(5) = c >> 8;
}

static void at(u8 x, u8 y)
{
    v_to = ((u16)y << 6) + x;
    bg_at();
}

static void small(u8 x, u8 y, const char *s)
{
    static u16 a;
    a = TILE0 | PAL(text_pal);
    at(x, y);
    for (; (k = *s) >= ' '; ++s) {               /* (up to a line's end) */
        k = k == ' ' ? 0 : k >= 'A' ? k - 'A' + 13 : k == '%' ? 1 : k == '/' ? 2 : k == ':' ? 39 : k == '-' ? 40 : k == '<' ? 41
            : k == '>' ? 42 : k - '0' + 3;
        bg_put(font[k] + a);
    }
}

static void fill(u8 y, u8 n, u16 v)
{
    for (; n; --n, ++y) {
        at(0, y);
        for (i = 0; i < 64; ++i) bg_put(v);
    }
}

static void screen_begin(void)
{
    screen_off();
    LOAD(R_MTILES, V_MTILES);
    LOAD(R_MSPRITES, V_MSPRITES);
    scx = scy = 0;
    split = 0;
    plain = 1;
    for (i = 0; i < 80; ++i) colours[i] = menu_sprite_colours[i];
    set_colours(1);
    hue_t = 0;
    font = t_small;
    text_pal = P_BOX;
}

static void frame(void)
{
    sfx_tick();
    wait_frame();
    ++seed;
}

/* ---------------------------------------------------------------- the main menu */

static u8 chosen, hue, anim;
static u16 back_x;

static void main_colours(void)
{
    tp = menu_hues + hue * 8;
    colours[0] = 0;
    colours[1] = tp[0];
    colours[2] = tp[1];
    colours[3] = colours[4] = tp[2];
    colours[17] = 511;
    for (i = 0; i < 5; ++i) colours[18 + i] = tp[3 + i];
    set_colours(0);
}

static void main_screen(void)
{
    static u8 y;
    screen_begin();
    for (y = 0; y < 22; ++y) {
        at(0, y);
        tp = t_sky + ((y % 6) << 3);
        for (i = 0; i < 64; ++i) bg_put(tp[i & 7] + (TILE0 | PAL(P_SKY)));
    }
    for (; y < 28; ++y) {
        at(0, y);
        tp = t_ground + ((y - 22) << 3);
        for (i = 0; i < 64; ++i) bg_put(tp[i & 7] + (TILE0 | PAL(P_GROUND2)));
    }
    main_colours();
    split = 64 + 22 * 8;
    screen_on();
}

static const u8 bounce[16] = { 0, 0, 1, 1, 2, 2, 3, 3, 3, 3, 2, 2, 1, 1, 0, 0 };
/* as large as on the Game Boy Color: 24 x 24, play 32 x 32, those in the ground 16 x 16 */
static const u8 button_x[5] = { 64, 112, 168, 96, 144 };
static const u8 button_y[5] = { 100, 96, 100, 192, 192 };
static const u8 button_half[5] = { 12, 16, 12, 8, 8 };
static const u8 button_pic[5] = { S_ICON, S_PLAY, S_EXTRA, S_NOTE, S_GEAR };

static void main_draw(void)
{
    fx_flip = 0;
    fx_pal = 0x80 | SP_WHITE;
    sx = button_x[chosen] + button_half[chosen] - 3;
    sy = button_y[chosen] - 13 + (bounce[(anim >> 1) & 15] >> 1);
    block32(S_MARK_SMALL);
    fx_pal = 0x80 | SP_LOGO;
    sx = 48; sy = 40;
    for (i = 0; i < 5; ++i, sx += 32) block32(S_LOGO + i);
    fx_pal = 0x80 | SP_BUT;
    for (i = 0; i < 5; ++i) {
        sx = button_x[i]; sy = button_y[i];
        block32(button_pic[i]);
    }
}

static u8 main_menu(void)                       /* -> 0 icons, 1 levels, 2 extra levels, 3 music test, 4 settings */
{
    main_screen();
    for (;;) {
        ++anim;
        ++back_x;
        scx = back_x >> 2;
        split_x = back_x;
        if (++hue_t >= 24) {
            hue_t = 0;
            if (++hue >= 48) hue = 0;
            main_colours();
        }
        main_draw();
        frame();
        k = chosen;
        if (pad & PAD_LEFT && k && k != 3) --k;
        if (pad & PAD_RIGHT && k != 2 && k != 4) ++k;
        if (pad & PAD_DOWN && k < 3) k = k ? 4 : 3;
        if (pad & PAD_UP && k > 2) k = 1;
        if (k != chosen) { chosen = k; sfx(SFX_MOVE); }
        if (pad & (PAD_I | PAD_RUN)) { sfx(SFX_OK); return chosen; }
    }
}

/* ---------------------------------------------------------------- the level select */

static u8 from, count, card;                    /* the list's levels; the one shown */

#define face_x M(0)
#define face_y M(1)

static void __fastcall__ digit(u8 n)            /* 0-9, 10: % */
{
    static u8 *o;
    o = (u8 *)satp;
    w = sy + 64;
    o[0] = w; o[1] = w >> 8;
    w = sx + 32;
    o[2] = w; o[3] = w >> 8;
    w = (V_MSPRITES >> 5) + (S_DIGITS << 3) + (n << 1);
    o[4] = w; o[5] = w >> 8;
    o[6] = 0x80 | SP_WHITE;
    o[7] = 0;
    satp += 8;
    ++satn;
    sx += 8;
}

static void __fastcall__ number(u8 v)           /* "7%" in the middle of a bar */
{
    sx = v >= 100 ? 112 : v >= 10 ? 116 : 120;
    if (v >= 100) digit(1);
    if (v >= 10) digit((u8)(v / 10) % 10u);
    digit(v % 10);
    digit(10);
}

static void bar(u8 y, u8 v, u8 pal)             /* 20 tiles wide */
{
    static u16 n, a;
    a = TILE0 | ((u16)pal << 12);
    n = v * 144u / 100;
    at(6, y);
    bg_put(t_bar[v ? 11 : 9] + a);
    for (i = 0; i < 18; ++i) {
        k = n >= 8 ? 8 : n;
        n -= k;
        bg_put(t_bar[k] + a);
    }
    bg_put(t_bar[v >= 100 ? 12 : 10] + a);
}

static void card_draw(void)
{
    static const char *s;
    static u8 n, y, c, x, lines;
    n = from + card;
    c = n % (sizeof(card_colours) / 2);
    colour(0, card_colours[c]);
    colour(P_BOX * 16 + 4, card_dark[c]);
    colour(P_BAR2 * 16 + 4, card_dark[c]);
    tp = card_ground;
    for (i = c; i; --i) tp += 5;
    for (i = 0; i < 5; ++i) colour(P_GROUND2 * 16 + 2 + i, tp[i]);
    for (i = 0; i < 6; ++i) colour(256 + SP_FACE * 16 + 1 + i, face_colours[difficulty[n] * 6 + i]);
    for (y = 7; y < 10; ++y) {
        at(7, y);
        for (i = 0; i < 18; ++i) bg_put(TILE0 + 1 + PAL(P_BOX));
    }
    lines = 1;
    x = i = 0;                                  /* the longest line; it and the face are in the middle */
    for (s = titles[n]; *s; ++s) {
        if (*s == '\n') { ++lines; i = 0; }
        else if (++i > x) x = i;
    }
    x = (u8)(29 - x) >> 1;
    y = lines == 1 ? 8 : 7;
    face_x = x << 3;
    face_y = (y << 3) + (lines << 2) - 8;
    for (s = titles[n]; ; ++s) {
        small(x + 3, y, s);
        ++y;
        while (*s && *s != '\n') ++s;
        if (!*s) break;
    }
    bar(15, best[n], P_BOX);
    bar(19, best_practice[n], P_BAR2);
}

static void select_screen(void)
{
    static u8 y;
    screen_begin();
    font = t_box;
    fill(0, 32, TILE0);
    colours[P_GROUND2 * 16 + 1] = 511;
    for (i = 1; i < 6; ++i) colours[P_ORN * 16 + i] = colours[P_GROUND2 * 16 + 6 + i] = ornament_colours[i - 1];
    for (i = 0; i < 2; ++i) {
        k = i ? P_BAR2 * 16 : P_BOX * 16;
        colours[k + 1] = 0;
        colours[k + 2] = 446;
        colours[k + 3] = 511;
        colours[k + 5] = i ? 327 : 400;
    }
    for (y = 0; y < 2; ++y) {
        at(6, y);
        for (i = 0; i < 20; ++i) bg_put(t_top[(u8)(y * 20) + i] + (TILE0 | PAL(P_ORN)));
    }
    tp = t_low;
    for (y = 22; y < 28; ++y) {
        at(0, y);
        for (i = 0; i < 32; ++i) bg_put(*tp++ + (TILE0 | PAL(P_GROUND2)));
    }
    for (y = 4; y < 13; ++y) {
        at(6, y);
        for (i = 0; i < 20; ++i) bg_put(TILE0 + 1 + PAL(P_BOX));
    }
    for (i = 0; i < 4; ++i) {
        at(i & 1 ? 25 : 6, i & 2 ? 12 : 4);
        bg_put(t_round[i] + (TILE0 | PAL(P_BOX)));
    }
    font = t_small;
    small(10, 14, "NORMAL MODE");
    small(9, 18, "PRACTICE MODE");
    font = t_box;
    set_colours(0);
    card_draw();
    screen_on();
}

static void select_draw(void)
{
    static u8 n;
    n = from + card;
    sy = 120; number(best[n]);
    sy = 152; number(best_practice[n]);
    fx_flip = 0;
    fx_pal = 0x80 | SP_FACE;
    sx = face_x; sy = face_y; block32(S_FACE + difficulty[n]);
    sx = 164; sy = 88;
    for (i = 0; i < 3; ++i, sx += 13) {
        fx_pal = 0x80 | (best_coins[n] & (1 << i) ? SP_COIN : SP_DIM);
        block32(S_COIN);
    }
    fx_pal = 0x80 | SP_BUT;
    sx = 12; sy = 20; block32(S_BACK);
    fx_pal = 0x80 | SP_WHITE;
    if (count > 1) {
        sx = 16; sy = 96; block32(S_ARROW);
        fx_flip = 0x08;
        sx = 208; block32(S_ARROW);
        fx_flip = 0;
    }
}

static u8 level_select(void)                    /* 1: lvl is to be played */
{
    select_screen();
    for (;;) {
        select_draw();
        frame();
        k = 0;
        if (pad & PAD_LEFT) { card = card ? card - 1 : count - 1; k = 1; }
        if (pad & PAD_RIGHT) { if (++card >= count) card = 0; k = 1; }
        if (k) { sfx(SFX_MOVE); card_draw(); }
        if (pad & (PAD_I | PAD_RUN)) {
            practice = 0;                       /* (the pause menu turns it on) */
            lvl = from + card;
            return 1;
        }
        if (pad & PAD_II) { sfx(SFX_MOVE); return 0; }
    }
}

/* ---------------------------------------------------------------- the icons */

#define ROW 12
#define slot M(0)
#define part M(1)
#define dirty M(2)

static void __fastcall__ icon_put(u8 n)         /* 16 x 16 at sx, sy */
{
    static u8 *o;
    if (satn >= 64) return;
    o = (u8 *)satp;
    w = sy + 64;
    o[0] = w; o[1] = w >> 8;
    w = sx + 32;
    o[2] = w; o[3] = w >> 8;
    w = (V_MICONS >> 5) + ((u16)n << 1);
    o[4] = w; o[5] = w >> 8;
    o[6] = 0x80 | SP_ICON;
    o[7] = 0;
    satp += 8;
    ++satn;
}

static void icon_colours_set(void)
{
    colour(256 + SP_ICON * 16 + 1, icon_colours[settings[2] ^ 1]);
    colour(256 + SP_ICON * 16 + 2, icon_colours[settings[1]]);
    colour(256 + SP_ICON * 16 + 3, 0);
}

static void swatches(u8 y)
{
    static u8 r;
    for (r = 0; r < 2; ++r) {
        at(4, y + r);
        for (i = 0; i < 24; ++i) bg_put(t_colour[i >> 1] + (TILE0 | 5u << 12));
    }
}

static void icon_screen(void)
{
    static u8 y;
    screen_begin();
    fill(0, 32, TILE0);
    for (i = 1; i < 6; ++i) colours[P_ORN * 16 + i] = ornament_colours[i - 1];
    colours[0] = 38;
    colours[P_BOX * 16 + 1] = 0;
    colours[P_BOX * 16 + 2] = 446;
    colours[P_BOX * 16 + 3] = 511;
    colours[P_BOX * 16 + 4] = 10;
    for (i = 0; i < 12; ++i) colours[5 * 16 + 1 + i] = icon_colours[i];
    set_colours(0);
    for (y = 0; y < 2; ++y) {
        at(6, y);
        for (i = 0; i < 20; ++i) bg_put(t_top[(u8)(y * 20) + i] + (TILE0 | PAL(P_ORN)));
    }
    for (y = 0; y < 12; ++y) {
        at(1, 5 + y);
        tp = t_frame + (!y ? 0 : y == 11 ? 6 : 3);
        bg_put(tp[0] + (TILE0 | PAL(P_BOX)));
        for (i = 0; i < 28; ++i) bg_put(tp[1] + (TILE0 | PAL(P_BOX)));
        bg_put(tp[2] + (TILE0 | PAL(P_BOX)));
    }
    small(4, 17, "COLOR 1");
    swatches(20);
    small(4, 22, "COLOR 2");
    swatches(25);
    v_to = V_MICONS;
    for (y = 0; y < ICONS; ++y) {
        icon_first(icon_order[y]);
        if (icon_order[y] == settings[0]) slot = y;
    }
    icon_colours_set();
    screen_on();
}

static void __fastcall__ mark(u8 p)
{
    fx_flip = 0;
    fx_pal = 0x80 | SP_WHITE;
    sx += 1;
    sy -= 13;
    if (part == p) sy -= bounce[(anim >> 1) & 15];
    block32(S_MARK);
}

static void icon_select(void)
{
    static u8 n;
    static u8 *v;
    part = dirty = 0;
    icon_screen();
    for (;;) {
        ++anim;
        sx = 21 + (slot % ROW) * 18; sy = 53 + (slot / ROW) * 20;
        mark(0);
        sx = 32 + (settings[1] << 4); sy = 160;
        mark(1);
        sx = 32 + ((settings[2] ^ 1) << 4); sy = 200;
        mark(2);
        sx = 120; sy = 20;
        icon_put(slot);
        for (n = 0, sy = 53; n < ICONS; sy += 20)
            for (sx = 20; n < ICONS && sx < 20 + ROW * 18; sx += 18) icon_put(n++);
        frame();
        k = pad;
        if (k & (PAD_II | PAD_I | PAD_RUN)) break;
        if (k & PAD_UP) { if (part) --part; else if (slot >= ROW) slot -= ROW; }
        if (k & PAD_DOWN) { if (!part && slot + ROW < ICONS) slot += ROW; else if (part < 2) ++part; }
        if (k & (PAD_LEFT | PAD_RIGHT)) {
            if (!part) {
                if (k & PAD_LEFT) slot = slot ? slot - 1 : ICONS - 1;
                else if (++slot == ICONS) slot = 0;
            } else {
                v = settings + part;
                n = part == 2 ? *v ^ 1 : *v;
                if (k & PAD_LEFT) n = n ? n - 1 : 11;
                else if (++n == 12) n = 0;
                *v = part == 2 ? n ^ 1 : n;
                icon_colours_set();
            }
        }
        if (k & 15) { settings[0] = icon_order[slot]; dirty = 1; sfx(SFX_MOVE); }
    }
    sfx(SFX_OK);
    if (dirty) save_store();
}

/* ---------------------------------------------------------------- the settings: the Game Boy's hanging board */

enum { P_BOARD = 5, P_RED };
#define ROWS 6
#define ROW_Y(n) (6 + ((n) << 1))
static const char *const row_names[ROWS] = { "MUSIC", "SFX", "SHOW %", "CHECKPOINT", "INST RESPWN", "WIPE SAVE" };
static const char *const row_values[8] = { " ON", "OFF", "AUTO", " OFF", "OFF", " ON", " ON", "OFF" };
static const u8 row_setting[5] = { 4, 5, 6, 3, 7 };
static const u8 row_words[5] = { 0, 0, 0, 2, 4 };
#define row M(3)
#define armed M(4)                              /* WIPE SAVE waits for RUN; 2: done */

static void board_tiles(u8 y, u8 a, u8 b, u8 c)         /* a row of the board: columns 3 to 28 */
{
    at(3, y);
    bg_put(t_board[a] + (TILE0 | PAL(P_BOARD)));
    for (i = 0; i < 24; ++i) bg_put(b == 255 ? TILE0 + 1 + PAL(P_BOX) : t_board[b] + (TILE0 | PAL(P_BOARD)));
    bg_put(t_board[c] + (TILE0 | PAL(P_BOARD)));
}

static void __fastcall__ row_draw(u8 n)
{
    static const char *s;
    text_pal = n == 5 ? P_RED : P_BOX;
    small(5, ROW_Y(n), row_names[n]);
    if (n == 5) s = armed == 1 ? "PRESS RUN" : armed ? "     DONE" : "         ";
    else s = row_values[row_words[n] + settings[row_setting[n]]];
    small(n == 5 ? 18 : n == 3 ? 23 : 24, ROW_Y(n), s);
}

static void settings_screen(void)
{
    static u8 y;
    screen_begin();
    fill(0, 32, TILE0);
    colours[0] = 207;
    for (i = 0; i < sizeof(board_colours) / 2; ++i) colours[P_BOARD * 16 + 1 + i] = board_colours[i];
    for (i = 0; i < 3; ++i) {                   /* text on the board, on black, red */
        k = (i ? i == 1 ? P_BAR2 : P_RED : P_BOX) << 4;
        colours[k + 1] = 0;
        colours[k + 2] = i == 2 ? 121 : 446;
        colours[k + 3] = i == 2 ? 186 : 511;
        colours[k + 4] = i == 1 ? 0 : 160;
    }
    for (i = 1; i < 6; ++i) colours[P_ORN * 16 + i] = ornament_colours[i - 1];
    colours[P_ORN * 16 + 3] = colours[P_ORN * 16 + 5] = 253;    /* the greens: pink */
    set_colours(0);
    for (y = 0; y < 3; ++y) for (k = 7; k < 25; k += 17) { at(k, y); bg_put(t_board[10 + y] + (TILE0 | PAL(P_BOARD))); }
    board_tiles(3, 0, 1, 2);
    for (y = 4; y < 19; ++y) board_tiles(y, 3, 255, 4);
    board_tiles(19, 5, 6, 7);
    at(15, 19);
    bg_put(t_board[8] + (TILE0 | PAL(P_BOARD)));
    bg_put(t_board[9] + (TILE0 | PAL(P_BOARD)));
    for (y = 0; y < 6; ++y) {
        at(0, 22 + y);
        for (i = 0; i < 6; ++i) bg_put(t_corner[(u8)(y * 6) + i] + (TILE0 | PAL(P_ORN)));
        at(26, 22 + y);
        for (i = 0; i < 6; ++i) bg_put(t_corner_r[(u8)(y * 6) + i] + (TILE0 | PAL(P_ORN)));
    }
    font = t_box;
    text_pal = P_BAR2;
    small(12, 3, "SETTINGS");
    for (y = 0; y < ROWS; ++y) row_draw(y);
    screen_on();
}

static void settings_menu(void)
{
    static u8 *v;
    row = armed = dirty = 0;
    settings_screen();
    for (;;) {
        fx_flip = 0;
        fx_pal = 0x80 | SP_WHITE;
        sx = 15; sy = ROW_Y(row) << 3;
        block32(S_POINT);
        frame();
        k = pad;
        if (k & PAD_II) break;
        if (k & (PAD_UP | PAD_DOWN)) {
            if (armed) { armed = 0; row_draw(5); }
            if (k & PAD_UP) row = row ? row - 1 : ROWS - 1;
            else if (++row == ROWS) row = 0;
            sfx(SFX_MOVE);
        } else if (row == 5) {
            if (armed == 1 && k & PAD_RUN) {
                for (i = 0; i < LEVELS; ++i) best[i] = best_practice[i] = best_coins[i] = 0;
                save_store();
                armed = 2;
                sample(SMP_QUIT);
                row_draw(5);
            } else if (k & (PAD_I | PAD_RUN)) { armed = 1; sfx(SFX_MOVE); row_draw(5); }
        } else if (k & (PAD_I | PAD_RUN | PAD_LEFT | PAD_RIGHT)) {
            v = settings + row_setting[row];
            *v ^= 1;
            dirty = 1;
            if (!row) { if (*v) song_stop(); else song(MENU_SONG); }
            if (row == 1 && !*v) sample(SMP_PLAY);
            else sfx(SFX_MOVE);
            row_draw(row);
        }
    }
    sfx(SFX_OK);
    if (dirty) save_store();
}

/* ---------------------------------------------------------------- the music test */

#define SOUNDS 4
static const char *const sound_names[SOUNDS] = { "PLAY SOUND    ", "QUIT SOUND    ", "LEVEL COMPLETE", "CRASH         " };
#define tune M(5)
#define sound M(6)
#define playing M(7)
#define ticks M(8)
#define secs M(9)
#define mins M(10)
#define no_music M(11)
#define no_sfx M(12)
#define DASHES "--------------------------------"

static void two(u8 v)
{
    bg_put(font[v / 10 + 3] + (TILE0 | PAL(text_pal)));
    bg_put(font[v % 10 + 3] + (TILE0 | PAL(text_pal)));
}

static void test_time(void)
{
    text_pal = 1;
    if (!playing) { small(24, 12, "     "); return; }
    small(24, 12, "  :");
    at(24, 12);
    two(mins);
    at(27, 12);
    two(secs);
}

static void test_draw(void)
{
    text_pal = 1;
    small(4, 8, "<   /   >");
    at(6, 8); two(tune + 1);
    at(9, 8); two(SONGS);
    small(22, 8, playing ? "PLAYING" : "STOPPED");
    small(4, 10, "                        ");
    small(4, 10, song_titles[tune]);
    text_pal = 2;
    small(4, 16, "<   /   >");
    at(6, 16); two(sound + 1);
    at(9, 16); two(SOUNDS);
    small(4, 18, sound_names[sound]);
    test_time();
}

static void __fastcall__ test_part(u8 p)        /* the chosen part is gold */
{
    part = p;
    for (i = 0; i < 3; ++i) {
        colour(17 + i, test_colours[(p ? 6 : 3) + i]);
        colour(33 + i, test_colours[(p ? 3 : 6) + i]);
    }
}

static void music_test(void)
{
    no_music = settings[4];                     /* (here everything is heard) */
    no_sfx = settings[5];
    settings[4] = settings[5] = 0;
    song_stop();
    screen_begin();
    fill(0, 32, TILE0);
    colours[0] = 2;
    for (k = 0; k < 4; ++k) for (i = 0; i < 3; ++i) colours[(u8)(k << 4) + 1 + i] = test_colours[(u8)(k * 3) + i];
    set_colours(0);
    playing = tune = sound = 0;
    text_pal = 0;
    small(9, 2, "MUSIC AND SFX");
    text_pal = 3;
    small(0, 4, DASHES);
    small(0, 20, DASHES);
    small(4, 22, "LEFT/RIGHT: SELECT");
    small(4, 24, "UP/DOWN: SECTION");
    small(4, 26, "I: PLAY/STOP    II: BACK");
    text_pal = 1;
    small(4, 6, "LEVEL MUSIC");
    text_pal = 2;
    small(4, 14, "SOUND EFFECTS");
    test_draw();
    test_part(0);
    screen_on();
    for (;;) {
        fx_flip = 0;
        fx_pal = 0x80 | SP_WHITE;
        sx = 20; sy = part ? 112 : 48;
        block32(S_POINT);
        frame();
        if (playing && ++ticks >= 60) {
            ticks = 0;
            if (++secs == 60) { secs = 0; ++mins; }
            test_time();
        }
        k = pad;
        if (k & PAD_II) break;
        if (k & (PAD_UP | PAD_DOWN)) test_part(part ^ 1);
        else if (k & (PAD_LEFT | PAD_RIGHT)) {
            if (part) sound = (k & PAD_LEFT ? sound - 1 : sound + 1) & (SOUNDS - 1);
            else {
                if (playing) { song_stop(); playing = 0; }
                if (k & PAD_LEFT) tune = tune ? tune - 1 : SONGS - 1;
                else if (++tune == SONGS) tune = 0;
            }
            test_draw();
        } else if (k & (PAD_I | PAD_RUN)) {
            if (part) { if (sound < 3) sample(sound); else sfx(SFX_CRASH); }
            else {
                playing ^= 1;
                ticks = secs = mins = 0;
                if (playing) song(tune);
                else song_stop();
                test_draw();
            }
        }
    }
    song_stop();
    settings[4] = no_music;
    settings[5] = no_sfx;
    sfx(SFX_OK);
    song(MENU_SONG);
}

/* the picture goes dark while the sample plays */
static void __fastcall__ fade_out(u8 n)
{
    static u8 t, lo, hi;
    plain = 1;
    split = 0;
    song_stop();
    sample(n);
    for (t = 0; t < 16; ++t) {
        wait_still();
        w = t & 1 ? 256 : 0;                    /* the background's palettes, then the sprites' */
        for (i = 0; i < 128; ++i, ++w) {
            VCE(2) = w; VCE(3) = w >> 8;
            lo = VCE(4);                        /* (in one variable cc65 reads the register twice) */
            hi = VCE(5) & 1;
            if (!lo && !hi) continue;
            if (lo & 7) --lo;
            if (lo & 0x38) lo -= 8;
            if (lo & 0xC0) lo -= 0x40;
            else if (hi) { hi = 0; lo |= 0xC0; }
            VCE(2) = w; VCE(3) = w >> 8;
            VCE(4) = lo; VCE(5) = hi;
        }
    }
    while (smp_on) wait_still();
}

/* returns when a level is to be played: lvl */
void menu(void)
{
    if (!screen) { chosen = 1; screen = 1; save_load(); song(MENU_SONG); }
    else {
        fade_out(SMP_QUIT);
        song(MENU_SONG);
        if (level_select()) goto play;
    }
    for (;;) {
        k = main_menu();
        if (!k) { icon_select(); continue; }
        if (k == 3) { music_test(); continue; }
        if (k == 4) { settings_menu(); continue; }
        i = k == 1 ? 0 : MAIN_LEVELS;
        if (i != from || !count) card = 0;
        from = i;
        count = i ? LEVELS - MAIN_LEVELS : MAIN_LEVELS;
        if (level_select()) break;
    }
play:
    fade_out(SMP_PLAY);
    screen_off();
    colours[1] = 0;                             /* black until the level is there */
    plain = 0;
}
