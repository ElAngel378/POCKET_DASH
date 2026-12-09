#pragma bank 51
#include <gbdk/incbin.h>

// Columns 768.. of jumper (read through jumper_map's address)
// Rows 0..31 of each column are rows 32..63 of everymadness
INCBIN(jumper_map_3, "levels/level_data/jumper_3.bin")
INCBIN_EXTERN(jumper_map_3)
