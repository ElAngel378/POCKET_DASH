#!/usr/bin/env python3
"""Runs POCKETDASH.pce in Mesen without a window: presses buttons, logs variables, takes pictures.

    python pce/tools/play.py 600 --at 60,200,400 --press 100-110:i,220-230:i --log px,cam,camy,busy --out shots

Frames count from the game's first picture. --log: names of engine.s / game.c (`w:` in front for 16 bits), one line
every --each frames.
"""
import argparse
import os
import subprocess
import tempfile
from pathlib import Path

from build_jukebox import OUT, PCE
from check_player import MESEN

if os.environ.get("PCE_BUILD"):                         # a copy of the build (snapshot), so that a check can go on during the next
    OUT = Path(os.environ["PCE_BUILD"])
ROM = OUT / "POCKETDASH.pce" if os.environ.get("PCE_BUILD") else PCE / "bin/POCKETDASH.pce"

LUA = """
local M, cpu = emu.memType.pceMemory, emu.cpuType.pce
local f = 0
print("X")
local function r(a) return emu.read(a, M) end
local function w(a) return r(a) + 256 * r(a + 1) end
local press = {@PRESS@}
local shots = {@SHOTS@}
local auto = @AUTO@
emu.addEventCallback(function()
  local t = {}
  for _, p in ipairs(press) do if f >= p[1] and f <= p[2] then t[p[3]] = true end end
  if auto and f % 8 < 4 then t.run = true end      -- through the menus into the level
  emu.setInput(t, 0)
end, emu.eventType.inputPolled)
emu.addMemoryCallback(function() auto = false end, emu.callbackType.exec, @PLAYS@, @PLAYS@, cpu, M)
@EXTRA@
emu.addEventCallback(function()
  f = f + 1
  if shots[f] then print("P " .. f .. " " .. emu.takeScreenshot():gsub(".", function(c) return string.format("%02x", c:byte()) end)) end
  if f % @EACH@ == 0 then print("L " .. f@LOG@) end
  if f >= @END@ then emu.stop(0) end
end, emu.eventType.endFrame)
"""


def labels(name="game"):
    return {p[2].lstrip("."): int(p[1], 16) for p in map(str.split, (OUT / f"{name}.lbl").read_text().splitlines())}


def var(lb, name):
    """a Lua expression for a variable"""
    wide = name.startswith("w:")
    a = lb.get("_" + name.removeprefix("w:")) or lb[name.removeprefix("w:")]
    return f"{'w' if wide else 'r'}({a + 0x2000 if a < 0x100 else a})"


def run(frames, press=(), shots=(), log=(), each=1, extra="", rom=None, timeout=90, menu=False):
    """press: [(from, to, button)] -> (log lines as lists of numbers, {frame: png bytes}, other lines)"""
    lb = labels()
    s = LUA.replace("@PRESS@", ",".join('{%d,%d,"%s"}' % p for p in press)).replace("@SHOTS@", ",".join(f"[{n}]=true" for n in shots))
    s = s.replace("@LOG@", "".join(f' .. " " .. {var(lb, v)}' for v in log)).replace("@EACH@", str(each)).replace("@END@", str(frames))
    s = s.replace("@EXTRA@", extra).replace("@AUTO@", "false" if menu or "play" not in lb else "true").replace("@PLAYS@", str(lb.get("play", 0xFFFF)))
    with tempfile.TemporaryDirectory() as tmp:
        r, lua = Path(tmp) / f"g{abs(hash((s, frames))) % 10 ** 8}.pce", Path(tmp) / "t.lua"
        r.write_bytes(Path(rom or ROM).read_bytes())
        lua.write_text(s)
        (OUT / "last.lua").write_text(s)
        out = subprocess.run([MESEN, "--testrunner", str(r), str(lua)], capture_output=True, text=True, timeout=timeout).stdout.splitlines()
    logs = [list(map(int, x.split()[1:])) for x in out if x.startswith("L ")]
    pics = {int(x.split()[1]): bytes.fromhex(x.split()[2]) for x in out if x.startswith("P ")}
    return logs, pics, [x for x in out if x[:2] not in ("L ", "P ", "X")]


def presses(text):
    out = []
    for p in filter(None, text.split(",")):
        t, b = p.split(":")
        a, _, z = t.partition("-")
        out.append((int(a), int(z or a), b))
    return out


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("frames", type=int)
    ap.add_argument("--at", default="")
    ap.add_argument("--press", default="")
    ap.add_argument("--log", default="")
    ap.add_argument("--each", type=int, default=1)
    ap.add_argument("--out", default=".cache/play")
    a = ap.parse_args()
    log, pics, rest = run(a.frames, presses(a.press), [int(x) for x in a.at.split(",") if x], [x for x in a.log.split(",") if x], a.each, menu=True)
    for x in log if a.log else ():
        print(*x)
    Path(a.out).mkdir(parents=True, exist_ok=True)
    for n, p in pics.items():
        (Path(a.out) / f"{n}.png").write_bytes(p)
    print("\n".join(rest[:20]))
