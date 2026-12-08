#pragma bank 124
#include <gbdk/incbin.h>

// Columns 0..255; the rest are in level_demonpark_1.c.. (next banks, same address)
// Rows 0..31 of each column are rows 32..63 of clutterfunk
INCBIN(demonpark_map, "levels/level_data/demonpark_0.bin")
INCBIN_EXTERN(demonpark_map)
