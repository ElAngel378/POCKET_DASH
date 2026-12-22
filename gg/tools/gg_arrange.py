"""A Game Boy Furnace song arranged for the Game Gear's SN76489 by itself (3 squares, 1 noise).

What the song plays per tick comes from fur2gb's player model (pitch, duty, wave, noise rate) and
from Furnace's own per-channel render (levels). Unlike the first converter (gg_from_gb.py: every
tick on its own), whole notes and whole drum hits are looked at before anything is decided:

  drums   the noise channel for a hit's loud part, at the GB's own noise rate (square 3 gives it, up
          to 56 kHz; the fixed rates end at 7 kHz: dull). A rate close to a fixed one uses that and
          leaves square 3 alone. Which of the two depends on the hit only, so a drum always sounds
          the same, and only if square 3 is nearly always free for it.
  bass    the lowest voice under BASS_MAX has one sound for a whole section: periodic noise (4 octaves
          under square 3, silent then) where drums hardly cut into it, else a square, the whole line
          moved up by the same octaves. It never changes to a square for a drum: it waits
  repeats what happens to a note or a drum hit is decided per sound, not each time it comes
  slides  a slide never jumps octaves: under the squares' lowest note it stays on its last note
  waves   how high a wave is heard is decided per instrument, not per tick
  levels  noise by its loudness (render), the rest by level and waveform; the squares step back up
          to HEADROOM if the periodic noise (thin) couldn't be loud enough otherwise

Per-song settings: gg/tools/gg_song_settings.json {song: {setting of OPT: value}}."""
import json
import math
import wave
from pathlib import Path

import numpy as np

import gg_from_gb as G
import gg_music_analyse as gba
import gg_psg

CLOCK = G.CLOCK
LOWEST = G.LOWEST
FRAME_RATE = G.FRAME_RATE
SETTINGS = Path(__file__).with_name("gg_song_settings.json")
OPT = dict(
    bass_max=196.0,      # a voice under this can be the noise bass
    bass_keep=1.26,      # ... and stays it up to this factor above
    bass_gain=2.4,       # periodic noise against a square (2.07: same RMS)
    headroom=3.5,        # dB the squares may step back for the bass
    drum_gain=0.88,
    cut=1.5, up1=0.35, up2=0.6,  # cost a second: a periodic bass times the share drums take; a square 1, 2+ octaves higher
    change=4.0,          # ... and of changing the bass's sound
    line_top=330.0,      # a bass line moved up stays under this
    drum_keep=0.4,       # a hit has the noise channel down to this share of its peak ...
    drum_max=0.11,       # ... for this long at most (s) when a bass waits for it
    drum_bass=0.5,       # ... and to this share of the bass's level
    drum_long=0.25,      # louder than drum_keep for longer than this: a long noise, bass on a square
    near=1.45,           # a noise rate within this factor of a fixed one uses it
    drum_min=0.3,        # a hit quieter than this share of the bass leaves the bass alone
    wave_share=0.85,     # share of the energy in every m-th harmonic: heard m times higher
)
PRESETS = G.NOISE_PRESETS
SAME = math.log(2) / 24


def octave_up(hz):
    while hz < LOWEST * .995:
        hz *= 2
    return hz


def pulse_power(duty, n=16):
    d = (.125, .25, .5, .75)[duty]
    return np.array([(math.sin(math.pi * k * d) / k) ** 2 for k in range(1, n + 1)])


def wave_power(ram):
    s = np.array([v for b in ram for v in (b >> 4, b & 15)], float)
    return np.abs(np.fft.rfft(s - s.mean()))[1:17] ** 2


class Voice:
    """A tonal channel, tick by tick"""

    def __init__(self, n):
        self.hz = np.zeros(n)          # as heard
        self.amp = np.zeros(n)         # against a full 50 % square
        self.even = np.zeros(n)        # share of the even harmonics
        self.pan = np.zeros(n, int)    # bit 1 left, bit 0 right
        self.trig = np.zeros(n, bool)
        self.play = np.zeros(n)        # the pitch on a square
        self.low = np.zeros(n)         # the lowest pitch around (octave arpeggios: one role, one octave)
        self.slide = np.zeros(n, bool)
        self.note = np.zeros(n, int)   # note number


def extract(stem, song, o):
    """3 voices and the drums: dict of arrays (rate, amp, pan, trig)"""
    hz, n = song["hz"], song["ticks"]
    fur = gba.SRC / f"{stem}.fur"
    lv = G.furnace_levels(fur, hz, n)
    m, apu = gba.PlayerModel(song["chunks"], song["entries"], song["waves"], hz, song["anticlick"]), gba.APU()
    V = [Voice(n) for _ in range(3)]
    reg = np.zeros((n, 3))
    duty = np.zeros((n, 3), int)
    ram = [None] * n
    rate, npan, ntrig = np.zeros(n), np.zeros(n, int), np.zeros(n, bool)
    on, cal = np.zeros(n, bool), []
    for t in range(n):
        w = m.tick()
        for a, v in w:
            apu.write(a, v)
            if v & 0x80 and a in (0x14, 0x19, 0x1E):
                V[(a - 0x14) // 5].trig[t] = True
            if v & 0x80 and a == 0x23:
                ntrig[t] = True
        r = apu.r
        on[t] = bool(r[0x26] & 0x80)
        for ch in range(3):
            reg[t, ch] = 131072 / (2048 - apu.freq_reg(ch)) / (2 if ch == 2 else 1)
            duty[t, ch] = r[0x11 + 5 * ch] >> 6
            V[ch].pan[t] = (r[0x25] >> (ch + 4) & 1) << 1 | r[0x25] >> ch & 1
            if ch < 2 and V[ch].trig[t] and sum(a == 0x12 + 5 * ch for a, _ in w) <= 1 and r[0x12 + 5 * ch] >= 0x80:
                cal.append(lv[t, ch] / (r[0x12 + 5 * ch] >> 4))
        ram[t] = bytes(r[0x30:0x40])
        nr = r[0x22]
        rate[t] = 524288 / ((nr & 7) or .5) / 2 ** ((nr >> 4) + 1)
        npan[t] = (r[0x25] >> 7 & 1) << 1 | r[0x25] >> 3 & 1
        apu.advance(1 / hz)
    unit = float(np.median([c for c in cal if c > 0])) if any(c > 0 for c in cal) else lv.max() / 15 or 1.0
    lv = lv / unit * on[:, None]
    lv[lv < .6] = 0
    # pulses
    for ch in (0, 1):
        v = V[ch]
        v.hz, v.amp = reg[:, ch].copy(), np.minimum(lv[:, ch] / 15, 1) * np.array([G.DUTY_AMP[d] for d in range(4)])[duty[:, ch]]
        ev = np.array([(p := pulse_power(d))[1::2].sum() / p.sum() for d in range(4)])
        v.even = ev[duty[:, ch]]
    # the wave: heard m times higher, by instrument (the wave a note starts with)
    v = V[2]
    P = {}
    shape = {}
    for b in set(ram):
        P[b] = wave_power(b)
        s = np.array([x for y in b for x in (y >> 4, y & 15)], float)
        shape[b] = s.std() / (np.ptp(s) / 2) if np.ptp(s) else 0.0
    inst, key = [None] * n, ram[0]
    for t in range(n):
        if v.trig[t] or (lv[t, 2] and t and not lv[t - 1, 2]):
            key = ram[t]
        inst[t] = key
    tot = {}
    for t in range(n):
        if lv[t, 2]:
            p = P[ram[t]]
            tot[inst[t]] = tot.get(inst[t], 0) + p / (p.sum() or 1)
    mult = {}
    for k, p in tot.items():
        mult[k] = next((c for c in (8, 6, 4, 3, 2) if p[c - 1::c].sum() >= o["wave_share"] * p.sum()), 1)
    for t in range(n):
        k = mult.get(inst[t], 1)
        p = P[ram[t]]
        v.hz[t] = reg[t, 2] * k
        v.amp[t] = min(lv[t, 2] / 15, 1) * shape[ram[t]]
        v.even[t] = p[1::2].sum() / p.sum() if k == 1 and p.sum() else 0
    # drums: loudness of the render, weighted as the ear does (half way to A), against white noise
    w = wave.open(str(gg_psg.song_wavs(stem)[3]))
    x = np.frombuffer(w.readframes(w.getnframes()), "<i2").astype(float).reshape(-1, w.getnchannels()).max(1)
    sr = w.getframerate()
    f = np.fft.rfftfreq(1024, 1 / sr)
    wt = np.sqrt(gg_psg.a_weight(np.maximum(f, 20)))
    namp = np.zeros(n)
    at = (np.arange(n) * sr / hz).astype(int)
    span = max(int(sr / hz), 64)
    span = min(span, 1024)
    x = np.concatenate([x, np.zeros(2048)])
    act = np.flatnonzero(lv[:, 3])
    for i in range(0, len(act), 4096):
        s = np.stack([x[a:a + span] for a in at[act[i:i + 4096]]])
        s = s - s.mean(1, keepdims=True)
        namp[act[i:i + 4096]] = np.sqrt((np.abs(np.fft.rfft(s, 1024)) ** 2 * wt ** 2).sum(1) / 512 / span)
    namp /= unit * 15 / 2             # (a full square's RMS: half its height)
    for r in set(rate[act]):
        g = min(max(r, LOWEST), CLOCK / 64)
        psd = np.sinc(f / g) ** 2 / g * (sr / 2)       # white noise at this rate, total power ~1
        k = (psd * wt ** 2).sum() / len(f)
        namp[rate == r] /= math.sqrt(k)
    return V, dict(rate=rate, amp=np.where(lv[:, 3] > 0, namp, 0) * o["drum_gain"], pan=npan, trig=ntrig)


def shape_notes(v, n):
    """v.note (starts, jumps) and v.play: the pitch on a square, slides without octave jumps"""
    sound = v.amp > 0
    lg = np.log2(np.maximum(v.hz, 1))
    cur = 0
    for t in range(n):
        if v.trig[t] and sound[t] or (sound[t] and (t == 0 or not sound[t - 1])):
            cur += 1
        v.note[t] = cur
    h = np.where(sound, v.hz, np.inf)
    v.low = h.copy()
    for k in range(1, 6):
        for a, b in ((slice(k, None), slice(None, -k)), (slice(None, -k), slice(k, None))):
            same = v.note[a] == v.note[b]
            v.low[a] = np.where(same, np.minimum(v.low[a], h[b]), v.low[a])
    v.low = np.where(np.isfinite(v.low), v.low, v.hz)
    v.play = np.array([x * octave_up(m) / m for x, m in zip(v.hz, np.maximum(v.low, 1))])
    t = 0
    while t < n:                       # runs in one direction: slides
        if not sound[t]:
            t += 1
            continue
        e = t
        d = 0
        last, steps = t, 0
        while e + 1 < n and sound[e + 1] and v.note[e + 1] == v.note[t]:
            s = np.sign(lg[e + 1] - lg[e])
            if s:
                if d and s != d:
                    break
                if e + 1 - last > 3 and steps:
                    break
                d, last, steps = s, e + 1, steps + 1
            e += 1
        if steps >= 3 and (last - t) <= 3 * steps and abs(lg[last] - lg[t]) > .4:
            v.slide[t:last + 1] = True
            v.low[t:e + 1] = v.hz[t:e + 1]
            v.play[t:e + 1] = [octave_up(x) for x in v.hz[t:e + 1]]
        if steps >= 3 and min(v.hz[t], v.hz[last]) < LOWEST <= max(v.hz[t], v.hz[last]):
            end = v.hz[last] if d < 0 else 0
            low = octave_up(end) if end and e - last >= 6 else LOWEST    # it stays there: the right note
            v.play[t:e + 1] = np.maximum(v.hz[t:e + 1], low)
        t = max(e, t + 1)


def note_groups(V, n):
    """Per voice the note at each tick as a group number: the same pitches with the same sound. What the
    chip does with a note is decided once a group, so a pattern sounds the same each time it comes"""
    ids, out, spans = {}, [], []
    for c, v in enumerate(V):
        g = np.full(n, -1)
        ed = np.flatnonzero(np.diff(v.note)) + 1
        for a, b in zip(np.r_[0, ed], np.r_[ed, n]):
            t = np.flatnonzero(v.amp[a:b] > 0) + a
            if len(t):
                key = (c, tuple(round(12 * math.log2(v.hz[k] / 27.5)) for k in t[:4]), round(v.even[t[0]] * 5))
                g[a:b] = ids.setdefault(key, len(ids))
                spans.append((c, a, b, g[a]))
        out.append(g)
    return out, spans


def drum_group(D, s, e):
    """A drum's sound: its noise rates and roughly its level"""
    k = range(s, min(e, s + 4))
    return tuple(round(math.log2(D["rate"][t]) * 4) for t in k), round(1.5 * math.log2(D["amp"][s:e].max()))


def median(x):
    return sorted(x)[len(x) // 2]


def drum_hits(D, hz, o):
    """Per tick: the hit that sounds (or -1); the hits [(start, loud end, end, exact, long)]"""
    n = len(D["amp"])
    hit, hits = np.full(n, -1), []
    a = D["amp"]
    starts = [t for t in range(n) if a[t] > 0 and (D["trig"][t] or t == 0 or a[t - 1] == 0)]
    # a new trigger while it isn't louder than before only goes on with the same noise (rolls of
    # soft retriggers, volume steps)
    st = []
    for s in starts:
        if st and a[s - 1] > 0 and a[s] <= a[s - 1] * 1.05 and s - st[-1] < .05 * hz:
            continue
        st.append(s)
    for i, s in enumerate(st):
        e = s
        lim = st[i + 1] if i + 1 < len(st) else n
        while e < lim and a[e] > 0:
            e += 1
        pk = a[s:e].max()
        loud = s + 1
        over = np.flatnonzero(a[s:e] >= o["drum_keep"] * pk)
        loud = s + int(over[-1]) + 1
        if over[0] > .1 * hz:          # a riser: from where it can be heard
            hit[s:s + int(over[0])] = -1
            s += int(np.flatnonzero(a[s:e] >= .25 * pk)[0])
        long = (loud - s) / hz > o["drum_long"]
        w = a[s:loud] ** 2
        r = float(np.exp((np.log(D["rate"][s:loud]) * w).sum() / w.sum()))
        exact = not any(1 / o["near"] <= r / p <= o["near"] for p in PRESETS)
        hit[s:e] = len(hits)
        hits.append((s, loud, e, exact, long))
    return hit, hits


def sections(V, D, bass, groups, spans, hits, hz, o):
    """The bass keeps one sound for a whole section: periodic noise where drums hardly cut into it, else
    a square for all of it. Returns the periodic bass per tick (or -1); a line on squares is moved up by
    the same octaves as a whole (v.play)"""
    n = len(bass)
    loud = np.zeros(n)
    for s, l, e, _, _ in hits:
        l = min(l, s + max(1, round(o["drum_max"] * hz)))
        loud[s:l] = D["amp"][s:l].max()
    notes = [(a, b, c, g) for c, a, b, g in sorted(spans, key=lambda x: x[1])
             if (bass[a:b] == c).mean() > .5]
    # only lines that go under the squares' lowest note: the notes a voice plays within 2 s of each
    # other are one line (an arpeggio or a line at 131-196 Hz is no bass for the noise)
    deep = []
    for i, (a, b, c, g) in enumerate(notes):
        near = [(min(y - x, hz), V[c].low[x] < LOWEST * .97) for x, y, z, _ in notes[max(0, i - 40):i + 40]
                if z == c and abs(x - a) < 2 * hz]
        if sum(d for d, q in near if q) >= .4 * sum(d for d, _ in near):
            deep.append((a, b, c, g))
    notes = deep
    # what each kind of note costs a second, the same wherever it comes
    cut, up = {}, {}
    for a, b, c, g in notes:
        v = V[c]
        cut.setdefault(g, []).append((loud[a:b] >= o["drum_min"] * v.amp[a:b].max()).mean())
        k = round(math.log2(octave_up(v.low[a]) / v.low[a]))
        up[g] = (0, o["up1"], o["up2"])[min(k, 2)]
    # the cheapest way through the song
    cost, way = [0.0, 0.0], []
    for a, b, c, g in notes:
        d = min(b - a, hz) / hz
        here = d * (o["cut"] * np.mean(cut[g]) + .02), d * up[g]
        new, frm = [], []
        for k in (0, 1):
            stay, move = cost[k], cost[1 - k] + o["change"]
            frm.append(k if stay <= move else 1 - k)
            new.append(min(stay, move) + here[k])
        cost = new
        way.append(frm)
    k = int(cost[1] <= cost[0])
    kinds = []
    for frm in reversed(way):
        kinds.append(k)
        k = frm[k]
    kinds.reverse()
    out = np.full(n, -1)
    line = []

    def flush():
        """a line on squares: the same octaves up for all its notes, if they don't get too high"""
        need = [(round(math.log2(octave_up(V[c].low[a]) / V[c].low[a])), b - a) for a, b, c in line]
        if need:
            tot = sum(d for _, d in need)
            k = next(k for k in range(9) if sum(d for q, d in need if q <= k) >= .9 * tot)
            for (a, b, c), (q, _) in zip(line, need):
                m = k
                while m > q and V[c].low[a] * 2 ** m > o["line_top"]:
                    m -= 1
                if not V[c].slide[a:b].any():
                    V[c].play[a:b] = V[c].hz[a:b] * 2.0 ** max(m, q)
            # what else those voices play down there meanwhile moves with it
            for (a, b, c), z in zip(line, [x[0] for x in line[1:]] + [line[-1][1]]):
                for c2, a2, b2, _ in spans:
                    if c2 == c and b <= a2 < z and V[c].low[a2] < o["bass_max"] and not V[c].slide[a2:b2].any():
                        f = V[c].play[a] / V[c].hz[a]
                        if V[c].low[a2] * f >= LOWEST * .995:
                            V[c].play[a2:b2] = V[c].hz[a2:b2] * f
        line.clear()

    for (a, b, c, g), k in zip(notes, kinds):
        if k == 0:
            flush()
            out[a:b][V[c].amp[a:b] > 0] = c
        else:
            line.append((a, b, c))
    flush()
    return out


def arrange(V, D, hz, o):
    """Per tick: tone[3] (period or None), att[4], noise mode or None, pan, noise retrigger"""
    n = len(D["amp"])
    for v in V:
        shape_notes(v, n)
    hit, hits = drum_hits(D, hz, o)
    # ---- the bass voice per tick
    def find_bass(never):
        bass = np.full(n, -1)
        last = -1
        for t in range(n):
            low = [(v.low[t], c) for c, v in enumerate(V)
                   if v.amp[t] > 0 and groups[c][t] not in never and v.hz[t] < o["bass_max"] * o["bass_keep"] and v.low[t] < o["bass_max"] * (o["bass_keep"] if c == last else 1)]
            if any(not V[c].slide[t] for _, c in low):
                low = [x for x in low if not V[x[1]].slide[t] or x[1] == last and V[last].note[t] == V[last].note[t - 1]]
            if low:
                b = min(low)[1]
                if last >= 0 and any(c == last for _, c in low) and b != last:
                    # another voice dives under the bass: it takes over with a note of its own, not in a slide
                    if not (V[b].trig[t] and V[b].hz[t] < V[last].hz[t] * .97) and V[last].note[t] == V[last].note[t - 1]:
                        b = last
                last = b
                bass[t] = b
            elif any(V[c].amp[t] > 0 for c in range(len(V))):
                last = -1
        return bass

    groups, spans = note_groups(V, n)
    bass = find_bass(())
    share = {}
    for c, a, b, g in spans:
        q = V[c].amp[a:b] > 0
        share.setdefault(g, []).append((bass[a:b][q] == c).mean())
    bass = find_bass({g for g, x in share.items() if np.mean(x) < .5})
    bass = sections(V, D, bass, groups, spans, hits, hz, o)
    # ---- which ticks the drums have the noise channel, and square 3
    noise = np.zeros(n, bool)
    exact = np.zeros(n, bool)
    drop = np.full(n, -1)
    count = sum((v.amp > 0).astype(int) for v in V)
    def plan(s, loud, e, ex, long):
        """(end, exact rate, whether a bass waits), None: too quiet to be worth the bass"""
        busy3 = np.median(count[s:max(loud, s + 1)]) >= 3
        has_bass = (bass[s:loud] >= 0).mean() > .5
        if has_bass:
            ba = np.mean([V[bass[t]].amp[t] for t in range(s, loud) if bass[t] >= 0])
            if D["amp"][s:loud].max() < o["drum_min"] * ba:
                return None
        if has_bass and not long:
            # the drum until the bass is clearly louder; longer if the bass can go on on a square
            share = o["drum_bass"] * (1 if busy3 and ex else .6)
            k = s + 1
            while k < loud and (k < s + max(1, round(.03 * hz)) or D["amp"][k:k + 2].max() >= share * ba):
                k += 1
            end = min(k, s + max(1, round(o["drum_max"] * hz)))
        elif busy3 and ex and not long:
            end = loud
        else:
            end = e if not has_bass else loud
        return end, ex, has_bass and not long

    plans = [plan(*h) for h in hits]
    sounds = {}
    for h, p in zip(hits, plans):
        sounds.setdefault((drum_group(D, h[0], h[2]), h[4]), []).append((h, p))
    for (_, long), l in sounds.items():
        got = [p for _, p in l if p]
        skip = len(got) * 2 < len(l)
        full = [np.median((count - (bass >= 0))[h[0]:max(h[1], h[0] + 1)]) >= 3 for h, _ in l]
        ex = bool(l[0][0][3]) and np.mean(full) < .15
        size = [p[0] - h[0] for h, p in l if p and p[2]]
        for h, p in l:
            i = hit[h[0]]
            s, loud, e = h[:3]
            bassy = p is None or p[2]
            if skip and bassy:
                plans[i] = None
            elif got:
                end = min(s + median(size), e) if size and bassy else p[0] if p else loud
                plans[i] = end, ex, bassy
    for (s, loud, e, _, long), p in zip(hits, plans):
        if p is None:
            continue
        end, ex = p[:2]
        busy3 = np.median(count[s:max(loud, s + 1)]) >= 3
        noise[s:end] = True
        exact[s:end] = ex and not (long and busy3)
        if exact[s] and count[s:end].max() >= 3:
            # the least important voice rests: soft ones first, then the bass, not a starting note
            sc = []
            for c, v in enumerate(V):
                a = v.amp[s:end].mean()
                fresh = v.trig[s:end].any() or (s and v.note[s] != v.note[s - 1])
                q = a * (1.5 if fresh else 1) * (.25 if (bass[s:end] == c).mean() > .5 else 1)
                k = (s + end - 1) // 2
                if (v.amp[s:end] > 0).any():        # a short note wouldn't be heard at all
                    m = v.note == v.note[k]
                    if (v.amp[m] > 0).sum() * .6 <= end - s:
                        q *= 5
                if any(u is not v and u.amp[k] >= v.amp[k] and abs(math.log(u.play[k] / v.play[k])) < SAME for u in V):
                    q *= .3
                sc.append(q)
            drop[s:end] = int(np.argmin(sc))
    # a bit of bass before or after a drum is a stutter, not a note: the bass waits
    wait = np.zeros(n, bool)
    on = (bass >= 0) & ~noise
    ed = np.flatnonzero(np.diff(on.astype(int), prepend=0, append=0))
    for a, b in zip(ed[::2], ed[1::2]):
        if b - a <= max(2, round(.04 * hz)) and (a and noise[a - 1] or b < n and noise[b]):
            wait[a:b] = True
    # ---- the squares' step back for the bass
    nb = (bass >= 0) & ~noise
    need = np.array([V[b].amp[t] for t, b in enumerate(bass) if nb[t]]) * o["bass_gain"]
    back = 1.0
    if len(need) > .1 * n:
        back = max(1 / max(np.percentile(need, 85), 1), 10 ** (-o["headroom"] / 20))
    out = []
    slot = {}
    for t in range(n):
        tone, att, pan, mode = [None] * 3, [15] * 4, 0, None
        b = bass[t]
        as_noise = b >= 0 and not noise[t] and not wait[t]
        voices = [c for c in range(len(V)) if V[c].amp[t] > 0 and c != drop[t] and c != b]
        free = [0, 1] + ([] if as_noise or exact[t] and noise[t] else [2])
        if len(voices) > len(free):
            voices = sorted(voices, key=lambda c: -V[c].amp[t] * (.8 if c == b else 1))[:len(free)]
        put = {}
        for c in voices:
            if slot.get(c) in free:
                put[c] = slot[c]
                free.remove(slot[c])
        for c in voices:
            if c not in put:
                put[c] = free.pop(0)
        for c in put:
            slot[c] = put[c]
        # the bass on a square (a drum has the noise channel): its own octave, tick by tick; the same
        # note as another square: one square for both (two could cancel each other)
        pitch = {c: octave_up(V[c].hz[t]) if c == b else V[c].play[t] for c in put}
        loud = {c: V[c].amp[t] * (.8 if pitch[c] > V[c].hz[t] * 1.5 else 1) for c in put}
        if b in put:
            for c in put:
                if c != b and abs(math.log(pitch[c] / pitch[b])) < SAME / 2:
                    loud[c] = math.hypot(loud[c], loud[b])
                    free.append(put.pop(b))
                    break

        def square(s, hz_, amp, p):
            nonlocal pan
            tone[s] = G.period(hz_)
            att[s] = G.att_of(amp * back)
            pan |= (p >> 1) << (4 + s) | (p & 1) << s

        for c, s in put.items():
            square(s, pitch[c], loud[c], V[c].pan[t])
        retrig = False
        if as_noise:
            v = V[b]
            tone[2], att[2] = G.period(v.hz[t] * 16), 15
            att[3] = G.att_of(v.amp[t] * o["bass_gain"] * back)
            mode = 3
            pan |= (v.pan[t] >> 1) << 7 | (v.pan[t] & 1) << 3
        elif noise[t] and D["amp"][t] > 0:
            r = D["rate"][t]
            if exact[t]:
                tone[2], att[2] = max(2, min(1023, round(CLOCK / 32 / r))), 15
                mode = 7
            else:
                mode = 4 | min(range(3), key=lambda i: abs(math.log(PRESETS[i] / r)))
            att[3] = G.att_of(D["amp"][t] * back)
            retrig = t == hits[hit[t]][0]
            pan |= (D["pan"][t] >> 1) << 7 | (D["pan"][t] & 1) << 3
        out.append((tone, att, mode, pan, retrig))
    return out


def settings(name):
    return json.loads(SETTINGS.read_text()).get(name, {}) if SETTINGS.exists() else {}


def options(name):
    return {**OPT, **settings(name)}


def convert(name, key_frame=None, **over):
    """(stem, song, chunks); key_frame: a frame that writes every register (the loop start)"""
    stem, song = next((n, s) for n, s in gba.songs(name) if n.lower() == name.lower())
    hz, n = song["hz"], song["ticks"]
    o = {**options(stem), **over}
    V, D = extract(stem, song, o)
    ticks = arrange(V, D, hz, o)
    st = G.Stream()
    t, state = 0, None
    for f in range(int(n / hz * FRAME_RATE)):
        want = min(int((f + 1) * hz / FRAME_RATE), n)
        # songs faster than the frames: the tick that starts a drum hit counts, else the last one
        due = range(t, want)
        retrig = False
        if due:
            hit = next((k for k in due if ticks[k][4]), None)
            state = ticks[hit if hit is not None else due[-1]]
            retrig = hit is not None
            t = want
        if f == key_frame:
            st.reset()
        if state:
            st.frame(*state[:4], retrig)
        else:
            st.chunks.append(b"\0")             # before a slow song's first tick
    return stem, song, st.chunks


def hand_made(vgm):
    """Frames of a song arranged by hand for the Game Gear (Furnace's VGM export)"""
    import gg_stream
    ev, total = gg_stream.parse_vgm(str(vgm))
    n = int(total * FRAME_RATE / 44100) + 1
    st, per = G.Stream(), [[] for _ in range(n)]
    for t, kind, b in ev:
        per[min(int(t * FRAME_RATE / 44100), n - 1)].append((kind, b))
    tone, att, pan, mode, reg = [0] * 3, [15] * 4, 0xFF, None, None
    for fr in per:
        re = False
        for kind, b in fr:
            if kind == "pan":
                pan = b
            elif b & 0x80:
                reg = b >> 5 & 3
                if b & 0x10:
                    att[reg], reg = b & 15, None
                elif reg == 3:
                    mode, re, reg = b & 7, True, None
                else:
                    tone[reg] = tone[reg] & 0x3F0 | b & 15
            elif reg is not None:
                tone[reg] = (b & 0x3F) << 4 | tone[reg] & 15
        st.frame(tone, att, mode, pan, re)
    return st.chunks
