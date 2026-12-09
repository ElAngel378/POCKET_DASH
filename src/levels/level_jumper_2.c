#pragma bank 50
#include <gbdk/incbin.h>

// Columns 512.. of jumper (read through jumper_map's address)
// Rows 0..31 of each column are rows 32..63 of everymadness
INCBIN(jumper_map_2, "levels/level_data/jumper_2.bin")
INCBIN_EXTERN(jumper_map_2)
