#!/usr/bin/env python3
"""The pause: stands still, goes on, and left / right through all the levels, each with its song. Usage: python ngpc/tools/check_pause.py"""
from emu import LEFT, RIGHT, START, Emu

e = Emu()


def run(frames, keys=0):
    for _ in range(frames):
        e.set("debug_mode", 1)          # no crashes
        e.run(1, keys)


run(100)
n = e.r("ws_level_count")
run(3, START); run(5)
x = e.w("cam_px")
run(60)
assert e.w("cam_px") == x, "does not stand still"
run(3, START); run(30)
assert e.w("cam_px") > x and e.r("mus_on"), "does not go on"
bad, at = [], 0
for key, step in ((LEFT, -1), (RIGHT, 1)):
    for _ in range(n + 1):
        run(3, START); run(5); run(3, key); run(90)
        at = (at + step) % n
        got = e.r("level_no"), e.r("mus_on"), e.w("cam_px") > 20
        if got != (at, 1, True):
            bad.append((at, got))
print("pause: stands still, goes on; %d changes of level, wrong: %s; late frames %d" % (2 * n + 2, bad or "none", e.w("drops")))
