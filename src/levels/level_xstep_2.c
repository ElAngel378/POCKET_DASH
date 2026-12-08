#pragma bank 54
#include <gbdk/incbin.h>

// Columns 512.. of xstep (read through xstep_map's address)
// Rows 0..31 of each column are rows 32..63 of dryout
INCBIN(xstep_map_2, "levels/level_data/xstep_2.bin")
INCBIN_EXTERN(xstep_map_2)
