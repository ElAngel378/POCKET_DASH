/* The sounds: channels 3 and 5, which no song uses. In page 6 with the tables: game and menus can call them. */
#include "game.h"

#pragma code-name("TABLES")
#pragma rodata-name("TABLES")

#define PSG(n) (*(volatile u8 *)(0x0800 + (n)))

static u8 sfx_n, sfx_t, k;
static const u16 done_notes[8] = { 214, 170, 143, 107, 143, 107, 85, 71 };

static void __fastcall__ tone(u16 period)
{
    PSG(2) = period;
    PSG(3) = period >> 8;
}

void __fastcall__ sfx(u8 n)
{
    sfx_n = n;
    sfx_t = 0;
    __asm__("php");
    __asm__("sei");
    PSG(0) = 3;
    PSG(4) = 0x40;
    PSG(4) = 0;
    for (k = 0; k < 32; ++k) PSG(6) = k < 16 ? 24 : 7;
    PSG(5) = 0xFF;
    PSG(0) = 5;
    PSG(4) = 0;
    PSG(5) = 0xFF;
    PSG(7) = 0;
    __asm__("plp");
}

/* once a frame */
void sfx_tick(void)
{
    static u8 v;
    if (!sfx_n) return;
    v = 0;
    __asm__("php");
    __asm__("sei");
    if (sfx_n == SFX_CRASH) {
        PSG(0) = 5;
        PSG(7) = 0x80 | 26;
        v = 31 - sfx_t;
        if (v & 0x80) v = 0;
    } else {
        PSG(0) = 3;
        switch (sfx_n) {
        case SFX_DONE:
            if (sfx_t < 40) { tone(done_notes[sfx_t >> 2 > 7 ? 7 : sfx_t >> 2]); v = sfx_t < 28 ? 26 : 26 - ((sfx_t - 28) << 1); }
            break;
        case SFX_MOVE:
            if (sfx_t < 5) { tone(160); v = 22 - (sfx_t << 2); }
            break;
        case SFX_OK:
            if (sfx_t < 10) { tone(sfx_t < 4 ? 143 : 95); v = 26 - (sfx_t << 1); }
            break;
        case SFX_COIN:
            if (sfx_t < 20) { tone(sfx_t < 4 ? 85 : 64); v = 28 - sfx_t; }
        }
    }
    PSG(4) = v ? 0x80 | v : 0;
    ++sfx_t;
    if (!v) sfx_n = SFX_NONE;
    __asm__("plp");
}
