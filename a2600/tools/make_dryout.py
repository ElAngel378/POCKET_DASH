#!/usr/bin/env python3
"""Make the first Atari 2600 versions of Dry Out from the Game Boy song: a2600/music/DryOut_<key>.fur

    python a2600/tools/make_dryout.py [--force]

Meant to be arranged further by hand in Furnace: a file that exists is never touched without --force.
Channel 1 plays the melody, channel 2 the bass with the drums inside its instruments ("Kick + bass": one
row starts both). Keys: the ones where the TIA's few pitches fit the song best (see tune()).
"""
import math
import struct
import sys
import zlib
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from furfile_gb import ARP, VOL, WAVE, Macro, Row, Song, fix

REPO = Path(__file__).resolve().parents[2]
SRC, OUT = REPO / "music" / "Furnace" / "DryOut.fur", REPO / "a2600" / "music"
TIA = 3579545 / 114
# key: semitones up from the GB song, cents of tuning, octaves of (arpeggio, lead, high lead)
KEYS = {"F": (0, -5, (0, -1, 0)), "D": (-3, -10, (1, 0, 0)), "B": (6, -5, (0, 0, -1))}

ARPG, ECHO, SYNTH, LEAD, HIGH, BASS, KICK, SNARE, HAT = range(9)


def drum(name, hits, tail):
    """hits: (waveform, AUDF, volume) per tick, then the bass at the volumes of tail"""
    n = len(hits)
    return name, {VOL: Macro([h[2] for h in hits] + tail), WAVE: Macro([h[0] for h in hits] + [1]),
                  ARP: Macro([fix(h[1]) for h in hits] + [0])}, n


SPEEDS = bytes([6, 6, 6, 6, 7, 6, 6, 6, 6, 7, 6, 6, 6, 6, 7, 6])
BODY = [9, 9, 9, 8, 8, 8, 8, 7, 7, 7, 7, 7, 6]
INS = [
    ("Arpeggio", {VOL: Macro([12, 12, 11, 10, 9, 8, 7]), WAVE: Macro([4])}),
    ("Arpeggio echo", {VOL: Macro([5, 5, 4, 4, 3, 3, 2]), WAVE: Macro([4])}),
    ("Synth", {VOL: Macro([10, 10, 10, 9, 9, 9, 8, 8, 8, 7, 7, 7, 6]), WAVE: Macro([4]),
               ARP: Macro([12, 0, 0], loop=0)}),
    ("Lead", {VOL: Macro([12, 13, 12, 12, 11, 11, 10, 10, 10, 9]), WAVE: Macro([4])}),
    ("Lead high", {VOL: Macro([10, 12, 12, 11, 11, 10, 10, 9, 9, 8, 8, 7, 7, 6]), WAVE: Macro([4]),
                   ARP: Macro([-12, 0])}),
    ("Bass", {VOL: Macro([10, 10] + BODY), WAVE: Macro([1])}),
    drum("Kick + bass", [(8, 12, 12), (12, 11, 15), (12, 24, 15), (6, 13, 15), (6, 19, 13)], BODY)[:2],
    drum("Snare + bass", [(8, 7, 14), (8, 4, 13), (12, 17, 12), (8, 6, 11), (8, 6, 8), (8, 6, 5)], BODY)[:2],
    drum("Hat + bass", [(8, 0, 6), (8, 1, 4)], BODY[2:])[:2],
]


def tune(note, cents, square):
    """the note, up an octave while the chip has nothing that low; and how far off it is, in cents"""
    while True:
        hz = 440 * 2 ** ((note - 57 + cents / 100) / 12)
        d = 15 if not square else 6 if note < 59 else 2
        n = round(TIA / d / hz)
        if hz > TIA / d / 32 * .985:
            n = min(32, max(1, n))
            return note, 1200 * math.log2(TIA / d / n / hz)
        note += 12


class Maker:
    title, ins, speeds = "Dry Out ({})", INS, SPEEDS     # (make_stereomadness.py has its own)

    def __init__(self, s, key):
        self.s, self.key = s, key
        self.semi, self.cents, self.octs = KEYS[key]
        self.off = {}
        self.pats, self.orders = {}, [[], []]
        for o in range(s.olen):
            for ch, rows in enumerate((self.melody(o), self.low(o))):
                same = next((i for (c, i), p in self.pats.items()
                             if c == ch and [r.key() for r in p] == [r.key() for r in rows]), None)
                if same is None:
                    same = sum(c == ch for c, _ in self.pats)
                    self.pats[ch, same] = rows
                self.orders[ch].append(same)

    def note(self, n, square=True, part=""):
        n, e = tune(n + self.semi, self.cents, square)
        self.off.setdefault(part, []).append(e)
        return n + 60

    def put(self, row, n, ins, vol, part, square=True):
        row.note, row.ins, row.vol = self.note(n, square, part), ins, vol

    def melody(self, o):
        g, rows = self.s.rows, [Row() for _ in range(64)]
        arp, lead, high = (12 * k for k in self.octs)
        if o in (0, 1, 2, 3, 7, 8):                      # arpeggio; from order 7 on with the synth in between
            src = g[0][o] if o < 4 else g[1][o]
            for R, r in zip(rows, src):
                if r.note < 0:
                    continue
                n = r.note - 60
                if r.ins in (30, 33, 38, 39):
                    self.put(R, n + arp, SYNTH, 12 if r.vol > 5 else 5, "synth")
                elif r.ins in (7, 37) and 0 <= r.vol < 9:
                    self.put(R, n + arp, ECHO, 15, "arpeggio")
                else:
                    self.put(R, n + arp, ARPG, 15, "arpeggio")
        elif o in (4, 5, 6):
            for R, r in zip(rows, g[1][o]):
                if r.note >= 0:
                    self.put(R, r.note - 60 + arp, SYNTH, min(15, r.vol + 4), "synth")
            if o == 4:
                rows[16].note = 180
        elif o in (9, 10):
            for R, r in zip(rows, g[2][o]):
                if r.note >= 0:
                    self.put(R, r.note - 60 + lead, LEAD, 15, "lead")
        elif o in (11, 12):
            quiet = False
            for R, r, a in zip(rows, g[2][o], g[1][o]):
                if r.note >= 0:
                    quiet = r.vol == 0
                    if not quiet:
                        self.put(R, r.note - 60 + high, HIGH, 15, "high lead")
                if quiet and a.note >= 0 and a.ins not in (30, 33, 38, 39):
                    self.put(R, a.note - 60 + arp, ARPG, 10, "arpeggio")   # fills the lead's gap
        else:
            self.put(rows[0], g[2][o][0].note - 60 + high, HIGH, 15, "high lead")
            rows[8].note = 180
        return rows

    def low(self, o):
        g, rows = self.s.rows, [Row() for _ in range(64)]
        root = None
        for i, (R, b, d) in enumerate(zip(rows, g[2][o] if o not in (9, 10, 11, 12) else g[0][o], g[3][o])):
            start = None
            if o in (4, 13):
                continue
            wave = o not in (9, 10, 11, 12)
            if b.note >= 0 and (b.vol != 0):
                n = b.note - 60 - (12 if wave else 0)
                if wave and n >= 36 or not wave and (b.ins in (20, 22, 28, 35)):
                    if wave and b.ins == 21 and abs(tune(n + self.semi, self.cents, False)[1]) < 35:
                        start = n                        # the octave jump at the end of a bar
                elif b.ins not in (26, 27, 32):
                    root = start = n
            hit = None
            if d.note >= 0 and d.ins not in (6, 11, 12):
                hit = KICK if d.ins in (16, 34) else HAT if d.ins in (15, 29) else SNARE
            if o == 1 and i >= 32 and i % 4 == 0:        # (the GB has a rising noise here)
                hit = HAT
            if o == 9 and i == 0 or o == 5 and i == 0:
                hit = SNARE
            if hit is not None or start is not None:
                self.put(R, start if start is not None else root, BASS if hit is None else hit, 15, "bass", False)
        if o in (4, 13):
            r0 = g[2][3][0].note - 72
            self.put(rows[0], r0, SNARE if o == 13 else KICK, 15, "bass", False)
            for i, v in ((4, 11), (8, 7), (12, 4)) if o == 4 else ():
                self.put(rows[i], r0, KICK, v, "bass", False)
            rows[15 if o == 4 else 8].note = 180
        return rows

    def write(self):
        s = self.s
        w = bytearray(b"-Furnace module-" + struct.pack("<HHIII", s.ver, 0, 32, 0, 0))

        def block(magic, body):
            at = len(w)
            w.extend(magic + struct.pack("<I", len(body)) + body)
            return at

        def feature(code, body):
            return code + struct.pack("<H", len(body)) + body

        head = bytearray(s.head)
        struct.pack_into("<f", head, 4, 3579545 / 228 / 262)
        struct.pack_into("<HHHI", head, 14, len(self.ins), 0, 0, len(self.pats))
        n = len(self.ins) + len(self.pats)
        name = self.title.format(self.key).encode() + b"\0\0"
        mid = name + struct.pack("<f", 440 * 2 ** (self.cents / 1200)) + s.mid[-20:]
        info = bytes(head) + b"\x84" + s.chips[1:] + bytes(128) + mid
        flag_at, ptr_at = 40 + 24 + 96, 40 + len(info)
        info += bytes(4 * n) + b"".join(map(bytes, self.orders)) + b"\1\1" + b"\3" * 2 + bytes(2)
        info += b"Melody\0Bass + drums\0" + b"\0" * 2 + b"\0"
        tail = bytearray(s.tail.replace(b"Game Boy\0", b"Atari 2600\0", 1))
        assert tail[-30] in (1, 2) and tail[-13] == 0    # speed pattern (length + 16), no grooves, 3 pointers
        tail[-30:-13] = bytes([16]) + self.speeds             # 145.3 bpm (the GB: 145.0), every bar the same
        tail[34:36] = tail[32:34]                        # virtual tempo: as it is, the speeds do it
        block(b"INFO", info + tail)
        adir_at = len(w) - 12
        struct.pack_into("<I", w, flag_at, block(b"FLAG", b"clockSel=0\nmixingType=0\nsoftwarePitch=false\n\0"))
        for k in range(3):
            struct.pack_into("<I", w, adir_at + 4 * k, block(b"ADIR", bytes(4)))
        ptrs = []
        for iname, macros in self.ins:
            b = struct.pack("<HH", s.ver, 8) + feature(b"NA", iname.encode() + b"\0")
            b += feature(b"MA", b"\x08\0" + b"".join(m.pack(c) for c, m in sorted(macros.items())) + b"\xff")
            ptrs.append(block(b"INS2", b + b"EN"))
        for (c, idx), rows in sorted(self.pats.items()):
            ptrs.append(block(b"PATN", struct.pack("<BBHB", 0, c, idx, 0) + pack_rows(rows)))
        struct.pack_into(f"<{n}I", w, ptr_at, *ptrs)
        return zlib.compress(bytes(w), 9)


def pack_rows(rows):
    b, empty = bytearray(), 0
    for R in rows:
        m = (R.note >= 0) | (R.ins >= 0) << 1 | (R.vol >= 0) << 2 | (24 if R.fx else 0)      # one effect a row
        if not m:
            empty += 1
            continue
        while empty:
            k = min(empty, 129)
            b.append(128 | k - 2 if k > 1 else 0)
            empty -= k
        b.append(m)
        b += bytes(v for v in (R.note, R.ins, R.vol) if v >= 0) + bytes(R.fx[0] if R.fx else ())
    return bytes(b) + b"\xff"


def main():
    s = Song(SRC)
    OUT.mkdir(parents=True, exist_ok=True)
    for key in KEYS:
        f = OUT / f"DryOut_{key}.fur"
        if f.exists() and "--force" not in sys.argv:
            print(f"{f.name}: kept (--force makes it again)")
            continue
        m = Maker(s, key)
        f.write_bytes(m.write())
        print(f.name, {p: f"{math.sqrt(sum(e * e for e in v) / len(v)):.0f} cents, worst {max(v, key=abs):.0f}"
                       for p, v in m.off.items()})


if __name__ == "__main__":
    main()
