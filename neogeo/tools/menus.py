#!/usr/bin/env python3
"""Drives the menus. show(keys, shots, out) - keys: [(from, to, 'a' | 'b' | 'start' | 'up' ...)] in frames. Tiles that are not in the
ROM are written to neogeo/art/menu_tiles.bin: the next build has them (menusrc.py)."""
import sys
from play_ng import NG, run, sheet

LUA = """local K = {%s}
local function held() local t = {} for _, k in ipairs(K) do if f >= k[1] and f <= k[2] then t[k[3]] = true end end return t end
local miss = 0
taps[1] = M:install_write_tap($gt_missing, $gt_missing + 1, "miss", function(o, d, m) if d ~= 0 then local s = "" for i = 0, 15 do s = s .. string.format("%%02x", r($gt_miss + i)) end print("T " .. s) end end)
%s
local ev = every
every = function() press(held()) if ev then ev() end end
"""


def go(keys, shots, lua="", frames=0):
    o, p = run(max([frames, *shots]) + 1, LUA % (",".join("{%d,%d,'%s'}" % k for k in keys), lua), shots, menus=True)
    f = NG / "art" / "menu_tiles.bin"
    f.parent.mkdir(exist_ok=True)
    d = f.read_bytes() if f.exists() else b""
    have, new = {d[i:i + 16] for i in range(0, len(d), 16)}, 0
    for x in o:
        if x.startswith("T "):
            b = bytes.fromhex(x[2:])
            if b not in have:
                have.add(b)
                d += b
                new += 1
    f.write_bytes(d)
    if new:
        print("%d new tiles: build again" % new)
    return [x for x in o if not x.startswith("T ")], p


def presses(text, at=0, gap=20):
    """"900 a a right*3 200 b": a number waits so many frames -> keys"""
    out = []
    for w in text.split():
        if w.isdigit():
            at += int(w)
            continue
        k, n = (w.split("*") + ["1"])[:2]
        for _ in range(int(n)):
            out.append((at, at + 4, k))
            at += gap
    return out, at


if __name__ == "__main__":
    keys, end = presses(sys.argv[1])
    shots = [int(x) for x in sys.argv[2].split(",")]
    o, p = go(keys, shots)
    print("\n".join(o), end)
    sheet(p, sys.argv[3] if len(sys.argv) > 3 else NG / "build" / "menus.png")
