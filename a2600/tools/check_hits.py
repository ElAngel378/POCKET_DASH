#!/usr/bin/env python3
"""Does the cube land, crash and jump exactly where the Game Boy's does? The ROM's own `update` against src/player.c's
rules written out point by point, from cube positions all over the section. Also the most cycles `update` takes."""
import random

import build_game
from tia_view import View

GRAVITY, JUMP, FALL = 107, -1424, 0x700                  # Famidash's, as the Game Boy game scales them to its frame rate
TOP = build_game.TOP


def spike(col, xin, iy):
    """src/player.c spike_shape"""
    if col == 0x17:
        return iy > 10
    if col == 8:
        return 4 <= xin <= 8 and 4 <= iy <= 11
    if col == 0x10:
        return 5 <= xin <= 7 and iy > 10
    if col == 0x34:
        return iy >= 8 and 2 <= xin <= 5
    if col == 0x35:
        return iy >= 8 and 10 <= xin <= 12
    return False


def game_boy(cells, x, y, v):
    """x, y (8.8), speed -> y, speed, on the ground, dead (src/player.c player_update, the cube)"""
    def at(px, py):
        r = (py >> 4) + TOP
        return 7 if r > 63 else cells[px >> 4][r]

    def solid(px, py):
        c = at(px, py)
        return c == 7 or c == 5 and py & 15 < 8
    v += -GRAVITY if v >= FALL else GRAVITY
    y += v
    ground = False
    if v >= 0:
        foot = (y >> 8) + 16
        if any(solid(x + o, foot) for o in (0, 7, 15)):
            y, v, ground = (foot & ~15) - 16 << 8, 0, True
    py = y >> 8
    dead = solid(x + 15, py + 8) or any(spike(at(x + a, py + b), x + a & 15, py + b & 15)
                                        for a, b in ((3, 3), (12, 3), (3, 14), (12, 14), (6, 8), (15, 8)))
    return y, v, ground, dead


def main():
    rom, lab = build_game.main()
    cells = build_game.collision()
    m = View(rom)
    m.frame(), m.frame()
    at = lambda n: lab[n] - 0x80
    m.bank = 1
    start, sc = bytes(m.ram), bytes(m.sc)
    rnd = random.Random(1)
    worst, bad, hits, lands, n = 0, [], 0, 0, 0
    near = [x for x in range(4, build_game.LAST - 2) for r in range(TOP, 64) if cells[x][r]]
    for n in range(120000):
        x = (rnd.choice(near) - 1) * 16 + rnd.randrange(32) if n % 8 else rnd.randrange(64, (build_game.LAST - 3) * 16)
        x = min(max(x, 60), (build_game.LAST - 2) * 16)
        row = rnd.choice([r for c in (x >> 4, (x >> 4) + 1) for r in range(TOP, 64) if cells[c][r]] or [63]) - TOP
        y = min(max(row * 16 + rnd.randrange(-20, 20), 0), 96) << 8 | rnd.randrange(256)
        v = rnd.randrange(JUMP, 0x780)
        fire = rnd.random() < .5
        m.ram[:], m.sc[:] = start, sc
        cam = x - build_game.CUBEX  # posf = 0: 711 / 256 is 2 more pixels
        for k, val in (("posf", 0), ("pos", cam & 255), ("posh", cam >> 8), ("yf", y & 255), ("cy", y >> 8),
                       ("vyl", v & 255), ("vyh", v >> 8 & 255), ("dead", 0), ("angle", rnd.randrange(256))):
            m.ram[at(k)] = val
        m.s, m.pc, m.fire = 0xF7, lab["update"], fire
        m.ram[0x78], m.ram[0x79] = 0xEF, 0xF0
        c = m.cyc
        while m.pc != 0xF0F0:
            m.step()
        worst = max(worst, m.cyc - c)
        m.log.clear()
        g = lambda k: m.ram[at(k)]
        dead = g("dead") > 2
        want = game_boy(cells, x + 2, y, v)
        hits += dead
        lands += want[2]
        speed = (g("vyl") | g("vyh") << 8 ^ 0x8000) - 0x8000 if g("vyh") < 128 else (g("vyl") | g("vyh") << 8) - 0x10000
        height = g("yf") | (g("cy") << 8) - (0x10000 if g("cy") > 200 else 0)
        have = height, speed, bool(g("ground")), dead
        if want[2] and not want[3] and fire:
            want = want[0], JUMP, want[2], want[3]
        if have != want:
            bad.append((x + 2, y / 256, v, fire, "GB", want, "here", have))
    print(f"{n + 1} positions, {hits} crashes, {lands} landings, {len(bad)} different; update takes up to {worst} cycles")
    for b in bad[:12]:
        print(b)
    return bool(bad)


if __name__ == "__main__":
    raise SystemExit(main())
