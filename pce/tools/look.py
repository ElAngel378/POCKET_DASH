#!/usr/bin/env python3
"""A sheet of pictures of a level of POCKETDASH.pce, played with random presses and without dying.

    python pce/tools/look.py cycles 1000 100 [--seed 1] [--n 12] [--out sheet.png]      # from game frame 1000, every 100
"""
import argparse
import io
import random

from PIL import Image

import play


def shots(name, frames, seed=1, extra="", keys=None):
    lb = play.labels()
    a = lambda n: lb[n] + 0x2000 if lb[n] < 256 else lb[n]
    if keys is None:
        rnd, keys = random.Random(seed), ""
        while len(keys) < max(frames) + 100:
            keys += "0" * rnd.randint(1, 40) + "1" * rnd.choice((1, 3, 6, 12, 30, 70))
    built = (play.OUT / "levels.txt").read_text().split()
    x = f'''
local g, done, want, keys = 0, {{}}, {{{",".join(f"[{f}]=true" for f in frames)}}}, "{keys}"
emu.addMemoryCallback(function() emu.write({a("lvl")}, {built.index(name)}, M); emu.write({a("_noclip")}, 1, M) end, emu.callbackType.exec, {lb["play"]}, {lb["play"]}, cpu, M)
emu.addMemoryCallback(function() g = g + 1; emu.write({a("held")}, keys:sub(g, g) == "1" and 16 or 0, M) end, emu.callbackType.exec, {lb["_game_frame"]}, {lb["_game_frame"]}, cpu, M)
{extra}
emu.addEventCallback(function()
  if want[g] and not done[g] then done[g] = true; print("S " .. g .. " " .. emu.takeScreenshot():gsub(".", function(c) return string.format("%02x", c:byte()) end)) end
  if g > {max(frames)} then emu.stop(0) end
end, emu.eventType.endFrame)
'''
    out = play.run(9000, extra=x, each=99999)[2]
    return [(int(l.split()[1]), Image.open(io.BytesIO(bytes.fromhex(l.split()[2]))).convert("RGB").crop((0, 8, 256, 232))) for l in out if l.startswith("S ")]


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("level")
    ap.add_argument("start", type=int)
    ap.add_argument("step", type=int)
    ap.add_argument("--n", type=int, default=12)
    ap.add_argument("--seed", type=int, default=1)
    ap.add_argument("--out", default=str(play.OUT / "look.png"))
    a = ap.parse_args()
    s = shots(a.level, [a.start + i * a.step for i in range(a.n)], a.seed)
    im = Image.new("RGB", (4 * 260, (len(s) + 3) // 4 * 228), (255, 0, 255))
    for i, (_, p) in enumerate(s):
        im.paste(p, (i % 4 * 260, i // 4 * 228))
    im.save(a.out)
