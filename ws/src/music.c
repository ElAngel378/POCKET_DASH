// The music: 8 channels of samples, mixed by the processor (ws/tools/music.py makes the songs). 12000 samples a second are 201 a
// frame, one a screen line. The sound's copying (sound DMA) plays a ring of samples over and over; each frame's interrupt
// asks where it is and mixes up to a fixed distance ahead of it. It is not always 201: every fast copy to the tiles holds
// the sound's copying up a little (a sample in ~17 frames). The notes make up for that, so the song stays with the level.
// With headphones the samples go to the Color's 16 bit output for them, which is 8 times as loud as channel 2; the speaker
// gets channel 2.
#include "play.h"

#define RING 512u
#define AHEAD 352u                      // mixed up to here from what plays now: a frame and the time mixing takes (90 lines)
#define N_MAX 224u

typedef struct {                        // (mix.S)
    uint16_t pos, frac, step, whole;
    uint8_t vol, on, bank, pad;
    uint16_t end, loop;
} Voice;
void mix(Voice *v, int16_t *dst, uint16_t n);
void clear(uint16_t *dst, uint16_t value, uint16_t n);
void out8(const int16_t *src, uint8_t *dst, uint16_t pairs);

volatile uint8_t mus_on, mus_out, sfx_on;
volatile uint16_t mus_frame;
volatile uint8_t mus_again;             // the song begins (for the hits)
uint8_t mus_pcm[RING] __attribute__((aligned(2)));
uint16_t mus_wp;                        // the ring's next sample to write
uint8_t mus_n;                          // samples mixed for the last frame
static int16_t acc[N_MAX];
static int16_t owed;                    // samples the song is behind the frames
static Voice voices[8], fx_v;           // fx_v: a recording
static WsSong song;
static uint8_t mus_bank, tick_left, phones;
static uint16_t mus_p;

// The samples are unsigned, their middle 0x80, on both outputs (Mesen turns the headphones' negative ones into the loudest
// positive ones). Without music the headphones stay at the middle: no click when it starts and stops.
static void out_off(void) {
    clear((uint16_t *)mus_pcm, 0x8080u, RING / 2);
    if (phones) return;
    outportb(WS_SDMA_CTRL_PORT, 0);
    outportb(0x90, 0x88);               // only channel 4, the noise: with channel 2 the speaker would overflow
}
static void out_on(void) {
    outportb(WS_SDMA_CTRL_PORT, 0);
    phones = inportb(0x91) & WS_SOUND_OUT_CTRL_HEADPHONE_DETECT;
    clear((uint16_t *)mus_pcm, 0x8080u, RING / 2);
    mus_wp = AHEAD - 201u + 1u;
    outportw(WS_SDMA_SOURCE_L_PORT, (uint16_t)mus_pcm); outportb(WS_SDMA_SOURCE_H_PORT, 0);
    outportw(WS_SDMA_LENGTH_L_PORT, RING); outportb(WS_SDMA_LENGTH_H_PORT, 0);
    if (phones) {
        outportb(0x90, 0x88);
        outportw(WS_HYPERV_CTRL_PORT, WS_HYPERV_CTRL_ENABLE | WS_HYPERV_CTRL_RESET | WS_HYPERV_CTRL_TARGET_MONO |
                 WS_HYPERV_CTRL_EXT_UNSIGNED | WS_HYPERV_CTRL_VOLUME_50 | WS_HYPERV_CTRL_RATE_24000);
    } else {
        outportw(WS_HYPERV_CTRL_PORT, 0);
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
    if (tick_left > 8u && tick_left < 248u) {
        if (owed > 0) { tick_left--; owed--; }
        else if (owed < 0) { tick_left++; owed++; }
    }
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
    if (!mus_on && !sfx_on) { mus_out = 0; out_off(); return; }
    if (!mus_out || (inportb(0x91) & WS_SOUND_OUT_CTRL_HEADPHONE_DETECT) != phones) { mus_out = 1; out_on(); }
    uint16_t left, k;
    do { left = inportw(WS_SDMA_LENGTH_L_PORT); } while (left != inportw(WS_SDMA_LENGTH_L_PORT));
    k = (RING - left + AHEAD - mus_wp) & (RING - 2u);
    uint8_t n = (k > N_MAX) ? N_MAX : k;
    mus_n = n;
    clear((uint16_t *)acc, 0x4040u, n);
    if (mus_on) {
    owed += 201 - (int16_t)n;
    mus_frame++;
    for (uint8_t at = 0; at < n;) {
        if (!tick_left) notes();
        uint8_t m = n - at;
        if (m > tick_left) m = tick_left;
        if (m > 200u) m = 200u;         // (mix.S does up to 202)
        for (Voice *v = voices; v < voices + 8; v++) {
            if (!v->on) continue;
            if (v->vol) {
                uint8_t vol = v->vol;
                if (sfx_on) v->vol = vol >> 1;
                mix(v, acc + at, m);
                v->vol = vol;
            }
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
    }
    if (sfx_on) {
        if (fx_v.on) {
            uint16_t left = fx_v.end - fx_v.pos;
            uint8_t m = (n > 200u) ? 200u : n;
            if (m > left) m = left;
            mix(&fx_v, acc, m);
            if (n > m && left > m) mix(&fx_v, acc + m, (left - m < n - m) ? left - m : n - m);
            if (fx_v.pos >= fx_v.end) fx_v.on = 0;
        } else sfx_on--;                // (what is mixed has yet to play)
    }
    k = RING - mus_wp;
    if (k > n) k = n;
    if (k) out8(acc, mus_pcm + mus_wp, k >> 1);
    if (n > k) out8(acc + k, mus_pcm, (n - (uint8_t)k) >> 1);
    mus_wp = (mus_wp + n) & (RING - 1u);
    BANK1(bank);
}

void mus_stop(void) {
    mus_on = 0;
    if (!sfx_on && mus_out) { mus_out = 0; out_off(); }
}
void mus_go(void) { mus_on = 1; }
void sfx_stop(void) {
    sfx_on = 0;
    if (!mus_on && mus_out) { mus_out = 0; out_off(); }
}
void sfx_play(uint8_t n, uint8_t vol) {
    const WsSample __far *s = ws_sfx + n;
    sfx_on = 0;
    __asm__ volatile ("" ::: "memory");
    fx_v.pos = s->start; fx_v.end = s->end; fx_v.bank = s->bank;
    fx_v.frac = 0; fx_v.step = 0; fx_v.whole = 1;
    fx_v.vol = vol; fx_v.on = 1;
    __asm__ volatile ("" ::: "memory");
    sfx_on = 3;
}
void mus_levels(uint8_t *out) {
    for (uint8_t i = 0; i < 4u; i++) {
        uint8_t v = 0;
        for (uint8_t k = i; k < 8u; k += 4u) if (mus_on && voices[k].on && voices[k].vol > v) v = voices[k].vol;
        out[i] = (v > 45u) ? 15u : v / 3u;
    }
}
// the Game Boy's crash: 5461 steps a second, a step quieter every 2 / 64 s
void noise_start(void) {
    outportw(0x86, 2048u - 562u);
    outportb(0x8E, 0x18);
}
void noise_step(uint8_t f) {
    uint8_t q = ((uint16_t)f * 137u) >> 8;
    outportb(0x8B, (q < 15u) ? (15u - q) * 0x11u : 0);
}
void mus_start(uint8_t n) {
    mus_stop();
    song = ws_songs[n];
    for (uint8_t i = 0; i < 8; i++) voices[i].on = 0;
    mus_bank = song.bank;
    mus_p = 0;
    tick_left = 0;
    owed = 0;
    mus_frame = 0;
    mus_again = 1;
    mus_go();
}
