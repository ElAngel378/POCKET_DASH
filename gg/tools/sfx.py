#!/usr/bin/env python3
"""The GBC's recorded sounds (play, quit, level complete) for the Game Gear's sound chip: each frame the
squares (and noise) whose spectrum comes closest to the recording's. They play over the song (gg/src/play.c
vbl), which gives up the channels in the sound's mask meanwhile.

data: mask of its channels, then each frame: count, register writes; 0xFF: over
    python gg/tools/sfx.py      convert, write gg/build/sfx_*.wav to listen to (recording, then the chip's)
"""
import hashlib
import json
import re
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
RATE, HI, FRAME = 8192, 8192 * 8, 59736 / 3579545
CLOCK = 3579545 / 32
WIN = 1024
SOUNDS = (      # name, file, array, channels
    ("PLAY", "sfx_data.c", "play_sound_data", (2, 1)),
    ("QUIT", "sfx_data.c", "quit_sound_data", (2, 1)),
    ("DONE", "level_complete_sfx.c", "level_complete_sfx_data", (2, 1, 0, 3)))
PEAK = 6.2                                      # a square at full volume, in steps of the 4-bit recording
PERIODS = [round(CLOCK / (440 * 2 ** (k / 24))) for k in range(-46, 80)]    # quarter tones, 117 Hz..
BANDS = 110 * 2 ** (np.arange(0, 125) / 24)


def recording(f, name):
    t = (ROOT / "src/sfx" / f).read_text(encoding="utf8")
    b = re.search(name + r"\[[^\]]*\]\s*=\s*\{(.*?)\}", t, re.S).group(1)
    x = np.array([n for v in re.findall(r"0x[0-9a-fA-F]+|\b\d+\b", b) for n in (int(v, 0) >> 4, int(v, 0) & 15)], float)
    return x - x.mean()


def lfsr(n):
    r, out = 0x8000, []
    for _ in range(n):
        out.append(r & 1)
        r = r >> 1 | ((r ^ r >> 3) & 1) << 15
    return np.array(out) * 2.0 - 1


NOISE = lfsr(65536)
KNEE = np.arange(WIN // 2 + 1) * RATE / WIN
_k = KNEE.copy()
_k[(_k > 20) & (_k < 110)] *= 2                 # (lower than the chip can: an octave up)
_k[_k < 110] = 1
MAP = np.exp(-0.5 * (24 * np.log2(_k[None, :] / BANDS[:, None]) / 0.8) ** 2)
HANN = np.hanning(WIN)


def spec(x):
    return MAP @ (np.abs(np.fft.rfft(x * HANN)) / WIN * 4) ** 2


def low(x):                                     # HI -> RATE, without what is over its half
    X = np.fft.rfft(x)
    X[len(x) // 16:] = 0
    return np.fft.irfft(X, len(x))[::8]


def wave(kind, v, n):
    t = np.arange(n) / HI
    if kind == "n":
        return NOISE[(t * (CLOCK / (16 << v))).astype(int) % 65536]
    return np.where((t * CLOCK / v) % 1 < 0.5, 1.0, -1.0)


def templates():
    n = WIN * 8 * 8
    mean = lambda x: np.mean([spec(x[i:i + WIN]) for i in range(0, len(x) - WIN + 1, WIN // 2)], axis=0)
    return (np.array([mean(low(wave("t", p, n))) for p in PERIODS]),
            np.array([mean(low(wave("n", v, n))) for v in range(3)]))


VOL = np.array([10 ** (-v / 10) for v in range(15)] + [0.0]) * PEAK
Q = 0.3


def fit(x, channels, T, N):
    """[[(template, volume)] per channel] per frame"""
    frames, state = [], [(0, 15)] * len(channels)
    n = int(len(x) / RATE / FRAME) + 1
    pad = np.concatenate([np.zeros(WIN), x, np.zeros(WIN * 2)])
    for f in range(n):
        c = int((f + 0.5) * FRAME * RATE) + WIN
        w = pad[c - WIN // 2:c + WIN // 2]
        near, wide = np.mean(pad[c - 90:c + 90] ** 2), np.mean(w ** 2 * HANN ** 2) / np.mean(HANN ** 2)
        P = spec(w) * min(8.0, near / (wide + 1e-6))
        goal = P ** Q
        last = list(state)
        if f == 0:
            state = [(0, 15)] * len(channels)
        for _ in range(4):
            for i, ch in enumerate(channels):
                A = N if ch == 3 else T
                rest = sum(((N if channels[j] == 3 else T)[k] * VOL[v] ** 2 for j, (k, v) in enumerate(state) if j != i), np.zeros(len(P)))
                M = rest[None, None, :] + A[:, None, :] * (VOL ** 2)[None, :, None]
                cost = ((M ** Q - goal) ** 2).sum(axis=2)
                tot = (goal ** 2).sum() + 1e-6
                if f and last[i][1] < 15:       # steady notes rather than wobbling ones
                    pen = np.full(len(A), 0.03 * tot)
                    pen[last[i][0]] = 0
                    cost = cost + pen[:, None]
                k, v = np.unravel_index(np.argmin(cost), cost.shape)
                state[i] = (int(k), int(v))
        frames.append(list(state))
    return frames


def stream(frames, channels):
    out, noise = [sum(1 << c for c in channels)], None
    for fr in frames:
        w = []
        for (k, v), ch in zip(fr, channels):
            if v < 15:
                if ch < 3:
                    p = PERIODS[k]
                    w += [0x80 | ch << 5 | p & 15, p >> 4]
                elif k != noise:
                    noise = k
                    w += [0xE4 | k]
            w += [0x90 | ch << 5 | v]
        out += [len(w)] + w
    return bytes(out + [0xFF])


def play(data):
    """the chip's sound of a stream, 8 bits at HI"""
    per, vol, nz, i, y = [1, 1, 1], [15] * 4, 0, 1, []
    ph, m = [0.0] * 4, round(FRAME * HI)
    while data[i] != 0xFF:
        ch = 0
        for b in data[i + 1:i + 1 + data[i]]:
            if b & 0x80:
                ch = b >> 5 & 3
                if b & 0x10: vol[ch] = b & 15
                elif ch < 3: per[ch] = per[ch] & 0x3F0 | b & 15
                else: nz = b & 3
            else:
                per[ch] = per[ch] & 15 | b << 4
        i += 1 + data[i]
        s = np.zeros(m)
        for c in range(4):
            fr = CLOCK / per[c] if c < 3 else CLOCK / (16 << nz)
            t = ph[c] + np.arange(m) * fr / HI
            s += VOL[vol[c]] * (np.where(t % 1 < 0.5, 1.0, -1.0) if c < 3 else NOISE[t.astype(int) % 65536])
            ph[c] = ph[c] + m * fr / HI
        y.append(s)
    return low(np.concatenate(y)[:len(y) * m // 16 * 16])


def make():
    """{name: data} (kept in gg/build until something changes)"""
    key = hashlib.md5(Path(__file__).read_bytes() + b"".join((ROOT / "src/sfx" / s[1]).read_bytes() for s in SOUNDS)).hexdigest()
    c = ROOT / "gg/build/sfx.json"
    if c.exists():
        j = json.loads(c.read_text())
        if j["key"] == key:
            return {k: bytes.fromhex(v) for k, v in j["data"].items()}
    T, N = templates()
    with ThreadPoolExecutor(3) as ex:
        fr = list(ex.map(lambda s: fit(recording(*s[1:3]), s[3], T, N), SOUNDS))
    d = {s[0]: stream(f, s[3]) for s, f in zip(SOUNDS, fr)}
    c.write_text(json.dumps({"key": key, "data": {k: v.hex() for k, v in d.items()}}))
    return d


if __name__ == "__main__":
    import wave as W
    for (n, f, a, _), d in zip(SOUNDS, make().values()):
        x, y = recording(f, a), play(d)
        m = min(len(x), len(y))
        e = [np.sqrt(np.mean(v[i:i + 1024] ** 2)) for v in (x, y) for i in range(0, m - 1024, m // 6)]
        c = [np.corrcoef(spec(x[i:i + WIN]) ** Q, spec(y[i:i + WIN]) ** Q)[0, 1] for i in range(0, m - WIN, WIN // 2)]
        print(n, len(d), "bytes; loudness", np.round(e[:len(e) // 2], 1), np.round(e[len(e) // 2:], 1), "spectrum match %.2f (worst %.2f)" % (np.mean(c), min(c)))
        with W.open(str(ROOT / ("gg/build/sfx_%s.wav" % n.lower())), "wb") as w:
            w.setparams((1, 2, RATE, 0, "NONE", ""))
            z = np.concatenate([x, np.zeros(4096), y])
            w.writeframes((z / max(abs(z)) * 30000).astype("<i2").tobytes())
    sys.exit(0)
