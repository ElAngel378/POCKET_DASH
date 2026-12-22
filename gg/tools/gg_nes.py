"""What a NES song plays, frame by frame, from its APU writes (Mesen's log of FamiStudio's NSF
export: [[(register - 0x4000, value)...] per frame]): input for gg_arrange.py. The sample channel is
Famidash's kick, snare and tuned bass (gg_nes_samples.json)."""
import json
from pathlib import Path

import numpy as np

CPU = 1789773
SAMPLES = json.loads(Path(__file__).with_name("gg_nes_samples.json").read_text())
NOISE = [4, 8, 16, 32, 64, 96, 128, 160, 202, 254, 380, 508, 762, 1016, 2034, 4068]
DPCM = [428, 380, 340, 320, 286, 254, 226, 214, 190, 160, 142, 128, 106, 84, 72, 54]
FPS = 60.0988


def decode(hexdata):
    """A sample's level (0..127) bit by bit"""
    b = np.unpackbits(np.frombuffer(bytes.fromhex(hexdata), np.uint8), bitorder="little").astype(int)
    out, v = np.zeros(len(b)), 64
    for i, x in enumerate(b):
        v += 2 if x and v < 126 else -2 if not x and v > 1 else 0
        out[i] = v
    return out


def envelope(name, rate):
    """Peak to peak level per frame against a full pulse, played at this rate"""
    x = decode(SAMPLES[name])
    step = CPU / DPCM[rate] / FPS
    w = max(step, CPU / DPCM[rate] / 50)
    e = np.array([np.ptp(x[int(f * step):int(f * step + w)]) for f in range(int(len(x) / step))])
    e = np.maximum.accumulate(e[::-1])[::-1]          # (its waves aren't as long as frames: no ripple)
    return e / 22638 * 159.79 * .55 / .1488


def load(path):
    """(seconds, {"address,length": sample}, log) of a file gg_nes_extract.py wrote"""
    import gzip
    d = json.loads(gzip.decompress(Path(path).read_bytes()))
    return d["seconds"], d["samples"], [[(int(w[i:i + 2], 16), int(w[i + 2:i + 4], 16)) for i in range(0, len(w), 4)]
                                        for w in d["log"]]


def calls(log):
    """One entry per call of the song's player: Mesen's frames sometimes hold none or two"""
    out = []
    for w in log:
        if sum(a == 8 for a, _ in w) == 2:
            i = next(i for i, x in enumerate(w) if x[0] == 8) + 1
            while i < len(w) and w[i][0] in (0xA, 0xB, 0xC, 0xE, 0xF):
                i += 1
            out += [w[:i], w[i:]]
        elif w:
            out.append(list(w))
    return out


def replay(log):
    """per frame: dict of arrays"""
    n = len(log)
    r = [0] * 0x18
    o = {k: np.zeros(n, int) for k in ("p1", "p2", "tri", "v1", "v2", "d1", "d2", "ton", "nv", "np", "nm", "dt", "on")}
    keys = [None] * n
    for f, w in enumerate(log):
        for a, v in w:
            if a < 0x18:
                r[a] = v
            if a == 0x15 and v & 16:
                o["dt"][f] = 1
                keys[f] = (r[0x10], r[0x12], r[0x13])
        en = r[0x15]
        for c, (p, vv, d) in enumerate((("p1", "v1", "d1"), ("p2", "v2", "d2"))):
            b = 4 * c
            o[p][f] = r[b + 2] | (r[b + 3] & 7) << 8
            o[vv][f] = (r[b] & 15) * (en >> c & 1) * (o[p][f] >= 8)
            o[d][f] = r[b] >> 6
        o["tri"][f] = r[0xA] | (r[0xB] & 7) << 8
        o["ton"][f] = (en >> 2 & 1) and (r[8] & 0x7F) > 0
        o["nv"][f] = (r[0xC] & 15) * (en >> 3 & 1)
        o["np"][f], o["nm"][f] = r[0xE] & 15, r[0xE] >> 7
        o["on"][f] = en >> 4 & 1
    return o, keys


# ---- the voices for gg_arrange.arrange
BASE = {n: 440 * 2 ** ((m - 69) / 12) for n, m in (("A#", 46), ("B", 47), ("C", 48), ("C#", 49), ("D", 50))}
KICK, SNARE = 689, 1041                   # bytes: Famidash's two drum samples; the rest is its bass
KICK_HZ = [247, 165, 123, 109.6, 109.6]   # the kick of the user's own Dry Out


def pulse(v):
    return np.where(v > 0, 95.88 / (8128 / np.maximum(v, 1) + 100), 0) / .1488


def voices(log, o):
    """(V, D, info): bass, kick, pulse 1, pulse 2, triangle; and the noise"""
    import gg_arrange as R
    r, keys = replay(log)
    n = len(keys)
    V = [R.Voice(n) for _ in range(5)]
    duty = np.array([R.G.DUTY_AMP[d] for d in range(4)])
    ev = np.array([(p := R.pulse_power(d))[1::2].sum() / p.sum() for d in range(4)])
    for c, (p, v, d) in enumerate((("p1", "v1", "d1"), ("p2", "v2", "d2"))):
        V[c].hz = CPU / 16 / (r[p] + 1.0)
        V[c].amp = pulse(r[v]) * duty[r[d]]
        V[c].even = ev[r[d]]
        up = (np.diff(r[v], prepend=0) >= 3) | (np.abs(np.diff(np.log2(V[c].hz), prepend=0)) > .04)
        V[c].trig = up & (r[v] > 0)
    V[2].hz = CPU / 32 / (r["tri"] + 1.0)
    V[2].amp = np.where((r["ton"] > 0) & (r["tri"] > 2), o["triangle"], 0)
    V[2].trig = np.diff((V[2].amp > 0).astype(int), prepend=0) > 0
    # the samples
    size = [k and k[2] * 16 + 1 for k in keys]
    names, bass = o["bass_samples"], {}
    for k in {k for k, s in zip(keys, size) if k and s not in (KICK, SNARE)}:
        b = names.get("%d,%d" % (k[1], k[2]), "").replace("fdbass ", "")
        if b in BASE:
            rate = k[0] & 15
            bass[k] = (BASE[b] * 54 / DPCM[rate], envelope("fdbass " + b, rate))
    cur = None
    snare = np.zeros(n)
    kick = np.zeros(n, bool)
    for f in range(n):
        if keys[f]:
            cur = (f, *bass[keys[f]]) if keys[f] in bass else None
            if size[f] == KICK:
                kick[f] = True
                for i, h in enumerate(KICK_HZ):
                    if f + i < n and (i == 0 or not keys[f + i]):
                        V[4].hz[f + i], V[4].amp[f + i] = h, o["kick"]
                V[4].trig[f] = True
            elif size[f] == SNARE:
                for i, a in enumerate((1, .8, .8, .56, .4, .25)):
                    if f + i < n and (i == 0 or not keys[f + i]):
                        snare[f + i] = a
            elif cur:
                V[3].trig[f] = True
        if cur:
            if not r["on"][f]:
                cur = None
                continue
            V[3].hz[f] = cur[1]
            a = cur[2][f - cur[0]] * o["dpcm"] if f - cur[0] < len(cur[2]) else 0
            V[3].amp[f] = min(a, 1.3) if a > .06 else 0
    V[4].hz[V[4].hz == 0] = 109.6
    V[3].hz[V[3].hz == 0] = 55
    for v in V:
        v.pan[:] = 3
    # ---- the same low note on several channels is one bass: the lowest channel plays it
    low = np.stack([v.hz for v in V[:4]], 1)
    amp = np.stack([v.amp for v in V[:4]], 1)
    B = R.Voice(n)
    is_low = (amp > 0) & (low < o["bass_max"])
    B.pan[:] = 3
    last = 0.0
    for f in range(n):
        c = np.flatnonzero(is_low[f])
        B.hz[f] = last or 55
        if not len(c):
            continue
        h = low[f, c].min()
        # one channel of the bass ends before the others: the note stays in its octave
        if last and any(abs(np.log2(low[f, k] / last) % 1 - 0) < .03 or abs(np.log2(low[f, k] / last) % 1) > .97 for k in c) \
                and not V[3].trig[f] and h > last * 1.9 and f and B.amp[f - 1] > 0 and \
                not any(V[k].trig[f] for k in c):
            h = last
        same = [k for k in c if min((q := abs(np.log2(low[f, k] / h))) % 1, 1 - q % 1) < .03]
        B.hz[f] = last = h
        B.amp[f] = min(np.sqrt((amp[f, same] ** 2).sum()), 1.2)
        B.even[f] = .3
        B.trig[f] = any(V[k].trig[f] for k in same)
        for k in same:
            V[k].amp[f] = 0
    # ---- noise
    nv = r["nv"].astype(float)
    na = nv / 15 * o["noise"]
    rate = np.array([CPU / NOISE[p] for p in r["np"]])
    trig = (np.diff(nv, prepend=0) >= 2) & (nv > 0)
    sn = snare * o["snare"]
    m = sn > na
    rate = np.where(m & (na < sn * .4), 6991.0, rate)
    na = np.maximum(na, sn)
    trig |= (np.diff((snare == 1).astype(int), prepend=0) > 0)
    # a kick's noise click, if the song has none there
    for f in np.flatnonzero(kick):
        if na[f:f + 2].max() < .3:
            na[f:f + 2] = np.maximum(na[f:f + 2], [.7, .35][:len(na[f:f + 2])])
            rate[f:f + 2] = 3496.0
            trig[f] = True
    D = dict(rate=rate, amp=na, pan=np.full(n, 3), trig=trig)
    V = [B, V[4], V[0], V[1], V[2]]
    V[1].kick = True
    V[2].first = V[3].first = 1.4       # the pulses have the tunes, the triangle fills chords
    V[4].first = .6
    # two channels on one note: one square, the other one is free
    for a, b in ((V[2], V[3]), (V[2], V[4]), (V[3], V[4])):
        m = (a.amp > 0) & (b.amp > 0) & (np.abs(np.log2(a.hz / b.hz)) < .009)
        up = m & (b.amp > a.amp)
        a.trig |= m & b.trig
        a.even = np.where(up, b.even, a.even)
        a.amp = np.where(m, np.minimum(np.hypot(a.amp, b.amp), 1), a.amp)
        b.amp = np.where(m, 0, b.amp)
    return V, D


def hits(log, names):
    """[(frame, 2 kick / 1 other hit)] of the drums"""
    r, keys = replay(log)
    out = []
    up = np.diff(r["nv"], prepend=0) >= 3
    # songs that hardly use the kick sample: the noise's accents are the strong ones
    kicks = sum(k is not None and names.get("%d,%d" % k[1:]) == "fdkick" for k in keys)
    accent = np.median(r["nv"][up]) + 3 if up.any() and kicks < len(keys) / FPS * .5 else 99
    for f, k in enumerate(keys):
        s = names.get("%d,%d" % k[1:], "") if k else ""
        c = 2 if s == "fdkick" or (up[f] and r["nv"][f] >= accent) else 1 if s == "snare" or up[f] else 0
        if c and not (out and f - out[-1][0] < 4 and out[-1][1] >= c):
            out.append((f, c))
    return out


def length(log, secs):
    """Calls in one pass of the song (secs: the WAV export's length, a little short): to where it goes
    quiet, or where it starts again"""
    r, _ = replay(log)
    n = int(secs * FPS)
    on = (r["v1"] > 0) | (r["v2"] > 0) | (r["ton"] > 0) | (r["nv"] > 0)
    if not on[-20:].any():
        return int(np.flatnonzero(on)[-1]) + 4

    def same(L):
        m = min(80, len(log) - L)
        return sum((np.abs(r[k][L:L + m] - r[k][:m]) <= (3 if k[0] == "p" else 1)).mean() for k in ("p1", "p2", "v1", "v2", "nv", "np"))
    return max(range(n - 40, len(log) - 30), key=same)
