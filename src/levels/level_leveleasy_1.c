#pragma bank 87
#include <gbdk/incbin.h>

// Columns 256.. of leveleasy (read through leveleasy_map's address)
// Rows 0..31 of each column are rows 32..63 of stereomadness
INCBIN(leveleasy_map_1, "levels/level_data/leveleasy_1.bin")
INCBIN_EXTERN(leveleasy_map_1)
