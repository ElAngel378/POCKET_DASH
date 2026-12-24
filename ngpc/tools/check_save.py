#!/usr/bin/env python3
"""The saves: what is chosen and reached is there after switching off; many saves in a row; switching off in the middle of one; a broken copy."""
import random

from emu import A, B, DOWN, LEFT, RIGHT, START, UP, Emu
from finish import level, press
from menus import menus, save_get, save_put

KEEP = ("selected_icon", "selected_color_primary", "selected_color_secondary")


def boot(d=None, frames=200):
    e = Emu()
    if d:
        save_put(e, d)
    e.run(frames)
    return e


def content(e):
    a = e.at("save_buf") + 8
    return e.m.read(a, 0x480)


def main():
    # an icon and a colour, then a level played to its end
    e = Emu()
    menus("300 left a 200 right*2 a 60 down*3 right a 60 down right*3 a 60 b 200", e=e)
    icon = [e.r(n) for n in KEEP]
    print("icon and colours", icon)
    d = save_get(e)
    e = boot(d)
    print("after switching off", [e.r(n) for n in KEEP], "same" if [e.r(n) for n in KEEP] == icon else "DIFFERENT")
    e = level(0, e=e)
    e.shot("../build/s_icon.png")
    e.set("debug_mode", 1); e.run(700); e.set("debug_mode", 0)
    while not e.r("new_best"):
        e.run()
    best = e.r("new_best")
    e.run(200)
    d = save_get(e)                     # switched off during the next attempt
    e = boot(d)
    menus("100 a 200", e=e)
    e.shot("../build/s_best.png")
    print("best", best, "bad copies", e.w("save_bad"))
    # many saves: a setting turned on and off
    e, n = boot(d), 0
    menus("100 down a 200", e=e)
    old = save_get(e)
    random.seed(1)
    olds = news = 0
    for i in range(40):
        menus("20 down a 20", e=e)
        states = {content(boot(save_get(e), 60))}      # what is in the cartridge before
        # leaves with B: saved now. Switched off at some moment of it
        press(e, B, 0)
        snaps = []
        for _ in range(90):
            for _ in range(6):          # (within a frame too)
                e.m.run(17000)
                snaps.append(save_get(e))
        diff = [s for k, s in enumerate(snaps) if k and s != snaps[k - 1]]
        now = content(e)
        for s in random.sample(diff, min(3, len(diff))) + snaps[-1:]:
            f = boot(s, 60)
            c = content(f)
            if c not in (now, *states):
                o = min((now, *states), key=lambda t: sum(a != b for a, b in zip(t, c)))
                raise SystemExit("lost at save %d: %s" % (i, [(hex(k), o[k], c[k]) for k in range(0x480) if o[k] != c[k]][:12]))
            if s is snaps[-1] and c != now:
                raise SystemExit("not saved in the end, round %d" % i)
            olds += c != now
            news += c == now
        n += save_get(e) != old
        old = save_get(e)
        menus("60 down a 150", e=e)
    print("40 rounds, %d saved, bad copies %d; switched off: %d found the old one, %d the new one" % (n, e.w("save_bad"), olds, news))
    # rubbish everywhere: starts like new
    e = boot(bytes(random.randrange(256) for _ in range(0x4000)))
    print("rubbish: icon", e.r("selected_icon"))
    menus("100 a 200", e=e)
    e.shot("../build/s_rub.png")


if __name__ == "__main__":
    main()
