#!/usr/bin/env python3
"""Plays PDLEVEL.pce in Mesen and compares its picture with the level, pixel by pixel.

    python pce/tools/check_level.py [level] [--every 40] [--wave]

The expected picture is drawn here from the level's looks, the background's place and the colour steps.
A background piece refreshed too late (behind the beam), a slot used twice or a late column shows
as wrong pixels. --wave moves the picture up and down all the time. Also reported: dropped frames, the music's
speed, the CPU time of every eighth frame and the lines on which `pass` was still writing.
"""
import argparse
import io
import subprocess
import tempfile
from bisect import bisect_right
from concurrent.futures import ProcessPoolExecutor
from functools import lru_cache
from pathlib import Path

import numpy as np
from PIL import Image

import build_jukebox as B
import level_art as A
import level_compile as C
from check_player import MESEN

LUA = """
local M, cpu = emu.memType.pceMemory, emu.cpuType.pce
local f, on, past, due = 0, false, {}, @FIRST@
local ticks = 0
emu.addMemoryCallback(function() ticks = ticks + 1 end, emu.callbackType.exec, @TICK@, @TICK@, cpu, M)
local function r(a) return emu.read(a, M) end
local function w(a) return r(a) + 256 * r(a + 1) end
emu.addMemoryCallback(function() on = true end, emu.callbackType.exec, @PLAY@, @PLAY@, cpu, M)
emu.addMemoryCallback(function()                -- `pass` is over
  if on and @TIMES@ then
    local s = emu.getState()
    if not key then for k in pairs(s) do if k:lower():find("scanline") and not k:lower():find("count") then key = k; print("KEY " .. k) end end end
    print("L " .. s[key])
  end
end, emu.callbackType.exec, @DONE@, @DONE@, cpu, M)
emu.addMemoryCallback(function()                -- the picture is moved: what the next frame shows
  table.insert(past, 1, w(@CAM@) .. ":" .. w(@CAMY@) .. ":" .. r(@DRIFT@))
  past[9] = nil
end, emu.callbackType.exec, @SHOW@, @SHOW@, cpu, M)
emu.addEventCallback(function()
  local n = f % 512
  emu.setInput({up = @WAVE@ and n < 128, down = @WAVE@ and n >= 256 and n < 384}, 0)
end, emu.eventType.inputPolled)
emu.addEventCallback(function()
  if not on then return end
  f = f + 1
  local now = {w(@CAM@)}
  if #past == 8 and f >= due then
    due = due + @EVERY@
    print("P " .. f .. " " .. table.concat(past, ",") .. " " .. emu.takeScreenshot():gsub(".", function(c) return string.format("%02x", c:byte()) end))
  end
  if f % 8 == 0 or now[1] >= @END@ then print("I " .. now[1] .. " " .. r(@IDLE@) .. " " .. r(@DROPS@) .. " " .. ticks .. " " .. f) end
  if now[1] >= @END@ then emu.stop(0) end
end, emu.eventType.endFrame)
"""


def labels():
    return {p[2].lstrip("."): int(p[1], 16) for p in map(str.split, (B.OUT / "pdlevel.lbl").read_text().splitlines())}


@lru_cache(None)
def level(name):
    c = C.compile_level(name)
    h, w = len(c["grid"]), c["width"]
    pal, obj = np.zeros((h * 8, w * 8), np.int16), np.zeros((h * 8, w * 8), np.int16)
    solid = np.zeros((h * 8, w * 8), bool)
    g = C.pattern("ground_preview.png", 64, 16)
    ground = {"edge": g[:8], "fill": g[8:], "edge turned": g[7::-1]}
    fixed = C.role_sets({t for r in c["grid"] for t in r if isinstance(t, tuple)})[1]
    for y, row in enumerate(c["grid"]):
        for x, t in enumerate(row):
            if t is None:
                continue
            at = np.s_[y * 8:y * 8 + 8, x * 8:x * 8 + 8]
            if isinstance(t, tuple):
                s = c["info"][t][1]
                pal[at] = s
                obj[at] = np.array([0 if r is None else 4 * (c["sets"][s].index(r) + 1) for r in fixed[t]]).reshape(8, 8)
            else:
                pal[at], solid[at] = len(c["sets"]), True
                obj[at] = np.array([r[x % 8 * 8:x % 8 * 8 + 8] for r in ground[t]]) + 1
    return c, pal, obj, solid, np.array(C.pattern("parallax_preview.png", 64, 48))


TOP = 8                         # the picture's first line in Mesen's screenshots


def judge(job):
    """Mesen's screenshots are up to a few frames old at full speed: the frame of the last 8 that fits best"""
    name, past, png = job
    best = None
    for p in past.split(","):
        r = compare(name, *map(int, p.split(":")), png)
        if best is None or r[2] < best[2]:
            best = r
        if not r[2]:
            break
    return best


def compare(name, cam, camy, drift, png):
    """-> (camera x, camera y, wrong pixels, first wrong line, {9-bit colour: RGB})"""
    c, pal, obj, solid, back = level(name)
    im = np.array(Image.open(io.BytesIO(bytes.fromhex(png))).convert("RGB")).astype(np.int64)
    got = (im[..., 0] << 16 | im[..., 1] << 8 | im[..., 2])[TOP:TOP + 224]
    view = np.ix_(np.arange(224) + camy, np.arange(256) + cam)
    b = back[np.ix_((np.arange(224) + camy - camy * 5 // 8) % 48, (np.arange(256) + drift) % 64)]
    index = obj[view] + np.where(solid[view], 0, b)
    steps = c["colours"]
    colours = np.array(steps[bisect_right([s[0] for s in steps], cam) - 1][1]).reshape(-1, 16)
    want = np.where(index == 0, colours[0, 0], colours[pal[view], index])
    seen, wrong = {}, np.zeros((224, 256), bool)
    for v in np.unique(want):
        m = want == v
        m[6:18, 6:168] = False                          # the meters
        if m.any():
            val, n = np.unique(got[m], return_counts=True)
            seen[int(v)] = int(val[n.argmax()])
            wrong |= m & (got != val[n.argmax()])
    bad = int(wrong.sum())
    return cam, camy, bad, int(np.argmax(wrong.any(1))) if bad else -1, seen


def play(name, first, every, wave, times=False):
    lb = labels()
    z = lambda n: lb[n] + 0x2000
    keys = dict(FIRST=first, EVERY=every, WAVE=str(wave).lower(), TIMES=str(times).lower(), PLAY=lb["mus_play"], TICK=lb["irq_tick"], DONE=lb["pass_over"], SHOW=lb["show_picture"],
                CAM=z("cam"), CAMY=z("camy"), DRIFT=z("drift"), IDLE=z("idle"), DROPS=z("drops"),
                END=(level(name)[0]["width"] - 6) * 8 - 240)
    with tempfile.TemporaryDirectory() as tmp:
        rom, lua = Path(tmp) / f"pcelevel{first}{wave}.pce", Path(tmp) / "t.lua"
        rom.write_bytes((B.PCE / "bin/PDLEVEL.pce").read_bytes())
        s = LUA
        for k, v in keys.items():
            s = s.replace(f"@{k}@", str(v))
        lua.write_text(s)
        out = subprocess.run([MESEN, "--testrunner", str(rom), str(lua)], capture_output=True, text=True, timeout=150).stdout.splitlines()
    return out


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("level", nargs="?", default="stereomadness")
    ap.add_argument("--every", type=int, default=40, help="compare one frame in this many")
    ap.add_argument("--wave", action="store_true")
    a = ap.parse_args()
    parts = 5
    with ProcessPoolExecutor(parts + 1) as pool:
        # the same run several times, each comparing other frames
        runs = [pool.submit(play, a.level, 5 + i * a.every, a.every * parts, a.wave) for i in range(parts)]
        times = pool.submit(play, a.level, 10 ** 9, 1, a.wave, True)
        lines = [l for r in runs for l in r.result()]
        shots = [l.split() for l in lines if l.startswith("P ")]
        res = sorted(pool.map(judge, [(a.level, p[2], p[3]) for p in shots], chunksize=4), key=lambda r: r[0])
        extra = times.result()
    end = (level(a.level)[0]["width"] - 6) * 8 - 240
    colours, clash = {}, 0
    for r in res:
        for k, v in r[4].items():
            clash += colours.setdefault(k, v) != v
    bad = [r for r in res if r[2]]
    info = [tuple(map(int, l.split()[1:])) for l in extra if l.startswith("I ")]
    if not res or not info or info[-1][0] < end:
        raise SystemExit("the level did not run to its end: " + " ".join(l[:80] for l in (lines + extra)[-3:]))
    busy = [100 - i for x, i, *_ in info if 0 < x < end]
    last = [int(l.split()[1]) for l in extra if l.startswith("L ")]
    print(f"{len(res)} pictures up to x {res[-1][0]}: {len(bad)} with wrong pixels, {clash} colours shown two ways")
    for r in bad[:12]:
        print(f"  x {r[0]} y {r[1]}: {r[2]} pixels, first on line {r[3]}")
    print(f"{info[-1][2]} dropped frames; music at {info[-1][3] / info[-1][4] * 59.83:.1f} ticks a second; CPU {sum(busy) / len(busy):.0f} % on average, {max(busy)} % at most")
    if last:
        print("`pass` ends on scanlines", sorted(set(last))[:3], "...", sorted(set(last))[-3:])
    raise SystemExit(1 if bad or clash or info[-1][2] or not info[-1][3] else 0)


if __name__ == "__main__":
    main()
