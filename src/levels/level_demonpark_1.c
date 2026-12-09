#pragma bank 125
#include <gbdk/incbin.h>

// Columns 256.. of demonpark (read through demonpark_map's address)
// Rows 0..31 of each column are rows 32..63 of timemachine
INCBIN(demonpark_map_1, "levels/level_data/demonpark_1.bin")
INCBIN_EXTERN(demonpark_map_1)
