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

static u8 screen, i, k, hue_t;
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

static void big(u8 x, u8 y, const char *s)      /* letters of 2 x 2 tiles on the box, up to a line's end */
{
    static u8 r;
    static const char *p;
    for (r = 0; r < 2; ++r) {
        at(x, y + r);
        for (p = s; (k = *p) >= ' '; ++p) {
            k = k == ' ' ? 0 : k >= 'A' ? k - 'A' + 13 : k - '0' + 3;
            tp = t_big + (k << 2) + (r << 1);
            bg_put(tp[0] + (TILE0 | PAL(P_BOX)));
            bg_put(tp[1] + (TILE0 | PAL(P_BOX)));
        }
    }
}

static void small(u8 x, u8 y, const char *s)
{
    at(x, y);
    for (; k = *s; ++s) {
        k = k == ' ' ? 0 : k >= 'A' ? k - 'A' + 13 : k == '%' ? 1 : k == '/' ? 2 : k - '0' + 3;
        bg_put(t_small[k] + (TILE0 | PAL(P_BOX)));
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
    tp = menu_hues + hue * 5;
    colours[0] = 0;
    colours[1] = tp[2];
    colours[2] = tp[1];
    colours[3] = tp[1];
    colours[4] = tp[0];
    colours[17] = 511;
    colours[18] = tp[3];
    colours[19] = tp[4];
    colours[20] = 0;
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
        tp = t_ground + (y == 22 ? 0 : 8);
        for (i = 0; i < 64; ++i) bg_put(tp[i & 7] + (TILE0 | PAL(P_GROUND2)));
    }
    main_colours();
    split = 64 + 22 * 8;
    screen_on();
}

static void sprite4(u8 n)                       /* 64 x 64 */
{
    block32(n); sx += 32; block32(n + 1); sx -= 32; sy += 32;
    block32(n + 2); sx += 32; block32(n + 3);
}

static const u8 bounce[16] = { 0, 0, 1, 1, 2, 2, 3, 3, 3, 3, 2, 2, 1, 1, 0, 0 };
static const u8 button_x[3] = { 24, 96, 184 };

static void main_draw(void)
{
    fx_flip = 0;
    fx_pal = 0x80 | SP_WHITE;
    sx = chosen == 1 ? 121 : button_x[chosen] + 17;
    sy = (chosen == 1 ? 76 : 86) + bounce[(anim >> 1) & 15];
    block32(S_MARK);
    fx_pal = 0x80 | SP_LOGO;
    sx = 32; sy = 4;
    for (i = 0; i < 6; ++i, sx += 32) block32(S_POCKET + i);
    sx = 64; sy = 38;
    for (i = 0; i < 4; ++i, sx += 32) block32(S_DASH + i);
    fx_pal = 0x80 | SP_BUT;
    sx = button_x[1]; sy = 96; sprite4(S_PLAY);
    sx = button_x[0]; sy = 104; sprite4(S_ICON);
    sx = button_x[2]; sy = 104; sprite4(S_EXTRA);
}

static u8 main_menu(void)                       /* -> 0 icons, 1 levels, 2 extra levels */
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
        if (pad & PAD_LEFT && chosen) { --chosen; sfx(SFX_MOVE); }
        if (pad & PAD_RIGHT && chosen < 2) { ++chosen; sfx(SFX_MOVE); }
        if (pad & (PAD_I | PAD_RUN)) { sfx(SFX_OK); return chosen; }
    }
}

/* ---------------------------------------------------------------- the level select */

static u8 from, count, card;                    /* the list's levels; the one shown */

static void number(u8 x, u8 y, u8 v)            /* "  7%" */
{
    static char s[5];
    s[0] = v >= 100 ? '1' : ' ';
    s[1] = v >= 10 ? '0' + (v / 10) % 10 : ' ';
    s[2] = '0' + v % 10;
    s[3] = '%';
    small(x, y, s);
}

static void bar(u8 y, u8 v, u8 pal)             /* 22 tiles wide */
{
    static u16 n, a;
    a = TILE0 | ((u16)pal << 12);
    n = v * 160u / 100;
    at(5, y);
    bg_put(t_bar[v ? 11 : 9] + a);
    for (i = 0; i < 20; ++i) {
        k = n >= 8 ? 8 : n;
        n -= k;
        bg_put(t_bar[k] + a);
    }
    bg_put(t_bar[v >= 100 ? 12 : 10] + a);
}

static void card_draw(void)
{
    static const char *s;
    static u8 n, y, c;
    n = from + card;
    c = n % (sizeof(card_colours) / 2);
    colour(0, card_colours[c]);
    colour(P_BOX * 16 + 4, card_dark[c]);
    colour(P_BAR2 * 16 + 4, card_dark[c]);
    for (i = 0; i < 6; ++i) colour(256 + SP_FACE * 16 + 1 + i, face_colours[difficulty[n] * 6 + i]);
    for (y = 5; y < 11; ++y) {
        at(8, y);
        for (i = 0; i < 22; ++i) bg_put(TILE0 + 1 + PAL(P_BOX));
    }
    y = 5;
    for (s = titles[n], i = 0; *s; ++s) if (*s == '\n') ++i;
    y = i > 1 ? 5 : i ? 6 : 7;
    for (s = titles[n]; ; ) {
        big(8, y, s);
        y += 2;
        while (*s && *s != '\n') ++s;
        if (!*s) break;
        ++s;
    }
    number(22, 15, best[n]);
    bar(16, best[n], P_BOX);
    number(22, 18, best_practice[n]);
    bar(19, best_practice[n], P_BAR2);
    at(16 - (count >> 1), 26);
    for (i = 0; i < count; ++i) bg_put(t_dot[i != card] + (TILE0 | PAL(P_BOX)));
}

static void select_screen(void)
{
    static u8 y;
    screen_begin();
    fill(0, 32, TILE0);
    for (i = 1; i < 6; ++i) colours[P_ORN * 16 + i] = ornament_colours[i - 1];
    for (i = 0; i < 2; ++i) {
        k = i ? P_BAR2 * 16 : P_BOX * 16;
        colours[k + 1] = 0;
        colours[k + 2] = 446;
        colours[k + 3] = 511;
        colours[k + 5] = i ? 407 : 402;
    }
    for (y = 0; y < 2; ++y) {
        at(6, y);
        for (i = 0; i < 20; ++i) bg_put(t_top[(u8)(y * 20) + i] + (TILE0 | PAL(P_ORN)));
    }
    for (y = 0; y < 6; ++y) {
        at(0, 22 + y);
        for (i = 0; i < 6; ++i) bg_put(t_corner[(u8)(y * 6) + i] + (TILE0 | PAL(P_ORN)));
        at(26, 22 + y);
        for (i = 0; i < 6; ++i) bg_put(t_corner_r[(u8)(y * 6) + i] + (TILE0 | PAL(P_ORN)));
    }
    for (y = 0; y < 11; ++y) {
        at(1, 3 + y);
        tp = t_frame + (!y ? 0 : y == 10 ? 6 : 3);
        bg_put(tp[0] + (TILE0 | PAL(P_BOX)));
        for (i = 0; i < 28; ++i) bg_put(tp[1] + (TILE0 | PAL(P_BOX)));
        bg_put(tp[2] + (TILE0 | PAL(P_BOX)));
    }
    small(6, 15, "NORMAL MODE");
    small(6, 18, "PRACTICE MODE");
    small(12, 22, "I  PLAY");
    small(7, 24, "SELECT  PRACTICE");
    set_colours(0);
    card_draw();
    screen_on();
}

static void select_draw(void)
{
    static u8 n, b;
    n = from + card;
    b = bounce[(anim >> 1) & 15];
    ++anim;
    fx_flip = 0;
    fx_pal = 0x80 | SP_FACE;
    sx = 24; sy = 48; block32(S_FACE + difficulty[n]);
    for (i = 0; i < 3; ++i) {
        fx_pal = 0x80 | (best_coins[n] & (1 << i) ? SP_COIN : SP_DIM);
        sx = 176 + i * 18; sy = 91;
        block32(S_COIN);
    }
    fx_pal = 0x80 | SP_WHITE;
    if (count > 1) {
        sx = -2 - b; sy = 118; block32(S_ARROW); sy += 32; block32(S_ARROW + 1);
        fx_flip = 0x08;
        sx = 226 + b; sy = 118; block32(S_ARROW); sy += 32; block32(S_ARROW + 1);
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
        if (pad & (PAD_I | PAD_RUN | PAD_SEL)) {
            practice = pad & PAD_SEL ? 1 : 0;
            lvl = from + card;
            sfx(SFX_OK);
            return 1;
        }
        if (pad & PAD_II) { sfx(SFX_MOVE); return 0; }
    }
}

/* ---------------------------------------------------------------- the icons */

#define ROW 12
static u8 slot, part, dirty;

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

/* returns when a level is to be played: lvl */
void menu(void)
{
    if (MENU_SONG != 255) song(MENU_SONG);
    if (!screen) { chosen = 1; screen = 1; save_load(); }
    else if (level_select()) goto play;
    for (;;) {
        k = main_menu();
        if (!k) { icon_select(); continue; }
        i = k == 1 ? 0 : MAIN_LEVELS;
        if (i != from || !count) card = 0;
        from = i;
        count = i ? LEVELS - MAIN_LEVELS : MAIN_LEVELS;
        if (level_select()) break;
    }
play:
    screen_off();
    song_stop();
    plain = 0;
}
