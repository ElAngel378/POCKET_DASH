#pragma bank 93
#include <gbdk/incbin.h>

// Columns 768.. of subzero (read through subzero_map's address)
// Rows 0..31 of each column are rows 32..63 of backontrack
INCBIN(subzero_map_3, "levels/level_data/subzero_3.bin")
INCBIN_EXTERN(subzero_map_3)
