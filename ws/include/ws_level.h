#ifndef WS_LEVEL_H
#define WS_LEVEL_H
#include <stdint.h>
#include <wonderful.h>
// A converted level (ws/tools/convert.py). `bank` is in the first ROM window (0x20000) while it plays: the addresses
// from recn on are in it. Everything else is read through the second (0x30000).
typedef struct {
    uint8_t bank, b_rec, b_cells;
    uint8_t top;            // first map row used
    uint8_t n_logic;
    uint8_t song;           // ws_songs, 255: none
    uint8_t flags;          // the game's level flags (player.h: LEVEL_MAX_FALL_7, ...)
    uint8_t saws;           // the level has saws: only then their metatile ids are saws (player.c saw_on)
    uint8_t n_swap;
    uint16_t w;             // metatile columns
    uint16_t end_x;         // the camera's last x
    uint16_t rec_cols;      // camera columns with an upload count
    uint16_t rec, cells;    // tiles to load; 4 screen words a cell
    uint16_t recn;          // by camera column: records up to it
    uint16_t logic;         // touchable objects: x, y, id, 0
    uint16_t beats;         // frame, code
    uint16_t coltab;        // 256 collision types
    uint16_t swaps;         // cells with a second look, by column
    uint16_t vcol, mcol;    // by column: address, bank of its cells (from row `top` on, x 8), of its collision ids (row 0)
    uint16_t obj, deco;     // what is drawn, by x: what the player uses, decorations
    uint16_t pal;           // colour steps (PAL_STEP bytes): camera x, 16 colours, where the ground's 16 are
} WsLevel;
typedef struct { uint8_t kind, k; uint16_t to, from; uint8_t bank, pad; uint16_t n; } WsRec;    // 10 bytes
typedef struct { uint16_t c; uint8_t r, kind; uint16_t look[2][4]; } WsSwap;    // kind 0: fades, 1: brick
typedef struct { uint16_t x, y, states, kind; } WsObj;
typedef struct { uint8_t bank, pad; uint16_t loop, first; } WsSong;    // its notes, from a bank's start; its samples: ws_samples from first on
typedef struct { uint16_t start, end, loop; uint8_t bank, pad; } WsSample;
typedef struct { uint16_t at, bank; } WsCol;
typedef struct { uint16_t at; uint8_t bank, pad; } WsIcon;              // its pictures, 128 bytes each: 48 of the cube, 24 of the mini cube
typedef struct { uint8_t x, y, tile; } WsButton;
extern const WsIcon __far ws_icons[];
extern const WsButton __far ws_buttons[];                               // the title's big buttons, tile by tile
extern const WsSample __far ws_sfx[];                                   // the recordings: play, quit, level complete
extern const uint8_t ws_button_n, ws_title_bank, ws_over_bank;
extern const uint16_t ws_title_addr, ws_over_addr;                      // the title's sky and buttons; the art over a level (looks.py)
extern const uint8_t __far ws_fur_song[];                               // the Game Boy's songs by number: ws_songs, 255: none
extern const uint8_t __far ws_music_id[];                               // those there are
extern const WsLevel __far ws_levels[];
extern const WsSong __far ws_songs[];
extern const WsSample __far ws_samples[];
extern const uint8_t ws_level_count, ws_player_bank, ws_start_bank;
extern const uint8_t ws_end_bank;
extern const uint16_t ws_end_addr;
extern const uint16_t ws_start_addr, ws_start_len;
extern const uint8_t ws_sky_bank;
extern const uint16_t ws_sky_addr;                      // the background's map, 32 x 32, and mirrored
extern const uint16_t __far ws_spr_pal[16];             // the player's
extern const uint16_t __far ws_obj_pal[48];             // the objects' three

#define SCREEN_W 224u
#define PLAYER_X 64u                    // the player's place on the screen (the GBC: 32 of 160). convert.py has it too
#define WALL_X (PLAYER_X + 112)         // the end wall's edge, once the camera stands
#define MIRROR_X (SCREEN_W - PLAYER_X - 16u)
#define SKY_N 87u                       // the background's tiles, the last ones
#define SKY_AT (1024u - SKY_N)
#define FIX_AT 4u                       // tiles every level keeps loaded, behind the player's 4
#define FIX_PERCENT 10u                 // 0..9: digits
#define FIX_LETTERS 11u                 // A T E M P
#define FIX_DEATH 16u                   // 8
#define FIX_CHECK 24u                   // 4
#define FIX_END 28u                     // the end wall's glow: 3 x 2, particles

// memory (the hardware's tables; ws/tools/build.py checks that the program's data end before them)
#define WAVES    0x1BC0u                // 64 bytes: the 4 channels' waveforms
#define SPR_TAB0 0x1C00u                // two sprite tables that take turns, 128 x 4 bytes
#define SPR_TAB1 0x1E00u
#define MAP1     0x2000u                // screen 1: the moving background
#define MAP2     0x2800u                // screen 2: the level
#define TILES    0x4000u
#define PAL_STEP 36u
#define PALETTES 0xFE00u
#define ROM0(a) ((const void __far *)MK_FP(0x2000, (uint16_t)(a)))
#define ROM1(a) ((const void __far *)MK_FP(0x3000, (uint16_t)(a)))
// (memory: the compiler must not move reads of the ROM across the switch)
#define BANK_SET(p, b) do { __asm__ volatile ("" ::: "memory"); outportb((p), (b)); __asm__ volatile ("" ::: "memory"); } while (0)
#define BANK0(b) BANK_SET(0xC2, b)
#define BANK1(b) BANK_SET(0xC3, b)
#endif
