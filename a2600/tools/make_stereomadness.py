#!/usr/bin/env python3
"""Make the first Atari 2600 version of Stereo Madness from the Game Boy song: a2600/music/StereoMadness.fur

    python a2600/tools/make_stereomadness.py [--force]

Meant to be arranged further by hand in Furnace: a file that exists is never touched without --force.
Channel 1: arpeggio, then the lead with the arpeggio in its gaps, then the high part. Channel 2: bass and drums (one row
starts both), strings where there are neither. The Game Boy's key: of all twelve it fits the TIA's few pitches best; only
the G above middle C is a quarter tone off: the intro's C bars play an octave up (--low-c: as on the Game Boy, with that
G), in the lead's gaps the G below plays instead.
"""
import math
import sys

import make_dryout as md
from furfile_gb import ARP, VOL, WAVE, Macro, Row, Song, fix

SRC, OUT = md.REPO / "music" / "Furnace" / "Stereo Madness.fur", md.OUT / "StereoMadness.fur"
SQUARE, BUZZ, NOISE, LOW = 4, 1, 8, 12                   # AUDC
LOW_C = "--low-c" in sys.argv
G4 = 55                                                  # (0 = C-0)
(ARPG, ECHO, LEAD, LEADECHO, HIGH, STRING4, STRING5, BASS, KICK, SNARE, HAT, KICKB, SNAREB, HATB, CRASH) = range(15)
BODY = [10, 10, 9, 9, 9, 8, 8, 8, 8, 7, 7, 7, 7, 6, 6, 5, 4, 3, 2, 0]
HITS = {"Kick": [(8, 12, 12), (12, 11, 15), (12, 24, 15), (6, 13, 15), (6, 19, 13)],
        "Snare": [(8, 7, 14), (8, 4, 13), (12, 17, 12), (8, 6, 11), (8, 6, 8), (8, 6, 5)],
        "Hat": [(8, 0, 6), (8, 1, 4)]}


def drum(name, bass):
    h = HITS[name]
    if bass:
        return name + " + bass", md.drum("", h, BODY)[1]
    return name, {VOL: Macro([v for _, _, v in h] + [0]), WAVE: Macro([w for w, _, _ in h]),
                  ARP: Macro([fix(f) for _, f, _ in h])}


def string(name, up):
    return name, {VOL: Macro([3, 4, 5, 6, 7, 8, 8, 8, 7]), WAVE: Macro([LOW]), ARP: Macro([0, 0, 0, up, up, up], loop=0)}


INS = [
    ("Arpeggio", {VOL: Macro([14, 13, 11, 8, 5, 3, 0]), WAVE: Macro([SQUARE])}),   # (short: the user's in Dry Out)
    ("Arpeggio echo", {VOL: Macro([5, 5, 4, 3, 2, 0]), WAVE: Macro([SQUARE])}),
    ("Lead", {VOL: Macro([13, 14, 13, 12, 11, 10, 9, 8, 7, 6, 5, 4]), WAVE: Macro([SQUARE])}),
    ("Lead echo", {VOL: Macro([6, 6, 5, 4, 3, 2, 0]), WAVE: Macro([SQUARE])}),
    ("Lead high", {VOL: Macro([11, 13, 12, 11, 10, 9, 8, 7, 6, 5, 4, 4, 3]), WAVE: Macro([SQUARE])}),
    string("String 4th", 5), string("String 5th", 7),
    ("Bass", {VOL: Macro(BODY), WAVE: Macro([BUZZ])}),
    *(drum(n, b) for b in (False, True) for n in HITS),
    ("Crash", {VOL: Macro([15, 15, 14, 14, 13, 13, 12, 11, 10, 9, 8, 8, 7, 6, 6, 5, 4, 4, 3, 2, 2, 1, 0]), WAVE: Macro([NOISE]),
               ARP: Macro([fix(f) for f in (0, 1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 13, 14, 15, 16, 18, 20, 22, 24)])}),
]


class Maker(md.Maker):
    title, ins = "Stereo Madness", INS
    speeds = bytes([6, 5, 6, 6, 5, 6, 6, 5] * 2)         # 160 bpm exactly, every bar the same

    def __init__(self, s):
        md.KEYS["C"] = (0, -5, (0, 0, 0))
        super().__init__(s, "C")

    def arp(self, row, n, ins, vol):
        self.put(row, n - 12 if n == G4 else n, ins, vol, "arpeggio")

    def melody(self, o):
        g, rows = self.s.rows, [Row() for _ in range(64)]
        a, b = g[0][o], g[1][o]
        if o in (4, 15):                                 # what is left fades (order 15: on the other channel)
            if o == 4:
                self.put(rows[0], 41, STRING5, 9, "string")
                for i in range(1, 7):
                    rows[i].vol = 9 - i
                rows[7].note = 180
                rows[15].fx = [(0x0D, 0)]
            else:
                rows[0].note = 180
        elif o < 4:
            for i, r in enumerate(a):
                if r.note >= 0:
                    n = r.note - 60 + (12 if i < 16 and not LOW_C else 0)
                    self.put(rows[i], n, ARPG, 15, "arpeggio")
                    self.put(rows[i + 1], n, ECHO, 15, "arpeggio")
        elif o in (13, 14):
            for R, r in zip(rows, a):
                if r.note >= 0:
                    self.put(R, r.note - 72, HIGH, 15, "high part")
        else:
            vol, last = 15, None
            for i, (R, r, f) in enumerate(zip(rows, b, a)):
                vol = r.vol if r.vol >= 0 else vol
                last = f.note - 60 if f.note >= 0 else last
                if r.note >= 0 and vol > 3:
                    self.put(R, r.note - 60, LEAD if vol > 10 else LEADECHO, 15, "lead")
                elif o < 9:                              # the arpeggio in the lead's gaps
                    self.arp(R, last, ARPG if f.note >= 0 else ECHO, 10 if f.note >= 0 else 15)
                elif o > 10 and f.note >= 0:
                    n = f.note - 60
                    self.put(R, n - 12 if n % 12 == 2 else n, HIGH, 7 if o == 11 else 10, "high part")
        return rows

    def low(self, o):
        g, rows = self.s.rows, [Row() for _ in range(64)]
        roots = (36, 31, 33, 29)                         # C G A F
        for i, (R, b, d) in enumerate(zip(rows, g[2][o], g[3][o])):
            root = roots[i // 16]
            if d.ins == 1 and d.note >= 0 and o < 5:
                R.note, R.ins, R.vol = 60 + 36, CRASH, 15
            elif o in (2, 3) and d.note >= 0:            # the bass under every hit
                self.put(R, root, SNAREB if d.ins == 4 else HATB, 15, "bass", False)
            elif 5 <= o <= 12:                           # the bass between the beats
                on = i % 4 >= 2
                if d.note >= 0:
                    kick = d.ins == 3 and d.note < 120
                    ins = (SNAREB if d.ins == 4 else KICKB if kick else HATB) if on else SNARE if d.ins == 4 else KICK if kick else HAT
                    self.put(R, root, ins, 15, "bass", False)
                elif b.note >= 0 and b.note < 180:
                    self.put(R, root, BASS, 15, "bass", False)
            elif o in (13, 14) and i % 16 == 0:          # C over G, then G, A minor, F with their fifths
                self.put(R, (43, 43, 45, 41)[i // 16], STRING4 if i == 0 else STRING5, 12, "string")
        if o == 15:
            for i in range(1, 7):
                rows[i].vol = 12 - 2 * i
            rows[7].note = 180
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
