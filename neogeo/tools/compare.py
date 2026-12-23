#!/usr/bin/env python3
"""The same level on the GBC (in Mesen) and here (in MAME), the same buttons at the same places, no death: where the player is, how
fast, its gravity, mode and picture on every frame of the level, and where it would have died. Also counts the frames shown twice.
The GBC ROM: bin/POCKETDASH.gb with its .noi, from tools/build.py in this folder; its run is kept in neogeo/build.
Usage: python neogeo/tools/compare.py [levels, else all]"""
import hashlib
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

sys.path.append(str(Path(__file__).resolve().parents[2] / "ws" / "tools"))
from play_ng import NG, level_names, run

import importlib.util
_s = importlib.util.spec_from_file_location("compare_ws", NG.parent / "ws" / "tools" / "compare.py")
G = importlib.util.module_from_spec(_s)
_s.loader.exec_module(G)
# (the window's place in the level too: world_y counts from it)
G.LOG = G.LOG.replace('r(P+12)) end', 'r(P+12) .. " " .. w(P+24)) end')
assert "w(P+24)" in G.LOG

# the player, before each player_update (play.c: frame_mark). x, y, speed, gravity, mode, picture, its timer, y_base
LUA = '''
local on, P = false, $player
taps[1] = M:install_write_tap($frame_mark, $frame_mark + 1, "mark", function() if w(P) == 0 then return end on = true       -- (the RAM is cleared at first)
  print("L " .. w(P) .. " " .. w(P+2) .. " " .. w(P+4) .. " " .. r(P+8) .. " " .. r(P+9) .. " " .. r(P+11) .. " " .. r(P+13) .. " " .. w(P+24)) end)
taps[2] = M:install_write_tap(P + 6, P + 7, "dead", function(o, d, m) if on and (m & 255) == 255 and (d & 255) == 1 then print("H " .. w(P)) end end)
taps[3] = M:install_read_tap(0x300000, 0x300001, "joy", function(o, d, m) local x = w($cam_px)
  if (m & 0xff00) ~= 0 and on and (x %% 150 < 40 or x %% 370 < 9) then return d & 0xefff end end)
taps[4] = M:install_write_tap($level_no, $level_no + 1, "level", function(o, d, m) if not on then return (d & ~m) | (%d & m) end end)
local top, st = 0, 0
every = function() set($debug_mode, 1)
  local x, e = w(P), r($end_st) if on and x > top then top = x end
  if e == 1 and st == 0 then print("E " .. w($drops)) end st = e
  if on and top > 3000 and x < 100 then print("D " .. w($drops_last) .. " " .. x) mc:exit() end end
'''


def here(name, n):
    return run(n, LUA.replace("%%", "%").replace("%d", str(level_names().index(name))))[0]


def one(name, n=9000):
    f = NG / "build" / ("gbc_%s.txt" % name)
    key = "%s %d" % (hashlib.sha256(G.GB.read_bytes() + G.LOG.encode()).hexdigest(), n)
    a = f.read_text().splitlines() if f.exists() else [""]
    if a[0] != key:
        a = [key] + [x for x in G.gbc(name, n) if x[:2] in ("L ", "H ")]
        f.write_text("\n".join(a))
    b = here(name, n)

    def level(out):                 # the first run through the level: by the player's x
        st, hits, px = [], [], -1
        for l in out:
            if l[:2] == "L ":
                v = tuple(map(int, l[2:].split()))
                if v[0] < px:
                    break
                if v[0] != px:
                    st.append(v)
                px = v[0]
            elif l[:2] == "H ":
                hits.append(int(l[2:]))
        return st, sorted(set(hits))
    (sa, ha), (sb, hb) = level(a), level(b)
    if not sa or not sb:
        return "%-20s a run without a level: GBC %s, here %s" % (name, a[:4], b[:4])
    n = min(len(sa), len(sb))
    diff = [i for i in range(n) if sa[i] != sb[i]]
    end = min(sa[n - 1][0], sb[n - 1][0])
    ha, hb = [h for h in ha if h <= end], [h for h in hb if h <= end]
    drops = [x for x in b if x[:2] in ("E ", "D ")]
    t = "%-20s frames: GBC %d, here %d (to x %d, %d), different: %d; would have died: GBC %d, here %d%s; dropped frames: %s" % (
        name, len(sa), len(sb), sa[-1][0], sb[-1][0], len(diff), len(ha), len(hb),
        "" if ha == hb else ", only GBC %s, only here %s" % (sorted(set(ha) - set(hb))[:6], sorted(set(hb) - set(ha))[:6]),
        "%s to the end wall, %s with the end" % (drops[0].split()[1], drops[1].split()[1]) if len(drops) > 1 else drops)
    for i in diff[:3]:
        t += "\n  frame %d: x, y, speed, gravity, mode, picture, its timer, window: GBC %s, here %s" % (i, sa[i], sb[i])
    return t


def main():
    names = [n for n in level_names() if not sys.argv[1:] or n in sys.argv[1:]]
    with ThreadPoolExecutor(5) as ex:
        for t in ex.map(one, names):
            print(t, flush=True)


if __name__ == "__main__":
    main()
