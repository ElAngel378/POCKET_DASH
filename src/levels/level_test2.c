#pragma bank 132
#include <gbdk/incbin.h>

// Columns 0..255; the rest are in level_test2_1.c.. (next banks, same address)
// Rows 0..31 of each column are rows 32..63 of test
INCBIN(test2_map, "levels/level_data/test2_0.bin")
INCBIN_EXTERN(test2_map)
