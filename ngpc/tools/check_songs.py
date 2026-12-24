#!/usr/bin/env python3
"""Every note of music/NeoGeoPocket against the Game Gear's version of the song (ngpc/music): the same pitch, or whole octaves lower.
A song that was edited by hand differs of course. Usage: python ngpc/tools/check_songs.py"""
import json
import math
import re
from concurrent.futures import ProcessPoolExecutor

import music_ngpc as M


def one(p):
    name = re.sub(r"[^a-z0-9]", "", p.stem.lower())
    end = M.ends()[name]
    a, _ = M.from_gg((M.MUSIC / "mu_songs.bin").read_bytes(), *json.loads((M.MUSIC / "mu_songs.json").read_text())[name])
    b, _ = M.from_fur(p, end)
    text = []
    for c in range(3):
        n = same = low = off = bottom = 0
        for k in range(1, min(len(a), len(b)) - 1):
            vb = min(b[k][1][c], b[k][2][c])
            va = [min(s[1][c], s[2][c]) for s in a[k - 1:k + 2]]
            if vb == 15 or min(va) == 15:
                continue
            n += 1
            d = min((12 * math.log2(s[0][c] / b[k][0][c]) for s in a[k - 1:k + 2]), key=lambda x: abs(x / 12 - round(x / 12)) + (abs(x) > .5) * .001)
            same += abs(d) < .5
            low += d < -.5 and abs(d - 12 * round(d / 12)) < .5
            if abs(d - 12 * round(d / 12)) >= .5:
                if max(s[0][c] for s in a[k - 1:k + 2]) > 1010 * M.CLOCK / M.GG_CLOCK:
                    bottom += 1                         # the Game Gear's lowest pitch: it could not follow a falling kick
                else:
                    off += 1
        n = max(n, 1)
        text.append("%3d%% same %3d%% octave lower %2d%% deeper than the Game Gear can, %.1f%% other" % (100 * same / n, 100 * low / n, 100 * bottom / n, 100 * off / n))
    return "%-22s %d / %d frames: %s" % (p.stem, len(a), len(b), " | ".join(text))


if __name__ == "__main__":
    with ProcessPoolExecutor(5) as ex:
        for t in ex.map(one, sorted(M.FURS.glob("*.fur"))):
            print(t)
