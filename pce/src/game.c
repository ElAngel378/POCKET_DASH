/* The game: the player's physics, the objects that act on it and the camera, frame by frame.
 *
 * All of it is the Game Boy game's (src/player.c, src/sp_draw.c, src/gameplay.c), with its numbers: 8.8
 * fixed point, 714/256 pixels a frame, levels as maps of 64 rows with their last row at the bottom.
 * Only the screen is larger: 256 x 224 instead of 160 x 144.
 */
#include "game.h"
#include "vram.h"

#pragma code-name("GAME")
#pragma rodata-name("GAME")


#define GRAVITY 108
#define JUMP_FORCE (-1436)
#define MAX_FALL 1549
#define MAX_FALL_7 1807
#define BLUE_PAD_FORCE 936
#define BLUE_ORB_FORCE 420
#define BALL_GRAVITY 72
#define BALL_SWITCH 516
#define UFO_GRAVITY 50
#define UFO_MAX_FALL 807
#define UFO_JUMP (-823)
#define SHIP_MAX_UP 880         /* the way it is pulled to; the game's names are the wrong way round */
#define SHIP_MAX_DOWN 1100
#define MINI_GRAVITY 112
#define MINI_JUMP_FORCE (-1242)
#define MINI_BALL_GRAVITY 88
#define MINI_BALL_SWITCH 290
#define MINI_BALL_MAX_FALL 1291
#define MINI_UFO_MAX_FALL 855
#define MINI_UFO_JUMP (-726)

#define SCROLL_SPEED 714
#define SCREEN_X 80             /* the player's place on the screen */
#define MAP_Y0 768u             /* world y of the lowest collision window */
#define GROUND_Y 1024u
#define CAM_MAX (GROUND_Y + 48u - VIEW_H)
#define ZONE_TOP 64             /* the cube moves freely between these rows of the screen */
#define ZONE_BOTTOM 144
#define CAM_STEP 8
#define END_FRAMES 200

/* collision types (include/collision.h) */
#define COL_DEATH_RIGHT 1
#define COL_DEATH_LEFT 2
#define COL_DEATH_TOP 3
#define COL_DEATH_BOTTOM 4
#define COL_TOP 5
#define COL_BOTTOM 6
#define COL_ALL 7
#define COL_DEATH 8
#define COL_FLOOR_CEIL 9
#define COL_DEATH_TOP_HALF 0x10
#define COL_DEATH_BOTTOM_HALF 0x11
#define COL_BREAKABLE 0x16
#define COL_DEATH_PIT 0x17
#define COL_QUAD 0x20
#define COL_QUADS 26
#define KIND_SAW 0x40           /* + a pair's number (vram.h SAW_COL, SAW_PART) */
#define SOLID(c) ((c) == COL_ALL || (u8)((c) - COL_TOP) < 2 || (c) == COL_FLOOR_CEIL)

typedef union { u16 w; struct { u8 l, h; } b; } fix;
typedef union { int w; struct { u8 l; s8 h; } b; } sfix;

#pragma bss-name(push, "ZEROPAGE")
fix wy;                         /* the player: y in the collision window, 8.8 */
sfix vel;
u16 px;                         /* x in the level */
u8 mode, mini, flipped, on_ground;
static u8 qx, qk;
static int qy;
#pragma bss-name(pop)
#pragma zpsym("wy")
#pragma zpsym("vel")
#pragma zpsym("px")
#pragma zpsym("mode")
#pragma zpsym("mini")
#pragma zpsym("flipped")
#pragma zpsym("on_ground")

u16 y_base;                     /* world y of the collision window */
u8 dead, joy, last_joy, ball_switched, orb_buffered, orbed;
u8 step, step_t;                /* the turn of the picture: 24 a turn, and 21sts of one */
u16 cam_py;                     /* the picture's top in the world */
u8 mode_shown;
u16 cam_px_max;
int player_x, player_y;
u8 practice, paused;
static u8 level_song;
static u16 top_px, portal_y, acc_w;
static u8 cached_ok, end_t, mirrored, complete;
static int end_px, end_py;
static u16 cached_col;
static u8 draw_dy, draw_was_flipped, cube_mirror;
static u8 angle, angle_shown, turn_step;
static u8 ship_tilt, ufo_tilt;
static u16 near_ptr;
static u8 near_idx, anim_t4, anim_t6;
u8 coins;
u16 attempts;

static const u8 quads[COL_QUADS] = {
    0x05, 0x0A, 0x01, 0x02, 0x04, 0x08, 0x09, 0x06, 0x07, 0x0B, 0x0D, 0x0E,
    0x14, 0x28, 0x1C, 0x2C, 0x3C, 0x3C, 0xC3, 0xC3,
    0x40, 0x80, 0x10, 0x20, 0xC0, 0x30
};
/* where spike blocks and half spikes kill: 0 upper half, 1 lower half, 2 y > 10; x from .. to (0x80: of x & 7) */
static const u8 quad_zone[COL_QUADS - 12][3] = {
    { 0, 2, 5 }, { 0, 10, 12 }, { 0, 2, 5 }, { 0, 10, 12 }, { 0, 0x82, 5 }, { 0, 7, 10 }, { 2, 5, 7 }, { 2, 5, 7 },
    { 1, 2, 5 }, { 1, 10, 12 }, { 0, 2, 5 }, { 0, 10, 12 }, { 1, 0x82, 5 }, { 0, 0x82, 5 }
};
static const u8 saw_col[] = SAW_COL;           /* of KIND_SAW + n: collision type, part of a saw */
static const u8 saw_part[] = SAW_PART;
static const s8 saw_core[16][3] = SAW_CORE;     /* centre x, y, radius */
static const u8 sq[16] = { 0, 1, 4, 9, 16, 25, 36, 49, 64, 81, 100, 121, 144, 169, 196, 225 };

#define BRICKS 16
static u8 broken_n, broken_y[BRICKS];
static u16 broken_x[BRICKS];
/* the brick at qx, qy: only the wall in front breaks */
static void brick_break(void)
{
    win[(u8)((u8)(((u8)px & 15) + qx) & 0x10) | (u8)((u8)qy >> 4)] = 0;
    brick_x = (px + qx) >> 4;
    brick_y = (u8)((y_base + qy) >> 4) - (64 - lv_h);
    brick = 1;
    if (broken_n < BRICKS) {
        broken_x[broken_n] = brick_x;
        broken_y[broken_n++] = brick_y;
    }
}

/* the kind of cell at the player's x + qx, y qy (both in the window) */
static void cell(void)
{
    qk = win[(u8)((u8)(((u8)px & 15) + qx) & 0x10) | (u8)((u8)qy >> 4)];
}

/* collision type at the player's x + off, y qy */
static u8 __fastcall__ col_at(u8 off)
{
    static u8 c, m, q;
    if ((u16)qy & 0xFF00) return qy < 0 ? 0 : COL_ALL;
    qx = off;
    cell();
    c = qk;
    if (c < COL_TOP || c == COL_ALL) return c;
    if (c >= KIND_SAW) {
        c = saw_col[(u8)(c - KIND_SAW)];
        if (c < COL_TOP || c == COL_ALL) return c;
    }
    q = (u8)qy & 8;
    if (c == COL_TOP) return q ? 0 : c;
    if (c == COL_BOTTOM) return q ? c : 0;
    if (c == COL_DEATH_TOP_HALF || c == COL_DEATH_PIT) return q ? COL_DEATH : 0;
    if (c == COL_DEATH_BOTTOM_HALF) return q ? 0 : COL_DEATH;
    if (c == COL_BREAKABLE) return COL_ALL;
    if ((u8)(c - COL_QUAD) < COL_QUADS) {
        m = quads[(u8)(c - COL_QUAD)];
        q = q ? 4 : 1;
        if ((u8)(((u8)px & 15) + off) & 8) q <<= 1;
        if (m & q) return COL_ALL;
        return (m & (u8)(q << 4)) ? COL_DEATH : 0;
    }
    return c;
}

/* does a spike kill at the player's x + off, y qy? */
static u8 __fastcall__ spike(u8 off)
{
    static u8 c, x, y;
    static const u8 *z;
    if ((u16)qy & 0xFF00) return 0;
    qx = off;
    cell();
    c = qk;
    if (!c || c == COL_ALL) return 0;
    if (c >= KIND_SAW) c = saw_col[(u8)(c - KIND_SAW)];
    x = (u8)((u8)px + off) & 15;
    y = (u8)qy & 15;
    switch (c) {
    case COL_DEATH_PIT:
        return y > 10;
    case COL_DEATH:
        return (u8)(x - 4) <= 4 && (u8)(y - 4) <= 7;
    case COL_DEATH_TOP:
    case COL_DEATH_BOTTOM_HALF:
        return (u8)(x - 5) <= 2 && y < 6;
    case COL_DEATH_BOTTOM:
    case COL_DEATH_TOP_HALF:
        return (u8)(x - 5) <= 2 && y > 10;
    case COL_DEATH_LEFT:
        return x < 6 && (u8)(y - 6) <= 2;
    case COL_DEATH_RIGHT:
        return x >= 10 && (u8)(y - 6) <= 2;
    }
    c -= COL_QUAD + 12;
    if (c >= COL_QUADS - 12) return 0;
    z = quad_zone[c];
    if (!z[0]) {
        if (y >= 8) return 0;
    } else if (z[0] == 1) {
        if (y < 8) return 0;
    } else if (y <= 10) return 0;
    c = z[1];
    if (c & 0x80) { x &= 7; c &= 0x7F; }
    return (u8)(x - c) <= (u8)(z[2] - c);
}

/* A corner of the player's box in a saw part: does the box reach the saw's core? */
static u8 __fastcall__ saw(u8 corner)
{
    static s8 l, t, r, b;
    static u8 dx, dy, w, rad;
    static const s8 *c;
    if ((u16)qy & 0xFF00) return 0;
    w = mini ? 7 : 15;
    qx = (corner & 1) ? w : 0;
    cell();
    if (qk < KIND_SAW) return 0;
    c = saw_core[saw_part[(u8)(qk - KIND_SAW)]];
    rad = c[2];
    l = (u8)((u8)px + qx) & 15;
    t = (u8)qy & 15;
    if (corner & 1) l -= w;
    if (corner & 2) t -= w;
    r = l + w;
    b = t + w;
    dx = c[0] < l ? l - c[0] : c[0] > r ? c[0] - r : 0;
    dy = c[1] < t ? t - c[1] : c[1] > b ? c[1] - b : 0;
    if (dx >= rad || dy >= rad) return 0;
    return (u16)(sq[dx] + sq[dy]) < sq[rad];
}

/* the cube turns 7 degrees a frame in the air and lands on its nearest side; the picture follows */
static void __fastcall__ cube_turn(u8 landed)
{
    static u8 s, a, d;
    s = step << 1;
    if (step_t >= 11) ++s;
    if (s != turn_step) angle = angle_shown = turn_step == 0xFF ? 0 : (u8)(((u16)s << 4) / 3);
    if (landed) {
        angle = (u8)(angle + 0x1F) & 0xC0;
        if (on_ground && angle == angle_shown && s == turn_step) return;
    }
    if (!on_ground) angle += 5;
    a = angle_shown;
    d = angle - a + 11;
    if (d > 22) {
        if ((u8)(d - 11) & 0x80) a -= 11;
        else a += 11;
    } else {
        a = angle;
        if (on_ground) {
            if (d > 17) a -= 5;
            else if (d < 5) a += 5;
        }
    }
    angle_shown = a;
    s = a & 15;
    s = (u8)(s + s + s + 8) >> 4;
    a >>= 4;
    s += (u8)(a + a + a);
    if (s >= 48) s = 0;
    turn_step = s;
    step = s >> 1;
    step_t = (s & 1) ? 11 : 0;
}

static void draw_dy_step(void)
{
    static u8 want;
    want = !flipped ? 0 : (mode == SHIP || mode == UFO) ? (mini ? 2 : 5) : 2 - mini;
    if (flipped != draw_was_flipped && mode == SHIP && !mini) {
        if (flipped) ++draw_dy;
        else if (draw_dy) --draw_dy;
    }
    if (draw_dy < want) ++draw_dy;
    else if (draw_dy > want) --draw_dy;
    draw_was_flipped = flipped;
}

/* one of the box's three points at y qy in something solid: its type, qo = the point */
static u8 qo, box_r;
static u8 solid_row(void)
{
    static u8 c;
    qo = 0;
    c = col_at(0);
    if (SOLID(c)) return c;
    qo = box_r >> 1;
    c = col_at(qo);
    if (SOLID(c)) return c;
    qo = box_r;
    c = col_at(qo);
    return SOLID(c) ? c : 0;
}

static const u8 spikes[6][2] = { { 3, 3 }, { 12, 3 }, { 3, 14 }, { 12, 14 }, { 6, 8 }, { 15, 8 } };
static const u8 spikes_mini[5][2] = { { 3, 4 }, { 5, 4 }, { 3, 9 }, { 5, 9 }, { 3, 7 } };

/* with noclip (tests) a hit only counts: the frame goes on, as in the Game Boy's test build */
#define DIE() do { dead = 1; if (!noclip) return; } while (0)
u8 noclip;
u16 hits;

static void player_update(void)
{
    static u8 was_ground, jump, top, bot, c, y0, front, i;
    static int g, max;
    static u16 before;
    static const u8 *q;

    draw_dy_step();
    was_ground = on_ground;
    jump = joy & (PAD_I | PAD_UP);

    if (mode == SHIP) {
        c = flipped ? vel.w < 0 : vel.w > 0;            /* falling, towards where it rests */
        if (jump) g = mini ? (c ? -62 : -49) : (c ? -52 : -42);
        else g = mini ? (c ? 39 : 59) : (c ? 34 : 50);
        if (flipped) g = -g;
        vel.w += g;
    } else {
        max = (lv_flags & 1) ? MAX_FALL_7 : MAX_FALL;
        if (mode == BALL) {
            if (mini) { g = MINI_BALL_GRAVITY; max = MINI_BALL_MAX_FALL; }
            else { g = BALL_GRAVITY; max = MAX_FALL; }
        } else if (mode == UFO) {
            g = UFO_GRAVITY;
            max = mini ? MINI_UFO_MAX_FALL : UFO_MAX_FALL;
        } else g = mini ? MINI_GRAVITY : GRAVITY;
        if (flipped) {
            if (vel.w < -max) vel.w += g;
            else vel.w -= g;
        } else {
            if (vel.w > max) vel.w -= g;
            else vel.w += g;
        }
    }

    before = wy.w;
    wy.w += vel.w;
    if (mode == SHIP) {
        if (flipped) {
            if (vel.w < -SHIP_MAX_UP) vel.w = -SHIP_MAX_UP;
            if (vel.w > SHIP_MAX_DOWN) vel.w = SHIP_MAX_DOWN;
        } else {
            if (vel.w > SHIP_MAX_UP) vel.w = SHIP_MAX_UP;
            if (vel.w < -SHIP_MAX_DOWN) vel.w = -SHIP_MAX_DOWN;
        }
    }
    if (vel.w < 0 && wy.w > before) { wy.w = 0; vel.w = 0; DIE(); }
    if (vel.w > 0 && wy.w < before) { wy.w = 0xFF00; vel.w = 0; DIE(); }

    y0 = wy.b.h;
    if (mini) { box_r = 8; bot = 11; top = 5; }
    else { box_r = 15; bot = 16; top = 2; }
    on_ground = 0;

    if (vel.w >= 0) {                                   /* floor */
        qy = y0 + bot;
        c = solid_row();
        if (c) {
            i = (u8)qy & 0xF0;
            if (c == COL_BOTTOM) i += 8;
            else if (c == COL_ALL && ((u8)qy & 8)) {
                qy -= 8;
                c = col_at(qo);
                if (!SOLID(c)) i += 8;
            }
            if (!flipped || mode == SHIP || mode == UFO) {
                wy.b.h = i - bot;
                wy.b.l = 0;
                vel.w = 0;
                if (!flipped) { on_ground = 1; orb_buffered = 0; }
            }
        }
    }
    if (vel.w < 0) {                                    /* ceiling */
        qy = y0 + top;
        c = solid_row();
        if (c) {
            i = ((u8)qy & 0xF0) + 16;
            if (c == COL_TOP) i -= 8;
            else if (c == COL_ALL && !((u8)qy & 8)) {
                qy += 8;
                c = col_at(qo);
                if (!SOLID(c)) i -= 8;
            }
            if (flipped || mode == SHIP || mode == UFO) {
                wy.b.h = i - top - ((mode == SHIP || mode == UFO) ? 1 : 0);
                wy.b.l = 0;
                vel.w = 0;
                if (flipped) { on_ground = 1; orb_buffered = 0; }
            }
        }
    }

    y0 = wy.b.h;                                        /* a wall in front */
    front = mini ? (mode == CUBE ? (flipped ? 10 : 5) : 7) : 8;
    qy = y0 + front;
    c = col_at(box_r);
    if (SOLID(c)) {
        qx = box_r;
        if (!((u16)qy & 0xFF00) && (cell(), qk == COL_BREAKABLE)) brick_break();
        else { DIE(); }
    }
    if (spike(box_r)) { DIE(); }
    q = mini ? spikes_mini[0] : spikes[0];
    for (i = 5; i; --i) {
        qy = y0 + q[1];
        if (spike(q[0])) { DIE(); }
        q += 2;
    }
    if (lv_flags & FLAG_SAWS) {
        qy = y0 + (mini ? 3 : 0);
        c = saw(0) | saw(1);
        qy += mini ? 7 : 15;
        if (c | saw(2) | saw(3)) { DIE(); }
    }

    if (on_ground && jump) {
        if (mode == CUBE) {
            g = mini ? MINI_JUMP_FORCE : JUMP_FORCE;
            vel.w = flipped ? -g : g;
            on_ground = 0;
            was_ground = 2;
        } else if (mode == BALL && !ball_switched) {
            flipped ^= 1;
            g = mini ? MINI_BALL_SWITCH : BALL_SWITCH;
            vel.w = flipped ? -g : g;
            on_ground = 0;
            ball_switched = 1;
        }
    }
    if (!jump) ball_switched = 0;
    if (mode == UFO && jump && !(last_joy & (PAD_I | PAD_UP)) && !orbed) {
        g = mini ? MINI_UFO_JUMP : UFO_JUMP;
        vel.w = flipped ? -g : g;
        on_ground = 0;
    }
    orbed = 0;

    if (mode == CUBE) cube_turn(on_ground | (was_ground & 2));
    else {
        turn_step = 0xFF;
        step_t += 10;
        if (step_t >= 21) {
            step_t -= 21;
            if (++step >= 24) step = 0;
        }
    }
    if (wy.b.h >= 248) {
        wy.b.h = 247;
        wy.b.l = 0;
        if (vel.w > 0) vel.w = 0;
        if (!flipped) on_ground = 1;
        DIE();
    }
    last_joy = joy;
}

/* the bricks broken in this try read as empty */
static void bricks_out(void)
{
    static u8 i, r;
    static u16 c;
    for (i = 0; i < broken_n; ++i) {
        c = broken_x[i] - cx;                           /* (16 bits: 256 columns further on is another cell) */
        r = broken_y[i] - cy;
        if (c < 2 && r < 16) win[(u8)((u8)c << 4) | r] = 0;
    }
}

/* ---------------------------------------------------------------- objects */

/* the speed / 2 towards 0 (cc65's own / 2 of a negative number rounds down) */
static void halve(void)
{
    if (vel.w < 0) ++vel.w;
    vel.w >>= 1;
}

/* [mini][yellow orb, yellow pad, pink orb, pink pad, red pad][mode] */
static const int force[2][5][4] = {
    { { -1436, -1113, -1049, -952 }, { -2001, -968, -1275, -823 }, { -984, -516, -823, -549 },
      { -1307, -629, -871, -597 }, { -2566, -1581, -1597, -1033 } },
    { { -1242, -1194, -1113, -984 }, { -1678, -1081, -1242, -936 }, { -855, -484, -855, -436 },
      { -1017, -484, -920, -339 }, { -2114, -1743, -1468, -1372 } }
};

/* a collected coin flies up */
extern const u8 obj_pic[];
static u8 coin_t;
static u16 coin_x, coin_y;
static int coin_v;
static void coin_draw(void)
{
    coin_y -= coin_v >> 8;
    coin_v -= 0x40;
    --coin_t;
    sx = (int)(coin_x - px) + plx;
    if (mirror) sx = 240 - sx;
    sy = (int)(coin_y - cam_py);
    flip = 0;
    if (sx > -16 && sx < 256) put_picture(obj_pic[7] + anim6);
}

static u8 box_x, box_w, box_y, box_h;                   /* y + 3: some boxes begin above their object */
static u16 ox, oy, t_px, t_front, t_py, t_bottom;
static u8 touches(void)
{
    static u16 l, t;
    l = ox + box_x;
    if (l > t_front || t_px > l + box_w) return 0;
    t = oy + box_y - 3;
    return t <= t_bottom && t_py <= t + box_h;
}
#define BOX(x, w, y, h) (box_x = (x), box_w = (w), box_y = (y) + 3, box_h = (h))

static void __fastcall__ launch(u8 kind)
{
    static int f;
    f = force[mini][kind][mode];
    vel.w = flipped ? -f : f;
    on_ground = 0;
}

static void __fastcall__ gravity_to(u8 up)
{
    if (flipped != up) {
        flipped = up;
        halve();
    }
}

static void __fastcall__ touch(u8 id)
{
    static u8 *act;
    act = &activated[near_idx & 127];
    if (*act) return;
    switch (id) {
    case 24: case 25:                                   /* mini, growth */
        BOX(8, 16, -3, 52);
        if (touches()) { mini = id == 24; *act = 1; }
        break;
    case 0: case 1: case 2: case 3:                     /* cube, ship, ball, UFO */
        BOX(0, 16, -3, 52);
        if (touches()) {
            if (id && id != mode) halve();
            mode = id;
            portal_y = oy;
            *act = 1;
        }
        break;
    case 8: case 9:
        BOX(1, 14, 4, 40);
        if (touches()) { gravity_to(id == 9); *act = 1; }
        break;
    case 16: case 17: case 18: case 19:
        BOX(4, 40, 1, 14);
        if (touches()) { gravity_to(id >= 18); *act = 1; }
        break;
    case 7: case 26: case 27:
        BOX(0, 15, 0, 15);
        /* (the coin's box is the player's own, a pixel less each way) */
        if (ox < t_front && px <= ox + 15 && t_py - (mini ? 0 : 1) <= oy + 15 && t_bottom >= oy + 1) {
            coins |= id == 7 ? 1 : id == 26 ? 2 : 4;
            *act = 1;
            coin_t = 40;
            coin_x = ox;
            coin_y = oy;
            coin_v = 0x200;
        }
        break;
    case 10: case 13: case 20: case 37:                 /* pads on the floor: yellow, blue, red, pink */
        BOX(0, 15, 13, 3);
        goto pads;
    case 12: case 14: case 21: case 4:
        BOX(0, 15, 0, 3);
pads:
        if (!touches()) break;
        if (id == 13) {
            if (!flipped) { flipped = 1; vel.w = -BLUE_PAD_FORCE; on_ground = 0; }
        } else if (id == 14) {
            if (flipped) { flipped = 0; vel.w = BLUE_PAD_FORCE; on_ground = 0; }
        } else launch((id == 37 || id == 4) ? 3 : id >= 20 ? 4 : 1);
        break;
    case 11: case 5: case 6:                            /* orbs: yellow, blue, pink */
        if (!(joy & (PAD_I | PAD_UP))) break;
        BOX(0, 16, -1, 18);
        if (!touches()) break;
        if (mode == BALL) ball_switched = 1;
        if ((last_joy & (PAD_I | PAD_UP)) && !orb_buffered) break;
        *act = 1;
        orb_buffered = 0;
        orbed = 1;
        if (id == 5) {
            flipped ^= 1;
            vel.w = mode == BALL ? BLUE_ORB_FORCE : BLUE_PAD_FORCE;
            if (flipped) vel.w = -vel.w;
            on_ground = 0;
        } else launch(id == 6 ? 2 : 0);
        break;
    case 126: case 121:
        BOX(0, 15, -1, 46);
        if (touches()) { mirrored = id == 126; *act = 1; }
        break;
    }
}

/* the objects near the player, in the level's order */
static void objects(void)
{
    static u16 p, y;
    static u8 i, id;
    y = y_base + wy.b.h;
    t_px = px + 1;
    if (mini) {
        t_front = px + 9;
        t_py = y + 4;
        t_bottom = t_py + 7;
    } else {
        t_front = px + 16;
        t_py = y + 1;
        t_bottom = t_py + 15;
    }
    /* what is left behind is never looked at again */
    while ((ox = *(u16 *)near_ptr) != 0xFFFF && ox + 48 < px) { near_ptr += 5; ++near_idx; }
    p = near_ptr;
    i = near_idx;
    while ((ox = *(u16 *)p) <= t_front && ox != 0xFFFF) {
        id = ((u8 *)p)[4];
        if (id < 38 || id >= 121) {
            oy = ((u16 *)p)[1];
            touch(id);
        }
        p += 5;
        ++near_idx;
    }
    near_idx = i;
}

/* ---------------------------------------------------------------- camera */

static void camera(void)
{
    static u16 w, t, d;
    static int c;
    w = y_base + wy.b.h;
    if (mode == CUBE) {
        c = (int)w - (int)cam_py;
        if (c < ZONE_TOP) c = w - ZONE_TOP;
        else if (c > ZONE_BOTTOM) c = w - ZONE_BOTTOM;
        else return;
        if (c < (int)top_px) c = top_px;
        t = c;
        if (t > CAM_MAX) t = CAM_MAX;
        if (t == cam_py) return;
        d = t < cam_py ? cam_py - t : t - cam_py;
        d = d >= 16 ? CAM_STEP : d >> 1;
    } else {
        if (mode == BALL) t = portal_y - (VIEW_H / 2 - 24);
        else {
            t = (portal_y - 40) & 0xFFF0;               /* the corridor: 10 blocks around the portal */
            if (t > GROUND_Y - 160) t = GROUND_Y - 160;
            t -= (VIEW_H - 160) / 2;
        }
        if ((int)t < 0) t = 0;
        if (t > w) t = w;
        if (t + (VIEW_H - 16) < w) t = w - (VIEW_H - 16);
        if (t < top_px) t = top_px;
        if (t > CAM_MAX) t = CAM_MAX;
        if (t == cam_py) return;
        d = (t < cam_py ? cam_py - t : t - cam_py) >> 2;
        if (d > CAM_STEP) d = CAM_STEP;
    }
    if (!d) d = 1;
    if (t < cam_py) cam_py -= d;
    else cam_py += d;
    if (cam_py > w) cam_py = w;
    if (cam_py + (VIEW_H - 16) < w) cam_py = w - (VIEW_H - 16);
    if (cam_py < top_px) cam_py = top_px;
    if (cam_py > CAM_MAX) cam_py = CAM_MAX;
}

/* ---------------------------------------------------------------- the player's picture */

static const u16 ship_vy[15] = { 19, 56, 94, 132, 171, 211, 253, 296, 341, 388, 438, 491, 548, 610, 678 };
static const u8 mini_ship[31] = { 0, 0, 0, 0, 0, 0, 0, 0, 1, 1, 1, 1, 1, 2, 2, 2, 2, 2, 3, 3, 3, 3, 3, 4, 4, 4, 4, 4, 4, 4, 4 };

static void tilts(void)
{
    static int v;
    static u16 a;
    static u8 k, t;
    v = flipped ? -vel.w : vel.w;
    a = v < 0 ? -v : v;
    if (mode == SHIP) {
        for (k = 0; k < 15 && a >= ship_vy[k]; ++k) ;
        t = v > 0 ? 15 - k : 15 + k;
        if (ship_tilt + 2 <= t) ship_tilt += 2;
        else if (ship_tilt < t) ++ship_tilt;
        else if (ship_tilt >= t + 2) ship_tilt -= 2;
        else if (ship_tilt > t) --ship_tilt;
    } else {
        k = a >= 750 ? 2 : a >= 300;
        t = v > 0 ? 2 + k : 2 - k;
        if (ufo_tilt < t) ++ufo_tilt;
        else if (ufo_tilt > t) --ufo_tilt;
    }
}

static void draw_player(void)
{
    static u8 s, n, f, rev, tilted, *o;
    static int x, y;
    static u16 w;
    rev = flipped | (mirror ? 2 : 0);
    s = step << 1;
    if (step_t >= 11) ++s;
    if (rev != cube_mirror) {
        /* it turns the other way from here on: the picture stays as it is */
        n = cube_mirror == 1 || cube_mirror == 2;
        f = rev == 1 || rev == 2;
        if (n != f && s) s = 48 - s;
        step = s >> 1;
        if ((rev ^ cube_mirror) & 1) ship_tilt = 30 - ship_tilt;
        cube_mirror = rev;
    }
    x = plx;
    y = (int)(y_base + wy.b.h + draw_dy) - (int)cam_py;
    f = 0;
    tilted = mode == SHIP || mode == UFO;
    if (tilted) {
        tilts();
        if (rev & 1) f = 0x80;
        if (mirror) f ^= 0x08;
    } else if ((rev == 1 || rev == 2) && s) s = 48 - s;
    if (mini) {
        y += 3;
        switch (mode) {
        case CUBE:
            s >>= 1;
            if (s >= 12) { s -= 12; f = 0x88; }
            n = P_MINI_CUBE + s;
            break;
        case SHIP:
            n = P_MINI + mini_ship[ship_tilt];
            break;
        case BALL:
            s /= 3;
            if (s >= 8) { s -= 8; f = 0x88; }
            n = P_MINI + 5 + s;
            break;
        default:
            n = P_MINI + 13 + (ufo_tilt > 2 ? ufo_tilt - 2 : 2 - ufo_tilt);
            if (ufo_tilt > 2) f ^= 0x08;
        }
        /* the picture is in the pattern's upper left quarter */
        if (f & 0x80) y -= 8;
        if (f & 0x08) x -= 8;
        if (mirror) x += 8;
    } else {
        switch (mode) {
        case CUBE:
            if (s >= 24) { s -= 24; if (icon_flips) f = 0x88; }
            n = P_CUBE + s;
            --x;
            break;
        case SHIP:
            n = P_SHIP + ship_tilt;
            --x;
            y += (rev & 1) ? -3 : 1;
            break;
        case BALL:
            if (s >= 24) { s -= 24; f = 0x88; }
            n = P_BALL + s;
            break;
        default:
            n = P_UFO + ufo_tilt;
            --x;
            y += (rev & 1) ? -1 : -1;
        }
    }
    if (mirror) x = 240 - x;
    if (complete) { x += player_x - end_px; y += player_y - end_py; }
    else { player_x = mirror ? 240 - plx : plx; player_y = y; }
    x += 32;
    y += 64;
    w = PLAYER_PATTERN + ((u16)n << 1);
    o = satb + 8 * 8;
    o[0] = y; o[1] = y >> 8;
    o[2] = x; o[3] = x >> 8;
    o[4] = w; o[5] = w >> 8;
    o[6] = 0x80; o[7] = f;
}

/* ---------------------------------------------------------------- */

#define LOAD(from, to) (v_bank = from##_BANK, v_from = from, v_to = to, v_len = from##_SIZE, vram_copy())

/* the checkpoints of practice; from the last one a try goes on */
#define POINTS 8
typedef struct {
    u16 px, y_base, cam_py, portal_y;
    fix wy;
    sfix vel;
    u8 acc, drift, mode, mini, flipped, mirrored, step, step_t, coins, ship_tilt, ufo_tilt, switched, ground;
    u8 dy, was, cube, spare[4];
} point;
point point_ram;                /* one of them; all are in VRAM, V_FREE */
#define pt (&point_ram)
static u8 points;
static u16 point_x[POINTS], point_y[POINTS], point_last;

static void point_add(void)
{
    static u8 i;
    point_last = px;
    if (points == POINTS) {                             /* the oldest makes room */
        for (i = 1; i < POINTS; ++i) {
            v_to = V_FREE + (i << 4);
            vram_point(0);
            v_to -= 16;
            vram_point(1);
            point_x[i - 1] = point_x[i];
            point_y[i - 1] = point_y[i];
        }
        --points;
    }
    pt->px = px; pt->y_base = y_base; pt->cam_py = cam_py; pt->portal_y = portal_y;
    pt->wy = wy; pt->vel = vel;
    pt->acc = acc_w; pt->drift = drift;
    pt->mode = mode; pt->mini = mini; pt->flipped = flipped; pt->mirrored = mirrored;
    pt->step = step; pt->step_t = step_t; pt->coins = coins;
    pt->ship_tilt = ship_tilt; pt->ufo_tilt = ufo_tilt; pt->switched = ball_switched; pt->ground = on_ground;
    pt->dy = draw_dy; pt->was = draw_was_flipped; pt->cube = cube_mirror;
    v_to = V_FREE + (points << 4);
    vram_point(1);
    point_x[points] = px;
    point_y[points++] = y_base + wy.b.h;
}

static void point_back(void)
{
    v_to = V_FREE + ((points - 1) << 4);
    vram_point(0);
    point_last = px = pt->px; y_base = pt->y_base; cam_py = pt->cam_py; portal_y = pt->portal_y;
    wy = pt->wy; vel = pt->vel;
    acc_w = pt->acc; drift = pt->drift;
    mode = pt->mode; mini = pt->mini; flipped = pt->flipped; mirrored = pt->mirrored;
    step = pt->step; step_t = pt->step_t; coins = pt->coins;
    ship_tilt = pt->ship_tilt; ufo_tilt = pt->ufo_tilt; ball_switched = pt->switched; on_ground = pt->ground;
    draw_dy = pt->dy; draw_was_flipped = pt->was; cube_mirror = pt->cube;
    last_joy = PAD_I;                                   /* (a button held from before does not count) */
}

static void points_draw(void)
{
    static u8 i;
    for (i = 0; i < points; ++i) {
        sx = (int)(point_x[i] - px) + plx;
        if (mirror) sx = 240 - sx;
        sy = (int)point_y[i] - (int)cam_py;
        if (sx > -16 && sx < 256) checkpoint_draw();
    }
}

/* percent and coins kept, if they are new */
static void record(void)
{
    static u8 *b;
    static u8 c;
    b = practice ? best_practice + lvl : best + lvl;
    c = complete && !practice ? coins : 0;
    if (percent > *b || c & ~best_coins[lvl]) {
        if (percent > *b) *b = percent;
        best_coins[lvl] |= c;
        save_store();
    }
}

/* once when a level is entered; the picture is off */
void ground_up(void)
{
    if (mirror) { LOAD(R_GROUND_REV, V_GROUND); }
    else { LOAD(R_GROUND, V_GROUND); }
}

void game_begin(void)
{
    v_from = 0; v_to = V_SLOTS; v_len = V_GROUND - V_SLOTS;
    vram_fill();
    mirror = 0;
    ground_up();
    LOAD(R_SPRITES, V_SPRITES);
    LOAD(R_PLAYER, V_PLAYER);
    LOAD(R_FX, V_FX);
    points = 0;
    icon_up();
    sprite_colours_up();
    icon_paint();
    attempts = 0;
    coins_had = 0;
}

/* the start of a try; pages 2 and 3 hold the level's objects */
void game_start(void)
{
    static u8 i;
    ++attempts;
    top_px = (u16)(64 - lv_h) << 4;
    obj_top = top_px;
    cam_px_max = ((lv_w - 2) << 4) - 256 + SCREEN_X;
    cam_py = CAM_MAX;
    camy = cam_py - top_px;
    cam = 0;
    drift = 0;
    mirrored = 0;
    if (mirror) { mirror = 0; ground_up(); }
    shake[0] = shake[1] = 0;
    px = 0;
    acc_w = 0;
    wy.w = 240u << 8;
    vel.w = 0;
    y_base = MAP_Y0;
    mode = CUBE;
    mini = flipped = on_ground = dead = last_joy = ball_switched = orb_buffered = orbed = 0;
    step = step_t = 0;
    turn_step = 0xFF;
    draw_dy = draw_was_flipped = cube_mirror = 0;
    ship_tilt = 15;
    ufo_tilt = 2;
    cached_ok = 0;
    end_t = complete = 0;
    coins = 0;
    anim_t4 = anim_t6 = anim4 = anim6 = 0;
    pulse = 2;
    coin_t = 0;
    near_ptr = obj_ptr = *(u16 *)(lv_objs + 1) | 0x4000;
    near_idx = obj_idx = 0;
    for (i = 0; i < 128; ++i) activated[i] = 0;
    new_song = !practice;
    if (new_song) beat_start();
    point_last = 0;
    if (points) {
        point_back();
        camy = cam_py - top_px;
        cam = px > SCREEN_X ? px - SCREEN_X : 0;
        if (mirrored) { mirror = 0x3F; ground_up(); }
    }
    plx = px < SCREEN_X ? px : SCREEN_X;
    paused = 0;
    broken_n = brick = 0;
    fx_start();
    hud();
    draw_player();
    draw_objects();
}

static void draw(void)
{
    if (++anim_t4 >= 5) { anim_t4 = 0; anim4 = (anim4 + 1) & 3; }
    if (++anim_t6 >= 5) { anim_t6 = 0; if (++anim6 >= 6) anim6 = 0; }
    if (!dead && complete != 2) draw_player();
    if (coin_t && !paused) coin_draw();
    draw_objects();
}

/* one frame: 0 goes on, 1 a new try, 2 leave the level */
u8 game_frame(void)
{
    static u8 d;
    static u16 room;

    sfx_tick();
    if (paused) {
        if (pad & PAD_UP && pause_at) --pause_at;
        if (pad & PAD_DOWN && pause_at < 3 + practice) ++pause_at;
        if (pad & (PAD_RUN | PAD_I)) {
            if (pad & PAD_RUN || !pause_at) { paused = 0; music_pause(0); }
            else if (pause_at == 4) { settings[3] ^= 1; save_store(); }
            else if (pause_at == 2) {                   /* practice goes on from here, normal mode starts again */
                if (practice) { practice = points = 0; lv_song = level_song; return 1; }
                record();
                practice = 1;
                point_add();
                paused = 0;
                music_pause(0);
                level_song = lv_song;
                lv_song = PRACTICE_SONG;
                song(PRACTICE_SONG);
                beat_start();
            } else {
                if (pause_at == 3) record();
                return pause_at == 3 ? 2 : 1;
            }
        }
        if (paused) pause_draw();
        --anim_t4; --anim_t6;                           /* (nothing moves) */
        draw();
        last_joy = held;
        return 0;
    }
    beat_tick();
    if (dead) {
        hud();
        death_draw(end_t);
        if (++end_t >= DEATH_FRAMES || settings[7]) return 1;
        draw();
        return 0;
    }
    if (complete) {
        ++end_t;
        if (complete == 1) {
            hud();
            if (!pull(end_t)) {
                complete = 2;
                end_t = 0;
                sample(SMP_DONE);
                percent = 100;
                record();
            }
            step_t += 10;
            if (step_t >= 21) { step_t -= 21; if (++step >= 24) step = 0; }
        } else {
            end_draw(end_t);
            if (end_t >= END_FRAMES || end_t > 40 && pad & (PAD_I | PAD_RUN)) return 2;
        }
        draw();
        return 0;
    }
    if (pad & PAD_RUN) {
        paused = 1;
        pause_at = 0;
        music_pause(1);
    }
    joy = held;
    if (practice) {
        if (pad & PAD_II) point_add();
        if (pad & (PAD_SEL | PAD_DOWN) && points) --points;
    }

    if (px < cam_px_max) {
        acc_w += SCROLL_SPEED;
        px += acc_w >> 8;
        acc_w &= 0xFF;
        if (px > cam_px_max) px = cam_px_max;
        if (px > SCREEN_X) ++drift;
    } else {
        complete = 1;
        end_px = player_x;
        end_py = player_y;
        end_begin();
        draw();
        return 0;
    }
    if ((joy & (PAD_I | PAD_UP)) && !(last_joy & (PAD_I | PAD_UP)) && vel.w && mode != UFO && mode != SHIP) orb_buffered = 1;
    objects();
    mirror = mirrored ? 0x3F : 0;

    d = wy.b.h;                                         /* the collision window follows the player */
    if (d < 48 && y_base > top_px) {
        room = y_base - top_px;
        d = room > 128 ? 128 : room;
        y_base -= d;
        wy.b.h += d;
        cached_ok = 0;
    } else if (d >= 208 && y_base < MAP_Y0) {
        room = MAP_Y0 - y_base;
        d = room > 128 ? 128 : room;
        y_base += d;
        wy.b.h -= d;
        cached_ok = 0;
    }
    cx = px >> 4;
    if (!cached_ok || cx != cached_col) {
        win_next = cached_ok && cx == cached_col + 1;
        cached_col = cx;
        cached_ok = 1;
        cy = (u8)(y_base >> 4) - (64 - lv_h);
        load_window();
        if (broken_n) bricks_out();
    }
    player_update();
    if (noclip && dead) { dead = 0; ++hits; }
    if (dead) { if (!practice) song_stop(); sfx(SFX_CRASH); record(); }
    else {
        camera();
        /* by itself every 140 pixels, on the ground or as a ship (settings[3]: 1 = not) */
        if (practice && !settings[3] && px > point_last + 140 && (mode == SHIP || on_ground)) point_add();
    }
    cam = px > SCREEN_X ? px - SCREEN_X : 0;
    plx = px < SCREEN_X ? px : SCREEN_X;
    camy = cam_py - top_px;
    hud();
    if (points) points_draw();
    draw();
    return 0;
}
