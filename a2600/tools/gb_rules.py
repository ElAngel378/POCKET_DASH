#!/usr/bin/env python3
"""A level by the Game Boy's rules (src/player.c player_update, src/sp_draw.c touch_object: cube and ship), point by
point: what the 2600's code is compared with (check_hits.py). Run alone it checks itself against a run recorded on
the GBC (ngpc/tools/compare.py's gbc_dryout.txt).

    python a2600/tools/gb_rules.py path/to/gbc_dryout.txt"""
import re
import sys
from collections import namedtuple

# gravity, jump, pad, orb, fastest fall, ship: rising held, falling held, falling, rising, fastest up, down; blue pad
Speeds = namedtuple("Speeds", "gravity jump pad orb fall up holdfall drop after vup vdown blue")
GBC = Speeds(108, -1436, -2001, -1436, 1807, 42, 52, 34, 50, 880, 1100, 936)
ATARI = Speeds(107, -1424, -1984, -1424, 1792, 42, 52, 34, 50, 873, 1091, 928)
HALF = lambda v: int(v / 2)
WIDE = {7, 9}


def spike(col, x, y):
    """src/player.c spike_shape"""
    return {0x17: y > 10, 8: 4 <= x <= 8 and 4 <= y <= 11, 0x10: 5 <= x <= 7 and y > 10, 0x11: 5 <= x <= 7 and y < 6,
            0x34: y >= 8 and 2 <= x <= 5, 0x35: y >= 8 and 10 <= x <= 12, 1: x >= 10 and 6 <= y <= 8}.get(col, False)


class Player:
    def __init__(self, cells, things, speeds, top=48):
        """cells[column][row 0-63]; things: (x, y, what), y in px of the map; top: the row y counts from"""
        self.cells, self.things, self.k, self.top = cells, things, speeds, top
        self.x, self.y, self.v = 0, (63 - top) * 16 << 8, 0
        self.flipped = self.ship = self.last = self.buffered = self.ground = self.dead = False
        self.used = set()

    def at(self, x, y):
        r = (y >> 4) + self.top
        if y < 0:
            return 0
        return 7 if r > 63 else self.cells[x >> 4][r]

    def solid(self, x, y):
        c = self.at(x, y)
        return c in WIDE or c == 5 and y & 15 < 8 or c == 6 and y & 15 >= 8

    def touch(self, fire):
        px, py = self.x + 1, (self.y >> 8) + 1
        for i, (ox, oy, what) in enumerate(self.things):
            oy -= self.top * 16
            if i in self.used or abs(ox - px) > 64:
                continue

            def box(xo, w, yo, h):
                return ox + xo <= px + 15 and px <= ox + xo + w and oy + yo <= py + 15 and py <= oy + yo + h
            if what in ("cube", "ship"):
                if box(0, 16, -3, 52):
                    self.used.add(i)
                    if what == "ship" and not self.ship:
                        self.v = HALF(self.v)
                    self.ship = what == "ship"
            elif what in ("down", "up", "flat"):         # (flat: a gravity portal lying on its side, to "down")
                if box(4, 40, 1, 14) if what == "flat" else box(1, 14, 4, 40):
                    self.used.add(i)
                    if self.flipped != (what == "up"):
                        self.flipped = what == "up"
                        self.v = HALF(self.v)
            elif what == "pad":
                if box(0, 15, 13, 3):
                    self.v = -self.k.pad if self.flipped else self.k.pad
            elif what == "blue":                         # a pad: gravity turns round, too
                if box(0, 15, 13, 3) and not self.flipped:
                    self.flipped, self.v = True, -self.k.blue
            elif what == "orb":
                if fire and box(0, 16, -1, 18) and (not self.last or self.buffered):
                    self.used.add(i)
                    self.buffered = False
                    self.v = -self.k.orb if self.flipped else self.k.orb
            elif what == "coin":
                if ox <= self.x + 15 and self.x <= ox + 15 and self.y >> 8 <= oy + 15 and (self.y >> 8) + 15 >= oy:
                    self.used.add(i)

    def step(self, fire):
        """one frame; self.x has been moved already"""
        self.things_first(fire)
        self.move(fire)

    def things_first(self, fire):
        if fire and not self.last and self.v and not self.ship:
            self.buffered = True
        self.touch(fire)

    def move(self, fire):
        k, x = self.k, self.x
        self.dead = False
        v = self.v
        if self.ship:
            falling = v < 0 if self.flipped else v > 0
            a = (-k.holdfall if falling else -k.up) if fire else (k.drop if falling else k.after)
            v += -a if self.flipped else a
        elif self.flipped:
            v += k.gravity if v < -k.fall else -k.gravity
        else:
            v += -k.gravity if v > k.fall else k.gravity
        y = self.y + v
        if self.ship:
            v = min(max(v, -k.vdown), k.vup) if self.flipped else min(max(v, -k.vup), k.vdown)
        if y < 0:
            y = v = 0
            self.dead = True
        self.ground = False
        if v >= 0:
            foot = (y >> 8) + 16
            if any(self.solid(x + o, foot) for o in (0, 7, 15)) and (not self.flipped or self.ship):
                first = next(self.at(x + o, foot) for o in (0, 7, 15) if self.solid(x + o, foot))
                y, v = (foot & ~15) - 16 + 8 * (first == 6) << 8, 0
                if not self.flipped:
                    self.ground, self.buffered = True, False
        if v < 0:
            head = (y >> 8) + 2
            if any(self.solid(x + o, head) for o in (0, 7, 15)) and (self.flipped or self.ship):
                y, v = (head & ~15) + 16 - 2 - self.ship << 8, 0
                if self.flipped:
                    self.ground, self.buffered = True, False
        py = y >> 8
        if self.solid(x + 15, py + 8) or any(spike(self.at(x + a, py + b), x + a & 15, py + b & 15) for a, b in
                                             ((3, 3), (12, 3), (3, 14), (12, 14), (6, 8), (15, 8))):
            self.dead = True
        if self.ground and fire and not self.ship:
            v = -k.jump if self.flipped else k.jump
            self.ground = False
        self.y, self.v, self.last = y, v, fire


def things():
    import build_game
    key = build_game.L["key"]
    names = {0: "cube", 1: "ship", 8: "down", 9: "up", 10: "pad", 11: "orb", 13: "blue", 16: "flat", 17: "flat", 7: "coin", 26: "coin", 27: "coin"}
    text = (build_game.REPO / "src" / "sprites" / f"{key}_sprites.c").read_text().split(f"{key}_sp[] = {{")[1].split("};")[0]
    return [(int(x) + 16 * build_game.LEAD, int(y), names[int(o)]) for x, y, o in re.findall(r"\{(\d+), (\d+), (\d+)\}", text) if int(o) in names]


def main():
    import build_game
    p = Player(build_game.collision(), things(), GBC, 37)
    rows, hits, last = [], set(), -1
    for s in open(sys.argv[1]):
        if s[:2] == "L ":
            v = [int(n) for n in s[2:].split()]
            if v[0] < last:
                break
            last = v[0]
            rows.append(v)
        elif s[:2] == "H ":
            hits.add(int(s[2:]))
    bad, mine = 0, set()
    for i, r in enumerate(rows):
        x, y, v, flipped, mode, *_, base = r
        y += (base - 37 * 16) * 256
        if v > 32767:
            v -= 65536
        p.x = x + 16 * build_game.LEAD
        b = rows[i - 1][0]                                # (the button: as it was a frame before)
        fire = i > 0 and (b % 150 < 40 or b % 370 < 9)
        p.things_first(fire)
        have = (p.y, p.v, p.flipped, p.ship)
        if have != (y, v, bool(flipped), mode == 1):
            bad += 1
            if bad < 6:
                print("frame", i, "x", x, "GBC", (y, v, flipped, mode), "here", have)
            p.y, p.v, p.flipped, p.ship = y, v, bool(flipped), mode == 1
        p.move(fire)
        if p.dead:
            mine.add(x)
    end = rows[-1][0]
    print(f"{len(rows)} frames up to x = {end}, {bad} different; would have died: GBC {len(hits)}, here {len(mine)}, "
          f"in only one of them: {sorted(hits ^ mine)[:12]}")


if __name__ == "__main__":
    main()
