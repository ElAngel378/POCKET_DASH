#include <gb/gb.h>
#include <gb/cgb.h>
#include <stdint.h>
#include "dmg_look.h"
#include "bg_stream.h"
#include "bg_parallax.h"
#include "famidash_bg.h"
#include "music.h"
#include "fade.h"
#include "settings.h"

volatile uint8_t bg_gdma_pending;
volatile uint8_t bg_gdma_phase;
volatile uint8_t bg_gdma_shown;   // the phase in VRAM (the last one uploaded)
volatile uint8_t bg_gdma_isr_on;
volatile uint8_t bg_vbl_on;
volatile uint8_t bg_vbl_seen;
volatile uint8_t bg_vbl_frames;   // VBlanks seen (wraps)
volatile uint8_t bg_pal_request;
volatile uint8_t bg_fx_pending;
volatile uint8_t bg_cj_pending;
uint8_t bg_cj_x, bg_cj_y;
const uint8_t *bg_cj_tiles;
const uint8_t *bg_cj_attrs;
volatile uint8_t bg_rj_pending;
uint8_t bg_rj_x, bg_rj_y;
uint8_t bg_rj_tiles[2 * 2 * BG_RJ_SLOTS];
uint8_t bg_rj_attrs[2 * 2 * BG_RJ_SLOTS];
volatile uint8_t bg_saw_pending;
uint8_t bg_saw_vbk;     // VRAM bank of the chunk (saws: 1; spinning objects, bg_stream.c: 0)
uint8_t bg_saw_bank, bg_saw_blocks;
const uint8_t *bg_saw_src;
volatile uint8_t bg_saw_dmg_n;
uint8_t * const *bg_saw_dmg_dsts;
volatile uint8_t bg_cube_pending;
uint8_t bg_cube_bank;
const uint8_t *bg_cube_src;
uint8_t *bg_cube_dst;
volatile uint8_t bg_scroll_pending;
volatile uint8_t bg_dmg_pal_pending;
uint8_t bg_dmg_bgp, bg_dmg_obp0, bg_dmg_obp1;
volatile uint8_t bg_lcdc_map;   // 0xFF: none, else LCDC bit 3 to set with the next scroll latch
volatile uint8_t bg_scx;
volatile uint8_t bg_scy;

static void parallax_gdma(uint8_t phase);


void set_bg_parallax_phase(uint8_t phase) {
    if (_cpu == CGB_TYPE) {
        bg_gdma_pending = 0;
        bg_gdma_shown = phase;
        parallax_gdma(phase);
    }
}

void init_bg_parallax(void) {
    set_bg_parallax_phase(0);
}

// Hand-written copy loops for the VBlank handler (C compiles to ~3x slower code
// and the whole upload has to fit in what is left of VBlank).
static const uint8_t *up_src;
static uint8_t *up_dst;

// The column slice: 8 rows of 2 bytes from src (contiguous, DE) to the BG map shown at tile
// (bg_cj_x, bg_cj_y), a row every 32 bytes. Computes the address itself: in C, through up_dst,
// it took ~350 dots more, and on DMG the player frame copy after it lost its last tile.
static void cj_copy(const uint8_t *src) __naked {
    (void)src;
    __asm
        ld      a, (_bg_cj_y)
        ld      l, a
        ld      h, #0
        add     hl, hl
        add     hl, hl
        add     hl, hl
        add     hl, hl
        add     hl, hl                  ; y * 32 (y < 32)
        ld      a, (_bg_cj_x)
        add     a, l                    ; (no carry: the low byte is a multiple of 32, x < 32)
        ld      l, a
        ldh     a, (_LCDC_REG + 0)
        and     a, #0x08                ; the map shown: 0x9800, or 0x9C00 when set
        rrca
        or      a, #0x98
        add     a, h
        ld      h, a
        ld      bc, #31
        .rept 8
        ld      a, (de)
        inc     de
        ld      (hl+), a
        ld      a, (de)
        inc     de
        ld      (hl), a
        add     hl, bc
        .endm
        ret
    __endasm;
}

// 8 contiguous bytes from up_src to up_dst.
static void copy8(void) __naked {
    __asm
        ld      hl, #_up_src
        ld      a, (hl+)
        ld      e, a
        ld      a, (hl)
        ld      d, a
        ld      hl, #_up_dst
        ld      a, (hl+)
        ld      c, a
        ld      a, (hl)
        ld      h, a
        ld      l, c
        .rept 8
        ld      a, (de)
        inc     de
        ld      (hl+), a
        .endm
        ret
    __endasm;
}

// Row job upload: 16 bytes from up_src to up_dst, then the next 16 to up_dst + 32 (the two tile
// rows of a map row). Unrolled: as 4 copy8 calls it took ~4 scanlines and could run past VBlank,
// where the DMG drops VRAM writes (a stale tile when the camera climbs fast).
static void copy_row16x2(void) __naked {
    __asm
        ld      hl, #_up_src
        ld      a, (hl+)
        ld      e, a
        ld      d, (hl)
        ld      hl, #_up_dst
        ld      a, (hl+)
        ld      h, (hl)
        ld      l, a
        .rept 16
        ld      a, (de)
        inc     de
        ld      (hl+), a
        .endm
        ld      bc, #16
        add     hl, bc
        .rept 16
        ld      a, (de)
        inc     de
        ld      (hl+), a
        .endm
        ret
    __endasm;
}

// Writes the 40 bytes of famidash_bg_palettes to CGB background palette RAM 0.., then palette 5
// (fake spikes, Famidash's PAL_3): colours 0 and 1 of palette 0 (sky, darker sky), black, black.
// Not stored: 8 more bytes in the palette, fade and checkpoint arrays overflowed the stack.
static void upload_palette(void) __naked {
    __asm
        ld      hl, #_famidash_bg_palettes
        ld      a, #0x80
        ldh     (0x68), a
        ld      c, #0x69
        ld      b, #4
    1$:
        .rept 10
        ld      a, (hl+)
        ldh     (c), a
        .endm
        dec     b
        jr      NZ, 1$
        ld      hl, #_famidash_bg_palettes
        .rept 4
        ld      a, (hl+)
        ldh     (c), a
        .endm
        xor     a, a
        .rept 4
        ldh     (c), a
        .endm
        ; palettes 6 (background shades) and 7 (faded look, player colour 2): famidash_bg.c
        ld      hl, #(_shadow_bkg_palettes + 48)
        .rept 16
        ld      a, (hl+)
        ldh     (c), a
        .endm
        ret
    __endasm;
}

// DMG saw tiles: copies tiles from bg_saw_src (32 bytes apart: normal + mirrored) to
// bg_saw_dmg_dsts[i] (0: not loaded, skipped) while LY is 144..151 (a tile takes ~1 line), and
// leaves bg_saw_src / bg_saw_dmg_dsts / bg_saw_dmg_n at the first tile not copied. The C loop
// took ~1.1k dots per tile: 6 tiles were ~1/10 of every frame in levels with saws, and ran past
// VBlank (DMG drops VRAM writes outside it).
static void saw_dmg_copy(void) __naked {
    __asm
        ld      hl, #_bg_saw_src
        ld      a, (hl+)
        ld      e, a
        ld      d, (hl)                 ; de = source tile
        ld      a, (_bg_saw_dmg_n)
        ld      b, a                    ; b = tiles left
        ld      hl, #_bg_saw_dmg_dsts
        ld      a, (hl+)
        ld      h, (hl)
        ld      l, a                    ; hl = destination table entry
    1$:
        ldh     a, (_LY_REG + 0)
        cp      a, #144
        jr      C, 4$                   ; past VBlank: the rest next time
        cp      a, #152
        jr      NC, 4$
        ld      a, (hl+)
        ld      c, a
        ld      a, (hl+)
        push    hl
        ld      h, a
        ld      l, c                    ; hl = VRAM address
        or      a, c
        jr      Z, 2$                   ; tile not loaded in this level
        .rept 16
        ld      a, (de)
        inc     de
        ld      (hl+), a
        .endm
        ld      a, e                    ; de += 16: the mirrored copy
        add     a, #16
        ld      e, a
        jr      NC, 3$
        inc     d
        jr      3$
    2$:
        ld      a, e                    ; de += 32: next tile
        add     a, #32
        ld      e, a
        jr      NC, 3$
        inc     d
    3$:
        pop     hl
        dec     b
        jr      NZ, 1$
    4$:
        ld      a, b
        ld      (_bg_saw_dmg_n), a
        ld      a, e
        ld      (_bg_saw_src), a
        ld      a, d
        ld      (_bg_saw_src + 1), a
        ld      a, l
        ld      (_bg_saw_dmg_dsts), a
        ld      a, h
        ld      (_bg_saw_dmg_dsts + 1), a
        ret
    __endasm;
}

// DMG custom cube icon frame: copies tiles from bg_cube_src to bg_cube_dst while LY is 144..152,
// and leaves bg_cube_src / bg_cube_dst / bg_cube_pending (tiles left) at the first tile not copied.
// DMG VBlank (4560 dots): ~1080 go to GBDK's dispatch and OAM DMA before the handler, ~750 to its
// checks, a column upload ~1040; what is left (~1700) has to hold the whole image, or the spin
// skips images (a new one only every few frames). Copied with pop (SP on the source, 18 dots a
// byte instead of 24): a tile takes ~330 dots (0.72 line), so one started on line 152 still ends
// inside VBlank (line 153). Started by line 150, the whole image fits: copied without looking
// at LY again (with it, an image after a column fitted by a few dots only).
// Interrupts off while SP points into ROM: a push there would write the MBC (the handler's reti
// turns them back on). Only called from the VBlank handler.
static uint16_t cube_sp_save;
static void cube_dmg_copy(void) __naked {
    __asm
        di
        ld      (_cube_sp_save), sp
        ld      hl, #_bg_cube_dst
        ld      a, (hl+)
        ld      e, a
        ld      d, (hl)                 ; de = VRAM tile
        ld      a, (_bg_cube_pending)
        ld      b, a                    ; b = tiles left
        ld      hl, #_bg_cube_src
        ld      a, (hl+)
        ld      h, (hl)
        ld      l, a
        ld      sp, hl                  ; sp = source tile
        ld      h, d
        ld      l, e                    ; hl = VRAM tile
        ldh     a, (_LY_REG + 0)
        cp      a, #144
        jr      C, 2$
        cp      a, #151
        jr      NC, 1$
    3$:                                 ; up to line 150: all of it fits (4 tiles: 2.7 lines)
        .rept 8
        pop     de
        ld      a, e
        ld      (hl+), a
        ld      a, d
        ld      (hl+), a
        .endm
        dec     b
        jr      NZ, 3$
        jr      2$
    1$:
        ldh     a, (_LY_REG + 0)
        cp      a, #144
        jr      C, 2$                   ; past VBlank: the rest next time
        cp      a, #153
        jr      NC, 2$
        .rept 8
        pop     de
        ld      a, e
        ld      (hl+), a
        ld      a, d
        ld      (hl+), a
        .endm
        dec     b
        jr      NZ, 1$
    2$:
        ld      (_bg_cube_src), sp
        ld      a, l
        ld      (_bg_cube_dst), a
        ld      a, h
        ld      (_bg_cube_dst + 1), a
        ld      a, b
        ld      (_bg_cube_pending), a
        ld      hl, #_cube_sp_save
        ld      a, (hl+)
        ld      h, (hl)
        ld      l, a
        ld      sp, hl
        ret
    __endasm;
}

// Display off / VRAM-safe: 4 sprite tiles from ROM bank `bank` to sprite tiles first_tile..
// (home bank code, so it can switch to the data's bank)
void cube_tiles_load_now(const uint8_t *src, uint8_t bank, uint8_t first_tile) {
    uint8_t prev_b = _current_bank;
    SWITCH_ROM(bank);
    set_sprite_data(first_tile, 4, src);
    SWITCH_ROM(prev_b);
}

// Streamed background tiles (bg_stream.c): bs_up_slot[i] <- bs_up_buf[16 i..] for i from bs_up_i
// while bs_up_i < bs_up_n and 144 <= LY < 152 (CGB: 153; a tile takes ~1 DMG line, so it ends inside VBlank).
// VRAM bank 0.
static void bs_upload(void) __naked {
    __asm
    1$:
        ldh     a, (_LY_REG + 0)        ; LY: past 153 the screen is being drawn again (a long
        cp      #144                    ; handler), VRAM is locked and the tile would be lost
        ret     C
        cp      #152
        jr      C, 7$
        ret     NZ
        ld      a, (_bg_gdma_isr_on)    ; CGB: a tile takes a third of a line, 152 is in time too
        or      a, a
        ret     Z
    7$:
        ld      a, (_bs_up_i)
        ld      c, a
        ld      a, (_bs_up_n)
        cp      c
        ret     Z
        ret     C
        ld      b, #0
        ld      hl, #_bs_up_slot
        add     hl, bc
        ld      a, (hl)                 ; slot (CGB 160..255: VRAM bank 1 slot 64..159, bg_stream_feed)
        ld      b, a
        ld      a, (_bg_gdma_isr_on)
        or      a, a
        jr      Z, 6$                   ; DMG: every slot as it is
        ld      a, b
        cp      #160
        jr      C, 4$
        sub     #96
        ld      b, a
        ld      a, #1
        jr      5$
    4$:
        xor     a, a
    5$:
        ldh     (_VBK_REG + 0), a
    6$:
        ld      a, b
        swap    a
        ld      e, a
        and     #0x0F
        bit     7, b
        jr      NZ, 2$
        add     a, #0x90                ; slots 0..127: 0x9000..
        jr      3$
    2$:
        add     a, #0x80                ; 128..255: 0x8800..
    3$:
        ld      d, a
        ld      a, e
        and     #0xF0
        ld      e, a                    ; de = VRAM
        ld      a, c
        swap    a
        ld      l, a
        ld      h, #0
        ld      bc, #_bs_up_buf
        add     hl, bc                  ; hl = the tile (c < 16)
        .rept 16
        ld      a, (hl+)
        ld      (de), a
        inc     e
        .endm
        ld      hl, #_bs_up_i
        inc     (hl)
        jp      1$
    __endasm;
}

// The same on a DMG, as cube_dmg_copy does it (SP on the source, interrupts off): a tile ends ~400
// dots after its LY check, so one started on line 152 is in time too.
static void bs_upload_dmg(void) __naked {
    __asm
        ld      a, (_bs_up_n)
        ld      b, a                    ; b = the end
        ld      a, (_bs_up_i)
        ld      c, a                    ; c = this tile
        cp      a, b
        ret     NC
        swap    a
        ld      e, a
        ld      d, #0
        di
        ld      (_cube_sp_save), sp
        ld      hl, #_bs_up_buf
        add     hl, de
        ld      sp, hl                  ; sp = source tile (c < 16)
    1$:
        ldh     a, (_LY_REG + 0)
        cp      a, #144
        jr      C, 2$                   ; past VBlank: the rest next time
        cp      a, #153
        jr      NC, 2$
        ld      hl, #_bs_up_slot
        ld      a, c
        add     a, l
        ld      l, a
        jr      NC, 3$
        inc     h
    3$:
        ld      a, (hl)
        swap    a
        ld      l, a
        and     a, #0x0F
        xor     a, #8                   ; slots 0..127: 0x9000.., 128..255: 0x8800..
        add     a, #0x88
        ld      h, a
        ld      a, l
        and     a, #0xF0
        ld      l, a                    ; hl = VRAM
        .rept 8
        pop     de
        ld      a, e
        ld      (hl+), a
        ld      a, d
        ld      (hl+), a
        .endm
        inc     c
        ld      a, c
        cp      a, b
        jr      NZ, 1$
    2$:
        ld      a, c
        ld      (_bs_up_i), a
        ld      hl, #_cube_sp_save
        ld      a, (hl+)
        ld      h, (hl)
        ld      l, a
        ld      sp, hl
        ret                             ; (the handler's reti turns interrupts back on)
    __endasm;
}

// VBlank interrupt handler: latches scroll, runs the requested parallax GDMA and
// the requested map uploads, in that order.
#if defined(DEBUG_PROFILE) && !defined(PROF_NO_MARKS)
extern volatile uint8_t gpmark;
#endif
#if defined(DEBUG_PROFILE) && !defined(PROF_NO_MARKS)
// tools: VBlank uploads put off to the next VBlank for lack of time
volatile uint16_t gp_gdma_late, gp_rj_late;
#endif

// Parallax GDMA (CGB, ~3.4 lines) if it can still finish inside VBlank, else it stays pending and
// is retried on the next VBlank (the sky stands still for a frame)
static void parallax_try(void) {
    if (!bg_gdma_pending) return;
    uint8_t ly = LY_REG;
    if (ly >= 144u && ly <= 149u) {
        bg_gdma_pending = 0;
        bg_gdma_shown = bg_gdma_phase;
        parallax_gdma(bg_gdma_phase);
    }
#if defined(DEBUG_PROFILE) && !defined(PROF_NO_MARKS)
    else gp_gdma_late++;
#endif
}
// The handler calls it only with a GDMA pending: a call with nothing pending took ~100 dots
// Not while a mirror portal's curtain closes (mirror_fx_state 1-2, fade.c): its sky columns leave
// a parallax step time only in some VBlanks, and a step put off now and then made the sky wobble.
// Stopped, the sky moves with the map until the mirrored view opens (from flat sky colour, where
// the step catching up is not seen)
#define PARALLAX_TRY() do { if (bg_gdma_pending && (uint8_t)(mirror_fx_state - 1u) >= 2u) parallax_try(); } while (0)

// Fading cells: never before a column slice still pending; with the parallax still to start, only
// while it can still start in time (the rest after it, the handler tries again)
static void fade_cells_try(void) {
    if (bg_cj_pending) return;
    uint8_t prev_b = _current_bank;
    SWITCH_ROM(BANK(fade_cells_copy));
    fade_cells_copy(bg_gdma_pending ? 148u : 152u);
    SWITCH_ROM(prev_b);
}
#define FADE_CELLS_TRY() do { if (bg_fj_n) fade_cells_try(); } while (0)

// Saw chunk, if it can still finish in VBlank (a list of 3 or 4 copies takes most of a line more)
#define SAW_TRY() do { \
    ly = LY_REG; \
    if (ly >= 144u && ly <= ((bg_saw_vbk || bg_saw_blocks <= 2u) ? 151u : 150u)) { bg_saw_pending = 0; saw_gdma(); } \
} while (0)

void bg_parallax_vbl_isr(void) {
#if defined(DEBUG_PROFILE) && !defined(PROF_NO_MARKS)
    uint8_t prof_prev = gpmark;
    gpmark = 21;   // tools/profile.py: "VBlank handler"
#endif
    bg_vbl_seen = 1;
    bg_vbl_frames++;

    // Latch this frame's scroll first thing, so it can never land in the
    // visible frame however late the main thread wakes up.
    if (bg_scroll_pending) {
        bg_scroll_pending = 0;
        SCX_REG = bg_scx;
        SCY_REG = bg_scy;
        if (bg_lcdc_map != 0xFF) {
            // seamless mirror portal: the other BG map, in the same VBlank as its scroll
            LCDC_REG = (uint8_t)((LCDC_REG & (uint8_t)~LCDCF_BG9C00) | bg_lcdc_map);
            bg_lcdc_map = 0xFF;
        }
    }
    // the BG map shown (and streamed)
    uint8_t *map = (LCDC_REG & LCDCF_BG9C00) ? (uint8_t *)0x9C00 : (uint8_t *)0x9800;
    if (bg_dmg_pal_pending) {
        bg_dmg_pal_pending = 0;
        // (the DMG look on a GBC: palettes to write, only when the shades change)
        uint8_t gbc = GBC_HARDWARE() && (BGP_REG != bg_dmg_bgp || OBP0_REG != bg_dmg_obp0 || OBP1_REG != bg_dmg_obp1);
        BGP_REG = bg_dmg_bgp;
        OBP0_REG = bg_dmg_obp0;
        OBP1_REG = bg_dmg_obp1;
        if (gbc) {
            uint8_t prev_b = _current_bank;
            SWITCH_ROM(BANK(dmg_look));
            dmg_look_write();
            SWITCH_ROM(prev_b);
        }
    }
    uint8_t ly = LY_REG;
    // The interrupted code may be in the middle of a VRAM bank-1 write.
    uint8_t vbk = VBK_REG;
    // CGB: the player frame first (64 byte GDMA, ~1/4 line): after the map uploads it was often put
    // off for several frames in a row and the cube's spin stalled. DMG: after them, below.
    if (bg_cube_pending && bg_gdma_isr_on) {
        uint8_t prev_b = _current_bank;
        SWITCH_ROM(bg_cube_bank);
        VBK_REG = 0;
        HDMA1_REG = (uint8_t)((uint16_t)bg_cube_src >> 8);
        HDMA2_REG = (uint8_t)((uint16_t)bg_cube_src & 0xF0);
        HDMA3_REG = (uint8_t)(((uint16_t)bg_cube_dst >> 8) & 0x1F);
        HDMA4_REG = (uint8_t)((uint16_t)bg_cube_dst & 0xF0);
        HDMA5_REG = (uint8_t)(bg_cube_pending - 1u);   // its tiles: blocks of 16 bytes
        SWITCH_ROM(prev_b);
        bg_cube_pending = 0;
    }
    if (bg_pal_request && ly >= 144u && ly <= 150u) {
        bg_pal_request = 0;
        upload_palette();
        famidash_bkg_palettes_dirty = 0;
        ly = LY_REG;
    }
    // Map uploads. Each one only starts if it is certain to finish inside VBlank
    // (column slice ~0.6k dots, top rows ~0.5k dots); otherwise it stays pending
    // and is retried on the next VBlank. LY is re-read before each item.
    {
        ly = LY_REG;
        if (bg_cj_pending && ly >= 144u && ly <= 150u) {
            VBK_REG = 0;
            cj_copy(bg_cj_tiles);
            if (bg_gdma_isr_on) {   // CGB attributes (DMG: no VRAM bank 1, it would overwrite the tiles)
                VBK_REG = 1;
                cj_copy(bg_cj_attrs);
            }
            bg_cj_pending = 0;
            // A column and a row in one VBlank leave no time for the parallax after them: the
            // parallax first, unless a row is waiting (climbing: rows that fall behind show stale
            // tiles for seconds, a parallax step put off by a frame is barely visible)
            if (!bg_rj_pending) PARALLAX_TRY();
        }
        ly = LY_REG;
        // never before a column slice still pending: built for the band before it moved, it
        // would overwrite the new row afterwards (a stale tile while climbing fast)
        // DMG: from line 150 on it could run past VBlank (CGB, double speed: 151)
        if (bg_rj_pending && !bg_cj_pending && ly >= 144u && ly <= (bg_gdma_isr_on ? 151u : 150u)) {
            uint8_t *row0 = map + ((uint16_t)bg_rj_y << 5) + bg_rj_x;
            VBK_REG = 0;
            up_dst = row0; up_src = bg_rj_tiles; copy_row16x2();
            if (bg_gdma_isr_on) {
                VBK_REG = 1;
                up_dst = row0; up_src = bg_rj_attrs; copy_row16x2();
            }
            bg_rj_pending = 0;
        }
#if defined(DEBUG_PROFILE) && !defined(PROF_NO_MARKS)
        else if (bg_rj_pending && !bg_cj_pending) gp_rj_late++;
#endif
    }
    FADE_CELLS_TRY();
    // Streamed tiles backing up go before the player frame: a full queue holds up the columns. DMG:
    // only from 8 on (from 4 on made the spin rough where the most is streamed, Clubstep's start; and
    // the frame first up to 12 unless a column was drawn left columns late on screen there)
    if (bs_q_n >= 4u && bs_up_i < bs_up_n
        && (bg_gdma_isr_on || bs_q_n >= 8u)) {
        if (bg_gdma_isr_on) bs_upload();
        else bs_upload_dmg();
        VBK_REG = 0;
    }
    // DMG player frame (4 sprite tiles, double buffered by gameplay): as many tiles as still fit,
    // the rest on the next VBlank
    if (bg_cube_pending && !bg_gdma_isr_on) {
        uint8_t prev_b = _current_bank;
        SWITCH_ROM(bg_cube_bank);
        cube_dmg_copy();
        SWITCH_ROM(prev_b);
    }
    // Parallax GDMA after the map uploads (unless a column took the time, see above): first, it
    // often left the row job too little of VBlank, and in a fast climb the rows fell behind
    // (stale rows on screen)
    // Mirror portal transition: sky columns, palettes. Before the parallax: the view closes in
    // ~12 frames with 3 columns a VBlank (the parallax stopped meanwhile, above), in ~45 after it
    if (bg_fx_pending) {
        uint8_t prev_b = _current_bank;
        SWITCH_ROM(BANK(mirror_fx_vbl));
        mirror_fx_vbl();
        SWITCH_ROM(prev_b);
    }
    PARALLAX_TRY();
    FADE_CELLS_TRY();
    if (bg_gdma_isr_on) {
        // CGB. A saw chunk that has waited for a few VBlanks goes before the streamed tiles (in a
        // colour fade nothing was left after them, the saws stood still for seconds)
        if (bg_saw_pending >= 3u) SAW_TRY();
        // Streamed tiles: a column is drawn a few columns before it is seen, so they have time
        if (bs_up_i < bs_up_n) {
            bs_upload();
            VBK_REG = 0;
        }
        // Saw animation chunk (~0.5k dots), last: the map streaming above matters more
        if (bg_saw_pending) {
            SAW_TRY();
            if (bg_saw_pending && bg_saw_pending < 3u) bg_saw_pending++;
        }
    } else {
        bs_upload_dmg();
        // DMG saw tiles: as many as fit in this VBlank, the rest on the next one
        if (bg_saw_dmg_n) {
            ly = LY_REG;
            if (ly >= 144u && ly <= 151u) {
                uint8_t prev_b = _current_bank;
                SWITCH_ROM(bg_saw_bank);
                saw_dmg_copy();
                SWITCH_ROM(prev_b);
            }
        }
    }
    VBK_REG = vbk;
    // last: the music ticks put off so as not to delay this handler (main.c)
    if (music_vbl_ticks) music_vbl_run();
#if defined(DEBUG_PROFILE) && !defined(PROF_NO_MARKS)
    gpmark = prof_prev;
#endif
}

// The copies of bg_spin_list (bg_saw_blocks of them, to VRAM bank bg_saw_vbk) at once: in VBlank or
// with the display off
void saw_gdma(void) __naked {
    __asm
        ldh     a, (__current_bank + 0)
        push    af
        ld      a, (_bg_saw_vbk)
        ldh     (_VBK_REG + 0), a
        ld      hl, #_saw_dmg_dst
        ld      a, (_bg_saw_blocks)
        ld      b, a
    1$:
        ld      a, (hl+)
        ldh     (__current_bank + 0), a
        ld      (_rROMB0), a
        ld      c, #0x51                ; HDMA1..HDMA5
        .rept 5
        ld      a, (hl+)
        ldh     (c), a
        inc     c
        .endm
        dec     b
        jr      NZ, 1$
        xor     a, a
        ldh     (_VBK_REG + 0), a
        pop     af
        ldh     (__current_bank + 0), a
        ld      (_rROMB0), a
        ret
    __endasm;
}

// The same while the screen is drawn: 3 tiles a line, from the start of its HBlank. VRAM is free then
// and in the OAM scan after it: 167 dots at least (10 sprites on the line), 3 tiles take 96. Every
// part sets its bank and registers itself with interrupts off (a line and a half at most), so the
// music and VBlank interrupts can come between two parts; past line 142 the rest waits for VBlank.
void spin_hbl(void) __naked {
    __asm
        ldh     a, (_VBK_REG + 0)
        push    af
        ld      a, (_bg_saw_vbk)
        ldh     (_VBK_REG + 0), a
        ldh     a, (__current_bank + 0)
        push    af
        ld      hl, #_saw_dmg_dst
        ld      a, (_bg_saw_blocks)
        ld      b, a
    1$:
        ei
        nop
        di
        ldh     a, (_LY_REG + 0)
        cp      a, #142
        jr      C, 2$
        cp      a, #144
        jr      C, 1$
        cp      a, #152
        jr      NC, 1$
    2$:
        push    hl
        ld      a, (hl+)
        ldh     (__current_bank + 0), a
        ld      (_rROMB0), a
        ld      c, #0x51                ; HDMA1..HDMA4
        .rept 4
        ld      a, (hl+)
        ldh     (c), a
        inc     c
        .endm
        ld      a, (hl)                 ; the tiles left - 1
        cp      a, #3
        jr      C, 3$
        ld      a, #2
    3$:
        ld      e, a                    ; this part - 1
    4$:
        ldh     a, (_STAT_REG + 0)      ; the picture part of the line, then its end
        and     a, #3
        cp      a, #1
        jr      Z, 6$                   ; (VBlank)
        cp      a, #3
        jr      NZ, 4$
    5$:
        ldh     a, (_STAT_REG + 0)
        and     a, #3
        jr      NZ, 5$
    6$:
        ld      a, e
        ldh     (c), a
        ld      a, (hl)
        sub     a, e
        dec     a
        ld      (hl), a
        inc     a                       ; (0xFF: all of it done)
        jr      Z, 9$
        dec     hl                      ; 48 bytes on: the target, the source
        ld      a, (hl)
        add     a, #48
        ld      (hl-), a
        jr      NC, 7$
        inc     (hl)
    7$:
        dec     hl
        ld      a, (hl)
        add     a, #48
        ld      (hl-), a
        jr      NC, 8$
        inc     (hl)
    8$:
        pop     hl
        jr      1$
    9$:
        inc     hl                      ; the next copy
        pop     de
        dec     b
        jr      NZ, 1$
        pop     af
        ldh     (__current_bank + 0), a
        ld      (_rROMB0), a
        pop     af
        ldh     (_VBK_REG + 0), a
        ei
        ret
    __endasm;
}

// 48 tiles (768 bytes) to VRAM bank 1, 0x9000 (tiles 0..47). Every table is at the start of its bank
// (0x4000): 16 phases of 768 bytes, banks 41..44; STRIPES A: its own odd phases (the stripes move with
// the panels), banks 198, 199. (asm: in C the sums took half a line of VBlank, the saws' time)
static void parallax_gdma(uint8_t phase) __naked {
    (void)phase;
    __asm
        ld      e, a
        bit     0, e
        jr      Z, 1$
        ld      a, (_setting_bg_stripes)
        cp      a, #1                   ; STRIPES_A
        jr      NZ, 1$
        ld      b, #198
        bit     5, e
        jr      Z, 2$
        inc     b
    2$:
        srl     e
        ld      a, e
        and     a, #15
        jr      3$
    1$:
        ld      a, e
        swap    a
        and     a, #15
        add     a, #41
        ld      b, a                    ; b = the bank
        ld      a, e
        and     a, #15
    3$:
        ld      c, a
        add     a, a
        add     a, c
        add     a, #0x40
        ld      c, a                    ; c = the high byte of 0x4000 + 768 * phase in the bank
        ldh     a, (__current_bank + 0)
        ld      e, a
        ld      a, b
        ldh     (__current_bank + 0), a
        ld      (_rROMB0), a
        ld      a, #1
        ldh     (_VBK_REG + 0), a
        ld      a, c
        ldh     (_HDMA1_REG + 0), a
        xor     a, a
        ldh     (_HDMA2_REG + 0), a
        ldh     (_HDMA4_REG + 0), a
        ld      a, #0x90
        ldh     (_HDMA3_REG + 0), a
        ld      a, #47
        ldh     (_HDMA5_REG + 0), a
        xor     a, a
        ldh     (_VBK_REG + 0), a
        ld      a, e
        ldh     (__current_bank + 0), a
        ld      (_rROMB0), a
        ret
    __endasm;
}
