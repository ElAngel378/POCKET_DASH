#pragma bank 30
#include <gbdk/incbin.h>

// Columns 0..255; the rest are in level_stereomadness_1.c.. (next banks, same address)
// Rows 0..31 of each column are rows 32..63 of leveleasy
INCBIN(stereomadness_map, "levels/level_data/stereomadness_0.bin")
INCBIN_EXTERN(stereomadness_map)
