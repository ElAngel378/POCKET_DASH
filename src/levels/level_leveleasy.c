#pragma bank 86
#include <gbdk/incbin.h>

// Columns 0..255; the rest are in level_leveleasy_1.c.. (next banks, same address)
// Rows 0..31 of each column are rows 32..63 of stereomadness
INCBIN(leveleasy_map, "levels/level_data/leveleasy_0.bin")
INCBIN_EXTERN(leveleasy_map)
