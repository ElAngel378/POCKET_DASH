#ifndef GGLEVEL_H
#define GGLEVEL_H
#include <stdint.h>
// A converted level (gg/tools/convert.py): ROM banks and addresses, all read through slot 2 (0x8000)
typedef struct Swap { uint16_t c; uint8_t r, kind; uint16_t look[2][4]; } Swap;    // kind 0: fades, 1: brick
typedef struct {
    uint8_t b_obj;          // (first: draw_objects reads it)
    uint8_t b_rec, b_misc, b_idx;
    uint8_t top;            // first map row used
    uint8_t n_logic;
    uint8_t song;           // gg_songs, 255: none
    uint8_t sky;            // the sky's colour in palette 0
    uint8_t flags;          // the game's level flags (player.h: LEVEL_MAX_FALL_7, ...)
    uint8_t saws;           // the level has saws: only then their metatile ids are saws (player.c saw_on)
    uint8_t n_swap;         // swaps
    uint8_t acc1, acc2;     // colours (0..31, 0: none) that are the player's primary (besides 5), secondary + sky
    uint16_t w;             // metatile columns
    uint16_t rec_cols;      // camera columns with an upload count
    const uint8_t *obj;     // b_obj: what is drawn, by x: portals, orbs, pads, coins
    const uint8_t *deco;    // b_obj: decorations
    const uint8_t *rec;     // b_rec: tiles to load
    // b_misc
    const uint16_t *recn;   // by camera column: records up to it
    const uint8_t *logic;   // touchable objects: x, y, id, 0
    const uint8_t *beats;   // frame, code
    const uint8_t *coltab;  // 256 collision types
    const struct Swap *swaps;   // cells with a second look (fading objects, bricks), by column
    const uint8_t *endt;    // the sprite tiles of the end wall's glow and particles: 14 x 4 flips
    // b_idx
    const uint8_t *vcol;    // by column, 4 bytes: address of its metatiles (row 0), bank, set
    const uint8_t *mcol;    // by column, 4 bytes: address of its collision ids (row 0), bank, 0
    const uint8_t *pal;     // colour steps, 5 bytes: camera x, address, bank
} GgLevel;
typedef struct { uint8_t bank; const uint8_t *p; uint8_t loop_bank; const uint8_t *loop; } GgSong;
extern const GgLevel gg_levels[];
extern const GgSong gg_songs[];
extern const uint8_t gg_player_bank, gg_sets_bank, gg_end_bank, gg_sky_bank, gg_level_count, gg_title_bank, gg_icon_bank, gg_beats_bank;
extern const uint8_t *const gg_beats;
#endif
