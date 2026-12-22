#!/usr/bin/env python3
"""The GBC's play and quit recordings as samples for the Game Gear (pcm_run in gg/src/shim0.c): one every two
lines, 7866 a second, 131 a frame. The three squares stand still and their volumes add up to the wave.

the bank, by page: 0..2 the volume register writes of each value, 3 the fade table of each frame (from 128 on: no
fade), 4..8 colour bytes at 0..4 quarters, 9.. the samples
    python gg/tools/pcm.py      writes gg/build/pcm_*.wav (recording, then the Game Gear's)
"""
from pathlib import Path

import numpy as np

import sfx

RATE = 3579545 / 456
SOUNDS = (("PLAY", "sfx_data.c", "play_sound_data"), ("QUIT", "sfx_data.c", "quit_sound_data"))
# A square at full volume swings 12.4 steps of the recording. 1.7: some emulators flip a square of period 1
# instead of holding it (half as loud); there a bit softer than the GBC's balance, on the chip a bit louder
GAIN = 1.7 / (2 * sfx.PEAK)
RAMP = 96                                       # samples from and to silence: no pop
LEVEL = np.array([10 ** (-v / 10) for v in range(15)] + [0.0])
TOP = 3.0


def levels():
    """value -> the three volumes whose sum comes closest"""
    c = [(LEVEL[a] + LEVEL[b] + LEVEL[d], a, b, d) for a in range(16) for b in range(a, 16) for d in range(b, 16)]
    s = np.array([x[0] for x in c])
    return [c[int(np.argmin(abs(s - i * TOP / 255)))] for i in range(256)]


def samples(f, name):
    x = sfx.recording(f, name)
    F = np.fft.rfft(np.pad(x, (0, 8192 - len(x) % 8192)))
    n0 = len(x) + 8192 - len(x) % 8192
    n = round(n0 * RATE / sfx.RATE)
    hz = np.arange(len(F)) * sfx.RATE / n0
    F *= np.clip((3900 - hz) / 500, 0, 1)
    y = np.fft.irfft(F[:n // 2 + 1], n) * n / n0
    y = y[:int(len(x) * RATE / sfx.RATE)] * GAIN
    mid = -y.min() + 0.01
    r = (1 - np.cos(np.arange(RAMP) * np.pi / RAMP)) / 2 * mid
    y = np.concatenate([r, y + mid])
    y = np.pad(y, (0, -(len(y) + RAMP) % 131), constant_values=mid)
    y = np.concatenate([y, y[-1] * r[::-1] / mid])
    assert y.max() < TOP
    return np.round(y / TOP * 255).astype(int)


def make():
    """-> the bank, defines"""
    L = levels()
    b = b"".join(bytes(0x90 | c << 5 | l[c + 1] for l in L) for c in range(3))
    b += bytes(0x84 + max(0, 4 - max(0, f // 2 + 1)) for f in range(128)) + bytes([0x88] * 128)
    for s in range(5):
        b += bytes(((v >> 4) * s >> 2) << 4 | (v & 15) * s >> 2 for v in range(256))
    D = []
    for n, f, a in SOUNDS:
        s = samples(f, a)
        D += ["#define A_PCM_%s 0x%04Xu" % (n, 0x8000 + len(b)), "#define N_PCM_%s %du" % (n, len(s) // 131)]
        b += bytes(s.tolist())
    assert len(b) <= 16384
    return b.ljust(16384, b"\xff"), D


if __name__ == "__main__":
    import wave as W
    L = np.array([l[0] for l in levels()])
    for n, f, a in SOUNDS:
        x, y = np.repeat(sfx.recording(f, a) * GAIN, 5), np.repeat(L[samples(f, a)], 5)
        y = np.interp(np.arange(int(len(y) * sfx.RATE / RATE)) * RATE / sfx.RATE, np.arange(len(y)), y)
        print(n, len(y) / 5 / 8192, "s")
        z = np.concatenate([x, np.zeros(20000), y]) / 3 * 30000
        with W.open(str(sfx.ROOT / ("gg/build/pcm_%s.wav" % n.lower())), "wb") as w:
            w.setparams((1, 2, 40960, 0, "NONE", ""))
            w.writeframes(z.astype("<i2").tobytes())
