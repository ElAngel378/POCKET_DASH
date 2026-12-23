/* What is drawn over a level: percent, attempts, the crash, the level's end, the pause.
 * The movements and numbers are the Game Boy game's (src/percent_hud.c, src/death_effect.c, src/end_wall.c). */
#include "game.h"
#include "vram.h"

#pragma code-name("GAME")
#pragma rodata-name("GAME")
#include "fx_tables.h"

#define PAL_TEXT 7              /* the sprite palettes: text and particles, LEVEL COMPLETE!, discs and stars */
#define PAL_COMPLETE 8
#define PAL_DISC 9
#define PAL_DIM 10

u8 fx_pal, fx_flip, pause_at, percent;
static u16 pct_acc, pct_px;
static u8 pct_n, pct_g[4];
static u8 att_n, att_g[5];
static u16 att_y, att_x;
#pragma bss-name(push, "ZEROPAGE")
static u8 i, k;
static int fx_x, fx_y;
#pragma bss-name(pop)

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
    att_x = px > 80 ? px - 80 : 0;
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
    if (!settings[6]) for (i = 0; i < pct_n; ++i, sx += 8) fx(FX_FONT + pct_g[i]);
    if (cam - att_x < 240 && !mirror) {
        sx = 88 - (int)(cam - att_x);
        sy = 72 + (int)(att_y - cam_py);
        for (i = 0; i < 4; ++i, sx += 16) fx(FX_ATTEMPT + i);
        for (i = 0; i < att_n; ++i, sx += 8) fx(FX_FONT + att_g[i]);
    }
}

/* ---------------------------------------------------------------- the beat (src/sp_draw.c rod_pulse_update) */

extern const u8 beat_bank[];
extern const u16 beat_from[], beat_loop[];
static u8 rod, rod_fake, big;

void beat_start(void)
{
    rod = rod_fake = big = 0;
    beat_in = 0;
    if (lv_song == 0xFF) return;
    beat_in = beat_bank[lv_song];
    beat_at = beat_from[lv_song];
    beat_read();
}

void beat_tick(void)
{
    static u8 hit;
    hit = 0;
    if (beat_in) {
        while (!beat_d) {
            if (beat_c == 254) { beat_in = 0; break; }
            if (beat_c == 255) beat_at = beat_loop[lv_song];
            else {
                if (beat_c == 3 ? !hit : beat_c > hit || hit == 3) hit = beat_c;
                beat_at += 2;
            }
            beat_read();
        }
        --beat_d;
    }
    if (big) --big;
    if (hit == 3) {
        rod_fake = 64;
        if (rod < 10) rod = 10;
        if (big < 6) big = 6;
    } else if (hit) {
        rod_fake = 0;
        if (hit == 2) rod = big = 12;
        else if (rod < 10) rod = 10;
    } else if (rod > (rod_fake ? 5 : 0)) --rod;
    if (rod_fake) --rod_fake;
    pulse = rod > 8 ? 0 : rod > 4 ? 1 : 2;
}

/* ---------------------------------------------------------------- the crash */

static const s8 shake_x[6] = { 2, -2, 1, -1, 1, 0 };
static const s8 shake_y[6] = { 1, -1, -1, 1, 0, 0 };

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
        if (!(i & 7)) { sx = i ? 64 : 88; if (i) sy += 16; }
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

/* ---------------------------------------------------------------- practice, pause */

void checkpoint_draw(void)
{
    fx_pal = 0x80 | PAL_COMPLETE;
    fx_flip = 0;
    fx(FX_DIAMOND);
}

static const char *const pause_text[7] = { "RESUME", "RETRY", "PRACTICE MODE", "MENU", "AUTO POINTS ON", "AUTO POINTS OFF", "NORMAL MODE" };
static const u8 pause_x[7] = { 104, 108, 76, 112, 72, 68, 84 };
void pause_draw(void)
{
    static u8 p, n;
    fx_pal = 0x80 | PAL_TEXT;
    fx_flip = 0;
    sy = 64;
    sx = 104;
    text_at("PAUSED");
    for (p = 0; p < 4 + practice; ++p) {
        n = p == 4 ? 4 + settings[3] : p == 2 && practice ? 6 : p;
        sy = 88 + (p << 4);
        sx = pause_x[n];
        fx_pal = 0x80 | (p == pause_at ? PAL_TEXT : PAL_DIM);
        text_at(pause_text[n]);
    }
}
