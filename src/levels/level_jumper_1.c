#pragma bank 49
#include <gbdk/incbin.h>

// Columns 256.. of jumper (read through jumper_map's address)
// Rows 0..31 of each column are rows 32..63 of everymadness
INCBIN(jumper_map_1, "levels/level_data/jumper_1.bin")
INCBIN_EXTERN(jumper_map_1)
