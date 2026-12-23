#!/usr/bin/env python3
"""Pictures of a level, at places of the camera, the player held alive: ngpc/build/shots_<level>.png
Usage: python ngpc/tools/shots.py <level> [camera x ...]"""
import sys

from PIL import Image

from compare import level_names
from emu import A, NG, Emu


def shots(name, at, zoom=2, cols=4):
    e = Emu()
    e.run(6)
    e.set("level_pick", level_names().index(name))
    # (the first level has begun by then: that one is entered anew)
    e.m.reset(real_bios=False)
    out, on = [], False
    for f in range(9000):
        if f < 5:
            e.set("level_pick", level_names().index(name))
        e.set("debug_mode", 1)
        x = e.w("cam_px") if f > 40 else 0
        e.run(1, A if x % 150 < 40 or x % 370 < 9 else 0)
        while at and x >= at[0]:
            out.append((x, e.image()))
            at = at[1:]
        if not at:
            break
    rows = -(-len(out) // cols)
    im = Image.new("RGB", (cols * (160 * zoom + 6), rows * (152 * zoom + 6)), (90, 90, 90))
    for i, (x, p) in enumerate(out):
        im.paste(p.resize((160 * zoom, 152 * zoom), 0), (i % cols * (160 * zoom + 6), i // cols * (152 * zoom + 6)))
    im.save(NG / "build" / ("shots_%s.png" % name))
    print(name, [x for x, _ in out], "sprites without room:", e.w("spr_lost"))


if __name__ == "__main__":
    shots(sys.argv[1], sorted(map(int, sys.argv[2:])) or [60 + 1150 * i for i in range(12)])
