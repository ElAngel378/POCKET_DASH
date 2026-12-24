// Sound. Only the second processor (a Z80) reaches the sound chip: its program waits for pairs of bytes and passes them on, the first
// to the chip's left side, the second to its right one. Its memory is at 0x7000 for the game. The songs: ngpc/tools/music_ngpc.py
#include "play.h"
#include "gbc.h"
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
static uint8_t sfx_f;
volatile uint16_t mus_frame;
static uint16_t mus_p, mus_bank, mus_loop;
static uint8_t vols[8];                 // the song's volumes now, as the chip has them: channel, side

// What the crash takes from a song that goes on through it (practice mode): the third square's period on the right side, the noise's kind
static uint8_t tone_3[2], noise_kind, crash;

#define DI __asm__ volatile ("@@ ei 7" ::: "memory")
#define EI __asm__ volatile ("@@ ei 0" ::: "memory")
static void send(const uint8_t *p, uint8_t n) {
    if (!gbc_on) DI;                    // (mus_tick writes there too; in the menus this is the interrupt already)
    while (REG8(BOX)) ;
    for (uint8_t i = 0; i < (uint8_t)(n << 1); i++) REG8(BOX + 1u + i) = p[i];
    REG8(BOX) = n;
    if (!gbc_on) EI;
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
    REG8(0x24) = 0x04;                  // timer 0 counts lines (gbc.c), timer 1 every 128 cycles:
    REG8(0x23) = 4;                     // the recordings' 12000 a second
}
void mus_start(uint8_t n) {
    mus_stop();
    WsSong s = ws_songs[n];
    mus_bank = s.bank; mus_p = s.first; mus_loop = s.loop;
    mus_frame = 0;
    mus_again = 1;
    for (uint8_t i = 0; i < 8u; i++) vols[i] = 0x9Fu | (i >> 1) << 5;
    mus_go();
}
void mus_go(void) {
    send(vols, 4);
    mus_out = 1;
    mus_on = 1;
}
void mus_stop(void) {
    mus_on = mus_out = 0;
    quiet();
}
// four bars, 0..15
void mus_levels(uint8_t *out) {
    for (uint8_t i = 0; i < 4u; i++) {
        uint8_t a = vols[i << 1] & 15u, b = vols[(i << 1) + 1u] & 15u;
        out[i] = mus_on ? 15u - ((a < b) ? a : b) : 0;
    }
}
static void sfx_next(void);
// (the vblank interrupt)
void mus_tick(void) {
    uint8_t n;
    if (sfx_on && !--sfx_f) sfx_next();
    if (!mus_on) {                      // the menus only clear mus_on, a song may end by itself: what sounds is still to be stopped
        if (mus_out && !REG8(BOX)) {
            for (n = 0; n < 8u; n++) REG8(BOX + 1u + n) = 0x9Fu | (n >> 1) << 5;
            REG8(BOX) = 4;
            mus_out = 0;
        }
        return;
    }
    for (n = 255; n && REG8(BOX); n--) ;                // (the crash's pair)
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
        uint8_t *d = (uint8_t *)(BOX + 1u), three = 0;
        uint8_t k = n << 1;
        mus_p += k;
        if (practice) do {              // the same, and what the crash has now is only noted
            uint8_t v = *q++, side = k & 1u;
            if ((v & 0x90u) == 0x90u) {
                vols[(v >> 4 & 6u) | side] = v;
                if (crash && v >= 0xF0u) v = vols[side];        // (its volume is noise_step's)
                else if (crash && side && v >= 0xD0u) v = 0xDF;
                if (side) three = 0;
            } else if (side) {
                if (v & 0x80u) three = (v & 0x60u) == 0x40u;
                if (v >= 0xE0u) { noise_kind = v; if (crash) v = vols[1]; }
                else if (three) { tone_3[!(v & 0x80u)] = v; if (crash) v = vols[1]; }
            }
            *d++ = v;
        } while (--k);
        else do {
            uint8_t v = *q++;
            *d++ = v;
            if ((v & 0x90u) == 0x90u) vols[(v >> 4 & 6u) | (k & 1u)] = v;       // (k even: the left side)
        } while (--k);
        REG8(BOX) = n;
    }
    mus_frame++;
}
// the Game Boy's crash: 5461 steps a second, a step quieter every 2 / 64 s
void noise_start(void) {
    static const uint8_t on[] = { 0xFF, 0xDF, 0xFF, 0xC2, 0xFF, 0x01, 0xFF, 0xE7 };         // (96000 / 18)
    crash = 1;
    send(on, 4);
}
void noise_step(uint8_t f) {
    uint8_t q = ((uint16_t)f * 137u) >> 8, v[2];
    v[0] = v[1] = 0xF0u | ((q < 15u) ? q >> 1 : 15u);
    send(v, 1);
}
void noise_stop(void) {
    if (mus_on) {
        uint8_t v[14];
        v[0] = v[2] = v[4] = vols[0];
        v[1] = tone_3[0]; v[3] = tone_3[1]; v[5] = noise_kind;
        for (uint8_t i = 0; i < 8u; i++) v[6u + i] = vols[i];
        send(v, 7);
        crash = 0;
    } else { crash = 0; quiet(); }
}

// ---- the recordings: the main processor's two converters, a pair of bytes 12000 times a second. The micro DMA brings them from the ROM, at
// timer 1's pace: it costs a few hundredths of the time
static uint8_t sfx_i, sfx_n;            // the part, the recording (sfx_f: frames left of the part)
void dma_start(uint16_t at, uint16_t bank, uint16_t n);         // tools/lib.py
static void sfx_part(void) {
    const NgSfx __far *s = &ng_sfx[sfx_n];
    uint16_t n = s->n[sfx_i];
    dma_start(s->at[sfx_i], s->bank[sfx_i], n);
    sfx_f = n / 200u + 1u;
}
static void sfx_next(void) {
    if (!sfx_i && ng_sfx[sfx_n].n[1]) { sfx_i = 1; sfx_part(); return; }
    sfx_stop();
}
void sfx_play(uint8_t n, uint8_t vol) {
    (void)vol;
    sfx_stop();
    REG8(0x20) |= 0x82;
    sfx_n = n; sfx_i = 0;
    sfx_part();
    __asm__ volatile ("" ::: "memory");
    sfx_on = 1;
}
void sfx_stop(void) {
    sfx_on = 0;
    REG8(0x20) &= 0xFDu;                // (its timer too: else it is an interrupt every time)
    REG8(0x7C) = 0;
    REG16(0xA2) = 0x8080;               // silence
}
