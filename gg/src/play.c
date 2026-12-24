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
#include "hud.h"
#include "play.h"
#include "settings.h"
#include "look.h"
#include "over.h"
#include "finish.h"
#include "../gen/looks.h"

#define SLOT2 (*(volatile uint8_t *)0xFFFF)

#ifdef SMS
volatile uint8_t sms_pause, sms_level;
uint8_t sms_mono, sms_pal[32];
void sms_nmi(void) __naked {            // the pause button (gg/tools/build_sms.py puts it at 0x66)
    __asm
        push    af
        ld      a, #5
        ld      (_sms_pause), a
        pop     af
        retn
    __endasm;
}
const uint8_t sms_2bit[16] = { 0, 0, 0, 1, 1, 1, 1, 1, 2, 2, 2, 2, 2, 3, 3, 3 };
void sms_colours(const uint8_t *p) __naked {    // (sms_2bit is within a page: build_sms.py looks)
    (void)p;
    __asm
        ld      de, #_sms_pal
        ld      b, #32
1$:
        push    bc
        ld      b, #>_sms_2bit
        ld      a, (hl)
        rrca
        rrca
        rrca
        rrca
        and     a, #15
        add     a, #<_sms_2bit
        ld      c, a
        ld      a, (bc)
        add     a, a
        add     a, a
        ld      (de), a
        ld      a, (hl)
        inc     hl
        and     a, #15
        add     a, #<_sms_2bit
        ld      c, a
        ld      a, (bc)
        ex      de, hl
        or      a, (hl)
        ld      (hl), a
        ex      de, hl
        ld      a, (hl)
        inc     hl
        and     a, #15
        add     a, #<_sms_2bit
        ld      c, a
        ld      a, (bc)
        rlca
        rlca
        rlca
        rlca
        ex      de, hl
        or      a, (hl)
        ld      (hl), a
        ex      de, hl
        inc     de
        pop     bc
        djnz    1$
        ret
    __endasm;
}
#endif

// fixed places (page aligned for the drawing code); the stack is above them
#define ROW_BUF ((uint8_t *)0xD900)     // 128: a map row
#define QUEUE   ((uint8_t *)0xD980)     // 21 x 6: tiles to send
// 0xDA00, 0xDB00: the sprites (hud.h)
#define ST_OFS  ((uint8_t *)0xDBF0)     // 6: byte offset of the state shown, by object kind
#define QUEUE_MAX 20

#define RECORDS_A_FRAME 11              // tiles for the columns to come: they have ~6 frames
#ifndef TRAIL_LINE
#define TRAIL_LINE 148u                 // later than this no trail
#endif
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
extern uint16_t stat_jumps;             // (src/stats.c)
extern uint8_t practice;
uint8_t debug_mode;
uint8_t mirror_instant;
uint16_t cam_portal_y;
static uint16_t level_map_h = 64;

// ---- music (one frame of register writes each VBlank)
const uint8_t *mus_p;
uint8_t mus_bank, mus_on;
const uint8_t *mus_loop;
uint8_t mus_loop_bank;
volatile uint8_t vbl_n;
volatile uint16_t mus_frame;

// ---- a recorded sound (gg/tools/sfx.py) over the song: its channels are the song's again once it is over
// and the song has written them a note
volatile uint8_t sfx_on;                // its channels, 0: none
static const uint8_t *sfx_p;
static uint8_t held, mus_pan = 0xFF, sh_ch;
static uint8_t sh[8], sh_hi[4];         // the song's last writes to them (0: none yet)

void sfx_play(const uint8_t *p) {
    if (!setting_sfx_enabled) return;
    disable_interrupts();
    uint8_t s2 = SLOT2;
    SLOT2 = gg_over_bank;
    sfx_on = *p++;
    SLOT2 = s2;
    sfx_p = p;
    held = sfx_on;
    GG_SOUND_PAN = 0xFF;
    memset(sh, 0, 8); memset(sh_hi, 0, 4);
    enable_interrupts();
}
void sfx_stop(void) {
    disable_interrupts();
    sfx_on = held = 0;
    PSG = 0x9F; PSG = 0xBF; PSG = 0xDF; PSG = 0xFF;
    enable_interrupts();
}
// The play (0) or quit (1) recording as it is, with a fade to black of the colours at p or without one. All stands
// still until it is over (0.8 s). 0: the sounds are off, nothing happened
extern const uint8_t *pcm_p, *pcm_pal;
extern uint8_t pcm_n, pcm_fade;
void pcm_run(void);
uint8_t pcm_play(uint8_t quit, uint8_t fade, const uint8_t *p) {
    if (!setting_sfx_enabled) return 0;
    disable_interrupts();
    uint8_t s2 = SLOT2, rc = RAM_CONTROL;
    RAM_CONTROL = 0;
    SLOT2 = gg_pcm_bank;
    GG_SOUND_PAN = 0xFF;
    sfx_on = 0;
    pcm_p = (const uint8_t *)(quit ? A_PCM_QUIT : A_PCM_PLAY);
    pcm_n = quit ? N_PCM_QUIT : N_PCM_PLAY;
    pcm_fade = fade ? 0 : 128u;
#ifdef SMS
    sms_colours(p);                     // (32 bytes twice: the colour memory goes round)
    memcpy(scratch_buf, sms_pal, 32); memcpy(scratch_buf + 32, sms_pal, 32);
    scratch_buf[sms_level ? 19 : 31] = scratch_buf[sms_level ? 51 : 63] = 0;
    p = scratch_buf;
#endif
    pcm_pal = p;
    pcm_run();
    held = mus_on ? 15u : 0;            // (the song's channels: silent up to its next notes)
    if (mus_on) GG_SOUND_PAN = mus_pan;
    memset(sh, 0, 8); memset(sh_hi, 0, 4);
    SLOT2 = s2;
    RAM_CONTROL = rc;
    enable_interrupts();
    return 1;
}
static const uint8_t ch_bit[4] = { 1, 2, 4, 8 };
static void mus_held(const uint8_t *q, uint8_t n) {
    for (; n; n--) {
        uint8_t b = *q++, r = 0xFF;
        if (b & 0x80u) { r = (uint8_t)(b >> 4) & 7u; sh_ch = r >> 1; }
        if (held & ch_bit[sh_ch]) {
            if (r == 0xFFu) sh_hi[sh_ch] = b | 0x40u;       // (bit 6 is not used)
            else sh[r] = b;
        } else PSG = b;
    }
}
static void sfx_frame(void) {
    if (sfx_on) {
        uint8_t s2 = SLOT2;
        SLOT2 = gg_over_bank;
        const uint8_t *q = sfx_p;
        uint8_t n = *q++;
        if (n != 0xFFu) {
            for (; n; n--) PSG = *q++;
            sfx_p = q;
            SLOT2 = s2;
            return;
        }
        SLOT2 = s2;
        for (n = 0; n < 4u; n++) if (held & ch_bit[n]) PSG = 0x9Fu | (uint8_t)(n << 5);
        sfx_on = 0;
        GG_SOUND_PAN = mus_on ? mus_pan : 0xFFu;
    }
    if (!mus_on) { held = 0; return; }
    for (uint8_t c = 0; c < 4u; c++) {
        uint8_t r = (uint8_t)(c << 1);
        if (!(held & ch_bit[c]) || !sh[r] || !sh[(uint8_t)(r + 1u)] || (c != 3u && !sh_hi[c])) continue;
        PSG = sh[r];
        if (c != 3u) PSG = sh_hi[c];
        PSG = sh[(uint8_t)(r + 1u)];
        held &= (uint8_t)~ch_bit[c];
    }
}

__sfr __at 0x7E VCNT;
__sfr __at 0xBF VCTRL;
volatile uint8_t split_x, z_line, z_ev, z_low, zs_sky, zs_low;       // (shim.c)
#ifdef SMS
volatile uint8_t sms_send;         // the colours in sms_pal are still to go out (win_upload)
static void sms_send_now(void) __naked {        // (keeps de)
    __asm
        xor     a, a
        ld      (_sms_send), a
        out     (0xBF), a
        ld      a, #0xC0
        out     (0xBF), a
        ld      hl, #_sms_pal
        ld      c, #0xBE
        jp      _outi32
    __endasm;
}
#endif
static void vbl(void) {
#ifdef DEBUG_PROFILE
    uint8_t m = gpmark;
    PROF(9);
#endif
    vbl_n++;
#ifdef SMS
    if (sms_pause) sms_pause--;
    if (sms_send && VCNT >= 192u) sms_send_now();
    if (sms_level) { VCTRL = 23; VCTRL = 0x8A; }
#endif
    if (z_line) { VCTRL = 0; VCTRL = 0x88; z_ev = 1; }
    uint8_t rc = RAM_CONTROL;           // (the save may be in slot 2)
    if (rc) RAM_CONTROL = 0;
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
            mus_frame = 0;
            mus_again = 1;
        }
        if (h == 0x7E) {
            mus_on = 0;
            PSG = 0x9F; PSG = 0xBF; PSG = 0xDF; PSG = 0xFF;
        } else {
            if (h & 0x80) { mus_pan = *q++; if (!sfx_on) GG_SOUND_PAN = mus_pan; }
            h &= 0x7F;
            if (held) { mus_held(q, h); q += h; }
            else for (; h; h--) PSG = *q++;
            mus_p = q;
        }
        SLOT2 = s2;
    }
    if (held) sfx_frame();
    if (rc) RAM_CONTROL = rc;
#ifdef DEBUG_PROFILE
    PROF(m);
#endif
}

static uint8_t fur_beats_poll(void);
#include "../gen/shared.h"

GgLevel L;                       // a copy in RAM: fixed addresses

// ---- the song's hits
const uint8_t *beat_p;
uint16_t beat_f;
uint8_t beat_c, beat_bank;
const uint8_t *beat_0;
volatile uint8_t mus_again;
static uint8_t fur_beats_poll(void) {
    if (mus_again) { mus_again = 0; beat_p = beat_0; beat_f = 0; beat_c = 0; }
    if (mus_frame < beat_f) return 0;
    uint8_t c = beat_c;
    SLOT2 = beat_bank;
    beat_f = *(const uint16_t *)beat_p;
    beat_c = beat_p[2];
    beat_p += 3;
    return c;
}

// ---- what win_upload sends
uint8_t u_on, u_hs, u_vs, sat_n, q_n;
uint8_t a_n, a_ofs;                     // animated tiles: entries from a_ptr, their frame's offset
const uint8_t *a_ptr;
uint8_t col_on, row_on, pal_on, pal_bank;
uint16_t row_addr;
const uint8_t *pal_addr;
#define COLS_MAX 2
uint8_t col_buf[COLS_MAX * 14 * 8];     // col_on map columns, 112 bytes each
uint16_t col_addrs[COLS_MAX];
uint8_t cell_n;                         // single map cells: name table address, upper 4 bytes, lower 4
#define CELLS_MAX 4
uint8_t cell_buf[CELLS_MAX * 10];
uint8_t cv_n, cv_x[3];                  // the curtain: name table columns (tiles) to cover with the sky
uint8_t cv_rows[28];                    // its first tile in each name table row (low byte)
uint8_t anim_tab[160 * 5];              // VRAM command (0: free), bank, address

// ---- the parallax: the sky's 24 tiles are drawn again where the pattern is now, only those that change (~14)
uint8_t sky_n, sky_bank;                // to send: tiles, their list
const uint8_t *sky_q;
uint8_t sky_at, sky_drift;       // the place shown (0..63), the pattern's own way
uint8_t sky_was;                 // the place before this step: a frame without time left does not send it
static uint8_t sky_end;                 // the last upload's end, in lines from line 168 on
uint8_t sky_t[6], sky_i;         // the last 6 frames: lines of work and upload without the sky
#ifndef SKY_SPARE
#define SKY_SPARE 32u
#endif
#ifdef DEBUG_PROFILE
uint16_t sky_skips;
#endif
#ifndef SMS
static void *sky_sp;
#endif
static void sky_step(uint8_t p) {
    p &= 63u;
    uint8_t d = (uint8_t)(p - sky_at) & 63u;
    if (!d) return;
    if (d > 4u) d = 0;                  // (all of them)
    sky_was = sky_at;
    sky_at = p;
    SLOT2 = gg_sky_bank;
    const uint8_t *q = (const uint8_t *)(((uint16_t)(uint8_t)(0x80u + d) << 8) | (uint8_t)(p << 2));
    sky_n = *q++;
    sky_bank = gg_sky_bank + *q++;
    sky_q = *(const uint8_t *const *)q;
}
void sky_start(void) {                  // all of it, with the next upload
    sky_at = 32; sky_drift = 0;
    sky_step(0);
}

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

#ifdef SMS
// The colours go out at the first of these places reached after the last line: during the 192 lines each byte would be a
// dot in the picture or its border
static void sms_try(void) __naked {
    __asm
        ld      a, (_sms_send)
        or      a, a
        ret     Z
        in      a, (0x7E)
        cp      a, #192
        ret     C
        cp      a, #250
        ret     NC
        jp      _sms_send_now
    __endasm;
}
#endif

void win_upload(void) __naked {
#ifdef SMS
    __asm
        ld      a, (_pal_on)            ; 2: worked out already
        or      a, a
        jr      Z, 80$
        ld      (_sms_send), a
        dec     a
        jr      NZ, 80$
        ld      (_sms_send), a          ; (not in the middle of this)
        ld      a, (_pal_bank)
        ld      (0xFFFF), a
        ld      hl, (_pal_addr)
        call    _sms_colours
        xor     a, a                    ; the borders
        ld      (_sms_pal + 19), a
        inc     a
        ld      (_sms_send), a
80$:
    __endasm;
#endif
    __asm
        di
        ld      a, #0xA2                ; screen off
        out     (0xBF), a
        ld      a, #0x81
        out     (0xBF), a
#ifdef SMS
        ld      a, #23                  ; the next line interrupt: line 23's end (the frame's may be held up past line 0)
        out     (0xBF), a
        ld      a, #0x8A
        out     (0xBF), a
#endif
        ld      a, (_u_hs)
        out     (0xBF), a
        ld      a, #0x88
        out     (0xBF), a
        ld      a, (_u_vs)
        out     (0xBF), a
        ld      a, #0x89
        out     (0xBF), a
        ; sprite table
#ifdef SMS
        ld      a, #18                  ; (MASKS)
#else
        xor     a, a
#endif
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
#ifdef SMS
        ld      a, #0xA4
#else
        ld      a, #0x80
#endif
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
#ifdef SMS
        call    _sms_try
        ; the borders: a column of the map
        ld      a, (_sd_r)
        cp      a, #255
        jr      Z, 82$
        add     a, a
        ld      e, a
        ld      d, #0x78
        ld      hl, (_sd_p)
        ld      bc, #0x07BE
81$:
        .rept 4
        ld      a, e
        out     (0xBF), a
        ld      a, d
        out     (0xBF), a
        outi
        inc     b
        outi
        inc     b
        inc     hl
        inc     hl
        ld      a, e
        add     a, #64
        ld      e, a
        .endm
        inc     d
        djnz    81$
82$:
        ; black ones
        ld      a, (_sd_n)
        or      a, a
        jr      Z, 86$
        .db     0x08                    ; ex af, af (alternate)
        ld      a, (_sd_b)
        add     a, a
        ld      e, a
        ld      c, #0xBE
        ld      hl, #0x09FB             ; (SMS_BLACK)
84$:
        ld      d, #0x78
        ld      b, #7
85$:
        .rept 4
        ld      a, e
        out     (0xBF), a
        ld      a, d
        out     (0xBF), a
        out     (c), l
        ld      a, e
        add     a, #64
        out     (c), h
        ld      e, a
        .endm
        inc     d
        djnz    85$
        ld      a, e
        add     a, #2
        and     a, #63
        ld      e, a
        .db     0x08
        dec     a
        jr      Z, 86$
        .db     0x08
        jr      84$
86$:
#endif
        ; single cells
        ld      a, (_cell_n)
        or      a, a
        jr      Z, 47$
        ld      hl, #_cell_buf
        ld      c, #0xBE
46$:
        ld      e, (hl)
        inc     hl
        ld      d, (hl)
        inc     hl
        ld      b, a
        ld      a, e
        out     (0xBF), a
        ld      a, d
        out     (0xBF), a
        ld      a, b
        outi
        outi
        outi
        outi
        .db     0x08                    ; ex af, af (alternate)
        ld      a, e
        add     a, #64                  ; (a map row starts at a multiple of 128)
        out     (0xBF), a
        ld      a, d
        out     (0xBF), a
        .db     0x08                    ; ex af, af (alternate)
        outi
        outi
        outi
        outi
        dec     a
        jr      NZ, 46$
47$:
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
        xor     a, c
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
#ifdef SMS
        call    _sms_try
#endif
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
        ld      c, #0xBE                ; (0 after the curtain)
        call    _outi128
50$:
#ifdef SMS
        call    _sms_try
#else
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
#endif
60$:
        ; the sky's tiles: the list through the stack pointer (interrupts are off)
        ld      a, (_sky_n)
        or      a, a
        jr      Z, 70$
        ld      e, a
        xor     a, a
        ld      (_sky_n), a
        ld      a, (_sky_bank)
        ld      (0xFFFF), a
#ifdef SMS                                      // (no stack pointer: the pause button interrupts even so)
        ld      a, e
        ld      de, (_sky_q)
        ld      c, #0xBE
61$:
        .db     0x08                    ; ex af, af (alternate)
        ld      a, (de)
        inc     de
        out     (0xBF), a
        ld      a, (de)
        inc     de
        out     (0xBF), a
        ld      a, (de)
        inc     de
        ld      l, a
        ld      a, (de)
        inc     de
        ld      h, a
#else
        ld      (_sky_sp), sp
        ld      sp, (_sky_q)
        ld      c, #0xBE
61$:
        pop     hl
        ld      a, l
        out     (0xBF), a
        ld      a, h
        out     (0xBF), a
        pop     hl
#endif
        .rept 32
        outi
        .endm
#ifdef SMS
        .db     0x08
        dec     a
        jp      NZ, 61$
#else
        dec     e
        jp      NZ, 61$
        ld      sp, (_sky_sp)
#endif
70$:
#ifdef SMS
        call    _sms_try                ; the colours, if they were not due before (else line 192's interrupt sends them)
        in      a, (0x7E)               ; before line 24: the line interrupt does it
        sub     a, #24
        cp      a, #144
        jr      NC, 71$
#endif
        ld      a, (_u_on)              ; screen on (not while a level loads)
        out     (0xBF), a
        ld      a, #0x81
        out     (0xBF), a
#ifdef SMS
71$:
#endif
#ifdef DEBUG_PROFILE
        ld      a, #7                   ; (gg/tools/route.py: the line)
        ld      (_gpmark), a
#endif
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
uint16_t vis_a, vis_b;           // of the objects the player uses, of the decorations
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
        push    ix                      ; ix = viewb, iy = yb
        ld      ix, (_viewb)
        ld      iy, (_yb)
        ld      hl, (_vis_p)
        ; past the objects left behind
1$:
        ld      a, (hl)
        .db     0xDD, 0x95              ; sub a, ixl
        inc     hl
        ld      a, (hl)
        .db     0xDD, 0x9C              ; sbc a, ixh
        jp      P, 11$
        ld      de, #7
        add     hl, de
        jr      1$
11$:
        dec     hl
        ld      (_vis_p), hl
2$:
        ld      a, (hl)
        inc     hl
        .db     0xDD, 0x95              ; sub a, ixl
        ld      e, a                    ; e = sprite x
        ld      a, (hl)
        inc     hl
        .db     0xDD, 0x9C              ; sbc a, ixh
        jp      NZ, 90$                 ; (sorted by x: the rest is further right)
        ld      a, e
        cp      a, #209
        jp      NC, 90$
        ld      a, (hl)
        inc     hl
        .db     0xFD, 0x95              ; sub a, iyl
        ld      d, a                    ; d = sprite y
        ld      a, (hl)
        inc     hl
        .db     0xFD, 0x9C              ; sbc a, iyh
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
        ld      a, (hl)
        inc     hl
        or      a, a
        jr      Z, 10$                  ; (a coin taken)
        ld      b, a
        ; the whole object inside the screen (its sprites are -16 .. 40 from its place): no clipping
        ld      a, d
        sub     a, #24
        cp      a, #103
        jr      NC, 7$
        ld      a, e
        sub     a, #57
        cp      a, #111
        jr      NC, 7$
6$:
        ld      a, (hl)
        inc     hl
        add     a, d
        exx
        ld      (de), a
        inc     e
        exx
        ld      a, (hl)
        inc     hl
        add     a, e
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
        djnz    6$
        jp      10$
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
        cp      a, #SPR_MAX
        jp      C, 2$
90$:
        exx
        ld      a, e
        exx
        cp      a, #SPR_MAX
        jr      C, 91$
        ld      a, #SPR_MAX
91$:
        ld      (_sat_n), a
        pop     ix
        ret
    __endasm;
}

// ---- level state
uint16_t cam_px, view;
uint8_t scroll_acc;
uint16_t max_scroll_px;
uint16_t rec_i, rec_goal;        // upload records done, to do up to this camera column
const uint8_t *rec_p, *rec_q;
uint8_t rec_bank;
uint16_t cam_col, col_next, col_goal;   // map columns written / to write
uint8_t band;                    // first map row in the name table's 14
uint8_t anim_hi;                 // entries of anim_tab in use
uint8_t anim_i, anim_f, anim_tick;
const uint8_t *pal_q;            // the next colour step
uint16_t pal_next, pal_x;         // the next colour step; the camera's x for them (it goes on at the level's end)
uint8_t img_shown_l, img_shown_h;
uint8_t obj_tick, obj_f, coin_tick, coin_f;
uint8_t act[256];                // touchable objects used
uint8_t lo_i;
uint16_t col_loaded;             // collision columns
uint8_t level_no;
#ifdef DEBUG_PROFILE
uint8_t anim_steps;                     // (tools/profile.py: how often a full turn step is done)
#endif

const uint8_t mod14[66] = {
    0,1,2,3,4,5,6,7,8,9,10,11,12,13, 0,1,2,3,4,5,6,7,8,9,10,11,12,13, 0,1,2,3,4,5,6,7,8,9,10,11,12,13,
    0,1,2,3,4,5,6,7,8,9,10,11,12,13, 0,1,2,3,4,5,6,7,8,9
};

typedef struct { const uint8_t *p; uint8_t bank, set; } ColRef;

// ---- cells with a second look (bg_stream.c): fading objects, by their place on the screen (faded with the left
// edge at 43 .. 127), and bricks, gone when broken. swap_a .. swap_b - 1: the fading ones faded now
#define BROKEN_MAX 8u                   // (as many as can still be on the screen)
uint16_t broken_c[BROKEN_MAX];
uint8_t broken_r[BROKEN_MAX];
uint8_t broken_n;                       // (bg_stream.h)
uint8_t broken_i, broken_todo;
uint8_t swap_a, swap_b, swap_re;
extern uint8_t view_rev;

void brick_break(uint16_t col, uint8_t row) BANKED {
    broken_c[broken_i] = col;
    broken_r[broken_i] = row;
    broken_todo |= (uint8_t)(1u << broken_i);
    broken_i = (uint8_t)(broken_i + 1u) & (BROKEN_MAX - 1u);
    if (broken_n < BROKEN_MAX) broken_n++;
    col_loaded = 0xFFFF;
}
static const Swap *swap_brick(uint8_t i) {      // broken brick i in the list
    const Swap *s = L.swaps;
    uint16_t c = broken_c[i];
    uint8_t r = broken_r[i];
    while (s->c < c || (s->c == c && s->r != r)) s++;
    return (s->c == c) ? s : 0;
}
static void swap_words(const Swap *s, uint8_t look, uint8_t *up, uint8_t *low) {
    const uint8_t *w = (const uint8_t *)s->look[look];
    if (view_rev) {
        up[0] = w[2]; up[1] = w[3] ^ 2u; up[2] = w[0]; up[3] = w[1] ^ 2u;
        low[0] = w[6]; low[1] = w[7] ^ 2u; low[2] = w[4]; low[3] = w[5] ^ 2u;
    } else {
        memcpy(up, w, 4);
        memcpy(low, w + 4, 4);
    }
}
static uint8_t swap_x(uint16_t c) {             // its byte in a name table row
    uint8_t x = (uint8_t)c;
    if (view_rev) x = (uint8_t)-x;
    return (uint8_t)((uint8_t)(x & 15u) << 2);
}
static void swap_put(const Swap *s, uint8_t look) {     // this frame, if its row is there
    uint8_t r = s->r;
    if ((uint8_t)(r - band) >= 14u || (uint16_t)(col_next - 1u - s->c) > 15u) return;
    static uint8_t *const at[CELLS_MAX] = { cell_buf, cell_buf + 10, cell_buf + 20, cell_buf + 30 };
    uint8_t *q = at[cell_n++];
    uint16_t a = 0x7800u + ((uint16_t)mod14[r] << 7) + swap_x(s->c);
    q[0] = (uint8_t)a; q[1] = (uint8_t)(a >> 8);
    swap_words(s, look, q + 2, q + 6);
}
// Once a frame in a level with them, after the map's row and columns of the frame are made
static void swaps_update(void) {
    SLOT2 = L.b_misc;
    if (broken_todo) {
        for (uint8_t i = 0, b = 1; i < BROKEN_MAX; i++, b <<= 1) {
            if (!(broken_todo & b)) continue;
            const Swap *s = swap_brick(i);
            broken_todo &= (uint8_t)~b;
            if (s) swap_put(s, 1);
            break;
        }
    }
    // screen x of a column: c * 16 - view (mirrored: 144 - that)
    uint16_t in = view + (view_rev ? 102u : 128u), out = view + (view_rev ? 17u : 43u);
    while (swap_b < L.n_swap && cell_n < CELLS_MAX) {
        const Swap *s = L.swaps + swap_b;
        if ((s->c << 4) >= in) break;
        swap_b++;
        if (!s->kind) swap_put(s, 1);
    }
    while (swap_a < swap_b && cell_n < CELLS_MAX) {
        const Swap *s = L.swaps + swap_a;
        if ((s->c << 4) >= out) break;
        swap_a++;
        if (!s->kind) swap_put(s, 0);
    }
    // everything was drawn anew (the view turned round): again
    if (swap_re == 255u) return;
    if (swap_re < swap_a) swap_re = swap_a;
    while (swap_re < swap_b && cell_n < CELLS_MAX) {
        const Swap *s = L.swaps + swap_re;
        swap_re++;
        if (!s->kind) swap_put(s, 1);
    }
    if (swap_re >= swap_b) swap_re = 255;
}
// map row r was made in ROW_BUF: its cells at their second look
static void swaps_row(uint8_t r) {
    SLOT2 = L.b_misc;
    for (uint8_t i = swap_a; i < swap_b; i++) {
        const Swap *s = L.swaps + i;
        if (s->kind || s->r != r) continue;
        uint8_t *q = ROW_BUF + swap_x(s->c);
        swap_words(s, 1, q, q + 64);
    }
    for (uint8_t i = 0; i < broken_n; i++) {
        if (broken_r[i] != r || (uint16_t)(col_next - broken_c[i]) > 15u) continue;
        const Swap *s = swap_brick(i);
        if (!s) continue;
        uint8_t *q = ROW_BUF + swap_x(s->c);
        swap_words(s, 1, q, q + 64);
    }
}

#ifdef SMS
void map_columns_load(uint16_t c);      // (side.c: no room here)
#else
static void map_columns_load(uint16_t c) {
    uint8_t r = (uint8_t)(player.y_base >> 4);
    ColRef k[2];
    SLOT2 = L.b_idx;
    memcpy(k, L.mcol + (c << 2), sizeof(k));
    SLOT2 = k[0].bank;
    memcpy(collision_columns, k[0].p + r, 16);
    SLOT2 = k[1].bank;
    memcpy(collision_columns + 16, k[1].p + r, 16);
    for (uint8_t i = 0; i < broken_n; i++) {
        uint16_t d = broken_c[i] - c;
        uint8_t q = (uint8_t)(broken_r[i] - r);
        if (d < 2u && q < 16u) collision_columns[(uint8_t)((uint8_t)d << 4) + q] = 0;
    }
}
#endif

uint8_t view_rev;                       // the mirrored view is shown
uint8_t pair_rev;                       // the sprites loaded are for the mirrored view (turns before view_rev)

static void use_set(uint8_t s) {
    SLOT2 = (uint8_t)(gg_sets_bank + (s >> 3));
    ex_page = (uint8_t)(0x80u + ((s & 7u) << 3));
}

// map column c, one of this frame's (col_on: how many)
void column_prepare(uint16_t c) {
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
    if (L.n_swap) swaps_row(r);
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
uint8_t records_take(uint8_t room) {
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

// The cube, big and mini, has the chosen icon's bank (gg/tools/looks.py). It is never mirrored: the mirrored view
// turns it the other way
static uint8_t cube_id(uint8_t step) { return (view_rev && step) ? (uint8_t)(48u - step) : step; }

// (in small steps, bytes only: as one expression with 16-bit shifts it took 2000 cycles)
static uint8_t qp_b, qp_h, qp_l, qp_n;
static void queue_player(uint8_t id) {
    uint8_t g = player.gravity_flipped;
    if (id == img_shown_l && g == img_shown_h) return;
    img_shown_l = id; img_shown_h = g;
    qp_n = 4;
    if (player.mode == MODE_CUBE) {
        qp_b = gg_icon_bank;
        qp_b += look_icon;
        if (player.mini) {                  // 0xB000 + id x 64
            qp_n = 2;
            qp_h = (uint8_t)(0xB0u + (id >> 2));
            qp_l = (uint8_t)(id << 6);
            goto put;
        }
    } else {
        qp_b = gg_player_bank;
        if (id & 0x80u) qp_b++;
        if (g) qp_b += 2u;
        if (view_rev) qp_b += 4u;
    }
    qp_h = (uint8_t)((id >> 1) | 0x80u);     // 0x8000 + (id & 127) x 128
    if (id & 0x80u) qp_h &= 0xBFu;
    qp_l = (id & 1u) ? 0x80u : 0;
put:;
    uint8_t *q = QUEUE;
    if (q_n) { uint8_t k = q_n; k += k; k += q_n; k += k; q += k; }
    *q++ = 0; *q++ = 0x40; *q++ = qp_b; *q++ = qp_l; *q++ = qp_h; *q = qp_n;
    q_n++;
}

// the level's end: the picture without what is behind the wall
static void queue_cut(uint8_t id) {
    uint16_t a = 0x8000u + ((uint16_t)(id & 127u) << 7);
    if (player.mode == MODE_CUBE) {
        SLOT2 = (uint8_t)(gg_icon_bank + look_icon);
        if (player.mini) a = 0x8000u + 12288u + ((uint16_t)id << 6);
    } else SLOT2 = (uint8_t)(gg_player_bank + (id >> 7) + (player.gravity_flipped ? 2u : 0) + (view_rev ? 4u : 0));
    a = (uint16_t)end_cut((const uint8_t *)a);
    img_shown_l = img_shown_h = 0xFF;
    uint8_t *q = QUEUE + (uint8_t)((uint8_t)(q_n << 2) + (uint8_t)(q_n << 1));
    q[0] = 0; q[1] = 0x40;
    q[2] = gg_player_bank;
    q[3] = (uint8_t)a; q[4] = (uint8_t)(a >> 8);
    q[5] = 4;
    q_n++;
}

static void player_draw(void) {
    uint8_t id, x = (uint8_t)((cam_px < PLAYER_SCREEN_X ? (uint8_t)cam_px : PLAYER_SCREEN_X) + 48u);
    int16_t fy = (int16_t)PLAYER_WORLD_Y() + player_draw_dy - (int16_t)cam_py;
    if (fy < 0) fy = 0;
    else if (fy > 144) fy = 144;
    if (end_st) { x = (uint8_t)(end_x + 48u); fy = end_y; }
    uint8_t y = (uint8_t)((uint8_t)fy + 23u);
    hud_px = (uint8_t)(x - 48u);
    hud_py = (uint8_t)fy;
    hud_tilt = ship_tilt;
    uint8_t g = player.gravity_flipped;
    cube_mirror = g;
    if (player.mode == MODE_SHIP) { if (!end_st) ship_tilt_update(); }
    else if (player.mode == MODE_UFO) ufo_tilt_update();
    if (player.mini) {
        y += 3;
        if (player.mode == MODE_CUBE) id = (uint8_t)(cube_id(cube_turn(cube_step())) >> 1);
        else if (player.mode == MODE_BALL) {
            uint8_t k = 0, st = cube_turn(ball_step());
            while (st >= 3u) { st -= 3u; k++; }
            id = (k >= MINI_BALL_FRAMES) ? (uint8_t)(243u + k - MINI_BALL_FRAMES) : (uint8_t)(PL_MINI + MINI_BALL_FIRST + k);
        } else {
            if (player.mode == MODE_SHIP) id = end_st ? (uint8_t)(176u + (player.anim_frame >> 1)) : (uint8_t)(PL_MINI + MINI_SHIP_FIRST + mini_ship_img[ship_tilt]);
            else if (ufo_tilt > UFO_FRAME_LEVEL) id = (uint8_t)(240u + ufo_tilt - UFO_FRAME_LEVEL);
            else id = (uint8_t)(PL_MINI + MINI_UFO_FIRST + UFO_FRAME_LEVEL - ufo_tilt);
            if (g) y -= 8;
        }
    } else if (player.mode == MODE_SHIP) {
        id = end_st ? (uint8_t)(PL_SHIP_SPIN + player.anim_frame) : (uint8_t)(PL_SHIP + ship_tilt);
        y = g ? (uint8_t)(y - 3u) : (uint8_t)(y + 1u);
        x--;
    } else if (player.mode == MODE_UFO) {
        id = (uint8_t)(PL_UFO + ufo_tilt);
        y--;
        x--;
    } else if (player.mode == MODE_BALL) {
        id = (uint8_t)(PL_BALL + cube_turn(ball_step()));
    } else {
        id = cube_id(cube_turn(cube_step()));
        x--;
    }
    if (end_vis < 16u) queue_cut(id); else queue_player(id);
    uint8_t n = sat_n;
    uint8_t *s = SAT_XT + (uint8_t)(n << 1);
    SAT_Y[n] = y; SAT_Y[(uint8_t)(n + 1u)] = y;
    s[0] = x; s[1] = 0;
    if (player.mini && player.mode == MODE_CUBE) { sat_n = n + 1u; return; }     // (one sprite wide)
    s[2] = (uint8_t)(x + 8u); s[3] = 2;
    if (view_rev && player.mode == MODE_CUBE) { s[1] = 2; s[3] = 0; }   // (never mirrored; sprites_turn swaps the halves)
    sat_n = n + 2u;
}

// ---- coins (sp_draw.c): one the player touches flies up for 40 frames
uint8_t coins_taken;             // bits
uint8_t cf_any, cf_t[COINS];             // frames flying, 0: not
static uint16_t cf_x[COINS], cf_y[COINS], cf_v[COINS];
const uint8_t *cf_def[COINS];    // its drawing (gg/tools/convert.py: kinds 3..5), by state

static void coin_take(uint8_t k, uint16_t x, uint16_t y) {
    coins_taken |= (uint8_t)(1u << k);
    cf_any = cf_t[k] = 1; cf_x[k] = x; cf_y[k] = y << 8; cf_v[k] = 0x0200;
}
static void coins_fly(void) {
    if (!cf_any) return;
    cf_any = 0;
    for (uint8_t k = 0; k < COINS; k++) {
        if (!cf_t[k]) continue;
        uint16_t y = cf_y[k] - (cf_v[k] & 0xFF00u);
        cf_y[k] = y;
        cf_v[k] -= 0x0040u;
        if (++cf_t[k] >= 40u) { cf_t[k] = 0; continue; }
        cf_any = 1;
        uint16_t x = cf_x[k] - viewb;
        uint8_t sy = (uint8_t)((uint8_t)(y >> 8) - (uint8_t)yb);
        if (x < 33u || x > 208u || sy < 8u || sy > 168u) continue;
        SLOT2 = L.b_obj;
        const uint8_t *s = *(const uint8_t *const *)(cf_def[k] + coin_f);
        // (not sat_n++ in the loop: SDCC took iy for it, where s was)
        uint8_t i = sat_n;
        for (uint8_t n = *s++; n; n--, s += 3, i++) {
            SAT_Y[i] = sy;
            uint8_t *t = SAT_XT + (uint8_t)(i << 1);
            t[0] = (uint8_t)((uint8_t)x + s[1]);
#ifdef SMS
            if ((uint8_t)(t[0] - 41u) >= 167u) SAT_Y[i] = 200u;     // (beside the picture)
#endif
            t[1] = s[2];
        }
        sat_n = i;
    }
}

// the objects the player touches (sp_draw.c process_sprite_logic: colour triggers are in the colour track)
typedef struct { uint16_t x, y; uint8_t o, pad; } LObj;
// The next one worth a look from os_p (its act entry: os_a) on: not used, x < os_end, x >= os_near (the gravity
// portals, ids 16 .. 19, are wider: any), y within -50 .. 20 of the player's. 0: none (the list ends with x 0xFFFF)
const LObj *os_p;
uint8_t *os_a;
uint16_t os_near, os_end, os_y;
static uint8_t objects_scan(void) __naked {
    __asm
        ld      iy, (_os_end)
        ld      de, (_os_near)
        ld      bc, (_os_a)
        ld      hl, (_os_p)
1$:
        ld      a, (hl)
        .db     0xFD, 0x95              ; sub a, iyl
        inc     hl
        ld      a, (hl)
        .db     0xFD, 0x9C              ; sbc a, iyh
        jr      NC, 9$
        ld      a, (bc)
        or      a, a
        jr      NZ, 5$
        dec     hl
        ld      a, (hl)
        sub     a, e
        inc     hl
        ld      a, (hl)
        sbc     a, d
        jr      NC, 2$
        inc     hl                      ; passed: only a gravity portal
        inc     hl
        inc     hl
        ld      a, (hl)
        dec     hl
        dec     hl
        dec     hl
        sub     a, #16
        cp      a, #4
        jr      NC, 5$
2$:
        inc     hl
        ld      a, (_os_y)
        sub     a, (hl)
        exx
        ld      b, a
        exx
        inc     hl
        ld      a, (_os_y + 1)
        sbc     a, (hl)
        jr      NZ, 6$
        exx
        ld      a, b
        exx
        cp      a, #71
        jr      NC, 6$
        dec     hl
        dec     hl
        dec     hl
        ld      (_os_p), hl
        ld      (_os_a), bc
        ld      a, #1
        ret
5$:
        inc     hl
        inc     hl
6$:
        inc     hl
        inc     hl
        inc     hl
        inc     bc
        jr      1$
9$:
        xor     a, a
        ret
    __endasm;
}
static void objects_logic(uint8_t joy) {
    uint16_t px = player.world_x;
    uint16_t py = PLAYER_WORLD_Y();
    uint16_t p_front, back = (px > 48u) ? (uint16_t)(px - 48u) : 0;
    os_near = (px > 24u) ? (uint16_t)(px - 24u) : 0;
    os_end = px + 18u;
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
    os_p = k;
    os_a = act + lo_i;
    os_y = py + 20u;
    for (; objects_scan(); os_p++, os_a++) {
        k = os_p;
        uint8_t *used = os_a;
        uint16_t x = k->x, y = k->y;
        uint8_t o = k->o;
        if ((uint8_t)(o - 16u) < 4u) {
            if (touch_box(x, y, 4, 40, 1, 14)) {
                uint8_t f = (o >= 18u);
                if (player.gravity_flipped != f) { player.gravity_flipped = f; player.vel_y.w /= 2; }
                *used = 1;
            }
        } else if (o == OBJ_COIN1 || o == OBJ_COIN2 || o == OBJ_COIN3) {
            // (p_front, py: the player's box; sp_draw.c)
            if (x <= p_front && px <= x + 15u && py <= y + 15u && (uint16_t)(py + (player.mini ? 6u : 15u)) >= y) {
                *used = 1;
                coin_take((o == OBJ_COIN1) ? 0 : (o == OBJ_COIN2) ? 1u : 2u, x, y);
            }
        } else if (x <= t_front && px <= x + 24u) {
            touch_object(&player, o, x, y, joy, used);
        }
    }
}

void view_set(void) {
    view = (cam_px > PLAYER_SCREEN_X) ? (uint16_t)(cam_px - PLAYER_SCREEN_X) : 0;
    viewb = view - 48u;
    yb = cam_py - 23u;
    u_hs = view_rev ? (uint8_t)(192u + (uint8_t)view) : (uint8_t)(48u - (uint8_t)view);
    uint8_t v = (uint8_t)((uint8_t)(mod14[(uint8_t)(cam_py >> 4)] << 4) | ((uint8_t)cam_py & 15u));
    u_vs = (v >= 24u) ? (uint8_t)(v - 24u) : (uint8_t)(v + 200u);
}

uint8_t band_for(uint16_t y) {
    uint8_t t = (uint8_t)(y >> 4);
    uint8_t b = (t > L.top + 2u) ? (uint8_t)(t - 2u) : L.top;
    return (b > 51u) ? 51u : b;
}

const uint8_t start_level = 0;          // (gg/tools/route.py writes it into the ROM)

#ifdef DEBUG_PROFILE
volatile uint8_t dbg_cp;
#endif
static uint8_t level_next(void) { return ((uint8_t)(level_no + 1u) < gg_level_count) ? (uint8_t)(level_no + 1u) : 0; }

// lines from line 168 on (the counter goes to 218, then on from 213)
static uint8_t line_pos(void) {
    uint8_t v = VCOUNTER;
    if (v >= 168u) return (uint8_t)(v - ((v >= 213u) ? 162u : 168u));
    return (v > 161u) ? 255u : (uint8_t)(v + 94u);
}
#ifdef SMS
uint8_t upload_lines(uint8_t tiles);    // (side.c)
#else
// lines the next upload takes, without the sky
static uint8_t upload_lines(uint8_t tiles) {
    uint8_t n = (uint8_t)(tiles + (uint8_t)(tiles << 1)) + (uint8_t)(tiles >> 2) + 5u;
    n += (uint8_t)(sat_n >> 2) + (uint8_t)(sat_n >> 4);
    if (row_on) n += 10u;
#ifdef SMS
    if (sd_r != 255u) n += 12u;
    if (sd_n) n += (uint8_t)(sd_n << 3) + sd_n;
#endif
    if (pal_on) n += 5u;
    if (col_on) n += (col_on == 1u) ? 17u : 34u;
    if (cv_n) n += (uint8_t)(cv_n << 4) - (uint8_t)(cv_n << 1);
    return n + cell_n;
}
#endif
// The parallax only with time for it: the longest of the last 6 frames (a map column is that long) has to fit after
// it. If not, the pattern goes with the level for a frame and on from there: making up for it would be a
// jump back, and past 4 pixels all 24 tiles, which fit even less (up to 35 frames in a row were skipped)
#ifndef SMS                                     // (side.c)
static void sky_fits(uint8_t start, uint8_t need) {
    uint16_t e = (uint16_t)start + need + (uint8_t)((uint8_t)(sky_n * 5u) >> 1) + 1u;
    if (e <= 118u) {
        uint8_t m = 0;
        const uint8_t *q = sky_t;
        for (uint8_t i = 6; i; i--, q++) if (*q > m) m = *q;
        if (e + m <= 262u + 118u - SKY_SPARE) return;
    }
    sky_n = 0;
    sky_drift += (uint8_t)(sky_at - sky_was);
    sky_at = sky_was;
#ifdef DEBUG_PROFILE
    sky_skips++;
#endif
}
#endif

static void play(uint8_t n) {
again:
    practice = cp_n = 0;
    attempt_count = 0;
#ifndef DEBUG_PROFILE
    while (sfx_on) ;                    // (the menu's play sound)
    entering = 1;
#endif
    level_start(n);
    uint8_t vis_n = vbl_n, prev = 0;

    for (;;) {
        PROF(1);    // input, scrolling
        uint8_t joy = level_joypad();
#ifdef DEBUG_PROFILE
        joy = bot_joy;
#endif
        uint8_t down = joy & (uint8_t)~prev;
        prev = joy;
#ifdef DEBUG_PROFILE
        if (dbg_cp && fx == FX_IDLE && !end_st) {       // (tests: practice mode's way back to this place)
            dbg_cp = 0;
            practice = 1; cp_n = 0;
            cp_frame(J_B);
            level_start(level_no);
            practice = 0;
            vis_n = vbl_n; prev = 0;
            continue;
        }
#endif
#ifndef DEBUG_PROFILE
        if ((down & J_START) && !end_st && fx == FX_IDLE) {
            uint8_t r = pause_run();
            if (r == PAUSE_MENU) {
                stats_save();
                mus_on = 0;
                psg_off();
                if (!pcm_play(1, 1, PAL_RAM)) level_fade(0);
                return;
            }
            if (r) { prev = 0; level_start(level_no); }
            else {
                prev = level_joypad();
                player.last_joy = prev;
                jump_off = 1;
                hud_again();
            }
            vis_n = vbl_n;
            continue;
        }
        if (practice && !end_st) cp_frame(down);
#endif
        uint8_t below = 0;
        if (!end_st) {
            uint16_t s = (uint16_t)scroll_acc + SCROLL_SPEED_FP;
            cam_px += (uint8_t)(s >> 8);
            scroll_acc = (uint8_t)s;
            if (view_rev || cam_px > PLAYER_SCREEN_X) sky_drift++;
            if (cam_px >= max_scroll_px) { cam_px = max_scroll_px; end_start(); }
            pal_x = cam_px;
        }
        if (end_st) {
            pal_x += SCROLL_SPEED_FP >> 8;
            uint8_t s = end_step();
            if (!s) {
#ifndef DEBUG_PROFILE
                s = level_complete();
                if (s) goto again;
                return;
#endif
                level_start(level_next());
                vis_n = vbl_n;
                continue;
            }
            below = (s == 2u);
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
        if (!end_st) {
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
            death_show();
            level_start(level_no);
            vis_n = vbl_n; prev = 0;
            continue;
        }
        }

        PROF(4);    // camera
        if (!end_st) update_camera_y();
        view_set();
        if (end_st == 2u) {                     // the shake
            viewb += end_sx;
            yb += end_sy;
            u_hs = view_rev ? (uint8_t)(u_hs + end_sx) : (uint8_t)(u_hs - end_sx);
            uint8_t v = (uint8_t)(u_vs + end_sy);
            u_vs = (v >= 240u) ? (uint8_t)(v - 32u) : (v >= 224u) ? (uint8_t)(v - 224u) : v;
        }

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
            } else if (below && band == 51u) {  // the shake shows up to 2 px below the last row: more ground
                row_prepare(64);
                memcpy(ROW_BUF, ROW_BUF + 64, 64);
                row_addr = 0x7800u + ((uint16_t)mod14[51] << 7);
            }
        }
#ifdef SMS
        side_frame();
        if (row_on) side_row();
#endif
        uint8_t blocks = 0;
        q_n = 0;
#ifdef SMS
        // (not in a frame with a border column: both begin where the camera enters a map column. They are 11 frames early)
        if (sd_n < 2u && (sd_r == 255u || fx == FX_LOAD || (uint8_t)(rec_goal - rec_i) > 3u * RECORDS_A_FRAME))
#endif
        if (rec_i != rec_goal && !row_on) blocks = records_take(RECORDS_A_FRAME);
#ifdef SMS
        if (!blocks && !row_on && sd_r == 255u && (fx == FX_IDLE || fx == FX_FADE)) side_ahead();
#endif
        if (row_on) ;
        else if (fx == FX_LOAD) {
            if (fx_k++)     // (the first frame works the colours out)
#ifdef SMS
            while (col_next < col_goal && col_on < 2u && sd_r == 255u) {
                uint8_t *b = col_buf + (col_on ? 112u : 0);
                column_prepare(col_next);
                side_trim(b, view_rev ? (uint8_t)-(uint8_t)col_next : (uint8_t)col_next);
                col_next++;
            }
#else
            while (col_next < col_goal && col_on < 2u) { column_prepare(col_next); col_next++; }
#endif
        } else if (fx != FX_CLOSE && fx != FX_CLOSED && col_next < col_goal && rec_i == rec_goal && !blocks &&
                   (fx != FX_FADE || (fx_k & 1u))) {
#ifndef SMS                                     // (there a cell column is written when it comes into the picture)
            column_prepare(col_next);
#endif
            col_next++;
        }
        if (fx == FX_CLOSED) {                  // the sprites' tiles in what the window has left (a column: ~6 tiles)
            uint8_t n = (uint8_t)(blocks + (uint8_t)(cv_n * 6u) + (row_on ? 6u : 0));
            if (n < 28u) blocks += pairs_reload((uint8_t)(28u - n));
        }
        cell_n = 0;
        if (L.n_swap) {
            if (fx == FX_LOAD) {                // (once the columns are there)
                swap_re = swap_a;
                broken_todo = (uint8_t)(0xFFu >> (uint8_t)(BROKEN_MAX - broken_n));
            } else if (fx != FX_CLOSE && fx != FX_CLOSED && !row_on) swaps_update();    // (a row is sent after the cells)
        }
        pal_on = 0;
        if (pal_x >= pal_next) {
            SLOT2 = L.b_idx;
            const uint8_t *q = pal_q;
            do {
                cur_pal = *(const uint8_t *const *)(q + 2); cur_pal_bank = q[4];
                q += 5;
                pal_next = *(const uint16_t *)q;
            } while (pal_x >= pal_next);
            pal_q = q;
            pal_take();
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
                pal_addr = PAL_RAM; pal_on = 1;
            } else if (fx_k & 1u) fx_colours((uint8_t)((uint8_t)(fx_k + 1u) >> 1));
            else FX_PAL_SEND();
        }

        PROF(8);    // sprites
        rod_pulse_update();
        ST_OFS[1] = deco_set;
        if (++obj_tick >= 5u) { obj_tick = 0; obj_f = (uint8_t)(obj_f + 2u) & 7u; }
        ST_OFS[2] = obj_f;
        if (++coin_tick >= 5u) { coin_tick = 0; coin_f += 2; if (coin_f >= 12u) coin_f = 0; }
        ST_OFS[3] = (coins_taken & 1u) ? 12u : coin_f;
        ST_OFS[4] = (coins_taken & 2u) ? 12u : coin_f;
        ST_OFS[5] = (coins_taken & 4u) ? 12u : coin_f;
        hud_percent(cam_px);
        {
            uint8_t q0 = q_n;
            if (end_vis) player_draw();
            if (q_n != q0) blocks += 4;
        }
        if (fx == FX_CLOSED || fx == FX_LOAD) sat_n = hud_n;    // nothing of the level shows
        else {
            hud_attempt();
            if (practice) cp_draw();
            coins_fly();
            vis_p = vis_a; draw_objects(); vis_a = vis_p;
            if (sat_n < SPR_MAX) { vis_p = vis_b; draw_objects(); vis_b = vis_p; }
            if (max_scroll_px - cam_px <= END_AHEAD) end_particles();
            // the trail gets what the others left: sprites, and time in the frame (as on the GBC)
            if (fx != FX_IDLE) hud_trail_reset();
            else if ((int8_t)(uint8_t)(vbl_n - vis_n) <= 0) {
                uint8_t v = VCOUNTER;           // (192 and up: an early frame, the counter is not at 0 yet)
                if (setting_trail && (v < TRAIL_LINE || v >= 192u)) hud_trail();
            }
            if (view_rev) sprites_turn();
            if (fx == FX_CLOSE) curtain_sprites();
        }

        // the parallax; not while the curtain closes or the other view loads (every colour is the sky's then)
        uint8_t m = blocks;
        if (setting_parallax_enabled && setting_show_bg_enabled && fx != FX_CLOSE && fx != FX_CLOSED && fx != FX_LOAD) {
            sky_step((uint8_t)((uint8_t)view - sky_drift));     // (the mirrored view too: its tiles are flipped)
            if (sky_n) m += (sky_n > 17u) ? 14u : 8u;       // (what it takes of TILES_A_FRAME)
        }

        // a step of the animated tiles: a sixth of them a frame, like the GBC (a step every 6 frames)
        a_n = 0;
        if (anim_i < anim_hi) {
            if (row_on | col_on) m += 6u;
#ifdef SMS
            if (sd_n) m += 6u;
#endif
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

#ifdef SMS
        if (pal_on) pal_ready();
#endif
        PROF(6);    // wait for line 168
        {
            uint8_t v, at = line_pos(), need = upload_lines((uint8_t)(blocks + a_n)), n;
            n = at - sky_end;                               // the work's lines
            if (at < sky_end) n = (n > 249u) ? 255u : (uint8_t)(n + 6u);
            else if (n < 60u) n = 255;
            n += need;
            if (n < need) n = 255;
            sky_t[sky_i] = n;
            if (++sky_i == 6u) sky_i = 0;
            while (vbl_n == vis_n) {
                v = VCOUNTER;
                if (v >= 168u && v < 192u) break;
            }
            at = line_pos();
            if (vbl_n != vis_n && ((uint8_t)(vbl_n - vis_n) != 1u || at > 118u || (uint8_t)(118u - at) < need)) {
                // past line 192 already, and no time left before line 24
                do v = VCOUNTER; while (v < 168u || v >= 192u);
                at = 0;
            }
            if (sky_n) sky_fits(at, need);
        }
        PROF(7);
        win_upload();
        {
            enable_interrupts();
            __asm__("nop");
            uint8_t v;                          // (at 192 the frame's interrupt is about to come: counted or not?)
            do v = VCOUNTER; while (v == 192u || v == 193u);
            uint8_t before = (v >= 168u && v < 192u);
            vis_n = (uint8_t)(vbl_n + before);
            sky_end = line_pos();
        }
    }
}

// The level select's line interrupt (sh_lcd in shim.c)
#ifdef SMS
// Every interrupt (gg/tools/build_sms.py puts it at 0x38): a level's line interrupts done at once, the rest is the library's
void INT_ISR(void);
void sms_irq(void) __naked {
    __asm
        push    af
        in      a, (0xBF)
        or      a, a
        jp      M, 1$
        ld      a, (_sms_level)
        or      a, a
        jr      Z, 1$                   ; (a is 0: a line's)
        in      a, (0x7E)               ; the ends of lines 23 (the picture begins), 47, 167 (it ends)
        cp      a, #40
        jr      NC, 2$
        ld      a, (_u_on)
        out     (0xBF), a
        ld      a, #0x81
        out     (0xBF), a
        ld      a, #119
        out     (0xBF), a
        ld      a, #0x8A
        jr      3$
2$:
        sub     a, #160
        cp      a, #40
        jr      NC, 4$
        ld      a, #0xA2
        out     (0xBF), a
        ld      a, #0x81
3$:
        out     (0xBF), a
4$:
        pop     af
        ei
        reti
1$:
        push    bc
        push    de
        push    hl
        push    iy
        push    ix
        jp      _INT_ISR + 10           ; (behind its own pushes and the status)
    __endasm;
}
#endif
void split_isr(void) {
    uint8_t v = VCNT;
    if (z_line) {                           // the title and the credits: comes one line before z_line and before z_low
        uint8_t l = z_line;
        if (v >= 168u) return;
        if (z_ev == 1u && v < (uint8_t)(l + 8u)) {
            while (VCNT < l) ;
            VCTRL = zs_sky; VCTRL = 0x88;
            z_ev = 2;
            if (l < 48u) { VCTRL = (uint8_t)(z_low - 1u - (uint8_t)(l << 1)); VCTRL = 0x8A; }   // after the next one
        } else if (l < 48u && (uint8_t)(v + 2u) >= z_low) {
            if (z_ev == 2u) {
                while (VCNT < z_low) ;
                VCTRL = zs_low; VCTRL = 0x88;
                z_ev = 0;
            }
            VCTRL = (uint8_t)(l - 1u); VCTRL = 0x8A;
        }
        return;
    }
    if (v < 80u) {
        while (VCNT < 47u) ;                // (the buttons' last line)
        VCTRL = split_x;
        VCTRL = 0x88;
    } else if (v >= 130u && v < 192u) {
        while (VCNT < 143u) ;
        VCTRL = 0;
        VCTRL = 0x88;
    }
}
// ---- the menus (shim.c, slot 2) and the levels take turns
#define MENU_BANK 7
void menu_boot(void);
uint8_t menu_run(void);

void main(void) {
    disable_interrupts();
    RAM_CONTROL = 0;
    _shadow_OAM_OFF = 1;
    add_VBL(vbl);
#ifdef SMS
    __asm
        ld      hl, #_split_isr
        call    _add_LCD
    __endasm;
#endif
    set_interrupts(VBL_IFLAG);
#if defined(DEBUG_GODMODE)
    debug_mode = 1;
#endif
#ifdef DEBUG_PROFILE
    play(*(const volatile uint8_t *)&start_level);
#else
    SLOT2 = MENU_BANK;
    enable_interrupts();
    menu_boot();
    for (;;) {
        uint8_t n = menu_run();
        SWITCH_ROM(1);
        play(n);
        SLOT2 = MENU_BANK;
    }
#endif
}
