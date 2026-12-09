#pragma bank 58
#include <gbdk/incbin.h>

// Columns 512.. of clutterfunk (read through clutterfunk_map's address)
// Rows 0..31 of each column are rows 32..63 of polargeist
INCBIN(clutterfunk_map_2, "levels/level_data/clutterfunk_2.bin")
INCBIN_EXTERN(clutterfunk_map_2)
