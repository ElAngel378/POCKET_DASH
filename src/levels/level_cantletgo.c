#pragma bank 34
#include <gbdk/incbin.h>

// Columns 0..255; the rest are in level_cantletgo_1.c.. (next banks, same address)
// Rows 0..31 of each column are rows 32..63 of cycles
INCBIN(cantletgo_map, "levels/level_data/cantletgo_0.bin")
INCBIN_EXTERN(cantletgo_map)
