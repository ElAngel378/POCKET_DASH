#pragma bank 59
#include <gbdk/incbin.h>

// Columns 768.. of clutterfunk (read through clutterfunk_map's address)
// Rows 0..31 of each column are rows 32..63 of polargeist
INCBIN(clutterfunk_map_3, "levels/level_data/clutterfunk_3.bin")
INCBIN_EXTERN(clutterfunk_map_3)
