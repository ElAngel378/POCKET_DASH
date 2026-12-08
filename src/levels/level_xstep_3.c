#pragma bank 55
#include <gbdk/incbin.h>

// Columns 768.. of xstep (read through xstep_map's address)
// Rows 0..31 of each column are rows 32..63 of dryout
INCBIN(xstep_map_3, "levels/level_data/xstep_3.bin")
INCBIN_EXTERN(xstep_map_3)
