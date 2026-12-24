#!/usr/bin/env python3
"""Every level once, with the console's measured timing: late frames, and where the 64 sprites do not do. Usage: python ngpc/tools/limits.py [levels]"""
import sys
from concurrent.futures import ProcessPoolExecutor

from compare import level_names
from emu import A, Emu


def one(name):
    e = Emu().enter(name)
    late, lost, most, was, wl = [], [], 0, 0, 0
    for f in range(6500):
        e.set("debug_mode", 1)
        x = e.w("cam_px") if f > 40 else 0
        e.run(1, A if x % 150 < 40 or x % 370 < 9 else 0)
        d, l = e.w("drops"), e.w("spr_lost")
        if d > was:
            late.append(x)
        if l != wl:
            lost.append(x)
        was, wl = d, l
        most = max(most, e.r("spr_n"))
        if e.w("place"):                # LEVEL COMPLETE
            break
    else:
        return "%-20s NOT AT ITS END" % name
    g = []
    for x in lost:
        if g and x - g[-1][1] < 40:
            g[-1][1] = x
        else:
            g.append([x, x])
    return "%-20s late frames: %d %s; most sprites %d; no room in %d frames %s" % (name, len(late), late[:8], most, len(lost), g[:8])


if __name__ == "__main__":
    with ProcessPoolExecutor(5) as ex:
        for t in ex.map(one, sys.argv[1:] or level_names()):
            print(t, flush=True)
