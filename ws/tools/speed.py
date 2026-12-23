#!/usr/bin/env python3
"""Plays levels through without dying and counts dropped frames: the line of the frame (of 201) at which each one is ready.
Usage: python ws/tools/speed.py [-v] [levels, else all]"""
import sys
from concurrent.futures import ThreadPoolExecutor

from play_ws import level_lua, level_names, run

LUA = '''local function off(a, b, t) return math.abs(a % 16 - b % 16) > t or math.abs(a // 16 - b // 16) > t end    -- (the player's colours in the level: a step of 16 off in fades)
local worst, at, sum, n, most, last, over, done = 0, 0, 0, 0, 0, 0, 0, false
local n7, still, px, wrong, pals, lp = 0, 0, 0, 0, 0, 0
emu.addMemoryCallback(function() if w($cam_px) < 6 or done then return end
  n7 = n7 + 1
  if n7 % 7 == 0 and r($fx) == 0 and r($fx_up) == 0 then     -- the colours and the player on the screen are the ones meant
    local W, P, bad = emu.memType.wsMemory, w($pal_q), 0
    if P ~= lp then pals = pals + 1 lp = P end
    if r($pal_on) == 0 then for i = 2, 31 do                 -- (0 and 14: BG MODE B's, not shown)
      if emu.read(0xFE00 + i, M) ~= r($lvl_pal + i) or i // 2 ~= 14 and off(r($lvl_pal + i), emu.read(0x20000 + P + 2 + i, W), (i // 2 == 5 or i // 2 == 11) and 1 or 0) then bad = 1 end end end
    local id, a = w($pl_shown) % 256, w($pl_shown) * 128
    if id < 48 then a = r($pl_bank) * 65536 + w($pl_at) + id * 128 elseif id >= 216 and id < 240 then a = r($pl_bank) * 65536 + w($pl_at) + (id - 168) * 128 end
    for i = 0, 127, 3 do if emu.read(0x4000 + i, M) ~= emu.read(a + i, emu.memType.wsPrgRom) then bad = bad + 2 break end end
    if bad > 0 then wrong = wrong + 1 end end
  local l = (emu.getState()["ppu.scanline"] - 144) % 201 sum = sum + l n = n + 1
  if l > 150 then over = over + 1 end
  if l > worst then worst = l at = w($cam_px) end if r($spr_n) > most then most = r($spr_n) end end, emu.callbackType.exec, $frame_show, $frame_show, cpu, emu.memType.wsMemory)
every = function() set($debug_mode, 1) local x = w($cam_px) press({a = x % 150 < 40 or x % 370 < 9})
  if done then return end
  if x == px then still = still + 1 if still > 300 then done = true print("END stuck at x " .. x .. ", nothing dropped counted") emu.stop(0) end else still = 0 px = x end
  if w($drops) ~= last then if n > 0 then print("  dropped at x " .. x .. ": " .. w($drops) - last) end last = w($drops) if n == 0 then base = last end end
  if n > 100 and (r($end_st) == 2 or x < 6) then done = true print(string.format("END %d frames, dropped %d; ready at line %.0f of 201 on average, %d at worst (x %d), %d after line 150; sprites: up to %d; %d colour changes, %d wrong pictures",
    n, w($drops) - (base or 0), sum / n, worst, at, over, most, pals, wrong)) emu.stop(0) end end'''


def one(a):
    n, name = a
    return name, [x for x in run(6500, level_lua(n) + LUA)[0] if "drop" in x]


def main():
    want = [a for a in sys.argv[1:] if a != "-v"]
    todo = [(i, n) for i, n in enumerate(level_names()) if not want or n in want]
    with ThreadPoolExecutor(5) as ex:
        for name, out in ex.map(one, todo):
            print("%-20s %s" % (name, " ".join(x[4:] for x in out if x.startswith("END")) or "NO END"))
            if "-v" in sys.argv:
                print("\n".join(x for x in out if x.startswith("  "))[:1500])


if __name__ == "__main__":
    main()
