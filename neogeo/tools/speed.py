#!/usr/bin/env python3
"""How much of a frame a level takes: every frame of it the player's logic, map and sprites have until the next blank (59.19 a second).
Counts the frames shown twice in two ways: the game's own counter, and by looking whether every one brought the level on. The time a
frame took: where the screen's beam is when it was ready (264 lines; line 0 is where the blank starts, 40 of them).
Usage: python neogeo/tools/speed.py [level ...]"""
import sys
from concurrent.futures import ThreadPoolExecutor

from play_ng import level_names, run

LUA = '''
local on, last, worst, wx, sum, n, held, same = false, 0, 0, 0, 0, 0, 0, 0
taps[1] = M:install_write_tap($frame_mark, $frame_mark + 1, "mark", function() if w($player) > 0 then on = true end end)
taps[4] = M:install_write_tap($level_no, $level_no + 1, "level", function(o, d, m) if not on then return (d & ~m) | (%d & m) end end)
local t0 = 0
taps[2] = M:install_write_tap($go // 2 * 2, $go // 2 * 2 + 1, "go", function(o, d, m) if not on or r($end_st) > 0 then return end
  if m == ($go % 2 == 0 and 0xff00 or 0xff) and (d & m) ~= 0 then local k = (mc.time:as_double() - t0) * 59.1856 * 264
    sum = sum + k n = n + 1 if k > worst then worst, wx = k, w($cam_px) end end end)
every = function() set($debug_mode, 1) t0 = mc.time:as_double()
  if on and r($end_st) == 0 then local x = w($cam_px) if x == last then same = same + 1 end last = x end
  if on and r($end_st) == 1 then print(string.format("%%d %%d %%d %%.0f %%d %%.0f", n, same, w($drops), worst, wx, sum / n)) mc:exit() end end
'''


def one(name):
    out = run(12000, LUA.replace("%d &", "%d &" % 0).replace("(0 &", "(%d &" % level_names().index(name)).replace("%%", "%"))[0]
    n, same, drops, worst, x, mean = next(x for x in out if x[0].isdigit()).split()
    return "%-20s %5s frames; shown twice: %s by the game's counter, %s without a step forward; the longest took %s of 264 lines (at x %s), on average %s" % (
        name, n, drops, same, worst, x, mean)


if __name__ == "__main__":
    with ThreadPoolExecutor(5) as ex:
        for t in ex.map(one, sys.argv[1:] or level_names()):
            print(t, flush=True)
