#!/usr/bin/env python3
"""Does the player land, crash, jump, fly and touch things exactly where the Game Boy's does? The ROM's own `goOn` runs
through the whole level several times with random buttons and random pushes up and down, never dying; after every frame
its state is compared with gb_rules.py's (the Game Boy's rules point by point). Of about 118,000 frames in
both levels 16 differ, all after a push: a speed of exactly 1792 (never reached by falling), a push deep into a ceiling."""
import random
import sys

import build_game
import gb_rules
from tia_view import View, start

END = 0xF0F0                                             # a return address nothing uses


class Game:
    """the game's rules in the ROM, a frame at a time, without the picture"""
    def __init__(self, rom, lab):
        self.m = View(rom)
        names = "coins stage buff base12 gbright wreg".split()               # (game.s: in the cartridge's RAM)
        self.lab = lab | {n: 0xF0FA + i for i, n in enumerate(names)}
        start(self.m, build_game.LEVELS.index(build_game.L))

    def __getitem__(self, n):
        a = self.lab[n]
        return self.m.sc[a & 127] if a > 255 else self.m.ram[a - 128]

    def __setitem__(self, n, v):
        a = self.lab[n]
        if a > 255:
            self.m.sc[a & 127] = v & 255
        else:
            self.m.ram[a - 128] = v & 255

    x = property(lambda g: (g["pos"] | g["posh"] << 8) + build_game.CUBEX)

    def state(self):
        y, v = g16(self["cy"], self["yf"]), g16(self["vyh"], self["vyl"])
        return (y - 65536 if y > 0xF800 else y), (v - 65536 if v > 32767 else v), bool(self["flip"]), bool(self["ship"])

    def put(self, y, v, flipped, ship):
        self["yf"], self["cy"], self["vyl"], self["vyh"] = y, y >> 8, v, v >> 8
        self["flip"], self["ship"] = flipped * 128, ship * 128

    def step(self, fire):
        m = self.m
        m.bank, m.s, m.pc, m.fire = build_game.LEVELS.index(build_game.L) * 4 + 1, 0xFD, self.lab["goOn"], fire
        m.ram[0x7E], m.ram[0x7F] = END - 1 & 255, END - 1 >> 8
        m.low = 255
        c = m.cyc
        while m.pc != END:
            m.step()
        m.log.clear()
        return m.cyc - c


def g16(hi, lo):
    return hi << 8 | lo


def main():
    rom, labs = build_game.main()
    return any([level(rom, labs[i], i) for i in map(int, sys.argv[1:] or range(len(labs)))])


def level(rom, lab, i):
    build_game.use(i)
    print(build_game.L["key"])
    dry = not i
    cells, things = build_game.collision(), sorted(gb_rules.things())
    rnd = random.Random(1)
    count = {k: 0 for k in ("frames", "crashes", "landings", "ship", "flipped", "touches", "worst")}
    bad = []
    for run in range(12):
        g, p = Game(rom, lab), gb_rules.Player(cells, things, gb_rules.ATARI)
        fire = False
        while not g["over"]:
            if rnd.random() < .12:
                fire = not fire
            if rnd.random() < .05:                       # pushed somewhere else
                y, v, fl, sh = g.state()
                g.put(min(max(y + rnd.randrange(-60, 60) * 256, 2048), 240 * 256), rnd.randrange(-1424, 1700), fl, sh)
            if rnd.random() < .004:
                y, v, fl, sh = g.state()
                g.put(y, v, not fl if dry and g.x // 16 < 290 else fl, sh)
            p.y, p.v, p.flipped, p.ship = g.state()
            if dry and p.flipped and g.x // 16 > 440:            # (the ship never flies upside down)
                p.flipped = False
                g.put(p.y, p.v, False, p.ship)
            if dry and p.ship and g.x // 16 > 712:               # (nor does it get past its last portal)
                p.ship = False
                g.put(p.y, p.v, p.flipped, False)
            if p.y < 0:
                p.y = 0
                g.put(p.y, p.v, p.flipped, p.ship)
            if p.flipped and not p.ship and g["cy"] > 239:
                g["cy"], p.y = 200, 200 << 8 | p.y & 255
            before, was = g.state(), len(p.used)
            count["worst"] = max(count["worst"], g.step(fire))
            if g["over"]:
                break
            p.x = g.x
            p.step(fire)
            want = p.y, p.v, p.flipped, p.ship
            count["frames"] += 1
            count["ship"] += p.ship
            count["flipped"] += p.flipped
            count["crashes"] += p.dead
            count["landings"] += p.ground
            count["touches"] += len(p.used) - was
            if bool(g["dead"]) != p.dead or not p.dead and (g.state() != want or (g["buff"] > 0) != p.buffered):
                bad.append((run, p.x, p.x // 16, before, fire, "GB", want, p.dead, p.buffered, "here", g.state(), g["dead"],
                            g["buff"]))
            if p.dead:                                   # on: over the crash
                g["dead"], g["held"] = 0, fire * 128
                g["buff"] = 128 * p.buffered
                if p.y >= 0:
                    g.put(max(p.y, 0), p.v, p.flipped, p.ship)
    print(", ".join(f"{v} {k}" for k, v in count.items()), "-", len(bad), "different")
    for b in bad[:12]:
        print(b)
    return bool(bad)


if __name__ == "__main__":
    raise SystemExit(main())
