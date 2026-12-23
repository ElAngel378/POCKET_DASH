#!/usr/bin/env python3
"""Where the time goes: the longest frames of a level, by function. Usage: python ngpc/tools/prof.py <level> [frames]"""
import bisect
import sys
from collections import Counter

from compare import level_names
from emu import A, Emu


def go(name, watch=None):
    e = Emu()
    fr, was = [], 0
    names = sorted((a, n) for n, a in e.sym.items() if 0x200000 <= a < 0x220000)
    adr = [a for a, _ in names]
    c = Counter()
    go.by = Counter()
    for f in range(6500):
        if f < 5:
            e.set("level_pick", level_names().index(name))
        e.set("debug_mode", 1)
        x = e.w("cam_px") if f > 40 else 0
        keys = A if x % 150 < 40 or x % 370 < 9 else 0
        if watch and f in watch:
            e.m.write(0xB0, bytes([keys]))
            t = 0
            while t < 102485:
                _, recs = e.m.run(256)
                for r in recs:
                    t += r.cycles
                    go.by[r.pc] += r.cycles
                    c[names[bisect.bisect(adr, r.pc) - 1][1] if 0x200000 <= r.pc < 0x220000 else "BIOS"] += r.cycles
        else:
            e.run(1, keys)
        d = e.w("drops")
        if d != was and f > 60:
            fr.append((f, x))
        was = d
        if f > 200 and e.r("end_st"):
            break
    return fr, c


if __name__ == "__main__":
    fr, _ = go(sys.argv[1])
    print(len(fr), "late frames, at camera", [x for _, x in fr][:30])
    n = {f - 2 + i for f, _ in fr[:12] for i in range(3)}
    _, c = go(sys.argv[1], n)
    s = sum(c.values())
    print("  ".join("%s %.1f%%" % (k, v * 100 / s) for k, v in c.most_common(22)))
    if sys.argv[2:]:                    # the instructions of one function
        from emu import NG
        lst = [l.split(" ", 1) for l in (NG / "build" / "game.lst").read_text().splitlines()]
        hot = [(int(a, 16), i) for a, i in lst if go.by[int(a, 16)]]
        e = Emu()
        a0 = e.sym[sys.argv[2]]
        a1 = min(v for v in e.sym.values() if v > a0)
        n = 0
        for a, i in hot:
            if a0 <= a < a1 and go.by[a] * 1000 / s > float(sys.argv[3]):
                print("%06X %5.2f%% %s" % (a, go.by[a] * 100 / s, i))
