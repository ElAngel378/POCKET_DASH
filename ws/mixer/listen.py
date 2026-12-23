#!/usr/bin/env python3
"""What comes out of the console, as sound files: the three ways one after the other. python ws/mixer/listen.py [song] [from s] [seconds each]
Prints how far below the music the noise of the rounding is."""
import subprocess
import sys

import numpy as np

import mixtest as mb
import xm


def main():
    name = sys.argv[1] if len(sys.argv) > 1 else "STEREOMA"
    a, d = [float(x) for x in sys.argv[2:4]] or [0, 20]
    _, _, _, _, mult, hw, order, _ = mb.one(name)
    v = xm.Song(mb.B.WS / "music" / (name + ".xm")).voices(a + d)[order][:, int(a * xm.RATE):]
    ideal, out = v.sum(0), []
    q = lambda x, bits: np.floor((x + 32768 + (128 << 8 - bits)) / 2 ** (16 - bits)) - 2 ** (bits - 1)
    out.append(q(ideal * mult[0][0], 8))
    out.append(sum(q(v[2 * k:2 * k + 2].sum(0) * mult[1][k], 4) * hw[k] for k in range(4)))
    u = q(v[1::2].sum(0) * mult[2][1], 8) + 128
    out.append(q(v[0::2].sum(0) * mult[2][0], 8) + (u // 16 * 15 + u % 16 - 120))
    snd = []
    for i, x in enumerate(out):
        x = x - x.mean()
        k = (x * ideal).sum() / (ideal ** 2).sum()
        parts = np.stack([v[0::2].sum(0), v[1::2].sum(0)]) if i == 2 else ideal[None]     # (its halves differ a little in volume: not noise)
        noise = x - np.linalg.lstsq(parts.T, x, rcond=None)[0] @ parts
        print("%s way %d: noise %.0f dB below the music" % (name, i + 1, 10 * np.log10(((k * ideal) ** 2).mean() / (noise - noise.mean()).var())))
        snd += [np.repeat(x / k, 4), np.zeros(24000)]        # (held until the next one, as the console does)
    s = np.concatenate(snd)
    pcm = (s / abs(s).max() * 30000).astype("<i2").tobytes()
    f = mb.OUT / ("%s_3_ways.mp3" % name)
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-f", "s16le", "-ar", "48000", "-ac", "1", "-i", "-", "-b:a", "256k", str(f)], input=pcm)
    print(f)


if __name__ == "__main__":
    main()
