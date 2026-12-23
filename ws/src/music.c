// The music: 8 channels of samples, mixed by the processor (ws/tools/music.py makes the songs). 12000 samples a second are 201 a
// frame, one a screen line, so the sound's copying (sound DMA, a ring of two frames) and the picture never drift apart: each
// frame's interrupt mixes the half not playing. With headphones the samples go to the Color's 8 (16) bit output for them,
// which is 8 times as loud as channel 2; the speaker gets channel 2.
#include "play.h"

#define N1 200u                         // the ring's halves: even
#define N2 202u

typedef struct {                        // (mix.S)
    uint16_t pos, frac, step, whole;
    uint8_t vol, on, bank, pad;
    uint16_t end, loop;
} Voice;
void mix(Voice *v, int16_t *dst, uint16_t n);
void clear(uint16_t *dst, uint16_t value, uint16_t n);
void out8(const int16_t *src, uint8_t *dst, uint16_t pairs);

volatile uint8_t mus_on;
volatile uint16_t mus_frame;
volatile uint8_t mus_again;             // the song begins (for the hits)
static volatile uint8_t mus_new;        // the output has to start
uint8_t mus_pcm[N1 + N2] __attribute__((aligned(2)));
static int16_t acc[N2];
static Voice voices[8];
static WsSong song;
static uint8_t mus_bank, tick_left, half, phones;
static uint16_t mus_p;

static void out_off(void) {
    outportb(WS_SDMA_CTRL_PORT, 0);
    outportw(WS_HYPERV_CTRL_PORT, 0);
    outportb(0x90, 0x88);               // only channel 4, the noise
}
static void out_on(void) {
    out_off();
    phones = inportb(0x91) & WS_SOUND_OUT_CTRL_HEADPHONE_DETECT;
    clear((uint16_t *)mus_pcm, phones ? 0 : 0x8080u, (N1 + N2) / 2);
    half = 1;
    outportw(WS_SDMA_SOURCE_L_PORT, (uint16_t)mus_pcm); outportb(WS_SDMA_SOURCE_H_PORT, 0);
    outportw(WS_SDMA_LENGTH_L_PORT, N1 + N2); outportb(WS_SDMA_LENGTH_H_PORT, 0);
    if (phones) {
        outportw(WS_HYPERV_CTRL_PORT, WS_HYPERV_CTRL_ENABLE | WS_HYPERV_CTRL_RESET | WS_HYPERV_CTRL_TARGET_MONO |
                 WS_HYPERV_CTRL_EXT_SIGNED | WS_HYPERV_CTRL_VOLUME_50 | WS_HYPERV_CTRL_RATE_24000);
    } else {
        outportb(0x94, 0x0F);
        outportb(0x89, 0x80);
        outportb(0x90, 0xAA);           // channel 2 plays samples
    }
    outportb(WS_SDMA_CTRL_PORT, WS_SDMA_CTRL_ENABLE | WS_SDMA_CTRL_REPEAT | WS_SDMA_CTRL_RATE_12000 |
             (phones ? WS_SDMA_CTRL_TARGET_HYPERV : WS_SDMA_CTRL_TARGET_CH2));
}

static void notes(void) {
    BANK1(mus_bank);
    const uint8_t __far *q = ROM1(mus_p);
    if (*q == 1) { BANK1(++mus_bank); q = ROM1(0); }
    if (*q == 0) {
        BANK1(mus_bank = song.bank);
        q = ROM1(song.loop);
        mus_frame = 0;
        mus_again = 1;
    }
    tick_left = *q++;
    for (uint8_t n = *q++; n; n--) {
        uint8_t a = *q++;
        Voice *v = voices + (a & 7);
        if (a & 8) {
            const WsSample __far *s = ws_samples + song.first + *q++;
            v->pos = s->start + *(const uint16_t __far *)q;
            q += 2;
            v->frac = 0;
            v->bank = s->bank; v->end = s->end; v->loop = s->loop;
            v->on = 1;
        }
        if (a & 16) { v->step = *(const uint16_t __far *)q; v->whole = q[2]; q += 3; }
        if (a & 32) v->vol = *q++;
    }
    mus_p = FP_OFF(q);
}

// One frame of it, from the vblank interrupt
void mus_tick(void) {
    uint8_t bank = inportb(0xC3);
    if (mus_new || (inportb(0x91) & WS_SOUND_OUT_CTRL_HEADPHONE_DETECT) != phones) { mus_new = 0; out_on(); }
    uint8_t n = half ? N2 : N1;
    mus_frame++;
    clear((uint16_t *)acc, phones ? 0x0040u : 0x4040u, n);
    for (uint8_t at = 0; at < n;) {
        if (!tick_left) notes();
        uint8_t m = n - at;
        if (m > tick_left) m = tick_left;
        for (Voice *v = voices; v < voices + 8; v++) {
            if (!v->on) continue;
            if (v->vol) mix(v, acc + at, m);
            else {                      // silent: only on with it
                uint32_t p = (uint32_t)v->step * m + v->frac;
                v->frac = (uint16_t)p;
                v->pos += (uint16_t)(p >> 16) + (v->whole ? m : 0);
            }
            if (v->pos >= v->end) {
                if (v->loop) v->pos -= v->loop;
                else v->on = 0;
            }
        }
        at += m;
        tick_left -= m;
    }
    out8(acc, mus_pcm + (half ? N1 : 0), n >> 1);
    half ^= 1;
    BANK1(bank);
}

void mus_stop(void) {
    mus_on = 0;
    out_off();
}
void mus_go(void) {
    mus_new = 1;
    mus_on = 1;
}
void mus_start(uint8_t n) {
    mus_stop();
    song = ws_songs[n];
    for (uint8_t i = 0; i < 8; i++) voices[i].on = 0;
    mus_bank = song.bank;
    mus_p = 0;
    tick_left = 0;
    mus_frame = 0;
    mus_again = 1;
    mus_go();
}
