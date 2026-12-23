#!/usr/bin/env python3
"""The same level on the GBC and here, in Mesen, the same buttons at the same places, no death: where the player is, how fast, its
mode and picture, every frame, and where it would have died. The GBC ROM: bin/POCKETDASH.gb with its .noi, from
tools/build.py in this folder.
Usage: python ws/tools/compare.py [frames]      (the ROM's first level: Stereo Madness on both)"""
import re
import subprocess
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from play_ws import MESEN, WS, run

GB = WS.parent / "bin" / "POCKETDASH.gb"
LOG = '''
local on, P, C = false, %s, %s
local function hold() local x = w(C) return on and (x %% 150 < 40 or x %% 370 < 9) end
emu.addMemoryCallback(function() on = true set(%s, 1)
  print("L " .. w(P) .. " " .. w(P+2) .. " " .. w(P+4) .. " " .. r(P+8) .. " " .. r(P+9) .. " " .. r(P+11) .. " " .. r(P+12)) end, emu.callbackType.exec, %s, %s, cpu, X)
emu.addMemoryCallback(function(a, v) if on and v == 1 then print("H " .. w(P)) end end, emu.callbackType.write, P+7, P+7, cpu, X)
'''


SHOT = '''
local at, px = {%s}, 0
local function shoot() local x = w(C) if on and x < 65000 then for i, a in ipairs(at) do if px < a and x >= a then print("P " .. a .. " " .. emu.takeScreenshot():gsub(".", function(c) return string.format("%%02x", c:byte()) end)) end end px = x end end
'''


def ws(frames, at=()):
    lua = "local X = emu.memType.wsMemory" + LOG % ("$player", "$cam_px", "$debug_mode", "$player_update", "$player_update")
    return run(frames, lua + SHOT % ",".join(map(str, at)) + "\nevery = function() press({a = hold()}) shoot() end", raw=True)


def gbc(frames, at=()):
    sy = {m[1]: int(m[2], 16) for m in re.finditer(r"DEF _(\w+) 0x([0-9A-Fa-f]+)", GB.with_suffix(".noi").read_text())}
    a = {k: str(sy[k] & 0xFFFF) for k in ("player", "cam_px", "debug_mode", "player_update")}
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
emu.addEventCallback(function() f = f + 1 shoot() if f >= %d then emu.stop(0) end end, emu.eventType.endFrame)''' % (frames + 700)
    with tempfile.TemporaryDirectory() as tmp:
        rom, s = Path(tmp) / "cmp.gbc", Path(tmp) / "t.lua"
        rom.write_bytes(GB.read_bytes())
        s.write_text(lua)
        return subprocess.run([MESEN, "--testrunner", str(rom), str(s)], capture_output=True, text=True, timeout=150).stdout.splitlines()


def main():
    n = int(sys.argv[1]) if len(sys.argv) > 1 else 5300
    with ThreadPoolExecutor(2) as ex:
        a, b = ex.submit(gbc, n), ex.submit(ws, n)
        a, b = a.result(), b.result()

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
        print("GBC:", a[:10], "\nWS:", b[:10])
        sys.exit("a run without a level")
    n = min(len(sa), len(sb))
    diff = [i for i in range(n) if sa[i] != sb[i]]
    print("frames: GBC %d, WonderSwan %d; different: %d" % (len(sa), len(sb), len(diff)))
    for i in diff[:6]:
        print("  frame %d: x, y, speed, gravity, mode, picture, its timer: GBC %s, WonderSwan %s" % (i, sa[i], sb[i]))
    end = min(sa[n - 1][0], sb[n - 1][0])
    ha, hb = [h for h in ha if h <= end], [h for h in hb if h <= end]
    print("places where the player would have died: GBC %d, WonderSwan %d, %s" % (len(ha), len(hb), "the same" if ha == hb else
          "only GBC %s, only WonderSwan %s" % (sorted(set(ha) - set(hb))[:10], sorted(set(hb) - set(ha))[:10])))


if __name__ == "__main__":
    main()
