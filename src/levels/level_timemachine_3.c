#pragma bank 51
#include <gbdk/incbin.h>

// Columns 768.. of timemachine (read through timemachine_map's address)
// Rows 0..31 of each column are rows 32..63 of polargeist
INCBIN(timemachine_map_3, "levels/level_data/timemachine_3.bin")
INCBIN_EXTERN(timemachine_map_3)
