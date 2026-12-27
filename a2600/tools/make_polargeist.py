#!/usr/bin/env python3
"""Make the first Atari 2600 version of Polargeist from the Game Boy song: a2600/music/Polargeist.fur

    python a2600/tools/make_polargeist.py [--force]

Meant to be arranged further by hand in Furnace: a file that exists is never touched without --force.
Channel 1: the melody of each part, its last note again as an echo in the gaps. Channel 2: bass and drums (one row starts
both), with the sounds of Back on Track. Seven semitones above the Game Boy's key, where the TIA's few pitches fit best; the
G above it does not exist: an octave lower instead, and for the high B its chord's D.
"""
import math
import sys

import make_backontrack as bot
import make_dryout as md
from furfile_gb import ARP, VOL, WAVE, Macro, Row, Song

SRC, OUT = md.REPO / "music" / "Furnace" / "Polargeist.fur", md.OUT / "Polargeist.fur"
LEAD, ECHO, SOFT, BASS, BASSHI = range(5)
DRUM, N = bot.DRUM, len(bot.INS)
PAD, PLUCK, SWELL, DRONE = range(N, N + 4)
# (volumes in steps of a few frames: each change is a byte, and this is a long song)
bot.BODY, bot.HIGH = [10] * 4 + [8] * 4 + [6] * 4, [9] * 3 + [6] * 4 + [3] * 5
INS = [("Lead", {VOL: Macro([14] * 3 + [12] * 3 + [10] * 4 + [8] * 4), WAVE: Macro([bot.SQUARE])}),
       ("Lead echo", {VOL: Macro([6, 6, 6, 4, 4, 4, 0]), WAVE: Macro([bot.SQUARE])}),
       bot.INS[SOFT],
       ("Bass", {VOL: Macro(bot.BODY), WAVE: Macro([bot.BUZZ])}),
       ("Bass high", {VOL: Macro(bot.HIGH), WAVE: Macro([bot.LOW])}),
       *(bot.drum(h, k) for h in bot.HITS for k in ("", "low", "high")),
       ("Pad", {VOL: Macro([8, 8, 11, 11, 11, 11, 10, 10, 10, 10, 9, 9, 9, 9, 8]), WAVE: Macro([bot.SQUARE])}),
       ("Pluck", {VOL: Macro([13] * 3 + [9] * 4 + [6] * 4 + [4]), WAVE: Macro([bot.SQUARE])}),
       ("Swell", {VOL: Macro([12]), WAVE: Macro([bot.SQUARE]), ARP: Macro([0, 0, 3, 3, 12, 12], loop=0)}),
       ("Drone", {VOL: Macro([8]), WAVE: Macro([bot.LOW])})]
# bass notes: which sound has them (a: an octave up)
BASSES = {26: (0, "low"), 28: (0, "low"), 29: (0, "low"), 31: (12, "high"), 33: (0, "high"), 35: (0, "high"),
          36: (0, "high"), 37: (0, "low"), 38: (0, "high"), 40: (0, "high"), 41: (0, "high"), 43: (0, "high")}


class Maker(md.Maker):
    title, ins = "Polargeist", INS
    speeds = bytes([6, 5] * 8)                           # 163.4 bpm (the GB: 163), every bar the same

    def __init__(self, s):
        md.KEYS["P"] = (7, -5, (0, 0, 0))
        super().__init__(s, "P")

    def tone(self, R, n, ins, vol=15):
        n = {67: 55, 71: 74, 79: 55}.get(n, n)
        self.put(R, n, ins, vol, "melody")

    def melody(self, o):
        g, rows = self.s.rows, [Row() for _ in range(64)]
        if o == 0:                                       # a chord that comes up; 16 rows only
            for i, v in enumerate((2, 2, 2, 3, 3, 4, 4, 5, 6, 7, 8, 9, 10, 11, 13, 15)):
                rows[i].vol = v
            self.put(rows[0], 50, SWELL, 2, "melody")
            rows[15].fx = [(0x0D, 0)]
            return rows
        if o == 16:
            self.tone(rows[0], 62, PAD)
            for i in range(4, 12):
                rows[i].vol = 15 - (i - 3) * 2 if i < 11 else 0
            rows[12].note = 180
            return rows
        if o in (12, 13):                                # (the riff once more: the same as in the parts after it)
            o = 14
        ch = 0 if o in (6, 7) else 1
        after = 5 if o < 4 else 3
        last = off = None
        vol = 15
        for i, (R, r) in enumerate(zip(rows, g[ch][o])):
            vol = r.vol if r.vol >= 0 else vol
            n = r.note - 60 if 0 <= r.note < 180 else None
            if o == 8 and i == 0:
                n = 62
            keep = n is not None and not (r.ins == 10 and (vol < 8 or n == 69) or n < 45)
            if keep:
                ins = PAD if o < 4 else LEAD
                if o in (6, 7) and r.ins == 4:
                    n -= 24
                elif o in (8, 9, 10, 11) and (i >= 34 if o != 10 else 0):
                    n = n - 12 if n > 65 else n
                    ins = PLUCK
                elif o in (8, 9, 10, 11):
                    ins = PLUCK
                self.tone(R, n, ins)
                last, off = n, i
            elif last is not None and i - off in (after, 2 * after) and not (o in (4, 5, 14, 15) and i - off > 3):
                self.tone(R, last, ECHO, 15 if i - off == after else 9)
        return rows

    def low(self, o):
        g, rows = self.s.rows, [Row() for _ in range(64)]
        if o == 0:
            for i, v in enumerate((2, 2, 2, 3, 3, 4, 4, 5, 6, 7, 8, 9, 10, 11, 13, 15)):
                rows[i].vol = v
            self.put(rows[0], 38, DRONE, 2, "bass")
            return rows
        if o == 16:
            self.put(rows[0], 26, DRUM["Crash", "low"], 15, "bass", False)
            rows[12].note = 180
            return rows
        root = None
        same = {2: 1, 12: 1, 13: 3, 8: 10, 9: 10, 11: 10}.get(o, o)           # (nearly the same bars made the same: to save space)
        until = 48 if o != 2 and o != 12 else 32
        bass, drums = (g[c][same][:until] + g[c][o][until:] for c in (2, 3))
        for i, (R, b, d) in enumerate(zip(rows, bass, drums)):
            start = None
            if b.note >= 180:
                root = None
            elif b.note >= 0 and b.ins != 3:
                n = b.note - 60
                root = start = n if n > 25 else 36 if n % 12 == 0 else n + 12
            hit = {5: "Kick", 6: "Snare", 7: "Hat", 8: "Hat", 11: "Crash"}.get(d.ins) if d.note >= 0 else None
            if start is not None and b.ins in (1, 2) and hit in (None, "Hat"):
                hit = "Kick" if b.ins == 1 else "Snare"
            if o in (8, 9) and i >= 60:                  # (a rising noise on the GB)
                hit = "Hat" if i < 62 else "Snare"
            if root is None:
                if hit:
                    R.note, R.ins, R.vol = 96, DRUM[hit, ""], 15
                elif b.note >= 180:
                    R.note = 180
            elif hit or start is not None:
                up, kind = BASSES[root]
                k = DRUM[hit, kind] if hit else BASSHI if kind == "high" else BASS
                self.put(R, root + up, k, 15, "bass " + kind, kind == "high")
        return rows


def main():
    if OUT.exists() and "--force" not in sys.argv:
        raise SystemExit(f"{OUT.name}: kept (--force makes it again)")
    m = Maker(Song(SRC))
    OUT.write_bytes(m.write())
    print(OUT.name, {p: f"{math.sqrt(sum(e * e for e in v) / len(v)):.0f} cents, worst {max(v, key=abs):.0f}" for p, v in m.off.items()})


if __name__ == "__main__":
    main()
