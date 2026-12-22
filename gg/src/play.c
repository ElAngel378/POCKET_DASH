// Pocket Dash, Game Gear: the level renderer and its frame (speed test: levels only, no menus).
//
// A frame: the game's logic, what it shows made ready in RAM, then at line 168 (the last line the
// Game Gear shows is 167, the first 24) the screen goes off and everything is sent to the VDP at full
// speed (win_upload), and on again before line 24: ~118 lines. All the data is in the VDP's formats
// (gg/tools/convert.py); nothing is converted while playing.
//
// ROM slot 1 (0x4000) always has bank 1 (code); slot 2 (0x8000) is for data.
#include <gbdk/platform.h>
#include <stdint.h>
#include <string.h>
#include "player.h"
#include "collision.h"
#include "bg_stream.h"
#include "music_beats.h"
#include "cube_icon_frames.h"
#include "gglevel.h"

#define SLOT2 (*(volatile uint8_t *)0xFFFF)

// fixed places (page aligned for the drawing code); the stack is above them
#define ROW_BUF ((uint8_t *)0xD900)     // 128: a map row
#define QUEUE   ((uint8_t *)0xD980)     // 21 x 6: tiles to send
#define SAT_Y   ((uint8_t *)0xDA00)     // up to 76
#define SAT_XT  ((uint8_t *)0xDB00)     // up to 152
#define ST_OFS  ((uint8_t *)0xDBF0)     // 4: byte offset of the state shown, by object kind
#define QUEUE_MAX 20

#define SPR_MAX 64
#define SKY_AT 400                      // mirror levels: the sky's pattern, 6 rows of 8 tiles (gg/tools/convert.py)
#define RECORDS_A_FRAME 11              // tiles for the columns to come: they have ~6 frames
#define TILES_A_FRAME 26                // sent at most, animated ones too

#ifdef DEBUG_PROFILE
volatile uint8_t gpmark, bot_joy;    // (gg/tools/route.py)
#define PROF(n) (gpmark = (n))
#else
#define PROF(n)
#endif

// ---- state other files expect
Player player;
uint8_t collision_columns[32];
uint8_t scratch_buf[256];               // col_tab
uint8_t saw_on;
uint16_t stat_jumps;
uint8_t debug_mode;
uint8_t mirror_instant;
uint16_t cam_portal_y;
void brick_break(uint16_t col, uint8_t row) BANKED { (void)col; (void)row; }
static uint8_t setting_cube_cam, setting_old_ship_cam;
static uint16_t level_map_h = 64;

// ---- music (one frame of register writes each VBlank)
static const uint8_t *mus_p;
static uint8_t mus_bank, mus_on;
static const uint8_t *mus_loop;
static uint8_t mus_loop_bank;
volatile uint8_t vbl_n;
volatile uint16_t mus_frame;

static void vbl(void) {
#ifdef DEBUG_PROFILE
    uint8_t m = gpmark;
    PROF(9);
#endif
    vbl_n++;
    if (mus_on) {
        uint8_t s2 = SLOT2;
        mus_frame++;
        SLOT2 = mus_bank;
        const uint8_t *q = mus_p;
        uint8_t h = *q++;
        if (h == 0x7F) {
            SLOT2 = ++mus_bank;
            q = (const uint8_t *)0x8000;
            h = *q++;
        }
        if (h == 0x7E && mus_loop_bank) {
            SLOT2 = mus_bank = mus_loop_bank;
            q = mus_loop;
            h = *q++;
        }
        if (h == 0x7E) {
            mus_on = 0;
            PSG = 0x9F; PSG = 0xBF; PSG = 0xDF; PSG = 0xFF;
        } else {
            if (h & 0x80) GG_SOUND_PAN = *q++;
            for (h &= 0x7F; h; h--) PSG = *q++;
            mus_p = q;
        }
        SLOT2 = s2;
    }
#ifdef DEBUG_PROFILE
    PROF(m);
#endif
}

static uint8_t fur_beats_poll(void);
#include "../gen/shared.h"

static const GgLevel *lv;
static GgLevel L;                       // a copy in RAM: fixed addresses

// ---- the song's hits
static const uint8_t *beat_p;
static uint16_t beat_f;
static uint8_t beat_c;
static uint8_t fur_beats_poll(void) {
    if (mus_frame < beat_f) return 0;
    uint8_t c = beat_c;
    SLOT2 = L.b_misc;
    beat_f = *(const uint16_t *)beat_p;
    beat_c = beat_p[2];
    beat_p += 3;
    return c;
}

// ---- what win_upload sends
uint8_t u_hs, u_vs, sat_n, q_n;
uint8_t a_n, a_ofs;                     // animated tiles: entries from a_ptr, their frame's offset
const uint8_t *a_ptr;
uint8_t col_on, row_on, pal_on, pal_bank;
uint16_t row_addr;
const uint8_t *pal_addr;
#define COLS_MAX 2
uint8_t col_buf[COLS_MAX * 14 * 8];     // col_on map columns, 112 bytes each
uint16_t col_addrs[COLS_MAX];
uint8_t cv_n, cv_x[3];                  // the curtain: name table columns (tiles) to cover with the sky
uint8_t cv_rows[28];                    // its first tile in each name table row (low byte)
uint8_t anim_tab[160 * 5];              // VRAM command (0: free), bank, address

static void outi128(void) __naked {
    __asm
    .globl _outi64, _outi32
        .rept 64
        outi
        .endm
_outi64:
        .rept 32
        outi
        .endm
_outi32:
        .rept 32
        outi
        .endm
        ret
    __endasm;
}

static void win_upload(void) __naked {
    __asm
        di
        ld      a, #0xA2                ; screen off
        out     (0xBF), a
        ld      a, #0x81
        out     (0xBF), a
        ld      a, (_u_hs)
        out     (0xBF), a
        ld      a, #0x88
        out     (0xBF), a
        ld      a, (_u_vs)
        out     (0xBF), a
        ld      a, #0x89
        out     (0xBF), a
        ; sprite table
        xor     a, a
        out     (0xBF), a
        ld      a, #0x7F
        out     (0xBF), a
        ld      c, #0xBE
        ld      a, (_sat_n)
        or      a, a
        jr      Z, 1$
        ld      b, a
        ld      hl, #0xDA00
        otir
1$:
        ld      a, #0xD0
        out     (0xBE), a
        ld      a, #0x80
        out     (0xBF), a
        ld      a, #0x7F
        out     (0xBF), a
        ld      a, (_sat_n)
        add     a, a
        jr      Z, 2$
        ld      b, a
        ld      hl, #0xDB00
        otir
2$:
        ; tiles
        ld      a, (_q_n)
        or      a, a
        jr      Z, 20$
        ld      de, #0xD980
10$:
        push    af
        ld      a, (de)
        inc     de
        out     (0xBF), a
        ld      a, (de)
        inc     de
        out     (0xBF), a
        ld      a, (de)
        inc     de
        ld      (0xFFFF), a
        ld      a, (de)
        inc     de
        ld      l, a
        ld      a, (de)
        inc     de
        ld      h, a
        ld      a, (de)
        inc     de
11$:
        call    _outi32
        dec     a
        jr      NZ, 11$
        pop     af
        dec     a
        jr      NZ, 10$
20$:
        ; animated tiles
        ld      a, (_a_n)
        or      a, a
        jr      Z, 30$
        ld      de, (_a_ptr)
21$:
        .db     0x08                    ; ex af, af (alternate)
        ld      a, (de)
        ld      l, a
        inc     de
        ld      a, (de)
        or      a, a
        jr      NZ, 22$
        ld      hl, #4
        add     hl, de
        ex      de, hl
        jr      23$
22$:
        ld      h, a
        ld      a, l
        out     (0xBF), a
        ld      a, h
        out     (0xBF), a
        inc     de
        ld      a, (de)
        inc     de
        ld      (0xFFFF), a
        ld      hl, #_a_ofs
        ld      a, (de)
        inc     de
        add     a, (hl)
        ld      l, a
        ld      a, (de)
        inc     de
        adc     a, #0
        ld      h, a
        call    _outi32
23$:
        .db     0x08                    ; ex af, af (alternate)
        dec     a
        jr      NZ, 21$
30$:
        ; map column: 28 cells pairs, one under the other
        ld      a, (_col_on)
        or      a, a
        jr      Z, 40$
        .db     0x08                    ; ex af, af (alternate): columns left
        ld      hl, #_col_buf
        ld      de, #_col_addrs
33$:
        push    de
        ex      de, hl
        ld      a, (hl)
        inc     hl
        ld      h, (hl)
        ld      l, a
        ex      de, hl
        ld      b, #140
31$:
        ld      a, e
        out     (0xBF), a
        ld      a, d
        out     (0xBF), a
        outi
        outi
        outi
        outi
        ld      a, e
        add     a, #64
        ld      e, a
        jr      NC, 32$
        inc     d
32$:
        djnz    31$
        pop     de
        inc     de
        inc     de
        .db     0x08
        dec     a
        jr      Z, 40$
        .db     0x08
        jr      33$
40$:
        ; the curtain
        ld      a, (_cv_n)
        or      a, a
        jr      Z, 45$
        ld      hl, #_cv_x
        ld      c, a
41$:
        push    bc
        ld      a, (hl)
        inc     hl
        push    hl
        ld      e, a
        and     a, #7
        ld      c, a                    ; the pattern's column
        sla     e
        ld      d, #0x78
        ld      b, #28
        ld      hl, #_cv_rows
42$:
        ld      a, e
        out     (0xBF), a
        ld      a, d
        out     (0xBF), a
        ld      a, (hl)
        inc     hl
        add     a, c
        out     (0xBE), a
        ld      a, e
        add     a, #64
        ld      e, a
        ld      a, #1
        out     (0xBE), a
        jr      NC, 43$
        inc     d
43$:
        djnz    42$
        pop     hl
        pop     bc
        dec     c
        jr      NZ, 41$
45$:
        ; map row
        ld      a, (_row_on)
        or      a, a
        jr      Z, 50$
        ld      hl, (_row_addr)
        ld      a, l
        out     (0xBF), a
        ld      a, h
        out     (0xBF), a
        ld      hl, #0xD900
        call    _outi128
50$:
        ld      a, (_pal_on)
        or      a, a
        jr      Z, 60$
        xor     a, a
        out     (0xBF), a
        ld      a, #0xC0
        out     (0xBF), a
        ld      a, (_pal_bank)
        ld      (0xFFFF), a
        ld      hl, (_pal_addr)
        call    _outi64
60$:
        ld      a, #0xE2                ; screen on
        out     (0xBF), a
        ld      a, #0x81
        out     (0xBF), a
        ret
    __endasm;
}

// metatile ids -> their 4 name table words, from the set at page ex_page (8 pages, one a byte)
uint8_t ex_n, ex_page;
static void expand_col(const uint8_t *ids, uint8_t *out) __naked {
    (void)ids; (void)out;
    __asm
        ld      a, (_ex_n)
        ld      b, a
1$:
        ld      c, (hl)
        inc     hl
        push    hl
        ld      a, (_ex_page)
        ld      h, a
        ld      l, c
        .rept 7
        ld      a, (hl)
        ld      (de), a
        inc     de
        inc     h
        .endm
        ld      a, (hl)
        ld      (de), a
        inc     de
        pop     hl
        djnz    1$
        ret
    __endasm;
}
// into ROW_BUF: the top cells at out, the bottom ones 64 further
static void expand_row(const uint8_t *ids, uint8_t *out) __naked {
    (void)ids; (void)out;
    __asm
        ld      a, (_ex_n)
        ld      b, a
1$:
        ld      c, (hl)
        inc     hl
        push    hl
        ld      a, (_ex_page)
        ld      h, a
        ld      l, c
        .rept 4
        ld      a, (hl)
        ld      (de), a
        inc     e
        inc     h
        .endm
        ld      a, e
        add     a, #60
        ld      e, a
        .rept 3
        ld      a, (hl)
        ld      (de), a
        inc     e
        inc     h
        .endm
        ld      a, (hl)
        ld      (de), a
        inc     e
        ld      a, e
        sub     a, #64
        ld      e, a
        pop     hl
        djnz    1$
        ret
    __endasm;
}

// The same for the mirrored view: right half first, every cell flipped
static void expand_col_rev(const uint8_t *ids, uint8_t *out) __naked {
    (void)ids; (void)out;
    __asm
        ld      a, (_ex_n)
        ld      b, a
1$:
        ld      c, (hl)
        inc     hl
        push    hl
        ld      a, (_ex_page)
        ld      h, a
        ld      l, c
        inc     h
        inc     h
        ld      a, (hl)
        ld      (de), a
        inc     de
        inc     h
        ld      a, (hl)
        xor     a, #2
        ld      (de), a
        inc     de
        dec     h
        dec     h
        dec     h
        ld      a, (hl)
        ld      (de), a
        inc     de
        inc     h
        ld      a, (hl)
        xor     a, #2
        ld      (de), a
        inc     de
        ld      a, h
        add     a, #5
        ld      h, a
        ld      a, (hl)
        ld      (de), a
        inc     de
        inc     h
        ld      a, (hl)
        xor     a, #2
        ld      (de), a
        inc     de
        dec     h
        dec     h
        dec     h
        ld      a, (hl)
        ld      (de), a
        inc     de
        inc     h
        ld      a, (hl)
        xor     a, #2
        ld      (de), a
        inc     de
        pop     hl
        djnz    1$
        ret
    __endasm;
}
static void expand_row_rev(const uint8_t *ids, uint8_t *out) __naked {
    (void)ids; (void)out;
    __asm
        ld      a, (_ex_n)
        ld      b, a
1$:
        ld      c, (hl)
        inc     hl
        push    hl
        ld      a, (_ex_page)
        ld      h, a
        ld      l, c
        inc     h
        inc     h
        ld      a, (hl)
        ld      (de), a
        inc     e
        inc     h
        ld      a, (hl)
        xor     a, #2
        ld      (de), a
        inc     e
        dec     h
        dec     h
        dec     h
        ld      a, (hl)
        ld      (de), a
        inc     e
        inc     h
        ld      a, (hl)
        xor     a, #2
        ld      (de), a
        inc     e
        ld      a, e
        add     a, #60
        ld      e, a
        ld      a, h
        add     a, #5
        ld      h, a
        ld      a, (hl)
        ld      (de), a
        inc     e
        inc     h
        ld      a, (hl)
        xor     a, #2
        ld      (de), a
        inc     e
        dec     h
        dec     h
        dec     h
        ld      a, (hl)
        ld      (de), a
        inc     e
        inc     h
        ld      a, (hl)
        xor     a, #2
        ld      (de), a
        inc     e
        ld      a, e
        sub     a, #64
        ld      e, a
        pop     hl
        djnz    1$
        ret
    __endasm;
}

// ---- objects: all that is on screen, into SAT_Y / SAT_XT after the sat_n sprites already there
uint16_t vis_p;                         // the first object not yet left behind
static uint16_t vis_a, vis_b;           // of the objects the player uses, of the decorations
uint16_t viewb, yb;                     // world x of sprite x 0, world y of sprite y 0
static void draw_objects(void) __naked {
    __asm
        ld      a, (_L)                 ; b_obj
        ld      (0xFFFF), a
        ld      a, (_sat_n)
        exx
        ld      d, #0xDA
        ld      e, a
        add     a, a
        ld      l, a
        ld      h, #0xDB
        exx
        ld      hl, (_vis_p)
        ; past the objects left behind
1$:
        ld      a, (_viewb)
        ld      c, a
        ld      a, (hl)
        sub     a, c
        inc     hl
        ld      a, (_viewb + 1)
        ld      c, a
        ld      a, (hl)
        sbc     a, c
        jp      P, 11$
        ld      de, #7
        add     hl, de
        jr      1$
11$:
        dec     hl
        ld      (_vis_p), hl
2$:
        ld      a, (_viewb)
        ld      c, a
        ld      a, (hl)
        inc     hl
        sub     a, c
        ld      e, a                    ; e = sprite x
        ld      a, (_viewb + 1)
        ld      c, a
        ld      a, (hl)
        inc     hl
        sbc     a, c
        jp      NZ, 90$                 ; (sorted by x: the rest is further right)
        ld      a, e
        cp      a, #209
        jp      NC, 90$
        ld      a, (_yb)
        ld      c, a
        ld      a, (hl)
        inc     hl
        sub     a, c
        ld      d, a                    ; d = sprite y
        ld      a, (_yb + 1)
        ld      c, a
        ld      a, (hl)
        inc     hl
        sbc     a, c
        jr      Z, 4$
        inc     a
        jr      NZ, 3$
        ld      a, d
        cp      a, #200
        jr      NC, 5$
3$:
        ld      bc, #4                  ; above or below the screen
        add     hl, bc
        jr      2$
4$:
        ld      a, d
        cp      a, #185
        jr      NC, 3$
5$:
        ld      c, (hl)
        inc     hl
        ld      b, (hl)
        inc     hl
        ld      a, (hl)                 ; kind
        inc     hl
        inc     hl
        push    hl
        add     a, #0xF0
        ld      l, a
        ld      h, #0xDB
        ld      a, (hl)                 ; the offset of the state shown
        add     a, c
        ld      l, a
        ld      a, b
        adc     a, #0
        ld      h, a
        ld      a, (hl)
        inc     hl
        ld      h, (hl)
        ld      l, a
        ld      b, (hl)
        inc     hl
7$:
        ld      a, (hl)
        inc     hl
        add     a, d
        ld      c, a
        sub     a, #8
        cp      a, #160
        jr      NC, 8$
        ld      a, (hl)
        inc     hl
        add     a, e
        sub     a, #41
        cp      a, #167
        jr      NC, 9$
        add     a, #41
        exx
        ld      (hl), a
        inc     l
        exx
        ld      a, (hl)
        inc     hl
        exx
        ld      (hl), a
        inc     l
        exx
        ld      a, c
        exx
        ld      (de), a
        inc     e
        exx
        djnz    7$
        jr      10$
8$:
        inc     hl
9$:
        inc     hl
        djnz    7$
10$:
        pop     hl
        exx
        ld      a, e
        exx
        cp      a, #64
        jp      C, 2$
90$:
        exx
        ld      a, e
        exx
        cp      a, #64
        jr      C, 91$
        ld      a, #64
91$:
        ld      (_sat_n), a
        ret
    __endasm;
}

// ---- level state
uint16_t cam_px, view;
static uint8_t scroll_acc;
static uint16_t max_scroll_px;
uint16_t rec_i, rec_goal;        // upload records done, to do up to this camera column
const uint8_t *rec_p, *rec_q;
uint8_t rec_bank;
uint16_t cam_col, col_next, col_goal;   // map columns written / to write
static uint8_t band;                    // first map row in the name table's 14
uint8_t anim_hi;                 // entries of anim_tab in use
static uint8_t anim_i, anim_f, anim_tick;
static const uint8_t *pal_q;            // the next colour step
static uint16_t pal_next;
static uint8_t img_shown_l, img_shown_h;
static uint8_t obj_tick, obj_f, coin_tick, coin_f;
static uint8_t act[256];                // touchable objects used
static uint8_t lo_i;
static uint16_t col_loaded;             // collision columns
static uint8_t level_no;
#ifdef DEBUG_PROFILE
uint8_t anim_steps;                     // (tools/profile.py: how often a full turn step is done)
#endif

static const uint8_t mod14[66] = {
    0,1,2,3,4,5,6,7,8,9,10,11,12,13, 0,1,2,3,4,5,6,7,8,9,10,11,12,13, 0,1,2,3,4,5,6,7,8,9,10,11,12,13,
    0,1,2,3,4,5,6,7,8,9,10,11,12,13, 0,1,2,3,4,5,6,7,8,9
};

typedef struct { const uint8_t *p; uint8_t bank, set; } ColRef;

static void map_columns_load(uint16_t c) {
    uint8_t r = (uint8_t)(player.y_base >> 4);
    ColRef k[2];
    SLOT2 = L.b_idx;
    memcpy(k, L.mcol + (c << 2), sizeof(k));
    SLOT2 = k[0].bank;
    memcpy(collision_columns, k[0].p + r, 16);
    SLOT2 = k[1].bank;
    memcpy(collision_columns + 16, k[1].p + r, 16);
}

uint8_t view_rev;                       // the mirrored view is shown
uint8_t pair_rev;                       // the sprites loaded are for the mirrored view (turns before view_rev)

static void use_set(uint8_t s) {
    SLOT2 = (uint8_t)(gg_sets_bank + (s >> 3));
    ex_page = (uint8_t)(0x80u + ((s & 7u) << 3));
}

// map column c, one of this frame's (col_on: how many)
static void column_prepare(uint16_t c) {
    static uint8_t ids[14];
    uint8_t k = mod14[band], n = (uint8_t)(14u - k);
    SLOT2 = L.b_idx;
    const ColRef *q = (const ColRef *)(L.vcol + (c << 2));
    const uint8_t *m = q->p + band;
    uint8_t set = q->set;
    SLOT2 = q->bank;
    memcpy(ids + k, m, n);
    if (k) memcpy(ids, m + n, k);
    use_set(set);
    ex_n = 14;
    static uint8_t *const outs[COLS_MAX] = { col_buf, col_buf + 112 };
    uint8_t *out = outs[col_on];
    uint8_t s = (uint8_t)c;
    if (view_rev) { s = (uint8_t)-s; expand_col_rev(ids, out); }
    else expand_col(ids, out);
    col_addrs[col_on] = 0x7800u + ((uint8_t)(s & 15u) << 2);
    col_on++;
}

// ids and sets of map row rp_r in 16 columns from rp_q (in L.vcol) on, by name table column
uint8_t row_ids[16], row_sets[16];
const uint8_t *rp_q;
uint8_t rp_r, rp_s, rp_d;               // the row; first name table column, step to the next (1, -1)
static void row_fetch(void) __naked {
    __asm
        ld      hl, (_rp_q)
        ld      b, #16
1$:
        ld      a, (_L + 3)             ; b_idx
        ld      (0xFFFF), a
        ld      a, (_rp_r)
        add     a, (hl)
        ld      e, a
        inc     hl
        ld      a, #0
        adc     a, (hl)
        ld      d, a                    ; de = the metatile
        inc     hl
        ld      c, (hl)                 ; its bank
        inc     hl
        ld      a, (hl)                 ; the column's set
        inc     hl
        push    hl
        push    af
        ld      a, c
        ld      (0xFFFF), a
        ld      a, (de)
        ld      c, a
        ld      a, (_rp_s)
        ld      e, a
        ld      d, #0
        ld      hl, #_row_ids
        add     hl, de
        ld      (hl), c
        ld      hl, #_row_sets
        add     hl, de
        pop     af
        ld      (hl), a
        ld      a, (_rp_d)
        add     a, e
        and     a, #15
        ld      (_rp_s), a
        pop     hl
        djnz    1$
        ret
    __endasm;
}

// map row r in the 16 columns of the name table (the newest column written: col_next - 1)
static void row_prepare(uint8_t r) {
    uint16_t c = (col_next > 16u) ? (uint16_t)(col_next - 16u) : 0;
    rp_q = L.vcol + (c << 2);
    rp_r = r;
    rp_s = (uint8_t)(view_rev ? -(uint8_t)c : (uint8_t)c) & 15u;
    rp_d = view_rev ? 0xFFu : 1u;
    row_fetch();
    for (uint8_t i = 0; i < 16u;) {
        uint8_t j = i, v = row_sets[i];
        do j++; while (j < 16u && row_sets[j] == v);
        use_set(v);
        ex_n = (uint8_t)(j - i);
        uint8_t *out = ROW_BUF + (uint8_t)(i << 2);
        if (view_rev) expand_row_rev(row_ids + i, out);
        else expand_row(row_ids + i, out);
        i = j;
    }
    row_addr = 0x7800u + ((uint16_t)mod14[r] << 7);
    row_on = 1;
}

// This frame's tiles from the records into QUEUE (a record's first 6 bytes are its queue entry), up to
// rec_n records and rec_room blocks (one more at most)
uint8_t rec_n, rec_room;
uint8_t pair_tab[128 * 4];              // sprite pairs shown (mirror levels): address, bank, 1
static void records_copy(void) __naked {
    __asm
        ld      a, (_rec_bank)
        ld      (0xFFFF), a
        ld      hl, (_rec_p)
        ld      de, #0xD980
1$:
        ldi
        ldi
        ldi
        ldi
        ldi
        ld      a, (_rec_room)
        sub     a, (hl)
        ld      (_rec_room), a
        ldi
        ld      a, (hl)                 ; kind
        inc     hl
        or      a, a
        jr      NZ, 5$
2$:
        inc     hl
        ld      a, h
        cp      a, #0xC0
        jr      NZ, 3$
        ld      h, #0x80
        ld      a, (_rec_bank)
        inc     a
        ld      (_rec_bank), a
        ld      (0xFFFF), a
3$:
        ld      a, (_rec_n)
        dec     a
        ld      (_rec_n), a
        jr      Z, 4$
        ld      a, (_rec_room)
        dec     a
        jp      P, 1$
4$:
        ld      (_rec_p), hl
        ld      (_rec_q), de
        ret
5$:
        ; an animated tile: into anim_tab (kind 1), or out of it (2: no tile to send)
        cp      a, #3
        jp      NC, 8$
        ld      c, a
        push    hl
        ld      a, (hl)
        push    de
        ld      l, a
        ld      h, #0
        ld      e, l
        ld      d, h
        add     hl, hl
        add     hl, hl
        add     hl, de
        ld      de, #_anim_tab
        add     hl, de
        dec     c
        jr      NZ, 7$
        inc     a
        ld      c, a
        ld      a, (_anim_hi)
        cp      a, c
        jr      NC, 6$
        ld      a, c
        ld      (_anim_hi), a
6$:
        ex      de, hl
        pop     hl
        push    hl
        ld      bc, #0xFFFA
        add     hl, bc
        ldi
        ldi
        ldi
        ldi
        ldi
        pop     de
        pop     hl
        jr      2$
7$:
        inc     hl
        ld      (hl), #0
        pop     hl
        ld      de, #0xFFFA
        add     hl, de
        ex      de, hl
        pop     hl
        jp      2$
8$:
        ; a sprite pair that has a flipped version: into pair_tab (3), or out of it (4)
        ld      c, a
        ld      a, (hl)
        push    hl
        ld      l, a
        ld      h, #0
        add     hl, hl
        add     hl, hl
        push    de
        ld      de, #_pair_tab
        add     hl, de
        pop     de
        bit     2, c
        jr      NZ, 9$
        dec     de                      ; blocks
        dec     de
        dec     de                      ; address
        ld      a, (de)
        ld      (hl), a
        inc     hl
        inc     de
        ld      a, (de)
        ld      (hl), a
        inc     hl
        dec     de
        dec     de
        ld      a, (de)
        ld      (hl), a
        inc     hl
        ld      (hl), #1
        inc     de
        ld      a, (_pair_rev)
        or      a, a
        jr      Z, 10$
        ld      a, (de)                 ; the flipped version, 64 further
        add     a, #64
        ld      (de), a
        jr      NC, 10$
        inc     de
        ld      a, (de)
        inc     a
        ld      (de), a
        dec     de
10$:
        inc     de
        inc     de
        inc     de
        pop     hl
        jp      2$
9$:
        inc     hl
        inc     hl
        inc     hl
        ld      (hl), #0
        ld      hl, #0xFFFA             ; no tile to send
        add     hl, de
        ex      de, hl
        pop     hl
        jp      2$
    __endasm;
}

// (up to room + 1 blocks)
static uint8_t records_take(uint8_t room) {
    q_n = 0;
    uint16_t left = rec_goal - rec_i;
    if (!left) return 0;
    uint8_t n = (left > 200u) ? 200u : (uint8_t)left;
    rec_n = n;
    rec_room = room;
    records_copy();
    rec_i += (uint8_t)(n - rec_n);
    for (uint8_t b = (uint8_t)((uint8_t)rec_q - 0x80u); b; b -= 6u) q_n++;
    return (uint8_t)(room - rec_room);
}

static void queue_player(uint8_t id) {
    uint8_t g = player.gravity_flipped;
    if (id == img_shown_l && g == img_shown_h) return;
    img_shown_l = id; img_shown_h = g;
    uint8_t *q = QUEUE + (uint8_t)((uint8_t)(q_n << 2) + (uint8_t)(q_n << 1));
    uint16_t a = 0x8000u + ((uint16_t)(id & 127u) << 7);
    q[0] = 0; q[1] = 0x40;
    q[2] = (uint8_t)(gg_player_bank + (id >> 7) + (g ? 2u : 0) + (view_rev ? 4u : 0));
    q[3] = (uint8_t)a; q[4] = (uint8_t)(a >> 8);
    q[5] = 4;
    q_n++;
}

static void player_draw(void) {
    uint8_t id, x = (uint8_t)((cam_px < PLAYER_SCREEN_X ? (uint8_t)cam_px : PLAYER_SCREEN_X) + 48u);
    int16_t fy = (int16_t)PLAYER_WORLD_Y() + player_draw_dy - (int16_t)cam_py;
    if (fy < 0) fy = 0;
    else if (fy > 144) fy = 144;
    uint8_t y = (uint8_t)((uint8_t)fy + 23u);
    uint8_t g = player.gravity_flipped;
    cube_mirror = g;
    if (player.mode == MODE_SHIP) ship_tilt_update();
    else if (player.mode == MODE_UFO) ufo_tilt_update();
    if (player.mini) {
        y += 3;
        if (player.mode == MODE_CUBE) id = (uint8_t)(PL_MINI_CUBE + (cube_turn(cube_step()) >> 1));
        else if (player.mode == MODE_BALL) {
            uint8_t k = 0, st = cube_turn(ball_step());
            while (st >= 3u) { st -= 3u; k++; }
            id = (k >= MINI_BALL_FRAMES) ? (uint8_t)(243u + k - MINI_BALL_FRAMES) : (uint8_t)(PL_MINI + MINI_BALL_FIRST + k);
        } else {
            if (player.mode == MODE_SHIP) id = (uint8_t)(PL_MINI + MINI_SHIP_FIRST + mini_ship_img[ship_tilt]);
            else if (ufo_tilt > UFO_FRAME_LEVEL) id = (uint8_t)(240u + ufo_tilt - UFO_FRAME_LEVEL);
            else id = (uint8_t)(PL_MINI + MINI_UFO_FIRST + UFO_FRAME_LEVEL - ufo_tilt);
            if (g) y -= 8;
        }
    } else if (player.mode == MODE_SHIP) {
        id = (uint8_t)(PL_SHIP + ship_tilt);
        y = g ? (uint8_t)(y - 3u) : (uint8_t)(y + 1u);
        x--;
    } else if (player.mode == MODE_UFO) {
        id = (uint8_t)(PL_UFO + ufo_tilt);
        y--;
        x--;
    } else if (player.mode == MODE_BALL) {
        id = (uint8_t)(PL_BALL + cube_turn(ball_step()));
    } else {
        id = cube_turn(cube_step());
        x--;
    }
    queue_player(id);
    SAT_Y[0] = SAT_Y[1] = y;
    SAT_XT[0] = x; SAT_XT[1] = 0;
    SAT_XT[2] = (uint8_t)(x + 8u); SAT_XT[3] = 2;
    sat_n = 2;
}

// the objects the player touches (sp_draw.c process_sprite_logic: colour triggers are in the colour track)
typedef struct { uint16_t x, y; uint8_t o, pad; } LObj;
static void objects_logic(uint8_t joy) {
    uint16_t px = player.world_x;
    uint16_t py = PLAYER_WORLD_Y();
    uint16_t p_front, ahead = (uint16_t)(px + 32u), back = (px > 48u) ? (uint16_t)(px - 48u) : 0;
    t_px = px + 1u;
    if (player.mini) {
        py += MINI_BOX_TOP;
        p_front = px + MINI_BOX_RIGHT;
        t_py = py;
        t_bottom = py + 7u;
    } else {
        p_front = px + 15u;
        t_py = py + 1u;
        t_bottom = t_py + 15u;
    }
    t_front = p_front + 1u;
    SLOT2 = L.b_misc;
    const LObj *k = (const LObj *)L.logic + lo_i;
    while (lo_i < L.n_logic && k->x < back) { k++; lo_i++; }
    for (uint8_t i = lo_i; i < L.n_logic; i++, k++) {
        uint16_t x = k->x;
        if (x > ahead) break;
        if (act[i]) continue;
        uint8_t o = k->o;
        uint16_t y = k->y;
        int16_t dy = (int16_t)(py - y);
        if (dy > 50 || dy < -20) continue;
        if ((uint8_t)(o - 16u) < 4u) {
            if (touch_box(x, y, 4, 40, 1, 14)) {
                uint8_t f = (o >= 18u);
                if (player.gravity_flipped != f) { player.gravity_flipped = f; player.vel_y.w /= 2; }
                act[i] = 1;
            }
        } else if (o == OBJ_COIN1 || o == OBJ_COIN2 || o == OBJ_COIN3) {
            // (the speed test does not collect them)
        } else if (x <= t_front && px <= x + 24u) {
            touch_object(&player, o, x, y, joy, &act[i]);
        }
    }
}

static void view_set(void) {
    view = (cam_px > PLAYER_SCREEN_X) ? (uint16_t)(cam_px - PLAYER_SCREEN_X) : 0;
    viewb = view - 48u;
    yb = cam_py - 23u;
    u_hs = view_rev ? (uint8_t)(192u + (uint8_t)view) : (uint8_t)(48u - (uint8_t)view);
    uint8_t v = (uint8_t)((uint8_t)(mod14[(uint8_t)(cam_py >> 4)] << 4) | ((uint8_t)cam_py & 15u));
    u_vs = (v >= 24u) ? (uint8_t)(v - 24u) : (uint8_t)(v + 200u);
}

static uint8_t band_for(uint16_t y) {
    uint8_t t = (uint8_t)(y >> 4);
    uint8_t b = (t > L.top + 2u) ? (uint8_t)(t - 2u) : L.top;
    return (b > 51u) ? 51u : b;
}

// ---- mirror portals (the GBC's src/fade.c): the view closes like a curtain, sky from both edges to the middle in
// CU_FRAMES frames; the sprites' flipped tiles are loaded; with every colour the sky's the mirrored map is written;
// then the colours come back in 8 frames
enum { FX_IDLE, FX_CLOSE, FX_CLOSED, FX_LOAD, FX_FADE };
uint8_t fx, fx_k, fx_pair;
static uint8_t cu_s, cu_open_l, cu_open_r, cu_cov_l, cu_cov_r;
#define CU_FRAMES 14u
static const uint8_t cu_left[CU_FRAMES + 1u] = {0, 1, 2, 3, 4, 4, 5, 6, 7, 8, 8, 9, 10, 11, 11};
static const uint8_t cu_right[CU_FRAMES + 1u] = {0, 1, 2, 3, 3, 4, 5, 5, 6, 7, 8, 8, 9, 10, 10};
static uint16_t fx_pal[32];
static const uint8_t *cur_pal;          // the level's colours now
static uint8_t cur_pal_bank;

#define VIEW_TILE() ((uint8_t)((uint8_t)(48u - u_hs) >> 3))     // name table column at the screen's left edge


static void curtain_rows(void) {        // the pattern repeats every 3 map rows
    uint8_t k = mod14[band], b = (uint8_t)((uint8_t)(band + 1u) % 3u);
    b = (uint8_t)(b << 4) + (uint8_t)(SKY_AT & 255u);
    for (uint8_t i = 14; i; i--) {
        cv_rows[(uint8_t)(k << 1)] = b;
        cv_rows[(uint8_t)(k << 1) + 1u] = (uint8_t)(b + 8u);
        if (++k == 14u) k = 0;
        b += 16u;
        if (b == (uint8_t)((SKY_AT & 255u) + 48u)) b = (uint8_t)(SKY_AT & 255u);
    }

}

static void curtain_start(void) {
    curtain_rows();
    cu_s = VIEW_TILE() + 64u;
    cu_open_l = cu_cov_l = cu_s;
    cu_open_r = cu_cov_r = (uint8_t)(cu_s + 21u);
    fx_k = 0;
    fx = FX_CLOSE;
}

static void curtain_frame(void) {
    uint8_t s = cu_s, d = (uint8_t)(VIEW_TILE() - s) & 31u, n = 0;
    if (d & 16u) d |= 0xE0u;
    s += d;
    cu_s = s;
    if ((int8_t)(cu_open_l - s) < 0) cu_open_l = s;
    if ((int8_t)(cu_open_r - (uint8_t)(s + 21u)) > 0) cu_open_r = (uint8_t)(s + 21u);
    if ((int8_t)(cu_open_r - cu_open_l) < 0) cu_open_r = cu_open_l;
    while (n < 3u && (int8_t)(cu_cov_r - (uint8_t)(s + 22u)) < 0) cv_x[n++] = (uint8_t)(cu_cov_r++ & 31u);
    while (n < 3u && (int8_t)(cu_cov_l - (uint8_t)(s - 1u)) > 0) cv_x[n++] = (uint8_t)(--cu_cov_l & 31u);
    if (fx_k < CU_FRAMES) fx_k++;
    uint8_t l = (uint8_t)(s + cu_left[fx_k]), r = (uint8_t)(s + 21u - cu_right[fx_k]);
    while (n < 3u && cu_open_l != cu_open_r) {
        if ((int8_t)(cu_open_l - l) < 0) cv_x[n++] = (uint8_t)(cu_open_l++ & 31u);
        else if ((int8_t)(cu_open_r - r) > 0) cv_x[n++] = (uint8_t)(--cu_open_r & 31u);
        else break;
    }
    cv_n = n;
}

// map row r while the view closes: sky outside the opening
static void curtain_row(uint8_t r) {
    curtain_rows();
    uint8_t b = cv_rows[(uint8_t)(mod14[r] << 1)], x = cu_open_r & 31u;
    for (uint8_t n = (uint8_t)(32u - (uint8_t)(cu_open_r - cu_open_l)); n; n--) {
        uint8_t *q = ROW_BUF + (uint8_t)(x << 1);
        uint8_t v = (uint8_t)(b + (x & 7u));
        *q++ = v; *q = 1;
        q = (uint8_t *)((uint16_t)q | 64u);
        *q-- = 1; *q = (uint8_t)(v + 8u);
        x = (uint8_t)(x + 1u) & 31u;
    }
    row_addr = 0x7800u + ((uint16_t)mod14[r] << 7);
    row_on = 1;
}

// the sprites whose middle is outside the opening
static void sprites_clip(uint8_t off, uint8_t w) __naked {     // hides those with x - off >= w
    (void)off; (void)w;
    __asm
        ld      c, a                    ; c = off
        ld      h, #0
        push    hl
        pop     iy                      ; iyl = w
        ld      a, (_sat_n)
        or      a, a
        ret     Z
        ld      b, a
        ld      hl, #0xDB00
        ld      de, #0xDA00
1$:
        ld      a, (hl)
        sub     a, c
        .db     0xFD, 0xBD              ; cp a, iyl
        jr      C, 2$
        ld      a, #200
        ld      (de), a
2$:
        inc     l
        inc     l
        inc     e
        djnz    1$
        ret
    __endasm;
}
static void curtain_sprites(void) {
    sprites_clip((uint8_t)((uint8_t)((uint8_t)(cu_open_l - cu_s) << 3) - ((uint8_t)(48u - u_hs) & 7u) + 44u),
                 (uint8_t)((uint8_t)(cu_open_r - cu_open_l) << 3));
}

// the mirrored view's sprites: x -> 248 - x
static void sprites_turn(void) __naked {
    __asm
        ld      a, (_sat_n)
        or      a, a
        ret     Z
        ld      b, a
        ld      hl, #0xDB00
1$:
        ld      a, #248
        sub     a, (hl)
        ld      (hl), a
        inc     l
        inc     l
        djnz    1$
        ret
    __endasm;
}

// fx_pal: the colours k quarters of the way from the sky's to their own
#define FX_LUT ((uint8_t *)0xDBA0)      // 3 x 16: red, green, blue
static void fx_mix(const uint8_t *p, uint8_t *q) __naked {
    (void)p; (void)q;
    __asm
        push    de
        pop     iy
        ld      d, #0xDB
        exx
        ld      b, #32
1$:
        exx
        ld      a, (hl)
        inc     hl
        ld      c, a
        and     a, #0x0F
        or      a, #0xA0
        ld      e, a
        ld      a, (de)
        ld      b, a
        ld      a, c
        rrca
        rrca
        rrca
        rrca
        and     a, #0x0F
        or      a, #0xB0
        ld      e, a
        ld      a, (de)
        or      a, b
        ld      0 (iy), a
        inc     iy
        ld      a, (hl)
        inc     hl
        and     a, #0x0F
        or      a, #0xC0
        ld      e, a
        ld      a, (de)
        ld      0 (iy), a
        inc     iy
        exx
        djnz    1$
        ret
    __endasm;
}
static void fx_colours(uint8_t k) {
    SLOT2 = cur_pal_bank;
    const uint8_t *p = cur_pal + (uint8_t)(L.sky << 1);
    uint8_t a = p[0], b = p[1], i = (uint8_t)(4u - k);
    if (!k) {
        uint8_t *q = (uint8_t *)fx_pal;
        q[0] = a; q[1] = b;
        memcpy(q + 2, q, sizeof(fx_pal) - 2u);
        return;
    }
    uint8_t vr = 0, vg = 0, vb = 0;
    for (; i; i--) { vr += a & 15u; vg += a >> 4; vb += b; }
    uint8_t *q = FX_LUT;
    for (i = 16; i; i--) {
        q[0] = vr >> 2; q[16] = (uint8_t)(vg << 2) & 0xF0u; q[32] = vb >> 2;
        q++;
        vr += k; vg += k; vb += k;
    }
    fx_mix(cur_pal, (uint8_t *)fx_pal);
}
#define FX_PAL_SEND() (pal_addr = (const uint8_t *)fx_pal, pal_on = 1)

// the closed view turns round: everything is loaded again
static void view_turn(void) {
    view_rev = pair_rev;
    view_set();
    fx = FX_LOAD;
    fx_k = 0;
    img_shown_l = img_shown_h = 0xFF;
    col_next = view >> 4;
    fx_colours(0);
}

// sprite pairs of the new view, up to pr_n -> queued (pr_n: what is left of it)
uint8_t pr_n;
uint8_t *pr_q;
static void pairs_copy(void) __naked {
    __asm
        ld      a, (_fx_pair)
        ld      c, a                    ; c = the pair
        ld      l, a
        ld      h, #0
        add     hl, hl
        add     hl, hl
        ld      de, #_pair_tab + 3
        add     hl, de
        ld      de, (_pr_q)
1$:
        bit     7, c
        jr      NZ, 9$
        ld      a, (hl)
        or      a, a
        jr      Z, 3$
        ld      a, (_pr_n)
        or      a, a
        jr      Z, 9$
        dec     a
        ld      (_pr_n), a
        ; VRAM: 0x4000 + 64 x the pair
        ld      a, c
        rrca
        rrca
        ld      b, a
        and     a, #0xC0
        ld      (de), a
        inc     e
        ld      a, b
        and     a, #0x3F
        or      a, #0x40
        ld      (de), a
        inc     e
        dec     hl
        ld      a, (hl)                 ; bank
        ld      (de), a
        inc     e
        dec     hl
        dec     hl
        ld      a, (_pair_rev)
        or      a, a
        jr      Z, 2$
        ld      a, #64
2$:
        add     a, (hl)
        ld      (de), a
        inc     e
        inc     hl
        ld      a, #0
        adc     a, (hl)
        ld      (de), a
        inc     e
        inc     hl
        inc     hl
        ld      a, #2
        ld      (de), a
        inc     e
        ld      a, (_q_n)
        inc     a
        ld      (_q_n), a
3$:
        inc     hl
        inc     hl
        inc     hl
        inc     hl
        inc     c
        jr      1$
9$:
        ld      a, c
        ld      (_fx_pair), a
        ret
    __endasm;
}
static uint8_t pairs_reload(uint8_t room) {     // blocks -> blocks queued
    uint8_t n = room >> 1;
    if (n > (uint8_t)(QUEUE_MAX - q_n)) n = (uint8_t)(QUEUE_MAX - q_n);
    pr_n = n;
    pr_q = QUEUE + (uint8_t)((uint8_t)(q_n << 2) + (uint8_t)(q_n << 1));
    pairs_copy();
    return (uint8_t)((uint8_t)(n - pr_n) << 1);
}

static void psg_off(void) { PSG = 0x9F; PSG = 0xBF; PSG = 0xDF; PSG = 0xFF; }

static void level_start(uint8_t n) {
    static const uint8_t regs[] = { 0x26, 0x80, 0xA2, 0x81, 0xFF, 0x82, 0xFF, 0x85, 0xFB, 0x86, 0x00, 0x87, 0xFF, 0x8A };
    disable_interrupts();
    mus_on = 0;
    psg_off();
    for (uint8_t i = 0; i < sizeof(regs); i++) VDP_CMD = regs[i];
    lv = &gg_levels[n];
    memcpy(&L, lv, sizeof(L));
    level_no = n;
    fx = FX_IDLE; view_rev = pair_rev = 0; cv_n = 0;
    memset(pair_tab, 0, sizeof(pair_tab));
    SLOT2 = L.b_misc;
    memcpy(scratch_buf, L.coltab, 256);
    beat_p = L.beats; beat_f = 0; beat_c = 0;
    memset(act, 0, sizeof(act));
    memset(anim_tab, 0, sizeof(anim_tab));
    anim_hi = anim_i = anim_f = anim_tick = 0;
    level_top_px = L.top; level_top_px <<= 4;
    cam_px = 0; scroll_acc = 0;
    cam_py = MAP_Y0 + 128u;
    cam_py_max = 1024u - 128u;
    max_scroll_px = (uint16_t)(L.w - 10u) << 4;
    level_max_fall_7 = L.flags;
    saw_on = L.saws;
    cube_mirror = 0; ship_tilt = SHIP_FRAME_LEVEL; ufo_tilt = UFO_FRAME_LEVEL;
    cam_portal_y = 0;
    player_init(&player, 0, 240);
    player.orb_buffered = 0;
    player.y_base = Y_BASE_MAX;
    player_draw_dy_snap();
    col_loaded = 0xFFFF;
    lo_i = 0;
    vis_a = (uint16_t)L.obj;
    vis_b = (uint16_t)L.deco;
    rod_pulse = rod_fake = deco_big = 0;
    obj_tick = obj_f = coin_tick = coin_f = 0;
    ST_OFS[0] = 0;
    img_shown_l = img_shown_h = 0xFF;
    band = band_for(cam_py);
    rec_i = 0; rec_p = L.rec; rec_bank = L.b_rec;
    SLOT2 = L.b_misc;
    rec_goal = L.recn[0];
    cam_col = 0;
    SLOT2 = L.b_idx;
    pal_q = L.pal;
    cur_pal = *(const uint8_t *const *)(pal_q + 2); cur_pal_bank = pal_q[4];
    pal_q += 5;
    pal_next = *(const uint16_t *)pal_q;
    pal_addr = cur_pal; pal_bank = cur_pal_bank; pal_on = 1;
    sat_n = 0; a_n = 0; row_on = 0; col_on = 0;
    view_set();
    while (rec_i != rec_goal) { records_take(QUEUE_MAX - 2u); win_upload(); pal_on = 0; }
    q_n = 0;
    for (col_next = 0; col_next < 11u; col_next++) { col_on = 0; column_prepare(col_next); win_upload(); }
    col_goal = 11;
    col_on = 0;
    mus_frame = 0;
    if (L.song != 255u) {
        const GgSong *s = &gg_songs[L.song];
        mus_bank = s->bank; mus_p = s->p;
        mus_loop_bank = s->loop_bank; mus_loop = s->loop;
        mus_on = 1;
    }
    vbl_n = 0;
    (void)VDP_CMD;
    enable_interrupts();
}

const uint8_t start_level = 0;          // (gg/tools/route.py writes it into the ROM)

static uint8_t level_next(void) { return ((uint8_t)(level_no + 1u) < gg_level_count) ? (uint8_t)(level_no + 1u) : 0; }

void main(void) {
    disable_interrupts();
    _shadow_OAM_OFF = 1;
    add_VBL(vbl);
#if defined(DEBUG_GODMODE)
    debug_mode = 1;
#endif
    level_start(*(const volatile uint8_t *)&start_level);
    set_interrupts(VBL_IFLAG);
    uint8_t vis_n = vbl_n, prev = 0;

    for (;;) {
        PROF(1);    // input, scrolling
        uint8_t joy = joypad();
        if (joy & J_B) joy |= J_A;              // both buttons jump (GBDK: J_B is button 1)
#ifdef DEBUG_PROFILE
        joy = bot_joy;
#endif
        uint8_t down = joy & (uint8_t)~prev;
        if (down & (J_START | J_RIGHT | J_LEFT)) {      // the next level, or the one before
            level_start((down & J_LEFT) ? (uint8_t)((level_no ? level_no : gg_level_count) - 1u) : level_next());
            vis_n = vbl_n; prev = joy;
            continue;
        }
        prev = joy;
        if (cam_px < max_scroll_px) {
            uint16_t s = (uint16_t)scroll_acc + SCROLL_SPEED_FP;
            cam_px += (uint8_t)(s >> 8);
            scroll_acc = (uint8_t)s;
        } else {
            level_start(level_next());
            vis_n = vbl_n;
            continue;
        }
        player.world_x = cam_px;
        uint16_t cc = cam_px >> 4;
        if (cc != cam_col) {
            cam_col = cc;
            SLOT2 = L.b_misc;
            if (cc < L.rec_cols) rec_goal = L.recn[cc];
            col_goal = cc + 11u;
            if (col_goal > L.w) col_goal = L.w;
        }

        PROF(2);    // objects
        if ((joy & J_A) && !(player.last_joy & J_A) && player.vel_y.w != 0 &&
            player.mode != MODE_UFO && player.mode != MODE_SHIP) player.orb_buffered = 1;
        objects_logic(joy);

        PROF(3);    // physics
        {
            uint8_t ly = player.world_y.b.h;
            if (ly < 48u && player.y_base > level_top_px) {
                uint8_t d = (player.y_base - level_top_px > 128u) ? 128u : (uint8_t)(player.y_base - level_top_px);
                player.y_base -= d;
                player.world_y.b.h = (uint8_t)(ly + d);
                col_loaded = 0xFFFF;
            } else if (ly >= 208u && player.y_base < Y_BASE_MAX) {
                uint8_t d = (Y_BASE_MAX - player.y_base > 128u) ? 128u : (uint8_t)(Y_BASE_MAX - player.y_base);
                player.y_base += d;
                player.world_y.b.h = (uint8_t)(ly - d);
                col_loaded = 0xFFFF;
            }
        }
        if (cc != col_loaded) { map_columns_load(cc); col_loaded = cc; }
        uint8_t died = player_update(&player, joy, collision_columns, 16);
#if defined(DEBUG_GODMODE)
        died = 0; player.dead = 0;
#endif
        if (died) {
            level_start(level_no);
            vis_n = vbl_n;
            continue;
        }

        PROF(4);    // camera
        update_camera_y();
        view_set();

        PROF(5);    // what the window sends: tiles, a column or a row of the map, colours, animated tiles
        // they take turns: a row at once; the tiles of the next columns; a column when its tiles are there
        row_on = col_on = cv_n = 0;
        if (fx == FX_IDLE && player.reversed != view_rev) curtain_start();
        if (fx == FX_CLOSE) {
            if (cu_open_l == cu_open_r || mirror_instant) {
                fx = FX_CLOSED;
                cu_open_r = cu_open_l;
                pair_rev = player.reversed;
                fx_pair = 0;
            }
        } else if (fx == FX_CLOSED && fx_pair == 128u) view_turn();
        if (fx == FX_CLOSE || fx == FX_CLOSED) curtain_frame();
        {
            uint8_t t = (uint8_t)(cam_py >> 4), b = (uint8_t)((cam_py + 143u) >> 4), r = 0;
            if (t < (uint8_t)(band + 1u) && band > L.top) r = --band;
            else if (b > (uint8_t)(band + 12u) && band < 51u) { band++; r = (uint8_t)(band + 13u); }
            if (r) {
                if (fx != FX_CLOSED) row_prepare(r);
                if (fx == FX_CLOSE || fx == FX_CLOSED) curtain_row(r);
            }
        }
        uint8_t blocks = 0;
        q_n = 0;
        if (rec_i != rec_goal && !row_on) blocks = records_take(RECORDS_A_FRAME);
        if (row_on) ;
        else if (fx == FX_LOAD) {
            if (fx_k++)     // (the first frame works the colours out)
            while (col_next < col_goal && col_on < 2u) { column_prepare(col_next); col_next++; }
        } else if (fx != FX_CLOSE && fx != FX_CLOSED && col_next < col_goal && rec_i == rec_goal && !blocks &&
                   (fx != FX_FADE || (fx_k & 1u))) { column_prepare(col_next); col_next++; }
        if (fx == FX_CLOSED) {                  // the sprites' tiles in what the window has left (a column: ~6 tiles)
            uint8_t n = (uint8_t)(blocks + (uint8_t)(cv_n * 6u) + (row_on ? 6u : 0));
            if (n < 28u) blocks += pairs_reload((uint8_t)(28u - n));
        }
        pal_on = 0;
        if (cam_px >= pal_next) {
            SLOT2 = L.b_idx;
            const uint8_t *q = pal_q;
            do {
                cur_pal = *(const uint8_t *const *)(q + 2); cur_pal_bank = q[4];
                q += 5;
                pal_next = *(const uint16_t *)q;
            } while (cam_px >= pal_next);
            pal_q = q;
            pal_addr = cur_pal; pal_bank = cur_pal_bank; pal_on = 1;
        }
        if (fx == FX_LOAD) {
            if (pal_on) fx_colours(0);
            FX_PAL_SEND();
            if (col_next == col_goal && rec_i == rec_goal) { fx = FX_FADE; fx_k = 0; }
        } else if (fx == FX_FADE) {
            // a quarter every 2 frames: worked out in one, sent in the next
            pal_on = 0;
            if (!(fx_k & 1u) && (row_on || blocks > 6u)) ;      // a busy frame: the colours wait for the next
            else if (++fx_k == 8u || mirror_instant) {
                fx = FX_IDLE;
                pal_addr = cur_pal; pal_bank = cur_pal_bank; pal_on = 1;
            } else if (fx_k & 1u) fx_colours((uint8_t)((uint8_t)(fx_k + 1u) >> 1));
            else FX_PAL_SEND();
        }

        PROF(8);    // sprites
        rod_pulse_update();
        ST_OFS[1] = deco_set;
        if (++obj_tick >= 5u) { obj_tick = 0; obj_f = (uint8_t)(obj_f + 2u) & 7u; }
        ST_OFS[2] = obj_f;
        if (++coin_tick >= 5u) { coin_tick = 0; coin_f += 2; if (coin_f >= 12u) coin_f = 0; }
        ST_OFS[3] = coin_f;
        {
            uint8_t q0 = q_n;
            player_draw();
            if (q_n != q0) blocks += 4;
        }
        if (fx == FX_CLOSED || fx == FX_LOAD) sat_n = 0;    // nothing shows
        else {
            vis_p = vis_a; draw_objects(); vis_a = vis_p;
            if (sat_n < SPR_MAX) { vis_p = vis_b; draw_objects(); vis_b = vis_p; }
            if (view_rev) sprites_turn();
            if (fx == FX_CLOSE) curtain_sprites();
        }

        // a step of the animated tiles: a sixth of them a frame, like the GBC (a step every 6 frames)
        a_n = 0;
        if (anim_i < anim_hi) {
            uint8_t m = (uint8_t)(blocks + ((row_on | col_on) ? 6u : 0));
            uint8_t n = (m < TILES_A_FRAME) ? (uint8_t)(TILES_A_FRAME - m) : 0, w = (uint8_t)((uint8_t)(anim_hi + 5u) / 6u);
            if (n > w) n = w;
            if (n > (uint8_t)(anim_hi - anim_i)) n = (uint8_t)(anim_hi - anim_i);
            a_ptr = anim_tab + (uint16_t)anim_i * 5u;
            a_ofs = (uint8_t)(anim_f << 5);
            a_n = n;
            anim_i += n;
        }
        if (++anim_tick >= 6u && anim_i >= anim_hi) {
            anim_tick = 0;
            anim_i = 0;
            if (++anim_f >= 3u) anim_f = 0;
            while (anim_hi && !anim_tab[(uint16_t)(uint8_t)(anim_hi - 1u) * 5u + 1u]) anim_hi--;
#ifdef DEBUG_PROFILE
            anim_steps++;
#endif
        }

        PROF(6);    // wait for line 168
        {
            uint8_t v;
            while (vbl_n == vis_n) {
                v = VCOUNTER;
                if (v >= 168u && v < 192u) break;
            }
            if (vbl_n != vis_n) {
                // past line 192 already: is there time left before line 24?
                uint8_t need = (uint8_t)(18u + (uint8_t)((uint8_t)(blocks + a_n) * 3u) + (row_on ? 14u : 0) + (uint8_t)((uint8_t)(col_on + cv_n) * 20u));
                v = VCOUNTER;
                uint8_t left = (v >= 192u) ? ((v < 0xD5u) ? (uint8_t)(30u + (uint8_t)(255u - v)) : (uint8_t)(24u + (uint8_t)(255u - v))) : 0;
                if ((uint8_t)(vbl_n - vis_n) != 1u || left < need) {
                    do v = VCOUNTER; while (v < 168u || v >= 192u);
                }
            }
        }
        PROF(7);
        win_upload();
        {
            uint8_t v = VCOUNTER;
            uint8_t before = (v >= 168u && v < 192u);
            enable_interrupts();
            __asm__("nop");
            vis_n = (uint8_t)(vbl_n + before);
        }
    }
}
