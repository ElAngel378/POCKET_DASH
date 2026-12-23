#!/usr/bin/env python3
"""Runs POCKETDASH.wsc in Mesen without a window. run(frames, lua, shots) -> (printed lines, {frame: picture})

In the Lua: r(a), w(a) read 8 and 16 bits of the console's RAM, set(a, v), setw(a, v) write, f is the frame; $name is a variable's
or function's address; press(t): the buttons held, {a = true}."""
import io
import re
import subprocess
import tempfile
import uuid
from pathlib import Path

from PIL import Image

WS = Path(__file__).resolve().parents[1]
MESEN = next(str(p) for p in (Path.home() / "OneDrive/Documents/Mesen.exe", Path.home() / "Documents/Mesen.exe") if p.exists())
SAVES = Path(MESEN).parent / "Mesen2" / "Saves"
LUA = '''
local M, cpu, f = emu.memType.wsWorkRam, emu.cpuType.ws, 0
local function r(a) return emu.read(a, M) end
local function w(a) return r(a) + 256 * r(a + 1) end
local function sw(a) local v = w(a) return v < 32768 and v or v - 65536 end
local function set(a, v) emu.write(a, v & 255, M) end
local function setw(a, v) set(a, v) set(a + 1, v >> 8) end
local keys = {}
local function press(t) keys = t end
emu.addEventCallback(function() emu.setInput(keys, 0) end, emu.eventType.inputPolled)
local shots = {%s}
%s
emu.addEventCallback(function() f = f + 1
  if every then every() end
  if shots[f] then print("P " .. f .. " " .. emu.takeScreenshot():gsub(".", function(c) return string.format("%%02x", c:byte()) end)) end
  if f >= %d then emu.stop(0) end end, emu.eventType.endFrame)
print("X")
'''


def symbols():
    out = {}
    for x in (WS / "build" / "game.sym").read_text().splitlines():
        p = x.split()
        if len(p) == 3:
            out[p[2]] = int(p[0], 16) & 0xFFFFF
    return out


def level_names():
    """the ROM's levels in order"""
    return re.findall(r"},  // (\w+)", (WS / "gen" / "levels.c").read_text().split("ws_levels[]")[1].split("};")[0])


def level_lua(n):
    """straight into level n, without the menus"""
    return "emu.addMemoryCallback(function() set($current_state, 3) set($selected, %d) end, emu.callbackType.exec, $menus_run, $menus_run, cpu, emu.memType.wsMemory)\n" % n


def run(frames, lua="", shots=(), timeout=110, rom=None, raw=False):
    sy = symbols()
    lua = re.sub(r"\$(\w+)", lambda m: str(sy[m[1]]), lua)
    with tempfile.TemporaryDirectory() as tmp:
        p, s = Path(tmp) / ("ws_test_%s.wsc" % uuid.uuid4().hex), Path(tmp) / "t.lua"
        p.write_bytes(Path(rom or WS / "bin/POCKETDASH.wsc").read_bytes())
        s.write_text(LUA % (",".join(f"[{n}]=true" for n in shots), lua, frames))
        try:                                            # (its own save, a clean one, gone afterwards)
            out = subprocess.run([MESEN, "--testrunner", str(p), str(s)], capture_output=True, text=True, timeout=timeout).stdout.splitlines()
        finally:
            for x in SAVES.glob(p.stem + ".*"):
                x.unlink()
    if raw:
        return out
    pics = {int(x.split()[1]): Image.open(io.BytesIO(bytes.fromhex(x.split()[2]))).convert("RGB") for x in out if x.startswith("P ")}
    return [x for x in out if not x.startswith("P ") and x != "X"], pics


def sheet(pics, path, cols=3, zoom=2):
    ims = [pics[k] for k in sorted(pics)]
    w, h = ims[0].size
    s = Image.new("RGB", (cols * (w * zoom + 6), -(-len(ims) // cols) * (h * zoom + 6)), (90, 90, 90))
    for i, im in enumerate(ims):
        s.paste(im.resize((w * zoom, h * zoom), Image.NEAREST), (i % cols * (w * zoom + 6), i // cols * (h * zoom + 6)))
    s.save(path)
