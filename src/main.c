#include <gb/gb.h>
#include <gb/cgb.h>
#include "dmg_look.h"
#include "sgb.h"
#include "sgb_border.h"
#include "assets.h"
#include "gameplay.h"
#include "states.h"
#include "sample_player.h"
#include "bg_parallax.h"
#include "music.h"
#include "furplayer.h"
#include "menu_voice.h"
#include "save_manager.h"
#include "settings.h"

uint8_t music_ready = 0;
volatile uint16_t music_ticks;   // Furnace ticks since the song started (music_beats.c)
uint8_t redraw = 1;
uint8_t selected = 0;
// build.bat <level> sets this in a copy of the ROM (tools/build.py): start straight in that level
volatile const uint8_t boot_level = 0xFFu;
volatile uint8_t current_music_divider = 176;
volatile uint8_t cgb_music_tick = 0;
extern uint16_t fur_end;   // music_select.c
// CGB, Furnace songs slower than 32 Hz: the timer runs at DMG rates and every other interrupt ticks
volatile uint8_t fur_half = 0;
// music_ticks at the next menu voice (music_play_fur sets it: MENU_VOICE_NONE in the other songs)
uint16_t menu_voice_tick;

// the fur_t* pacing state is in HRAM (src/furnace/music_hram.s)

// timer counts until the next Furnace tick: fur_tbase, one more when the fraction carries over
static uint8_t fur_period_counts(void) {
  uint8_t n = fur_tbase;
  fur_tacc += fur_tfrac;
  if (fur_tacc >= 16384u) {
    fur_tacc -= 16384u;
    n++;
  }
  return n;
}

#ifdef DEBUG_PROFILE
GameState current_state = STATE_PLAY_LEVEL;
volatile uint8_t gplevel;
#else
GameState current_state = STATE_INTRO;   // the intro, then the menu
#endif

volatile uint8_t level_banner_scx = 0;
static volatile uint8_t active_banner_scx = 0;

// One line early, then waits for the line itself (see menu_stat_isr in state_menu.c)
void level_select_stat_isr(void) {
  if (LYC_REG == 30) {
    while (LY_REG < 31u);
    SCX_REG = active_banner_scx;
    LYC_REG = 119;
  } else {
    while (LY_REG < 120u);
    SCX_REG = 0;
    LYC_REG = 255;
  }
}

void level_select_vbl_isr(void) {
  SCX_REG = 0;
  LYC_REG = 30;
  active_banner_scx = level_banner_scx;
}

// A Furnace tick in a level runs whole, with interrupts off: when the VBlank handler came in the
// middle of one (~8% of them), its register writes landed ~1 ms apart and wave synths sounded
// worse. A tick takes up to ~15k cycles (~33 lines, half in double speed): one due within
// MUSIC_VBL_LINES of line 144 would make VBlank wait, so it waits for the VBlank handler instead
// (music_vbl_run, at its end). The wave rotation follows the real time (fur_measure_time).
#define MUSIC_VBL_LINES(cgb) ((cgb) ? 20u : 40u)
// music_vbl_ticks: HRAM (src/furnace/music_hram.s)

// not inline: it is called from four places and bank 0 is full
static void step_music(void) {
  uint8_t prev_ie = IE_REG;
  uint8_t nest = prev_ie & LCD_IFLAG;   // a DMG menu, see below
  if (!nest && bg_vbl_on && (LCDC_REG & LCDCF_ON)) {
    uint8_t ly = LY_REG;
    // also once line 144 is reached with the VBlank handler still to come (the timer interrupt's
    // entry takes ~3 lines)
    if ((ly < 144u && ly >= (uint8_t)(144u - MUSIC_VBL_LINES(_cpu == CGB_TYPE))) || (IF_REG & VBL_IFLAG)) {
      music_vbl_ticks++;
      return;
    }
  }
  // The DMG menus change SCX at a scanline (STAT handler; no level uses it): a tick in the way makes
  // that land up to 33 lines late and the sky jumps. So there the STAT and VBlank handlers may come
  // in the middle of a tick, and no tick waits for VBlank (on the title that made them up to 5 ms
  // late, an uneven beat). The VBlank handler then has no ticks put off to run in the middle of one.
  if (menu_voice_tick != MENU_VOICE_NONE) {
    uint16_t t = music_ticks;
    if (t == menu_voice_tick) {
      menu_voice_tick += MENU_VOICE_EVERY;
      if (setting_music_enabled) sample_start_voice(BANK(menu_voice_data), menu_voice_data, MENU_VOICE_LEN);
    } else if (sample_playing == SAMPLE_VOICE && t == (uint16_t)(menu_voice_tick - (MENU_VOICE_EVERY - MENU_VOICE_TICKS))) {
      // its rows are over: this tick plays the wave channel again (it writes the wave itself)
      sample_playing = 0;
      fur_mute &= (uint8_t)~4u;
    }
  }
  if (nest) {
    nest |= VBL_IFLAG;
    IE_REG = nest;
    enable_interrupts();
  }
  fur_tick();   // bank 0, restores the bank
  music_ticks++;
  if (nest) {
    disable_interrupts();
    IE_REG = prev_ie;
  }

  if (fur_end && music_ticks >= fur_end) fur_playing = 0;   // one pass done: level songs don't loop
  if (!fur_playing) {   // FFxx: the song ended: silence it
    music_ready = 0;
    NR12_REG = 0; NR14_REG = 0x80;
    NR22_REG = 0; NR24_REG = 0x80;
    NR30_REG = 0;
    NR42_REG = 0; NR44_REG = 0x80;
  }
}

// The VBlank handler's end (interrupts off): the Furnace ticks put off by step_music
void music_vbl_run(void) {
  // counted first: one that step_music puts off again waits for the next VBlank (it looped here
  // forever if this handler had run on until the next line 144)
  uint8_t n = music_vbl_ticks;
  music_vbl_ticks = 0;
  while (n--) {
    if (music_ready) step_music();
  }
}

// Music paced by the level. During play_level's loop (music_gate) every iteration grants one
// frame of music time (music_grant), and a tick only plays while there is time for it: when the
// level drops a frame, the music waits for it too and stays in sync with the level, like a song
// slowing down with the game. A tick without time stops the timer; the next grant plays it and
// restarts the timer, so the music shifts by the lag and its ticks keep their spacing (a tick
// that waited for the next interrupt instead played right before the following one: uneven
// note lengths). The time starts two frames ahead and builds up to a tick plus two frames.
// Times in 1/128 of a 4096 Hz timer count (a CGB double speed count is half of one): a frame,
// 70224 dots at 1024 dots a count, is exactly MUSIC_FRAME.
#define MUSIC_FRAME 8778u
volatile uint8_t music_gate;
static uint16_t music_allow;
static uint8_t music_blocked;   // a tick waits for time (the timer is stopped)

// The time a music tick takes (the timer pacing, main.c / music_select.c)
static uint16_t music_tick_time(void) {
  if (_cpu == CGB_TYPE && !fur_half) return (uint16_t)((uint16_t)fur_tbase << 6) + (fur_tfrac >> 8);
  return (uint16_t)((uint16_t)fur_tbase << 7) + (fur_tfrac >> 7);
}

// The timer says a tick is due (sound effect samples: not paced, the timer runs them)
static void music_tick(void) {
  if (!music_gate || sample_playing) {
    step_music();
    return;
  }
  uint16_t t = music_tick_time();
  if (music_allow >= t) {
    music_allow -= t;
    step_music();
    return;
  }
  TAC_REG = 0x00;
  music_blocked = 1;
}

// The waiting tick, now: the timer starts a full period (TMA: already the next one) from here.
// Interrupts off.
static void music_unblock(void) {
  music_blocked = 0;
  TIMA_REG = TMA_REG;
  IF_REG &= ~TIM_IFLAG;
  cgb_music_tick = 1;   // CGB, slow Furnace songs: the next interrupt is the half that skips
  TAC_REG = 0x04;
  if (music_ready) step_music();
}

void music_gate_on(void) {
  disable_interrupts();
  music_allow = 2u * MUSIC_FRAME;
  music_blocked = 0;
  music_gate = 1;
  enable_interrupts();
}

void music_gate_off(void) {
  disable_interrupts();
  music_gate = 0;
  if (music_blocked) music_unblock();
  enable_interrupts();
}

void music_grant(void) {
  uint16_t t = music_tick_time();
  uint16_t cap = t + 2u * MUSIC_FRAME;
  disable_interrupts();
  uint16_t a = music_allow + MUSIC_FRAME;
  if (a > cap) a = cap;
  if (music_blocked && a >= t && !sample_playing) {   // (a sample has the timer, and plays the ticks)
    music_allow = a - t;
    music_unblock();
  } else {
    music_allow = a;
  }
  enable_interrupts();
}

void music_borrow(uint8_t channels) {
  fur_mute |= channels;
}

// interrupts off (the timer interrupt or stop_sample) when it gives the wave channel back
void music_give_back(uint8_t channels) {
  uint8_t wave = fur_mute & channels & 4;
  if (!setting_music_enabled) return;
  fur_mute &= (uint8_t)~channels;
  if (wave) fur_reload_wave();
}

// Called by the timer interrupt to update music or stream samples
#ifdef DEBUG_PROFILE
extern volatile uint8_t gpmark;
static void play_music_safe_(void);
void play_music_safe(void) {
  uint8_t prof_prev = gpmark;
  gpmark = 20;   // tools/profile.py: "music (timer)"
  play_music_safe_();
  gpmark = prof_prev;
}
static void play_music_safe_(void) {
#else
void play_music_safe(void) {
#endif
  if (sample_playing) {
    if (!sample_play_isr()) return;
    if (sample_playing == SAMPLE_VOICE && !music_ready) {   // the song was stopped
      sample_playing = 0;
      NR30_REG = 0;
    }
    uint8_t music = (music_ready && setting_music_enabled);
    if (music && sample_keeps_music) {
      while (music_ready && fur_left <= 0) {
        music_tick();
        fur_left += fur_period_counts();
      }
    } else {
      fur_left = fur_tbase;
    }
    if (sample_playing && sample_playing != SAMPLE_ENDED) {
      sample_schedule();
      return;
    }
    // over: the timer goes on with the song, whose next tick stays when it was due
    TAC_REG = music ? 0x04 : 0x00;
    if (music) {
      if (sample_playing) music_give_back(4);
      TIMA_REG = (uint8_t)(0 - fur_left);
      TMA_REG = (uint8_t)(0 - fur_period_counts());
      cgb_music_tick = 0;
    }
    NR51_REG = 0xFF;   // (play_sample left only the wave channel on)
    sample_playing = 0;
    sample_keeps_music = 0;
    return;
  }
  if (music_ready && setting_music_enabled) {
    if (fur_half && (cgb_music_tick++ & 1u)) return;
    TMA_REG = (uint8_t)(0 - fur_period_counts());   // the period after this one
    music_tick();
  }
}

void main(void) {
  music_ready = 0;
  sample_playing = 0;
  fur_playing = 0;
  fur_beats_start(FUR_NONE);

  if (dmg_look_saved()) dmg_look_boot();   // the DMG version on a GBC / SGB
  if (_cpu == CGB_TYPE) cpu_fast();
  sgb_init();   // before the timer and joypad: the SGB packets use the joypad register

#ifdef DEBUG_PROFILE
  // Profiling build: tools/mesen_profile.lua writes level + 1 to gplevel; then straight in
  while (gplevel == 0) wait_vbl_done();
  selected = (uint8_t)(gplevel - 1u);
#endif

  if (boot_level != 0xFFu) {
    selected = boot_level;
    current_state = STATE_PLAY_LEVEL;
  }

  init_save_system();
  sgb_border_load();

  sound_init();   // sound on, and the Furnace zombie step this chip needs (music_select.c)

  TAC_REG = 0x04;
  add_TIM(play_music_safe);
  set_interrupts(VBL_IFLAG | TIM_IFLAG);

  if (setting_music_enabled && current_state != STATE_INTRO) {   // the splash is silent: it starts the theme as it leaves
    music_play_menu();
    music_ready = 1;
  }
  enable_interrupts();

  while (1) {
    if ((sgb_in_level == 1u || sgb_in_level == SGB_DMG_LEVEL) && current_state != STATE_PLAY_LEVEL && current_state != STATE_LEVEL_COMPLETE) sgb_leave_level();
    switch (current_state) {
      case STATE_MENU:
        current_state = update_menu_state();
        break;
      case STATE_LEVEL_SELECT:
        current_state = update_level_select_state();
        break;
      case STATE_NEW_MENU_SELECT:
        // back from an extra level: its list (the old level select)
        current_state = (selected >= NUM_MAIN_LEVELS) ? update_level_select_state() : update_new_menu_select_state();
        break;
      case STATE_PLAY_LEVEL:
        current_state = update_play_level_state();
        break;
      case STATE_MUSIC_TEST:
        current_state = update_music_test_state();
        break;
      case STATE_SETTINGS:
        current_state = update_settings_state();
        break;
      case STATE_LEVEL_COMPLETE:
        current_state = update_level_complete_state();
        break;
      case STATE_ICON_SELECT:
        current_state = update_icon_select_state();
        break;
      case STATE_CREDITS:
        current_state = update_credits_state();
        break;
      case STATE_INTRO:
        current_state = update_intro_state();
        break;
    }
  }
}
