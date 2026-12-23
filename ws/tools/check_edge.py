#!/usr/bin/env python3
"""What is on the screen never changes under the eye: the picture's left 40 pixels against the same places 5 frames before, further right.
Counts tiles of the map, and of the sprites, that got another picture (not the animated ones) while a pixel of theirs was shown.
python ws/tools/check_edge.py [levels, else all]"""
import sys
from concurrent.futures import ThreadPoolExecutor

from play_ws import level_lua, level_names, run

# at every frame's line 143: the two columns of tiles at the left (as shown: ports 0x12, 0x13), their words and tiles against what they were
LUA = '''local W, P = emu.memType.wsMemory, emu.memType.wsPort
local seen, n, bad, sp, ns, badsp = {}, 0, 0, {}, 0, 0
local function sum(t) local a, s = 0x4000 + t * 32, 0 for i = 0, 30, 4 do s = (s * 31 + w(a + i) + 65536 * w(a + i + 2)) & 0xFFFFFFFFFFFF end return s end
every = function() set($debug_mode, 1) local x = w($cam_px) press({a = x % 150 < 40 or x % 370 < 9})
  if r($end_st) > 0 or f >= LAST then print("M " .. n .. " looked at, " .. bad .. " changed on the screen; sprites " .. ns .. ", " .. badsp) emu.stop(0) return end
  if x < 60 or r($fx) > 0 or r($view_rev) == 1 then seen, sp = {}, {} return end
  local moving = {} for i = 0, r($anim_hi) - 1 do moving[w($anim_tab + i * STEP + TO)] = true end
  local v, y = lastv, lasty
  if v then
    for _, c in ipairs({v // 8, v // 8 + 1, v // 8 + 3}) do for q = y // 8, (y + 143) // 8 do
      local m = w(0x2800 + (q % 32) * 64 + (c % 32) * 2)
      local t = (m & 511) + ((m >> 13 & 1) << 9)
      local k = c * 1024 + q
      if c < v // 8 + 2 then n = n + 1
        local s = moving[0x4000 + t * 32] and -1 or sum(t)
        if seen[k] and seen[k] ~= m * 0x1000000000000 + s and seen[k] ~= 0 then bad = bad + 1 if bad < 6 then print("B x " .. x .. " tile " .. c .. "," .. q .. " px left " .. (c * 8 + 8 - v)) end end
      elseif c == v // 8 + 3 then seen[k] = m * 0x1000000000000 + (moving[0x4000 + t * 32] and -1 or sum(t)) end
    end end
  end
  -- the sprites there: a tile used in the last frame too has the same picture (not the player's)
  local now, tab = {}, emu.read(0x04, P) * 512
  for i = 0, emu.read(0x06, P) - 1 do
    local t, x8 = w(tab + i * 4) & 511, r(tab + i * 4 + 3)
    if t > 3 and (x8 < 48 or x8 > 248) and not moving[0x4000 + t * 32] and not now[t] then
      now[t] = sum(t) ns = ns + 1
      if sp[t] and sp[t] ~= now[t] then badsp = badsp + 1 if badsp < 6 then print("B x " .. x .. " sprite tile " .. t .. " at " .. x8) end end
    end
  end
  sp = now
  lastv, lasty = w($view), w($cam_py)
end'''


def one(n):
    o, _ = run(6010, LUA.replace("STEP", "6").replace("LAST", "6000").replace("TO)", "0)") + "\n" + level_lua(n), timeout=80)
    return [x for x in o if x[:2] in ("M ", "B ") or "rror" in x]


if __name__ == "__main__":
    names = level_names()
    todo = [n for n in names if len(sys.argv) < 2 or n in sys.argv[1:]]
    with ThreadPoolExecutor(5) as ex:
        for n, o in zip(todo, ex.map(lambda n: one(names.index(n)), todo)):
            print("%-20s" % n, "\n   ".join(o))
