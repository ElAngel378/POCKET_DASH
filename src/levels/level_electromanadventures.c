#pragma bank 75
#include <gbdk/incbin.h>

// Columns 0..255; the rest are in level_electromanadventures_1.c.. (next banks, same address)
// Rows 0..31 of each column are rows 32..63 of baseafterbase
INCBIN(electromanadventures_map, "levels/level_data/electromanadventures_0.bin")
INCBIN_EXTERN(electromanadventures_map)
