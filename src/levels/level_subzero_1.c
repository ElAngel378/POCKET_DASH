#pragma bank 91
#include <gbdk/incbin.h>

// Columns 256.. of subzero (read through subzero_map's address)
// Rows 0..31 of each column are rows 32..63 of backontrack
INCBIN(subzero_map_1, "levels/level_data/subzero_1.bin")
INCBIN_EXTERN(subzero_map_1)
