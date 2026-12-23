#!/usr/bin/env python3
"""The converted modules against libopenmpt (ffmpeg): how alike the spectra are, moment by moment. python ws/tools/check_xm.py [name ...]"""
import subprocess
import sys
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import numpy as np

import xm

HERE = Path(__file__).parent


def ref(p, secs):
    a = subprocess.run(["ffmpeg", "-v", "error", "-f", "libopenmpt", "-i", str(p), "-t", str(secs), "-ac", "1", "-ar", str(xm.RATE), "-f", "f32le", "-"], capture_output=True).stdout
    return np.frombuffer(a, "<f4").astype(float)


def spec(x):
    f = np.lib.stride_tricks.sliding_window_view(x, 1024)[::512] * np.hanning(1024)
    s = abs(np.fft.rfft(f, axis=1))
    e = np.unique(np.geomspace(3, 440, 40).astype(int))
    return np.sqrt(np.add.reduceat(s ** 2, e, axis=1)[:, :-1])


def one(p):
    s = xm.Song(p)
    x, r = s.voices(60).sum(0), ref(p, 60)
    # (libopenmpt's ticks are whole samples of 48 kHz: a little faster)
    k = int(48000 * 2.5 / xm.load(p)['bpm']) / (48000 * 2.5 / xm.load(p)['bpm'])
    x = np.interp(np.arange(int(len(x) * k)) / k, np.arange(len(x)), x) if k < 1 else x
    n = min(len(x), len(r))
    a, b = spec(x[:n]), spec(r[:n])
    a, b = a / np.sqrt((a ** 2).mean()), b / np.sqrt((b ** 2).mean())
    c = [np.corrcoef(u, v)[0, 1] for u, v in zip(a, b) if v.max() > .05]
    e = np.corrcoef(np.sqrt((a ** 2).sum(1)), np.sqrt((b ** 2).sum(1)))[0, 1]
    return "%-10s %d ch, %5.1f s, loop at tick %d, samples %3d KB, largest %2d KB; spectrum alike %.3f (worst tenth %.2f), loudness alike %.3f %s" % (
        p.stem, s.nc, sum(t[0] for t in s.ticks) / xm.RATE, s.loop, sum(len(q[0]) for q in s.smp) >> 10, max(len(q[0]) for q in s.smp) >> 10,
        np.mean(c), np.quantile(c, .1), e, s.unknown or "")


if __name__ == "__main__":
    ps = [HERE.parent / "music" / (n + ".xm") for n in sys.argv[1:]] or sorted((HERE.parent / "music").glob("*.xm"))
    with ProcessPoolExecutor(5) as ex:
        for t in ex.map(one, ps):
            print(t, flush=True)
