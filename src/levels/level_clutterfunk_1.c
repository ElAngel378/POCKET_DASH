#pragma bank 57
#include <gbdk/incbin.h>

// Columns 256.. of clutterfunk (read through clutterfunk_map's address)
// Rows 0..31 of each column are rows 32..63 of polargeist
INCBIN(clutterfunk_map_1, "levels/level_data/clutterfunk_1.bin")
INCBIN_EXTERN(clutterfunk_map_1)
