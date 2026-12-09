#pragma bank 133
#include <gbdk/incbin.h>

// Columns 256.. of test2 (read through test2_map's address)
// Rows 0..31 of each column are rows 32..63 of test
INCBIN(test2_map_1, "levels/level_data/test2_1.bin")
INCBIN_EXTERN(test2_map_1)
