#!/usr/bin/env python3
"""The same level on the GBC and here, in Mesen, the same buttons at the same places, no death: where the player is, how fast, its
mode and picture, every frame, and where it would have died. The GBC ROM: bin/POCKETDASH.gb with its .noi, from
tools/build.py in this folder.
Usage: python ws/tools/compare.py [levels, else all]"""
import hashlib
import re
import subprocess
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from play_ws import MESEN, WS, level_lua, level_names, run

GB = WS.parent / "bin" / "POCKETDASH.gb"
LOG = '''
local on, P, C = false, %s, %s
local function hold() local x = w(C) return on and (x %% 150 < 40 or x %% 370 < 9) end
emu.addMemoryCallback(function() on = true set(%s, 1)
  print("L " .. w(P) .. " " .. w(P+2) .. " " .. w(P+4) .. " " .. r(P+8) .. " " .. r(P+9) .. " " .. r(P+11) .. " " .. r(P+12)) end, emu.callbackType.exec, %s, %s, cpu, X)
local top = 0
emu.addEventCallback(function() local x = w(P) if on and x < 65000 then if x > top then top = x elseif top > 3000 and x < 100 then emu.stop(0) end end end, emu.eventType.endFrame)
emu.addMemoryCallback(function(a, v) if on and v == 1 then print("H " .. w(P)) end end, emu.callbackType.write, P+7, P+7, cpu, X)
'''


SHOT = '''
local at, px = {%s}, 0
local function shoot() local x = w(C) if on and x < 65000 then for i, a in ipairs(at) do if px < a and x >= a then print("P " .. a .. " " .. emu.takeScreenshot():gsub(".", function(c) return string.format("%%02x", c:byte()) end)) end end px = x end end
'''


def ws(name, frames, at=()):
    lua = level_lua(level_names().index(name)) + "local X = emu.memType.wsMemory" + LOG % ("$player", "$cam_px", "$debug_mode", "$player_update", "$player_update")
    return run(frames, lua + SHOT % ",".join(map(str, at)) + "\nevery = function() press({a = hold()}) shoot() end", raw=True)


def gbc(name, frames, at=()):
    order = re.findall(r"&level_(\w+)", (WS.parent / "src" / "assets.c").read_text().split("game_levels[] = {")[1].split("};")[0])
    sy = {m[1]: int(m[2], 16) for m in re.finditer(r"DEF _(\w+) 0x([0-9A-Fa-f]+)", GB.with_suffix(".noi").read_text())}
    a = {k: str(sy[k] & 0xFFFF) for k in ("player", "cam_px", "debug_mode", "player_update", "selected")}
    bank = sy["player_update"] >> 16
    log = LOG % (a["player"], a["cam_px"], a["debug_mode"], a["player_update"], a["player_update"])
    hook = str(bank * 0x4000 + (sy["player_update"] & 0x3FFF))         # (in the ROM: other banks have the same addresses)
    log = log.replace("%s, %s, cpu, X)" % (a["player_update"], a["player_update"]), "%s, %s, cpu, emu.memType.gbPrgRom)" % (hook, hook))
    lua = '''
local X, cpu, f = emu.memType.gameboyMemory, emu.cpuType.gameboy, 0
local function r(a) return emu.read(a, X) end
local function w(a) return r(a) + 256 * r(a + 1) end
local function set(a, v) emu.write(a, v, X) end
''' + log + SHOT % ",".join(map(str, at)) + '''
emu.addEventCallback(function() emu.setInput(on and {a = hold()} or {a = f %% 40 < 5}, 0) end, emu.eventType.inputPolled)
emu.addEventCallback(function() f = f + 1 if not on then set(%s, %d) end shoot() if f >= %d then emu.stop(0) end end, emu.eventType.endFrame)''' % (a["selected"], order.index(name), frames + 700)
    with tempfile.TemporaryDirectory() as tmp:
        rom, s = Path(tmp) / "cmp.gbc", Path(tmp) / "t.lua"
        rom.write_bytes(GB.read_bytes())
        s.write_text(lua)
        return subprocess.run([MESEN, "--testrunner", str(rom), str(s)], capture_output=True, text=True, timeout=150).stdout.splitlines()


def one(name, n=6300):
    f = WS / "build" / ("gbc_%s.txt" % name)        # (the GBC's run: kept while its ROM stays the same)
    key = "%s %d" % (hashlib.sha256(GB.read_bytes() + LOG.encode()).hexdigest(), n)
    a = f.read_text().splitlines() if f.exists() else [""]
    if a[0] != key:
        a = [key] + [x for x in gbc(name, n) if x[:2] in ("L ", "H ")]
        f.write_text("\n".join(a))
    b = ws(name, n)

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
        return "%-20s a run without a level: GBC %s, WS %s" % (name, a[:4], b[:4])
    n = min(len(sa), len(sb))
    diff = [i for i in range(n) if sa[i] != sb[i]]
    end = min(sa[n - 1][0], sb[n - 1][0])
    ha, hb = [h for h in ha if h <= end], [h for h in hb if h <= end]
    t = "%-20s frames: GBC %d, here %d, different: %d; would have died: GBC %d, here %d%s" % (name, len(sa), len(sb), len(diff), len(ha), len(hb),
        "" if ha == hb else ", only GBC %s, only here %s" % (sorted(set(ha) - set(hb))[:6], sorted(set(hb) - set(ha))[:6]))
    for i in diff[:3]:
        t += "\n  frame %d: x, y, speed, gravity, mode, picture, its timer: GBC %s, here %s" % (i, sa[i], sb[i])
    return t


def main():
    names = [n for n in level_names() if not sys.argv[1:] or n in sys.argv[1:]]
    with ThreadPoolExecutor(6) as ex:
        for t in ex.map(one, names):
            print(t, flush=True)


if __name__ == "__main__":
    main()
