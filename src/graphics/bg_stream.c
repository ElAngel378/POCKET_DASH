#pragma bank 255

// Background tile streaming (phase 1 of the 1.6 work). Each level has its own tiles; every map
// column has records "tile T into BG slot S" (tools/bg_stream.py), applied before the column is
// drawn: the metatile quarters showing T are pointed at S in mt_ram, and T is uploaded (display
// off: at once; else queued, and the VBlank handler copies it). The build assigns the slots so
// that a tile is never replaced while a column of the VRAM ring shows it.

#include <gb/gb.h>
#include <stdint.h>
#include "bg_stream.h"
#include "player.h"
#include "furplayer.h"
#include "bg_stream_tables.h"
#include "bg_parallax.h"
#include "settings.h"
#include "sgb.h"
#include "collision.h"
#define BKG_MT_H 16

#define SPIN_GROUP 6                    // tools/bg_stream.py: a list's copies at most
#define BS_QUEUE 16                     // a power of 2
static uint8_t bs_q_slot[BS_QUEUE];
static uint16_t bs_q_tile[BS_QUEUE];
static uint8_t bs_q_head;
uint8_t bs_q_n;                         // queued tiles (gameplay.c calls bg_stream_feed while any)

// Spinning objects and the saws that share cells with others (CGB): their tiles have slots next to
// each other, a block at a time; each step copies every block's next frame by GDMA in VBlank
// (bg_parallax_phases.c), together with the shared saw tiles (mt_renderer.c saw_anim_request), so
// that all of them turn together. Which blocks turn depends on the column: a list of stretches
// (tools/bg_stream.py write), per stretch its blocks' number, the next one's first column, the blocks
uint8_t bs_spin_n;                      // 1: the level has such tiles (0: none, DMG)
uint16_t bs_spin_tile;                  // the stretch's address in ROM (DMG: bs_bold_add, bg_stream.h)
uint8_t bs_spin_frame;                  // (DMG: bs_bold_n)
uint8_t bs_spin_pos;                    // the step's next group of blocks (0xFF: all done)
static uint16_t bs_spin_next;           // the next stretch's first column

uint8_t fade_n;                     // 0: a level without them, nothing here runs
uint8_t fade_first;               // bg_stream.h
uint16_t fade_on;                   // (bg_stream.h) ring slots (map column & 15) drawn faded, a bit each
uint16_t fade_any;                  // (bg_stream.h) ring slots that may hold a fading cell
uint16_t fade_unknown;              // (bg_stream.h) ring slots whose fading cells may be at either look
volatile uint8_t bg_fj_n;           // the cell job (fade_cells_copy): cells left
uint8_t bg_fj_x, bg_fj_start;       // its map column; its first entry in mj_out

volatile uint8_t bs_up_i, bs_up_n;
uint8_t bs_up_slot[BS_UP_MAX];
uint8_t bs_up_buf[BS_UP_MAX * 16];

static uint8_t bs_level = 0xFF;         // BS_LEVEL_COUNT and up: no stream
static uint8_t bs_bank, bs_dmg, bs_rev;
static uint16_t bs_pool;                // the level's tiles
static uint8_t bs_tables_ok;            // the metatile tables already point at this level's slots
static uint16_t bs_tile_base;           // the level's first tile in the tile space (see tile_of)
static const uint8_t *bs_rp;            // the next record bytes in ROM (bank bs_bank)
uint16_t bs_col = 0xFFFF;               // the next column with records (0xFFFF: none)
static uint16_t bs_reached;             // the last column asked for (+1; 0: none)
static uint16_t bs_resume;              // bs_reached before the last reset
static uint8_t bs_left;                 // column bs_col's records still to apply (0: not begun)

// VRAM address of BG tile slot (BG tiles 0..127 are at 0x9000, 128..255 at 0x8800)
#define BG_TILE_ADDR(slot) ((uint8_t *)((((slot) < 128u) ? 0x9000u : 0x8000u) + ((uint16_t)(slot) << 4)))

// All levels' tiles are one space of 16 byte tiles over consecutive banks from BS_TILE_BANK (1024
// tiles a bank), so a level can have any number of them. DMG: the tiles, then the same tiles
// mirrored; CGB mirrors with the X flip attribute
// (CGB: a tile for a VRAM bank 1 slot has its top bit set, tools/bg_stream.py BANK1_SLOTS)
static uint16_t tile_of(uint16_t t) {
    t &= 0x0FFFu;   // (the VRAM bank bit, STRIPE_BIT, STRIPE_C2, STRIPE_FULL)
    uint16_t g = bs_tile_base + (bs_rev ? bs_pool + t : t);
    if (bs_dmg && t < bs_bold_n) g += bs_bold_add;
    return g;
}

// DMG: the pool's first tiles come from their copies with thicker spike borders (BOLD SPIKES)
static void bold_set(void) {
    bs_bold_n = 0;
    if (sgb_present) { bs_tile_base = bs_sgb_first[bs_level]; return; }   // (the SGB's own versions)
    if (setting_bold_spikes) bs_bold_n = bs_bold_count[bs_level];
    bs_bold_add = bs_bold_first[bs_level] - bs_tile_base;
    if (bs_rev) bs_bold_add += bs_bold_count[bs_level] - bs_pool;
}

#define TILE_BANK(g) ((uint8_t)(BS_TILE_BANK + ((g) >> 10)))
#define TILE_ADDR(g) ((const uint8_t *)(0x4000u + (((g) & 1023u) << 4)))

// Display off: runs of tiles going to consecutive slots, copied in one go
static uint8_t run_slot, run_n;
static uint16_t run_tile;
// STRIPES setting (CGB): a tile whose record has bit 14 (tools/bg_stream.py STRIPE_BIT) gets
// Famidash's stripes: colour 0 on the odd pixel columns becomes the darker sky, colour 1 (bit 13,
// STRIPE_C2: colour 2); only where the sky is outside the objects: the tile's mask, a byte a row
// (bs_mask_first: 8 bytes a pool tile, in one bank)
#define STRIPED(t) (((t) & 0x4000u) && setting_bg_stripes)
static void stripe_tiles(uint8_t *p, uint8_t n, uint16_t t) {
    uint8_t c2 = (t & 0x2000u) ? 1u : 0u;
    if (t & 0x1000u) {   // (STRIPE_FULL: on all its sky, no mask to read)
        for (uint16_t r = (uint16_t)n << 3; r; r--, p += 2) p[c2] |= (uint8_t)(~(p[0] | p[1]) & 0x55u);
        return;
    }
    uint16_t at = (uint16_t)((t & 0x0FFFu) << 3);         // the first tile's mask, bytes from the base
    uint16_t base = bs_mask_first[bs_level];    // (not a static: stack headroom)
    uint8_t m[8];
    for (; n; n--, at += 8u) {
        fur_copy_banked(m, TILE_ADDR(base) + at, 8, TILE_BANK(base));
        for (uint8_t r = 0; r < 8u; r++, p += 2) p[c2] |= (uint8_t)(~(p[0] | p[1]) & m[r]);
    }
}

static void run_flush(void) {
    // nothing to copy: leave VRAM bank alone (run_tile is the last run's, maybe a bank 1 one; this
    // runs every column, and gameplay's tile loads expect bank 0)
    if (!run_n) return;
    uint8_t s = run_slot;
    uint16_t g = tile_of(run_tile);
    if (!bs_dmg) VBK_REG = (run_tile & 0x8000u) ? 1u : 0u;
    while (run_n) {
        uint16_t k = 1024u - (g & 1023u);     // up to the end of the bank
        if (k > run_n) k = run_n;
        vram_copy_banked(BG_TILE_ADDR(s), TILE_ADDR(g), k << 4, TILE_BANK(g));
        // (display off; the run's tiles from here: its first + those done)
        if (STRIPED(run_tile)) stripe_tiles(BG_TILE_ADDR(s), (uint8_t)k, (uint16_t)(run_tile + (uint8_t)(s - run_slot)));
        s += (uint8_t)k;
        g += k;
        run_n -= (uint8_t)k;
    }
    if (!bs_dmg) VBK_REG = 0;
}
static void run_add(uint8_t s, uint16_t t) {
    // (slots 127 and 128 are not next to each other in VRAM: 0x97F0, 0x8800)
    // (the tile's top bit: its VRAM bank, the same for the whole run)
    if (run_n && s == (uint8_t)(run_slot + run_n) && t == run_tile + run_n && s != 128u && run_n < 255u) {
        run_n++;
        return;
    }
    run_flush();
    run_slot = s;
    run_tile = t;
    run_n = 1;
}

void bg_stream_reset(uint8_t level, uint8_t reversed, uint8_t tables_kept) BANKED {
    bs_resume = (level == bs_level) ? bs_reached : 0;
    // the tables only hold all of this level's slots once every record was applied
    tables_kept = (uint8_t)(tables_kept && level == bs_level && bs_col == 0xFFFFu);
    bs_level = level;
    bs_up_n = 0;
    bs_up_i = 0;
    bs_q_n = 0;
    bs_left = 0;
    bs_col = 0xFFFF;
    bs_reached = 0;
    bs_spin_n = 0;
    fade_n = 0;
    fade_on = 0;
    fade_reset_view();
    if (level >= BS_LEVEL_COUNT) return;
    fade_first = bs_fade[level << 1];
    fade_n = bs_fade[(level << 1) + 1u];
    bs_dmg = (_cpu != CGB_TYPE);
    if (!bs_dmg) {
        bs_spin_n = bs_spin_count[level];
        if (bs_spin_n) {
            bs_spin_tile = (uint16_t)TILE_ADDR(bs_spin_first[level]);
            fur_copy_banked(&bs_spin_next, (const uint8_t *)bs_spin_tile + 1, 2, TILE_BANK(bs_spin_first[level]));
            bs_spin_pos = 0;
        }
    }
    bs_rev = bs_dmg ? reversed : 0;
    uint8_t k = (uint8_t)((level << 1) | bs_dmg);
    bs_bank = bs_banks[level];
    bs_tile_base = bs_tile_first[k];
    // pool size (16 bits), flags, the first column with records (16 bits)
    uint8_t hdr[5];
    fur_copy_banked(hdr, bs_recs[k], 5, bs_bank);
    bs_rp = bs_recs[k] + 5;
    bs_pool = hdr[0] | ((uint16_t)hdr[1] << 8);
    // the same level again (respawn, mirror portal) with tiles that are each loaded once: the
    // tables are this level's already, only the tiles are uploaded again
    bs_tables_ok = (uint8_t)(tables_kept && (hdr[2] & 1u));
    bs_col = hdr[3] | ((uint16_t)hdr[4] << 8);
    if (bs_dmg) bold_set();
}

// bs_apply's tiles (bsu_out, bsu_m of them; the queue has room) to the end of the queue. In C it
// took as long as the records themselves
static void enqueue_out(void) __naked {
    __asm
        ld      a, (_bsu_m)
        or      a, a
        ret     Z
        ld      b, a
        ld      hl, #_bs_q_n
        ld      a, (_bs_q_head)
        add     a, (hl)
        ld      c, a                    ; c = the place (& 15)
        ld      a, (hl)
        add     a, b
        ld      (hl), a
        ld      hl, #_bsu_out
    1$:
        ld      a, c
        and     a, #15
        add     a, #<_bs_q_slot
        ld      e, a
        ld      a, #0
        adc     a, #>_bs_q_slot
        ld      d, a
        ld      a, (hl+)
        ld      (de), a
        ld      a, c
        and     a, #15
        add     a, a
        add     a, #<_bs_q_tile
        ld      e, a
        ld      a, #0
        adc     a, #>_bs_q_tile
        ld      d, a
        ld      a, (hl+)
        ld      (de), a
        inc     de
        ld      a, (hl+)
        ld      (de), a
        inc     c
        dec     b
        jr      NZ, 1$
        ret
    __endasm;
}

// Display off, far ahead of the stream (a practice checkpoint, a reload from column 0): the saved
// stream state nearest before `col` (tools/bg_stream.py snapshot_bytes: every slot's tile and the
// quarters pointing at it, the palettes), then the records from there, instead of every record from
// column 0 (that took up to ~1 s with the display off at the end of a long level)
static void bs_skip(uint16_t col) {
    uint8_t k = (uint8_t)((bs_level << 1) | bs_dmg);
    uint8_t n = bs_skip_n[k], lb = bs_banks[bs_level];
    const BsSkip *p = bs_skips[k];
    BsSkip best;               // (one on the stack: the nearest so far, read again at the end)
    const BsSkip *at = 0;
    for (; n; n--, p++) {
        fur_copy_banked(&best, p, sizeof(BsSkip), lb);
        if (best.k > col) break;
        if (best.k >= bs_col) at = p;
    }
    if (!at) return;
    bs_left = 0;
    fur_copy_banked(&best, at, sizeof(BsSkip), lb);
    const uint8_t *src = best.sp;
    for (;;) {
        uint8_t m;
        fur_copy_banked(&m, src, 1, best.sbank);
        src++;
        if (!m) break;
        while (m) {
            uint8_t j = (m > BSU_MAX) ? BSU_MAX : m;
            m -= j;
            bsu_bank = best.sbank;
            bsu_src = src;
            bsu_n = j;
            bs_apply();
            src = bsu_src;
            const uint8_t *o = bsu_out;
            for (j = bsu_m; j; j--, o += 3) run_add(o[0], o[1] | ((uint16_t)o[2] << 8));
        }
    }
    bs_rp = best.rp;
    bs_bank = best.rbank;
    bs_col = best.col;
    bsu_bank = bs_bank;
}

// Column `col` starts another stretch: its blocks from now on. A copy still waiting is dropped, the
// old stretch's slots may take other tiles from this column on
static void spin_stretch(uint16_t col) {
    uint8_t hdr[3], b = TILE_BANK(bs_spin_first[bs_level]);
    const uint8_t *p = (const uint8_t *)bs_spin_tile;
    fur_copy_banked(hdr, p, 3, b);
    do {
        p += 3u + (uint16_t)hdr[0] * 3u;
        fur_copy_banked(hdr, p, 3, b);
        bs_spin_next = hdr[1] | ((uint16_t)hdr[2] << 8);
    } while (col >= bs_spin_next);
    bs_spin_tile = (uint16_t)p;
    if (!bg_saw_vbk) bg_saw_pending = 0;
    bs_spin_pos = 0;
}

void bg_stream_to(uint16_t col) BANKED {
    if (bs_level >= BS_LEVEL_COUNT) return;
    if (col >= bs_reached) bs_reached = col + 1u;
    if (bs_spin_n && col >= bs_spin_next) spin_stretch(col);
    uint8_t off = !(LCDC_REG & LCDCF_ON);
    uint8_t vbk = VBK_REG;   // CGB: the column flush leaves VRAM bank 1 (attributes) selected
    if (off && !bs_dmg) VBK_REG = 0;
    bsu_bank = bs_bank;
    bsu_skip = bs_tables_ok;
    // DMG, display off: bs_apply copies the tiles itself (CGB: VRAM bank 0 and HDMA, below)
    bsu_copy = (uint8_t)(off && bs_dmg);
    bsu_base = bs_tile_base + (bs_rev ? bs_pool : 0u);
    bsu_tbank = BS_TILE_BANK;
    if (off && bs_skip_n[(uint8_t)((bs_level << 1) | bs_dmg)]) bs_skip(col);
    while (bs_col <= col) {
        // n, the n records (bs_apply: the metatile quarters; here the tiles), the next column
        if (!bs_left) {
            fur_copy_banked(&bs_left, bs_rp, 1, bs_bank);
            bs_rp++;
        }
        while (bs_left) {
            // (display on: no room for their tiles, the rest next frame. Waiting for the VBlank
            // handler to make room stopped the game for up to 3 frames)
            if (!off && bs_q_n > BS_QUEUE - BSU_MAX) return;
            uint8_t k = (bs_left > BSU_MAX) ? BSU_MAX : bs_left;
            bs_left -= k;
            bsu_src = bs_rp;
            bsu_n = k;
            bs_apply();
            bs_rp = bsu_src;
            if (!off) {
                enqueue_out();
                if (bs_left && LY_REG >= 96u) return;   // the frame is nearly full
                continue;
            }
            const uint8_t *o = bsu_out;
            for (k = bsu_m; k; k--, o += 3) run_add(o[0], o[1] | ((uint16_t)o[2] << 8));
        }
        fur_copy_banked(&bs_col, bs_rp, 2, bs_bank);
        bs_rp += 2;
        if (bs_col == 0xFFFEu) {
            // the records go on at the start of another bank (tools/bg_stream.py: a level with
            // more than a bank of them)
            fur_copy_banked(&bs_bank, bs_rp, 1, bs_bank);
            bsu_bank = bs_bank;
            bs_rp = (const uint8_t *)0x4000;
            fur_copy_banked(&bs_col, bs_rp, 2, bs_bank);
            bs_rp += 2;
        }
    }
    run_flush();
    // display off: the spinning tiles too (their records only point the cells at them)
    if (off && bs_spin_n) {
        bs_spin_pos = 0;
        while (bg_stream_spin(0)) saw_gdma();
    }
    if (off && !bs_dmg) VBK_REG = vbk;
}

// All the records up to `col` now, with the display on waiting for the tiles if it must
void bg_stream_all(uint16_t col) BANKED {
    for (;;) {
        bg_stream_to(col);
        if (bs_col > col || bs_level >= BS_LEVEL_COUNT) return;
        bg_stream_feed();
        while (bs_up_i < bs_up_n) {}
    }
}

// Every BG tile slot but the sprite tiles the DMG still draws from there (the coins: 144..159,
// reloaded after, 192..195, 246, 247), as runs: first slot, count
static const uint8_t flip_runs[][2] = {
    { 0, 128 }, { 128, 16 }, { 160, 32 }, { 196, 50 }, { 248, 8 }
};
void bg_stream_mirror(uint8_t reversed) BANKED {
    for (uint8_t i = 0; i < sizeof(flip_runs) / 2u; i++) {
        bsf_dst = BG_TILE_ADDR(flip_runs[i][0]);
        bsf_n = flip_runs[i][1];
        bs_flip_tiles();
    }
    // the tiles fetched for the VBlank handler and not uploaded yet
    if (bs_up_i < bs_up_n) {
        bsf_dst = bs_up_buf + (bs_up_i << 4);
        bsf_n = (uint8_t)(bs_up_n - bs_up_i);
        bs_flip_tiles();
    }
    bs_rev = reversed;
    if (bs_dmg) bold_set();
}

void bg_stream_resume(void) BANKED {
    if (bs_resume) bg_stream_to(bs_resume - 1u);
}

// (gameplay.c)
extern uint16_t loaded_r, level_map_w, col_job_col;
extern const uint8_t *level_map;
extern uint8_t level_map_bank, view_rev;

// Breakable bricks, as Geometry Dash Advance's (collision.c BREAKABLE_BRICK): solid, except that the
// player's centre breaks them, here the wall probe that dies on a block (player.c). The map is in
// ROM, so the last BROKEN_MAX broken cells are kept and every map fetch reads them as empty. Only
// the ring's columns matter and the player breaks at most about one a column, behind it the ring
// holds fewer than BROKEN_MAX columns. The whole cell goes, with any object sharing it.
#define BROKEN_MAX 8u
static uint16_t broken_col[BROKEN_MAX];
static uint8_t broken_row[BROKEN_MAX];
uint8_t broken_n;
static uint8_t broken_next, broken_todo;    // the next one to replace; a bit each: not drawn yet
extern uint16_t cached_collision_col;
extern uint8_t collision_columns[32];

void broken_reset(void) BANKED {
    broken_n = broken_next = broken_todo = 0;
}

void brick_break(uint16_t col, uint8_t row) BANKED {
    broken_col[broken_next] = col;
    broken_row[broken_next] = row;
    broken_todo |= (uint8_t)(1u << broken_next);
    broken_next = (uint8_t)((broken_next + 1u) & (BROKEN_MAX - 1u));
    if (broken_n < BROKEN_MAX) broken_n++;
    cached_collision_col = 0xFFFF;      // the player's columns: read again next frame
}

// Column col's 16 ring rows (ids[k] is the row of the band with row & 15 == k)
void broken_fix_ring(uint16_t col, uint8_t *ids) BANKED {
    for (uint8_t i = 0; i < broken_n; i++) {
        if (broken_col[i] == col && (uint8_t)(broken_row[i] - mt_band) < 16u) ids[broken_row[i] & 15u] = 0;
    }
}

// The player's two columns from col (here to save room in gameplay.c's bank)
void player_columns_load(uint16_t col) BANKED {
    uint8_t row0 = (uint8_t)(player.y_base >> 4);
    load_collision_columns(col, level_map, level_map_w, level_map_bank, collision_columns, row0);
    for (uint8_t i = 0; i < broken_n; i++) {
        uint16_t c = broken_col[i] - col;
        uint8_t r = (uint8_t)(broken_row[i] - row0);
        if (c < 2u && r < 16u) collision_columns[(uint8_t)(c << 4) + r] = 0;
    }
}

// Fading objects, as Geometry Dash Advance draws them (level_routines.c handle_fading_blocks): by
// the cell's place on the screen, full at the edges, faded in the middle, back to full behind the
// player. No state to go wrong: a checkpoint, a respawn or a mirror portal only asks where a column
// is now. GDA's fade_frame_table on our screen (its 240 px over our 160): faded 43 .. 127 px.
// The cells are metatiles fade_first .. + fade_n - 1, each faded look fade_n ids further
// (tools/compose.py): on CGB the same tiles in palette 7, on DMG, which has no shade to spare,
// without the object. Collision comes from the map: they stay solid and deadly.
#define FADE_FROM 43u
#define FADE_TO 128u
#define IS_FADE(id) ((uint8_t)((id) - fade_first) < fade_n)

// Every fading cell's look unknown: fade_update looks at them all
void fade_reset_view(void) BANKED {
    bg_fj_n = 0;
    fade_unknown = fade_any = 0xFFFFu;
    broken_todo = (uint8_t)(0xFFu >> (uint8_t)(BROKEN_MAX - broken_n));   // (it may have been a brick)
}

// Column col's ids go to its ring slot, drawn full (a column comes in off the screen)
void fade_hide(uint16_t col, uint8_t *ids, uint8_t n) BANKED {
    broken_fix_ring(col, ids);
    uint16_t bit = (uint16_t)1 << ((uint8_t)col & 15u);
    fade_on &= ~bit;
    fade_unknown &= ~bit;
    fade_any &= ~bit;
    do {
        if (IS_FADE(*ids)) fade_any |= bit;
        ids++;
    } while (--n);
}

// A row of ring slots: each cell at its slot's look
void fade_row(uint8_t first, uint8_t n, uint8_t row, uint16_t loaded_r, uint8_t reversed, uint8_t *ids) BANKED {
    for (uint8_t b = 0; b < broken_n; b++) {
        uint16_t c = broken_col[b];
        if (broken_row[b] != row || c > loaded_r || c + 15u < loaded_r) continue;
        uint8_t k = (uint8_t)(((reversed ? (uint8_t)-(int8_t)c : (uint8_t)c) - first) & 15u);
        if (k < n) ids[k] = 0;
    }
    for (uint8_t i = 0; i < n; i++) {
        if (!IS_FADE(ids[i])) continue;
        uint8_t s = (uint8_t)(first + i);
        if (reversed) s = (uint8_t)-(int8_t)s;
        uint16_t bit = (uint16_t)1 << (s & 15u);
        fade_any |= bit;
        if (fade_on & bit) ids[i] += fade_n;
    }
}

// The cell job's list from the cells built in mj_out (row r: tiles at 4r, attributes at 64 + 4r) of
// the rows set in `rows`: per cell its row (bit 7: VRAM bank 1) and the 4 bytes the handler writes
// (CGB attributes, the tiles are the same; DMG tiles), packed over bytes already read: CGB from
// mj_out up, DMG from mj_out + 128 down.
static void fade_pack(uint16_t rows) {
    uint8_t n = 0;
    if (bg_gdma_isr_on) {
        uint8_t *e = mj_out;
        for (uint8_t r = 0; r < 16u; r++, rows >>= 1) {
            if (!(rows & 1u)) continue;
            const uint8_t *a = mj_out + 64u + (uint8_t)(r << 2);
            e[0] = r | 0x80u; e[1] = a[0]; e[2] = a[1]; e[3] = a[2]; e[4] = a[3];
            e += 5; n++;
        }
        bg_fj_start = 0;
    } else {
        uint8_t *e = mj_out + 128u;
        for (uint8_t r = 16u; r--; rows <<= 1) {
            if (!(rows & 0x8000u)) continue;
            const uint8_t *t = mj_out + (uint8_t)(r << 2);
            e -= 5;
            e[1] = t[0]; e[2] = t[1]; e[3] = t[2]; e[4] = t[3]; e[0] = r;
            n++;
        }
        bg_fj_start = (uint8_t)(e - mj_out);
    }
    bg_fj_n = n;
}

// DMG: the same list straight from the ids in mj_col, those that fade (tab: the metatile tiles, of
// the looks wanted). Returns how many. The general way (the rows found in C, built, then packed)
// took ~20 lines of a frame.
static uint8_t fade_list_dmg(const uint8_t *tab) __naked {
    (void)tab;
    __asm
        ld      hl, #(_mj_out + 96)     ; (past the list, 80 bytes at most) tab
        ld      a, e
        ld      (hl+), a
        ld      (hl), d
        ld      hl, #_mj_out
        push    hl                      ; on the stack: the next entry
        ld      de, #_mj_col
        ld      bc, #0                  ; b = row, c = entries
    1$:
        ld      a, (_fade_first)
        ld      l, a
        ld      a, (de)
        sub     a, l
        ld      hl, #_fade_n
        cp      a, (hl)
        jr      NC, 2$
        inc     c
        push    de
        ldhl    sp, #2
        ld      a, (hl+)
        ld      h, (hl)
        ld      l, a
        ld      a, (de)                 ; its id
        ld      e, l
        ld      d, h                    ; de = the entry
        ld      l, a
        ld      h, #0
        add     hl, hl
        add     hl, hl
        ld      a, (_mj_out + 96)
        add     a, l
        ld      l, a
        ld      a, (_mj_out + 97)
        adc     a, h
        ld      h, a                    ; hl = its 4 tiles
        ld      a, b
        ld      (de), a
        inc     de
        .rept 4
        ld      a, (hl+)
        ld      (de), a
        inc     de
        .endm
        ldhl    sp, #2
        ld      a, e
        ld      (hl+), a
        ld      (hl), d
        pop     de
    2$:
        inc     de
        inc     b
        bit     4, b
        jr      Z, 1$
        pop     hl
        ld      a, c
        ret
    __endasm;
}

// The next broken brick still on the screen goes to the cell job, its tiles and on CGB its
// attributes (a brick is gone as soon as it is hit: no column rewrite to wait for). After any row
// job: a slice taken before the hit would draw it again. Returns 1 if there is a job.
static uint8_t brick_cell(void) {
    for (uint8_t i = 0, bit = 1; i < broken_n; i++, bit <<= 1) {
        if (!(broken_todo & bit)) continue;
        broken_todo &= (uint8_t)~bit;
        uint16_t c = broken_col[i];
        uint8_t row = broken_row[i];
        if ((uint8_t)(row - mt_band) >= 16u || c > loaded_r || c + 15u < loaded_r || c >= level_map_w) continue;
        uint8_t reversed = view_rev, r = row & 15u;
        get_map_column(c, level_map, level_map_bank, mj_col, mt_band);
        broken_fix_ring(c, mj_col);
        fade_build(c, reversed, r, (uint8_t)(r + 1u));
        const uint8_t *t = mj_out + (uint8_t)(r << 2);
        uint8_t cell[8];
        for (uint8_t k = 0; k < 8u; k++) cell[k] = (k < 4u) ? t[k] : t[60u + k];
        uint8_t *e = mj_out;
        e[0] = r; e[1] = cell[0]; e[2] = cell[1]; e[3] = cell[2]; e[4] = cell[3];
        e[5] = r | 0x80u; e[6] = cell[4]; e[7] = cell[5]; e[8] = cell[6]; e[9] = cell[7];
        bg_fj_x = (uint8_t)(((reversed ? (uint8_t)-(int8_t)c : (uint8_t)c) & 15u) << 1);
        bg_fj_start = 0;
        bg_fj_n = bg_gdma_isr_on ? 2u : 1u;
        return 1;
    }
    return 0;
}

// n ones from bit k on, around the 16 bits: fade_slots[n - (FADE_TO - FADE_FROM) / 16][k]
#define FS1(n, k) (uint16_t)(((((uint32_t)1 << (n)) - 1u) << (k)) | ((((uint32_t)1 << (n)) - 1u) >> (16 - (k))))
#define FS8(n, k) FS1(n, k), FS1(n, k + 1), FS1(n, k + 2), FS1(n, k + 3), FS1(n, k + 4), FS1(n, k + 5), FS1(n, k + 6), FS1(n, k + 7)
#define FADE_SLOTS ((FADE_TO - FADE_FROM) >> 4)
static const uint16_t fade_slots[2][16] = {
    { FS8(FADE_SLOTS, 0), FS8(FADE_SLOTS, 8) }, { FS8(FADE_SLOTS + 1, 0), FS8(FADE_SLOTS + 1, 8) }
};

// Once a frame in levels with fading objects: the first ring slot whose cells are not at the look
// for where it is now gets them rewritten, by the VBlank handler. One slot at a time.
void fade_update(uint8_t scx) BANKED {
    if (bg_fj_n) return;
    if (broken_todo && !bg_rj_pending && brick_cell()) return;
    if (!fade_n || !fade_any) return;   // (gameplay.c tests fade_any too)
    uint8_t reversed = view_rev;
    // the ring slots s whose screen x ((s or -s) * 16 - scx) is in FADE_FROM .. FADE_TO - 1: n of them
    // next to each other in the ring, from slot k on (a table: 16 comparisons took 2% of a CGB frame)
    uint8_t d = (uint8_t)(-scx - FADE_FROM), k = (uint8_t)(d >> 4);
    uint8_t more = (uint8_t)((d & 15u) < ((FADE_TO - FADE_FROM) & 15u));
    k = reversed ? (uint8_t)(k + 1u - ((FADE_TO - FADE_FROM) >> 4) - more) : (uint8_t)-k;
    uint16_t want = fade_slots[more][k & 15u], bit;
    // (a slot without fading cells just follows)
    fade_on = (fade_on & fade_any) | (want & ~fade_any);
    uint16_t todo = ((want ^ fade_on) | fade_unknown) & fade_any;
    // late in the frame the cells wait for the next (every 4th frame at least goes on)
    if (!todo || (LY_REG >= (bs_dmg ? 120u : 100u) && (bg_vbl_frames & 3u))) return;
    uint8_t s = 0;
    bit = 1;
    if (!(uint8_t)todo) { s = 8; bit = 0x100u; }
    for (; !(todo & bit); bit <<= 1) s++;
    uint16_t c = loaded_r - (uint8_t)((uint8_t)((uint8_t)loaded_r - s) & 15u);
    uint8_t on = (want & bit) != 0;
    if (on) fade_on |= bit; else fade_on &= ~bit;
    fade_unknown &= ~bit;
    uint16_t rows = 0, rb = 1;
    uint8_t lo = 0, hi = 0;
    if (c < level_map_w) {
        get_map_column(c, level_map, level_map_bank, mj_col, mt_band);
        if (broken_n) broken_fix_ring(c, mj_col);
        if (bs_dmg) {
            const uint8_t *tab = mt_ram[reversed ? 1 : 0][0];
            if (on) tab += (uint16_t)fade_n << 2;
            uint8_t n = fade_list_dmg(tab);
            if (!n) { fade_any &= ~bit; return; }
            bg_fj_x = (uint8_t)(((reversed ? (uint8_t)-(int8_t)s : s) & 15u) << 1);
            bg_fj_start = 0;
            bg_fj_n = n;
            return;
        }
        for (uint8_t r = 0; r < BKG_MT_H; r++, rb <<= 1) {
            if (!IS_FADE(mj_col[r])) continue;
            if (on) mj_col[r] += fade_n;
            if (!rows) lo = r;
            hi = r;
            rows |= rb;
        }
    }
    if (!rows) {
        fade_any &= ~bit;
        return;
    }
    fade_build(c, reversed, lo, (uint8_t)(hi + 1u));
    bg_fj_x = (uint8_t)(((reversed ? (uint8_t)-(int8_t)s : s) & 15u) << 1);
    fade_pack(rows);
}

// The VBlank handler (bank switched in): the list's cells, from the last one, to map column bg_fj_x
// of the BG map shown while LY is 144 .. ly_end - 1 (a cell takes well under a line); leaves bg_fj_n
// at the cells not written.
BANKREF(fade_cells_copy)
void fade_cells_copy(uint8_t ly_end) __naked {
    (void)ly_end;
    __asm
        ld      e, a                    ; e = ly_end
        ld      a, (_bg_fj_n)
        or      a, a
        ret     Z
        ld      d, a                    ; d = cells left: entries 0 .. d - 1
        ldh     a, (_LCDC_REG + 0)
        and     a, #0x08                ; the map shown: 0x9800, or 0x9C00 when set
        rrca
        or      a, #0x98
        ld      c, a                    ; c = its high byte
        ld      a, (_bg_fj_x)
        ld      b, a                    ; b = tile x
        ld      a, d
        dec     a
        ld      l, a
        add     a, a
        add     a, a
        add     a, l                    ; 5 (d - 1)
        ld      hl, #_bg_fj_start
        add     a, (hl)                 ; the last entry (< 128)
        add     a, #<_mj_out
        ld      l, a
        ld      a, #>_mj_out
        adc     a, #0
        ld      h, a                    ; hl = the last entry
    1$:
        ldh     a, (_LY_REG + 0)
        cp      a, #144
        jr      C, 9$                   ; past VBlank: the rest next time
        cp      a, e
        jr      NC, 9$
        push    de
        ld      a, (hl)                 ; bit 7: VRAM bank (DMG: never set)
        rlca
        and     a, #1
        ldh     (_VBK_REG + 0), a
        ld      a, (hl+)                ; r
        rrca
        rrca
        ld      d, a
        and     a, #0xC0
        add     a, b                    ; (64r + x: no carry, x < 32)
        ld      e, a
        ld      a, d
        and     a, #0x03
        or      a, c
        ld      d, a                    ; de = map + 64r + x: tile row 2r
        ld      a, (hl+)
        ld      (de), a
        inc     e
        ld      a, (hl+)
        ld      (de), a
        ld      a, e
        add     a, #31
        ld      e, a
        jr      NC, 2$
        inc     d
    2$:
        ld      a, (hl+)
        ld      (de), a
        inc     e
        ld      a, (hl+)
        ld      (de), a
        ld      a, l
        sub     a, #10                  ; the entry before
        ld      l, a
        jr      NC, 4$
        dec     h
    4$:
        pop     de
        dec     d
        jr      NZ, 1$
    9$:
        ld      a, d
        ld      (_bg_fj_n), a
        ret
    __endasm;
}

BANKREF_EXTERN(saw_anim)
extern const uint8_t saw_anim_tiles[];
// The same for the shared saw tiles (VRAM bank 1): SAW_CHUNK_TILES from tile i of the frames, to
// `slot` on (mt_renderer.c)
void bg_stream_saws(uint16_t i, uint8_t slot) BANKED {
    uint16_t a = (uint16_t)saw_anim_tiles + (i << 4);
    uint8_t *o = bg_spin_list;
    *o++ = BANK(saw_anim);
    *o++ = (uint8_t)(a >> 8);
    *o++ = (uint8_t)a;
    a = (uint16_t)0x1000 + ((uint16_t)slot << 4);
    *o++ = (uint8_t)(a >> 8);
    *o++ = (uint8_t)a;
    *o = SAW_CHUNK_TILES - 1u;
    bg_saw_vbk = 1;
    bg_saw_blocks = 1;
}

uint8_t bg_stream_spin(uint8_t frame) BANKED {
    if (bs_spin_pos == 0xFFu) return 0;
    uint8_t b = TILE_BANK(bs_spin_first[bs_level]), i = bs_spin_pos, n = 0;
    uint8_t e[3 * SPIN_GROUP];
    const uint8_t *p = (const uint8_t *)bs_spin_tile;
    if (!i) {
        fur_copy_banked(e, p, 1, b);
        if (!e[0]) { bs_spin_pos = 0xFF; return 0; }   // (no block here)
    }
    // the frame's first tile in the tile space (STRIPES: the striped frames, after the plain ones)
    if (setting_bg_stripes) frame += BS_SPIN_FRAMES;
    uint16_t base;
    fur_copy_banked(&base, (const uint8_t *)TILE_ADDR(bs_spin_first[bs_level]) - 16 + (uint8_t)(frame << 1), 2, b);
    b = TILE_BANK(bs_spin_first[bs_level]);
    fur_copy_banked(e, p + 3u + (uint16_t)i * 3u, sizeof(e), b);
    b = TILE_BANK(base);        // (a frame is all in one bank)
    base = (uint16_t)TILE_ADDR(base);
    uint8_t *o = bg_spin_list;
    const uint8_t *q = e;
    uint8_t m;
    do {
        uint8_t slot = *q++;
        uint16_t a = *q++;
        m = *q++;
        a = base + ((a | ((uint16_t)(uint8_t)(m & 3u) << 8)) << 4);
        *o++ = b;
        *o++ = (uint8_t)(a >> 8);
        *o++ = (uint8_t)a;
        // (slots 128..159: 0x8800; no block goes over 127)
        a = (uint16_t)slot << 4;
        *o++ = (slot & 0x80u) ? (uint8_t)(a >> 8) : (uint8_t)((uint8_t)(a >> 8) | 0x10u);
        *o++ = (uint8_t)a;
        *o++ = (uint8_t)((m >> 2) & 15u);
        n++;
    } while (!(m & 0x80u));
    bs_spin_pos = (m & 0x40u) ? 0xFFu : (uint8_t)(i + n);
    bg_saw_blocks = n;
    bg_saw_vbk = 0;
    return 1;
}

void bg_stream_feed(void) BANKED {
    if (bs_up_i < bs_up_n || !bs_q_n) return;
    // DMG: 2 a frame (the copies here and in VBlank take time from a full frame), more when they
    // back up (a column full of new tiles), CGB: BS_UP_MAX
    uint8_t k = 0, most = (bs_dmg && bs_q_n < 7u) ? 2u : BS_UP_MAX;
    while (bs_q_n && k < most) {
        uint8_t i = bs_q_head;
        uint16_t t = bs_q_tile[i];
        // VRAM bank 1 slots 64..159 as 160..255 (CGB slots in bank 0 end at 159): bs_upload
        bs_up_slot[k] = (t & 0x8000u) ? (uint8_t)(bs_q_slot[i] + 96u) : bs_q_slot[i];
        uint16_t g = tile_of(t);
        fur_copy_banked(bs_up_buf + (k << 4), TILE_ADDR(g), 16, TILE_BANK(g));
        if (STRIPED(t)) stripe_tiles(bs_up_buf + (k << 4), 1, t);
        bs_q_head = (uint8_t)((i + 1u) & (BS_QUEUE - 1));
        bs_q_n--;
        k++;
    }
    // the handler only uploads while bs_up_i < bs_up_n: never true half way through this
    bs_up_n = 0;
    bs_up_i = 0;
    bs_up_n = k;
}
