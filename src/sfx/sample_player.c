#include <gb/gb.h>
#include "music.h"
#include <gb/hardware.h>
#include "sample_player.h"
#include "settings.h"

// 4 bit samples at 8192 Hz on the wave channel. Wave RAM holds 32 samples (16 bytes); the timer
// interrupt writes the next ones and restarts the channel.
//
// Like the Furnace player's wave synths (fur_measure_time), a refill follows the real time and not
// the interrupt, which comes late when VBlank or a music tick is in the way: DIV tells how far the
// sample is, the refill starts from there, exactly when DIV reaches a whole byte. Refills come
// every SAMPLE_STEP bytes, sooner than the 16 wave RAM holds, so a late one doesn't let the channel
// wrap around to samples it played already. (Refills of 16 bytes at the interrupt's own time popped:
// a late one played the start of the block again and shifted the rest, and the channel's length
// counter could stop it before the refill, which jumps the output from the middle to full scale.)
//
// A restarted channel plays what its sample buffer still holds, from the wave before, until its first
// step: a wrong sample at every refill, the worst of the noise. So that step is made very short (the
// frequency the restart takes), and the sample goes on from wave RAM's second one.
// In DIV counts (2 samples, a byte: 4, or 8 in double speed): the .equs in sample_play_isr.

extern uint8_t music_ready;
extern volatile uint8_t current_music_divider;

volatile uint8_t sample_playing = 0;
volatile uint8_t sample_keeps_music = 0;
static uint8_t play_bank = 0;
static const uint8_t *play_sample_ptr = 0;
static uint16_t play_length = 0;   // bytes left
uint8_t play_div;                  // DIV at the last refill (or the first one to come)
static uint8_t play_unit;          // DIV and timer counts a byte (2 samples): 4, 8 in double speed

// The timer interrupt while a sample plays (interrupts off): refills wave RAM at the next whole byte,
// takes that time off the song's (fur_left) and sets the timer for the next refill. In assembly: about
// 5 a frame, and the DMG title has little time left. Returns 0 when that was all, 1 when there is more
// to do (play_music_safe, main.c), the timer not set: a music tick is due, or the sample is over
// (sample_playing = SAMPLE_ENDED, the channel is off), or the music isn't playing.
uint8_t sample_play_isr(void) __nonbanked __naked {
    __asm
        .equ STEP, 14           ; bytes between refills
        ; a DMG menu (its STAT handler is on: step_music, main.c): not in the way of that handler or of
        ; VBlank, which have a line to hit. When one is near, come back after it (waiting here took up
        ; to 15 lines off the title's frame)
        ldh a, (0xFF)
        bit 1, a
        jr z, 3$
        ldh a, (0x44)
        ld c, a
        ldh a, (0x45)           ; LYC - LY
        sub c
        cp #12
        jr c, 2$
        ld a, #144
        sub c
        cp #12
        jr nc, 3$
2$:     add a, a                ; 2 lines after it: a line lasts 1.78 counts
        add a, #4
        cpl
        inc a
        ldh (_TIMA_REG), a
        xor a
        ret
3$:
        ld a, (#_play_div)
        ld c, a
        ldh a, (0x04)
        sub c                   ; DIV counts since the last refill
        inc a
        ld b, a
        ld a, (#_play_unit)
        dec a
        or b
        inc a                   ; the next whole byte, a full count from now at least (the time to there)
        ld e, a
        add a, c
        ld (#_play_div), a
        ld d, a                 ; D = DIV at this refill
        srl e
        srl e
        ld a, (#_play_unit)
        bit 3, a
        jr z, 4$
        srl e
4$:                             ; E = bytes moved on
        ld hl, #_play_length
        ld a, (hl)
        sub e
        ld (hl+), a
        ld c, a
        ld a, (hl)
        sbc a, #0
        ld (hl), a
        jp c, 9$
        jr nz, 5$
        ld a, c
        cp #16                  ; not a whole wave RAM left: the end
        jp c, 9$
5$:     ld hl, #_play_sample_ptr
        ld a, (hl)
        add a, e
        ld (hl+), a
        ld c, a
        ld a, (hl)
        adc a, #0
        ld (hl), a
        ld h, a
        ld l, c                 ; HL = the samples from there on
        ld a, (#__current_bank)
        ld b, a
        ld a, (#_play_bank)
        ld (#__current_bank), a
        ld (_rROMB0), a

6$:     ldh a, (0x04)           ; the moment itself (past it: now)
        sub d
        bit 7, a
        jr nz, 6$

        ld a, #0xF0             ; the first step after the restart: 32 cycles (see the top)
        ldh (_NR33_REG), a
        xor a                   ; as short as can be: the channel is off from here to the trigger
        ldh (_NR30_REG), a
        .irp ofs,0,1,2,3,4,5,6,7,8,9,10,11,12,13,14,15
            ld a, (hl+)
            ldh (__AUD3WAVERAM+ofs), a
        .endm
        ld a, #0x80
        ldh (_NR30_REG), a
        ld a, #0x87             ; restart, no length counter
        ldh (_NR34_REG), a
        xor a                   ; 8192 Hz from the second step on
        ldh (_NR33_REG), a

        ld a, b
        ld (#__current_bank), a
        ld (_rROMB0), a

        ld a, (#_sample_keeps_music)
        or a
        jr z, _sample_schedule
        ld a, (#_music_ready)
        or a
        jr z, 8$
        ld a, (#_setting_music_enabled)
        or a
        jr z, 8$
        ld a, (#_play_unit)     ; a byte lasts 1 count of 4096 Hz, 2 of 8192 Hz
        bit 3, a
        jr z, 7$
        ld a, (#_fur_half)
        or a
        jr nz, 7$
        sla e
7$:     ld hl, #_fur_left
        ld a, (hl)
        sub e
        ld (hl+), a
        ld e, a
        ld a, (hl)
        sbc a, #0
        ld (hl), a
        bit 7, a
        jr nz, 8$
        or e
        jr nz, _sample_schedule
8$:     ld a, #1                ; a tick is due
        ret

9$:     xor a
        ldh (_NR30_REG), a
        ld a, #SAMPLE_ENDED
        ld (#_sample_playing), a
        ld a, #1
        ret

; The timer for the next refill: STEP bytes after the last one, or sooner: before the VBlank handler
; and the STAT handler of the DMG menus, which would make it late, and at a music tick due before it, so the
; song keeps its time under a sample. Times in counts since the last refill (B: the one found so far).
; Returns 0. Interrupts off.
_sample_schedule::
        ld a, (#_play_div)
        ld c, a
        ldh a, (0x04)
        sub c
        ld c, a                 ; C = now
        ld a, (#_play_unit)
        ld b, #STEP * 4
        bit 3, a
        jr z, 11$
        ld b, #STEP * 8
11$:    ldh a, (0xFF)
        bit 1, a
        jr nz, 12$
        ld a, #140
        call 20$
        jr 14$
12$:    ld a, #131              ; (the refill starts 12 lines before these handlers at least)
        call 20$
        ldh a, (0x45)
        inc a                   ; 255: done for this frame, VBlank sets the next one: the title has line 12
        jr nz, 13$              ; (the other menus: later)
        ld a, #14
13$:    sub #14
        call 20$
14$:    ld a, (#_sample_keeps_music)
        or a
        jr z, 16$
        ld hl, #_fur_left + 1
        ld a, (hl-)
        or a
        jr nz, 16$
        ld a, (hl)
        cp #30
        jr nc, 16$
        add a, a
        add a, a
        ld l, a
        ld a, (#_fur_half)
        or a
        ld a, l
        jr z, 15$
        add a, a
        jr c, 16$
15$:    cp b
        jr nc, 16$
        ld b, a
16$:    ld a, (#_play_div)
        ld l, a
        ldh a, (0x04)
        sub l
        ld c, a
        ld a, (#_play_unit)     ; the interrupt comes 2 counts before the refill (3 in double speed)
        rrca
        rrca
        inc a
        add a, c
        ld c, a
        ld a, b
        sub c
        jr c, 17$
        jr nz, 18$
17$:    ld a, #1                ; late already: at once
18$:    cpl
        inc a
        ldh (_TIMA_REG), a
        ld a, #-(STEP * 8)      ; (never reached: each interrupt sets the timer)
        ldh (_TMA_REG), a
        ld a, #0x07             ; 16384 Hz (32768 in double speed): counts with DIV
        ldh (_TAC_REG), a
        xor a
        ret

; A refill due in the 16 lines from line A on: B = just before that line instead
20$:    ld l, a
        ldh a, (0x44)
        ld h, a
        ld a, l
        sub h
        jr nc, 21$
        sub #102                ; in the next frame: + 154
21$:    cp #32
        ret nc                  ; far off, or past it
        ld l, a                 ; a line lasts 1.78 counts (3.56 in double speed)
        add a, a
        add a, a
        add a, a
        sub l
        srl a
        srl a
        ld l, a
        ld a, (#_play_unit)
        bit 3, a
        ld a, l
        ld h, #28
        jr z, 22$
        add a, a
        ld h, #56
22$:    add a, c
        cp #12                  ; not right after the last one
        ret c
        cp b
        ret nc
        ld l, a
        add a, h
        cp b
        ret c                   ; after those lines anyway
        ld b, l
        ret
    __endasm;
}

// Interrupts off. kind: SAMPLE_SFX or SAMPLE_VOICE
static void sample_start(uint8_t kind, uint8_t bank, const uint8_t *sample, uint16_t length) {
    play_bank = bank;
    play_sample_ptr = sample;
    play_length = length;
    play_unit = (_cpu == CGB_TYPE) ? 8u : 4u;
    play_div = (uint8_t)(DIV_REG + play_unit);
    sample_playing = kind;
    sample_play_isr();
    NR32_REG = 0x20;   // volume 100%
    sample_schedule();
}

// The song's next tick, for the timer to keep while a sample drives it (fur_left). Interrupts off.
static void sample_take_music(void) {
    if (!sample_playing) {
        uint8_t left = (uint8_t)(0u - TIMA_REG);
        if (fur_half) {
            left >>= 1;
            if (cgb_music_tick & 1u) left += fur_tbase >> 1;   // the interrupt after the next one
        }
        fur_left = (IF_REG & TIM_IFLAG) ? 0 : left;
    }
    sample_keeps_music = 1;
    music_borrow(4);   // the song stops writing channel 3
}

void play_sample(uint8_t bank, const uint8_t *sample, uint16_t length) {
    if (!setting_sfx_enabled) {
        // the callers stop the timer: the menu voice would hang on its last samples
        if (sample_playing == SAMPLE_VOICE) stop_sample();
        return;
    }
    disable_interrupts();
    sample_keeps_music = 0;

    // Cut off all music channels immediately so no held notes continue droning
    NR12_REG = 0x00; NR14_REG = 0x80;
    NR22_REG = 0x00; NR24_REG = 0x80;
    NR30_REG = 0x00;
    NR42_REG = 0x00; NR44_REG = 0x80;

    NR52_REG = 0x80;
    NR50_REG = 0x77;
    // Route ONLY Channel 3 in stereo pan (left & right), isolating sample playback
    NR51_REG = 0x44;

    sample_start(SAMPLE_SFX, bank, sample, length);
    enable_interrupts();
}

void play_sample_with_music(uint8_t bank, const uint8_t *sample, uint16_t length) {
    if (!setting_sfx_enabled) return;
    disable_interrupts();
    NR52_REG = 0x80;
    NR50_REG = 0x77;
    // Keep all channels routed in stereo
    NR51_REG = 0xFF;
    sample_take_music();
    sample_start(SAMPLE_SFX, bank, sample, length);
    enable_interrupts();
}

// The menu theme's voice (tools/menu_voice.py), from the song's own tick (step_music, main.c): part
// of the music, so it doesn't follow the sound effects setting. A sound effect playing goes first.
void sample_start_voice(uint8_t bank, const uint8_t *sample, uint16_t length) {
    if (sample_playing) return;
    NR52_REG = 0x80;   // fur_play leaves the sound off until the song's first tick, right after this
    sample_take_music();
    sample_start(SAMPLE_VOICE, bank, sample, length);
}

// (a sound effect: the menu voice doesn't count)
uint8_t is_sample_playing(void) {
    return sample_playing == SAMPLE_SFX;
}

void stop_sample(void) {
    disable_interrupts();
    sample_playing = 0;
    sample_keeps_music = 0;
    play_length = 0;
    NR30_REG = 0x00;
    NR51_REG = 0xFF;
    if (music_ready) {
        music_give_back(4);
        TMA_REG = current_music_divider;
        TIMA_REG = current_music_divider;
        IF_REG &= ~TIM_IFLAG;
        TAC_REG = 0x04;
    } else {
        TAC_REG = 0x00;
    }
    enable_interrupts();
}
