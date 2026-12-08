#pragma bank 52
#include <gbdk/incbin.h>

// Columns 0..255; the rest are in level_xstep_1.c.. (next banks, same address)
// Rows 0..31 of each column are rows 32..63 of dryout
INCBIN(xstep_map, "levels/level_data/xstep_0.bin")
INCBIN_EXTERN(xstep_map)
