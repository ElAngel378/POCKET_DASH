#!/usr/bin/env python3
"""Make the first Atari 2600 version of the menu's song from the Game Boy song: a2600/music/MenuLoop.fur

    python a2600/tools/make_menuloop.py [--force]

Meant to be arranged further by hand in Furnace: a file that exists is never touched without --force. It must stay small:
it shares a bank with Dry Out's song (build_game.py says how much is left).
Channel 1: the runs, their last notes again as an echo. Channel 2: bass and drums (one row starts both). Three semitones
lower than on the Game Boy, where the TIA's pitches fit best.
"""
import math
import sys

import make_dryout as md
from furfile_gb import ARP, VOL, WAVE, Macro, Row, Song, fix

SRC, OUT = md.REPO / "music" / "Furnace" / "MenuLoop.fur", md.OUT / "MenuLoop.fur"
RUN, ECHO, BASS, KICK, SNARE, HAT, KICKB, SNAREB, HATB = range(9)
BODY = [10, 10, 10, 10, 7, 7, 7, 7, 7, 7, 4]
HITS = {"Kick": [(8, 12, 12), (12, 11, 15), (12, 24, 15), (6, 13, 13), (6, 13, 13)],
        "Snare": [(8, 7, 14), (12, 17, 12), (8, 6, 10), (8, 6, 10), (8, 6, 5)],
        "Hat": [(8, 0, 6), (8, 0, 6)]}


def drum(name, bass):
    h = HITS[name]
    if bass:
        return name + " + bass", md.drum("", h, BODY)[1]
    return name, {VOL: Macro([v for _, _, v in h] + [0]), WAVE: Macro([w for w, _, _ in h]),
                  ARP: Macro([fix(f) for _, f, _ in h])}


INS = [("Run", {VOL: Macro([12, 12, 12, 8]), WAVE: Macro([4])}),
       ("Run echo", {VOL: Macro([5, 5, 5, 5, 2]), WAVE: Macro([4])}),
       ("Bass", {VOL: Macro(BODY), WAVE: Macro([1])}),
       *(drum(n, b) for b in (False, True) for n in HITS)]


class Maker(md.Maker):
    title, ins, speeds = "Menu Loop", INS, bytes([7] * 16)       # 128.6 bpm (the GB: 128)

    def __init__(self, s):
        md.KEYS["A"] = (-3, -5, (0, 0, 0))
        super().__init__(s, "A")

    def melody(self, o):
        rows, last, since = [Row() for _ in range(64)], [], 0
        src = self.s.rows[2][o]
        for i, (R, r) in enumerate(zip(rows, src)):
            if 0 <= r.note < 180:
                n = r.note - 60
                if abs(md.tune(n + self.semi, self.cents, True)[1]) > 40:      # (the highest F: an octave down)
                    n -= 12
                self.put(R, n, RUN, 15, "run")
                last, since = [n], 0
            else:
                since += 1
                if o == 3 and i > 48:                    # the break at the end
                    if i == 52:
                        R.note = 180
                elif since in (2, 4, 6):
                    self.put(R, last[-1], ECHO, (15, 10, 6)[since // 2 - 1], "run")
        return rows

    def low(self, o):
        g, rows = self.s.rows, [Row() for _ in range(64)]
        for R, b, d in zip(rows, g[1][o], g[3][o]):
            root = b.note - 60 - 24 if 0 <= b.note < 180 else None
            hit = {4: KICK, 5: HAT, 6: SNARE, 7: HAT}[d.ins] if d.note >= 0 else None
            if root is not None:
                self.put(R, root, BASS if hit is None else hit + 3, 15, "bass", False)
            elif hit is not None:
                R.note, R.ins, R.vol = 60 + 36, hit, 15
        return rows


def main():
    if OUT.exists() and "--force" not in sys.argv:
        raise SystemExit(f"{OUT.name}: kept (--force makes it again)")
    m = Maker(Song(SRC))
    OUT.write_bytes(m.write())
    print(OUT.name, {p: f"{math.sqrt(sum(e * e for e in v) / len(v)):.0f} cents, worst {max(v, key=abs):.0f}"
                     for p, v in m.off.items()})


if __name__ == "__main__":
    main()
