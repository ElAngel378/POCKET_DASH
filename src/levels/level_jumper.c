#pragma bank 48
#include <gbdk/incbin.h>

// Columns 0..255; the rest are in level_jumper_1.c.. (next banks, same address)
// Rows 0..31 of each column are rows 32..63 of everymadness
INCBIN(jumper_map, "levels/level_data/jumper_0.bin")
INCBIN_EXTERN(jumper_map)
