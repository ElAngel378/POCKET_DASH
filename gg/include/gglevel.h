#ifndef GGLEVEL_H
#define GGLEVEL_H
#include <stdint.h>
// A converted level (gg/tools/convert.py): ROM banks and addresses, all read through slot 2 (0x8000)
typedef struct {
    uint16_t w;             // metatile columns
    uint8_t top;            // first map row used
    uint16_t rec_cols;      // camera columns with an upload count
    uint8_t n_logic;
    uint8_t b_tiles, b_sets, b_vmap, b_map, b_obj, b_rec, b_pal, b_misc;
    const uint16_t *recn;   // by camera column: records up to it
    const uint8_t *cset;    // by column: metatile set
    const uint8_t *logic;   // touchable objects: x, y, id, 0
    const uint8_t *beats;   // frame, code
    const uint8_t *coltab;  // 256 collision types
    const uint16_t *palx;   // camera x of each colour step
} GgLevel;
typedef struct { uint8_t bank, loop_bank; uint16_t loop; } GgSong;
extern const GgLevel gg_levels[];
extern const GgSong gg_songs[];
extern const uint8_t gg_player_bank;
#endif
