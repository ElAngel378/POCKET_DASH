/* What is drawn over a level: percent, attempts, the crash, the level's end, the pause; and the sounds.
 * The movements and numbers are the Game Boy game's (src/percent_hud.c, src/death_effect.c, src/end_wall.c). */
#include "game.h"
#include "vram.h"

#pragma code-name("GAME")
#pragma rodata-name("GAME")
#include "fx_tables.h"

#define PSG(n) (*(volatile u8 *)(0x0800 + (n)))
#define PAL_TEXT 7              /* the sprite palettes: text and particles, LEVEL COMPLETE!, discs and stars */
#define PAL_COMPLETE 8
#define PAL_DISC 9

u8 fx_pal, fx_flip, pause_at, percent;
static u16 pct_acc, pct_px;
static u8 pct_n, pct_g[4];
static u8 att_n, att_g[5];
static u16 att_y;
static u8 i, k;

void __fastcall__ fx(u8 n)
{
    static u8 *o;
    static u16 w;
    if (satn >= 64) return;
    if ((u16)(sx + 16) >= 272 || (u16)(sy + 16) >= 240) return;
    o = (u8 *)satp;
    w = sy + 64;
    o[0] = w; o[1] = w >> 8;
    w = sx + 32;
    o[2] = w; o[3] = w >> 8;
    w = FX_PATTERN + ((u16)n << 1);
    o[4] = w; o[5] = w >> 8;
    o[6] = fx_pal;
    o[7] = fx_flip;
    satp += 8;
    ++satn;
}

void text_at(const char *s)
{
    for (; k = *s; ++s, sx += 8) {
        if (k == ' ') continue;
        fx(FX_FONT + (k >= 'A' ? k - 'A' + 13 : k == '%' ? 1 : k == '/' ? 2 : k - '0' + 3));
    }
}

/* ---------------------------------------------------------------- percent and attempts */

static u8 g_n, g_g[5];
static void digits(u16 v)
{
    static u16 d;
    static u8 c;
    g_n = 0;
    for (d = 10000; d; d /= 10) {
        for (c = 0; v >= d; ++c) v -= d;
        if (c || g_n || d == 1) g_g[g_n++] = c + 3;
    }
}

static void percent_text(void)
{
    digits(percent);
    for (i = 0; i < g_n; ++i) pct_g[i] = g_g[i];
    pct_g[i] = 1;
    pct_n = g_n + 1;
}

void fx_start(void)
{
    digits(attempts);
    att_n = g_n;
    for (i = 0; i < g_n; ++i) att_g[i] = g_g[i];
    att_y = cam_py;
    pct_acc = pct_px = 0;
    percent = 0;
    percent_text();
}

void hud(void)
{
    static u16 d;
    static u8 was;
    was = percent;
    while (pct_px != px) {                      /* percent = px * 100 / cam_px_max */
        d = px - pct_px;
        if (d > 256) d = 256;
        pct_px += d;
        pct_acc += d * 100u;
        while (pct_acc >= cam_px_max && percent < 100) { pct_acc -= cam_px_max; ++percent; }
        if (percent >= 100) pct_acc = 0;
    }
    if (percent != was) percent_text();
    fx_pal = 0x80 | PAL_TEXT;
    fx_flip = 0;
    sy = 6;
    sx = 128 - (pct_n << 2);
    for (i = 0; i < pct_n; ++i, sx += 8) fx(FX_FONT + pct_g[i]);
    if (cam < 240 && !mirror) {
        sx = 88 - (int)cam;
        sy = 72 + (int)(att_y - cam_py);
        for (i = 0; i < 4; ++i, sx += 16) fx(FX_ATTEMPT + i);
        for (i = 0; i < att_n; ++i, sx += 8) fx(FX_FONT + att_g[i]);
    }
}

/* ---------------------------------------------------------------- the crash */

static const s8 shake_x[6] = { 2, -2, 1, -1, 1, 0 };
static const s8 shake_y[6] = { 1, -1, -1, 1, 0, 0 };

static int fx_x, fx_y;
static const s8 *at;
static void burst(u8 frame)                     /* 12 particles from fx_x, fx_y */
{
    static u8 a, b;
    if (frame >= 36) return;
    if (frame >= 24) a = b = FX_TINY;
    else if (frame >= 13) { a = FX_SMALL_CYAN; b = FX_SMALL_GREEN; }
    else { a = FX_CYAN; b = FX_GREEN; }
    at = particle_at + frame * 24;
    for (i = 0; i < 12; ++i, at += 2) {
        sx = fx_x + at[0];
        sy = fx_y + at[1];
        fx(i & 1 ? b : a);
    }
}

void death_draw(u8 frame)
{
    static u8 t;
    if (frame < 6) { shake[0] = shake_x[frame]; shake[1] = shake_y[frame]; }
    else shake[0] = shake[1] = 0;
    fx_pal = 0x80;
    fx_flip = 0;
    fx_x = player_x + 8;                        /* (a dot is in the middle of 8 x 16) */
    fx_y = player_y;
    burst(frame);
    if (frame < 24) {
        t = frame >= 16 ? FX_CIRCLE3 : frame >= 8 ? FX_CIRCLE2 : FX_CIRCLE1;
        at = circle_at + frame * 24;
        for (i = 0; i < 12; ++i, at += 2) {
            sx = fx_x + at[0];
            sy = fx_y + at[1];
            fx(t);
        }
    }
}

/* ---------------------------------------------------------------- the level's end */

static int end_x0, end_y0;
static u8 disc_x[2], disc_y[2], disc_f[2], cur, next_at;

static u8 rnd(void)
{
    static u8 r;
    r = r * 5 + 17 + (u8)seed;
    return r;
}

void end_begin(void)
{
    end_x0 = player_x;
    end_y0 = player_y;
    disc_f[0] = disc_f[1] = 0xFF;
    disc_y[0] = 100;
    cur = 0;
    next_at = 0;
}

u8 pull(u8 f)
{
    static u8 t, t2, span;
    if (f > PULL_FRAMES) return 0;
    t = pull_t[f];
    t2 = pull_t2[f];
    span = mirror ? (u8)end_x0 + 16 : (u8)(272 - end_x0);
    span = ((u16)(u8)(t - t2) * (u8)end_y0 + (u16)t2 * span) >> 8;
    player_x = mirror ? end_x0 - span : end_x0 + span;
    player_y = ((u16)(256u - t) * (u8)end_y0 + (u16)t2 * (VIEW_H / 2 - 8)) >> 8;
    return mirror ? player_x > 0 : player_x < 240;
}

static void disc(u8 n)
{
    static u8 s, f;
    f = disc_f[n];
    if (f == 0xFF) return;
    fx_x = disc_x[n];
    fx_y = disc_y[n];
    s = f / 3;
    if (s < 8) {
        fx_pal = 0x80 | PAL_DISC;
        s += FX_DISC;
        fx_flip = 0;
        sx = fx_x - 16; sy = fx_y - 16; fx(s);
        fx_flip = 0x08; sx += 15; fx(s);
        fx_flip = 0x88; sy += 15; fx(s);
        fx_flip = 0x80; sx -= 15; fx(s);
        fx_flip = 0;
    }
    fx_pal = 0x80;
    fx_y -= 8;
    burst(f);
    if (++f >= 28) f = 0xFF;
    disc_f[n] = f;
}

void end_draw(u8 f)
{
    static u8 y;
    if (f < 6) { shake[0] = shake_x[f]; shake[1] = shake_y[f]; }
    else shake[0] = shake[1] = 0;
    fx_pal = 0x80 | PAL_COMPLETE;
    fx_flip = 0;
    sy = 48;
    for (i = 0; i < 16; ++i) {                  /* it comes in from the left */
        if (!(i & 7)) { sx = 64; if (i) sy += 16; }
        if ((f >> 1) > (i & 7)) fx(FX_COMPLETE + i);
        sx += 16;
    }
    if (disc_f[cur] == 0xFF || disc_f[cur] >= next_at) {
        y = disc_y[cur];
        cur ^= 1;
        if (y < 140) y += 36 + (rnd() & 15); else y -= 36 + (rnd() & 15);
        disc_y[cur] = y < 98 ? 98 : y;
        disc_x[cur] = 24 + (rnd() & 0x7F) + (rnd() & 0x3F);
        disc_f[cur] = 0;
        next_at = 18 + (rnd() & 3);
    }
    disc(cur);
    disc(cur ^ 1);
}

/* ---------------------------------------------------------------- pause */

static const char *const pause_text[3] = { "RESUME", "RETRY", "MENU" };
void pause_draw(void)
{
    static u8 p;
    fx_pal = 0x80 | PAL_TEXT;
    fx_flip = 0;
    sy = 64;
    sx = 104;
    text_at("PAUSED");
    for (p = 0; p < 3; ++p) {
        sy = 88 + (p << 4);
        sx = 112;
        text_at(pause_text[p]);
        if (p == pause_at) { sx = 96; fx(FX_STAR_BIG); }
    }
}

/* ---------------------------------------------------------------- sounds: channels 3 and 5, which no song uses */

static u8 sfx_n, sfx_t;
static const u16 done_notes[8] = { 214, 170, 143, 107, 143, 107, 85, 71 };

static void __fastcall__ tone(u16 period)
{
    PSG(2) = period;
    PSG(3) = period >> 8;
}

void __fastcall__ sfx(u8 n)
{
    sfx_n = n;
    sfx_t = 0;
    __asm__("php");
    __asm__("sei");
    PSG(0) = 3;
    PSG(4) = 0x40;
    PSG(4) = 0;
    for (k = 0; k < 32; ++k) PSG(6) = k < 16 ? 24 : 7;
    PSG(5) = 0xFF;
    PSG(0) = 5;
    PSG(4) = 0;
    PSG(5) = 0xFF;
    PSG(7) = 0;
    __asm__("plp");
}

/* once a frame */
void sfx_tick(void)
{
    static u8 v;
    if (!sfx_n) return;
    v = 0;
    __asm__("php");
    __asm__("sei");
    if (sfx_n == SFX_CRASH) {
        PSG(0) = 5;
        PSG(7) = 0x80 | 26;
        v = 31 - sfx_t;
        if (v & 0x80) v = 0;
    } else {
        PSG(0) = 3;
        switch (sfx_n) {
        case SFX_DONE:
            if (sfx_t < 40) { tone(done_notes[sfx_t >> 2 > 7 ? 7 : sfx_t >> 2]); v = sfx_t < 28 ? 26 : 26 - ((sfx_t - 28) << 1); }
            break;
        case SFX_MOVE:
            if (sfx_t < 5) { tone(160); v = 22 - (sfx_t << 2); }
            break;
        case SFX_OK:
            if (sfx_t < 10) { tone(sfx_t < 4 ? 143 : 95); v = 26 - (sfx_t << 1); }
            break;
        case SFX_COIN:
            if (sfx_t < 20) { tone(sfx_t < 4 ? 85 : 64); v = 28 - sfx_t; }
        }
    }
    PSG(4) = v ? 0x80 | v : 0;
    ++sfx_t;
    if (!v) sfx_n = SFX_NONE;
    __asm__("plp");
}
