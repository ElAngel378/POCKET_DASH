#!/usr/bin/env python3
"""The converted songs against Furnace's own sound of each channel: is each as loud as it should be, frame by frame, and does it
have the right pitch? Usage: python ws/tools/check_music.py [-v] song ..."""
import hashlib
import struct
import subprocess
import sys
import wave
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import numpy as np

import songs as S


def frames(name):
    """per frame: {port: value}, the waveforms of channels 1..4"""
    d = (S.OUT / ("song_%s.bin" % name)).read_bytes()
    n = struct.unpack_from("<H", d, 4)[0]
    w = [d[6 + 16 * i:22 + 16 * i] for i in range(n)]
    p, st, wv, out = 6 + 16 * n, {}, [0] * 4, []
    while True:
        k = d[p]
        p += 1
        if k == 253:
            p = (p // 65536 + 1) * 65536
            continue
        if k >= 254:
            return out
        for _ in range(k):
            a, v = d[p], d[p + 1]
            p += 2
            if a >= 0xC0:
                wv[a & 3] = v | (a & 0x3C) >> 2 << 8
            else:
                st[a] = v
        out.append((dict(st), [w[i] for i in wv]))


def one(name, verbose):
    fur = {S.ident(f.stem): f for f in (S.ROOT / "music" / "Furnace").glob("*.fur")}[name]
    fr = frames(name)
    text = [name]
    tmp = S.ROOT / "ws" / "build" / "music" / hashlib.sha256(fur.read_bytes()).hexdigest()[:16]     # (kept: rendering takes a while)
    if not (tmp / "done").exists():
        tmp.mkdir(parents=True, exist_ok=True)
        subprocess.run([str(S.FURNACE), "-loops", "0", "-outmode", "perchan", "-output", str(tmp / "s.wav"), str(fur)],
                       capture_output=True, timeout=300)
        (tmp / "done").write_text("")
    if True:
        for ch in range(4):
            with wave.open(str(tmp / ("s_c0%d.wav" % (ch + 1)))) as w:
                sr, nc = w.getframerate(), w.getnchannels()
                x = np.frombuffer(w.readframes(w.getnframes()), "<i2").astype(float).reshape(-1, nc).max(1)
            n = min(len(fr), int(len(x) / sr * S.FPS))
            real = np.array([np.ptp(x[int(f / S.FPS * sr):int((f + 1) / S.FPS * sr) + 1]) for f in range(n)])
            mine = np.zeros(n)
            for f in range(n):
                st, wv = fr[f]
                v = st.get(0x88 + ch, 0)
                h = 15 if ch == 3 else max(max(b >> 4, b & 15) for b in wv[ch]) - min(min(b >> 4, b & 15) for b in wv[ch])
                mine[f] = max(v >> 4, v & 15) * h / 15
            on = (real > real.max() * .02) | (mine > 0)
            if not on.any():
                continue
            still = (mine > 2) & (real > 0) & np.logical_and.reduce([np.roll(mine, i) == mine for i in (-2, -1, 1, 2)])
            k = np.median(real[still] / mine[still]) if still.any() else np.median(real[on]) / max(1, np.median(mine[on]))
            r = real / k
            # (a change in the middle of a frame shows in both)
            lo = np.minimum.reduce([np.roll(mine, s) for s in (-1, 0, 1)]) - 1.2
            hi = np.maximum.reduce([np.roll(mine, s) for s in (-1, 0, 1)]) + 1.2
            bad = on & ((r < lo) | (r > hi))
            if verbose:
                i = np.flatnonzero(bad)
                text.append("   channel %d: %s" % (ch + 1, " ".join("%d:%.1f/%.1f" % (f, mine[f], r[f]) for f in i[:: max(1, len(i) // 14)])))
            good_pitch = tot = 0
            if ch < 3:
                for f in range(3, n - 5, 7):
                    if mine[f] < 3 or any(fr[f + j][0].get(0x80 + 2 * ch) != fr[f][0].get(0x80 + 2 * ch) for j in range(-1, 4)):
                        continue
                    y = x[int(f / S.FPS * sr):int((f + 3) / S.FPS * sr)]
                    y = y - y.mean()
                    d = fr[f][0][0x80 + 2 * ch] | fr[f][0][0x81 + 2 * ch] << 8
                    b = fr[f][1][ch]
                    c = 4 if b[:4] == b[4:8] else 2 if b[:8] == b[8:] else 1
                    hz = S.CLOCK / (2048 - d) / 32 * c
                    if hz > 6000 or not y.any():
                        continue
                    lag = sr / hz                       # does the sound repeat after one period?
                    if lag * 2 > len(y):
                        continue
                    i = np.arange(len(y) - int(lag) - 2)
                    z = np.interp(i + lag, np.arange(len(y)), y)
                    tot += 1
                    good_pitch += np.corrcoef(y[i], z)[0, 1] > .8
            text.append("   channel %d: %5d frames with sound, %4.1f%% not as loud as Furnace%s" % (
                ch + 1, on.sum(), 100 * bad.sum() / on.sum(), "; pitch right in %d of %d" % (good_pitch, tot) if tot else ""))
    return "\n".join(text)


if __name__ == "__main__":
    names = [a for a in sys.argv[1:] if a != "-v"] or ["stereomadness"]
    with ProcessPoolExecutor(4) as ex:
        for t in ex.map(one, names, ["-v" in sys.argv] * len(names)):
            print(t, flush=True)
