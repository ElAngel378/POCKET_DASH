#pragma bank 228

#include <gb/gb.h>
#include <gb/cgb.h>
#include <gb/sgb.h>
#include <string.h>
#include "sgb.h"
#include "sgb_menu.h"
#include "sgb_border.h"
#include "dmg_look.h"
#include "famidash_bg.h"
#include "save_manager.h"
#include "fade.h"
#include "icon_catalog.h"
#include "look.h"

BANKREF(sgb)

uint8_t sgb_present;
uint8_t sgb_pending;
uint8_t sgb_sky_id;
uint8_t sgb_in_level;
uint8_t sgb_dark_sky;
uint8_t sgb_gap;   // frames before the next packet may go out: the SNES needs a few to take one

// a packet every this many frames at most (a closer one can be lost)
#define SGB_PACKET_GAP 6

// GBDK's sgb_transfer ends every packet with a 70 ms wait (4 frames of nothing): fine for the boot,
// not for a level. This sends the 16 bytes only; sgb_gap keeps the packets apart. In asm, at the
// pace the SGB asks for (a 5 us pulse, 15 us between two: 21 cycles a bit, ~25 lines a packet; C took ~40)
static void send_bits(const uint8_t *pkt) __naked {
  (void)pkt;   // de
  __asm
        push    bc
        ld      c, #0x00                ; P1
        xor     a, a                    ; reset pulse
        ldh     (c), a
        nop
        nop
        ld      a, #0x30
        ldh     (c), a
        ld      h, d
        ld      l, e
        ld      b, #16
    1$:
        ld      a, (hl+)
        ld      d, a
        ld      e, #8
    2$:
        srl     d                       ; 2
        ld      a, #0x10                ; 2  (a 1: P15 low; a 0: P14 low)
        jr      c, 3$                   ; 2/3
        add     a, a                    ; 1
    3$:
        ldh     (c), a                  ; 2
        nop                             ; the pulse: 5 cycles, 4.8 us, and the 2 below
        ld      a, #0x30                ; 2
        ldh     (c), a                  ; 2
        nop
        nop
        nop
        nop
        dec     e                       ; 1
        jr      nz, 2$                  ; 3
        dec     b
        jr      nz, 1$
        ld      a, #0x20                ; stop bit
        ldh     (c), a
        nop
        ld      a, #0x30
        ldh     (c), a
        pop     bc
        ret
  __endasm;
}

void sgb_send_packet(const uint8_t *pkt) BANKED {
  send_bits(pkt);
  sgb_gap = SGB_PACKET_GAP;
}

// level loads and menu entries (no frame loop, maybe no VBlank: the LCD is off): wait the gap out
static void wait_gap(void) {
  if (sgb_gap) { delay((uint16_t)sgb_gap * 17u); sgb_gap = 0; }
}

void sgb_init(void) BANKED {
  sgb_present = 0;
  if (_cpu == CGB_TYPE) return;   // a GBC / GBA is no SGB (and has its own colors)
  sgb_present = sgb_check();
  if (!sgb_present) return;
  if (dmg_look_saved()) {
    // greys for good, in all four palettes (a restart from the colours leaves its own ones, and their
    // areas); from here on the game takes it for a DMG, only the border stays
    uint8_t pkt[16];
    delay(100);
    for (uint8_t i = 0; i < 2u; i++) {
      memset(pkt, 0, sizeof pkt);
      pkt[0] = (uint8_t)((i ? (SGB_PAL_23 << 3) : (SGB_PAL_01 << 3)) | 1u);
      pkt[1] = 0xFF; pkt[2] = 0x7F;             // 31, 31, 31 (colour 0: shared)
      pkt[3] = pkt[9] = 0xB5; pkt[4] = pkt[10] = 0x56;    // 21
      pkt[5] = pkt[11] = 0x4A; pkt[6] = pkt[12] = 0x29;   // 10, then 0
      sgb_send_packet(pkt);
      delay(100);
    }
    sgb_gap = 0;
    sgb_present = 0;
    sgb_in_level = SGB_DMG_TOTAL;
    return;
  }
  sgb_menu_load();   // the menus' colours, black until the first one fades in
}

void sgb_set_palette(uint16_t c0, uint16_t c1, uint16_t c2, uint16_t c3) BANKED {
  uint8_t pkt[16];
  if (!sgb_present) return;
  memset(pkt, 0, sizeof pkt);
  pkt[0] = (SGB_PAL_01 << 3) | 1;   // PAL01, 1 packet
  // color 0 is shared by all four SGB palettes; palette 0 = colors 1..3, palette 1 the same
  pkt[1] = (uint8_t)c0;  pkt[2] = (uint8_t)(c0 >> 8);
  pkt[3] = (uint8_t)c1;  pkt[4] = (uint8_t)(c1 >> 8);
  pkt[5] = (uint8_t)c2;  pkt[6] = (uint8_t)(c2 >> 8);
  pkt[7] = (uint8_t)c3;  pkt[8] = (uint8_t)(c3 >> 8);
  pkt[9] = pkt[3];  pkt[10] = pkt[4];
  pkt[11] = pkt[5]; pkt[12] = pkt[6];
  pkt[13] = pkt[7]; pkt[14] = pkt[8];
  sgb_send_packet(pkt);
}

// The level's colours on the DMG theme bg_pals[1] (0x39: tile colour 3 -> shade 0, 0 -> 1, 1 -> 2,
// 2 -> 3): white (outlines), sky, the bright colour (the player and the decorations: player 1's
// colour from the icon kit), black. The SGB has its own tiles for them (bg_stream.c, sgb_level.c)
#define BRIGHT icon_color(look_1)

// 1 if no channel of a is further from c's than r, g, b
static uint8_t colour_near(palette_color_t a, palette_color_t c, uint8_t r, uint8_t g, uint8_t b) {
  uint8_t most[3];
  most[0] = r; most[1] = g; most[2] = b;
  for (uint8_t i = 0; i < 3u; i++, a >>= 5, c >>= 5) {
    uint8_t x = (uint8_t)a & 31u, y = (uint8_t)c & 31u;
    if (((x > y) ? x - y : y - x) > most[i]) return 0;
  }
  return 1;
}

static void send_sky(palette_color_t sky) {
  palette_color_t bright = BRIGHT;
  sgb_set_palette(RGB(31, 31, 31), sky, bright, RGB(0, 0, 0));
  // a dark sky and the dark grey player: the black outline would not show
  sgb_dark_sky = (colour_near(sky, 0, 9, 9, 9) && colour_near(bright, 0, 15, 15, 15));
}

// A colour trigger's fade, over its time like CGB's and plain DMG's. A packet costs ~0.2 frames, so it
// goes in few steps, about 15 frames each. sgb_pending: 1 the colours go out at once, 2 fading.
// The variables are in CGB's fade colours, which nothing uses on DMG: WRAM is full.
typedef struct {
  palette_color_t shown, from, next, to[2];   // the sky (to: and its darker shade, not shown)
  uint8_t step, shift;                        // steps done, of 1 << shift
  uint8_t gap, wait;                          // frames a step, frames to the next one
  uint8_t late;                               // frames the next step waited for time to send it
} SgbFade;
#define FD (*(SgbFade *)famidash_bg_target)
// A step goes out in a frame with the time for it left (the packet takes ~30 lines: in a full frame it
// would drop one), or after this many frames
#define SEND_LY   108u
#define SEND_LATE 12u
static const uint8_t fade_shift[FAMIDASH_FADE_10S + 1] = { 1, 0, 1, 2, 3, 4, 5 };
static const uint8_t fade_gap[FAMIDASH_FADE_10S + 1] = { 9, 1, 15, 15, 15, 15, 19 };

// 5 bit channel at bit b of the two colours, FD.step of 1 << FD.shift steps from a to c
static uint16_t mix_channel(palette_color_t a, palette_color_t c, uint8_t b) {
  uint8_t x = (uint8_t)(a >> b) & 31u, y = (uint8_t)(c >> b) & 31u;
  uint16_t v = (uint16_t)x * (uint8_t)((1u << FD.shift) - FD.step) + (uint16_t)y * FD.step;
  return (uint16_t)(v >> FD.shift) << b;
}

// The level's sky colour to FD.to[0]. CGB has the bricks' darker shade behind the white outlines and the
// bright decorations; without them a white sky or one like BRIGHT would hide those: the bricks' shade then
static void sky_colour(uint8_t color_id) {
  famidash_sky_colors(color_id, FD.to);
  if (colour_near(FD.to[0], RGB(31, 31, 31), 6, 6, 6) || colour_near(FD.to[0], BRIGHT, 8, 6, 10)) FD.to[0] = FD.to[1];
}

void sgb_fade_sky(uint8_t color_id, uint8_t time) BANKED {
  if (!sgb_present || color_id == sgb_sky_id) return;   // (there, or on its way)
  sgb_sky_id = color_id;
  if (sgb_pending == 1u) return;                        // nothing shown yet: no fade
  if (time > FAMIDASH_FADE_10S) time = FAMIDASH_FADE_DEFAULT;
  FD.from = FD.shown;
  sky_colour(color_id);
  FD.step = 1;
  FD.late = 0;
  FD.shift = fade_shift[time];
  FD.gap = FD.wait = fade_gap[time];
  sgb_pending = 2;
}

void sgb_set_sky(uint8_t color_id) BANKED {
  if (!sgb_present) return;
  sgb_sky_id = color_id;
  sgb_pending = 1;
  sgb_in_level = 1;
}

void sgb_flush(void) BANKED {
  if (!sgb_present || sgb_pending != 1u) return;
  wait_gap();
  sky_colour(sgb_sky_id);
  FD.shown = FD.to[0];
  send_sky(FD.shown);
  sgb_pending = 0;
}

void sgb_update(void) BANKED {
  if (sgb_in_level != 1u) { sgb_menu_update(); return; }
  if (sgb_gap) sgb_gap--;
  if (sgb_pending == 1u) {
    if (!sgb_gap) sgb_flush();
    return;
  }
  if (!sgb_pending) return;
  // the last frames before a step: a channel of its colour each (wait 3..1)
  if (FD.wait) {
    uint8_t n = --FD.wait;
    if (FD.shift == 0u) {
      FD.next = FD.to[0];
    } else if (n < 3u) {
      if (n == 2u) FD.next = 0;
      FD.next |= mix_channel(FD.from, FD.to[0], n == 2u ? 10u : n ? 5u : 0u);
    }
    if (FD.wait) return;
  }
  if (sgb_gap) return;
  if (FD.next != FD.shown) {
    if (LY_REG >= SEND_LY && ++FD.late < SEND_LATE) return;
    FD.shown = FD.next;
    send_sky(FD.shown);
  }
  // (the frames it was late come off the next step's)
  FD.wait = (FD.gap > FD.late + 6u) ? FD.gap - FD.late : 6u;
  FD.late = 0;
  if (FD.step >> FD.shift) sgb_pending = 0;   // that was the last one
  else FD.step++;
}

// The level a shade darker under the pause menu. SGB: the next shade of the sky is the bright colour,
// so the registers stay and the sky's own colour is halved; the buttons bright and black, white icons
void dmg_pause_colours(uint8_t on) BANKED {
  if (!sgb_present) {
    if (!on) return;
    BGP_REG = dim_dmg_byte(BGP_REG, 1);
    OBP0_REG = 0x90;
    OBP1_REG = 0x1C;
    DMG_LOOK_SYNC();
    return;
  }
  if (on) {
    sgb_flush();    // (a colour still waiting)
    wait_gap();
    OBP0_REG = 0xE0;
    OBP1_REG = 0x3C;
    palette_color_t bright = BRIGHT;
    if (bright == RGB(31, 31, 31)) bright = RGB(20, 20, 20);   // (white icons on it)
    sgb_set_palette(RGB(31, 31, 31), (FD.shown >> 1) & 0x3DEFu, bright, RGB(0, 0, 0));
  } else {
    sgb_gap = 0;    // (the menu was up longer than that)
    send_sky(FD.shown);
  }
}

void sgb_leave_level(void) BANKED {
  if (sgb_in_level == SGB_DMG_LEVEL) { sgb_border_show(SGB_BORDER_TOTAL); return; }
  sgb_dark_sky = 0;
  sgb_menu_black();   // the menu's own come with its fade in
  sgb_border_show(SGB_BORDER_TOTAL);
}
