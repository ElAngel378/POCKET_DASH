#pragma bank 11
// Master System only: the level select in the wider picture (for shim.c, whose bank is full)
#include <gbdk/platform.h>
#include <stdint.h>
#include <string.h>
#ifdef SMS
// A row of the name table, before it is sent: the buttons and corners (3 cells each side) of the rows that stand
// still go to the picture's edges, columns 1..3 and 29..31; the sky (column 0's word) where they were
void wide_row(uint8_t *row, uint8_t y) BANKED {
    uint8_t still = y < 3u || y >= 15u;
    if (still) { memcpy(row + 2, row + 12, 6); memcpy(row + 58, row + 46, 6); }
    uint8_t a = still ? 8u : 2u, b = still ? 46u : 52u, n = still ? 10u : 12u;
    for (uint8_t i = 0; i < n; i += 2u) {
        row[a + i] = row[0]; row[a + i + 1u] = row[1];
        if (i < 10u || !still) { row[b + i] = row[0]; row[b + i + 1u] = row[1]; }
    }
    if (still) { row[56] = row[0]; row[57] = row[1]; }
}
void wide_arrows(uint8_t *q) BANKED {   // the first 8 sprites: x and tile
    for (uint8_t i = 8; i; i--, q += 2) {
        if (*q == 56u) *q = 16;
        else if (*q == 192u) *q = 240;
    }
}
#endif
