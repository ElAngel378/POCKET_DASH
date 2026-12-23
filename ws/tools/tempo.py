#!/usr/bin/env python3
"""How much faster each module has to play, and how far in it starts, to go with the levels as the Game Boy's song does (trackers only know
whole beats a minute). Harmony and beginnings of notes of both are compared, stretch by stretch. Prints the table TEMPO of music.py."""
import re
import subprocess
import sys
import tempfile
from concurrent.futures import ProcessPoolExecutor

import numpy as np

import xm
from music import CUT, MODULES, ROOT

FURNACE = ROOT.parent / "fur2gb" / ".build" / "furnace-0682-build" / "furnace.exe"
HOP = 120                                           # 10 ms


def features(x):
    f = np.lib.stride_tricks.sliding_window_view(x, 2048)[::HOP] * np.hanning(2048)
    s = abs(np.fft.rfft(f, axis=1))
    hz = np.arange(1025) * xm.RATE / 2048
    k = (hz > 60) & (hz < 2500)
    c = np.round(12 * np.log2(hz[k] / 440)).astype(int) % 12
    r = np.stack([s[:, k][:, c == i].sum(1) for i in range(12)], 1)
    r /= 1e-9 + np.linalg.norm(r, axis=1, keepdims=True)
    d = np.maximum(0, r[3:] - r[:-3]).sum(1)
    d = np.concatenate([np.zeros(3), d])
    return r - r.mean(0), d


def one(a):
    gb, name = a
    fur = {re.sub(r"[^a-z0-9]", "", f.stem.lower()): f for f in (ROOT / "music" / "Furnace").glob("*.fur")}[gb]
    with tempfile.TemporaryDirectory() as t:
        subprocess.run([str(FURNACE), "-loops", "0", "-output", t + "/s.wav", str(fur)], capture_output=True)
        r = subprocess.run(["ffmpeg", "-v", "error", "-i", t + "/s.wav", "-ac", "1", "-ar", str(xm.RATE), "-f", "f32le", "-"], capture_output=True).stdout
    A, da = features(np.frombuffer(r, "<f4").astype(float))
    m_ = xm.Song(ROOT / "ws" / "music" / (name + ".xm"))
    if name in CUT:
        del m_.ticks[slice(*CUT[name])]
    B, db = features(m_.voices().sum(0))
    n, w, m = min(len(A), len(B)), 800, 140
    at = np.arange(0, n - w - m, 400)
    score = np.full((len(at), 2 * m + 1), 0.0)
    for i, a0 in enumerate(at):
        p, dp = A[a0:a0 + w], da[a0:a0 + w]
        for j in range(2 * m + 1):
            b0 = a0 + j - m
            if b0 >= 0:
                q, dq = B[b0:b0 + w], db[b0:b0 + w]
                score[i, j] = (p * q).sum() / (1e-9 + np.sqrt((p ** 2).sum() * (q ** 2).sum())) + np.corrcoef(dp, dq)[0, 1]
    best = (-1e9,)
    for slope in np.arange(-.004, .0141, .0001):
        lag = slope * (at + w / 2)
        for o in range(-20, 31):
            j = np.round(o + lag).astype(int) + m
            ok = (j >= 0) & (j <= 2 * m)
            v = score[np.arange(len(at))[ok], j[ok]].sum()
            best = max(best, (v, slope, o))
    _, slope, o = best
    j = np.round(o + slope * (at + w / 2)).astype(int) + m
    left = [int(score[i, max(0, q - 12):q + 13].argmax()) - min(12, q) for i, q in enumerate(j)]
    return name, slope, o * 10, left


if __name__ == "__main__":
    with ProcessPoolExecutor(5) as ex:
        for n, s, o, left in ex.map(one, ((g, m) for g, m in MODULES.items() if not sys.argv[1:] or m in sys.argv[1:])):
            print('    "%s": (%.4f, %d),' % (n, 1 + s, o), "     # what is left, in 10 ms:", *left, flush=True)
