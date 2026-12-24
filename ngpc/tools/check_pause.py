#!/usr/bin/env python3
"""The pause menu in every level: stands still, goes on, starts again, practice mode on and off, back to the menu; the level's own pictures are
back after it. Usage: python ngpc/tools/check_pause.py [levels]"""
import re
import sys
from concurrent.futures import ProcessPoolExecutor

from compare import level_names
from emu import A, DOWN, LEFT, NG, RIGHT, START, Emu

PICS = int(re.search(r"define PAUSE_TILES (\d+)", (NG / "gen" / "looks.h").read_text())[1])


def one(name):
    e = Emu().enter(name)
    bad = []

    def run(frames, keys=0):
        for _ in range(frames):
            e.set("debug_mode", 1)      # no crashes
            e.run(1, keys)

    def ok(what, v):
        if not v and what not in bad:
            bad.append(what)

    def press(k, wait=8):
        run(3, k); run(wait)
    run(700)
    for _ in range(4):
        before = e.m.read(0xA000, 0x2000)
        press(START)
        x, during = e.w("cam_px"), e.m.read(0xA000, 0x2000)
        run(60)
        ok("stands still", e.w("cam_px") == x and not e.r("mus_on"))
        run(3, A); run(3)
        after = e.m.read(0xA000, 0x2000)
        # (none of the places the menu's pictures were in still has one of them, unless it was empty before)
        at = [e.w("place", 2 * i) for i in range(PICS)]
        tile = lambda m, i: m[i * 16:i * 16 + 16]
        ok("the level's tiles are back", not [i for i in at if tile(after, i) == tile(during, i) != tile(before, i)])
        run(20)
        ok("goes on", e.w("cam_px") > x and e.r("mus_on"))
        run(170)
    ok("room for the pictures", not e.r("tiles_short"))
    press(START); press(RIGHT); press(A, 90)
    ok("starts again", 20 < e.w("cam_px") < 400 and e.r("mus_on"))
    press(START); press(DOWN); press(A, 40)
    ok("practice", e.r("practice") == 1)
    run(500)
    ok("checkpoints", e.r("cp_n") > 1)
    press(START); press(DOWN); press(A, 40)
    ok("practice ends", e.r("practice") == 0)
    press(START); press(LEFT); press(A, 150)
    ok("the menu", e.r("gbc_on") == 1 and e.r("mus_on"))
    return "%-20s %s" % (name, "wrong: " + ", ".join(bad) if bad else "all right")


if __name__ == "__main__":
    with ProcessPoolExecutor(5) as ex:
        for t in ex.map(one, sys.argv[1:] or level_names()):
            print(t, flush=True)
