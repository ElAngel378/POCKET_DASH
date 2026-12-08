#pragma bank 126
#include <gbdk/incbin.h>

// Columns 512.. of demonpark (read through demonpark_map's address)
// Rows 0..31 of each column are rows 32..63 of clutterfunk
INCBIN(demonpark_map_2, "levels/level_data/demonpark_2.bin")
INCBIN_EXTERN(demonpark_map_2)
