#pragma bank 88
#include <gbdk/incbin.h>

// Columns 512.. of leveleasy (read through leveleasy_map's address)
// Rows 0..31 of each column are rows 32..63 of stereomadness
INCBIN(leveleasy_map_2, "levels/level_data/leveleasy_2.bin")
INCBIN_EXTERN(leveleasy_map_2)
