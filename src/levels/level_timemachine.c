#pragma bank 48
#include <gbdk/incbin.h>

// Columns 0..255; the rest are in level_timemachine_1.c.. (next banks, same address)
// Rows 0..31 of each column are rows 32..63 of polargeist
INCBIN(timemachine_map, "levels/level_data/timemachine_0.bin")
INCBIN_EXTERN(timemachine_map)
