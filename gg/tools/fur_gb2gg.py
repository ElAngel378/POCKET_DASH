#!/usr/bin/env python3
"""Game Boy Furnace songs (.fur) -> Game Gear (SN76489) ones, to be edited by hand in Furnace.

    python gg/tools/fur_gb2gg.py                     every song of music/Furnace -> music/GameGear
    python gg/tools/fur_gb2gg.py Cycles "Stereo Madness"      only these
    python gg/tools/fur_gb2gg.py Cycles --force      also over a file that was edited by hand

A file edited in Furnace is never overwritten without --force (music/GameGear/converted.json knows
what this program wrote).

What is played is gg_from_gb.py's version (its v3 rules, tick by tick), written down as rows, notes
and instruments. Orders, rows and tempo are the GB song's; each GB note starts a row on the channels
that play it, a voice that takes over inside a row is a delayed one (EDxx). Slides, vibrato and most
arpeggios are in the instruments' macros, the rest are 00xy effects.

  1, 2, 3   squares. 3 is silent under the low bass: the noise channel takes its pitch
  4         bass: periodic noise (duty 2), sounds four octaves under the same note on 1-3
            drums: white noise (duty 1), C, C#, D = low, middle, high
            both: a drum, then the bass goes on, one instrument ("Snare+Bass")
"""
import argparse
import hashlib
import json
import math
import struct
import sys
import zlib
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import gg_from_gb as G  # noqa: E402
from furfile_gb import ARP, DUTY, PHASE, PITCH, VOL, Ins, Macro, Row, Song, fix  # noqa: E402

REPO = Path(__file__).resolve().parents[2]
SRC, OUT = REPO / "music" / "Furnace", REPO / "music" / "GameGear"
CLK = 3579545
NOTE_OFF = 180
MANY = 170                   # instruments; more: similar ones are merged


def heard(v, base):
    """(note, 0 = C-0; off pitch in 1/128 semitones) of a GB voice"""
    ch, hz = v[:2]
    n = 12 * math.log2(hz / 440) + 57
    r = round(n)
    f = base / hz                                        # the GB's period; off by one is in tune
    return r, 0 if abs(f - base / (440 * 2 ** ((r - 57) / 12))) <= 1.01 else round((n - r) * 16) * 8


def levels(stem, hz, n, starts):
    """gg_from_gb.furnace_levels, but a note's level never looks into the next note, and it only
    changes when it does by more than 1.5 dB"""
    import wave

    import numpy as np
    G.furnace_levels(SRC / f"{stem}.fur", hz, 1)         # renders it
    key = hashlib.sha256((SRC / f"{stem}.fur").read_bytes()).hexdigest()[:16] + "_l1"
    lv = np.zeros((n, 4))
    for ch in range(4):
        w = wave.open(str(G.RENDERS / f"{key}_c0{ch + 1}.wav"))
        sr, nc = w.getframerate(), w.getnchannels()
        x = np.frombuffer(w.readframes(w.getnframes()), "<i2").astype(float).reshape(-1, nc)
        spt = sr / hz
        win = int(max(spt, sr * (0.032 if ch == 2 else 0.016)))
        st = sorted(set(starts[ch])) + [n + 9]
        k, begin = 0, 0
        for t in range(n):
            while st[k] <= t:
                begin, k = st[k], k + 1
            a = int(t * spt)
            z = min(a + win, int(st[k] * spt))
            seg = x[max(min(a, z - win), int(begin * spt)):z]
            if len(seg):
                lv[t, ch] = (seg.max(0) - seg.min(0)).max()
    return lv


def steady(lv, starts):
    for ch in range(4):
        st = set(starts[ch])
        for t in range(1, len(lv)):
            a, b = lv[t - 1, ch], lv[t, ch]
            if t not in st and a >= .6 and b >= .6 and abs(20 * math.log10(b / a)) < 1.5:
                lv[t, ch] = a


def ticks(stem, song, rows):
    """gg_from_gb's state per tick: (tone, att, noise mode, pan, retrigger, source of each channel,
    their (note, off pitch))"""
    hz, n = song["hz"], song["ticks"]

    def model():
        return G.gba.PlayerModel(song["chunks"], song["entries"], song["waves"], hz, song["anticlick"]), G.gba.APU()
    m, apu = model()
    trig, starts = [], [list(r) for r in rows]           # (rows: ticks with a note in the song)
    for t in range(n):
        w = m.tick()
        for a, v in w:
            apu.write(a, v)
        for ch in range(4):
            b = 0x10 + 5 * ch
            if any(a == b + 4 and v & 0x80 for a, v in w):
                if ch != 2:                              # (the wave is triggered over and over)
                    starts[ch].append(t)
                if ch != 2 and sum(a == b + 2 for a, _ in w) <= 1:
                    trig.append((t, ch, apu.r[b + 2] >> 4))
        apu.advance(1 / hz)
    lv = levels(stem, hz, n, starts)
    lv /= G.calibrate(lv, trig)
    steady(lv, starts)
    m, apu = model()
    mapper, out = G.Mapper("noise", 3), []
    for t in range(n):
        hit = False
        for a, v in m.tick():
            hit |= a == 0x23 and bool(v & 0x80)
            apu.write(a, v)
        voices = G.gb_voices(apu, lv[t])
        st = mapper.tick(voices, hit)
        src, notes = [None] * 4, [None] * 4

        def note(v, k, add):
            m_ = G.wave_info(apu.r)[0] if v[0] == 2 else 1
            r, q = heard(v, 65536 * m_ if v[0] == 2 else 131072)
            r += 12 * (k == 2)
            while add and r < 33:                        # A-2, the squares' lowest
                r += 12
            return r - 24 if add else r + 24, q
        for s in range(3):
            if st[1][s] < 15:                            # the voice with this pitch, or its octave layer
                hit_ = next(((v, k) for k in (1, 2) for v in voices
                             if v[0] != 3 and G.period(G.octave_up(v[1] * k)) == st[0][s]), None)
                if hit_:
                    src[s], notes[s] = hit_[0][0], note(*hit_, True)
        if st[1][3] < 15:
            src[3] = 3 if st[2] != 3 else mapper.bass_ch
            if st[2] == 3:
                notes[3] = note(next(v for v in voices if v[0] == mapper.bass_ch), 1, False)
        out.append((*st, src, notes))
        apu.advance(1 / hz)
    return out


def shrink(vals, loops=True):
    """a macro from per-tick values: its constant tail cut, a repeating end as a loop"""
    vals = list(vals)
    while len(vals) > 1 and vals[-1] == vals[-2]:
        vals.pop()
    n = len(vals)
    if loops and n >= 6:
        for p in range(2, min(n // 2, 48) + 1):
            k = n
            while k > p and vals[k - 1] == vals[k - 1 - p]:
                k -= 1
            start = k - p
            if n - start >= max(2 * p, 6) and start + p < .7 * n:
                return Macro(vals[:start + p], loop=start)
    k = -(-n // 255)
    return Macro(vals[::k], speed=k)


class Part:
    """what a channel does from one row to the next one with a note"""

    def __init__(self, ch, tick, src, gb):
        self.ch, self.tick, self.src, self.gb = ch, tick, src, gb
        self.lv, self.pitch, self.mode, self.hits, self.srcs = [], [], [], [], []

    def close(self):
        """its note, volume, and the sound: per tick (level, semitones or fixed note, fine pitch, mode)"""
        whole = len(self.lv)
        while self.lv and not self.lv[-1]:
            self.lv.pop()
        n = len(self.lv)
        self.sounds = n > 0
        if not n:
            return
        self.vol = max(self.lv)
        tonal = [p for p, m, v in zip(self.pitch, self.mode, self.lv) if m in (None, 3) and v and p]
        white = [m & 3 for m, v in zip(self.mode, self.lv) if m is not None and m != 3 and v]
        self.note = tonal[0][0] if tonal else 38 - white[0]
        # an arpeggio effect of the GB song stays an effect
        self.fx = 0
        x, y = self.arp >> 4, self.arp & 15
        if self.arp and tonal and self.base is not None:
            base = min((k for k in {p[0] for p in tonal} if (k - self.base) % 12 == 0), default=None)
            if base is not None and all(p[0] - base in (0, x, y) for p in tonal):
                self.note, self.fx = base, self.arp
        self.sound, last = [], (0, 0, 2 if self.ch == 3 and tonal else 1)
        for v, p, m in zip(self.lv, self.pitch, self.mode):
            if v and p and (m is None or m == 3):
                last = (0 if self.fx else p[0] - self.note, p[1], 2 if m == 3 else 0)
            elif v:
                last = (fix(50 - (m & 3)), 0, 1) if m is not None else last
            self.sound.append((v and v + 15 - self.vol, *last))
        if n < whole:
            self.sound.append((0, *last))                # it ends before the next note
        self.beat = tuple(self.hits[:n])


def like(a, b, tol, fine):
    """the shorter sound is the start of the longer one"""
    if a.ch == 3 and a.beat != b.beat:
        return False
    for x, y in zip(a.sound, b.sound):
        if x[3] != y[3] or x[3] == 1 and x[1] != y[1]:
            return False
        if x[3] != 1 and abs((x[1] - y[1]) * 128 + x[2] - y[2]) > fine or abs(x[0] - y[0]) > tol + 2 * (not x[0] or not y[0]) \
                or (x[0] == 0) != (y[0] == 0) and tol < 3:
            return False
    return True


class Converter:
    def __init__(self, song, stem):
        self.s, self.new, self.warn = song, [], {}
        if song.subsongs:
            self.warn["further subsongs left out"] = song.subsongs
        self.play()
        if song.tempo[0] < song.tempo[1]:                # a virtual tempo under 1: the first row is a tick late
            self.seq = [(o, r, t + 1, n) for o, r, t, n in self.seq]
        self.state = ticks(stem, next(s for n, s in G.gba.songs(stem) if n == stem),
                           [[t for o, r, t, _ in self.seq if 0 <= song.rows[c][o][r].note < NOTE_OFF] for c in range(4)])
        self.out = [{} for _ in range(4)]
        parts = [self.parts(ch) for ch in range(4)]
        self.instruments([p for l in parts for p in l if p.sounds])
        for ch in range(4):
            self.rows(ch, parts[ch])
        self.finish()

    def play(self):
        """the rows in the order they play: (order, row, first tick, ticks)"""
        s, seen, o, r, t = self.s, set(), 0, 0, 0
        speed = [s.s1, s.s2]
        self.seq = []
        num, den = s.tempo if s.tempo[0] and s.tempo[1] else (1, 1)
        beats = 0                                        # ticks before the virtual tempo
        while o < s.olen and (o, r) not in seen:
            seen.add((o, r))
            jump, stop = None, False
            for c in range(4):
                for e, v in s.rows[c][o][r].fx:
                    if e == 0x0F and v:
                        speed = [v, v] if s.s1 == s.s2 else [speed[0], v]
                    elif e == 0x0B:
                        jump = (v, 0 if jump is None else jump[1])
                    elif e == 0x0D:
                        jump = (o + 1 if jump is None else jump[0], v)
                    elif e == 0xFF:
                        stop = True
            beats += speed[len(self.seq) & 1] * (s.timebase + 1)
            n = max(1, -(-(beats + 1) * den // num) + (-den // num) - t)
            self.seq.append((o, r, t, n))
            t += n
            if stop:
                break
            if jump:
                o, r = jump
            else:
                r += 1
                if r >= s.plen:
                    o, r = o + 1, 0
        self.ticks = t

    def parts(self, ch):
        s, out, was = self.s, [], None
        ins = [-1] * 4
        names, arps, bases = [None] * 4, [0] * 3, [None] * 3
        count, quiet = [0] * 4, 0                        # each channel's notes so far; ticks of silence
        for o, r, t, n in self.seq:
            fresh = [False] * 4
            for c in range(4):
                R = s.rows[c][o][r]
                ins[c] = R.ins if R.ins >= 0 else ins[c]
                if 0 <= R.note < NOTE_OFF:
                    fresh[c] = True
                    count[c] += 1
                    names[c] = s.ins[ins[c]].name or f"ins {ins[c]:02X}" if 0 <= ins[c] < len(s.ins) else "none"
            row = self.state[t:t + n]
            if not row:
                break
            arp = {c: next((v for e, v in s.rows[c][o][r].fx if e == 0), None) for c in range(3)}
            for c, v in arp.items():
                arps[c] = arps[c] if v is None else v
                k = s.rows[c][o][r].note
                bases[c] = k - 60 if 0 <= k < NOTE_OFF else bases[c]
            src = row[0][5][ch]
            new = not out or src is not None and (src, count[src]) != was or ch == 3 and any(q[4] for q in row) \
                or any(fresh[q[5][ch]] for q in row if q[5][ch] is not None) \
                or src in arp and arp[src] is not None and arp[src] != out[-1].arp
            busy = new                                   # one note a row
            for j, (tone, att, mode, pan, trig, from_, notes) in enumerate(row):
                c = from_[ch]
                if j and not busy and c is not None and ((c, count[c]) != was or quiet > 5):
                    new = busy = True                    # another voice takes over inside the row: a delayed note
                if new:
                    new = False
                    P = Part(ch, t + j, c, list(names))
                    out.append(P)
                    P.at, P.delay = (o, r), j
                    c = next((q[5][ch] for q in row[j:] if q[5][ch] not in (None, 3)), None)
                    P.arp, P.base = (arps[c], bases[c]) if c is not None else (0, None)
                    was = None
                P = out[-1]
                c = from_[ch]
                was, quiet = (was, quiet + 1) if c is None else ((c, count[c]), 0)
                P.lv.append(15 - att[ch])
                P.srcs.append(from_[ch])
                P.mode.append(mode if ch == 3 else None)
                P.pitch.append(notes[ch])
                P.hits.append(ch == 3 and trig and att[3] < 15)
                P.gb = list(names)
        for P in out:
            P.pan = next((self.state[P.tick + k][3] for k, v in enumerate(P.lv) if v), 0)
            P.close()
        return out

    def instruments(self, parts):
        """one instrument for all parts that sound the same"""
        for tol, fine in ((1, 8), (2, 16), (2, 24), (3, 24), (3, 32), (4, 32), (4, 48), (5, 64)):
            sets = {}
            for P in sorted(parts, key=lambda P: -len(P.sound)):
                l = sets.setdefault((P.ch == 3, P.sound[0][3]), [])
                for group in l:
                    if like(group[0], P, tol, fine):
                        group.append(P)
                        break
                else:
                    l.append([P])
            groups = [g for l in sets.values() for g in l]
            if len(groups) <= MANY:
                break
        self.exact = tol
        for g in groups:
            P, N = g[0], Ins()
            seen = []
            for k in P.srcs:
                if k is not None and k not in seen:
                    seen.append(k)
            N.name = "+".join(P.gb[k] or "?" for k in seen) or "?"
            if P.ch == 3 and seen and 3 not in seen:
                N.name += " (bass)"
            lv, arp, fine, duty = zip(*P.sound)
            N.macros[VOL] = shrink(list(lv) + [0] * (lv[-1] > 0), False)
            if any(arp):
                if set(duty) == {1} and len(set(arp)) == 1:
                    pass                                 # a drum with one noise rate: the note says it
                else:
                    N.macros[ARP] = shrink(arp)
            if any(fine):
                N.macros[PITCH] = shrink(fine)
            if P.ch == 3:
                N.macros[DUTY] = shrink(duty, False)
                if any(P.beat):
                    last = max(k for k, h in enumerate(P.beat) if h)
                    N.macros[PHASE] = Macro([int(h) for h in P.beat[:min(last + 1, 255)]])
            N.src = (1000 if P.ch == 3 and 3 in seen else 500 if P.ch == 3 else 0) + (seen[0] if seen else 0) * 50
            for q in g:
                q.ins = len(self.new)
            self.new.append(N)

    def rows(self, ch, parts):
        ins, vol, pan, arp, on = -1, 15, 3, 0, False
        for P in parts:
            R = Row()
            if P.sounds:
                R.note = 60 + P.note
                if P.ins != ins:
                    R.ins = ins = P.ins
                if P.vol != vol:
                    R.vol = vol = P.vol
                p = (P.pan >> (4 + ch) & 1) << 1 | P.pan >> ch & 1
                if p and p != pan:
                    R.fx.append((8, (0xF0 if p & 2 else 0) | (15 if p & 1 else 0)))
                    pan = p
                if P.fx != arp:
                    R.fx.append((0, P.fx))
                    arp = P.fx
                if P.delay:
                    R.fx.append((0xED, P.delay))
                on = True
            elif on:
                R.note, on = NOTE_OFF, False
            self.out[ch][P.at] = R
        for o, r, t, n in self.seq:                      # jumps, speeds and the end
            fx = []
            for c in range(4):
                fx += [q for q in self.s.rows[c][o][r].fx if q[0] in (0x0B, 0x0D, 0x0F, 0xFF) and q not in fx]
            if fx and ch == 0:
                R = self.out[0].setdefault((o, r), Row())
                R.fx = (R.fx + fx)[:8]

    # -------- the file

    def finish(self):
        s = self.s
        if len(self.new) > 256:
            raise ValueError(f"it needs {len(self.new)} instruments, Furnace allows 256")
        order = sorted(range(len(self.new)), key=lambda k: (self.new[k].src, k))
        place = {k: n for n, k in enumerate(order)}
        self.new = [self.new[k] for k in order]
        names = {}
        for I in self.new:                               # no two the same
            names[I.name] = names.get(I.name, 0) + 1
            if names[I.name] > 1:
                I.name += f" ({names[I.name]})"
        self.orders, self.pats, self.cols = [], {}, []
        for c in range(4):
            seen, line, cols = {}, [], 1
            for o in range(s.olen):
                rows = [self.out[c].get((o, r)) or Row() for r in range(s.plen)]
                key = tuple(R.key() for R in rows)
                if key not in seen:
                    seen[key] = len(seen)
                    self.pats[c, seen[key]] = rows
                    cols = max([cols] + [len(R.fx) for R in rows])
                line.append(seen[key])
            self.orders.append(line)
            self.cols.append(cols)
        done = set()
        for rows in self.pats.values():
            for R in rows:
                if R.ins >= 0 and id(R) not in done:
                    done.add(id(R))
                    R.ins = place[R.ins]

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
        struct.pack_into("<HHHI", head, 14, len(self.new), 0, 0, len(self.pats))
        n = len(self.new) + len(self.pats)
        mid = bytearray(s.mid)
        mid[-20 + 1] = 2                                 # linear pitch
        info = bytes(head) + b"\3" + s.chips[1:] + bytes(128) + bytes(mid)
        flag_at, ptr_at = 40 + 24 + 96, 40 + len(info)
        names = ("Square 1", "Square 2", "Square 3", "Bass + drums")
        info += bytes(4 * n) + b"".join(map(bytes, self.orders)) + bytes(self.cols) + b"\3" * 4 + bytes(4)
        info += b"".join(x.encode() + b"\0" for x in names) + b"\0" * 4 + s.comment.encode() + b"\0"
        info += s.tail.replace(b"Game Boy\0", b"Sega Game Gear\0", 1)
        block(b"INFO", info)
        adir_at = len(w) - 12                            # the info block ends with these pointers
        struct.pack_into("<I", w, flag_at, block(b"FLAG", b"chipType=3\n\0"))
        for k in range(3):
            at = block(b"ADIR", bytes(4))
            struct.pack_into("<I", w, adir_at + 4 * k, at)
        ptrs = []
        for I in self.new:
            b = struct.pack("<HH", s.ver, 0) + feature(b"NA", I.name.encode() + b"\0")
            if I.macros:
                b += feature(b"MA", b"\x08\0" + b"".join(m.pack(c) for c, m in sorted(I.macros.items()))
                             + b"\xff")
            ptrs.append(block(b"INS2", b + b"EN"))
        for (c, idx), rows in sorted(self.pats.items()):
            ptrs.append(block(b"PATN", struct.pack("<BBHB", 0, c, idx, 0) + self.pack_rows(rows)))
        struct.pack_into(f"<{n}I", w, ptr_at, *ptrs)
        return zlib.compress(bytes(w), 9)

    @staticmethod
    def pack_rows(rows):
        b, empty = bytearray(), 0
        for R in rows:
            fx = R.fx
            m = (R.note >= 0) | (R.ins >= 0) << 1 | (R.vol >= 0) << 2 | (24 if fx else 0) \
                | (len(fx) > 1) << 5 | (len(fx) > 4) << 6
            if not m:
                empty += 1
                continue
            while empty:
                k = min(empty, 129)
                b.append(128 | k - 2 if k > 1 else 0)
                empty -= k
            b.append(m)
            em = (1 << 2 * len(fx)) - 1
            if m & 32:
                b.append(em & 255)
            if m & 64:
                b.append(em >> 8)
            b += bytes(v for v in (R.note, R.ins, R.vol) if v >= 0)
            for e in fx:
                b += bytes(e)
        return bytes(b) + b"\xff"


def one(f):
    """(the converted file or None, what to say)"""
    try:
        s = Song(f)
        c = Converter(s, f.stem)
    except ValueError as e:
        return None, f"NOT CONVERTED: {e}"
    return c.write(), f"{len(s.ins)} -> {len(c.new)} instruments (tolerance {c.exact}), {len(c.pats)} patterns, " \
        f"{c.ticks / s.hz:.0f} s" + "".join(f"\n    {n} {w}" for w, n in c.warn.items())


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("songs", nargs="*", help="names (all without)")
    ap.add_argument("-o", "--out", default=str(OUT))
    ap.add_argument("--force", action="store_true", help="also over files edited by hand")
    a = ap.parse_args()
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    book = out / "converted.json"
    made = json.loads(book.read_text()) if book.exists() else {}
    todo, bad = [], 0
    for f in [SRC / f"{Path(n).stem}.fur" for n in a.songs] or sorted(SRC.glob("*.fur")):
        dst = out / f.name
        if dst.exists() and not a.force and hashlib.sha256(dst.read_bytes()).hexdigest() != made.get(f.name):
            print(f"{f.stem}: kept, it was edited by hand")
        else:
            todo.append(f)
    with ProcessPoolExecutor(6) as ex:
        for f, (data, text) in zip(todo, ex.map(one, todo)):
            print(f"{f.stem}: {text}")
            if data:
                (out / f.name).write_bytes(data)
                made[f.name] = hashlib.sha256(data).hexdigest()
            bad |= not data
    book.write_text(json.dumps(made, indent=1, sort_keys=True) + "\n")
    sys.exit(bad)


if __name__ == "__main__":
    main()
