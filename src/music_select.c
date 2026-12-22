#pragma bank 25
// Music: the Furnace songs (include/music.h)

#include <gb/gb.h>
#include "dmg_look.h"
#include "music.h"
#include "furplayer.h"
#include "settings.h"
#include "collision.h"
#include "sample_player.h"

extern uint8_t music_ready;
extern volatile uint8_t current_music_divider;
extern volatile uint16_t music_ticks;
extern uint16_t menu_voice_tick;   // main.c

static const uint8_t level_fur[] = FUR_LEVEL_SONGS;
static const uint16_t fur_ends[] = FUR_SONG_ENDS;
uint16_t fur_end;     // ticks after which the Furnace song stops, 0: it loops (main.c)
uint8_t fur_bgroup;   // beat timeline group of the Furnace song playing (furnace_songs.c)

// Furnace's zombie-mode volume step is NRx2 = 09, 11, 08 (-1 on hardware: SameBoy, Furnace's
// core). Emulators count those writes differently: mGBA (CGB mode) zeroes the volume when a
// period-0 write flips the direction, Gearboy's 09 write runs an extra envelope step, so the
// notes cut off (mGBA) or never faded (Gearboy: Jumper's crash kept ringing). fur_zalt picks
// the writes the player's op_zombie uses: 0x11 the standard step, 0x09 (-n) & 15 x (09, 09, 08),
// 0x08 (-n) & 15 x 08 (+1 each there). Tried at boot on channel 2 (muted in NR51, duty 75 %,
// fastest period): the volume each way ends at, read back from PCM12.
extern uint8_t fur_zalt;    // furplayer_tick.s (HRAM)
// Gambatte has no PCM12 (reads 0): fur_gamb = 1 makes op_nr43s speed up slow noise clocks, which
// Gambatte before Sep 2025 (Delta, Manic Emu) kept after NR43 changed, silencing the next hits
extern uint8_t fur_gamb;

// One Furnace volume step of -1, done with this chip's writes: trigger channel 2 at NRx2 = nr22
// (volume 8), then n x (09, mid, 08), or n x 08 when mid is 0. The volume it ends at (7 = right)
static uint8_t step_probe(uint8_t nr22, uint8_t mid, uint8_t n) {
    NR22_REG = nr22;
    NR24_REG = 0x87;        // trigger
    do {
        if (mid) {
            NR22_REG = 0x09;
            NR22_REG = mid;
        }
        NR22_REG = 0x08;
    } while (--n);
    // mGBA stops updating a channel's PCM12 output once its volume is 0, so the read would show
    // the level from before the last write; writing NR21 updates it
    NR21_REG = 0xC0;
    uint8_t m = 0;
    for (uint8_t i = 0; i < 32u; i++) {
        uint8_t v = PCM12_REG >> 4;
        if (v > m) m = v;
    }
    return m;
}

// Sound on at boot, and the zombie step this chip needs (fur_zalt)
void sound_init(void) BANKED {
    NR52_REG = 0x80;
    NR51_REG = 0x00;        // silent while probing
    NR50_REG = 0x77;
    fur_zalt = 0x11;
    fur_gamb = 0;
    if (GBC_HARDWARE()) {   // (the DMG look too: the sound chip is the same)
        NR21_REG = 0xC0;
        NR23_REG = 0xFF;
        // the first way that really ends at 7 (measured 2026-11-30): (09, 11, 08) on hardware,
        // SameBoy, Mesen; 15 x (09, 09, 08) on mGBA; 15 x 08 on Gearboy (its 09 write runs an
        // envelope step too). Gambatte reads 0 for all (no PCM12): it keeps (09, 11, 08)
        uint8_t std = step_probe(0x88, 0x11, 1);
        if (std != 7) {
            uint8_t mg = step_probe(0x88, 0x09, 15);
            if (mg == 7) fur_zalt = 0x09;
            else if (step_probe(0x88, 0x00, 15) == 7) fur_zalt = 0x08;
            else if ((std | mg) == 0) fur_gamb = 1;
        }
        NR22_REG = 0x00;    // DAC off: channel 2 stops
    }
    // MUSIC FIX (settings): 09 whatever the probe found, for emulators the probe gets wrong
    if (setting_music_fix) fur_zalt = 0x09;
    NR51_REG = 0xFF;
}

void music_play_fur(uint8_t id) BANKED {
    disable_interrupts();
    music_ready = 0;
    sample_playing = 0;
    sample_keeps_music = 0;
    TAC_REG = 0x00;
    // with music off the song still runs silently (the music test plays it)
    fur_mute = setting_music_enabled ? 0 : 0x0F;
    fur_play(fur_songs[id].song, fur_songs[id].bank);
    // wave synths click unless their wave rotation follows the real time: the timer interrupt
    // comes a little early or late (CGB runs in double speed, main.c)
    fur_measure_time(_cpu == CGB_TYPE);
    music_vbl_ticks = 0;
    music_ticks = 0;
    fur_end = fur_ends[id];
    fur_beats_start(id);
    menu_voice_tick = (id == FUR_MENULOOP) ? 0 : MENU_VOICE_NONE;

    // timer: one interrupt per Furnace tick, TMA set for each period (main.c)
    // 1/16 cycles per timer count: 16384, or 8192 in double speed (shifts: SDCC's 32-bit
    // division would land in the full bank 0)
    fur_half = 0;
    cgb_music_tick = 0;
    if (_cpu == CGB_TYPE && (fur_period >> 13) < 256) {
        fur_tbase = (uint8_t)(fur_period >> 13);
        fur_tfrac = ((uint16_t)fur_period & 8191u) << 1;   // in 1/16384 counts
    } else {
        // DMG, or a CGB song slower than 32 Hz (every other interrupt ticks, main.c)
        if (_cpu == CGB_TYPE) fur_half = 1;
        fur_tbase = (uint8_t)(fur_period >> 14);
        fur_tfrac = (uint16_t)fur_period & 16383u;
    }
    fur_tacc = 0;
    fur_left = fur_tbase;
    current_music_divider = (uint8_t)(0 - fur_tbase);   // for code that restarts the timer
    TMA_REG = current_music_divider;
    TIMA_REG = current_music_divider;
    IF_REG &= ~TIM_IFLAG;
    TAC_REG = 0x04;
    enable_interrupts();
}

void music_play_menu(void) BANKED {
    music_play_fur(FUR_MENULOOP);
}

uint8_t music_play_level_fur(uint8_t level_idx) BANKED {
    if (level_idx >= sizeof(level_fur) || level_fur[level_idx] == FUR_NONE) return 0;
    music_play_fur(level_fur[level_idx]);
    return 1;
}

void music_reload_wave(void) BANKED {
    fur_reload_wave();
}
