// The save: the Game Boy's battery RAM (1.1 KB), kept in the cartridge's flash. Two blocks of 8 KB at the end of the first chip, 6 copies
// each, written one after the other; the newest good one counts. A block is only wiped when the other one is full, so there is always a
// good copy, also when the console is switched off in the middle. Only what the game shows as saved is written: when a screen changes.
#include "play.h"
#define SAVE_SIZE 0x480u                // the progress, the settings and the records
#define SAVE_PAGES 5u                   // of 256 bytes
#define SAVES 12u
#define SAVE_AREA 0x1F8000ul            // in the chip: blocks 32 and 33
#define SAVE_BLOCK 32u
#define MARK 0x4450u
uint8_t save_buf[SAVE_PAGES * 256u] __attribute__((aligned(4)));     // a copy as it is written: mark, count, sum (4), the save (ngpc/menu/menu.h)
#define COUNT (((uint16_t *)save_buf)[1])
static uint8_t at = SAVES - 1u;         // the newest copy
static uint32_t was;                    // its sum
uint16_t save_bad;                      // copies that did not work (for the tests)

uint8_t flash_write(uint16_t to, const void *from);     // 256 bytes. 0: done (tools/build.py, the BIOS's)
uint8_t flash_erase(uint8_t block);

static const uint8_t __far *slot(uint8_t i) {
    return (const uint8_t __far *)MK_FP(0x3F, 0x8000u + ((i >= 6u) ? 0x2000u : 0) + (i % 6u) * (SAVE_PAGES * 256u));
}
static uint32_t sum(const uint8_t __far *p) {
    uint16_t a = 1, b = MARK;
    for (uint16_t i = 0; i < SAVE_SIZE; i++) { a += p[i]; b += a; b = b << 1 | b >> 15; }
    return (uint32_t)b << 16 | a;
}
#define HERE ((const uint8_t __far *)MK_FP(0, save_buf + 8))
static uint8_t good(uint8_t i) {
    const uint16_t __far *p = (const uint16_t __far *)slot(i);
    return p[0] == MARK && *(const uint32_t __far *)(p + 2) == sum((const uint8_t __far *)(p + 4));
}
void save_load(void) {
    uint8_t any = 0;
    for (uint8_t i = 0; i < SAVES; i++) {
        if (!good(i)) continue;
        uint16_t c = ((const uint16_t __far *)slot(i))[1];
        if (any && (int16_t)(c - COUNT) < 0) continue;
        COUNT = c;
        at = i;
        any = 1;
    }
    const uint8_t __far *p = slot(at) + 8;
    for (uint16_t i = 0; i < SAVE_SIZE; i++) save_buf[8u + i] = any ? p[i] : 0;
    was = sum(HERE);
}
void save_flush(void) {
    uint32_t s = sum(HERE);
    if (s == was) return;
    ((uint16_t *)save_buf)[0] = MARK;
    COUNT++;
    ((uint32_t *)save_buf)[1] = s;
    for (uint8_t tries = 0; tries < SAVES; tries++) {
        if (++at >= SAVES) at = 0;
        const uint8_t __far *p = slot(at);
        if (at % 6u == 0) flash_erase(SAVE_BLOCK + at / 6u);
        else {
            uint8_t blank = 1;
            for (uint16_t i = 0; i < SAVE_PAGES * 256u; i++) if (p[i] != 0xFFu) { blank = 0; break; }
            if (!blank) continue;
        }
        for (uint8_t i = 0; i < SAVE_PAGES; i++) flash_write(FP_OFF(p) + ((uint16_t)i << 8), save_buf + ((uint16_t)i << 8));
        if (good(at)) { was = s; return; }
        save_bad++;
    }
}
