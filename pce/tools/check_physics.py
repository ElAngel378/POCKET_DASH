#!/usr/bin/env python3
"""Plays levels on the Game Boy version and on POCKETDASH.pce with the same buttons and compares the player.

    make PROFILE=1 PROF_EXTRA=-DPROF_NO_MARKS          # once: bin/POCKETDASH_prof.gb, where nothing kills
    python pce/tools/check_physics.py [level ...] [--seeds 2]

Every frame of a level, with random presses: x, y (to 1/256 px), speed, mode, size, gravity, on the ground, the
picture's turn, and in which frames something hits. Hits don't end the run in either version.
"""
import argparse
import random
import re
import subprocess
import tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import level_pack as L
import play
from check_player import MESEN

GB = L.A.REPO / "bin/POCKETDASH_prof.gb"
FRAMES = 5600
FIELDS = ("x", "y", "speed", "ground", "gravity", "mode", "turn", "buttons", "ball held", "orb buffer", "mini", "window", "hit", "mirror")

GB_LUA = """
local M = emu.memType.gameboyMemory
local P, n, lines = @PLAYER@, 0, {}
local keys = "@KEYS@"
local function r(a) return emu.read(a, M) end
local function w(a) return r(a) + 256 * r(a + 1) end
local on, frames, still, last = false, 0, 0, 0
local done = false
local hits, hit = 0, 0
emu.addMemoryCallback(function(_, v) if v == 1 then hit = 1 end end, emu.callbackType.write, @PLAYER@ + 7)
local function stop() if done then return end done = true; print(table.concat(lines, "\\n")); emu.stop(0) end
emu.addMemoryCallback(function(_, v) if v >= 1 then on = true end end, emu.callbackType.write, @MARK@)
emu.addMemoryCallback(function()
  if not on then return end
  local x = w(P)
  if done then return end
  if n > 200 and (x < last or still > 40) then stop(); on = false; return end
  still = x == last and still + 1 or 0
  last = x
  n = n + 1
  hits = hits + hit
  hit = 0
  lines[n] = table.concat({x, w(P + 24) * 256 + w(P + 2), w(P + 4), r(P + 6), r(P + 8), r(P + 9), r(P + 11) * 2 + (r(P + 12) >= 11 and 1 or 0), r(P + 14), r(P + 15), r(P + 16), r(P + 19), w(P + 24), hits, 0}, " ")
  if n == @FRAMES@ then stop() end
end, emu.callbackType.exec, @JOYPAD@)
emu.addEventCallback(function() emu.setInput({a = keys:sub(n + 1, n + 1) == "1"}, 0) end, emu.eventType.inputPolled)
emu.addEventCallback(function()
  frames = frames + 1
  if not on then emu.write(@LEVELVAR@, @LEVEL@ + 1, M) end
  if frames > 9000 then stop() end
end, emu.eventType.endFrame)
"""

PCE_LUA = """
local n, lines = 0, {}
local keys = "@KEYS@"
emu.addMemoryCallback(function() emu.write(@LVL@, @LEVEL@, M); emu.write(@NOCLIP@, 1, M) end, emu.callbackType.exec, @PLAY@, @PLAY@, cpu, M)
emu.addMemoryCallback(function()
  n = n + 1
  lines[n] = table.concat({@STATE@}, " ")
  if n > 200 and lines[n] == lines[n - 60] then print(table.concat(lines, "\\n")); emu.stop(0) end
  emu.write(@HELD@, keys:sub(n, n) == "1" and 16 or 0, M)
  if n == @FRAMES@ then print(table.concat(lines, "\\n")); emu.stop(0) end
end, emu.callbackType.exec, @FRAME@, @FRAME@, cpu, M)
"""


def fill(s, **k):
    for a, b in k.items():
        s = s.replace(f"@{a}@", str(b))
    return s


def noi(name):
    return int(re.search(rf"DEF _{name} (0x[0-9A-Fa-f]+)", GB.with_suffix(".noi").read_text())[1], 16)


def signed(v):
    return v - 65536 if v > 32767 else v


def rows(text):
    """the logged frames; the first is the last one that stands at the level's start"""
    out = []
    for l in text:
        v = l.split()
        if len(v) == len(FIELDS):
            v = list(map(int, v))
            v[2] = signed(v[2])
            out.append(v)
    while len(out) > 1 and out[1][0] == out[0][0]:
        out.pop(0)
    return out


def gb(index, seed):
    rnd = random.Random(seed)
    keys = ""
    while len(keys) < FRAMES + 400:
        keys += "0" * rnd.randint(1, 40) + "1" * rnd.choice((1, 3, 6, 12, 30, 70))
    s = fill(GB_LUA, PLAYER=noi("player"), KEYS=keys, MARK=noi("gpmark"), JOYPAD=noi("joypad"), LEVELVAR=noi("gplevel"), LEVEL=index, FRAMES=FRAMES)
    with tempfile.TemporaryDirectory() as tmp:
        rom, lua = Path(tmp) / f"pcecheck{index}_{seed}.gb", Path(tmp) / "t.lua"
        rom.write_bytes(GB.read_bytes())
        lua.write_text(s)
        out = subprocess.run([MESEN, "--testrunner", str(rom), str(lua), "--Gameboy.Model=GameboyColor"], capture_output=True, text=True, timeout=90).stdout
    (Path.home() / f"OneDrive/Documents/Mesen2/Saves/pcecheck{index}_{seed}.srm").unlink(missing_ok=True)   # ours: the name is made up here
    return rows(out.splitlines())


def pce(index, keys, rom=None):
    lb = play.labels()
    v = lambda n: play.var(lb, n)
    state = [v("w:px"), f"{v('w:y_base')} * 256 + {v('w:wy')}", v("w:vel"), v("on_ground"), v("flipped"), v("mode"),
             f"{v('step')} * 2 + ({v('step_t')} >= 11 and 1 or 0)", v("last_joy"), v("ball_switched"), v("orb_buffered"), v("mini"), v("w:y_base"), v("w:hits"), v("mirror")]
    a = lambda n: lb[n] + 0x2000 if lb[n] < 256 else lb[n]
    s = fill(PCE_LUA, KEYS=keys, LVL=a("lvl"), LEVEL=index, NOCLIP=a("_noclip"), PLAY=lb["play"], STATE=", ".join(state), HELD=a("held"),
             FRAMES=len(keys), FRAME=lb["_game_frame"])
    return rows(play.run(9000, extra=s, each=99999, rom=rom)[2])


def check(job):
    name, gi, pi, seed = job
    g = gb(gi, seed)
    if len(g) < 100:
        return name, seed, len(g), "the Game Boy run did not start", 0
    # what the game saw: `buttons` of a frame are logged on the next
    keys = "".join("1" if r[7] & 16 else "0" for r in g[1:])
    p = pce(pi, keys)
    n = min(len(g), len(p))
    if n < 100:
        return name, seed, n, "the PC Engine run did not start", 0
    end = max(r[0] for r in p) if p else 0
    skip = (7, 12, 13)
    i, first_mirror = 0, next((i for i, r in enumerate(p) if r[13]), 99999)
    for i in range(n):
        if p[i][0] >= end:                              # the camera's end comes sooner on the wider screen
            break
        # (the Game Boy turns the cube round a bit after a mirror portal, when its picture is ready)
        d = [FIELDS[k] for k in range(len(FIELDS)) if k not in skip and g[i][k] != p[i][k] and not (k == 6 and i >= first_mirror)]
        if d:
            show = lambda r: f"x {r[0]} y {r[1] / 256:.2f} speed {r[2]} ground {r[3]} grav {r[4]} mode {r[5]} turn {r[6]} mini {r[10]} held {r[7]}"
            return name, seed, i, f"{d}\n    GB  {show(g[i])}\n    PCE {show(p[i])}\n    before {show(g[i - 1])}", p[i][12]
    # who would have died where (`hits` counts up a frame after): the same frames in both
    hit = lambda r, i: r[i][12] > r[i - 1][12]
    d = [k for k in range(1, i) if hit(g, k) != hit(p, k)]
    if d:
        k = d[0]
        only = "PCE" if hit(p, k) else "GB"
        return name, seed, i, f"{len(d)} hits in only one of them, first at x {p[k][0]} y {p[k][1] / 256:.2f} ({only}, frame {k})", p[i][12]
    return name, seed, i, "", p[i][12]


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("levels", nargs="*")
    ap.add_argument("--seeds", type=int, default=2)
    a = ap.parse_args()
    every = L.level_names()
    built = (play.OUT / "levels.txt").read_text().split()
    jobs = [(n, every.index(n), built.index(n), s) for n in (a.levels or built) for s in range(a.seeds)]
    bad = 0
    with ThreadPoolExecutor(4) as ex:
        for name, seed, i, what, hits in ex.map(check, jobs):
            print(f"{name} seed {seed}: {i} frames the same, {hits} hits" + (f", then {what}" if what else ""))
            bad += bool(what)
    raise SystemExit(bool(bad))


if __name__ == "__main__":
    main()
