#pragma bank 49
#include <gbdk/incbin.h>

// Columns 256.. of timemachine (read through timemachine_map's address)
// Rows 0..31 of each column are rows 32..63 of polargeist
INCBIN(timemachine_map_1, "levels/level_data/timemachine_1.bin")
INCBIN_EXTERN(timemachine_map_1)
