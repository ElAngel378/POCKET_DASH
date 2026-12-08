#pragma bank 76
#include <gbdk/incbin.h>

// Columns 256.. of electromanadventures (read through electromanadventures_map's address)
// Rows 0..31 of each column are rows 32..63 of baseafterbase
INCBIN(electromanadventures_map_1, "levels/level_data/electromanadventures_1.bin")
INCBIN_EXTERN(electromanadventures_map_1)
