#pragma bank 228

#include <gb/gb.h>
#include <gb/cgb.h>
#include <gb/sgb.h>
#include <string.h>
#include "sgb.h"
#include "sgb_menu.h"
#include "famidash_bg.h"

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
// not for a level. This sends the 16 bytes only (about 0.2 frames); sgb_gap keeps the packets apart.
void sgb_send_packet(const uint8_t *pkt) BANKED {
  uint8_t i, b, bit;
  P1_REG = 0x00; P1_REG = 0x30;   // reset
  for (i = 0; i < 16; i++) {
    b = pkt[i];
    for (bit = 0; bit < 8; bit++) {
      P1_REG = (b & 1u) ? 0x10 : 0x20;
      P1_REG = 0x30;
      b >>= 1;
    }
  }
  P1_REG = 0x20; P1_REG = 0x30;   // stop bit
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

// The level's colours, CGB's palette 0 on the DMG theme bg_pals[1] (0x39: tile colour 3 -> shade 0,
// 0 -> 1, 1 -> 2, 2 -> 3): white (block outlines), sky, darker sky, black
static void send_sky(const palette_color_t *sky) {
  sgb_set_palette(RGB(31, 31, 31), sky[0], sky[1], RGB(0, 0, 0));
  // every channel below a third: sky, darker sky and black look alike, only white stands out
  sgb_dark_sky = ((sky[0] & 31u) < 10u && ((sky[0] >> 5) & 31u) < 10u && ((sky[0] >> 10) & 31u) < 10u);
}

// A colour trigger's fade, over its time like CGB's and plain DMG's. A packet costs ~0.2 frames, so it
// goes in few steps, about 15 frames each. sgb_pending: 1 the colours go out at once, 2 fading.
// The variables are in CGB's fade colours, which nothing uses on DMG: WRAM is full.
typedef struct {
  palette_color_t shown[2], from[2], to[2], next[2];   // sky, darker sky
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

void sgb_fade_sky(uint8_t color_id, uint8_t time) BANKED {
  if (!sgb_present || color_id == sgb_sky_id) return;   // (there, or on its way)
  sgb_sky_id = color_id;
  if (sgb_pending == 1u) return;                        // nothing shown yet: no fade
  if (time > FAMIDASH_FADE_10S) time = FAMIDASH_FADE_DEFAULT;
  FD.from[0] = FD.shown[0];
  FD.from[1] = FD.shown[1];
  famidash_sky_colors(color_id, FD.to);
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
  famidash_sky_colors(sgb_sky_id, FD.shown);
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
  // the last frames before a step: a channel each of its colours (wait 6..1)
  if (FD.wait) {
    uint8_t n = --FD.wait, i = 0;
    if (FD.shift == 0u) {
      FD.next[0] = FD.to[0];
      FD.next[1] = FD.to[1];
    } else if (n < 6u) {
      if (n >= 3u) { n -= 3u; i = 1; }
      if (n == 2u) FD.next[i] = 0;
      FD.next[i] |= mix_channel(FD.from[i], FD.to[i], n == 2u ? 10u : n ? 5u : 0u);
    }
    if (FD.wait) return;
  }
  if (sgb_gap) return;
  if (FD.next[0] != FD.shown[0] || FD.next[1] != FD.shown[1]) {
    if (LY_REG >= SEND_LY && ++FD.late < SEND_LATE) return;
    FD.shown[0] = FD.next[0];
    FD.shown[1] = FD.next[1];
    send_sky(FD.shown);
  }
  // (the frames it was late come off the next step's)
  FD.wait = (FD.gap > FD.late + 6u) ? FD.gap - FD.late : 6u;
  FD.late = 0;
  if (FD.step >> FD.shift) sgb_pending = 0;   // that was the last one
  else FD.step++;
}

void sgb_leave_level(void) BANKED {
  sgb_dark_sky = 0;
  sgb_menu_black();   // the menu's own come with its fade in
}
