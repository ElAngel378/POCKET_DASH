/* The player's icon (settings[0]) and its colours (settings[1] and [2]): from the ROM to the player's pictures. */
#include "game.h"
#include "vram.h"

#pragma code-name("TABLES")
#pragma rodata-name("TABLES")

extern const u8 icon_bank[ICONS], icon_half[ICONS], mini_of[ICONS];
extern const u16 icon_from[ICONS];
void icon_read(void);                   /* engine.s: a picture's planes 0 and 1 at v_to -> RAM; a quarter turn */
void icon_turn(void);                   /* ... of it; and that -> v_to */
void icon_write(void);

const u16 icon_colours[12] = ICON_COLOURS;
u8 icon_flips;                          /* 0: this one is never drawn upside down */
static u8 k;

/* picture k of an icon to v_to; v_to goes on to the next */
static void __fastcall__ picture(u8 icon)
{
    v_bank = icon_bank[icon];
    v_from = icon_from[icon] + ((u16)k << 6);
    v_len = 64;
    vram_copy();
    v_to += 32;
    v_from = 0;
    v_len = 32;
    vram_fill();
    v_to += 32;
}

void __fastcall__ icon_first(u8 icon)
{
    k = 0;
    picture(icon);
}

void icon_up(void)
{
    static u8 n, i;
    static u16 from;
    i = settings[0];
    icon_flips = !(i == 15 || i == 18 || i == 19 || i == 22);
    v_to = V_PLAYER;
    n = icon_half[i] ? 12 : 24;
    for (k = 0; k < n; ++k) picture(i);
    if (n == 12) for (k = 0; k < 12; ++k) {
        v_to = V_PLAYER + ((u16)k << 6);
        icon_read();
        icon_turn();
        v_to += 12 * 64;
        icon_write();
        v_to += 32;
        v_from = 0;
        v_len = 32;
        vram_fill();
    }
    from = R_MINIS + mini_of[i] * (12u * 32u);
    v_to = V_PLAYER + P_MINI_CUBE * 64u;
    v_from = 0;
    v_len = 12 * 64;
    vram_fill();
    for (k = 0; k < 24; ++k) {
        v_bank = R_MINIS_BANK;
        v_from = from;
        v_len = 16;
        vram_copy();
        from += 16;
        v_to += k & 1 ? 48 : 16;
    }
}

/* (no RAM left for more variables: those of the copies, which are done by now) */
#define c v_from
#define d v_to
#define part v_len
#define VCE_SET(v) { *(volatile u8 *)0x0404 = (v); *(volatile u8 *)0x0405 = (v) >> 8; }

/* the first sprite palette's: the icon's colours, and their shades for the decorations (tools/sprites.py) */
void icon_paint(void)
{
    *(volatile u8 *)0x0402 = 1;
    *(volatile u8 *)0x0403 = 1;
    d = icon_colours[settings[2] ^ 1];
    VCE_SET(d);
    c = icon_colours[settings[1]];
    VCE_SET(c);
    *(volatile u8 *)0x0402 = 5;         /* colour 2 at 3/4 and at half, colour 1 at 3/4, colour 2 lighter */
    part = c - ((c >> 2) & 0x49);
    if (part == c) part = (c >> 1) & 0xDB;
    VCE_SET(part);
    part = (c >> 1) & 0xDB;
    VCE_SET(part);
    part = d - ((d >> 2) & 0x49);
    if (part == d) part = (d >> 1) & 0xDB;
    VCE_SET(part);
    part = c + (((511 ^ c) >> 1) & 0xDB);
    VCE_SET(part);
}
