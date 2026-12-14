"""The end wall's particles and glow (src/end_wall.c end_particles_draw), after GD's.

    python tools/make_end_particles.py     the paths (then tools/build_sprite_tiles.py: the tiles)

Squares start up to 5 blocks from the wall and drift into it, faster and faster, towards the middle
of its height and shrinking to single pixels. GD has ~60 of them: here a sprite holds 3 or 4
(CLUSTERS), and 16 sprites are on their way at a time, each taking 64 steps, the next starting
4 steps after the last. All repeats after 128 steps, so every step's 16 sprites are in a table,
the newest first: the game only copies them. END_WALL_TILES: 14 tile pairs at sprite tiles 36..63.
Output: src/graphics/end_particles.c (the bank of src/end_wall.c)
"""
import random
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SLOTS, LIFE, PERIOD, GAP = 16, 64, 128, 4
TILE0 = 36
PROP = 0x17     # sprite attributes: CGB palette 7 (the % display's: white), DMG OBP1 (the player's)

# Tile pairs, in order: the glow (its right column at the wall) full / thinner / thinnest, then the
# squares: colour 3 (CGB palette 7: white; DMG: the player's outline, which every theme shows)
GLOW = 3
# (x, y, size) of each kind's squares far from the wall, in the 8 x 16 sprite; they close up and
# shrink twice on the way
CLUSTERS = [
    [(0, 1, 3), (5, 6, 2), (1, 12, 3)],
    [(5, 0, 2), (0, 5, 2), (5, 9, 3), (2, 14, 2)],
    [(1, 2, 2), (5, 4, 3), (0, 10, 2), (4, 13, 2)],
]
MID = [
    [(1, 2, 2), (5, 6, 1), (2, 11, 2)],
    [(5, 1, 1), (1, 5, 2), (5, 9, 2), (3, 13, 1)],
    [(2, 3, 1), (5, 5, 2), (1, 9, 2), (5, 12, 1)],
]
NEAR = [
    [(3, 3, 1), (6, 7, 1), (4, 11, 1)],
    [(6, 2, 1), (3, 6, 1), (6, 9, 1), (4, 12, 1)],
]
SINGLES = [[(2, 6, 4)], [(3, 7, 2)], [(4, 8, 1)]]


def glow(width):
    """Dithered: solid colour 3 at the wall, then colour 2 thinning out to the left"""
    bayer = [[0, 8, 2, 10], [12, 4, 14, 6], [3, 11, 1, 9], [15, 7, 13, 5]]
    # density of colour 2 and of colour 3 on top, in 16ths, from the wall outwards
    ramp = {8: [(16, 16), (16, 12), (16, 5), (15, 0), (11, 0), (7, 0), (4, 0), (2, 0)],
            5: [(16, 14), (16, 6), (13, 0), (7, 0), (3, 0)],
            2: [(16, 6), (7, 0)]}[width]
    g = [[0] * 8 for _ in range(16)]
    for i, (two, three) in enumerate(ramp):
        x = 7 - i
        for y in range(16):
            b = bayer[y & 3][x & 3]
            g[y][x] = 3 if b < three else 2 if b < two else 0
    return g


def squares(sq):
    g = [[0] * 8 for _ in range(16)]
    for x0, y0, s in sq:
        for y in range(y0, min(y0 + s, 16)):
            for x in range(x0, min(x0 + s, 8)):
                g[y][x] = 3
    return g


def tiles():
    """The 28 tiles (16 bytes each) of END_WALL"""
    out = []
    for g in [glow(8), glow(5), glow(2)] + [squares(s) for s in CLUSTERS + MID + NEAR + SINGLES]:
        for half in (0, 8):
            t = bytearray()
            for r in range(8):
                row = g[half + r]
                t += bytes([sum((v & 1) << (7 - x) for x, v in enumerate(row)),
                            sum((v >> 1) << (7 - x) for x, v in enumerate(row))])
            out.append(bytes(t))
    assert len(out) == 28
    return out


def pair(kind, far):
    """Tile of a sprite of this kind (0..2: cluster, 3: single), far: 2, 1, 0"""
    if kind == 3:
        p = GLOW + 8 + (2 - far)
    else:
        p = GLOW + ((0, 3)[2 - far] + kind if far else 6 + (kind & 1))
    return TILE0 + 2 * p


def place(y0, d0, bend, f):
    """px from the wall and y of a sprite's centre after f (0..1) of its way"""
    e = 0.35 * f + 0.65 * f ** 2.2          # drifting at first, then pulled
    return d0 * (1 - e), y0 + (72 - y0) * bend * e ** 1.3


def scatter(n):
    """Each sprite's start, searched for: at no time may they bunch up or stand in a row (an even
    spread made diagonal lines of them), nor may a line get more than 6 of them (10 a line, with
    the player's and the glow's)"""
    rnd = random.Random(5)
    kinds = [3 if i % 4 == 2 else (0, 1, 2)[(i + i // 4) % 3] for i in range(n)]
    s = [[rnd.uniform(6, 136), rnd.uniform(34, 84), rnd.uniform(0.35, 0.8)] for _ in range(n)]
    slots = LIFE // GAP

    def cost_of(i, v):
        """How badly sprite i with start v stands with those on screen at the same time"""
        c = 0.0
        for j in range(i - slots + 1, i + slots):
            if j == i:
                continue
            w = s[j % n]
            lo, hi = max(i, j) * GAP, (min(i, j) + slots) * GAP - 1
            for t in range(lo, hi, 8):
                d1, y1 = place(*v, (t - i * GAP) / (LIFE - 1))
                d2, y2 = place(*w, (t - j * GAP) / (LIFE - 1))
                q = (d1 - d2) ** 2 + ((y1 - y2) * 0.75) ** 2
                c += (11 * 11 / (q + 20)) ** 2
                # the one started just before or after: not next to it on a slanted line
                if abs(y1 - y2) < 16:
                    c += 0.4
        return c

    for sweep in range(40):
        for i in range(n):
            best = min([s[i]] + [[rnd.uniform(6, 136), rnd.uniform(34, 84), rnd.uniform(0.35, 0.8)] for _ in range(12)],
                       key=lambda v: cost_of(i, v))
            s[i] = best
    ys, ds, bend = zip(*s)
    worst = 0
    for t in range(PERIOD):
        tops = []
        for k in range(slots):
            age = (t % GAP) + k * GAP
            i = ((t - age) // GAP) % n
            tops.append(round(place(*s[i], age / (LIFE - 1))[1]))
        worst = max(worst, max(sum(1 for y in tops if y <= l < y + 16) for l in range(0, 160)))
    print("end particles: at most %d on a line" % worst)
    return ys, ds, bend, kinds


def main():
    n = PERIOD // GAP                       # sprites of a whole period, in the order they start
    ys, ds, bend, kinds = scatter(n)
    # (a kind's next one is always flipped another way: 12 looks, not 3)
    flips = [(0, 0x40, 0x20, 0x60)[kinds[:i].count(kinds[i]) % 4] for i in range(n)]
    out = ["/* Generated by tools/make_end_particles.py - do not edit */", "#pragma bank 228", "",
           "#include <stdint.h>", '#include "end_wall.h"', "",
           "// per step, the newest sprite first: {y + 16 (the level's ground: 144 + 16), px from the wall, tile, attributes}",
           "const uint8_t end_particle_steps[128][END_PARTICLE_SPRITES * 4] = {"]
    for t in range(PERIOD):
        row = []
        for k in range(SLOTS):
            age = (t % GAP) + k * GAP
            i = ((t - age) // GAP) % n
            f = age / (LIFE - 1)
            d, y = place(ys[i], ds[i], bend[i], f)
            d, y = round(d), round(y)
            far = 2 if f < 0.45 else 1 if f < 0.78 else 0
            row.append("%d,%d,%d,%d" % (max(9, min(152, y - 8 + 16)), d, pair(kinds[i], far), PROP | flips[i]))
        out.append("    {" + ", ".join(row) + "},")
    out.append("};")
    (ROOT / "src" / "graphics" / "end_particles.c").write_text("\n".join(out) + "\n", newline="\n")


if __name__ == "__main__":
    main()
