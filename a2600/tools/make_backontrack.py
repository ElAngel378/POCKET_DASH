#!/usr/bin/env python3
"""Make the first Atari 2600 version of Back on Track from the Game Boy song: a2600/music/BackOnTrack.fur

    python a2600/tools/make_backontrack.py [--force]

Meant to be arranged further by hand in Furnace: a file that exists is never touched without --force.
Channel 1: the lead, its last note again as an echo in the gaps. Channel 2: bass and drums (one row starts both). The bass
jumps between two octaves: the low one is the buzz, the high one the low pure tone, which has the notes the buzz lacks.
Six semitones above the Game Boy's key, the user's choice (two semitones up, --low, fits as well).
"""
import math
import sys

import make_dryout as md
from furfile_gb import ARP, VOL, WAVE, Macro, Row, Song, fix

SRC = md.REPO / "music" / "Furnace" / "BackOnTrack.fur"
SQUARE, BUZZ, NOISE, LOW = 4, 1, 8, 12                   # AUDC
KEYS = {"B": (2, -10, (0, 0, 0)) if "--low" in sys.argv else (6, -5, (0, 0, 0))}
BODY = [10, 10, 9, 9, 8, 8, 8, 7, 7, 6, 5, 4]
HIGH = [9, 9, 8, 7, 6, 6, 5, 4, 4, 3, 2, 2]
HITS = {"Kick": [(8, 12, 12), (12, 11, 15), (12, 24, 15), (6, 13, 15), (6, 19, 13)],
        "Snare": [(8, 7, 14), (8, 4, 13), (12, 17, 12), (8, 6, 11), (8, 6, 8), (8, 6, 5)],
        "Hat": [(8, 0, 6), (8, 1, 4)],
        "Crash": [(8, f, v) for f, v in zip((2, 1, 2, 3, 4, 5, 6, 7, 8, 9), (15, 14, 14, 13, 12, 11, 10, 9, 8, 7))]}
LEAD, ECHO, SOFT, BASS, BASSHI = range(5)
DRUM = {(h, k): 5 + 3 * i + j for i, h in enumerate(HITS) for j, k in enumerate(("", "low", "high"))}


def drum(name, kind):
    h = HITS[name]
    if kind:
        n, m, _ = md.drum(f"{name} + bass" + (" high" if kind == "high" else ""), h, (HIGH if kind == "high" else BODY)[:18 - len(h)])
        if kind == "high":
            m[WAVE] = Macro([w for w, _, _ in h] + [LOW])
        return n, m
    return name, {VOL: Macro([v for _, _, v in h] + [0]), WAVE: Macro([w for w, _, _ in h]), ARP: Macro([fix(f) for _, f, _ in h])}


INS = [("Lead", {VOL: Macro([13, 14, 13, 12, 12, 11, 11, 10, 10, 9, 9, 8, 8, 7]), WAVE: Macro([SQUARE])}),
       ("Lead echo", {VOL: Macro([6, 6, 5, 4, 3, 2, 0]), WAVE: Macro([SQUARE])}),
       ("Lead soft", {VOL: Macro([8, 10, 11, 10, 9, 9, 8, 8, 7, 7, 6, 6, 5]), WAVE: Macro([SQUARE])}),
       ("Bass", {VOL: Macro(BODY), WAVE: Macro([BUZZ])}),
       ("Bass high", {VOL: Macro(HIGH), WAVE: Macro([LOW])}),
       *(drum(h, k) for h in HITS for k in ("", "low", "high"))]


class Maker(md.Maker):
    title, ins = "Back On Track", INS
    speeds = bytes([6, 6, 7, 6, 6, 7, 6, 6, 6, 7, 6, 6, 7, 6, 6, 7])      # 142.3 bpm (the GB: 142.0), every bar the same

    def __init__(self, s, key):
        md.KEYS[key] = KEYS[key]
        super().__init__(s, key)

    def melody(self, o):
        rows, last, off = [Row() for _ in range(64)], None, None
        ins = SOFT if o < 2 else LEAD
        src = self.s.rows[2][o]
        for i, (R, r) in enumerate(zip(rows, src)):
            if 0 <= r.note < 180:
                last, off = r.note - 72, i
                self.put(R, last, ins, 15, "lead")
            elif last is not None and o < 12:            # the gaps: two echoes, on the off-beats
                if i - off in (3, 6, 9):
                    self.put(R, last, ECHO, (15, 10, 6)[(i - off) // 3 - 1], "lead")
        if o == 12:
            rows[12].note = 180
        return rows

    def low(self, o):
        g, rows = self.s.rows, [Row() for _ in range(64)]
        if o == 12:                                      # the last beat, and what is left of it
            self.put(rows[0], 26, DRUM["Crash", "low"], 15, "bass", False)
            rows[12].note = 180
            return rows
        for i, (R, b, d) in enumerate(zip(rows, g[0][o], g[3][o])):
            n = b.note - 60 if 0 <= b.note < 180 else None
            hit = {4: "Crash", 7: "Hat", 8: "Snare", 12: "Kick", 14: "Crash"}[d.ins] if d.note >= 0 and d.ins != 9 else None
            if o in (0, 6) and i < 12 and hit == "Crash":     # (the GB fades one hit by striking it again and again)
                hit = "Crash" if i == 0 else None
            if o in (1, 3, 5) and i >= 48:               # (a rising noise on the GB: a roll)
                late = i >= 56
                if i % 2 == 0:
                    hit = "Snare" if late else "Hat"
                elif i >= 60:
                    R.note, R.ins, R.vol = 96, DRUM["Snare", ""], 12
            if n is not None:
                kind = "high" if n > 36 else "low"
                k = (BASSHI if kind == "high" else BASS) if hit is None else DRUM[hit, kind]
                self.put(R, n, k, 15, "bass " + kind, kind == "high")
            elif hit is not None:
                R.note, R.ins, R.vol = 96, DRUM[hit, ""], 15
        return rows


def main():
    for key in KEYS:
        out = md.OUT / "BackOnTrack.fur"
        if out.exists() and "--force" not in sys.argv:
            print(f"{out.name}: kept (--force makes it again)")
            continue
        m = Maker(Song(SRC), key)
        out.write_bytes(m.write())
        print(out.name, {p: f"{math.sqrt(sum(e * e for e in v) / len(v)):.0f} cents, worst {max(v, key=abs):.0f}" for p, v in m.off.items()})


if __name__ == "__main__":
    main()
