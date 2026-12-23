// Sound test for the WonderSwan Color: 8 channels of samples, mixed by the processor (README.md).
// A: the next way of playing them. Left, right: the song.
#include <stdint.h>
#include <string.h>
#include <wonderful.h>
#include <ws.h>
#include "songs.h"

#define RING 0x2000u                    // 16 blocks of 32 samples, 4 waveforms each: 64 bytes a block
#define PCM 0x2400u                     // channel 2's samples: two frames
#define ACC 0x2600u                     // the sums: up to 4 streams of 202
#define ACC_SIZE 408u
#define MAP 0x3000u
#ifndef START_WAIT
#define START_WAIT 30
#endif
#define LEAD 240u                       // samples the waveforms are written ahead

typedef struct {
    uint16_t pos, frac, step, whole;
    uint8_t vol, on, bank, stream;
    uint16_t end, loop;
    uint8_t v, no;
} Voice;
void mix(Voice *v, int16_t *dst, uint16_t n);
void clear(uint16_t *dst, uint16_t value, uint16_t n);
void out8(const int16_t *src, uint8_t *dst, uint16_t pairs);
void out4(const int16_t *src, uint8_t *dst, uint16_t pairs);
void out44(const int16_t *src, uint8_t *dst, uint16_t pairs);

#define ROM0(a) ((const uint8_t __far *)MK_FP(0x2000, (a)))
Voice voices[8];
const Song *song;
uint8_t song_no, mode, half, streams;
uint16_t song_p, wpos, tick_left;
uint8_t song_bank, mults[4];
volatile uint8_t vbl_n, block;
uint8_t load, load_max;
uint16_t frames_n, late;

__attribute__((assume_ss_data, interrupt)) void __far vbl(void) {
    vbl_n++;
    ws_int_ack(WS_INT_ACK_VBLANK);
}
// every 32 lines, that is 32 samples: the next waveforms
__attribute__((assume_ss_data, interrupt)) void __far hbl(void) {
    block = (block + 1) & 15;
    outportb(0x8F, (RING >> 6) + block);
    ws_int_ack(WS_INT_ACK_HBL_TIMER);
}

static void volume(Voice *v) { v->vol = (uint16_t)v->v * mults[v->stream] >> 8; }

static void tick(void) {
    outportb(0xC2, song_bank);
    const uint8_t __far *q = ROM0(song_p);
    if (*q == 1) { outportb(0xC2, ++song_bank); q = ROM0(0); }
    if (*q == 0) { outportb(0xC2, song_bank = song->bank); q = ROM0(song->loop); }
    tick_left = *q++;
    for (uint8_t n = *q++; n; n--) {
        uint8_t a = *q++;
        Voice *v = &voices[a & 7];
        if (a & 8) {
            const Sample *t = &samples[song->first + *q++];
            v->pos = t->start + *(const uint16_t __far *)q; q += 2;
            v->frac = 0;
            v->bank = t->bank; v->end = t->end; v->loop = t->loop;
            v->on = 1;
        }
        if (a & 16) { v->step = *(const uint16_t __far *)q; v->whole = q[2]; q += 3; }
        if (a & 32) { v->v = *q++; volume(v); }
    }
    song_p = FP_OFF(q);
}

static void sound_off(void) {
    outportb(WS_SDMA_CTRL_PORT, 0);
    outportb(WS_TIMER_CTRL_PORT, 0);
    outportb(0x90, 0);
    outportb(0x89, 0x80);
}
static void sound_mode(void) {
    static const uint8_t n[3] = {1, 4, 2};
    streams = n[mode];
    for (uint8_t i = 0; i < 8; i++) {
        Voice *v = &voices[i];
        v->stream = (mode == 0) ? 0 : (mode == 1) ? i >> 1 : i & 1;
        mults[v->stream] = song->mult[mode][v->stream];
        volume(v);
    }
}
static void song_start(void) {
    song = &songs[song_no];
    memset(voices, 0, sizeof(voices));
    song_bank = song->bank;
    song_p = song->at;
    tick_left = 0;
    sound_mode();
}
// Both clocks start here, right after the picture's end, and stay in step with it
static void sound_on(void) {
    sound_off();
    clear((uint16_t *)PCM, 0x8080, 201);
    clear((uint16_t *)RING, 0x8888, 512);
    if (mode == 2) for (uint8_t b = 0; b < 16; b++) clear((uint16_t *)(RING + 32 + b * 64u), 0, 8);
    half = 1;
    wpos = LEAD;
    for (uint8_t c = 0; c < 4; c++) outportw(0x80 + 2 * c, 2048 - 256);
    outportb(0x94, 0x0F);
    outportw(0x88, 0); outportw(0x8A, 0);
    if (mode == 1) for (uint8_t c = 0; c < 4; c++) outportb(0x88 + c, song->hw[c] * 17);
    if (mode == 2) { outportb(0x88, 0xFF); outportb(0x8A, 0x11); }
    // the speaker gets 8 bits: all of them, or the upper ones of 9
    outportb(0x91, 0x09 | (mode == 2 ? WS_SOUND_OUT_CTRL_SPEAKER_VOLUME_400 : WS_SOUND_OUT_CTRL_SPEAKER_VOLUME_800));
    outportw(WS_SDMA_SOURCE_L_PORT, PCM); outportb(WS_SDMA_SOURCE_H_PORT, 0);
    outportw(WS_SDMA_LENGTH_L_PORT, 402); outportb(WS_SDMA_LENGTH_H_PORT, 0);
    outportw(WS_TIMER_HBL_RELOAD_PORT, 32);
    uint8_t l = inportb(0x02);
    while (inportb(0x02) == l) ;
    ia16_disable_irq();
    block = 0;
    outportb(0x8F, RING >> 6);
    if (mode) {
        // the timer's interrupt comes early in a line: the channels start so that a waveform's end is just before it
        outportb(WS_TIMER_CTRL_PORT, WS_TIMER_CTRL_HBL_REPEAT);
        for (uint8_t i = START_WAIT; i; i--) __asm__ volatile ("nop");
        outportb(0x90, mode == 1 ? 0x0F : 0x27);
    } else outportb(0x90, 0x22);
    if (mode != 1) outportb(WS_SDMA_CTRL_PORT, WS_SDMA_CTRL_ENABLE | WS_SDMA_CTRL_REPEAT | WS_SDMA_CTRL_RATE_12000);
    ia16_enable_irq();
}

static void sound_frame(void) {
    uint8_t n = half ? 202 : 200;
    clear((uint16_t *)ACC, mode == 1 ? 0x8800 : 0x8080, streams * (ACC_SIZE / 2));
    for (uint8_t at = 0; at < n;) {
        if (!tick_left) tick();
        uint8_t m = n - at;
        if (m > tick_left) m = tick_left;
        for (Voice *v = voices; v < voices + 8; v++) {
            if (!v->on) continue;
            mix(v, (int16_t *)(ACC + v->stream * ACC_SIZE + at * 2u), m);
            if (v->pos >= v->end) {
                if (v->loop) v->pos -= v->loop;
                else v->on = 0;
            }
        }
        at += m;
        tick_left -= m;
    }
    if (mode != 1) out8((int16_t *)ACC, (uint8_t *)PCM + (half ? 200 : 0), n >> 1);
    if (mode) {
        for (uint8_t at = 0; at < n;) {         // up to the end of a block at a time
            uint8_t in = wpos & 31, m = 32 - in;
            if (m > n - at) m = n - at;
            uint8_t *d = (uint8_t *)(RING + ((wpos >> 5) << 6) + (in >> 1));
            if (mode == 1) for (uint8_t s = 0; s < 4; s++) out4((int16_t *)(ACC + s * ACC_SIZE + at * 2u), d + s * 16, m >> 1);
            else out44((int16_t *)(ACC + ACC_SIZE + at * 2u), d, m >> 1);
            at += m;
            wpos = (wpos + m) & 511;
        }
    }
    half ^= 1;
}

static void text(uint8_t x, uint8_t y, const char *s, uint8_t w) {
    uint16_t *p = (uint16_t *)MAP + y * 32 + x;
    for (; w; w--) {
        char c = *s;
        if (c) s++;
        *p++ = (c >= 'A') ? c - 'A' + 13 : (c >= '0') ? c - '0' + 3 : (c == '/') ? 2 : (c == '%') ? 1 : 0;
    }
}
static void number(uint8_t x, uint8_t y, uint8_t n) {
    char s[4] = {n >= 100 ? '0' + n / 100 : ' ', n >= 10 ? '0' + n / 10 % 10 : ' ', '0' + n % 10, 0};
    text(x, y, s, 3);
}
static void screen(void) {
    static const char *const what[3][2] = {
        {"SOUND 1 OF 3", "ALL 8 IN CHANNEL 2"},
        {"SOUND 2 OF 3", "2 IN EACH WAVE CHANNEL"},
        {"SOUND 3 OF 3", "4 IN CH 2   4 IN CH 1 AND 3"}};
    text(1, 1, song->name, 26);
    text(1, 3, what[mode][0], 26);
    text(1, 4, what[mode][1], 27);
    text(1, 14, "PROCESSOR", 9);
    text(15, 14, "% MOST    %", 11);
    text(1, 16, "A SOUND   LEFT RIGHT SONG", 26);
}

int main(void) {
    ia16_disable_irq();
    outportb(0x00, 0);
    outportb(0x60, 0xC0);
    outportb(0x16, 200);
    outportb(0x17, 197);
    outportb(0x01, 0);
    outportb(0x07, MAP >> 11);
    outportb(0x10, 0); outportb(0x11, 0);
    outportb(0x14, 1);
    memset((void *)MAP, 0, 0x800);
    memset((void *)0x4000, 0, 64 * 32);
    for (uint8_t t = 0; t < 39; t++) for (uint8_t y = 0; y < 8; y++) {
        uint8_t *d = (uint8_t *)0x4000 + t * 32u + y * 4u;
        d[0] = font[t * 16u + y * 2u]; d[1] = font[t * 16u + y * 2u + 1];
    }
    for (uint8_t y = 0; y < 7; y++) { *(uint32_t *)(0x4000 + 39 * 32u + y * 4u) = 0x00FE0000; *(uint32_t *)(0x4000 + 40 * 32u + y * 4u) = 0x00FE00FE; }
    uint16_t *pal = (uint16_t *)0xFE00;
    pal[0] = 0x013; pal[1] = 0x8AF; pal[2] = 0xCDF; pal[3] = 0xFFF; pal[4] = 0x4F6; pal[5] = 0x135;
    outportb(0x00, 1);
    ws_int_set_handler(WS_INT_VBLANK, vbl);
    ws_int_set_handler(WS_INT_HBL_TIMER, hbl);
    ws_int_enable(WS_INT_ENABLE_VBLANK | WS_INT_ENABLE_HBL_TIMER);
    ia16_enable_irq();
    song_start();
    screen();
    uint8_t seen = vbl_n, keys = 0, fresh = 1, y = 0;
    for (;;) {
        while (vbl_n == seen) ia16_halt();
        if ((uint8_t)(vbl_n - seen) > 1 && !fresh) late++;
        seen = vbl_n;
        if (fresh) { sound_on(); fresh = 0; load_max = 0; frames_n = 0; }
        uint8_t a = inportb(0x02);
        sound_frame();
        uint8_t b = inportb(0x02);
        load = (b >= a) ? b - a : b + 201 - a;
        if (load > load_max) load_max = load;
        frames_n++;
        // two bars a frame
        for (uint8_t i = 0; i < 2; i++, y = (y + 1) & 7) {
            uint8_t v = voices[y].on ? (voices[y].v + 12) / 12 : 0;
            uint16_t *p = (uint16_t *)MAP + (6 + (y & 7) - 0) * 32 + 3;
            *(p - 2) = y + 4;
            for (uint8_t k = 0; k < 22; k++) *p++ = k < v ? 39 : 40;
        }
        if (!(frames_n & 15)) { number(11, 14, load * 100u / 201); number(22, 14, load_max * 100u / 201); }
        uint8_t was = keys;
        uint16_t kk = ws_keypad_scan();
        keys = (kk & WS_KEY_A ? 1 : 0) | (kk & WS_KEY_X2 ? 2 : 0) | (kk & WS_KEY_X4 ? 4 : 0);
        uint8_t k = keys & ~was;
        if (k & 1) { mode = (mode == 2) ? 0 : mode + 1; sound_mode(); fresh = 1; }
        if (k & 2) { song_no = (song_no + 1 == SONGS) ? 0 : song_no + 1; song_start(); fresh = 1; }
        if (k & 4) { song_no = song_no ? song_no - 1 : SONGS - 1; song_start(); fresh = 1; }
        if (fresh) { sound_off(); screen(); seen = vbl_n; }
    }
}
