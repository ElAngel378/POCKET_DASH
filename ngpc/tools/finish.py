#!/usr/bin/env python3
"""The screens over a level: pause menu, practice mode, NEW BEST, LEVEL COMPLETE. Goes there through the menus and takes pictures.
Usage: python ngpc/tools/finish.py pause|practice|best|end [level] out.png"""
import sys

from compare import level_names
from emu import A, B, DOWN, LEFT, RIGHT, START, Emu
from menus import menus, sheet


def level(n, practice=False, e=None):
    """the game in level n's first frames"""
    e = e or Emu()
    e.enter(n)
    e.run(60)
    return e


def press(e, k, wait=8):
    e.run(3, k)
    e.run(wait, 0)


def main():
    what, names = sys.argv[1], level_names()
    n = names.index(sys.argv[2]) if len(sys.argv) > 3 else 0
    e, pics = level(n), []
    shot = lambda: pics.append(e.image())
    if what == "pause":
        shot(); press(e, START); shot(); press(e, LEFT); shot(); press(e, RIGHT); press(e, RIGHT); shot(); press(e, DOWN); shot()
        press(e, B); shot(); e.run(30); shot(); press(e, START); press(e, LEFT); e.run(3, A); shot(); e.run(12, 0); shot(); e.run(60); shot()
    elif what == "practice":
        e.set("debug_mode", 1)
        press(e, START); press(e, DOWN); press(e, A); shot(); e.run(100); press(e, B); e.run(20); shot(); e.run(100); shot()
        print("checkpoints", e.r("cp_n"))
        e.set("debug_mode", 0)
        for _ in range(60):
            e.run(5)
            if len(pics) < 14:
                shot()
    elif what == "best":
        e.set("debug_mode", 1); e.run(900); e.set("debug_mode", 0)
        while not e.r("new_best"):
            e.run()
        for _ in range(12):
            shot(); e.run(8)
    else:
        e.set("debug_mode", 1)
        while not e.r("end_st"):
            e.run(4)
        while e.r("end_st") == 1:
            e.run()
        e.run(100)
        for _ in range(24):
            shot(); e.run(15)
        print("cells recoloured", e.w("box_cost"), "no room", e.r("tiles_short"), "sprites lost", e.w("spr_lost"))
        shot(); press(e, RIGHT); shot(); e.run(3, A)
        for _ in range(4):
            shot(); e.run(6, 0)
        e.run(120); shot()
    sheet(pics, sys.argv[-1], 6)


if __name__ == "__main__":
    main()
