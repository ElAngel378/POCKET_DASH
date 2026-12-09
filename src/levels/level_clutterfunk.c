#pragma bank 56
#include <gbdk/incbin.h>

// Columns 0..255; the rest are in level_clutterfunk_1.c.. (next banks, same address)
// Rows 0..31 of each column are rows 32..63 of polargeist
INCBIN(clutterfunk_map, "levels/level_data/clutterfunk_0.bin")
INCBIN_EXTERN(clutterfunk_map)
