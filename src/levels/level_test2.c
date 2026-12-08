#pragma bank 132
#include <gbdk/incbin.h>

// Rows 0..31 of each column are rows 32..63 of test
INCBIN(test2_map, "levels/level_data/test2_0.bin")
INCBIN_EXTERN(test2_map)
