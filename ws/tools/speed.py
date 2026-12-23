#!/usr/bin/env python3
"""Plays the first level through without dying and counts dropped frames: the line of the frame (of 201) at which each one is ready.
Usage: python ws/tools/speed.py"""
from play_ws import run

LUA = '''local worst, at, sum, n, most, last = 0, 0, 0, 0, 0, 0
emu.addMemoryCallback(function() if w($cam_px) < 6 then return end
  local l = (emu.getState()["ppu.scanline"] - 144) % 201 sum = sum + l n = n + 1
  if l > worst then worst = l at = w($cam_px) end if r($spr_n) > most then most = r($spr_n) end end, emu.callbackType.exec, $frame_show, $frame_show, cpu, emu.memType.wsMemory)
every = function() set($debug_mode, 1) local x = w($cam_px) press({a = x % 150 < 40 or x % 370 < 9})
  if w($drops) ~= last then print("dropped frame at x " .. x .. " (frame " .. f .. ")") last = w($drops) end
  if f == 5240 then print(string.format("%d frames, dropped: %d; ready at line %.0f of 201 on average, %d at worst (x %d); sprites: up to %d",
    n, w($drops), sum / n, worst, at, most)) end end'''
print("\n".join(x for x in run(5245, LUA)[0] if "drop" in x))
