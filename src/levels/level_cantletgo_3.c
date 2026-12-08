#pragma bank 33
#include <gbdk/incbin.h>

// Columns 768.. of cantletgo (read through cantletgo_map's address)
// Rows 0..31 of each column are rows 32..63 of cycles
INCBIN(cantletgo_map_3, "levels/level_data/cantletgo_3.bin")
INCBIN_EXTERN(cantletgo_map_3)
