#!/usr/bin/env python3
"""The level's map in the console's memory against the converted level, every 5th frame of a run through it: each cell on the screen.
python ws/tools/check_map.py [levels, else all]"""
import sys
from concurrent.futures import ThreadPoolExecutor

from play_ws import level_lua, level_names, run

LUA = '''local W, n, bad, c5 = emu.memType.wsMemory, 0, 0, 0
local P = emu.memType.wsPrgRom
local L = $L
local function rom(b, a) return emu.read(b * 65536 + a, P) + 256 * emu.read(b * 65536 + a + 1, P) end
emu.addMemoryCallback(function()
  c5 = c5 + 1 if c5 % 5 ~= 0 or w($cam_px) < 6 or r($fx) == 2 or r($end_st) > 0 then return end
  local bank, cb, top, width, cells, vcol = r(L), r(L + 2), r(L + 3), w(L + 10), w(L + 18), w(L + 30)
  local sw = {} for i = 0, r(L + 8) - 1 do local a = w(L + 28) + i * 20 sw[rom(bank, a) .. ":" .. emu.read(bank * 65536 + a + 2, P)] = true end
  local v, y, rev = w($view), w($cam_py), r($view_rev)
  for c = v // 16, (v + 223) // 16 do if c < width then
    local at, b = rom(bank, vcol + c * 4), emu.read(bank * 65536 + vcol + c * 4 + 2, P)
    for q = y // 16, (y + 143) // 16 do n = n + 1
      local id = rom(b, at + (q - top) * 2)
      local x = c % 16 if rev == 1 then x = (-c) % 16 end
      local m = 0x2800 + (q % 16) * 128 + x * 4
      local got, want = {w(m), w(m + 2), w(m + 64), w(m + 66)}, {rom(cb, cells + id), rom(cb, cells + id + 2), rom(cb, cells + id + 4), rom(cb, cells + id + 6)}
      if rev == 1 then want = {want[2] ~ 0x4000, want[1] ~ 0x4000, want[4] ~ 0x4000, want[3] ~ 0x4000} end
      if not sw[c .. ":" .. q] then for i = 1, 4 do if got[i] ~= want[i] then bad = bad + 1
        if bad < 9 then print("B x " .. w($cam_px) .. " cell " .. c .. "," .. q .. " band " .. r($band) .. " got " .. got[i] .. " want " .. want[i]) end break end end end
  end end end end, emu.callbackType.exec, $frame_show, $frame_show, cpu, W)
every = function() set($debug_mode, 1) local x = w($cam_px) press({a = x % 150 < 40 or x % 370 < 9})
  if r($end_st) > 0 then print("M " .. n .. " cells looked at, " .. bad .. " wrong") emu.stop(0) end end'''


def one(name):
    out = run(6500, level_lua(level_names().index(name)) + LUA, raw=True)
    return "%-20s %s" % (name, "\n   ".join([x[2:] for x in out if x[:2] == "M "][:1] + (["", *dict.fromkeys(x[2:] for x in out if x[:2] == "B ")][:9] if any(x[:2] == "B " for x in out) else []) or ["NO END"]))


if __name__ == "__main__":
    with ThreadPoolExecutor(5) as ex:
        for t in ex.map(one, sys.argv[1:] or level_names()):
            print(t, flush=True)
