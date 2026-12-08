#pragma bank 90
#include <gbdk/incbin.h>

// Columns 0..255; the rest are in level_subzero_1.c.. (next banks, same address)
// Rows 0..31 of each column are rows 32..63 of backontrack
INCBIN(subzero_map, "levels/level_data/subzero_0.bin")
INCBIN_EXTERN(subzero_map)
