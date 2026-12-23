#!/usr/bin/env python3
"""Drives the menus of the GBC ROM and of this one with the same buttons. gbc(keys, shots), ws(keys, shots) -> ({frame: picture}, lines)
keys: [(from, to, 'a' | 'b' | 'start' | 'select' | 'up' ...)] in frames."""
import io
import re
import subprocess
import sys
import tempfile
from pathlib import Path

from PIL import Image

from compare import GB
from play_ws import MESEN, run, sheet

HEX = '(emu.takeScreenshot():gsub(".", function(c) return string.format("%02x", c:byte()) end))'


def keys_lua(keys):
    return "local K = {%s}\nlocal function held() local t = {} for _, k in ipairs(K) do if f >= k[1] and f <= k[2] then t[k[3]] = true end end return t end\n" % ",".join(
        "{%d,%d,'%s'}" % k for k in keys)


def gb_symbols():
    return {m[1]: int(m[2], 16) & 0xFFFF for m in re.finditer(r"DEF _(\w+) 0x([0-9A-Fa-f]+)", GB.with_suffix(".noi").read_text())}


def gbc(keys, shots, lua="", frames=0):
    sy = gb_symbols()
    lua = re.sub(r"\$(\w+)", lambda m: str(sy[m[1]]), lua)
    text = '''local M, f = emu.memType.gameboyMemory, 0
local function r(a) return emu.read(a, M) end
local function w(a) return r(a) + 256 * r(a + 1) end
local function set(a, v) emu.write(a, v & 255, M) end
%s local S = {%s}
emu.addEventCallback(function() emu.setInput(held(), 0) end, emu.eventType.inputPolled)
%s
emu.addEventCallback(function() f = f + 1 if every then every() end if S[f] then print("P " .. f .. " " .. %s) end if f >= %d then emu.stop(0) end end, emu.eventType.endFrame)''' % (
        keys_lua(keys), ",".join("[%d]=true" % s for s in shots), lua, HEX, max([frames, *shots]))
    with tempfile.TemporaryDirectory() as t:
        rom, s = Path(t) / "menus.gbc", Path(t) / "t.lua"
        rom.write_bytes(GB.read_bytes())
        s.write_text(text)
        sav = Path.home() / "Documents"
        o = subprocess.run([MESEN, "--testrunner", str(rom), str(s)], capture_output=True, text=True, timeout=110).stdout.splitlines()
    pics = {int(x.split()[1]): Image.open(io.BytesIO(bytes.fromhex(x.split()[2]))).convert("RGB") for x in o if x.startswith("P ")}
    return pics, [x for x in o if not x.startswith("P ")]


def ws(keys, shots, lua="", frames=0):
    keys = [(a, b, "up2" if k == "select" else k) for a, b, k in keys]     # (the second pad)
    o, p = run(max([frames, *shots]), keys_lua(keys) + lua + "\nlocal ev = every\nevery = function() press(held()) if ev then ev() end end", shots)
    return p, o
