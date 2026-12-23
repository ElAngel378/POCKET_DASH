/* The sounds: channels 3 and 5, which no song uses. In page 6 with the tables: game and menus can call them. */
#include "game.h"
#include "vram.h"

#pragma code-name("TABLES")
#pragma rodata-name("TABLES")

#define PSG(n) (*(volatile u8 *)(0x0800 + (n)))

static u8 sfx_n, sfx_t, k;
static const u8 sample_banks[3] = SAMPLE_BANKS;
static const u16 sample_at[3] = SAMPLE_AT;

void __fastcall__ sample(u8 n)
{
    if (settings[5]) return;
    __asm__("php");
    __asm__("sei");
    sfx_n = SFX_NONE;
    smp_bank = sample_banks[n];
    smp_ptr = sample_at[n];
    smp_start();
    __asm__("plp");
}

static void __fastcall__ tone(u16 period)
{
    PSG(2) = period;
    PSG(3) = period >> 8;
}

void __fastcall__ sfx(u8 n)
{
    if (settings[5] || smp_on) return;          /* (a sample has channel 3) */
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
        case SFX_MOVE:
            if (sfx_t < 5) { tone(160); v = 22 - (sfx_t << 2); }
            break;
        case SFX_OK:
            if (sfx_t < 10) { tone(sfx_t < 4 ? 143 : 95); v = 26 - (sfx_t << 1); }
        }
    }
    PSG(4) = v ? 0x80 | v : 0;
    ++sfx_t;
    if (!v) sfx_n = SFX_NONE;
    __asm__("plp");
}
