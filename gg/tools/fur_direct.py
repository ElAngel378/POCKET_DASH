#!/usr/bin/env python3
"""Copy Game Boy Furnace songs (.fur) to the Game Gear channel by channel, to be arranged by hand.

    python gg/tools/fur_direct.py [songs] [-o dir] [--force]

Writes music/GameGear/, which the game plays; a file that was edited is kept (converted.json knows).
Pulse 1, pulse 2, wave and noise become square 1, 2, 3 and the noise channel. Orders, rows, notes, tempo
and effects stay as they are; nothing changes channel. What the chip does differently:

  duty, waves    -> plain squares (their macros and effects are dropped)
  low notes      -> the squares end at A-2 (110 Hz): an instrument that is mostly lower is moved up an
                    octave, and single notes that are still too low go up alone
  volume         -> 2 dB a step instead of linear: columns, macros and slides are mapped
  loud bass      -> on square 3 at most a step (2 dB) louder than the louder one of squares 1 and 2 is on
                    average, and never full: a whole instrument gets quieter, its fades stay
  GB envelopes   -> a volume macro; another one ("v8") only for start volumes it does not fit
  sweep          -> a pitch macro per note
  noise          -> the closest of the three rates (note C, C#, D = low, middle, high)

  equal notes    -> two squares on the same note can cancel out: square 1 is tuned 2 steps up and square 3 2
                    steps down (E5xx in the first row)

Periodic (low) bass is never used: that is for the hand.
"""
import argparse
import math
from collections import Counter
from pathlib import Path

import numpy as np

import fur_gb2gg as F
import gg_from_gb as G
from furfile_gb import (ARP, DUTY, PANL, PHASE, PITCH, VOL, Ins, Macro, MacroSim, Row, Song, fix, fixed, flat_macro,
                        seq_macro)

NOTE_OFF, REL, MREL = 180, 181, 182
SV = [0] + [round(15 + 10 * math.log10(v / 15)) for v in range(1, 16)]      # GB volume -> 2 dB steps
WV = [0, 9, 12, 15]                                      # the wave channel's 0, 25, 50, 100 %
BASS_OVER = 1                                            # the bass: so many 2 dB steps over the melody at most
LOWEST = 33                                              # A-2 (0 = C-0), the squares' lowest note
NOISE_TAB = [0] + [s << 4 | d for s in range(15, -1, -1) for d in (7, 6, 5, 4)] + [3, 2, 1, 0]


def noise_rate(pos):
    v = NOISE_TAB[pos] if pos < len(NOISE_TAB) else 0
    return 524288 / ((v & 7) or 0.5) / 2 ** ((v >> 4) + 1)


class Note:
    """a note-on of one channel"""

    def __init__(self, tick, ins, note, vol, null, sweep):
        self.tick, self.ins, self.note, self.vol, self.null = tick, ins, note, vol, null
        self.len, self.release, self.vols, self.sweep, self.duty = 0, None, [], sweep, 0


class Direct(F.Converter):
    def __init__(self, song, stem):
        self.s, self.stem = song, stem
        self.lin = song.linear == 2
        self.linear = song.linear
        self.new, self.keys, self.warn = [], {}, {}
        self.offs = {}                                   # per wave instrument: its drawing's loudness
        if song.subsongs:
            self.warn["further subsongs left out"] = song.subsongs
        self.play()
        self.heights = self.wave_heights()
        self.out = [self.channel(c) for c in range(4)]
        self.finish()

    def wave_heights(self):
        """per wave instrument, from what the GB player does: how many semitones above its note it is
        heard (two waves in a drawing, or nearly: 12), and how loud its drawing is after so many ticks
        (in 2 dB steps under a full square)"""
        song = next(s for n, s in G.gba.songs(self.stem) if n == self.stem)
        m = G.gba.PlayerModel(song["chunks"], song["entries"], song["waves"], song["hz"], song["anticlick"])
        apu, power, loud, ins = G.gba.APU(), {}, {}, self.wave_ins()
        on = {t for o, r, t, _ in self.seq if 0 <= self.s.rows[2][o][r].note < NOTE_OFF}
        turn = np.exp(-2j * np.pi * np.outer(np.arange(1, 17), np.arange(32)) / 32)
        age = 0
        for t in range(min(song["ticks"], len(ins))):
            for a, v in m.tick():
                apu.write(a, v)
            age = 0 if t in on else age + 1
            if apu.r[0x1C] >> 5 & 3:
                w = np.array([v for b in apu.r[0x30:0x40] for v in (b >> 4, b & 15)], float)
                e = abs(turn @ (w - w.mean())) ** 2
                power[ins[t]] = power.get(ins[t], 0) + e
                loud.setdefault(ins[t], {}).setdefault(age, []).append(w.std() / 7.5)
            apu.advance(1 / song["hz"])
        heights = {}
        for i, e in power.items():
            k = next((k for k in (8, 6, 4, 3, 2) if e[k - 1::k].sum() >= (.75 if k in (2, 4, 8) else .9) * e.sum() > 0), 1)
            heights[i] = round(12 * math.log2(k))
            self.even = getattr(self, "even", {}) | {i: round(e[1::2].sum() / max(e.sum(), 1), 2)}
        self.drawn = {}
        for i, by in loud.items():
            out, last = [], None
            for t in range(max(by) + 1):
                if t in by:
                    x = 10 * math.log10(max(.03, sum(by[t]) / len(by[t])))
                    last = round(x) if last is None or abs(x - last) > .8 else last
                out.append(last)
            first = next(v for v in out if v is not None)
            out = [first if v is None else v for v in out]
            if max(out) - min(out) < 2:                  # as good as constant
                out = [Counter(out).most_common(1)[0][0]]
            self.drawn[i] = out
        return heights

    def scan(self, c):
        """the channel's note-ons with their volumes, and per row: (its note-on or None, volume at
        its start, at its end, does it slide, tick of a DCxx mute)"""
        s = self.s
        ins, changed = -1, True
        v, cv, slide = 15 << 8, 15, 0                    # engine volume (8.8), chip volume
        keyon, in_porta, hard = False, False, True       # hard: the last note had a hardware envelope
        porta, pitch = None, 0                           # [target, speed]
        cur, sweep = None, 0
        info, notes = [], []

        def period(n):
            return n * 128 if self.lin else 131072 / 440 / 2 ** ((n - 57) / 12)

        for o, r, t, n in self.seq:
            row = s.rows[c][o][r]
            fresh = swapped = False
            if 0 <= row.ins < len(s.ins) and row.ins != ins:
                ins, changed, swapped = row.ins, True, True
                if c != 2 and not s.ins[ins].soft:
                    cv = s.ins[ins].env_vol
            I = s.ins[ins] if ins >= 0 else Ins()
            if row.note == NOTE_OFF:
                keyon = False
                if cur:
                    cur.len, cur = t - cur.tick, None
            elif row.note in (REL, MREL):
                keyon = keyon and row.note == MREL
                if cur and cur.release is None:
                    cur.release = t - cur.tick
            if row.vol >= 0:
                cv, fresh = min(row.vol, 15), hard       # after a soft one the instrument's own wins
                v = cv << 8
            do = 0 <= row.note < NOTE_OFF
            note = row.note - 60 if do else None
            called = False
            cut = mute = None
            for e, x in row.fx:
                if e in (0x0A, 0xFA):
                    slide = (-(x & 15) if x & 15 else x >> 4) * (64 if e == 0x0A else 256)
                elif e in (0xF3, 0xF4):
                    slide = x if e == 0xF3 else -x
                elif e == 0x03:
                    called = in_porta = x > 0
                    porta = [None, x] if x else None
                    if x and keyon:
                        do = False
                elif e in (0x01, 0x02):
                    in_porta, porta = False, None
                elif e == 0xEC and x:
                    cut = x
                elif e == 0xDC and x:
                    mute = x
                elif e == 0x13 and c == 0:
                    sweep = sweep & 8 | x & 0x77
                elif e == 0x14 and c == 0:
                    sweep = sweep & 0x77 | (x & 1) << 3
            if note is not None and in_porta and porta:
                porta[0] = period(note)
            null = swapped and (in_porta or called)
            on = do and not (in_porta and keyon)
            if on or null:
                if cur:
                    cur.len = t - cur.tick
                if (changed or I.always) and not I.soft and not fresh and c != 2:
                    cv = I.env_vol
                hard = not I.soft
                if note is None:
                    note = notes[-1].note if notes else 0
                cur = Note(t, ins, note, cv, not on, sweep)
                notes.append(cur)
                changed = False
                if on:
                    pitch = period(note)
                if c == 0:
                    for cmd, x in I.hw:
                        sweep = x & 127 if cmd == 1 else sweep
            keyon = keyon or do
            start = cv
            moved = slide != 0
            for k in range(n):
                if slide:
                    v = (v & 255 | cv << 8) + slide
                    if not 0 <= v <= 0xFFF:
                        v, slide = min(max(v, 0), 0xFFF), 0
                    cv = v >> 8
                if porta and porta[0] is not None:
                    d, step = porta[0] - pitch, porta[1] * (4 if self.lin else 1)
                    if abs(d) <= step:
                        pitch, porta, in_porta = porta[0], None, False
                    else:
                        pitch += step if d > 0 else -step
                if cur:
                    cur.vols.append(cv)
                    if cut == k:
                        cur.len, cur = t + k - cur.tick, None
                if mute == k:
                    v = cv = 0
            info.append((notes[-1] if on or null else None, start, cv, moved, mute))
        if cur:
            cur.len = self.ticks - cur.tick
        for x in notes:
            x.vols = x.vols[:max(x.len, 1)]
        return notes, info

    def envelope(self, I, vol, n, sweep):
        """per tick: the GB's envelope volume and sweep register, for an instrument's hardware
        envelope and hardware sequence"""
        hz, lv, sw = self.s.hz, [], []
        start, up, slen, length, t0 = vol, I.env_dir, I.env_len, I.sound_len, 0
        pos = delay = 0
        ph = MacroSim(I.macros[PHASE]) if PHASE in I.macros else None
        for t in range(n):
            if ph and ph.tick() == 1:
                t0 = t
            delay -= 1
            if delay <= 0:
                delay = count = 0
                while pos < len(I.hw) and count < 4:
                    cmd, x = I.hw[pos]
                    leave = False
                    if cmd == 0:
                        slen, up, start, length, t0 = x & 7, x >> 3 & 1, x >> 4 & 15, x >> 8, t
                    elif cmd == 1:
                        sweep = x & 127
                    elif cmd == 2:
                        delay, leave = x + 1, True
                    elif cmd == 3:
                        pos, leave = pos - 1, True
                    elif cmd == 4:
                        pos = x - 1
                    pos += 1
                    if leave:
                        break
                    count += 1
            sec = (t - t0 + 0.5) / hz
            k = int(sec * 64 / slen) if slen else 0
            v = min(15, start + k) if up else max(0, start - k)
            lv.append(0 if length < 63 and sec > (length + 1) / 256 else v)
            sw.append(sweep)
        return lv, sw

    def sweep_pitch(self, note, sw, i):
        """a GB frequency sweep as pitch macro values, and the tick it silences the channel"""
        if not any(x & 7 and x >> 4 & 7 for x in sw):
            return None, None
        f0 = 440 * 2 ** ((note - 57) / 12)
        x, acc, out, dead = 2048 - 131072 / f0, 0.0, [], None
        for t, r in enumerate(sw):
            fs = [131072 / (2048 - x)]
            if r & 7 and r >> 4 & 7 and dead is None:
                acc += 128 / self.s.hz / (r >> 4 & 7)
                while acc >= 1:
                    acc -= 1
                    d = int(x) >> (r & 7)
                    if not r & 8 and x + d + (int(x + d) >> (r & 7)) > 2047:
                        dead = t + 1
                        break
                    x += -d if r & 8 else d
                    fs.append(131072 / (2048 - x))
            f = sum(fs) / len(fs)                        # its average during the tick
            out.append(round(1536 * math.log2(f / f0)) if self.lin
                       else round(self.scale(0, i) * 131072 * (1 / f0 - 1 / f)))
        return out, dead

    # -------- instruments

    def instrument(self, key, make):
        """instruments that came out the same are one"""
        if key not in self.keys:
            N = make()
            N.src = key[1]
            same = (key[1], tuple(sorted((c, m.pack(c)) for c, m in N.macros.items())))
            if same not in self.keys:
                self.keys[same] = len(self.new)
                self.new.append(N)
            self.keys[key] = self.keys[same]
        return self.keys[key]

    def scale(self, c, i=None):
        """Game Gear periods per GB period, for songs without linear pitch: an octave up halves them"""
        if self.lin:
            return 1
        up = self.shift.get(i, 0) + 12 * (c == 2)
        return F.CLK / 32 / 131072 * (2 if c == 2 else 1) / 2 ** (up / 12)

    def find_kicks(self, notes):
        """kicks and toms: they fall, and may end at the lowest note"""
        self.kicks, self.lands = set(), {}
        for i in {x.ins for x in notes if x.ins >= 0}:
            I, mine = self.s.ins[i], [x for x in notes if x.ins == i]
            m = I.macros.get(ARP)
            vals = [fixed(v) for v in m.vals] if m and not m.type else []
            rel = [v for _, v in vals]
            if any(cmd == 1 and x & 7 and x >> 4 & 7 for cmd, x in I.hw):
                self.kicks.add(i)
            elif len(set(rel[:8])) > 3 and rel[:4] == sorted(rel[:4], reverse=True):
                held = sum(x.len > len(rel) + 3 for x in mine) > .5 * len(mine)
                if len({x.note for x in mine}) > 2 and held and not vals[-1][0]:
                    self.lands[i] = rel[-1]              # a kick that goes on as a bass note
                else:
                    self.kicks.add(i)

    def shifts(self, c, notes):
        """per instrument: from the GB's note to the Game Gear's"""
        notes = [x for x in notes if x.ins >= 0]
        self.find_kicks(notes)
        up, self.dip, lows = {}, {}, {}
        for i in {x.ins for x in notes}:
            up[i] = self.heights.get(i, 0) - 12 if c == 2 else 0
            m = self.s.ins[i].macros.get(ARP)
            self.dip[i] = self.lands.get(i, 0)           # how far its macro goes under the note for long
            if m and not m.type and i not in self.kicks and i not in self.lands:
                sim, val, seen = MacroSim(m), (False, 0), []
                for _ in range(16):
                    got = sim.tick()
                    val = val if got is None else fixed(got)
                    seen.append(0 if val[0] else val[1])
                self.dip[i] = min(v for v in seen if seen.count(v) >= 4)
        end = {}                                         # a kick that plays a melody must not end on one note
        for i in self.kicks:
            m = self.s.ins[i].macros.get(ARP)
            if m and not m.type and len({x.note for x in notes if x.ins == i}) > 2 and not fixed(m.vals[-1])[0]:
                end[i] = min(0, fixed(m.vals[-1])[1])
        for x in notes:
            lows.setdefault(x.ins, []).append(x.note + up[x.ins] + end.get(x.ins, self.dip[x.ins]))
        mid = {i: sorted(k)[len(k) // 2] for i, k in lows.items()}
        turns = Counter(tuple(sorted((a.ins, b.ins))) for a, b in zip(notes, notes[1:]) if a.ins != b.ins)
        line = {i: {i} for i in lows}                    # instruments that share a line move together
        for (a, b), k in turns.items():
            if k >= min(20, len(lows[a]), len(lows[b])) and abs(mid[a] - mid[b]) <= 7 and not {a, b} & self.kicks:
                both = line[a] | line[b]
                for i in both:
                    line[i] = both
        out = {}
        for i in lows:                                   # one octave, if most of its notes are too low
            k = sorted(v for q in line[i] for v in lows[q])
            move = 12 * (k[len(k) // 2] < LOWEST)
            out[i] = up[i] + move
            if move:
                self.moved.append((c, i, 1))
        self.shift, self.flat = out, set()               # short octave dips that the chip can't play
        for i in lows:
            k = sorted(self.place(i, x.note)[0] - 36 for x in notes if x.ins == i)
            if i not in self.kicks and k[len(k) // 2] - 12 < LOWEST:
                self.flat.add(i)
        return out

    def melody(self):
        """how loud squares 1 and 2 are while they sound, the louder one (volume column, 15 = full)"""
        both = []
        for c in (0, 1):
            by = Counter()
            for x in self.scan(c)[0]:
                if x.ins < 0 or x.len < 1:
                    continue
                I, n = self.s.ins[x.ins], min(x.len, 400)
                if I.soft:
                    m = I.macros.get(VOL)
                    sim, val, lv = m and MacroSim(flat_macro(m) if m.type else m, True), 15, []
                    for v in x.vols[:n]:
                        got = sim.tick() if sim else None
                        val = val if got is None else got
                        lv.append(round(v * min(max(val, 0), 15) / 15))
                else:
                    lv = self.envelope(I, x.vol, n, x.sweep)[0]
                by.update(SV[v] - 2 for v in lv if SV[v] > 2)
            if sum(by.values()) > .1 * self.ticks:       # (2 dB a step)
                both.append(5 * math.log10(sum(k * 10 ** (v / 5) for v, k in by.items()) / sum(by.values())))
        return max(both, default=15)

    def limits(self, notes):
        """per bass instrument (mostly under G#3 on the GB): how many steps it is too loud"""
        top = min(13, round(self.melody()) + BASS_OVER)
        out, self.bass = {}, []
        for i in {x.ins for x in notes if x.ins >= 0}:
            mine = [x for x in notes if x.ins == i]
            if sorted(x.note for x in mine)[len(mine) // 2] - 12 > 43:
                continue
            m = self.s.ins[i].macros.get(VOL) if self.s.ins[i].soft else None
            f = m and (flat_macro(m) if m.type else m)
            peak = max(WV[min(max(v, 0), 15) >> 2] for v in f.vals) if f else 15
            loud = max(WV[x.vol >> 2] for x in mine) + max(self.drawn.get(i, [0])[:8]) + peak - 15
            out[i] = min(3, max(0, loud - top))          # (6 dB at most: it must stay audible)
            self.bass.append((i, 15 - loud, 15 - top))
        return out

    def place(self, i, note):
        """where a GB note plays: (file note, octaves it went up alone because it was still too low)"""
        note += self.shift.get(i, 0)
        alone = 0
        while i not in self.kicks and note + self.dip.get(i, 0) + 12 * alone < LOWEST:
            alone += 1
        return note + 12 * alone + 36, alone

    def base(self, c, i, suffix=""):
        """the instrument without what depends on the note or volume"""
        I, N, k = self.s.ins[i], Ins(), self.scale(c, i) if c != 3 else 1
        N.name = (I.name or f"ins {i:02X}") + suffix
        for code, m in I.macros.items():
            if code == ARP and c != 3:
                N.macros[ARP] = m if m.type else m.copy(
                    [fix(fixed(v)[1] + self.shift[i] - 24) if fixed(v)[0]
                     else 0 if i in self.flat and v < 0 and v % 12 == 0 and v < self.dip[i] else v for v in m.vals])
            elif code == PITCH and c != 3:
                N.macros[PITCH] = m if self.lin or m.type else m.copy([round(v * k) for v in m.vals])
            elif code == PANL:
                N.macros[PANL] = m
        if I.soft and VOL in I.macros:
            m = I.macros[VOL] if not I.macros[VOL].type else flat_macro(I.macros[VOL])
            N.macros[VOL] = m.copy([SV[min(max(v, 0), 15)] for v in m.vals])
        return N

    def pick(self, c, x):
        """a note-on's (instrument, note, volume column)"""
        if x.ins < 0:
            return self.instrument(("none", 0), Ins), x.note + 36, SV[x.vol]
        if c == 3:
            return self.pick_noise(x)
        i, I, n = x.ins, self.s.ins[x.ins], self.longest[x.ins]
        note, _ = self.place(i, x.note)
        if c == 2:
            m = I.macros.get(VOL) if I.soft else None
            drawn = self.drawn.get(i, [0])

            def wave():
                N = self.base(c, i)
                f = m and (flat_macro(m) if m.type else m)
                if len(drawn) > 1 and (not f or f.rel == 255):       # the drawing fades: so does the volume
                    sim, val, out = f and MacroSim(f, True), 15, []
                    for t in range(min(n, len(drawn))):
                        got = sim.tick() if sim else None
                        val = val if got is None else got
                        w = WV[min(max(val, 0), 15) >> 2]
                        out.append(w and max(1, w + drawn[t]))
                    self.offs[i] = off = max(out) - 15
                    N.macros[VOL] = seq_macro([v and v - off for v in out])
                else:
                    self.offs[i] = round(sum(drawn) / len(drawn))
                    if f:
                        N.macros[VOL] = f.copy([WV[min(max(v, 0), 15) >> 2] for v in f.vals])
                return N
            return self.instrument(("wave", i), wave), note, WV[x.vol >> 2]
        lv, sw = self.envelope(I, x.vol, n, x.sweep)
        bend, dead = self.sweep_pitch(x.note, sw, i) if c == 0 else (None, None)
        still = I.soft or len(set(lv)) == 1
        fit = None if still else self.fits[i, x.vol]

        def make():
            N = self.base(c, i, "" if still or fit == self.main[i] else f" v{fit}")
            if not still:
                e, _ = self.envelope(I, fit, n, 0)
                N.macros[VOL] = self.fade([0 if dead and t >= dead else v for t, v in enumerate(e)])
            if bend is not None:
                N.name += f" n{x.note}" if len(self.swept[i]) > 1 else ""
                own = I.macros.get(PITCH)
                sim, val, out = own and MacroSim(own), 0, []
                for b in bend:
                    got = sim.tick() if sim else None
                    if got is not None:
                        val = val + got if own.mode else got
                    out.append(b + round(val * self.scale(c, i)))
                N.macros[PITCH] = seq_macro(out)
            return N
        key = ("env", i, fit, x.sweep if bend is not None else 0, None if bend is None else x.note)
        return self.instrument(key, make), note, SV[x.vol if I.soft else max(lv)]

    @staticmethod
    def fade(lv):
        """a volume macro with its peak at 15: the volume column says how loud that is"""
        top = max(max(SV[v] for v in lv), 1)
        return seq_macro([SV[v] and max(0, min(15, SV[v] + 15 - top)) for v in lv])

    def envelopes(self, notes):
        """which start volumes can share one volume macro: {(instrument, volume): volume of its macro}"""
        count = {}
        for x in notes:
            if x.ins >= 0 and not self.s.ins[x.ins].soft:
                count.setdefault(x.ins, Counter())[x.vol] += 1
        self.fits, self.main = {}, {}
        for i, vols in count.items():
            I, made = self.s.ins[i], []
            self.main[i] = vols.most_common(1)[0][0]
            n = max(x.len for x in notes if x.ins == i)
            for v, _ in vols.most_common():
                lv = [SV[a] for a in self.envelope(I, v, n, 0)[0]]
                best = None
                for u in made:
                    mac = MacroSim(self.fade(self.envelope(I, u, n, 0)[0]), True)
                    e = [abs(max(0, mac.tick() + max(lv) - 15) - a) for a in lv]
                    heard = [d for d, a in zip(e, lv) if a > 3] or [0]
                    err = sum(heard) / len(heard)
                    if err <= 2 and (best is None or err < best[0]):
                        best = err, u
                self.fits[i, v] = best[1] if best else v
                if not best:
                    made.append(v)

    def pick_noise(self, x):
        I, n = self.s.ins[x.ins], self.longest[x.ins]
        arp, pit, dut = (MacroSim(I.macros[k]) if k in I.macros else None for k in (ARP, PITCH, DUTY))
        base, p2, notes, rates = x.note, 0, [], []
        for t in range(n):
            if arp and (v := arp.tick()) is not None:
                f, a = fixed(v)
                base = min(max(a + 24 if f else x.note + a, 0), 255)
            if pit and (v := pit.tick()) is not None:
                p2 = p2 + v if I.macros[PITCH].mode else v
            rate = noise_rate(min(max(base + p2, 0), 255))
            rates.append(rate)
            notes.append(2 - min(range(3), key=lambda k: abs(math.log(G.NOISE_PRESETS[k] / rate))))
        lv, _ = self.envelope(I, x.vol, n, 0)
        still = I.soft or len(set(lv)) == 1
        fit = None if still else self.fits[x.ins, x.vol]
        # noise far above what can be heard is quieter
        cut = min(4, max(0, round(5 * math.log10(sorted(rates[:6])[len(rates[:6]) // 2] / 40000))))

        def make():
            N = self.base(3, x.ins, "" if still or fit == self.main[x.ins] else f" v{fit}")
            if not still:
                N.macros[VOL] = self.fade(self.envelope(I, fit, n, 0)[0])
            if len(set(notes)) > 1:
                N.macros[ARP] = seq_macro([a - notes[0] for a in notes])
            N.macros[DUTY] = Macro([1])
            return N
        key = ("noise", x.ins, fit, x.note)
        vol = SV[x.vol if I.soft else max(lv)]
        return self.instrument(key, make), 60 + 48 + notes[0], vol and max(1, vol - cut)

    # -------- rows

    def channel(self, c):
        s = self.s
        notes, info = self.scan(c)
        self.longest, self.moved, self.swept = {}, getattr(self, "moved", []), {}
        for x in notes:
            self.longest[x.ins] = min(max(self.longest.get(x.ins, 1), x.len + 1), 4000)
            self.swept.setdefault(x.ins, set()).add(x.note)
        self.shift = self.shifts(c, notes) if c != 3 else {}
        self.envelopes(notes)
        quieter = self.limits(notes) if c == 2 else {}
        out, k = {}, 1
        bend, sent, err, fine, depth = None, None, 0.0, 4, None      # a period slide (effect, GB speed), value sent
        tune = (1, 0, -1, 0)[c] * (7 if self.lin else 2)    # about 2 steps of the chip (over 3 sounds off)
        pins, pvol, pslide, now, off = -1, 15, 0, -1, 0
        natural = False                                  # its volume column follows the GB's
        for (o, r, t, n), (x, start, end, sliding, mute) in zip(self.seq, info):
            src, R, fx = s.rows[c][o][r], Row(), []
            now = x.ins if x and x.ins in self.shift else now
            if src.note >= NOTE_OFF:
                R.note = src.note
            elif src.note >= 0 and c != 3:
                R.note, alone = self.place(now, src.note - 60)
                k = self.scale(c, now) / (1 if self.lin else 2 ** alone)
            if x:
                ins, note, vol = self.pick(c, x)
                if not x.null:
                    R.note = note
                if ins != pins or src.ins >= 0:
                    R.ins = pins = ins
                if vol != pvol or src.vol >= 0:
                    R.vol = pvol = vol
                natural = c == 2 or s.ins[x.ins].soft if x.ins >= 0 else False
            start_vol, touched = pvol, False
            for e, v in src.fx:
                if e in (0x0A, 0xFA, 0xF3, 0xF4, 0x10, 0x11, 0x12, 0x13, 0x14):
                    continue
                if c == 3 and (e < 5 or 0xE1 <= e <= 0xE5 or e == 0xEA):
                    continue
                if e == 0x08:
                    v = (0xF0 if v >> 4 else 0) | (15 if v & 15 else 0) or 0xFF
                elif not self.lin and e in (1, 2):
                    bend, err, touched = (e, v) if v else None, 0.0, True
                    if v:
                        continue
                    sent = None
                elif not self.lin and e == 3:
                    bend = sent = None
                    v = min(255, max(1, round(v * k))) if v else 0
                elif not self.lin and e == 0xE4:
                    fine = v
                    continue
                elif not self.lin and e == 4 and v & 15:     # vibrato: depth and range together, scaled
                    want = (v & 15) * fine * k
                    d = min(range(1, 16), key=lambda d: (abs(d * min(255, round(want / d)) - want), d))
                    if depth != round(want / d):
                        depth = min(255, round(want / d))
                        fx.append((0xE4, depth))
                    v = v & 0xF0 | d
                elif e == 0xE5:
                    v = min(255, max(0, 128 + round((v - 128) * k) + tune))
                fx.append((e, v))
            if bend:                                     # its fractions are spread over the rows
                want = bend[1] * k * n + err
                v = min(255, max(0, round(want / n)))
                err = want - v * n if v < 255 else 0.0
                if v != sent or touched:
                    fx.append((bend[0], v))
                    sent = v
            speed = 0
            if natural:
                gb = (lambda v: WV[v >> 2]) if c == 2 else SV.__getitem__
                if gb(start) != pvol or src.vol >= 0:
                    R.vol = pvol = gb(start)
                if sliding:
                    speed, pvol = round((gb(end) - pvol) * 256 / n), gb(end)
            if speed != pslide:
                a, pslide = min(255, abs(speed)), speed
                fx.append((0xF3 if speed > 0 else 0xF4, a))
            if mute is not None:
                pvol = 0
            new = -2 if c < 2 else self.offs.get(now, 0) if c == 2 else 0
            new -= quieter.get(now, 0)
            if new != off and x and R.vol < 0:
                R.vol = start_vol
            if x:
                off = new                                # plain squares are louder than the GB's sounds
            if R.vol > 0:
                R.vol = max(1, R.vol + off)
            if tune and (o, r) == self.seq[0][:2] and not any(e == 0xE5 for e, _ in fx):
                fx.insert(0, (0xE5, 128 + tune))
            R.fx = fx[:8]
            out[o, r] = R
        return out


def one(n):
    try:
        s = Song(F.SRC / f"{n}.fur")
        c = Direct(s, n)
    except ValueError as e:
        return None, f"NOT CONVERTED: {e}"
    text = f"{len(s.ins)} -> {len(c.new)} instruments, {len(c.pats)} patterns, {c.ticks / s.hz:.0f} s"
    for ch, i, k in c.moved:
        text += f"\n    channel {ch + 1}: {s.ins[i].name} plays {k} octave{'s' * (k > 1)} higher"
    return c.write(), text


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("songs", nargs="*", help="names (all without)")
    ap.add_argument("-o", "--out", default=str(F.OUT))
    ap.add_argument("--force", action="store_true", help="also over files edited by hand")
    a = ap.parse_args()
    F.convert_all(one, a.songs, Path(a.out), a.force)


if __name__ == "__main__":
    main()
