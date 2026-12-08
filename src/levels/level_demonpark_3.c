#pragma bank 127
#include <gbdk/incbin.h>

// Columns 768.. of demonpark (read through demonpark_map's address)
// Rows 0..31 of each column are rows 32..63 of clutterfunk
INCBIN(demonpark_map_3, "levels/level_data/demonpark_3.bin")
INCBIN_EXTERN(demonpark_map_3)
