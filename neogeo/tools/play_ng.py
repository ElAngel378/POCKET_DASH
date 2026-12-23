#!/usr/bin/env python3
"""Runs the cartridge in MAME without a window. run(frames, lua, shots) -> (printed lines, {frame: picture})

In the Lua: r(a), w(a), sw(a), l(a) read 8, 16, signed 16, 32 bits of the 68000's memory, set(a, v), setw(a, v) write; f is the frame;
$name is a variable's or function's address; press(t): the buttons held, {a = true}. Levels only, unless menus; every(), if there, is called every frame.
As a program: python neogeo/tools/play_ng.py frames[,frame ...] [out.png] - a sheet of pictures, level by itself, player that never dies."""
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

from PIL import Image

NG = Path(__file__).resolve().parents[1]
KIT = Path(os.environ.get("NGDEVKIT", "C:/msys64/opt/ngdevkit/ucrt64"))
MAME = os.environ.get("MAME", "C:/msys64/opt/mame/mame.exe")
LUA = '''
local mc = manager.machine
local cpu = mc.devices[":maincpu"]
local M, f = cpu.spaces["program"], 0
function r(a) return M:read_u8(a) end
function w(a) return M:read_u16(a) end
function sw(a) return M:read_i16(a) end
function l(a) return M:read_u32(a) end
function set(a, v) M:write_u8(a, v) end
function setw(a, v) M:write_u16(a, v) end
local names = {a = "A", b = "B", c = "C", d = "D", up = "Up", down = "Down", left = "Left", right = "Right", start = "Start"}
local fields = {}
for tag, p in pairs(mc.ioport.ports) do for n, fd in pairs(p.fields) do
  for k, v in pairs(names) do if n == "P1 " .. v or n == "P1 Button " .. v or n == "1 Player " .. v then fields[k] = fd end end
end end
function press(t) for k, fd in pairs(fields) do fd:set_value(t[k] and 1 or 0) end end
local scr = mc.screens[":screen"]
local shots = {%s}
local levels = %s
taps = {}
%s
sub = emu.add_machine_frame_notifier(function() f = f + 1
  if levels then set($test_mode, 1) end
  if every then every(f) end
  if shots[f] then scr:snapshot(string.format("%%06d.png", f)) end
  if f >= %d then mc:exit() end end)
print("X")
'''


def symbols():
    out = {}
    for x in (NG / "build" / "game.sym").read_text().splitlines():
        p = x.split()
        if len(p) == 3:
            out[p[2]] = int(p[0], 16)
    return out


def level_names():
    return (NG / "gen" / "levels.txt").read_text().split()


def run(frames, lua="", shots=(), timeout=400, wav=None, menus=False, card=None):
    sy = symbols()
    names = lambda t: re.sub(r"\$(\w+)", lambda m: str(sy[m[1]]), t)
    lua = names(lua)
    with tempfile.TemporaryDirectory() as tmp:
        t = Path(tmp)
        for f in (NG / "bin" / "pocketdash.zip", NG / "bin" / "neogeo.xml", KIT / "share/ngdevkit/neogeo.zip", KIT / "share/ngdevkit/aes.zip"):
            shutil.copy(f, t)
        (t / "t.lua").write_text(names(LUA) % (",".join("[%d]=true" % n for n in shots), "false" if menus else "true", lua, frames))
        cmd = [MAME, "aes", "-cart", "pocketdash", "-rompath", ".", "-hashpath", ".", "-cfg_directory", "cfg", "-nvram_directory", "nv", "-snapshot_directory", "snap", "-snapsize", "320x224",
               "-video", "none", "-nothrottle", "-skip_gameinfo", "-noreadconfig", "-autoboot_delay", "0", "-autoboot_script", "t.lua"]
        cmd += ["-wavwrite", str(wav), "-sound", "none"] if wav else ["-sound", "none"]
        cmd += ["-memc", str(card)] if card else []
        p = subprocess.run(cmd, cwd=t, capture_output=True, text=True, timeout=timeout)
        pics = {}
        for s in (t / "snap").rglob("*.png"):
            pics[int(s.stem)] = Image.open(s).convert("RGB").copy()
        out = p.stdout.splitlines()
        if "X" not in out:
            raise SystemExit("MAME did not start:\n" + p.stdout[-1500:] + p.stderr[-1500:])
        return [x for x in out if x != "X"], pics


def sheet(pics, path, cols=3, zoom=2):
    ims = [pics[k] for k in sorted(pics)]
    w, h = ims[0].size
    s = Image.new("RGB", (cols * (w * zoom + 6), -(-len(ims) // cols) * (h * zoom + 6)), (90, 90, 90))
    for i, im in enumerate(ims):
        s.paste(im.resize((w * zoom, h * zoom), Image.NEAREST), (i % cols * (w * zoom + 6), i // cols * (h * zoom + 6)))
    s.save(path)


if __name__ == "__main__":
    at = [int(x) for x in sys.argv[1].split(",")]
    out, pics = run(max(at) + 2, "every = function() set($debug_mode, 1) end", at)
    print("\n".join(out[:20]))
    sheet(pics, sys.argv[2] if len(sys.argv) > 2 else NG / "build" / "sheet.png")
