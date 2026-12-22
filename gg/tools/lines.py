#!/usr/bin/env python3
"""Sprites on a line, by what they belong to: how often a level goes over the Game Gear's 8, and would without its
still decorations (painted into the background). Usage: python gg/tools/lines.py ROM level ..."""
import sys, io, contextlib
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent))
import route as R, convert as C
def cameras(n):
    return [tuple(map(int, l.split()[1:])) for l in R.run(sys.argv[1], n) if l.startswith("CAM")]


def one(n, cams):
    with contextlib.redirect_stdout(io.StringIO()):
        r = C.convert(n, 0)
    res = []
    for mode in range(3):
        bad = lost = worst = 0
        for x, yb in cams:
            v, L = max(x - 32, 0), [0] * 144
            top = yb + 23
            L2 = L
            for ox, oy, o, st in r["shown"]:
                if not -80 < ox - v < 170:
                    continue
                still = o >= 38 and len(set(map(tuple, st))) == 1
                if mode == 1 and still or mode == 2 and o >= 38:
                    continue
                for dx, dy, _ in st[0]:
                    s = ox + dx - v
                    if -7 <= s - 1 < 160:
                        for l in range(max(oy + dy - top, 0), min(oy + dy - top + 16, 144)):
                            L2[l] += 1
            m = max(L) + 2
            worst = max(worst, m)
            bad += m > 8
        res.append("%4.1f%% (most %d)" % (100 * bad / len(cams), worst))
    return "%-20s over 8: now %s; still decorations in the background %s; no decorations as sprites %s" % (n, *res)
if __name__ == "__main__":
    with ThreadPoolExecutor(5) as ex:
        for n, cams in zip(sys.argv[2:], ex.map(cameras, sys.argv[2:])):
            print(one(n, cams))
