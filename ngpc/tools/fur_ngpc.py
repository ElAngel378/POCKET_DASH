#!/usr/bin/env python3
"""The Game Boy songs as Furnace songs for this console's sound chip (T6W28), channel by channel, to be arranged by hand.

    python ngpc/tools/fur_ngpc.py [songs] [--force]

Writes music/NeoGeoPocket/, which the game plays; a file that was edited is kept (converted.json knows). It is the Game Gear version's
converter (gg/tools/fur_direct.py of branch game-gear: its worktree next to this one, or $GG) with what this chip does better:
  low notes  the squares end at G-2 (98 Hz) instead of A-2
  noise      its own pitch, from 94 to 96000 steps a second: every drum has the Game Boy's (the Game Gear: 7000, 3500 or 1750)
Dry Out and Base After Base are arranged by hand for the Game Gear and play from there (tools/music_ngpc.py)."""
import argparse
import math
import os
import struct
import sys
import zlib
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
GG = Path(os.environ.get("GG", ROOT.parent / "GBDASH_gg"))
sys.path.insert(0, str(GG / "gg" / "tools"))
import fur_direct as D  # noqa: E402
import fur_gb2gg as F  # noqa: E402
from furfile_gb import ARP, DUTY, PANL, PANR, PITCH, VOL, Macro, MacroSim, Song, fix, fixed, seq_macro  # noqa: E402

OUT = ROOT / "music" / "NeoGeoPocket"
HAND = {"DryOut", "BaseAfterBase"}
CLOCK = 3072000
D.LOWEST, F.CLK = 31, CLOCK
UP = 24                                                 # Furnace writes this chip's notes two octaves higher than the Game Gear's


def rate_note(rate):
    """the file's note whose noise is nearest: by N = CLOCK / 32 / rate; N under 13 are notes of their own (Furnace's "easy noise"),
    the others a semitone apart"""
    n = min(1023, max(1, CLOCK / 32 / rate))
    if n < 13.5:
        return 60 + 120 - max(1, round(n))
    return 60 + round(57 + 12 * math.log2(CLOCK / 30 / n / 440))


class Ngpc(D.Direct):
    def pick_noise(self, x):
        I, n = self.s.ins[x.ins], self.longest[x.ins]
        arp, pit = (MacroSim(I.macros[k]) if k in I.macros else None for k in (ARP, PITCH))
        base, p2, rates = x.note, 0, []
        for _ in range(n):
            if arp and (v := arp.tick()) is not None:
                f, a = fixed(v)
                base = min(max(a + 24 if f else x.note + a, 0), 255)
            if pit and (v := pit.tick()) is not None:
                p2 = p2 + v if I.macros[PITCH].mode else v
            rates.append(D.noise_rate(min(max(base + p2, 0), 255)))
        notes = [rate_note(r) for r in rates]
        lv, _ = self.envelope(I, x.vol, n, 0)
        still = I.soft or len(set(lv)) == 1
        fit = None if still else self.fits[x.ins, x.vol]
        # (what is above this chip's fastest noise and above what can be heard is quieter there)
        cut = min(4, max(0, round(5 * math.log10(sorted(rates[:6])[len(rates[:6]) // 2] / 96000))))

        def make():
            N = self.base(3, x.ins, "" if still or fit == self.main[x.ins] else f" v{fit}")
            if not still:
                N.macros[VOL] = self.fade(self.envelope(I, fit, n, 0)[0])
            if len(set(notes)) > 1:
                N.macros[ARP] = seq_macro([a - notes[0] for a in notes])
            N.macros[DUTY] = Macro([1])
            return N
        vol = D.SV[x.vol if I.soft else max(lv)]
        return self.instrument(("noise", x.ins, fit, x.note), make), notes[0], vol and max(1, vol - cut)

    def channel(self, c):
        out = super().channel(c)
        for R in out.values() if c != 3 else ():
            if 0 <= R.note < D.NOTE_OFF:
                R.note += UP
        return out

    def base(self, c, i, suffix=""):
        N = super().base(c, i, suffix)
        if c != 3 and ARP in N.macros and not N.macros[ARP].type:
            m = N.macros[ARP]
            N.macros[ARP] = m.copy([fix(fixed(v)[1] + UP) if fixed(v)[0] else v for v in m.vals])
        if PANL in N.macros:                            # one macro for both sides there, a volume for each here
            m = N.macros[PANL]
            if m.type:
                self.warn["panning macro that is no sequence"] = i
                del N.macros[PANL]
            else:
                N.macros[PANL], N.macros[PANR] = (m.copy([15 if v & b else 0 for v in m.vals]) for b in (2, 1))
        return N

    def write(self):
        w = bytearray(zlib.decompress(super().write()))
        info = struct.unpack_from("<I", w, 20)[0]
        chip = info + 8 + 24
        assert w[chip] == 3
        w[chip] = 0xBF
        at = struct.unpack_from("<I", w, chip + 96)[0]
        assert w[at:at + 4] == b"FLAG"
        w[at + 8:at + 18] = b"\0" * 10                  # (chipType)
        for a, b in ((b"Bass + drums\0", b"Noise, drums\0"), (b"Sega Game Gear\0", b"Neo Geo Pocket\0")):
            assert w.count(a) == 1
            k = w.index(a)
            w[k:k + len(a)] = b                         # (as long)
        p = 0                                           # instruments: this chip's kind
        while (p := w.find(b"INS2", p)) >= 0:
            struct.pack_into("<H", w, p + 10, 44)
            p += 4
        return zlib.compress(bytes(w), 9)


def octaves(n):
    """per tick: how many octaves square 3 plays above the Game Boy's bass"""
    s = Song(F.SRC / f"{n}.fur")
    c = Ngpc(s, n)
    notes, _ = c.scan(2)
    c.shift, out = c.shifts(2, notes), [0] * c.ticks
    for x in notes:
        if x.ins >= 0:
            k = max(0, c.place(x.ins, x.note)[0] - 36 - (x.note + c.heights.get(x.ins, 0) - 12)) // 12
            out[x.tick:x.tick + x.len] = [k] * len(out[x.tick:x.tick + x.len])
    return s.hz, out


def one(n):
    try:
        s = Song(F.SRC / f"{n}.fur")
        c = Ngpc(s, n)
    except ValueError as e:
        return None, f"NOT CONVERTED: {e}"
    return c.write(), f"{len(c.new)} instruments, an octave up: {[s.ins[i].name for _, i, _ in c.moved]}" + (f", {c.warn}" if c.warn else "")


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("songs", nargs="*")
    ap.add_argument("--force", action="store_true")
    a = ap.parse_args()
    F.convert_all(one, a.songs or [f.stem for f in sorted(F.SRC.glob("*.fur")) if f.stem not in HAND], OUT, a.force)
