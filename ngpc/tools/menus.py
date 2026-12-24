#!/usr/bin/env python3
"""Presses buttons in the menus and takes pictures. Usage: python ngpc/tools/menus.py "250 a 90 right*3" 300,400 out.png [save.bin]
In place of the frames, e40: every 40. Numbers: wait frames. a b up down left right start (Option); *n: n times. Also says what went wrong for the chip (sprites lost, late frames).
menus(keys, shots) -> pictures. A save file is put into the cartridge first and written afterwards."""
import sys
from pathlib import Path

from PIL import Image

from emu import A, B, DOWN, LEFT, RIGHT, START, UP, Emu

BUTTONS = {"a": A, "b": B, "up": UP, "down": DOWN, "left": LEFT, "right": RIGHT, "start": START}
SAVE, SAVE_N = 0x3F8000, 0x4000


def sequence(text):
    """-> {frame: buttons}, frames"""
    f, keys = 0, {}
    for w in text.split():
        if w.isdigit():
            f += int(w)
            continue
        k, _, n = w.partition("*")
        v = sum(BUTTONS[b] for b in k.split("+"))
        for _ in range(int(n or 1)):
            keys.update({f + i: v for i in range(4)})
            f += 12
    return keys, f


def save_put(e, d):
    e.m.flash_restore(SAVE, d)


def save_get(e):
    return e.m.flash_peek(SAVE, SAVE_N)


def menus(text, shots=(), e=None, each=None):
    e = e or Emu()
    keys, n = sequence(text)
    pics = []
    for f in range(max([n, *shots]) + 1):
        e.run(1, keys.get(f, 0))
        if each:
            each(e, f)
        if f in shots:
            pics.append(e.image())
    return pics, e


def sheet(pics, path, wide=5):
    im = Image.new("RGB", (min(len(pics), wide) * 164, (len(pics) + wide - 1) // wide * 156), (90, 90, 90))
    for i, p in enumerate(pics):
        im.paste(p, (i % wide * 164, i // wide * 156))
    im.save(path)


if __name__ == "__main__":
    e = Emu()
    sv = Path(sys.argv[4]) if len(sys.argv) > 4 else None
    if sv and sv.exists():
        save_put(e, sv.read_bytes())
    a = sys.argv[2]
    t, n = sequence(sys.argv[1])
    shots = list(range(int(a[1:]), n + 1, int(a[1:]))) if a[0] == "e" else [int(x) for x in a.split(",")]
    pics, e = menus(sys.argv[1], shots, e)
    sheet(pics, sys.argv[3])
    if sv:
        sv.write_bytes(save_get(e))
    print("sprites lost:", e.w("spr_lost"))
