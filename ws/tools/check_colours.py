#!/usr/bin/env python3
"""The sky's colour on the GBC and here at every place of the camera. python ws/tools/check_colours.py [levels, else all]
The GBC's run is kept in ws/build while its ROM stays the same."""
import hashlib
import re
import subprocess
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from compare import GB
from convert import ws_colour
from play_ws import MESEN, WS, level_lua, level_names, run

HOLD = "x %% 150 < 40 or x %% 370 < 9"


def gbc(name):
    key = hashlib.sha256(GB.read_bytes() + b"2").hexdigest()
    f = WS / "build" / ("gbc_sky_%s.txt" % name)
    if f.exists() and f.read_text().startswith(key):
        return f.read_text().splitlines()[1:]
    order = re.findall(r"&level_(\w+)", (WS.parent / "src" / "assets.c").read_text().split("game_levels[] = {")[1].split("};")[0])
    a = {m[1]: int(m[2], 16) & 0xFFFF for m in re.finditer(r"DEF _(\w+) 0x([0-9A-Fa-f]+)", GB.with_suffix(".noi").read_text())}
    full = {m[1]: int(m[2], 16) for m in re.finditer(r"DEF _(\w+) 0x([0-9A-Fa-f]+)", GB.with_suffix(".noi").read_text())}["player_update"]
    hook = (full >> 16) * 0x4000 + (full & 0x3FFF)
    lua = '''local X, f, top, on = emu.memType.gameboyMemory, 0, 0, false
local function w(a) return emu.read(a, X) + 256 * emu.read(a + 1, X) end
emu.addMemoryCallback(function() on = true end, emu.callbackType.exec, %d, %d, emu.cpuType.gameboy, emu.memType.gbPrgRom)
emu.addEventCallback(function() local x = w(%d) if on then emu.setInput({a = %s}, 0) else emu.setInput({a = f %% 40 < 5}, 0) end end, emu.eventType.inputPolled)
emu.addEventCallback(function() f = f + 1 local x = w(%d) if not on then emu.write(%d, %d, X) return end emu.write(%d, 1, X)
  if x < 60000 and x > top then top = x print("K " .. x .. " " .. w(%d)) elseif top > 3000 and x < 100 then emu.stop(0) end
  if f > 7000 then emu.stop(0) end end, emu.eventType.endFrame)''' % (hook, hook, a["cam_px"], HOLD.replace("%%", "%"), a["cam_px"], a["selected"], order.index(name), a["debug_mode"], a["famidash_bg_palettes"] + 24)
    with tempfile.TemporaryDirectory() as tmp:
        rom, s = Path(tmp) / "c.gbc", Path(tmp) / "t.lua"
        rom.write_bytes(GB.read_bytes())
        s.write_text(lua)
        out = subprocess.run([MESEN, "--testrunner", str(rom), str(s)], capture_output=True, text=True, timeout=110).stdout.splitlines()
    out = [x for x in out if x.startswith("K ")]
    f.write_text("\n".join([key] + out))
    return out


def one(name):
    lua = '''local top = 0
every = function() set($debug_mode, 1) local x = w($cam_px) press({a = %s})
  if x > top and r($fx) == 0 and r($end_st) == 0 then top = x print("K " .. x .. " " .. emu.read(0x20000 + w($pal_q) + 32, emu.memType.wsMemory) + 256 * emu.read(0x20000 + w($pal_q) + 33, emu.memType.wsMemory)) end
  if r($end_st) > 0 then emu.stop(0) end end''' % HOLD.replace("%%", "%")
    g = {int(x.split()[1]): ws_colour(int(x.split()[2])) for x in gbc(name)}
    h = {int(x.split()[1]): int(x.split()[2]) for x in run(6500, level_lua(level_names().index(name)) + lua, raw=True) if x.startswith("K ")}
    both = sorted(set(g) & set(h))
    d = lambda a, b: max(abs((a >> s & 15) - (b >> s & 15)) for s in (0, 4, 8))
    diff = [x for x in both if d(g[x], h[x]) > 1]
    runs = []
    for x in diff:
        if runs and x - runs[-1][1] < 12:
            runs[-1][1] = x
        else:
            runs.append([x, x])
    long = [(a, b) for a, b in runs if b - a > 24]
    return "%-20s %d places, %d different; for longer than 9 frames: %s" % (name, len(both), len(diff), " ".join("%d-%d" % (a, b) for a, b in long[:9]) or "none") + (
        "" if not long else "  (at %d: GBC %03X, here %03X)" % (sum(long[0]) // 2, *next((g[x], h[x]) for x in diff if x >= sum(long[0]) // 2)))


if __name__ == "__main__":
    with ThreadPoolExecutor(5) as ex:
        for t in ex.map(one, sys.argv[1:] or level_names()):
            print(t, flush=True)
