#!/usr/bin/env python3
"""Convert Game Boy Furnace songs (.fur) into PC Engine (HuC6280) ones that stay editable.

    python pce/tools/fur_gb2pce.py music/Furnace/*.fur -o pce/music

GB pulse 1, pulse 2 and wave become PCE channels 1-3, noise becomes channel 5 (4 and 6 stay free,
for sound effects). Rows, orders, tempo and effects are kept. What the PCE does differently:

  duty           -> four pulse waves (duty macro -> wave macro, 12xx -> 10xx)
  volume         -> the PCE's is logarithmic (1.5 dB a step): columns, macros and slides are mapped
  GB envelopes   -> a volume macro per start volume (hardware envelope, length and sequence)
  wave volume    -> the GB's four levels, as a macro per start volume
  sweep          -> a pitch macro per note
  noise          -> the closest of the PCE's 32 rates; short noise -> a buzz wave (noise mode off)
  octaves        -> Furnace's PCE notes sound an octave above GB pulse, two above GB wave notes
  period slides  -> scaled to the PCE's clock (only songs that do not use linear pitch)

So one GB instrument can become several ("Lead v12").
"""
import argparse
import cmath
import math
import struct
import sys
import zlib
from pathlib import Path

from furfile_gb import (ARP, DUTY, PANL, PANR, PHASE, PITCH, VOL, WAVE, Ins, MacroSim, Row, Song,
                        fix, fixed, flat_macro, seq_macro)

PCE_CLK = 7159090
NOTE_OFF, REL, MREL = 180, 181, 182
CHMAP = (0, 1, 2, 4)
SHIFT = (-12, -12, -24)                                  # note offsets of pulse, pulse, wave
PV = [0] + [round(31 + 20 * math.log10(v / 15) / 1.505) for v in range(1, 16)]   # GB 0..15 -> 0..31
WV = [0, 23, 27, 31]                                     # the GB wave channel's 0, 25, 50, 100 %
NOISE_TAB = [0] + [s << 4 | d for s in range(15, -1, -1) for d in (7, 6, 5, 4)] + [3, 2, 1, 0]


def gb_noise_rate(pos):
    v = NOISE_TAB[pos] if pos < len(NOISE_TAB) else 0
    return 524288 / ((v & 7) or 0.5) / 2 ** ((v >> 4) + 1)


def pce_noise_rate(n):
    return PCE_CLK / (128 * (31 - n) if n < 31 else 64)


def pce_noise(rate):
    n = min(range(32), key=lambda n: abs(math.log2(pce_noise_rate(n) / rate)))
    return n, rate < pce_noise_rate(0) / 1.26            # below the lowest by a third of an octave


def freq_note(f):
    """the file's note number (60 = C-0) that plays f Hz on the PCE"""
    return min(max(round(12 * math.log2(f / 440) + 57 + 60 - 12), 60), 60 + 107)


def smooth(wave, hi):
    """a wave in the PCE's 32 heights, its staircases turned into slopes: the smoothest line that stays
    within half a GB step of every sample. Jumps of 3 GB steps or more stay sharp, flat parts flat;
    a wave this does not make cleaner stays as it is"""
    n, k = len(wave), 31 / hi
    mid = [v * k for v in wave]
    x, room = mid[:], k / 2
    near = [abs(wave[i] - wave[i - 1]) * 15 < 3 * hi for i in range(n)]     # i belongs with i - 1
    bends = [i for i in range(n) if near[i] and near[(i + 1) % n]]
    for _ in range(400):
        for i in range(n):
            pull = weight = 0
            for c, w in ((i - 1, 1), (i, -2), (i + 1, 1)):                  # each bend i is part of
                c %= n
                if c in bends:
                    rest = x[c - 1] - 2 * x[c] + x[(c + 1) % n] - w * x[i]
                    pull -= w * rest
                    weight += w * w
            if weight:
                x[i] = min(max(pull / weight, mid[i] - room), mid[i] + room)
    plain, x = ([min(31, max(0, round(v))) for v in w] for w in (mid, x))

    def rough(w):                                        # what is left above the 8th harmonic
        return sum(abs(sum(v * cmath.exp(-2j * math.pi * h * i / n) for i, v in enumerate(w))) ** 2
                   for h in range(9, n // 2 + 1))
    return x if rough(x) < rough(plain) else plain


class Note:
    """a note-on of one channel"""

    def __init__(self, tick, ins, note, vol, null, sweep):
        self.tick, self.ins, self.note, self.vol, self.null = tick, ins, note, vol, null
        self.len, self.release, self.vols, self.sweep, self.duty = 0, None, [], sweep, 0


class Converter:
    def __init__(self, song, smoother=False):
        self.s, self.smoother = song, smoother
        self.lin = song.linear == 2
        self.new, self.keys, self.warn = [], {}, {}
        self.duty0 = len(song.waves)                     # the four pulse waves, then the buzz
        self.buzz = self.duty0 + 4
        if song.subsongs:
            self.warn["further subsongs left out"] = song.subsongs
        self.play()
        self.out = [self.channel(c) for c in range(4)]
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

    # -------- what the GB does on one channel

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

    def sweep_pitch(self, note, sw):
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
                       else round(PCE_CLK / 64 * (1 / f0 - 1 / f)))
        return out, dead

    # -------- instruments

    def instrument(self, key, make):
        if key not in self.keys:
            self.keys[key] = len(self.new)
            self.new.append(make())
            self.new[-1].src = key[1]
        return self.keys[key]

    def scale(self, c):
        """PCE periods per GB period"""
        return 1 if self.lin else PCE_CLK / 64 / 131072 * (2 if c == 2 else 1)

    def base(self, c, i, suffix=""):
        """the instrument without what depends on the note or volume"""
        I, N, k = self.s.ins[i], Ins(), self.scale(c)
        N.name = (I.name or f"ins {i:02X}") + suffix
        for code, m in I.macros.items():
            if code == ARP and c != 3:
                shift = (0 if self.lin else 24) + SHIFT[c]
                N.macros[ARP] = m if m.type else m.copy(
                    [fix(fixed(v)[1] + shift) if fixed(v)[0] else v for v in m.vals])
            elif code == PITCH and c != 3:
                if self.lin or m.type:
                    N.macros[PITCH] = m
                elif m.mode:                             # relative: add it up, then scale
                    sim, acc, out = MacroSim(m), 0, []
                    for _ in range(self.longest[i]):
                        acc += sim.tick() or 0
                        out.append(round(acc * k))
                    N.macros[PITCH] = seq_macro(out)
                else:
                    N.macros[PITCH] = m.copy([round(v * k) for v in m.vals])
            elif code == DUTY and c < 2:
                N.macros[WAVE] = m.copy([self.duty0 + (v & 3) for v in m.vals])
            elif code in (WAVE, PHASE) and c == 2:
                N.macros[code] = m
            elif code == PANL:
                N.macros[PANL] = m.copy([15 if v & 2 else 0 for v in m.vals])
                N.macros[PANR] = m.copy([15 if v & 1 else 0 for v in m.vals])
        if c == 2 and I.ws and I.ws[10]:
            N.ws = I.ws
            if I.ws[9] in (2, 3):                        # add, subtract: in wave heights
                N.ws = I.ws[:12] + bytes([min(255, I.ws[12] * 2)]) + I.ws[13:]
        if I.soft and VOL in I.macros:
            m = I.macros[VOL] if not I.macros[VOL].type else flat_macro(I.macros[VOL])
            N.macros[VOL] = m.copy([PV[min(max(v, 0), 15)] for v in m.vals])
        return N

    def pick(self, c, x):
        """a note-on's (instrument, note, volume column)"""
        if x.ins < 0:
            return self.instrument(("none", 0), Ins), x.note + 60 + (SHIFT + (0,))[c], PV[x.vol]
        if c == 3:
            return self.pick_noise(x)
        i, I, n = x.ins, self.s.ins[x.ins], self.longest[x.ins]
        note = x.note + 60 + SHIFT[c]
        if c == 2:
            m = I.macros.get(VOL) if I.soft else None

            def level(vol, mv):
                return WV[vol * min(max(mv, 0), 15) // 15 >> 2]
            if len(set(x.vols)) > 1:                     # its volume changes: play that as a macro
                sim, val, out = MacroSim(m, True) if m else None, 15, []
                for t, vol in enumerate(x.vols):
                    if sim:
                        got = sim.tick(x.release is not None and t >= x.release)
                        val = val if got is None else got
                    out.append(level(vol, val))
                mac = seq_macro(out)

                def fade():
                    N = self.base(c, i, " fade")
                    N.macros[VOL], N.fade = mac, True
                    return N
                return self.instrument(("fade", i, mac.speed, tuple(mac.vals)), fade), note, 31
            if not m:
                return self.instrument(("wave", i), lambda: self.base(c, i)), note, WV[x.vol >> 2]

            def wave():
                N = self.base(c, i, "" if x.vol == 15 else f" v{x.vol}")
                f = flat_macro(m) if m.type else m
                N.macros[VOL] = f.copy([level(x.vol, v) for v in f.vals])
                return N
            return self.instrument(("wave", i, x.vol), wave), note, 31

        arp = I.macros.get(ARP)                          # GB pulses do not go below 64 Hz (C-2)
        if arp and not arp.type and any(not fixed(v)[0] and v < min(0, 24 - x.note) for v in arp.vals):
            deep = x.note
        else:
            deep = None
        lv, sw = self.envelope(I, x.vol, n, x.sweep)
        bend, dead = self.sweep_pitch(x.note, sw) if c == 0 else (None, None)
        still = I.soft or len(set(lv)) == 1
        if bend is None and still and deep is None:
            vol = PV[x.vol if I.soft else lv[0]]
            return self.instrument(("pulse", i), lambda: self.base(c, i)), note, vol

        def env():
            N = self.base(c, i, "" if still else f" v{x.vol}")
            if deep is not None:
                N.name += f" low n{x.note}"
                N.macros[ARP] = N.macros[ARP].copy([v if fixed(v)[0] else max(v, min(0, 24 - deep))
                                                    for v in N.macros[ARP].vals])
            if not still:
                N.macros[VOL] = seq_macro([0 if dead and t >= dead else PV[v] for t, v in enumerate(lv)])
            if bend is not None:
                N.name += f" n{x.note}"
                own = I.macros.get(PITCH)
                sim, val, out = own and MacroSim(own), 0, []
                for b in bend:
                    got = sim.tick() if sim else None
                    if got is not None:
                        val = val + got if own.mode else got
                    out.append(b + round(val * self.scale(c)))
                N.macros[PITCH] = seq_macro(out)
            return N
        key = ("env", i, None if still else x.vol, x.sweep, None if bend is None else x.note, deep)
        return self.instrument(key, env), note, PV[x.vol if I.soft else lv[0]] if still else 31

    def pick_noise(self, x):
        I, n = self.s.ins[x.ins], self.longest[x.ins]
        arp, pit, dut = (MacroSim(I.macros[k]) if k in I.macros else None for k in (ARP, PITCH, DUTY))
        base, p2, duty, notes, modes, cut = x.note, 0, x.duty, [], [], []
        for t in range(n):
            if arp and (v := arp.tick()) is not None:
                f, a = fixed(v)
                base = min(max(a + 24 if f else x.note + a, 0), 255)
            if dut and (v := dut.tick()) is not None:
                duty = v
            if pit and (v := pit.tick()) is not None:
                p2 = p2 + v if I.macros[PITCH].mode else v
            rate = gb_noise_rate(min(max(base + p2, 0), 255))
            if duty:
                notes.append(freq_note(rate / 127))
            else:
                r, off = pce_noise(rate)
                if off and t < x.len:
                    self.low.add((x.ins, x.note))
                notes.append(60 + r)
            modes.append(0 if duty else 1)               # faster noise than the PCE's is quieter
            cut.append(0 if duty else max(0, round(10 * math.log10(rate / pce_noise_rate(31)) / 1.505)))
        lv, _ = self.envelope(I, x.vol, n, 0)
        env = not I.soft and len(set(lv)) > 1

        def make():
            N = self.base(3, x.ins, f" n{x.note}" + (f" v{x.vol}" if env else ""))
            if env:
                N.macros[VOL] = seq_macro([PV[v] for v in lv])
            if any(cut):
                m = N.macros.get(VOL)
                if m and len(set(cut)) == 1:
                    N.macros[VOL] = m.copy([v and max(1, v - cut[0]) for v in m.vals])
                elif not m or m.rel == 255:
                    sim, val, out = m and MacroSim(m), 31, []
                    for d in cut:
                        got = sim.tick() if sim else None
                        val = val if got is None else got
                        out.append(val and max(1, val - d))
                    N.macros[VOL] = seq_macro(out)
            if len(set(notes)) > 1:
                N.macros[ARP] = seq_macro([a - notes[0] for a in notes])
            N.macros[DUTY] = seq_macro(modes)            # noise mode on or off
            return N
        key = ("noise", x.ins, x.vol if env else None, x.note, x.duty)
        return self.instrument(key, make), notes[0], 31 if env else PV[x.vol if I.soft else lv[0]]

    # -------- rows

    def channel(self, c):
        s = self.s
        notes, info = self.scan(c)
        self.longest, self.low = {}, set()
        for x in notes:
            self.longest[x.ins] = min(max(self.longest.get(x.ins, 1), x.len + 1), 4000)
        if c == 3:                       # the noise mode carries over to instruments without a macro
            duty = 0
            for x in notes:
                x.duty = duty
                if x.ins >= 0 and DUTY in s.ins[x.ins].macros:
                    sim = MacroSim(s.ins[x.ins].macros[DUTY])
                    for _ in range(max(x.len, 1)):
                        v = sim.tick()
                        duty = duty if v is None else v
        out, k = {}, self.scale(c)
        pins, pvol, pslide = -1, 31, 0                   # what the PCE channel has now
        bend, sent, err = None, None, 0.0                # a period slide (effect, GB speed), sent value
        fine, range_, off, arp = 4 if not self.lin else 15, None, False, 0
        natural = False                                  # its volume column follows the GB's
        first = True
        for (o, r, t, n), (x, start, end, sliding, mute) in zip(self.seq, info):
            src, R, fx = s.rows[c][o][r], Row(), []
            if src.note >= NOTE_OFF:
                R.note = src.note
            elif src.note >= 0 and c != 3:
                R.note = src.note + SHIFT[c]
            if x:
                ins, note, vol = self.pick(c, x)
                if not x.null:
                    R.note = note
                if ins != pins or src.ins >= 0:
                    R.ins = pins = ins
                if vol != pvol or src.vol >= 0:
                    R.vol = pvol = vol
                I = s.ins[x.ins] if x.ins >= 0 else Ins()
                natural = (not self.new[ins].fade and not (I.soft and VOL in I.macros)) if c == 2 else I.soft
                if first:
                    first = False
                    if c != 2:
                        fx.append((0x10, self.duty0 if c < 2 else self.buzz))
            touched = False
            for e, v in src.fx:
                arp = v if e == 0 else arp
            if off and 0 <= src.note < NOTE_OFF and arp and not any(e == 0 for e, _ in src.fx):
                fx.append((0, arp))                      # a note after a note-off stops it on the PCE
            off = src.note == NOTE_OFF or (off or any(e == 0xEC and v for e, v in src.fx)) \
                and not 0 <= src.note < NOTE_OFF or any(e == 0xEC and v for e, v in src.fx)
            for e, v in src.fx:
                if e in (0x0A, 0xFA, 0xF3, 0xF4, 0x11, 0x13, 0x14) or e == 0x10 and c != 2:
                    continue
                if c == 3 and (e < 5 or 0xE1 <= e <= 0xE5 or e in (0x12, 0xEA)):
                    continue
                if e == 0x12:
                    if c < 2:
                        fx.append((0x10, self.duty0 + (v & 3)))
                    continue
                if e == 0x08:
                    v = (0xF0 if v >> 4 else 0) | (15 if v & 15 else 0) or 0xFF
                elif not self.lin:
                    if e in (1, 2):
                        bend, err, touched = (e, v) if v else None, 0.0, True
                        if v:
                            continue
                        sent = None
                    elif e == 3:
                        bend = sent = None
                        v = min(255, max(1, round(v * k))) if v else 0
                    elif e == 0xE5:
                        v = min(255, max(0, 128 + round((v - 128) * k)))
                    elif e == 0xE4:
                        fine = v
                        continue
                    elif e == 4 and v & 15:              # depth and range together, scaled
                        want = (v & 15) * fine * k
                        d = min(range(1, 16), key=lambda d: (abs(d * min(255, round(want / d)) - want), d))
                        if range_ != round(want / d):
                            range_ = min(255, round(want / d))
                            fx.append((0xE4, range_))
                        v = v & 0xF0 | d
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
                gb = (lambda v: WV[v >> 2]) if c == 2 else PV.__getitem__
                if gb(start) != pvol or sliding or src.vol >= 0:
                    R.vol = pvol = gb(start)
                if sliding:
                    speed, pvol = round((gb(end) - pvol) * 256 / n), gb(end)
            if speed != pslide:
                a, pslide = abs(speed), speed
                e, q = (0xF3 if speed > 0 else 0xF4, a) if a < 256 else \
                    (0x0A, min(15, round(a / 64))) if a <= 960 else (0xFA, min(15, round(a / 256)))
                fx.append((e, q << 4 if e in (0x0A, 0xFA) and speed > 0 else q))
            if mute is not None:
                pvol = 0
            if len(fx) > 8:
                self.warn["rows with more than 8 effects (cut)"] = \
                    self.warn.get("rows with more than 8 effects (cut)", 0) + 1
            R.fx = fx[:8]
            out[o, r] = R
        if self.low:
            self.warn["noise notes below the PCE's lowest rate (they sound brighter)"] = len(self.low)
        return out

    def finish(self):
        s = self.s
        if len(self.new) > 256:
            raise ValueError(f"it needs {len(self.new)} instruments, Furnace allows 256")
        order = sorted(range(len(self.new)), key=lambda k: (self.new[k].src, k))
        place = {k: n for n, k in enumerate(order)}
        self.new = [self.new[k] for k in order]
        self.orders, self.pats, self.cols = [], {}, []
        for c in range(4):
            seen, line, cols = {}, [], 1
            for o in range(s.olen):
                rows = [self.out[c].get((o, r)) or Row() for r in range(s.plen)]
                key = tuple(R.key() for R in rows)
                if key not in seen:
                    seen[key] = len(seen)
                    self.pats[CHMAP[c], seen[key]] = rows
                    cols = max([cols] + [len(R.fx) for R in rows])
                    for R in rows:
                        R.ins = place[R.ins] if R.ins >= 0 else -1
                line.append(seen[key])
            self.orders.append(line)
            self.cols.append(cols)
        self.waves = [smooth(data, hi or 15) if self.smoother else
                      [min(31, max(0, round(v * 31 / (hi or 15)))) for v in data] for data, hi in s.waves]
        self.waves += [[31] * n + [0] * (32 - n) for n in (4, 8, 16, 24)]
        lfsr, bits = 0x7F, []
        for _ in range(127):
            bits.append(lfsr & 1)
            lfsr = lfsr >> 1 | ((lfsr ^ lfsr >> 1) & 1) << 6
        self.waves.append([31 * bits[k * 127 // 32] for k in range(32)])

    # -------- writing

    def write(self, path):
        s = self.s
        w = bytearray(b"-Furnace module-" + struct.pack("<HHIII", s.ver, 0, 32, 0, 0))

        def block(magic, body):
            at = len(w)
            w.extend(magic + struct.pack("<I", len(body)) + body)
            return at

        def feature(code, body):
            return code + struct.pack("<H", len(body)) + body

        head = bytearray(s.head)
        struct.pack_into("<HHHI", head, 14, len(self.new), len(self.waves), 0, len(self.pats))
        n = len(self.new) + len(self.waves) + len(self.pats)
        orders, cols, names = [bytes(s.olen)] * 6, [1] * 6, [b""] * 6
        for c, p in enumerate(CHMAP):
            orders[p], cols[p] = bytes(self.orders[c]), self.cols[c]
            names[p] = (b"Pulse 1", b"Pulse 2", b"Wave", b"Noise")[c]
        info = bytes(head) + b"\5" + s.chips[1:] + bytes(128) + s.mid
        flag_at, ptr_at = 40 + 24 + 96, 40 + len(info)
        info += bytes(4 * n) + b"".join(orders) + bytes(cols) + b"\3" * 6 + bytes(6)
        info += b"".join(x + b"\0" for x in names) + b"\0" * 6 + s.comment.encode() + b"\0"
        info += s.tail.replace(b"Game Boy\0", b"PC Engine/TurboGrafx-16\0", 1)
        block(b"INFO", info)
        adir_at = len(w) - 12                            # the info block ends with these pointers
        struct.pack_into("<I", w, flag_at, block(b"FLAG", b"chipType=1\n\0"))       # HuC6280A
        for k in range(3):
            at = block(b"ADIR", bytes(4))
            struct.pack_into("<I", w, adir_at + 4 * k, at)
        ptrs = []
        for I in self.new:
            b = struct.pack("<HH", s.ver, 5) + feature(b"NA", I.name.encode() + b"\0")
            if I.macros:
                b += feature(b"MA", b"\x08\0" + b"".join(m.pack(c) for c, m in sorted(I.macros.items()))
                             + b"\xff")
            if I.ws:
                b += feature(b"WS", I.ws)
            ptrs.append(block(b"INS2", b + b"EN"))
        for data in self.waves:
            ptrs.append(block(b"WAVE", b"\0" + struct.pack(f"<3I{len(data)}i", len(data), 0, 31, *data)))
        for (c, idx), rows in sorted(self.pats.items()):
            ptrs.append(block(b"PATN", struct.pack("<BBHB", 0, c, idx, 0) + self.pack_rows(rows)))
        struct.pack_into(f"<{n}I", w, ptr_at, *ptrs)
        Path(path).write_bytes(zlib.compress(bytes(w)))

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


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("songs", nargs="+")
    ap.add_argument("-o", "--out", default="pce/music", help="output folder")
    ap.add_argument("--smooth", action="store_true", help="smooth the wave channel's waves to 32 heights")
    a = ap.parse_args()
    Path(a.out).mkdir(parents=True, exist_ok=True)
    bad = 0
    for f in a.songs:
        try:
            s = Song(f)
            c = Converter(s, a.smooth)
            c.write(Path(a.out) / Path(f).name)
            print(f"{Path(f).stem}: {len(s.ins)} -> {len(c.new)} instruments, {len(c.pats)} patterns, "
                  f"{c.ticks / s.hz:.0f} s" + "".join(f"\n    {n} {w}" for w, n in c.warn.items()))
        except ValueError as e:
            bad = 1
            print(f"{Path(f).stem}: NOT CONVERTED: {e}")
    sys.exit(bad)


if __name__ == "__main__":
    main()
