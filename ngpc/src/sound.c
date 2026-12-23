// Sound. Only the second processor (a Z80) reaches the sound chip: its program waits for pairs of bytes and passes them on, the first
// to the chip's left side, the second to its right one. Its memory is at 0x7000 for the game. The songs: ngpc/tools/music_ngpc.py
#include "play.h"
#define BOX 0x7F00u                     // how many pairs (0: done), then the pairs
static const uint8_t z80[] = {
    0xF3,                               // di
    0x31, 0xF0, 0x0F,                   // ld sp,0FF0
    0x21, 0x00, 0x0F,                   // wait: ld hl,0F00
    0x7E, 0xB7, 0x28, 0xF9,             // ld a,(hl); or a; jr z,wait
    0x47,                               // ld b,a
    0x23, 0x7E, 0x32, 0x01, 0x40,       // next: inc hl; ld a,(hl); ld (4001),a
    0x23, 0x7E, 0x32, 0x00, 0x40,       // inc hl; ld a,(hl); ld (4000),a
    0x10, 0xF4,                         // djnz next
    0xAF, 0x32, 0x00, 0x0F,             // xor a; ld (0F00),a
    0x18, 0xE6,                         // jr wait
};
volatile uint8_t mus_on, mus_again, mus_out, sfx_on;
volatile uint16_t mus_frame;
static uint16_t mus_p, mus_bank, mus_loop;

static void send(const uint8_t *p, uint8_t n) {
    while (REG8(BOX)) ;
    for (uint8_t i = 0; i < (uint8_t)(n << 1); i++) REG8(BOX + 1u + i) = p[i];
    REG8(BOX) = n;
}
static void quiet(void) {
    static const uint8_t off[8] = { 0x9F, 0x9F, 0xBF, 0xBF, 0xDF, 0xDF, 0xFF, 0xFF };
    send(off, 4);
}
void sound_start(void) {
    REG8(0xB8) = 0x55;                  // the chip on
    REG8(0xB9) = 0xAA;                  // the Z80 stands
    for (uint16_t i = 0; i < 0x1000u; i++) REG8(0x7000u + i) = 0;
    for (uint8_t i = 0; i < sizeof(z80); i++) REG8(0x7000u + i) = z80[i];
    REG8(0xB9) = 0x55;                  // it runs
    quiet();
}
void mus_start(uint8_t n) {
    mus_stop();
    WsSong s = ws_songs[n];
    mus_bank = s.bank; mus_p = s.first; mus_loop = s.loop;
    mus_frame = 0;
    mus_again = 1;
    mus_go();
}
// (after mus_stop the notes that were on stay silent until their next change)
void mus_go(void) { mus_on = 1; }
void mus_stop(void) {
    mus_on = 0;
    quiet();
}
// (the vblank interrupt)
void mus_tick(void) {
    uint8_t n;
    if (REG8(BOX)) return;              // (never: a frame's pairs take it a millisecond)
    n = *(const uint8_t __far *)MK_FP(mus_bank, mus_p);
    if (n >= 0xFEu) {
        if (n == 0xFEu) { mus_on = 0; return; }
        mus_p = mus_loop;
        mus_frame = 0;
        mus_again = 1;
        n = *(const uint8_t __far *)MK_FP(mus_bank, mus_p);
    }
    mus_p++;
    if (n) {
        const uint8_t __far *q = (const uint8_t __far *)MK_FP(mus_bank, mus_p);
        uint8_t *d = (uint8_t *)(BOX + 1u);
        uint8_t k = n << 1;
        mus_p += k;
        do *d++ = *q++; while (--k);
        REG8(BOX) = n;
    }
    mus_frame++;
}
// the Game Boy's crash: 5461 steps a second, a step quieter every 2 / 64 s
void noise_start(void) {
    static const uint8_t on[] = { 0xFF, 0xC2, 0xFF, 0x01, 0xFF, 0xE7 };         // (96000 / 18)
    send(on, 3);
}
void noise_step(uint8_t f) {
    uint8_t q = ((uint16_t)f * 137u) >> 8, v[2];
    v[0] = v[1] = 0xF0u | ((q < 15u) ? q >> 1 : 15u);
    send(v, 1);
}
void noise_stop(void) { quiet(); }
void sfx_play(uint8_t n, uint8_t vol) { (void)n; (void)vol; }
